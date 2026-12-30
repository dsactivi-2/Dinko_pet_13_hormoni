"""Tests zu den geprüften Graphify-Befunden (PR #13, 15.12.2026), für Lejla V2 (Dinko und Lejla: test_graphify_befunde.py, PR #14).

Ausführen:  python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import asyncio
import importlib
import importlib.util
import sys
import types
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

PAKETE = ("lejla_v2_kampagne",)
REC = "recAAAAAAAAAAAAAA"


def _vorhanden(modul: str) -> bool:
    """find_spec für Untermodule wirft, wenn das Elternpaket fehlt; dann gilt „nicht vorhanden“."""
    try:
        return importlib.util.find_spec(modul) is not None
    except ModuleNotFoundError:
        return False


def _modul(paket: str, name: str):
    return importlib.import_module(f"{paket}.{name}")


class Stille(unittest.TestCase):
    def test_alte_nachfrage_legt_nicht_auf(self):
        """Nach Antwort und neuer Stille entscheidet nur die neue Nachfrage über das Auflegen."""
        for paket in PAKETE:
            with self.subTest(paket=paket):
                Tisina = _modul(paket, "tisina").Tisina

                async def lauf():
                    log: list[str] = []
                    tore: list[asyncio.Event] = []

                    async def nachfragen() -> None:
                        log.append("nachfrage")

                    async def sleep(_s: float) -> None:
                        tor = asyncio.Event()
                        tore.append(tor)
                        await tor.wait()

                    t = Tisina(
                        nachfragen=nachfragen,
                        auflegen=lambda g: log.append("auflegen:" + g),
                        sleep=sleep,
                    )
                    t.aktiviere()
                    erste = t.user_state("away")
                    await asyncio.sleep(0)
                    t.user_state("speaking")
                    zweite = t.user_state("away")
                    await asyncio.sleep(0)
                    tore[0].set()  # Wartezeit der ersten Nachfrage ist um
                    await erste
                    nach_erster = list(log)
                    tore[1].set()  # Wartezeit der zweiten Nachfrage ist um, weiter still
                    await zweite
                    return nach_erster, log

                nach_erster, log = asyncio.run(lauf())
                self.assertEqual(nach_erster, ["nachfrage", "nachfrage"])
                self.assertEqual(log, ["nachfrage", "nachfrage", "auflegen:silence"])


class Kontekst(unittest.TestCase):
    def test_nachname_aus_vollem_namen_bei_gesetztem_vornamen(self):
        for paket in PAKETE:
            with self.subTest(paket=paket):
                prompts = _modul(paket, "prompts")
                F = _modul(paket, "config").F
                TZ = _modul(paket, "config").TZ
                ctx = prompts.kontekst(
                    {F.IME: "Amir", F.IME_PREZIME: "Amir Hodžić"}, datetime(2026, 11, 16, 10, tzinfo=TZ)
                )
                self.assertEqual(ctx["kandidat"]["ime"], "Amir")
                self.assertEqual(ctx["kandidat"]["prezime"], "Hodžić")
                fremd = prompts.kontekst(
                    {F.IME: "Amir", F.IME_PREZIME: "Selma Begić"}, datetime(2026, 11, 16, 10, tzinfo=TZ)
                )
                mehrteilig = prompts.kontekst(
                    {F.IME: "Ana Maria", F.IME_PREZIME: "Ana Maria Marić"}, datetime(2026, 11, 16, 10, tzinfo=TZ)
                )
                self.assertEqual(mehrteilig["kandidat"]["prezime"], "Marić")
                kvacice = prompts.kontekst(
                    {F.IME: "Semsa", F.IME_PREZIME: "Šemsa Hodžić"}, datetime(2026, 11, 16, 10, tzinfo=TZ)
                )
                self.assertEqual(kvacice["kandidat"]["prezime"], "Hodžić")
                self.assertEqual(fremd["kandidat"]["prezime"], "")


class Ishod(unittest.TestCase):
    def test_ersatztext_ohne_ueberfluessige_leerzeichen(self):
        for paket in PAKETE:
            with self.subTest(paket=paket):
                ishod = _modul(paket, "ishod")
                config = _modul(paket, "config")
                polja, _, _ = ishod.obradi_ishod(
                    ishod.Stanje(REC),
                    datetime(2026, 11, 16, 10, tzinfo=config.TZ),
                    ishod="zainteresovan_moze",
                    zeljeni_dan=" sutra ",
                    zeljeni_sat=" 10:00 ",
                )
                self.assertEqual(polja[config.F.ZELJENI_TEKST], "sutra 10:00")


class Langfuse(unittest.TestCase):
    TELEFON = "+387 61 123 456"

    def _span(self):
        return types.SimpleNamespace(
            name="anderer_span",
            attributes={"lk.pii.response.text": f"Zovi me na {self.TELEFON}"},
            events=(),
            end_time=0,
        )

    def test_maskiert_auch_ohne_inhalte(self):
        if not _vorhanden("opentelemetry"):
            self.skipTest("opentelemetry nicht installiert")
        for paket in PAKETE:
            with self.subTest(paket=paket):
                dialog = _modul(paket, "dialog")
                span = self._span()
                dialog.LangfuseDialogProzessor(inhalte=False)._on_end(span)
                self.assertIn("lk.pii.response.text", span._attributes)  # vom Prozessor neu gebunden
                self.assertNotIn(self.TELEFON, str(span._attributes))

    def test_maskiert_auch_wenn_redaction_pruefung_ausfaellt(self):
        if not _vorhanden("opentelemetry"):
            self.skipTest("opentelemetry nicht installiert")
        from unittest import mock

        for paket in PAKETE:
            with self.subTest(paket=paket):
                dialog = _modul(paket, "dialog")
                span = self._span()
                # Import der LiveKit-Prüfung schlägt fehl → _redaction_aktiv fällt auf „aktiv“ zurück
                with mock.patch.dict(sys.modules, {"livekit.agents.telemetry.utils": None}):
                    self.assertTrue(dialog._redaction_aktiv({}))
                    dialog.LangfuseDialogProzessor(inhalte=True)._on_end(span)
                self.assertIn("lk.pii.response.text", span._attributes)  # vom Prozessor neu gebunden
                self.assertNotIn(self.TELEFON, str(span._attributes))


class Auflegen(unittest.TestCase):
    def test_spaeteres_offenes_ergebnis_bricht_geplantes_auflegen_ab(self):
        if not _vorhanden("livekit.agents"):
            self.skipTest("livekit-agents nicht installiert")
        from unittest import mock

        for paket in PAKETE:
            with self.subTest(paket=paket):
                agent_mod = _modul(paket, "agent")
                ishod = _modul(paket, "ishod")
                config = _modul(paket, "config")
                FakeStore = _modul(paket, "airtable").FakeStore

                async def lauf():
                    agent = agent_mod.DinkoKampagne(
                        instructions="x", stanje=ishod.Stanje(REC), store=FakeStore()
                    )
                    beendet: list[bool] = []
                    ctx = types.SimpleNamespace(
                        session=types.SimpleNamespace(shutdown=lambda drain=True: beendet.append(True))
                    )
                    jetzt = datetime(2026, 11, 16, 10, tzinfo=config.TZ)
                    with mock.patch.object(agent_mod.zeit, "sada", return_value=jetzt), \
                         mock.patch.object(agent_mod, "PREKID_POSLIJE_ISHODA", 0.05):
                        await agent.record_outcome(ctx, ishod="zainteresovan_moze")
                        self.assertIsNotNone(agent._prekid)
                        # Wunschzeit außerhalb der Anrufzeiten: Ergebnis bleibt offen, weiterreden
                        await agent.record_outcome(
                            ctx, ishod="zainteresovan_moze", zeljeni_dan="sutra", zeljeni_sat="23:00"
                        )
                        await asyncio.sleep(0.1)
                    return beendet

                self.assertEqual(asyncio.run(lauf()), [])

    def test_auflegen_loest_waehrend_des_schreibens_nicht_aus(self):
        if not _vorhanden("livekit.agents"):
            self.skipTest("livekit-agents nicht installiert")
        from unittest import mock

        for paket in PAKETE:
            with self.subTest(paket=paket):
                agent_mod = _modul(paket, "agent")
                ishod = _modul(paket, "ishod")
                config = _modul(paket, "config")
                FakeStore = _modul(paket, "airtable").FakeStore

                class LangsamerStore(FakeStore):
                    langsam = False

                    async def azuriraj(self, record_id, fields):
                        if self.langsam:
                            await asyncio.sleep(0.1)  # länger als die Restzeit bis zum Auflegen
                        await super().azuriraj(record_id, fields)

                async def lauf():
                    store = LangsamerStore()
                    agent = agent_mod.DinkoKampagne(instructions="x", stanje=ishod.Stanje(REC), store=store)
                    beendet: list[bool] = []
                    ctx = types.SimpleNamespace(
                        session=types.SimpleNamespace(shutdown=lambda drain=True: beendet.append(True))
                    )
                    jetzt = datetime(2026, 11, 16, 10, tzinfo=config.TZ)
                    with mock.patch.object(agent_mod.zeit, "sada", return_value=jetzt), \
                         mock.patch.object(agent_mod, "PREKID_POSLIJE_ISHODA", 0.05):
                        await agent.record_outcome(ctx, ishod="zainteresovan_moze")
                        store.langsam = True
                        await agent.record_outcome(
                            ctx, ishod="zainteresovan_moze", zeljeni_dan="sutra", zeljeni_sat="23:00"
                        )
                        await asyncio.sleep(0.1)
                    return beendet

                self.assertEqual(asyncio.run(lauf()), [])


if __name__ == "__main__":
    unittest.main()
