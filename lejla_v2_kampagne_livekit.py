#!/usr/bin/env python3
"""Einstieg: Lejla V2 (Kopie von lejla_kampagne_livekit.py, Agent lejla-v2-kampagne). Ursprünglich: Dinko-Kampagne (ausgehender Kurzanruf, Casting Bihać 18.11.2026).

Ablauf: Kandidat aus den Dispatch-Metadaten `{"record_id": "rec..."}` → Daten aus Airtable
(vor dem Sessionstart) → GPT-Live-Session → warten, bis sich jemand meldet
(Anrufbeantworter-Erkennung) → Gespräch → Ergebnis, Status und Transkript speichern →
Raum löschen (= auflegen).

Gewählt wird nicht hier: Den Anruf startet der Wählautomat (n8n) über LiveKit, wie bei Lina.
Nur zum lokalen Testen ohne Metadaten gilt DINKO_TEST_RECORD_ID.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os

from livekit.agents import (
    AMD,
    AgentServer,
    AgentSession,
    CloseEvent,
    ConversationItemAddedEvent,
    JobContext,
    cli,
    room_io,
)
from livekit.plugins import silero
from livekit.plugins.openai.realtime import GPTLiveModel
from voice_hormones import install as hormone_install

# Plugins müssen beim Start im Hauptthread geladen werden, nicht erst im Anruf.
try:
    from livekit.plugins import ai_coustics
except ImportError:  # ohne das Paket läuft Dinko ohne Rauschunterdrückung
    ai_coustics = None

from lejla_v2_kampagne import prompts, r2, zeit
from lejla_v2_kampagne.agent import DinkoKampagne, ZavrsiPoziv
from lejla_v2_kampagne.airtable import AirtableStore, gueltige_record_id
from lejla_v2_kampagne.config import (
    AGENT_NAME,
    CAMPAIGN_ID,
    HORMONE_PROFIL,
    VERSION,
    VOICE_MODEL_STANDARD,
    F,
    hormone_an,
)
from lejla_v2_kampagne.dialog import DialogProtokoll
from lejla_v2_kampagne.ishod import Stanje, zavrsna_polja
from lejla_v2_kampagne.telemetrie import setup_langfuse, umgebung
from lejla_v2_kampagne.tisina import Tisina

logger = logging.getLogger("lejla_v2.kampagne")

# Lejla V2: LiveKit stellt jeder Anweisung an GPT-Live (generate_reply) einen englischen Satz
# voran („Immediately follow the instruction below …“). Hier auf Bosnisch ersetzt. Das sind
# interne Konstanten von LiveKit (livekit-agents 1.9.2, llm/_realtime/gpt_live.py); fehlen sie
# in einer anderen Version, bleibt LiveKits Text, und der Start läuft trotzdem.
GOVORI_ODMAH = "Ne čekaj da osoba prva progovori. Nakon toga zastani i slušaj."
LIVEKIT_UVODI = {
    "_SPEAK_NOW": GOVORI_ODMAH,
    "_ASK_INSTRUCTED": f"Odmah slijedi uputu ispod. {GOVORI_ODMAH}",
    "_ASK_TYPED": f"Odgovori osobi sada, ne ponavljaj šta je rekla. {GOVORI_ODMAH}",
    "_ASK_BARE": f"Odgovori osobi sada. {GOVORI_ODMAH}",
}


def _uvodi_na_bosanskom() -> bool:
    try:
        from livekit.agents.llm._realtime import gpt_live as _gl
    except ImportError:
        return False
    if not all(hasattr(_gl, k) for k in LIVEKIT_UVODI):
        logger.warning("LiveKit-Uvodi nicht gefunden – englische Einleitung bleibt")
        return False
    for k, v in LIVEKIT_UVODI.items():
        setattr(_gl, k, v)
    return True


_uvodi_na_bosanskom()

STANDARD_STIMME = "nuri"  # eingebaute OpenAI-Stimme (GPT-Live, weiblich); tauschen per DINKO_VOICE_ID
# AMD-Abschlussgründe, bei denen kein Mensch in der Leitung ist (livekit-agents 1.9,
# ``AMDReason``): der Anruf endet vor dem Audio, oder die angerufene Person legt während der
# Erkennung auf. Ungated AMD meldet dann die Kategorie „uncertain“.
LEERER_ANRUF = frozenset({"participant_missing", "participant_disconnected"})
# Maschinen, bei denen sofort aufgelegt wird. Ein IVR-Menü kann Lejla nicht bedienen
# (ohne Gating gibt AMD kein DTMF-Tool).
AUFLEGEN_BEI = frozenset({"machine-unavailable", "machine-ivr"})


def _record_id(ctx: JobContext) -> str | None:
    meta = (ctx.job.metadata or "").strip()
    if meta:
        try:
            rid = str(json.loads(meta).get("record_id") or "")
        except (ValueError, AttributeError):
            rid = ""
    else:
        rid = os.getenv("DINKO_TEST_RECORD_ID", "")
    if gueltige_record_id(rid):
        return rid
    logger.error("Kein gültiges record_id in den Dispatch-Metadaten")
    return None


def _sekunden(name: str, standard: float) -> float:
    try:
        return float(os.getenv(name, str(standard)))
    except ValueError:
        return standard


def _amd_optionen() -> dict:
    """Optionen der Anrufbeantworter-Erkennung (livekit-agents 1.9, nur Klassifizierung).

    DINKO_AMD_NO_SPEECH_S ist die Zeit ohne ein Wort der Person, nach der die Erkennung
    aufgibt (``idle_timeout``, LiveKit-Standard zehn Sekunden). Danach sagt Lejla „Halo?“.
    Leer oder ungültig = 5 Sekunden (Standard dieses Projekts), 0 = LiveKit-Standard. Der Klassifizierer-Prompt ist ab 1.9 fest eingebaut;
    DINKO_AMD_PROMPT und der bosnische Zusatz entfallen.
    """
    opts: dict = {}
    no_speech = _sekunden("DINKO_AMD_NO_SPEECH_S", 5.0)
    if no_speech > 0:
        opts["idle_timeout"] = no_speech
    return opts


def _voice_model() -> str:
    """GPT-Live-Modell; leer oder nicht gesetzt = Standard. Rollback: DINKO_VOICE_MODEL=gpt-live-1."""
    return os.getenv("DINKO_VOICE_MODEL", "").strip() or VOICE_MODEL_STANDARD


def _hormone_kit(voice_model: str):
    """Gesprächslage je Gespräch. Aus (DINKO_HORMONES=false): ändert weder Prompts noch Tools."""
    return hormone_install(HORMONE_PROFIL, model=f"openai/{voice_model}", enabled=hormone_an())


def _voice_instructions(ctx_daten: dict, voice_model: str, kit) -> str:
    """Stimm-Prompt mit Hormon-Abschnitt; Delegations-Auslöser passend zum Modell."""
    tekst = kit.voice_instructions(
        prompts.voice_instructions(ctx_daten, voice_model, situacija=kit.enabled)
    )
    return prompts.delegation_fuer_modell(tekst, voice_model)


def _stimme() -> str | dict[str, str]:
    v = os.getenv("DINKO_VOICE_ID", STANDARD_STIMME).strip() or STANDARD_STIMME
    return {"id": v} if v.startswith("voice_") else v


def _responses_options(ctx_daten: dict, kit=None) -> dict:
    """Backend-Modell hinter GPT-Live. Leere Umgebungsvariable = Option weglassen.

    ``kit`` (voice-hormones) ergänzt den Backend-Prompt um den Abschnitt zur Gesprächslage;
    ausgeschaltet oder ohne Kit bleibt er unverändert.
    """
    instructions = prompts.backend_instructions(ctx_daten)
    if kit is not None:
        instructions = kit.backend_instructions(instructions)
    opts: dict = {
        "model": os.getenv("DINKO_BACKEND_MODEL", "gpt-6-luna"),
        "instructions": instructions,
        "parallel_tool_calls": False,
        "tool_choice": "auto",
    }
    if effort := os.getenv("DINKO_BACKEND_REASONING", "low").strip():
        opts["reasoning"] = {"effort": effort}
    return opts


def _tekst_iz_historije(history) -> str:
    linije = []
    for item in getattr(history, "items", None) or []:
        role = getattr(item, "role", None)
        if role not in ("user", "assistant"):
            continue
        tekst = (getattr(item, "text_content", None) or "").strip()
        if tekst:
            linije.append(("Kandidat: " if role == "user" else "Lejla: ") + tekst)
    return "\n".join(linije)


def _room_options() -> room_io.RoomOptions:
    """Rauschunterdrückung wie bei Lina (GSM-Leitung). Aus mit DINKO_NOISE_CANCELLATION=0."""
    if os.getenv("DINKO_NOISE_CANCELLATION", "1") != "1":
        return room_io.RoomOptions()
    if ai_coustics is None:
        logger.warning("ai_coustics nicht installiert – ohne Rauschunterdrückung")
        return room_io.RoomOptions()
    try:
        return room_io.RoomOptions(
            audio_input=room_io.AudioInputOptions(
                noise_cancellation=ai_coustics.audio_enhancement(
                    model=ai_coustics.EnhancerModel.QUAIL_VF_S
                ),
            ),
        )
    except Exception:
        logger.exception("Rauschunterdrückung nicht verfügbar – ohne weiter")
        return room_io.RoomOptions()


async def _auflegen(ctx: JobContext) -> None:
    """Raum löschen: trennt auch den SIP-Teilnehmer, die Leitung wird frei."""
    try:
        await ctx.delete_room()
    except Exception:
        logger.info("Raum war schon geschlossen")


server = AgentServer()


@server.rtc_session(agent_name=AGENT_NAME)
async def entrypoint(ctx: JobContext) -> None:
    record_id = _record_id(ctx)
    if not record_id:
        await _auflegen(ctx)
        ctx.shutdown(reason="no record_id")
        return
    ctx.log_context_fields = {"room": ctx.room.name, "record_id": record_id}

    # Langfuse (optional): vor dem Sessionstart, damit alle Spans ankommen.
    langfuse = setup_langfuse(
        metadata={
            "langfuse.session.id": ctx.room.name,
            "dinko.record_id": record_id,
            "dinko.kampanja": CAMPAIGN_ID,
        }
    )
    trace_provider, dialog_prozessor = langfuse if langfuse else (None, None)
    if trace_provider is not None:

        async def flush_trace() -> None:
            trace_provider.force_flush()

        ctx.add_shutdown_callback(flush_trace)

    # Daten VOR dem Sessionstart holen. Ohne Kontext wird nicht gesprochen.
    store = AirtableStore()
    try:
        polja = await store.ucitaj(record_id)
    except Exception:
        logger.exception("Daten aus Airtable nicht geladen")
        await _auflegen(ctx)
        ctx.shutdown(reason="pre-call fetch failed")
        return
    if polja.get(F.DNC):
        logger.warning("Anrufverbot gesetzt – kein Gespräch")
        await _auflegen(ctx)
        ctx.shutdown(reason="do not call")
        return

    stanje = Stanje(record_id=record_id)
    ctx_daten = prompts.kontekst(polja, zeit.sada())

    tisina_s = _sekunden("DINKO_SILENCE_S", 7.0)
    voice_model = _voice_model()
    logger.info("GPT-Live-Modell: %s", voice_model)
    logger.info("Stimme: %s", _stimme())
    kit = _hormone_kit(voice_model)
    logger.info("Hormone: %s", "an" if kit.enabled else "aus")
    session = AgentSession(
        llm=GPTLiveModel(
            model=voice_model,
            voice=_stimme(),
            delegation="responses",
            responses_options=_responses_options(ctx_daten, kit),
        ),
        # GPT-Live steuert Turns selbst; die VAD ist nötig, damit Unterbrechen die
        # Wiedergabe stoppt.
        vad=silero.VAD.load(),
        userdata=stanje,
        # Stille auf beiden Seiten: nach so vielen Sekunden fragt Dinko einmal nach.
        user_away_timeout=tisina_s if tisina_s > 0 else None,
    )

    async def _nachfragen() -> None:
        handle = session.generate_reply(instructions=prompts.PROVJERA_TISINE)
        await handle.wait_for_playout()

    tisina = Tisina(
        nachfragen=_nachfragen,
        auflegen=lambda grund: ctx.shutdown(reason=grund),
        nach_s=_sekunden("DINKO_SILENCE_HANGUP_S", 8.0),
        gespraech_fertig=stanje.zavrsen,
    )

    @session.on("user_state_changed")
    def _stanje_kandidata(ev) -> None:
        tisina.user_state(str(getattr(ev, "new_state", "")))

    protokoll = DialogProtokoll()
    if dialog_prozessor is not None:
        dialog_prozessor.binde(
            protokoll, {"record_id": record_id, "umgebung": umgebung(), "version": VERSION}
        )

    @session.on("conversation_item_added")
    def _item(ev: ConversationItemAddedEvent) -> None:
        protokoll.dodaj(ev.item)
        role = getattr(ev.item, "role", None)
        if role == "user" and (getattr(ev.item, "text_content", None) or "").strip():
            stanje.kandidat_govorio = True
        elif role == "assistant":
            stanje.dinko_govorio = True

    @session.on("speech_created")
    def _govor(_ev) -> None:
        stanje.dinko_govorio = True

    @session.on("agent_state_changed")
    def _stanje_agenta(ev) -> None:
        if getattr(ev, "new_state", "") == "speaking":
            stanje.dinko_govorio = True

    @session.on("user_input_transcribed")
    def _kandidat(ev) -> None:
        if (getattr(ev, "transcript", "") or "").strip():
            stanje.kandidat_govorio = True

    @session.on("close")
    def _kraj(ev: CloseEvent) -> None:
        protokoll.abschluss = {
            "ishod": stanje.ishod,
            "amd": stanje.amd,
            "razlog_kraja": str(getattr(ev, "reason", "") or ""),
            "tags": kit.session_tags(),
        }
        if kit.enabled:
            logger.info("Hormone am Ende: %s", ", ".join(kit.session_tags()))
        protokoll.beendet = True

    async def spremi_na_kraju() -> None:
        """Status, Ergebnis und Transkript speichern, dann den Raum löschen (auflegen)."""
        if not stanje.sacuvano:
            stanje.sacuvano = True
            link = None
            try:
                transkript = _tekst_iz_historije(session.history)
                if transkript:
                    key = f"dinko/{umgebung()}/{record_id}/{zeit.sada():%Y%m%dT%H%M%S}.txt"
                    link = await r2.stavi(key, transkript)
            except Exception:
                logger.exception("Transkript nicht gespeichert")
            try:
                await store.azuriraj(record_id, zavrsna_polja(stanje, link))
            except Exception:
                logger.exception("Abschluss nicht in Airtable gespeichert")
        await _auflegen(ctx)

    ctx.add_shutdown_callback(spremi_na_kraju)

    agent = DinkoKampagne(
        instructions=_voice_instructions(ctx_daten, voice_model, kit),
        stanje=stanje,
        store=store,
        tools=[ZavrsiPoziv(end_instructions=None, ignore_on_enter=True), *kit.tools],
    )
    kit.bind(agent)
    await session.start(agent=agent, room=ctx.room, room_options=_room_options())
    await ctx.connect()

    # Harte Obergrenze: kein Anruf belegt die Leitung länger als DINKO_MAX_CALL_S.
    max_s = _sekunden("DINKO_MAX_CALL_S", 480.0)
    if max_s > 0:

        async def _obergrenze() -> None:
            await asyncio.sleep(max_s)
            logger.warning("Obergrenze von %.0f s erreicht – auflegen", max_s)
            ctx.shutdown(reason="max duration")

        obergrenze = asyncio.create_task(_obergrenze())

        async def _obergrenze_beenden() -> None:
            obergrenze.cancel()

        ctx.add_shutdown_callback(_obergrenze_beenden)

    # Nicht sofort reden: warten, bis sich die angerufene Person meldet.
    try:
        async with AMD(
            session,
            # Der Standard-STT von AMD ist in der EU-Region nicht verfügbar (Erfahrung aus
            # dem Lina-Projekt); Nova-3 hat einen EU-Endpunkt und Bosnisch.
            stt=os.getenv("DINKO_AMD_STT", "deepgram/nova-3:bs"),
            # GPT-Live erkennt Sprecherwechsel selbst (server-side turn detection); dann
            # verlangt AMD ab 1.9 gate_replies=False: nur einordnen, Antworten nicht halten.
            gate_replies=False,
            **_amd_optionen(),
        ) as detector:
            amd = await detector.execute()
        stanje.amd = str(getattr(amd.category, "value", amd.category))
        amd_grund = str(getattr(amd.reason, "value", amd.reason) or "")
        logger.info("AMD category=%s reason=%s", stanje.amd, amd_grund)
    except Exception:
        logger.exception("AMD fehlgeschlagen – weiter wie Mensch")
        stanje.amd = "fehler"
        amd_grund = ""

    # Niemand in der Leitung (nicht abgenommen, besetzt, aufgelegt): sofort beenden statt
    # 4 s zu warten und in einen leeren Raum zu sprechen. Am 16.11. betraf das 160 von 273
    # Anrufen; die Begrüßung ins Leere erzeugte „did not start speaking“-Fehler.
    if stanje.amd == "uncertain" and amd_grund in LEERER_ANRUF:
        logger.info("Niemand in der Leitung (%s) – auflegen", amd_grund)
        ctx.shutdown(reason=f"no participant: {amd_grund}")
        return

    if stanje.amd in AUFLEGEN_BEI or stanje.amd == "machine-vm":
        # Ohne Gating kann die Stimme schon angefangen haben; sie hört jetzt auf.
        try:
            await session.interrupt(force=True)
        except Exception:
            logger.exception("Unterbrechen nach Maschinen-Erkennung fehlgeschlagen")

    if stanje.amd == "machine-vm":
        try:
            handle = session.generate_reply(instructions=prompts.GOVORNA_POSTA)
            await handle.wait_for_playout()
        except Exception:
            logger.exception("Nachricht auf der Mailbox fehlgeschlagen")
        ctx.shutdown(reason="voicemail")
        return
    if stanje.amd in AUFLEGEN_BEI:
        ctx.shutdown(reason=stanje.amd)
        return

    # Ab jetzt gilt die Stille-Behandlung. War es während der Erkennung schon still, steht
    # der Zustand auf „away“ und der Zähler muss neu anlaufen.
    tisina.aktiviere()
    try:
        session.reset_away_timer()
    except Exception:
        logger.exception("Stille-Zähler nicht neu gestartet")

    # Abgenommen, aber still: nach DINKO_AMD_NO_SPEECH_S ohne ein Wort fragt Dinko kurz
    # „Halo?“ und wartet. Die Vorstellung folgt erst auf eine Antwort (Regeln in POČETAK);
    # bleibt es still, übernimmt die Stille-Behandlung (nachfragen, dann auflegen).
    if stanje.amd == "uncertain" and amd_grund == "idle_timeout":
        logger.info("Abgenommen, aber still – Dinko fragt „Halo?“")
        try:
            session.generate_reply(instructions=prompts.POZDRAV_TISINA)
        except Exception:
            logger.exception("„Halo?“ nach Stille fehlgeschlagen")

    # Sicherheitsnetz: Meldet sich ein Mensch und Dinko bleibt still, begrüßt der Code.
    try:
        warten = float(os.getenv("DINKO_GREETING_FALLBACK_S", "4"))
    except ValueError:
        warten = 4.0
    # Nach „Halo?“ (oder jeder anderen Antwort) ist dinko_govorio schon True: generate_reply
    # löst „speech_created“ sofort aus, die Ersatz-Begrüßung entfällt dann.
    if warten > 0:
        await asyncio.sleep(warten)
        if not stanje.dinko_govorio:
            logger.info("Dinko war still – Begrüßung durch den Code")
            try:
                session.generate_reply(instructions=prompts.POZDRAV_REZERVA)
            except Exception:
                logger.exception("Begrüßung durch den Code fehlgeschlagen")


if __name__ == "__main__":
    cli.run_app(server)
