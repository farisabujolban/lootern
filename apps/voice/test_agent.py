import json
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

import httpx
from agent import Dispatch, Session


class TranscriptReceiptTest(IsolatedAsyncioTestCase):
    async def test_missing_receipt_settles_the_transcript_without_calling_chat(self):
        context = Mock()
        publish = AsyncMock()
        context.room.local_participant.publish_data = publish
        dispatch = Dispatch(
            conversation_id="conversation",
            browser="browser",
            worker="worker",
            proof="proof",
        )
        transcribe = Mock(
            return_value=httpx.Response(200, json={"transcript": "Compare games"})
        )

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(transcribe)
        ) as client:
            with patch("agent.rtc.AudioSource"):
                session = Session(context, dispatch, client)
            await session.submit([], 0, 0)

        events = [json.loads(call.args[0]) for call in publish.await_args_list]
        self.assertEqual(
            [event["kind"] for event in events],
            ["transcribing", "transcript", "settled", "listening"],
        )
        self.assertEqual(events[2]["submission_id"], events[1]["submission_id"])
        self.assertIn("timed out", events[2]["message"])
        self.assertIsNone(session.receipt)
        self.assertEqual(
            [call.args[0].url.path for call in transcribe.call_args_list],
            ["/transcribe"],
        )
