# Voice in Lootern chat

Set `LOOTERN_VOICE_ENABLED=true` to show the voice controls. The setting defaults
to off. API startup validates `LOOTERN_VOICE_PUBLIC_URL` only when voice is enabled.
Hands-free voice also requires `LOOTERN_CONVERSATION_MEMORY=true`. The
composer microphone and the speaker buttons on completed replies also work in
independent chat. First-release speech uses English.

## Turn and audio ownership

The browser joins a private LiveKit room using a two-minute token with permission
to publish microphone audio and exchange room data. FastAPI checks the existing
conversation capability before dispatching the job. A separate, revocable
credential in the server-side dispatch binds the worker to that conversation.

Silero detects an utterance in the LiveKit job. The job asks the speech service
for a final transcript. The browser acknowledges the displayed transcript with
its current conversation revision. The worker then submits that transcript and
its original submission ID to `POST /api/chat`. The route applies the same
access, rate, reservation, admission, revision, replay, deadline and commit logic
as it does for typed questions. The API owns the process-local `BoundedSaver`,
a bounded LangGraph in-memory checkpointer. Keep the API at one worker and one
replica with this configuration.

The official LiveKit LangGraph adapter invokes a graph and streams its output
to TTS. Lootern needs the API's reservation and commit before TTS. The worker
therefore has no graph, database access, provider key, or checkpointer.
[LiveKit's LangGraph adapter](https://docs.livekit.io/agents/models/llm/langchain/)

After the API settles a turn, the browser reads the authorized snapshot. The
existing UI renders the answer, tables, citations and any pending questionnaire.
Use the questionnaire to answer or cancel a clarification. The room closes when
a questionnaire appears. For a committed answer, Kokoro speaks the Markdown
prose and link labels. Table cells, code blocks and URL destinations stay in the
UI.

Speech detected during playback cancels synthesis playback and clears the local
audio source queue. The committed reply remains visible. The room waits for a
running turn before starting another. When you stop voice during a turn, the
worker closes the HTTP connection, the API finishes cancellation cleanup, and the
browser refreshes the conversation before enabling another send. When the
connection is lost, use **Refresh conversation** if the turn has yet to settle.
If speech fails after a commit, the chat still shows the answer.

Start voice shows a floating orb above the composer. Messages scroll behind
the orb, with extra space at the end so the last reply can clear it. Grammar
review opens in front of the orb. The yellow voice button becomes an X that
ends the session.

Dictation records up to 19 seconds and shows a waveform from the recording
stream in the composer. It inserts the transcript at the current CodeMirror
cursor and leaves Send to the user. Cancel discards the recording or pending
transcript. Read aloud streams speech for each completed reply as the speech
service generates it. Starting another audio feature releases the prior
microphone or playback.

## Download the models

Run these commands from the repository root. Choose a directory outside Git.
The example uses Faster-Whisper `small` with CPU INT8, one inference thread,
beam size 1 and one model worker. Set `LOOTERN_SPEECH_CPU_THREADS=2` to use two
inference threads. Kokoro uses the 82M v1.0 INT8 export,
`af_heart`, and ONNX Runtime 1.23.2 with `CPUExecutionProvider`.

```sh
export LOOTERN_VOICE_MODEL_DIRECTORY="$PWD/.tools/voice-models"
mkdir -p "$LOOTERN_VOICE_MODEL_DIRECTORY"
uv sync --project apps/voice --locked --python 3.12
uv run --project apps/voice --locked python -c \
  'import os; from faster_whisper.utils import download_model; download_model("small", output_dir=os.environ["LOOTERN_VOICE_MODEL_DIRECTORY"] + "/whisper-small")'

voice_assets=https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0
curl -fL "$voice_assets/kokoro-v1.0.int8.onnx" -o "$LOOTERN_VOICE_MODEL_DIRECTORY/kokoro-v1.0.int8.onnx"
curl -fL "$voice_assets/voices-v1.0.bin" -o "$LOOTERN_VOICE_MODEL_DIRECTORY/voices-v1.0.bin"
```

For a different small CTranslate2 Whisper export, point `LOOTERN_WHISPER_MODEL`
at its local directory. The inference service loads models once at startup and
performs a short CPU synthesis before reporting healthy. No runtime downloads
are needed. Keep the model and voice files readable by UID 10001 for Compose.
[Faster-Whisper](https://github.com/SYSTRAN/faster-whisper) and
[Kokoro model release](https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.0).

## Run locally

Use the existing database and chat setup. If you previously ran LiveKit, speech,
or the voice worker separately, stop those instances before starting the Compose
services. The `voice-local` profile starts LiveKit with its development key
`devkey` and secret `secret`. Docker publishes signaling and media on loopback.
The application and worker reach LiveKit by its Compose service name.

```sh
export LOOTERN_VOICE_ENABLED=true
docker compose -f compose.yaml -f compose.voice.yaml \
  --profile app --profile voice --profile voice-local up -d --build --wait
```

Open Lootern on `http://127.0.0.1:8080` or the configured `APP_PORT`. Compose
waits for the speech models to load and the worker to register before starting
the app. Keep `LOOTERN_VOICE_MODEL_DIRECTORY` pointed at your downloaded models.

### Use with `pnpm dev` on Docker Desktop

Run only the Compose voice services and point the worker at the host API.
The Vite page continues to use `http://127.0.0.1:5173`.

```sh
export LOOTERN_VOICE_COMPOSE_CHAT_URL=http://host.docker.internal:8000
docker compose -f compose.yaml -f compose.voice.yaml \
  --profile voice --profile voice-local up -d --build --wait voice-agent
```

Add these values to the existing local `.env` and run `pnpm dev`. The host API
uses `http://127.0.0.1:8091` for speech by default.

```dotenv
LOOTERN_CONVERSATION_MEMORY=true
LOOTERN_VOICE_ENABLED=true
LOOTERN_VOICE_LIVEKIT_URL=http://127.0.0.1:7880
LOOTERN_VOICE_PUBLIC_URL=ws://127.0.0.1:7880
LOOTERN_VOICE_API_KEY=devkey
LOOTERN_VOICE_API_SECRET=secret
```

## Deploy

Point `LOOTERN_VOICE_COMPOSE_LIVEKIT_URL` at a private or otherwise trusted LiveKit
endpoint reachable by the API and worker. Point `LOOTERN_VOICE_PUBLIC_URL` at the
browser-facing `wss://` origin. Serve Lootern over HTTPS so browsers allow mic
access. Configure LiveKit's media ports or TURN for the users' networks. Set
`LIVEKIT_API_KEY` and `LIVEKIT_API_SECRET` in the Compose environment using
deployment secrets. Enable `LOOTERN_VOICE_ENABLED` for the deployment. The
browser receives the room token only.
[LiveKit local server](https://docs.livekit.io/transport/self-hosting/local/) and
[LiveKit firewall and ports](https://docs.livekit.io/transport/self-hosting/ports-firewall/).

```sh
docker compose -f compose.yaml -f compose.voice.yaml --profile app --profile voice \
  up -d --build --wait app
```

The API retains its 512 MiB limit. The speech container has a 1,792 MiB limit
and two CPUs. It admits two requests across the features, serializes inference
per model, and bounds audio input size and decoded duration. The LiveKit worker
has a 768 MiB container limit and one CPU. It prewarms up to two Silero job
processes and reduces the idle pool as jobs become active. Each job process
has a 256 MiB worker memory limit. The API admits up to two sessions per instance and one per conversation.
Set `LOOTERN_VOICE_MAX_SESSIONS=1` for a one-session deployment. Speech is
reachable on the Compose network and on host loopback. Expose LiveKit's
signaling and media ports per its deployment configuration.

The voice project locks for Python 3.11–3.13 on macOS and Linux, including
WSL 2's Linux userspace. The documented runtime and container use Python 3.12.
The pinned CTranslate2 and ONNX Runtime publish Python 3.12 wheels for arm64 and
x86-64 on macOS and Linux. ONNX Runtime's macOS wheels require macOS 13 or later.
CTranslate2's prebuilt x86-64 CPU runtime requires SSE 4.1.
[ONNX Runtime wheels](https://pypi.org/project/onnxruntime/1.23.2/#files) and
[CTranslate2 hardware support](https://opennmt.net/CTranslate2/hardware_support.html).

## Verify

Run `uv run --locked pytest tests/test_voice.py` for authorization, replay,
reservation and failure checks. `pnpm test:browser` includes the dictation and
read-aloud checks against the synthetic browser fixture.

For a live smoke test, type a question. Start voice and ask a follow-up once
the orb switches to listening. While the assistant is speaking, ask another
follow-up and verify that playback stops. Close the orb view with the X. Verify
that both completed voice replies are in the original thread, then send another
typed question. Reload the tab and verify the four question-answer pairs each
appear once. Use a question sequence that completes without clarification. To check
clarification separately, trigger the existing questionnaire in voice mode and
complete it using the form.

The automated live version uses actual browser WebRTC with fixture audio sent
to the microphone track. For deterministic fixtures, ask the local speech
service for two spoken questions:

```sh
curl -f --data-binary 'Which games have the best reviews?' \
  http://127.0.0.1:8091/speak -o /tmp/lootern-followup.wav
curl -f --data-binary 'Which of those games run on Linux?' \
  http://127.0.0.1:8091/speak -o /tmp/lootern-interrupt.wav
LOOTERN_TEST_URL=http://127.0.0.1:8000 \
LOOTERN_VOICE_SMOKE_WAV=/tmp/lootern-followup.wav \
LOOTERN_VOICE_INTERRUPT_WAV=/tmp/lootern-interrupt.wav \
pnpm --filter @lootern/web exec playwright test voice-live.spec.ts --project=desktop
```

Use `LOOTERN_VOICE_SMOKE_SESSIONS=2` for simultaneous rooms. For this local
benchmark, raise the test rate limit so both browser contexts can share the same
loopback IP. Record `voice_first_audio` from the worker log and sample memory
for the API, agent parent and job processes, and speech service. The worker
reports time from the VAD end event to the first audio frame handed to the
WebRTC audio source. That measurement excludes VAD's configured 450 ms trailing
silence and the browser's network jitter and playback buffer.

## Measurements on Apple M2

The smoke test ran on an 8-core Apple M2 with 8 GiB RAM. The browser, API, agent
and speech service ran on macOS arm64 with Python 3.12.3 for the Python
processes. LiveKit 1.13.11 ran in Docker Desktop. Speech used Faster-Whisper
`small` CPU INT8, beam size 1, and Kokoro v1.0 INT8 `af_heart` on ONNX Runtime
1.23.2. The speech service used two inference threads. Silero used a 450 ms
end-of-speech silence window.

| Active rooms | Speech end to decoded browser audio | API peak RSS | Agent and job peak RSS | Speech peak RSS | Combined peak RSS |
| --- | --- | --- | --- | --- | --- |
| 1 | 8.27 s | 68 MiB | 276 MiB | 850 MiB | 983 MiB |
| 2 | 9.93 s and 14.73 s | 53 MiB | 194 MiB | 636 MiB | 782 MiB |

The browser measured from the end of the injected WAV to its first decoded
non-silent sample. The worker measured 7.60 s for one room and 9.27 s and 14.05 s
for the two-room run. RSS was sampled every 250 ms. The combined column is the
largest sum in a single sample, including idle and active agent processes. It
excludes Chromium and the LiveKit container. The idle worker and prewarmed jobs
used 261 MiB RSS before the first room opened. The second run reused the warm
speech process. These are observations from two sequential runs on one host.

The smoke test used actual LiveKit transport, Silero, Faster-Whisper and Kokoro,
with deterministic text answers inside the same Lootern turn path. Both runs
verified four distinct committed turns per room. Live Gemini and database
latency, production network conditions, and native x86-64 and WSL 2 performance
were outside this measurement.

The built Linux arm64 image reported ONNX Runtime 1.23.2 and
`CPUExecutionProvider`. It completed overlapping transcription and synthesis
with the default one-thread setting. Its cgroup peaked at 1,411 MiB under the
1,792 MiB speech cap, with no memory limit or OOM events. This probe measured
the speech container alone.
