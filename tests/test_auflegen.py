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
LIVEKIT = importlib.util.find_spec("livekit") is not None


class Govor:
    """Laufende Rede: endet nach ``dauer`` Sekunden; schreibt in ``ablauf`` mit."""

    def __init__(self, ablauf: list[str], dauer: float = 0.01) -> None:
        self.ablauf = ablauf
        self.dauer = dauer
        self._fertig = False

    def done(self) -> bool:
        return self._fertig

    async def wait_for_playout(self) -> None:
        await asyncio.sleep(self.dauer)
        self._fertig = True
        self.ablauf.append("abschied fertig")


class Reden:
    """Warteschlange: nach Ende einer Rede wird die nächste zur laufenden."""

    def __init__(self, ablauf: list[str], anzahl: int) -> None:
        self.ablauf = ablauf
        self._reden = [Govor(ablauf) for _ in range(anzahl)]

    def aktuell(self):
        for r in self._reden:
            if not r.done():
                return r
        return self._reden[-1]


@unittest.skipUnless(LIVEKIT, "LiveKit nicht installiert")
class Sicherheitsnetz(unittest.TestCase):
    def setUp(self):
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)

    def _lauf(self, store: FakeStore, ishod: str, govor=None, max_s: float = 1.0):
        from dinko_kampagne import agent as agent_modul

        ablauf: list[str] = [] if govor is None else govor.ablauf
        agent = agent_modul.DinkoKampagne(
            instructions="x", stanje=Stanje(REC, kandidat_govorio=True), store=store
        )
        context = mock.MagicMock()
        if isinstance(govor, Reden):
            type(context.session).current_speech = mock.PropertyMock(side_effect=govor.aktuell)
        else:
            context.session.current_speech = govor
        job = mock.MagicMock()
        job.shutdown.side_effect = lambda **kw: ablauf.append("job beendet")

        async def lauf():
            with mock.patch.object(agent_modul, "get_job_context", return_value=job), \
                    mock.patch.object(agent_modul, "PREKID_POSLIJE_ISHODA", 0.0), \
                    mock.patch.object(agent_modul, "PREKID_POSLIJE_GRESKE", 0.0), \
                    mock.patch.object(agent_modul, "GOVOR_MAX_S", max_s):
                await agent_modul.DinkoKampagne.record_outcome(agent, context, ishod=ishod)
                await agent._prekid

        asyncio.run(lauf())
        return job, context, ablauf

    def test_nach_ergebnis_wird_der_job_beendet(self):
        job, context, _ = self._lauf(FakeStore(), "nije_zainteresovan")
        job.shutdown.assert_called_once()
        context.session.shutdown.assert_not_called()

    def test_nach_schreibfehler_wird_der_job_beendet(self):
        job, context, _ = self._lauf(FakeStore(fehler=True), "nije_zainteresovan")
        job.shutdown.assert_called_once()
        context.session.shutdown.assert_not_called()

    def test_abschied_wird_erst_ausgespielt(self):
        govor = Govor([])
        _, _, ablauf = self._lauf(FakeStore(), "nije_zainteresovan", govor)
        self.assertEqual(ablauf, ["abschied fertig", "job beendet"])

    def test_wartende_rede_hinter_der_laufenden_wird_auch_ausgespielt(self):
        reden = Reden([], anzahl=2)
        _, _, ablauf = self._lauf(FakeStore(), "nije_zainteresovan", reden)
        self.assertEqual(ablauf, ["abschied fertig", "abschied fertig", "job beendet"])

    def test_haengende_rede_haelt_das_auflegen_nicht_auf(self):
        govor = Govor([], dauer=5.0)
        job, _, ablauf = self._lauf(FakeStore(), "nije_zainteresovan", govor, max_s=0.05)
        job.shutdown.assert_called_once()
        self.assertEqual(ablauf, ["job beendet"])


@unittest.skipUnless(LIVEKIT, "LiveKit nicht installiert")
class SessionEnde(unittest.TestCase):
    def test_session_ende_beendet_den_job(self):
        import dinko_kampagne_livekit as einstieg
        from dinko_kampagne.dialog import DialogProtokoll

        ctx = mock.MagicMock()
        kit = mock.MagicMock(enabled=False)
        kit.session_tags.return_value = []
        protokoll = DialogProtokoll()
        einstieg._session_zavrsena(
            ctx,
            mock.MagicMock(reason="participant_disconnected"),
            stanje=Stanje(REC, ishod="nije_zainteresovan"),
            kit=kit,
            protokoll=protokoll,
        )
        ctx.shutdown.assert_called_once_with(reason="session closed: participant_disconnected")
        self.assertTrue(protokoll.beendet)
        self.assertEqual(protokoll.abschluss["ishod"], "nije_zainteresovan")

    def test_close_handler_ruft_die_funktion(self):
        quelle = (ROOT / "dinko_kampagne_livekit.py").read_text(encoding="utf-8")
        kraj = quelle[quelle.index('@session.on("close")'):quelle.index("async def spremi_na_kraju")]
        self.assertIn("_session_zavrsena(ctx, ev,", kraj)


if __name__ == "__main__":
    unittest.main()
