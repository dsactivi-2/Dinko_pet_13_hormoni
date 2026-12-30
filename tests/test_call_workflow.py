"""Offline integration of the campaign entrypoints and the handoff to n8n."""
import importlib
import os
import unittest
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

RECORD = "recAAAAAAAAAAAAAA"


class CallWorkflow(unittest.IsolatedAsyncioTestCase):
    async def simulate(self, name, blocked=False):
        entry = importlib.import_module(name + "_kampagne_livekit")
        store_type = importlib.import_module(name + "_kampagne.airtable").FakeStore
        store = store_type({entry.F.DNC: blocked})
        ctx = MagicMock()
        ctx.job.metadata = '{"record_id": "' + RECORD + '"}'
        ctx.room.name = "offline-test"
        ctx.connect = AsyncMock()
        ctx.delete_room = AsyncMock()
        callbacks = []
        ctx.add_shutdown_callback.side_effect = callbacks.append
        handlers = {}
        session = MagicMock()
        session.on.side_effect = lambda event: lambda handler: handlers.setdefault(event, handler)
        session.start = AsyncMock()
        session.history.items = [SimpleNamespace(role="user", text_content="Test")]
        detector = AsyncMock()
        detector.__aenter__.return_value.execute.return_value = SimpleNamespace(category="human", reason="")
        with ExitStack() as stack:
            stack.enter_context(patch.dict(os.environ, {
                "DINKO_HORMONES": "false", "DINKO_MAX_CALL_S": "0",
                "DINKO_GREETING_FALLBACK_S": "0",
            }))
            for key, value in (("AirtableStore", store), ("AgentSession", session),
                               ("AMD", detector), ("GPTLiveModel", MagicMock()),
                               ("setup_langfuse", None)):
                stack.enter_context(patch.object(entry, key, return_value=value))
            stack.enter_context(patch.object(entry.silero.VAD, "load"))
            upload = stack.enter_context(patch.object(entry.r2, "stavi", new_callable=AsyncMock))
            upload.return_value = "https://example.invalid/transcript"
            await entry.entrypoint(ctx)
            if blocked:
                ctx.shutdown.assert_called_once_with(reason="do not call")
                ctx.delete_room.assert_awaited_once()
                session.start.assert_not_awaited()
                self.assertFalse(store.aenderungen)
                return

            ctx.connect.assert_awaited_once()
            agent = session.start.await_args.kwargs["agent"]
            await agent.record_outcome(SimpleNamespace(session=session), ishod="interes_u_toku")
            self.assertEqual(store.fields[entry.F.ISHOD], "interes_u_toku")
            self.assertNotIn(entry.F.DINKO_STATUS, store.fields)
            handlers["close"](SimpleNamespace(reason="participant_disconnected"))
            ctx.shutdown.assert_called_once()
            for callback in callbacks:
                await callback()
            self.assertEqual(store.fields[entry.F.DINKO_STATUS], "razgovor obavljen")
            self.assertEqual(store.fields[entry.F.LINK_TRANSKRIPT], upload.return_value)
            self.assertEqual(upload.await_args.args[1], "Kandidat: Test")
            ctx.delete_room.assert_awaited_once()

    async def test_interesse_bis_zur_uebergabe(self):
        for name in ("dinko", "lejla"):
            with self.subTest(agent=name):
                await self.simulate(name)

    async def test_anrufverbot_stoppt_vor_sessionstart(self):
        for name in ("dinko", "lejla"):
            with self.subTest(agent=name):
                await self.simulate(name, blocked=True)
