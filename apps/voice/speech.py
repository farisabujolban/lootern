"""Single-process CPU speech inference shared by all voice features."""

import asyncio
import io
import logging
import os
import re
import sys
import wave
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TypeVar

import av
import ctranslate2
import numpy as np
import onnxruntime as ort
from anyio import to_thread
from espeakng_loader import get_data_path
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from faster_whisper import WhisperModel
from kokoro_onnx import Kokoro
from markdown_it import MarkdownIt

logger = logging.getLogger("uvicorn.error")
SAMPLE_RATE = 24000
RECORDING_SECONDS = 20
MAX_INPUT_BYTES = 1024 * 1024
MARKDOWN = MarkdownIt("commonmark").enable("table")
URL = re.compile(r"(?:https?://|www\.)[^\s<>]+", re.IGNORECASE)
T = TypeVar("T")


def readable_text(markdown: str) -> str:
    lines = []
    in_table = False
    for token in MARKDOWN.parse(markdown):
        if token.type == "table_open":
            in_table = True
        elif token.type == "table_close":
            in_table = False
        elif not in_table and token.type == "inline":
            line = "".join(
                child.content
                if child.type in {"text", "code_inline"}
                else " "
                if child.type in {"softbreak", "hardbreak"}
                else ""
                for child in token.children or ()
            )
            if line := URL.sub("", line).strip():
                lines.append(line)
    return "\n".join(lines)


def decode_recording(data: bytes) -> np.ndarray:
    if data.startswith(b"RIFF"):
        kind = "wav"
    elif data.startswith(b"\x1a\x45\xdf\xa3"):
        kind = "matroska"
    elif data[4:8] == b"ftyp":
        kind = "mp4"
    elif data.startswith(b"OggS"):
        kind = "ogg"
    else:
        raise ValueError("Unsupported recording container")
    resampler = av.AudioResampler(format="s16", layout="mono", rate=16000)
    chunks = []
    count = 0
    with av.open(io.BytesIO(data), format=kind) as container:
        for frame in container.decode(audio=0):
            for mono in resampler.resample(frame):
                count += mono.samples
                if count > (RECORDING_SECONDS + 1) * 16000:
                    raise ValueError("Recording exceeds 20 seconds")
                chunks.append(mono.to_ndarray().reshape(-1))
    if not chunks:
        raise ValueError("Empty recording")
    return np.concatenate(chunks).astype(np.float32) / 32768


class Models:
    def __init__(self) -> None:
        threads = int(os.getenv("LOOTERN_SPEECH_CPU_THREADS", "1"))
        if not 1 <= threads <= 2:
            raise ValueError("Speech CPU threads must be 1 or 2")
        if "int8" not in ctranslate2.get_supported_compute_types("cpu"):
            raise RuntimeError("CTranslate2 CPU INT8 is unavailable")
        self.whisper = WhisperModel(
            os.environ["LOOTERN_WHISPER_MODEL"],
            device="cpu",
            compute_type="int8",
            cpu_threads=threads,
            num_workers=1,
            local_files_only=True,
        )
        options = ort.SessionOptions()
        options.intra_op_num_threads = threads
        options.inter_op_num_threads = 1
        session = ort.InferenceSession(
            os.environ["LOOTERN_KOKORO_MODEL"],
            sess_options=options,
            providers=["CPUExecutionProvider"],
        )
        if session.get_providers() != ["CPUExecutionProvider"]:
            raise RuntimeError("Kokoro requires ONNX Runtime CPUExecutionProvider")
        self.kokoro = Kokoro.from_session(session, os.environ["LOOTERN_KOKORO_VOICES"])
        self.voice = os.getenv("LOOTERN_KOKORO_VOICE", "af_heart")
        self.kokoro.get_voice_style(self.voice)
        self.stt_lock = asyncio.Lock()
        self.tts_lock = asyncio.Lock()
        self.active = 0

    @asynccontextmanager
    async def slot(self) -> AsyncIterator[None]:
        if self.active >= 2:
            raise HTTPException(429, "Speech is busy")
        self.active += 1
        try:
            yield
        finally:
            self.active -= 1

    async def run(self, lock: asyncio.Lock, fn: Callable[..., T], *args: object) -> T:
        # Keep the slot and model lock until native inference exits on cancellation.
        async with lock:
            return await to_thread.run_sync(fn, *args)

    def transcribe(self, data: bytes) -> str:
        samples = decode_recording(data)
        segments, _ = self.whisper.transcribe(
            samples,
            beam_size=1,
            language="en",
            condition_on_previous_text=False,
            vad_filter=True,
        )
        return " ".join(segment.text.strip() for segment in segments).strip()[:4000]

    def synthesize(self, text: str) -> bytes:
        samples, rate = self.kokoro.create(text, voice=self.voice, lang="en-us")
        if rate != SAMPLE_RATE:
            raise RuntimeError("Unexpected Kokoro sample rate")
        return (np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    with TemporaryDirectory(prefix="lootern-espeak-") as directory:
        # The macOS eSpeak library silently ignores data paths longer than its buffer.
        if sys.platform == "darwin" and "ESPEAK_DATA_PATH" not in os.environ:
            data = Path(directory) / "data"
            data.symlink_to(get_data_path(), target_is_directory=True)
            os.environ["ESPEAK_DATA_PATH"] = str(data)
            try:
                async with load_models(app):
                    yield
            finally:
                del os.environ["ESPEAK_DATA_PATH"]
        else:
            async with load_models(app):
                yield


@asynccontextmanager
async def load_models(app: FastAPI) -> AsyncIterator[None]:
    app.state.models = Models()
    app.state.models.synthesize("Ready.")
    logger.info(
        "Speech models ready with ONNX Runtime %s CPUExecutionProvider", ort.__version__
    )
    yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


async def bounded_body(request: Request, limit: int) -> bytes:
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > limit:
            raise HTTPException(413, "Speech input is too large")
        data.extend(chunk)
    return bytes(data)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"provider": "CPUExecutionProvider", "onnxruntime": ort.__version__}


@app.post("/transcribe")
async def transcribe(request: Request) -> dict[str, str]:
    models: Models = request.app.state.models
    async with models.slot():
        data = await bounded_body(request, MAX_INPUT_BYTES)
        try:
            text = await models.run(models.stt_lock, models.transcribe, data)
        except (ValueError, IndexError, av.FFmpegError) as exc:
            raise HTTPException(422, "Invalid recording") from exc
        if not text:
            raise HTTPException(422, "No speech detected")
        return {"transcript": text}


async def audio_chunks(models: Models, text: str) -> AsyncIterator[bytes]:
    # Break long paragraphs at word boundaries to publish the first audio sooner.
    limit = 100
    for paragraph in text.splitlines():
        batch = ""
        for word in paragraph.split():
            if batch and len(batch) + len(word) > limit:
                yield await models.run(models.tts_lock, models.synthesize, batch)
                batch = ""
                limit = 220
            batch = f"{batch} {word}".strip()
        if batch:
            yield await models.run(models.tts_lock, models.synthesize, batch)
            limit = 220


@app.post("/speak")
async def speak(request: Request, stream: bool = False) -> Response:
    models: Models = request.app.state.models
    async with models.slot():
        data = await bounded_body(request, 48_000)
        try:
            text = readable_text(data.decode())
        except UnicodeError as exc:
            raise HTTPException(422, "Invalid text") from exc
        if not text:
            raise HTTPException(422, "No readable text")
        if not stream:
            output = io.BytesIO()
            with wave.open(output, "wb") as wav:
                wav.setparams((1, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
                async for pcm in audio_chunks(models, text):
                    wav.writeframesraw(pcm)
            return Response(output.getvalue(), media_type="audio/wav")

    async def generate() -> AsyncIterator[bytes]:
        async with models.slot():
            async for pcm in audio_chunks(models, text):
                yield pcm

    return StreamingResponse(generate(), media_type="application/octet-stream")
