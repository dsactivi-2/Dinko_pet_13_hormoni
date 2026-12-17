"""Anrufverbot und andere Felder gehen bei einem Schreibfehler im Gespräch nicht verloren.

Code-Review 17.12.2026, Befund 2. Nur Standardbibliothek; der Tool-Test braucht LiveKit.
"""

from __future__ import annotations

import asyncio
import importlib.util
import logging
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dinko_kampagne.airtable import FakeStore  # noqa: E402
from dinko_kampagne.config import STATUS_RAZGOVOR, F  # noqa: E402
from dinko_kampagne.ishod import (  # noqa: E402
    Stanje,
    nakon_upisa,
    spremi_zavrsetak,
    zapamti_neuspjeh,
    zavrsna_polja,
)

REC = "recAAAAAAAAAAAAAA"
VERBOT = {F.ISHOD: "ne_zovite_vise", F.DNC: True}


class FailOnce(FakeStore):
    """Erster Schreibversuch scheitert, danach klappt es."""

    def __init__(self, fehler_bis: int = 1) -> None:
        super().__init__()
        self.versuche = 0
        self.fehler_bis = fehler_bis

    async def azuriraj(self, record_id, fields):
        self.versuche += 1
        if self.versuche <= self.fehler_bis:
            raise RuntimeError("Airtable PATCH fehlgeschlagen: 500")
        await super().azuriraj(record_id, fields)


class StoreMitFeld(FakeStore):
    """Lehnt jeden Schreibversuch ab, der ein bestimmtes Feld enthält (z. B. 422)."""

    def __init__(self, feld: str) -> None:
        super().__init__()
        self.feld = feld

    async def azuriraj(self, record_id, fields):
        if self.feld in fields:
            raise RuntimeError("Airtable PATCH fehlgeschlagen: 422")
        await super().azuriraj(record_id, fields)


class Abschluss(unittest.TestCase):
    def test_verbot_aus_dem_gespraech_geht_in_den_abschluss(self):
        st = Stanje(REC, kandidat_govorio=True)
        zapamti_neuspjeh(st, dict(VERBOT))
        polja = zavrsna_polja(st, None)
        self.assertIs(polja[F.DNC], True)
        self.assertEqual(polja[F.ISHOD], "ne_zovite_vise")
        self.assertEqual(polja[F.DINKO_STATUS], STATUS_RAZGOVOR)

    def test_vorher_ohne_merken_ging_das_verbot_verloren(self):
        st = Stanje(REC, kandidat_govorio=True)
        polja = zavrsna_polja(st, None)
        self.assertNotIn(F.DNC, polja)
        self.assertEqual(polja[F.ISHOD], "nejasno")

    def test_spaeteres_ergebnis_ersetzt_ishod_verbot_bleibt(self):
        st = Stanje(REC, kandidat_govorio=True)
        zapamti_neuspjeh(st, dict(VERBOT))
        nakon_upisa(st, {F.ISHOD: "nije_zainteresovan"})
        st.ishod = "nije_zainteresovan"
        polja = zavrsna_polja(st, None)
        self.assertIs(polja[F.DNC], True)
        self.assertNotIn(F.ISHOD, polja)  # steht schon richtig in Airtable

    def test_ohne_gemerkte_felder_unveraendert(self):
        st = Stanje(REC, kandidat_govorio=True, ishod="nije_zainteresovan")
        self.assertEqual(zavrsna_polja(st, "https://x/t.txt"), {
            F.DINKO_STATUS: STATUS_RAZGOVOR,
            F.LINK_TRANSKRIPT: "https://x/t.txt",
        })


class Speichern(unittest.TestCase):
    def setUp(self):
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)

    def test_abschluss_schreibt_das_verbot(self):
        st = Stanje(REC, kandidat_govorio=True)
        zapamti_neuspjeh(st, dict(VERBOT))
        store = FakeStore()
        gespeichert = asyncio.run(spremi_zavrsetak(store, st, None))
        self.assertIs(gespeichert[F.DNC], True)
        self.assertIs(store.fields[F.DNC], True)

    def test_fehlerhaftes_gemerktes_feld_blockiert_status_und_verbot_nicht(self):
        st = Stanje(REC, kandidat_govorio=True)
        zapamti_neuspjeh(st, {**VERBOT, F.ODGOVORI: "kaputt"})
        store = StoreMitFeld(F.ODGOVORI)
        gespeichert = asyncio.run(spremi_zavrsetak(store, st, None))
        self.assertIs(store.fields[F.DNC], True)
        self.assertEqual(store.fields[F.DINKO_STATUS], STATUS_RAZGOVOR)
        self.assertNotIn(F.ODGOVORI, gespeichert)

    def test_alles_scheitert_gibt_none(self):
        st = Stanje(REC, kandidat_govorio=True)
        zapamti_neuspjeh(st, dict(VERBOT))
        self.assertIsNone(asyncio.run(spremi_zavrsetak(FakeStore(fehler=True), st, None)))


@unittest.skipUnless(importlib.util.find_spec("livekit"), "LiveKit nicht installiert")
class Tool(unittest.TestCase):
    def setUp(self):
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)

    def _record(self, agent, **kw):
        from dinko_kampagne.agent import DinkoKampagne

        async def lauf():
            antwort = await DinkoKampagne.record_outcome(agent, mock.MagicMock(), **kw)
            if agent._prekid is not None:
                agent._prekid.cancel()
            return antwort

        return asyncio.run(lauf())

    def test_schreibfehler_merkt_das_verbot(self):
        from dinko_kampagne.agent import DinkoKampagne

        st = Stanje(REC, kandidat_govorio=True)
        store = FailOnce()
        agent = DinkoKampagne(instructions="x", stanje=st, store=store)
        antwort = self._record(agent, ishod="ne_zovite_vise")
        self.assertIn("Upis nije uspio", antwort)
        self.assertIs(st.nespremljeno[F.DNC], True)

        asyncio.run(spremi_zavrsetak(store, st, None))
        self.assertIs(store.fields[F.DNC], True)
        self.assertEqual(store.fields[F.ISHOD], "ne_zovite_vise")

    def test_erfolg_merkt_nichts(self):
        from dinko_kampagne.agent import DinkoKampagne

        st = Stanje(REC, kandidat_govorio=True)
        agent = DinkoKampagne(instructions="x", stanje=st, store=FakeStore())
        self._record(agent, ishod="ne_zovite_vise")
        self.assertEqual(st.nespremljeno, {})
        self.assertEqual(st.ishod, "ne_zovite_vise")



class NachReview(unittest.TestCase):
    """Befunde aus dem Bot-Review zu PR #17 (Graphify, Cursor Bugbot)."""

    def setUp(self):
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)

    def test_zweiter_versuch_behaelt_das_gemerkte_ergebnis(self):
        st = Stanje(REC, kandidat_govorio=True)
        zapamti_neuspjeh(st, {F.ISHOD: "nije_zainteresovan", F.ODGOVORI: "kaputt"})
        store = StoreMitFeld(F.ODGOVORI)
        asyncio.run(spremi_zavrsetak(store, st, None))
        self.assertEqual(store.fields[F.ISHOD], "nije_zainteresovan")

    def test_zweiter_versuch_ueberschreibt_frueheres_interesse(self):
        st = Stanje(REC, kandidat_govorio=True, ishod="interes_u_toku")
        zapamti_neuspjeh(st, {F.ISHOD: "nije_zainteresovan", F.ODGOVORI: "kaputt"})
        store = StoreMitFeld(F.ODGOVORI)
        store.fields[F.ISHOD] = "interes_u_toku"
        asyncio.run(spremi_zavrsetak(store, st, None))
        self.assertEqual(store.fields[F.ISHOD], "nije_zainteresovan")

    def test_gemerktes_endergebnis_wird_nicht_zurueckgestuft(self):
        from dinko_kampagne import zeit
        from dinko_kampagne.ishod import obradi_ishod

        st = Stanje(REC, kandidat_govorio=True)
        zapamti_neuspjeh(st, dict(VERBOT))
        polja, _, _ = obradi_ishod(st, zeit.sada(), ishod="interes_u_toku")
        self.assertNotIn(F.ISHOD, polja)
        nakon_upisa(st, polja)
        self.assertEqual(st.nespremljeno[F.ISHOD], "ne_zovite_vise")
        self.assertEqual(zavrsna_polja(st, None)[F.ISHOD], "ne_zovite_vise")


if __name__ == "__main__":
    unittest.main()
