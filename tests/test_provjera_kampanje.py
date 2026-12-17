"""Tests der Kampagnen-Prüfung vor dem Deploy. Nur Standardbibliothek."""

from __future__ import annotations

import io
import os
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date, datetime, time, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dinko_kampagne import provjera_kampanje  # noqa: E402
from dinko_kampagne.config import CASTING_DATUM, ROK_POZIVA_KOLEGE, TZ  # noqa: E402

CASTING = date(2026, 11, 18)
ROK = datetime(2026, 11, 17, 19, 30, tzinfo=TZ)


def am(monat: int, tag: int, h: int = 10) -> datetime:
    return datetime(2026, monat, tag, h, 0, tzinfo=TZ)


class Termine(unittest.TestCase):
    def test_vor_der_frist_keine_befunde(self):
        self.assertEqual(
            provjera_kampanje.probleme(am(11, 16), casting=CASTING, rok=ROK), []
        )

    def test_nach_casting_und_frist_zwei_befunde(self):
        befunde = provjera_kampanje.probleme(am(12, 17), casting=CASTING, rok=ROK)
        self.assertEqual(len(befunde), 2)
        self.assertIn("Casting-Termin", befunde[0])
        self.assertIn("Rückruf-Frist", befunde[1])

    def test_am_casting_tag_veraltet(self):
        befunde = provjera_kampanje.probleme(am(11, 18, 8), casting=CASTING, rok=ROK)
        self.assertTrue(any("Casting-Termin" in b for b in befunde))

    def test_frist_nicht_vor_dem_casting(self):
        rok = datetime(2026, 11, 18, 12, 0, tzinfo=TZ)
        befunde = provjera_kampanje.probleme(am(11, 16), casting=CASTING, rok=rok)
        self.assertTrue(any("nicht vor dem Casting-Tag" in b for b in befunde))

    def test_frist_ausserhalb_der_anrufzeit(self):
        rok = datetime(2026, 11, 17, 21, 0, tzinfo=TZ)
        befunde = provjera_kampanje.probleme(am(11, 16), casting=CASTING, rok=rok)
        self.assertTrue(any("außerhalb der Anrufzeit" in b for b in befunde))


class Kommandozeile(unittest.TestCase):
    """Mit den echten Werten aus config.py; die Uhr wird relativ dazu gestellt."""

    def _main(self, now: datetime) -> tuple[int, str]:
        out = io.StringIO()
        with mock.patch.dict(
            os.environ, {"DINKO_NOW": now.isoformat(timespec="minutes")}
        ), redirect_stdout(out), redirect_stderr(out):
            code = provjera_kampanje.main([])
        return code, out.getvalue()

    def test_exit_0_vor_der_frist(self):
        code, text = self._main(ROK_POZIVA_KOLEGE - timedelta(days=1))
        self.assertEqual(code, 0, text)
        self.assertIn("ok", text)

    def test_exit_1_nach_dem_casting(self):
        nach = datetime.combine(CASTING_DATUM + timedelta(days=1), time(10), tzinfo=TZ)
        code, text = self._main(nach)
        self.assertEqual(code, 1)
        self.assertIn("kein Deploy", text)


class Einbau(unittest.TestCase):
    def test_docker_build_prueft_vor_dem_start(self):
        docker = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        pruefung = docker.index("RUN python -m dinko_kampagne.provjera_kampanje")
        self.assertLess(docker.index("COPY dinko_kampagne ./dinko_kampagne"), pruefung)
        self.assertLess(pruefung, docker.index("CMD "))

    def test_einstieg_meldet_veraltete_daten(self):
        quelle = (ROOT / "dinko_kampagne_livekit.py").read_text(encoding="utf-8")
        self.assertIn("provjera_kampanje.probleme(zeit.sada())", quelle)

    def test_env_beispiel_ueberschreibt_keine_termine(self):
        zeilen = (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
        for name in ("DINKO_CASTING_DATE", "DINKO_CALLBACK_DEADLINE"):
            self.assertIn(f"{name}=", zeilen)


if __name__ == "__main__":
    unittest.main()
