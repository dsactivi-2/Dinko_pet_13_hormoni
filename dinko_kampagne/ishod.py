"""Ergebnis eines Anrufs: Zustand und Abbildung auf Airtable-Felder. Ohne Netzwerk, testbar."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from . import zeit
from .config import (
    INTERES_U_TOKU,
    ISHODI,
    STATUS_GOVORNA_POSTA,
    STATUS_NIJE_SE_JAVIO,
    STATUS_RAZGOVOR,
    ZAVRSNI_ISHODI,
    F,
)

logger = logging.getLogger("dinko.ishod")

MAX_TEKST = 2000


@dataclass
class Stanje:
    """Zustand eines Anrufs. Enthält keine Telefonnummer."""

    record_id: str
    ishod: str | None = None
    amd: str = ""  # Kategorie der Anrufbeantworter-Erkennung
    kandidat_govorio: bool = False
    dinko_govorio: bool = False
    sacuvano: bool = False
    upisi: list[dict[str, Any]] = field(default_factory=list)  # nur für Tests/Logs
    # Felder, deren Schreiben im Gespräch scheiterte. Sie gehen mit dem Abschluss erneut nach
    # Airtable, damit z. B. ein Anrufverbot nicht verloren geht.
    nespremljeno: dict[str, Any] = field(default_factory=dict)

    def zavrsen(self) -> bool:
        return self.ishod in ZAVRSNI_ISHODI

    def zavrsen_ili_zapamcen(self) -> bool:
        """Abschließendes Ergebnis gespeichert oder nach Schreibfehler gemerkt."""
        return self.zavrsen() or self.nespremljeno.get(F.ISHOD) in ZAVRSNI_ISHODI


def _tekst(v: str | None) -> str:
    return (v or "").strip()[:MAX_TEKST]


def obradi_ishod(
    stanje: Stanje,
    now: datetime,
    *,
    ishod: str,
    moze_na_casting: str = "",
    odgovori: str = "",
    napomena_za_kolegu: str = "",
    zeljeni_poziv: str = "",
    zeljeni_dan: str = "",
    zeljeni_sat: str = "",
) -> tuple[dict[str, Any], str, bool]:
    """Baut die Airtable-Felder für einen Eintrag und die Rückmeldung an das Backend-Modell.

    Rückgabe: (Felder, Rückmeldung, offen). `offen` heißt: Das Gespräch muss noch etwas
    klären (z. B. eine andere Rückrufzeit), es darf noch nicht aufgelegt werden.
    Verändert `stanje` nicht; das geschieht erst nach erfolgreichem Schreiben.
    """
    if ishod not in ISHODI:
        raise ValueError(f"Unbekannter ishod: {ishod}")
    polja: dict[str, Any] = {}
    napomene: list[str] = []

    # Ein abgeschlossenes Ergebnis wird nicht auf „Interesse läuft“ zurückgestuft.
    if not (ishod == INTERES_U_TOKU and stanje.zavrsen_ili_zapamcen()):
        polja[F.ISHOD] = ishod
    if moze_na_casting in ("da", "ne", "nepoznato"):
        polja[F.MOZE_NA_CASTING] = moze_na_casting
    if t := _tekst(odgovori):
        polja[F.ODGOVORI] = t
    if t := _tekst(napomena_za_kolegu):
        polja[F.NAPOMENA] = t
    if ishod == "ne_zovite_vise":
        polja[F.DNC] = True

    if t := _tekst(zeljeni_poziv):
        polja[F.ZELJENI_TEKST] = t
    if _tekst(zeljeni_dan) and _tekst(zeljeni_sat):
        dt = zeit.zeljeno_vrijeme(zeljeni_dan, zeljeni_sat, now)
        stand = zeit.provjeri_zeljeno(dt, now) if dt else "nejasno"
        if stand == "ok":
            polja[F.ZELJENI_VRIJEME] = dt.isoformat(timespec="minutes")
            polja.setdefault(F.ZELJENI_TEKST, f"{zeljeni_dan} {zeljeni_sat}".strip())
        elif stand == "poslije_roka":
            rok = zeit.callback_deadline_phrase(now) or "prije castinga"
            napomene.append(
                "Traženo vrijeme je prekasno: kolega mora nazvati najkasnije "
                f"{rok}. Vrijeme nije zabilježeno, pitaj za ranije vrijeme."
            )
        elif stand == "van_vremena":
            napomene.append(
                "Kolege zovu između devet ujutro i pola osam navečer. Vrijeme nije "
                "zabilježeno, pitaj za vrijeme u tom rasponu."
            )
        else:
            napomene.append(
                "Dan ili sat poziva nisu jasni ili su već prošli. Vrijeme nije "
                "zabilježeno, pitaj još jednom kratko."
            )
    elif ishod == "kasniji_poziv" and not _tekst(zeljeni_poziv):
        napomene.append("Vrijeme poziva nije navedeno. Pitaj kada da kolega nazove.")

    return polja, " ".join(["Zabilježeno.", *napomene]), bool(napomene)


def zapamti_neuspjeh(stanje: Stanje, polja: dict[str, Any]) -> None:
    """Schreiben im Gespräch fehlgeschlagen: Felder für den Abschluss merken."""
    stanje.nespremljeno.update(polja)


def nakon_upisa(stanje: Stanje, polja: dict[str, Any]) -> None:
    """Schreiben gelungen: neuere Werte ersetzen gemerkte; ein gemerktes Anrufverbot bleibt."""
    for kljuc in polja:
        stanje.nespremljeno.pop(kljuc, None)


def zavrsna_polja(
    stanje: Stanje, link_transkript: str | None, *, samo_ishod_i_dnc: bool = False
) -> dict[str, Any]:
    """Felder, die der Agent beim Ende des Anrufs setzt, samt im Gespräch nicht gespeicherter."""
    if stanje.amd == "machine-vm":
        status = STATUS_GOVORNA_POSTA
    elif stanje.amd == "machine-unavailable":
        status = STATUS_NIJE_SE_JAVIO
    elif stanje.kandidat_govorio or stanje.ishod or stanje.nespremljeno.get(F.ISHOD):
        status = STATUS_RAZGOVOR
    else:
        status = STATUS_NIJE_SE_JAVIO
    polja: dict[str, Any] = {
        k: v
        for k, v in stanje.nespremljeno.items()
        if not samo_ishod_i_dnc or k in (F.ISHOD, F.DNC)
    }
    polja[F.DINKO_STATUS] = status
    if status == STATUS_RAZGOVOR and stanje.ishod is None and F.ISHOD not in polja:
        polja[F.ISHOD] = "nejasno"
    if link_transkript:
        polja[F.LINK_TRANSKRIPT] = link_transkript
    return polja


async def spremi_zavrsetak(
    store: Any, stanje: Stanje, link_transkript: str | None
) -> dict[str, Any] | None:
    """Abschluss nach Airtable schreiben; gibt die gespeicherten Felder zurück, sonst None.

    Scheitert der Abschluss mit gemerkten Feldern, folgt ein zweiter Versuch nur mit Status,
    gemerktem Ergebnis und Anrufverbot – ein fehlerhaftes gemerktes Textfeld soll Status,
    Ergebnis und Verbot nicht blockieren.
    """
    polja = zavrsna_polja(stanje, link_transkript)
    try:
        await store.azuriraj(stanje.record_id, polja)
        return polja
    except Exception:
        logger.exception("Abschluss nicht in Airtable gespeichert (record %s)", stanje.record_id)
    if not stanje.nespremljeno:
        return None
    rezerva = zavrsna_polja(stanje, link_transkript, samo_ishod_i_dnc=True)
    try:
        await store.azuriraj(stanje.record_id, rezerva)
    except Exception:
        logger.exception(
            "Abschluss auch ohne gemerkte Felder nicht gespeichert (record %s)", stanje.record_id
        )
        return None
    logger.warning("Abschluss ohne gemerkte Felder gespeichert (record %s)", stanje.record_id)
    return rezerva
