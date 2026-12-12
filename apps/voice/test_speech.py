import asyncio
from unittest import IsolatedAsyncioTestCase
from unittest.mock import Mock, patch

import httpx
from speech import Models, app
from starlette.requests import ClientDisconnect


class SpeechAdmissionTest(IsolatedAsyncioTestCase):
    def setUp(self):
        self.models = Models.__new__(Models)
        self.models.active = 0
        self.models.tts_lock = asyncio.Lock()
        self.synthesize = Mock(return_value=b"\x01\x00")
        self.models.synthesize = self.synthesize
        self.enterContext(patch.object(app.state, "models", self.models, create=True))

    async def test_streams_hold_capacity_from_response_start_to_completion(self):
        started = asyncio.Queue()
        release = asyncio.Event()

        async def pause_after_headers(scope, receive, send):
            async def send_with_pause(message):
                await send(message)
                if message["type"] == "http.response.start":
                    started.put_nowait(message["status"])
                    await release.wait()

            await app(scope, receive, send_with_pause)

        async with (
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=pause_after_headers),
                base_url="http://speech",
            ) as streaming,
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://speech"
            ) as client,
        ):
            streams = [
                asyncio.create_task(
                    streaming.post("/speak?stream=true", content="Read aloud.")
                )
                for _ in range(2)
            ]
            try:
                for _ in streams:
                    self.assertEqual(await asyncio.wait_for(started.get(), 3), 200)

                busy = await asyncio.wait_for(
                    client.post("/speak?stream=true", content="Try again."), 3
                )
                self.assertEqual(busy.status_code, 429)
                self.assertEqual(busy.json(), {"detail": "Speech is busy"})
                self.synthesize.assert_not_called()
            finally:
                release.set()
                results = await asyncio.gather(*streams)

            for response in results:
                self.assertEqual(response.content, b"\x01\x00")
            self.assertEqual(self.models.active, 0)
            retry = await client.post("/speak?stream=true", content="Try again.")
            self.assertEqual(retry.status_code, 200)
            self.assertEqual(retry.content, b"\x01\x00")

    async def test_stream_releases_capacity_on_disconnect(self):
        async def disconnect_during_audio(scope, receive, send):
            scope["asgi"]["spec_version"] = "2.4"

            async def send_until_disconnect(message):
                if message["type"] == "http.response.body" and message["more_body"]:
                    self.assertEqual(self.models.active, 1)
                    raise OSError("Client disconnected")
                await send(message)

            await app(scope, receive, send_until_disconnect)

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=disconnect_during_audio),
            base_url="http://speech",
        ) as client:
            with self.assertRaises(ClientDisconnect):
                await client.post("/speak?stream=true", content="Read aloud.")

        self.assertEqual(self.models.active, 0)
