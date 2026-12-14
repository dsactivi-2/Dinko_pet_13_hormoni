"""Tests der Dinko-Kampagne. Nur Standardbibliothek; die LiveKit-Tests werden übersprungen,
wenn die LiveKit-Pakete nicht installiert sind.

Ausführen:  python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import re
import sys
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dinko_kampagne import prompts, zeit  # noqa: E402
from dinko_kampagne.airtable import FakeStore, gueltige_record_id  # noqa: E402
from dinko_kampagne.config import CAMPAIGN, PITANJA, PITANJE_VOZACKA, TZ, F  # noqa: E402
from dinko_kampagne.ishod import Stanje, obradi_ishod, zavrsna_polja  # noqa: E402
from dinko_kampagne.tisina import Tisina  # noqa: E402

REC = "recAAAAAAAAAAAAAA"


def am(tag: int, h: int = 10, m: int = 0) -> datetime:
    return datetime(2026, 11, tag, h, m, tzinfo=TZ)


class Zeit(unittest.TestCase):
    def test_casting_phrase_nach_anruftag(self):
        rest = "u srijedu, osamnaestog novembra, u Bihaću"
        self.assertEqual(zeit.casting_phrase(am(16)), f"prekosutra, {rest}")
        self.assertEqual(zeit.casting_phrase(am(17)), f"sutra, {rest}")
        self.assertEqual(zeit.casting_phrase(am(10)), rest)

    def test_casting_vorbei(self):
        self.assertFalse(zeit.casting_passed(am(16)))
        self.assertFalse(zeit.casting_passed(am(17, 19, 30)))
        self.assertTrue(zeit.casting_passed(am(18, 8)))
        self.assertTrue(zeit.casting_passed(am(19)))

    def test_spaetester_rueckruf(self):
        self.assertEqual(
            zeit.callback_deadline_phrase(am(16)), "sutra, u utorak, do pola osam navečer"
        )
        self.assertEqual(
            zeit.callback_deadline_phrase(am(17)), "danas do pola osam navečer"
        )
        self.assertEqual(zeit.callback_deadline_phrase(am(17, 20)), "")

    def test_zahlwoerter(self):
        self.assertEqual(zeit.redni_dan(1), "prvog")
        self.assertEqual(zeit.redni_dan(18), "osamnaestog")
        self.assertEqual(zeit.redni_dan(21), "dvadeset prvog")
        self.assertEqual(zeit.redni_dan(30), "tridesetog")
        self.assertEqual(zeit.redni_dan(31), "trideset prvog")
        self.assertEqual(zeit.sat_rijecima(19, 30), "pola osam navečer")
        self.assertEqual(zeit.sat_rijecima(10, 0), "deset ujutro")
        self.assertEqual(zeit.sat_rijecima(12, 30), "pola jedan popodne")
        self.assertEqual(zeit.sat_rijecima(12, 0), "podne")

    def test_wunschzeit(self):
        now = am(16, 15)
        self.assertEqual(zeit.zeljeno_vrijeme("sutra", "10", now), am(17, 10))
        self.assertEqual(zeit.zeljeno_vrijeme("u utorak", "10:30", now), am(17, 10, 30))
        self.assertEqual(zeit.zeljeno_vrijeme("Danas", "17h", now), am(16, 17))
        self.assertEqual(zeit.zeljeno_vrijeme("četvrtak", "9.15", now), am(19, 9, 15))
        self.assertEqual(zeit.zeljeno_vrijeme("2026-11-17", "14", now), am(17, 14))
        self.assertIsNone(zeit.zeljeno_vrijeme("uskoro", "10", now))
        self.assertIsNone(zeit.zeljeno_vrijeme("sutra", "popodne", now))
        self.assertIsNone(zeit.zeljeno_vrijeme("sutra", "25", now))

    def test_wunschzeit_pruefung(self):
        now = am(16, 15)
        self.assertEqual(zeit.provjeri_zeljeno(am(17, 10), now), "ok")
        self.assertEqual(zeit.provjeri_zeljeno(am(17, 19, 30), now), "ok")
        self.assertEqual(zeit.provjeri_zeljeno(am(16, 9), now), "proslo")
        self.assertEqual(zeit.provjeri_zeljeno(am(17, 21), now), "poslije_roka")
        self.assertEqual(zeit.provjeri_zeljeno(am(18, 10), now), "poslije_roka")
        self.assertEqual(zeit.provjeri_zeljeno(am(17, 8), now), "van_vremena")


class Ishod(unittest.TestCase):
    def test_interesse_sofort(self):
        polja, poruka, offen = obradi_ishod(Stanje(REC), am(16), ishod="interes_u_toku")
        self.assertEqual(polja, {F.ISHOD: "interes_u_toku"})
        self.assertEqual(poruka, "Zabilježeno.")
        self.assertFalse(offen)

    def test_abschluss_mit_antworten(self):
        polja, _, offen = obradi_ishod(
            Stanje(REC),
            am(16),
            ishod="zainteresovan_moze",
            moze_na_casting="da",
            odgovori="  bagerista, pet godina; B i C  ",
            napomena_za_kolegu="Zvati odmah.",
        )
        self.assertEqual(polja[F.ISHOD], "zainteresovan_moze")
        self.assertEqual(polja[F.MOZE_NA_CASTING], "da")
        self.assertEqual(polja[F.ODGOVORI], "bagerista, pet godina; B i C")
        self.assertEqual(polja[F.NAPOMENA], "Zvati odmah.")
        self.assertNotIn(F.ZELJENI_VRIJEME, polja)
        self.assertFalse(offen)

    def test_wunschzeit_gueltig(self):
        polja, _, offen = obradi_ishod(
            Stanje(REC),
            am(16, 15),
            ishod="zainteresovan_moze",
            zeljeni_poziv="sutra u deset",
            zeljeni_dan="sutra",
            zeljeni_sat="10:00",
        )
        self.assertEqual(polja[F.ZELJENI_TEKST], "sutra u deset")
        self.assertEqual(polja[F.ZELJENI_VRIJEME], "2026-11-17T10:00+01:00")
        self.assertFalse(offen)

    def test_wunschzeit_nach_dem_casting(self):
        polja, poruka, offen = obradi_ishod(
            Stanje(REC),
            am(16, 15),
            ishod="zainteresovan_moze",
            zeljeni_poziv="u četvrtak u deset",
            zeljeni_dan="četvrtak",
            zeljeni_sat="10",
        )
        self.assertNotIn(F.ZELJENI_VRIJEME, polja)
        self.assertIn("sutra, u utorak, do pola osam navečer", poruka)
        self.assertTrue(offen)

    def test_wunschzeit_ausserhalb_der_zeiten(self):
        _, poruka, offen = obradi_ishod(
            Stanje(REC), am(16, 15), ishod="kasniji_poziv", zeljeni_dan="sutra", zeljeni_sat="7"
        )
        self.assertIn("između devet ujutro i pola osam navečer", poruka)
        self.assertTrue(offen)

    def test_spaeter_ohne_zeit(self):
        _, poruka, offen = obradi_ishod(Stanje(REC), am(16), ishod="kasniji_poziv")
        self.assertIn("Pitaj kada da kolega nazove", poruka)
        self.assertTrue(offen)

    def test_anrufverbot(self):
        polja, _, _ = obradi_ishod(Stanje(REC), am(16), ishod="ne_zovite_vise")
        self.assertIs(polja[F.DNC], True)

    def test_keine_rueckstufung(self):
        stanje = Stanje(REC, ishod="zainteresovan_moze")
        polja, _, _ = obradi_ishod(stanje, am(16), ishod="interes_u_toku", odgovori="B")
        self.assertNotIn(F.ISHOD, polja)
        self.assertEqual(polja[F.ODGOVORI], "B")

    def test_unbekanntes_ergebnis(self):
        with self.assertRaises(ValueError):
            obradi_ishod(Stanje(REC), am(16), ishod="mozda")

    def test_abschlussfelder(self):
        self.assertEqual(
            zavrsna_polja(Stanje(REC, amd="machine-vm"), None),
            {F.DINKO_STATUS: "govorna pošta"},
        )
        self.assertEqual(
            zavrsna_polja(Stanje(REC, amd="machine-unavailable"), None),
            {F.DINKO_STATUS: "nije se javio"},
        )
        self.assertEqual(
            zavrsna_polja(Stanje(REC), None), {F.DINKO_STATUS: "nije se javio"}
        )
        self.assertEqual(
            zavrsna_polja(Stanje(REC, kandidat_govorio=True), "https://x/t.txt"),
            {
                F.DINKO_STATUS: "razgovor obavljen",
                F.ISHOD: "nejasno",
                F.LINK_TRANSKRIPT: "https://x/t.txt",
            },
        )
        # Abgebrochenes Gespräch nach Interesse: Ergebnis bleibt stehen.
        self.assertEqual(
            zavrsna_polja(Stanje(REC, ishod="interes_u_toku", kandidat_govorio=True), None),
            {F.DINKO_STATUS: "razgovor obavljen"},
        )


class Prompts(unittest.TestCase):
    UEBERSCHRIFTEN = (
        "Backchannel policy:",
        "Interruption policy:",
        "Delegation policy:",
        "Backend tools:",
        "Delegate to the backend when:",
        "Do not delegate when:",
    )

    def test_pflichtueberschriften_genau_einmal_und_in_reihenfolge(self):
        stellen = []
        for u in self.UEBERSCHRIFTEN:
            self.assertEqual(prompts.VOICE.count("\n" + u + "\n"), 1, u)
            stellen.append(prompts.VOICE.index("\n" + u + "\n"))
        self.assertEqual(stellen, sorted(stellen))

    def test_delegation_je_modell(self):
        """gpt-live-1.1: Klartext; gpt-live-1: <|SpawnThinking|> (Prompting GPT-Live, 14.12.2026)."""
        neu = prompts.voice_fuer_modell("gpt-live-1.1")
        self.assertEqual(neu, prompts.VOICE)
        self.assertNotIn("SpawnThinking", neu)
        self.assertEqual(neu.count("Delegate to the backend"), 2)
        self.assertEqual(neu.count("Do not delegate"), 1)

        alt = prompts.voice_fuer_modell("gpt-live-1")
        self.assertNotIn("Delegate to the backend", alt)
        self.assertNotIn("Do not delegate", alt)
        for u in ("Generate <|SpawnThinking|> when:", "Do not generate <|SpawnThinking|> when:"):
            self.assertEqual(alt.count("\n" + u + "\n"), 1, u)
        self.assertIn("Generate <|SpawnThinking|> prije nego što kažeš", alt)

    def test_gpt_live_1_byte_gleich_zum_stand_vor_dem_upgrade(self):
        """Rollback mit DINKO_VOICE_MODEL=gpt-live-1 ergibt exakt den Prompt von Commit 56cc746."""
        import hashlib

        alt = prompts.voice_fuer_modell(" gpt-live-1 ")
        self.assertEqual(
            hashlib.sha256(alt.encode("utf-8")).hexdigest(),
            "2549413312ab40665435dc6b6e6eea8a40e80f881ae277652afab6575a19324b",
        )

    def test_voice_instructions_standard_ist_1_1(self):
        ctx = prompts.kontekst({F.IME: "Amir"}, am(16))
        self.assertEqual(
            prompts.voice_instructions(ctx), prompts.voice_instructions(ctx, "gpt-live-1.1")
        )
        self.assertIn("Delegate to the backend when:", prompts.voice_instructions(ctx))
        self.assertIn("Generate <|SpawnThinking|> when:", prompts.voice_instructions(ctx, "gpt-live-1"))

    def test_backend_nennt_die_tools(self):
        self.assertIn("record_outcome", prompts.BACKEND)
        self.assertIn("end_call", prompts.BACKEND)
        self.assertNotIn("record_outcome", prompts.VOICE)

    def test_kontext_ohne_telefon_und_record_id(self):
        polja = {
            F.IME: "Amir",
            F.PREZIME: "Test",
            F.KVALIFIKACIJA: "Vozač motornih vozila",
            "fldHIQHuixlddGmrB": "+38761000000",
        }
        ctx = prompts.kontekst(polja, am(16, 10, 15))
        text = json.dumps(ctx, ensure_ascii=False)
        self.assertNotIn("+387", text)
        self.assertNotIn("rec", ctx["candidate"])
        self.assertEqual(ctx["candidate"]["first_name"], "Amir")
        # Die Ausbildung bleibt in Airtable und geht nicht ins Modell.
        self.assertNotIn("qualification", ctx["candidate"])
        self.assertNotIn("Vozač", text)
        self.assertNotIn("profession", ctx["candidate"])
        self.assertEqual(ctx["as_of"], "2026-11-16T10:15+01:00")
        self.assertFalse(ctx["campaign"]["casting_passed"])
        self.assertTrue(ctx["campaign"]["casting_phrase"].startswith("prekosutra"))
        self.assertEqual(ctx["call_questions"], [*PITANJA, PITANJE_VOZACKA])

    def test_fuehrerschein_bekannt_wird_nicht_gefragt(self):
        ctx = prompts.kontekst({F.IME: "Amir", F.VOZACKA: "Da", F.VOZACKE_KATEGORIJE: "B,C"}, am(16))
        self.assertEqual(ctx["candidate"]["driving_licence"], "ima, kategorije B,C")
        self.assertEqual(ctx["call_questions"], list(PITANJA))
        ctx = prompts.kontekst({F.IME: "Amir", F.VOZACKA: "Ne"}, am(16))
        self.assertEqual(ctx["candidate"]["driving_licence"], "nema")
        self.assertNotIn(PITANJE_VOZACKA, ctx["call_questions"])
        # „Da“ ohne Kategorien: Kategorien fehlen, also fragen.
        ctx = prompts.kontekst({F.IME: "Amir", F.VOZACKA: "Da"}, am(16))
        self.assertIn(PITANJE_VOZACKA, ctx["call_questions"])

    def test_dinko_spricht_nicht_ueber_ausbildung_oder_beruf(self):
        self.assertNotIn("candidate.qualification", prompts.VOICE)
        self.assertNotIn("završenu školu", prompts.VOICE)
        self.assertNotIn("odgovara zanimanju osobe", prompts.VOICE)
        self.assertIn("Ne govori ništa o školi, struci ni zanimanju osobe", prompts.VOICE)

    def test_vorname_aus_vollem_namen(self):
        ctx = prompts.kontekst({F.IME_PREZIME: "Amir Test Primjer"}, am(16))
        self.assertEqual(ctx["candidate"]["first_name"], "Amir")
        self.assertEqual(ctx["candidate"]["last_name"], "Test Primjer")

    def test_nach_dem_casting(self):
        ctx = prompts.kontekst({F.IME: "Amir"}, am(19))
        self.assertTrue(ctx["campaign"]["casting_passed"])
        self.assertEqual(ctx["campaign"]["callback_deadline_phrase"], "")

    def test_zahlen_ausgeschrieben(self):
        for schluessel, text in CAMPAIGN.items():
            self.assertIsNone(re.search(r"\d", text), schluessel)
        for frage in (*PITANJA, PITANJE_VOZACKA):
            self.assertIsNone(re.search(r"\d", frage))

    def test_kontext_haengt_an_beiden_prompts(self):
        ctx = prompts.kontekst({F.IME: "Amir"}, am(16))
        for text in (prompts.voice_instructions(ctx), prompts.backend_instructions(ctx)):
            self.assertIn("DINKO_CONTEXT — podaci za ovaj poziv", text)
            self.assertIn('"first_name": "Amir"', text)


class Airtable(unittest.TestCase):
    def test_record_id(self):
        self.assertTrue(gueltige_record_id(REC))
        for falsch in ("", "rec123", "recAAAAAAAAAAAAAA/../x", "tblAAAAAAAAAAAAAA"):
            self.assertFalse(gueltige_record_id(falsch))

    def test_fake_store(self):
        store = FakeStore({F.IME: "Amir"})
        asyncio.run(store.azuriraj(REC, {F.ISHOD: "nejasno"}))
        self.assertEqual(store.aenderungen, [{F.ISHOD: "nejasno"}])
        self.assertEqual(asyncio.run(store.ucitaj(REC))[F.ISHOD], "nejasno")


class Abhaengigkeiten(unittest.TestCase):
    def test_requirements_txt_enthaelt_die_livekit_versionen(self):
        """Die LiveKit-CLI braucht requirements.txt; die Versionen dürfen nicht auseinanderlaufen."""
        wurzel = Path(__file__).resolve().parents[1]
        alle = (wurzel / "requirements.txt").read_text(encoding="utf-8").split()
        for zeile in (wurzel / "requirements-livekit.txt").read_text(encoding="utf-8").split():
            self.assertIn(zeile, alle)


class Gespraechsanfang(unittest.TestCase):
    def test_vorstellung_nur_einmal_und_nur_vorname(self):
        self.assertIn("Predstavi se samo jednom u cijelom razgovoru", prompts.VOICE)
        self.assertIn("Pitaj samo imenom, bez prezimena", prompts.VOICE)
        self.assertIn("„Jesam li dobio …?“", prompts.VOICE)
        self.assertIn("samo imenom", prompts.POZDRAV_REZERVA)

    def test_technische_abschnitte_bleiben(self):
        for titel in (
            "Backchannel policy:",
            "Interruption policy:",
            "Delegation policy:",
            "Backend tools:",
            "Delegate to the backend when:",
            "Do not delegate when:",
        ):
            self.assertIn(titel, prompts.VOICE)

    def test_erkennung_kennt_kurze_bosnische_meldungen(self):
        for wort in ('"Halo"', '"Molim?"', '"Ona,"', "Output: human", "machine-vm"):
            self.assertIn(wort, prompts.AMD_DODATAK)

    def test_nachfrage_bei_stille_ohne_neue_vorstellung(self):
        self.assertIn("jesi li tu", prompts.PROVJERA_TISINE)
        self.assertIn("Ne ponavljaj predstavljanje", prompts.PROVJERA_TISINE)


class Stille(unittest.TestCase):
    def _baue(self, **kw):
        log: list[str] = []

        async def nachfragen() -> None:
            log.append("nachfrage")

        async def sleep(_s: float) -> None:
            await asyncio.sleep(0)

        t = Tisina(
            nachfragen=nachfragen, auflegen=lambda g: log.append("auflegen:" + g), sleep=sleep, **kw
        )
        return t, log

    def test_vor_der_erkennung_passiert_nichts(self):
        async def lauf():
            t, log = self._baue()
            self.assertIsNone(t.user_state("away"))
            return log

        self.assertEqual(asyncio.run(lauf()), [])

    def test_nachfragen_dann_auflegen(self):
        async def lauf():
            t, log = self._baue()
            t.aktiviere()
            await t.user_state("away")
            return log

        self.assertEqual(asyncio.run(lauf()), ["nachfrage", "auflegen:silence"])

    def test_antwort_nach_der_nachfrage_haelt_das_gespraech(self):
        async def lauf():
            t, log = self._baue()
            t.aktiviere()
            task = t.user_state("away")
            await asyncio.sleep(0)  # Nachfrage läuft
            t.user_state("speaking")
            t.user_state("listening")
            await task
            return log

        self.assertEqual(asyncio.run(lauf()), ["nachfrage"])

    def test_dritte_stille_legt_ohne_nachfrage_auf(self):
        async def lauf():
            t, log = self._baue()
            t.aktiviere()
            for _ in range(2):
                task = t.user_state("away")
                await asyncio.sleep(0)
                t.user_state("speaking")
                await task
            self.assertIsNone(t.user_state("away"))
            self.assertIsNone(t.user_state("away"))  # kein zweites Auflegen
            return log

        self.assertEqual(asyncio.run(lauf()), ["nachfrage", "nachfrage", "auflegen:silence"])

    def test_nach_dem_ergebnis_wird_sofort_aufgelegt(self):
        async def lauf():
            t, log = self._baue(gespraech_fertig=lambda: True)
            t.aktiviere()
            self.assertIsNone(t.user_state("away"))
            return log

        self.assertEqual(asyncio.run(lauf()), ["auflegen:silence after outcome"])

    def test_fehler_bei_der_nachfrage_legt_trotzdem_auf(self):
        async def lauf():
            log: list[str] = []

            async def kaputt() -> None:
                raise RuntimeError("x")

            async def sleep(_s: float) -> None:
                await asyncio.sleep(0)

            t = Tisina(nachfragen=kaputt, auflegen=lambda g: log.append(g), sleep=sleep)
            t.aktiviere()
            await t.user_state("away")
            return log

        with self.assertLogs("dinko.tisina", level="ERROR"):
            self.assertEqual(asyncio.run(lauf()), ["silence"])


@unittest.skipUnless(importlib.util.find_spec("livekit"), "LiveKit nicht installiert")
class LiveKit(unittest.TestCase):
    def test_agent_hat_die_tools(self):
        from livekit.agents.beta import EndCallTool

        from dinko_kampagne.agent import DinkoKampagne

        agent = DinkoKampagne(
            instructions="x",
            stanje=Stanje(REC),
            store=FakeStore(),
            tools=[EndCallTool(end_instructions=None, ignore_on_enter=True)],
        )
        namen = set()
        for tool in agent.tools:
            namen.add(getattr(tool, "id", None))
            namen.update(getattr(t, "id", None) for t in getattr(tool, "tools", None) or [])
        self.assertLessEqual({"record_outcome", "end_call"}, namen)

    def test_einstieg_importierbar(self):
        import dinko_kampagne_livekit as einstieg

        self.assertEqual(einstieg.AGENT_NAME, "dinko-kampagne")
        opts = einstieg._responses_options({"candidate": {}})
        self.assertEqual(opts["tool_choice"], "auto")
        self.assertIs(opts["parallel_tool_calls"], False)
        self.assertEqual(opts["reasoning"], {"effort": "low"})
        self.assertEqual(einstieg._stimme(), {"id": einstieg.STANDARD_STIMME})

    def test_sprachmodell_standard_und_rollback(self):
        import os
        from unittest import mock

        import dinko_kampagne_livekit as einstieg

        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("DINKO_VOICE_MODEL", None)
            self.assertEqual(einstieg._voice_model(), "gpt-live-1.1")
        with mock.patch.dict(os.environ, {"DINKO_VOICE_MODEL": "  "}):
            self.assertEqual(einstieg._voice_model(), "gpt-live-1.1")
        with mock.patch.dict(os.environ, {"DINKO_VOICE_MODEL": "gpt-live-1"}):
            self.assertEqual(einstieg._voice_model(), "gpt-live-1")

    def test_plugin_nimmt_gpt_live_1_1(self):
        from livekit.plugins.openai.realtime import GPTLiveModel

        modell = GPTLiveModel(
            model="gpt-live-1.1", voice={"id": "voice_test"}, api_key="offline-test"
        )
        self.assertEqual(modell.model, "gpt-live-1.1")

    def test_leerer_anruf_gruende_existieren_in_der_livekit_version(self):
        """Die Gründe, bei denen sofort aufgelegt wird, muss das SDK so benennen."""
        import inspect

        from livekit.agents.voice.amd import detector
        from livekit.agents.voice.amd.classifier import AMDPredictionEvent

        import dinko_kampagne_livekit as einstieg

        quelle = inspect.getsource(detector)
        for grund in einstieg.LEERER_ANRUF:
            self.assertIn(f'reason="{grund}"', quelle, grund)
        self.assertIn("reason", AMDPredictionEvent.model_fields)
        # Schweigen nach dem Abheben ist kein leerer Anruf: dort begrüßt der Code weiterhin.
        self.assertNotIn("no_speech_timeout", einstieg.LEERER_ANRUF)

    def test_erkennung_wartet_kuerzer_auf_das_erste_wort(self):
        import os
        from unittest import mock

        from livekit.agents.voice.amd.classifier import NO_SPEECH_THRESHOLD
        from livekit.agents.voice.amd.detector import DetectionOptions

        import dinko_kampagne_livekit as einstieg

        self.assertIn("no_speech_threshold", DetectionOptions.__annotations__)
        opts = einstieg._amd_optionen()
        self.assertEqual(opts["no_speech_threshold"], 5.0)
        self.assertLess(opts["no_speech_threshold"], NO_SPEECH_THRESHOLD)
        with mock.patch.dict(os.environ, {"DINKO_AMD_PROMPT": "0", "DINKO_AMD_NO_SPEECH_S": "3"}):
            opts = einstieg._amd_optionen()
        self.assertNotIn("prompt", opts)
        self.assertEqual(opts["no_speech_threshold"], 3.0)
        with mock.patch.dict(os.environ, {"DINKO_AMD_NO_SPEECH_S": "0"}):
            self.assertNotIn("no_speech_threshold", einstieg._amd_optionen())

    def test_halo_nach_stille_stellt_sich_nicht_vor(self):
        self.assertIn("„Halo?“", prompts.POZDRAV_TISINA)
        self.assertIn("Ne predstavljaj se", prompts.POZDRAV_TISINA)

    def test_erkennung_und_stille_passen_zur_livekit_version(self):
        import inspect

        from livekit.agents import AMD, AgentSession
        from livekit.agents.voice.amd.detector import DetectionOptions

        import dinko_kampagne_livekit as einstieg

        opts = einstieg._amd_optionen()
        self.assertIn("Classify the call greeting", opts["prompt"])
        self.assertTrue(opts["prompt"].endswith(prompts.AMD_DODATAK))
        self.assertIn("prompt", DetectionOptions.__annotations__)
        self.assertIn("detection_options", inspect.signature(AMD.__init__).parameters)
        self.assertIn("user_away_timeout", inspect.signature(AgentSession.__init__).parameters)
        self.assertTrue(hasattr(AgentSession, "reset_away_timer"))
        self.assertTrue(hasattr(AgentSession, "user_state"))
        self.assertEqual(einstieg._sekunden("DINKO_GIBT_ES_NICHT", 7.0), 7.0)


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(importlib.util.find_spec("voice_hormones"), "voice-hormones nicht installiert")
class Hormone(unittest.TestCase):
    """Gesprächslage (voice-hormones): Schalter DINKO_HORMONES, Standard an."""

    def setUp(self):
        import os
        from unittest import mock

        self.ctx = prompts.kontekst({F.IME: "Amir"}, am(16))
        self._env = mock.patch.dict(os.environ, {}, clear=False)
        self._env.start()
        os.environ.pop("DINKO_HORMONES", None)

    def tearDown(self):
        self._env.stop()

    def _kit(self, model="gpt-live-1.1"):
        import dinko_kampagne_livekit as einstieg

        return einstieg, einstieg._hormone_kit(model)

    def test_schalter_standard_an_nur_false_schaltet_aus(self):
        import os

        from dinko_kampagne.config import hormone_an

        self.assertTrue(hormone_an())
        for wert in ("false", "FALSE", " False "):
            os.environ["DINKO_HORMONES"] = wert
            self.assertFalse(hormone_an(), wert)
        for wert in ("true", "0", "no", "aus", ""):
            os.environ["DINKO_HORMONES"] = wert
            self.assertTrue(hormone_an(), wert)

    def test_profil_ist_gueltig(self):
        from voice_hormones import HormoneProfile

        from dinko_kampagne.config import HORMONE_PROFIL

        p = HormoneProfile.load(HORMONE_PROFIL)
        self.assertEqual(p.name, "dinko_kampagne")
        self.assertIn("Delegate to the backend", p.voice_section)

    def test_an_tool_und_abschnitte(self):
        einstieg, kit = self._kit()
        self.assertTrue(kit.enabled)
        self.assertIn("update_hormones", [t.id for t in kit.tools])
        stimme = einstieg._voice_instructions(self.ctx, "gpt-live-1.1", kit)
        backend = einstieg._responses_options(self.ctx, kit)["instructions"]
        self.assertIn("# Situacija u razgovoru", stimme)
        self.assertNotIn("update_hormones", stimme)
        self.assertIn("Situacija u razgovoru:", backend)
        self.assertIn("update_hormones", backend)
        self.assertNotIn("# Situacija u razgovoru", backend)

    def test_adapter_fuer_gpt_live_plugin(self):
        from voice_hormones.adapters import GPTLiveAdapter

        for model in ("gpt-live-1.1", "gpt-live-1"):
            _, kit = self._kit(model)
            self.assertIsInstance(kit.controller.adapter, GPTLiveAdapter, model)

    def test_aus_byte_gleich_zum_stand_ohne_hormone(self):
        import os

        os.environ["DINKO_HORMONES"] = "false"
        for model in ("gpt-live-1.1", "gpt-live-1"):
            einstieg, kit = self._kit(model)
            self.assertFalse(kit.enabled)
            self.assertEqual(kit.tools, [])
            self.assertEqual(
                einstieg._voice_instructions(self.ctx, model, kit),
                prompts.voice_instructions(self.ctx, model),
            )
            self.assertEqual(
                einstieg._responses_options(self.ctx, kit)["instructions"],
                prompts.backend_instructions(self.ctx),
            )
            self.assertEqual(kit.session_tags(), [])

    def test_gpt_live_1_mit_hormonen_ohne_klartext_ausloeser(self):
        einstieg, kit = self._kit("gpt-live-1")
        stimme = einstieg._voice_instructions(self.ctx, "gpt-live-1", kit)
        self.assertNotIn("Delegate to the backend", stimme)
        self.assertNotIn("Do not delegate", stimme)
        self.assertIn("Generate <|SpawnThinking|>, bez komentara", stimme)

    def test_grund_wird_nie_geloggt(self):
        import asyncio
        import logging

        _, kit = self._kit()

        class Duplex:
            def append_instructions(self, _text):
                pass

        class Agent:
            duplex_session = Duplex()

        kit.bind(Agent())
        tool = kit.tools[0]
        fn = tool.__wrapped__ if hasattr(tool, "__wrapped__") else tool
        geheim = "Otac preminuo, izmišljeno"
        with self.assertLogs(level=logging.DEBUG) as logs:
            logging.getLogger("voice_hormones").debug("start")
            asyncio.run(fn(None, "schlechte_nachricht", "mittel", geheim))
        self.assertNotIn(geheim, "\n".join(logs.output))
        self.assertIn("hormone_profile:anteilnahme", kit.session_tags())


class Persona(unittest.TestCase):
    """DINKO_PERSONA: leer = Dinko, zena = weibliche Fassung. Dinko bleibt byte-gleich."""

    MUSKE = ("Dinko,", "Dinko iz", "Dinkov", "digitalni asistent", "predstavio", "dobio",
             "odgovorio", "zvao ")

    def setUp(self):
        import os
        from unittest import mock

        self._env = mock.patch.dict(os.environ, {}, clear=False)
        self._env.start()
        for k in ("DINKO_PERSONA", "DINKO_IME"):
            os.environ.pop(k, None)
        self.ctx = prompts.kontekst({F.IME: "Amir"}, am(16))

    def tearDown(self):
        self._env.stop()

    def test_standard_ist_dinko_unveraendert(self):
        from dinko_kampagne.config import persona

        self.assertEqual(persona(), "dinko")
        self.assertEqual(prompts.voice_fuer_modell("gpt-live-1.1"), prompts.VOICE)
        self.assertEqual(prompts.pozdrav_rezerva(), prompts.POZDRAV_REZERVA)
        self.assertEqual(prompts.govorna_posta(), prompts.GOVORNA_POSTA)
        self.assertIn(prompts.BACKEND, prompts.backend_instructions(self.ctx))

    def test_unbekannte_persona_faellt_auf_dinko(self):
        import os

        from dinko_kampagne.config import persona

        os.environ["DINKO_PERSONA"] = "xyz"
        self.assertEqual(persona(), "dinko")

    def test_jede_zamjena_trifft(self):
        texte = (prompts.VOICE, prompts.BACKEND, prompts.POZDRAV_REZERVA, prompts.GOVORNA_POSTA)
        alle = "\n".join(texte)
        for staro, _ in prompts.ZENSKE_ZAMJENE:
            self.assertIn(staro, alle, staro)

    def test_zena_ohne_maennliche_formen(self):
        import os

        os.environ["DINKO_PERSONA"] = "zena"
        os.environ["DINKO_IME"] = "Lana"
        texte = [
            prompts.voice_fuer_modell("gpt-live-1.1"),
            prompts.voice_fuer_modell("gpt-live-1"),
            prompts.backend_instructions(self.ctx).split("DINKO_CONTEXT —")[0],
            prompts.pozdrav_rezerva(),
            prompts.govorna_posta(),
        ]
        for t in texte:
            for m in self.MUSKE:
                self.assertNotIn(m, t)
        self.assertIn("Ti si Lana, digitalna asistentica JobStepa.", texte[0])
        self.assertIn("Generate <|SpawnThinking|>", texte[1])

    def test_zena_standardname(self):
        import os

        from dinko_kampagne.config import IME_ZENE_STANDARD

        os.environ["DINKO_PERSONA"] = "zena"
        self.assertIn(f"ovdje {IME_ZENE_STANDARD},", prompts.voice_fuer_modell("gpt-live-1.1"))

    @unittest.skipUnless(importlib.util.find_spec("voice_hormones"), "voice-hormones nicht installiert")
    def test_hormon_profil_je_persona(self):
        import os

        from voice_hormones import HormoneProfile

        from dinko_kampagne.config import hormon_profil

        self.assertEqual(HormoneProfile.load(hormon_profil()).name, "dinko_kampagne")
        os.environ["DINKO_PERSONA"] = "zena"
        p = HormoneProfile.load(hormon_profil())
        self.assertEqual(p.name, "dinko_kampagne_zena")
        texte = " ".join(p.directives.values()) if hasattr(p, "directives") else ""
        self.assertNotIn("topliji", texte)
        self.assertNotIn("Budi konkretan", texte)

    def test_stimme_per_name(self):
        import os

        import dinko_kampagne_livekit as einstieg

        os.environ["DINKO_VOICE_ID"] = "gleam"
        self.assertEqual(einstieg._stimme(), "gleam")
        os.environ["DINKO_VOICE_ID"] = "voice_abc"
        self.assertEqual(einstieg._stimme(), {"id": "voice_abc"})

    def test_transkript_nennt_die_sprecherin(self):
        import os
        from types import SimpleNamespace

        import dinko_kampagne_livekit as einstieg

        h = SimpleNamespace(items=[SimpleNamespace(role="assistant", text_content="Zdravo")])
        self.assertEqual(einstieg._tekst_iz_historije(h), "Dinko: Zdravo")
        os.environ["DINKO_PERSONA"] = "zena"
        self.assertEqual(einstieg._tekst_iz_historije(h), "Lejla: Zdravo")
