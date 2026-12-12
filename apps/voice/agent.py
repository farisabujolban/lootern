"""LiveKit room job. Lootern's API owns turn execution and history."""

import asyncio
import io
import json
import logging
import os
import time
import wave
from uuid import uuid4

import httpx
from livekit import rtc
from livekit.agents import AgentServer, JobContext, JobProcess, JobRequest, cli, vad
from livekit.plugins import silero
from pydantic import BaseModel, ValidationError

logger = logging.getLogger("livekit.agents.lootern")
TOPIC = "lootern.voice"
SAMPLE_RATE = 24000


class Dispatch(BaseModel):
    conversation_id: str
    browser: str
    worker: str
    proof: str


class TranscriptReceipt(BaseModel):
    submission_id: str
    expected_revision: int | None


def load(worker: AgentServer) -> float:
    return len(worker.active_jobs) / 2


def setup(process: JobProcess) -> None:
    process.userdata["vad"] = silero.VAD.load(
        max_buffered_speech=19.0,
        min_silence_duration=0.45,
        force_cpu=True,
    )


async def accept(request: JobRequest) -> None:
    try:
        dispatch = Dispatch.model_validate_json(request.job.metadata)
    except ValidationError:
        await request.reject()
        return
    await request.accept(identity=dispatch.worker)


server = AgentServer(
    setup_fnc=setup,
    load_fnc=load,
    load_threshold=1.0,
    num_idle_processes=2,
    job_memory_warn_mb=192,
    job_memory_limit_mb=256,
    drain_timeout=5,
)


def utterance_wav(frames: list[rtc.AudioFrame]) -> bytes:
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        for frame in frames:
            wav.writeframesraw(frame.data.cast("B"))
    return output.getvalue()


class Session:
    def __init__(
        self, context: JobContext, dispatch: Dispatch, client: httpx.AsyncClient
    ) -> None:
        self.context = context
        self.dispatch = dispatch
        self.client = client
        self.api = os.getenv("LOOTERN_CHAT_URL", "http://127.0.0.1:8000")
        self.speech = os.getenv("LOOTERN_VOICE_SPEECH_URL", "http://127.0.0.1:8091")
        self.authorization = {"Authorization": f"Voice {dispatch.proof}"}
        self.source = rtc.AudioSource(SAMPLE_RATE, 1, queue_size_ms=80)
        self.turn: asyncio.Task[None] | None = None
        self.playback: asyncio.Task[None] | None = None
        self.receipt: tuple[str, asyncio.Future[int | None]] | None = None
        self.talking = False
        self.epoch = 0

    async def send(self, kind: str, **payload: object) -> None:
        await self.context.room.local_participant.publish_data(
            json.dumps({"kind": kind, **payload}, ensure_ascii=False),
            reliable=True,
            destination_identities=[self.dispatch.browser],
            topic=TOPIC,
        )

    def received(self, packet: rtc.DataPacket) -> None:
        if (
            packet.topic != TOPIC
            or packet.participant is None
            or packet.participant.identity != self.dispatch.browser
            or len(packet.data) > 1024
        ):
            return
        if not self.receipt:
            return
        try:
            receipt = TranscriptReceipt.model_validate_json(packet.data)
        except ValidationError:
            return
        identifier, pending = self.receipt
        if identifier == receipt.submission_id and not pending.done():
            pending.set_result(receipt.expected_revision)

    def interrupt(self) -> None:
        self.epoch += 1
        if self.playback and not self.playback.done():
            self.playback.cancel()
        self.source.clear_queue()

    async def collect_vad(self, stream: vad.VADStream) -> None:
        ignored = False
        async for event in stream:
            if event.type == vad.VADEventType.START_OF_SPEECH:
                self.talking = True
                self.interrupt()
                ignored = self.turn is not None and not self.turn.done()
                if not ignored:
                    await self.send("listening")
            elif event.type == vad.VADEventType.END_OF_SPEECH:
                self.talking = False
                if not ignored and (self.turn is None or self.turn.done()):
                    self.turn = asyncio.create_task(
                        self.submit(event.frames, self.epoch, time.monotonic())
                    )

    async def chat(self, body: dict[str, object]) -> httpx.Response:
        # Retry only a lost HTTP response and only with the original identity and revision.
        try:
            return await self.client.post(
                f"{self.api}/api/chat", json=body, headers=self.authorization
            )
        except httpx.TransportError:
            await asyncio.sleep(0.3)
            return await self.client.post(
                f"{self.api}/api/chat", json=body, headers=self.authorization
            )

    async def submit(
        self, frames: list[rtc.AudioFrame], epoch: int, speech_end: float
    ) -> None:
        identifier = str(uuid4())
        submitted = False
        try:
            await self.send("transcribing")
            response = await self.client.post(
                f"{self.speech}/transcribe",
                content=utterance_wav(frames),
                timeout=45,
            )
            if response.status_code == 422:
                await self.send(
                    "error", message="No speech detected. Try speaking again."
                )
                return
            response.raise_for_status()
            transcript = response.json()["transcript"]
            pending = asyncio.get_running_loop().create_future()
            self.receipt = (identifier, pending)
            await self.send("transcript", submission_id=identifier, text=transcript)
            try:
                revision = await asyncio.wait_for(pending, timeout=5)
            except asyncio.TimeoutError:
                await self.send(
                    "settled",
                    submission_id=identifier,
                    message="The voice question timed out before it could be sent. Try again or type your question.",
                )
                return
            if revision is None:
                return
            await self.send("thinking")
            submitted = True
            result = await asyncio.wait_for(
                self.chat(
                    {
                        "conversation_id": self.dispatch.conversation_id,
                        "submission_id": identifier,
                        "expected_revision": revision,
                        "message": transcript,
                        "supports_clarification": True,
                    }
                ),
                timeout=70,
            )
            if result.is_error:
                await self.send(
                    "settled",
                    submission_id=identifier,
                    message=result.json()
                    .get("error", {})
                    .get("message", "Voice question failed."),
                )
                return
            answer = result.json()
            await self.send("settled", submission_id=identifier)
            if "answer" in answer and epoch == self.epoch and not self.talking:
                self.playback = asyncio.create_task(
                    self.play(answer["answer"], speech_end, answer["request_id"])
                )
        except (httpx.HTTPError, asyncio.TimeoutError, ValueError, KeyError):
            if submitted:
                await self.send(
                    "settled",
                    submission_id=identifier,
                    message="The voice question did not return a response. Check the chat and try again.",
                )
            else:
                await self.send(
                    "error",
                    message="Transcription is unavailable. Try again or type your question.",
                )
        finally:
            self.receipt = None
            if self.playback is None or self.playback.done():
                await self.send("listening")

    async def play(self, answer: str, speech_end: float, request_id: str) -> None:
        first = True
        try:
            async with self.client.stream(
                "POST",
                f"{self.speech}/speak",
                params={"stream": "true"},
                content=answer.encode(),
                timeout=35,
            ) as response:
                response.raise_for_status()
                async for chunk in response.aiter_bytes(chunk_size=960):
                    if first:
                        await self.send("speaking")
                        logger.info(
                            "voice_first_audio request_id=%s vad_end_to_audio_ms=%d",
                            request_id,
                            (time.monotonic() - speech_end) * 1000,
                        )
                        first = False
                    await self.source.capture_frame(
                        rtc.AudioFrame(chunk, SAMPLE_RATE, 1, len(chunk) // 2)
                    )
                await self.source.wait_for_playout()
        except (httpx.HTTPError, ValueError):
            await self.send(
                "error", message="Could not speak the answer. You can read it in chat."
            )
        finally:
            self.source.clear_queue()
            await self.send("listening")

    async def run(self, participant: rtc.RemoteParticipant) -> None:
        self.context.room.on("data_received", self.received)
        audio = rtc.AudioStream.from_participant(
            participant=participant,
            track_source=rtc.TrackSource.SOURCE_MICROPHONE,
            sample_rate=16000,
            num_channels=1,
            capacity=20,
        )
        detector: vad.VAD = self.context.proc.userdata["vad"]
        stream = detector.stream()
        events = asyncio.create_task(self.collect_vad(stream))

        async def feed() -> None:
            async for event in audio:
                stream.push_frame(event.frame)

        frames = asyncio.create_task(feed())
        try:
            track = rtc.LocalAudioTrack.create_audio_track(
                "lootern-answer", self.source
            )
            await self.context.room.local_participant.publish_track(
                track, rtc.TrackPublishOptions(dtx=False)
            )
            # Prime the subscription before the first utterance can arrive.
            await self.source.capture_frame(
                rtc.AudioFrame(bytes(960), SAMPLE_RATE, 1, 480)
            )
            done, _ = await asyncio.wait(
                {events, frames}, return_when=asyncio.FIRST_COMPLETED
            )
            for task in done:
                task.result()
        finally:
            self.context.room.off("data_received", self.received)
            tasks = [
                task for task in (frames, events, self.turn, self.playback) if task
            ]
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            await audio.aclose()
            await stream.aclose()
            await self.source.aclose()


@server.rtc_session(agent_name="lootern-voice", on_request=accept)
async def entrypoint(context: JobContext) -> None:
    dispatch = Dispatch.model_validate_json(context.job.metadata)
    async with httpx.AsyncClient(timeout=httpx.Timeout(67, connect=3)) as client:
        session = Session(context, dispatch, client)
        disconnected = asyncio.Event()

        @context.room.on("participant_disconnected")
        def left(participant: rtc.RemoteParticipant) -> None:
            if participant.identity == dispatch.browser:
                disconnected.set()

        @context.room.on("disconnected")
        def room_closed(_reason: rtc.DisconnectReason) -> None:
            disconnected.set()

        running = None
        watcher = None
        try:
            await context.connect()
            participant = await asyncio.wait_for(
                context.wait_for_participant(identity=dispatch.browser), 120
            )
            running = asyncio.create_task(session.run(participant))
            watcher = asyncio.create_task(disconnected.wait())
            done, _ = await asyncio.wait(
                {running, watcher}, timeout=1680, return_when=asyncio.FIRST_COMPLETED
            )
            if running in done:
                running.result()
        finally:
            tasks = [task for task in (running, watcher) if task]
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            try:
                await client.delete(
                    f"{session.api}/api/conversations/{dispatch.conversation_id}/voice/{context.room.name}",
                    headers=session.authorization,
                    timeout=3,
                )
            except httpx.HTTPError:
                pass
            context.shutdown("Voice session closed")


if __name__ == "__main__":
    cli.run_app(server)
