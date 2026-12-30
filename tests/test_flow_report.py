"""Check how the report separates normal calls and event handlers."""
import unittest

from scripts.describe_calls import describe


class FlowReport(unittest.TestCase):
    def test_nested_callback_is_only_listed_in_its_own_section(self):
        source = """async def entrypoint(ctx):
    await store.ucitaj(record_id)
    async def close():
        ctx.shutdown(reason='voicemail')
"""
        entry = "\n".join(describe(source, "entry.py", "abc", [("entrypoint", "Start")]))
        close = "\n".join(describe(source, "entry.py", "abc", [("close", "Ende")]))
        self.assertIn("Airtable", entry)
        self.assertIn("entry.py#L2", entry)
        self.assertNotIn("Anrufbeantworter", entry)
        self.assertIn("Anrufbeantworter", close)
        self.assertIn("entry.py#L4", close)
