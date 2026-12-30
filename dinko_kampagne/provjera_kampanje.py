"""Prüfung der Kampagnen-Daten vor dem Deploy und beim Start.

Der Docker-Build ruft ``python -m dinko_kampagne.provjera_kampanje`` auf. Sind Casting-Termin
oder Rückruf-Frist veraltet, bricht der Build ab, und LiveKit Cloud übernimmt die neue Version
nicht. Im Build gibt es keine Secrets: geprüft werden die Werte aus ``config.py``. Gesetzte
Umgebungsvariablen (``DINKO_CASTING_DATE``, ``DINKO_CALLBACK_DEADLINE``) prüft der Agent zur
Laufzeit und schreibt jeden Befund als Fehler ins Log.

Geprüft werden nur Termine. Pitch, Gehalt, Arbeitsbeginn und Fragen in ``config.py`` kann der
Code nicht beurteilen; die bestätigt Denis vor jedem Deploy (AGENTS.md).
"""

from __future__ import annotations

import sys
from datetime import date, datetime

from . import zeit
from .config import CASTING_DATUM, POZIV_DO, POZIV_OD, ROK_POZIVA_KOLEGE, TZ


def _u_tz(dt: datetime) -> datetime:
    """Zeit in der Kampagnen-Zeitzone; eine Zeit ohne Zone gilt als Kampagnen-Zeit."""
    return dt.replace(tzinfo=TZ) if dt.tzinfo is None else dt.astimezone(TZ)


def probleme(
    now: datetime,
    *,
    casting: date = CASTING_DATUM,
    rok: datetime = ROK_POZIVA_KOLEGE,
) -> list[str]:
    """Befunde zu den Kampagnen-Terminen; leer, wenn alles passt."""
    now = _u_tz(now)
    rok = _u_tz(rok)
    befunde: list[str] = []
    if now.date() >= casting:  # wie zeit.casting_passed: am Casting-Tag wird nicht eingeladen
        befunde.append(
            f"Casting-Termin {casting.isoformat()} ist heute oder vorbei "
            "(CASTING_DATUM bzw. DINKO_CASTING_DATE)."
        )
    if rok <= now:
        befunde.append(
            f"Rückruf-Frist {rok.isoformat(timespec='minutes')} ist vorbei "
            "(ROK_POZIVA_KOLEGE bzw. DINKO_CALLBACK_DEADLINE)."
        )
    if rok.date() >= casting:
        befunde.append(
            f"Rückruf-Frist {rok.isoformat(timespec='minutes')} liegt nicht vor dem "
            f"Casting-Tag {casting.isoformat()}."
        )
    if not POZIV_OD <= rok.time() <= POZIV_DO:
        befunde.append(
            f"Rückruf-Frist {rok.time():%H:%M} liegt außerhalb der Anrufzeit "
            f"{POZIV_OD:%H:%M}–{POZIV_DO:%H:%M}."
        )
    return befunde


def main(argv: list[str] | None = None) -> int:
    befunde = probleme(zeit.sada())
    if befunde:
        print("Kampagnen-Daten veraltet – kein Deploy:", file=sys.stderr)
        for b in befunde:
            print(f"- {b}", file=sys.stderr)
        print(
            "Termine und Kampagnen-Fakten in dinko_kampagne/config.py aktualisieren "
            "(Freigabe Denis), dann neu bauen.",
            file=sys.stderr,
        )
        return 1
    print(
        f"Kampagnen-Termine ok: Casting {CASTING_DATUM.isoformat()}, "
        f"Rückruf-Frist {_u_tz(ROK_POZIVA_KOLEGE).isoformat(timespec='minutes')}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
