"""Das Sicherheitsnetz „auflegen ohne end_call“ beendet den Job, nicht nur die Session.

Code-Review 17.12.2026, Befund 4. LiveKit-Doku „Job lifecycle“ (gelesen 17.12.2026):
Shutdown-Callbacks laufen erst, wenn der Job endet; ``session.shutdown()`` allein lässt die
Leitung offen.
"""

from __future__ import annotations

import asyncio
import importlib.util
import logging
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dinko_kampagne.airtable import FakeStore  # noqa: E402
from dinko_kampagne.ishod import Stanje  # noqa: E402

REC = "recAAAAAAAAAAAAAA"


@unittest.skipUnless(importlib.util.find_spec("livekit"), "LiveKit nicht installiert")
class Sicherheitsnetz(unittest.TestCase):
    def setUp(self):
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)

    def _lauf(self, store: FakeStore, ishod: str):
        from dinko_kampagne import agent as agent_modul

        st = Stanje(REC, kandidat_govorio=True)
        agent = agent_modul.DinkoKampagne(instructions="x", stanje=st, store=store)
        context = mock.MagicMock()
        job = mock.MagicMock()

        async def lauf():
            with mock.patch.object(agent_modul, "get_job_context", return_value=job), \
                    mock.patch.object(agent_modul.asyncio, "sleep", new=_sofort):
                await agent_modul.DinkoKampagne.record_outcome(agent, context, ishod=ishod)
                await agent._prekid

        asyncio.run(lauf())
        return job, context

    def test_nach_ergebnis_wird_der_job_beendet(self):
        job, context = self._lauf(FakeStore(), "nije_zainteresovan")
        job.shutdown.assert_called_once()
        context.session.shutdown.assert_not_called()

    def test_nach_schreibfehler_wird_der_job_beendet(self):
        job, context = self._lauf(FakeStore(fehler=True), "nije_zainteresovan")
        job.shutdown.assert_called_once()
        context.session.shutdown.assert_not_called()


async def _sofort(_s: float) -> None:
    return None


class Einstieg(unittest.TestCase):
    def test_session_ende_beendet_den_job(self):
        quelle = (ROOT / "dinko_kampagne_livekit.py").read_text(encoding="utf-8")
        kraj = quelle[quelle.index('@session.on("close")'):quelle.index("async def spremi_na_kraju")]
        self.assertIn("ctx.shutdown(", kraj)


if __name__ == "__main__":
    unittest.main()
