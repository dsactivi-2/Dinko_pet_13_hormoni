"""Dinko als LiveKit-Agent für die Kampagne: ein Tool zum Eintragen des Ergebnisses.

Auflegen übernimmt EndCallTool (end_call). Vergisst das Modell end_call nach einem
abschließenden Ergebnis, legt der Code nach einer Wartezeit selbst auf.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Literal

from livekit.agents import Agent, RunContext, function_tool, get_job_context

from . import zeit
from .airtable import Store
from .ishod import Stanje, obradi_ishod

logger = logging.getLogger("dinko.agent")

# Sekunden bis zum Auflegen durch den Code, wenn das Modell end_call nicht aufruft.
PREKID_POSLIJE_ISHODA = 30.0
PREKID_POSLIJE_GRESKE = 20.0
# Höchstens so lange auf das Ende der laufenden Rede (Abschied) warten, dann auflegen.
GOVOR_MAX_S = 10.0

Ishod = Literal[
    "interes_u_toku",
    "zainteresovan_moze",
    "zainteresovan_ne_moze",
    "nije_zainteresovan",
    "kasniji_poziv",
    "pogresna_osoba",
    "ne_zovite_vise",
    "nejasno",
]


async def _sacekaj_govor(session, najvise: float) -> None:
    """Laufende und dahinter wartende Reden (z. B. den Abschied) ausspielen lassen.

    Wartet, bis keine Rede mehr läuft, insgesamt höchstens ``najvise`` Sekunden.
    """
    petlja = asyncio.get_running_loop()
    kraj = petlja.time() + najvise
    try:
        while True:
            govor = session.current_speech
            ostatak = kraj - petlja.time()
            if govor is None or ostatak <= 0:
                return
            if govor.done():
                # nächste Rede in der Warteschlange kann gleich übernehmen
                await asyncio.sleep(min(0.05, ostatak))
                if session.current_speech is govor:
                    return
                continue
            await asyncio.wait_for(govor.wait_for_playout(), ostatak)
    except Exception:
        logger.info("Rede nicht abgewartet – lege trotzdem auf")


class DinkoKampagne(Agent):
    def __init__(
        self, *, instructions: str, stanje: Stanje, store: Store, tools: list | None = None
    ) -> None:
        super().__init__(instructions=instructions, tools=list(tools or []))
        self._stanje = stanje
        self._store = store
        self._prekid: asyncio.Task[None] | None = None

    def _otkazi_prekid(self) -> None:
        """Geplantes Auflegen abbrechen: ein späteres Ergebnis hält das Gespräch offen."""
        if self._prekid is not None and not self._prekid.done():
            self._prekid.cancel()
        self._prekid = None

    def _zakazi_prekid(self, context: RunContext, sekunde: float) -> None:
        """Sicherheitsnetz: nach dem Abschied auflegen, auch wenn end_call ausbleibt."""
        if self._prekid is not None and not self._prekid.done():
            self._prekid.cancel()

        async def _poklopi() -> None:
            await asyncio.sleep(sekunde)
            logger.info("prekid poziva poslije %.0f s bez end_call", sekunde)
            # Abschied nicht abschneiden: der Job löscht beim Beenden den Raum.
            await _sacekaj_govor(context.session, GOVOR_MAX_S)
            try:
                # Job beenden, nicht nur die Session: erst dann laufen die Shutdown-Callbacks
                # (Abschluss in Airtable, Raum löschen = auflegen). session.shutdown() allein
                # lässt die Leitung offen (LiveKit-Doku „Job lifecycle“, 17.12.2026).
                get_job_context().shutdown(reason="no end_call after outcome")
            except Exception:
                logger.exception("prekid poziva nije uspio")

        self._prekid = asyncio.create_task(_poklopi())

    @function_tool
    async def record_outcome(
        self,
        context: RunContext,
        ishod: Ishod,
        moze_na_casting: Literal["da", "ne", "nepoznato", ""] = "",
        odgovori: str = "",
        napomena_za_kolegu: str = "",
        zeljeni_poziv: str = "",
        zeljeni_dan: str = "",
        zeljeni_sat: str = "",
    ) -> str:
        """Zabilježi stanje ili ishod poziva. Može se pozvati više puta, važi posljednji upis.

        Args:
            ishod: Stanje poziva. interes_u_toku čim osoba prvi put iskaže interes; ostale
                vrijednosti su konačni ishod.
            moze_na_casting: Može li osoba doći na casting: da, ne ili nepoznato.
            odgovori: Odgovori na pitanja o uslovima, onako kako ih je osoba rekla.
            napomena_za_kolegu: Jedna do dvije rečenice za kolegu koji zove.
            zeljeni_poziv: Kada osoba želi poziv kolege, doslovno kako je rekla. Prazno
                znači da kolega zove odmah.
            zeljeni_dan: Dan željenog poziva ako je jasan: danas, sutra, prekosutra ili
                naziv dana u sedmici.
            zeljeni_sat: Sat željenog poziva ako je jasan, na primjer 10:00.
        """
        stanje = self._stanje
        try:
            polja, poruka, otvoreno = obradi_ishod(
                stanje,
                zeit.sada(),
                ishod=ishod,
                moze_na_casting=moze_na_casting,
                odgovori=odgovori,
                napomena_za_kolegu=napomena_za_kolegu,
                zeljeni_poziv=zeljeni_poziv,
                zeljeni_dan=zeljeni_dan,
                zeljeni_sat=zeljeni_sat,
            )
            if otvoreno:
                # Gespräch geht weiter: geplantes Auflegen schon vor dem Schreiben abbrechen,
                # damit es nicht während des Airtable-Aufrufs auslöst.
                self._otkazi_prekid()
            await self._store.azuriraj(stanje.record_id, polja)
        except Exception:
            logger.exception("record_outcome nije uspio (record %s)", stanje.record_id)
            self._zakazi_prekid(context, PREKID_POSLIJE_GRESKE)
            return (
                "Upis nije uspio. Ne spominji grešku kandidatu. Neka se glasovni model "
                "ljubazno pozdravi, zatim pozovi end_call."
            )
        if not (ishod == "interes_u_toku" and stanje.zavrsen()):
            stanje.ishod = ishod
        logger.info("record_outcome: %s (record %s)", ishod, stanje.record_id)
        if stanje.zavrsen() and not otvoreno:
            self._zakazi_prekid(context, PREKID_POSLIJE_ISHODA)
        else:
            self._otkazi_prekid()
        return poruka
