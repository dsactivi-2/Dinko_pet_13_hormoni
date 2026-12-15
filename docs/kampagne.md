# Dinko-Kampagne: Casting Bihać, Mittwoch 18.11.2026

Kurzer ausgehender Anruf an frühere JobStep-Bewerber: Stelle vorstellen, Interesse und
Teilnahme am Casting klären, zwei bis drei Voraussetzungen fragen, Rückruf eines Kollegen
ankündigen. Keine Weiterleitung in dieser Version.

Der v2-Code (`dinko_v2_*.py`) ist unverändert. Die Kampagne liegt in `dinko_kampagne/`,
Einstieg ist `dinko_kampagne_livekit.py`, Agent-Name `dinko-kampagne`.

## Stand der Prüfung

Geprüft: Datumslogik, Wunschzeit, Abbildung auf Airtable-Felder, Pflichtüberschriften der
Prompts und ihre Fassung je Sprachmodell, Registrierung der Tools, Import des Einstiegs mit
`livekit-agents==1.9.2` (`python3 -m unittest discover -s tests` mit installierten Paketen aus
`requirements.txt`; ohne sie werden die LiveKit-Tests übersprungen und gelten nicht als geprüft).

Nicht geprüft: echter Anruf, Anrufbeantworter-Erkennung, Auflegen, Stimme, Docker-Build,
Schreiben in die echte Airtable-Tabelle, Transkript-Ablage, Langfuse. Das zeigt erst ein
Testanruf.

## Ablauf eines Anrufs

1. Der Wählautomat (n8n) startet den Anruf über LiveKit und übergibt
   `{"record_id": "rec..."}` als Dispatch-Metadaten. Der Agent wählt nicht selbst.
2. Der Agent liest den Datensatz aus Airtable. Ins Modell gehen nur Vorname, Nachname,
   Führerschein und die Kampagnen-Fakten, keine Telefonnummer. Die Ausbildung
   (`Kvalifikacija`) bleibt in Airtable für die Kollegen; Dinko kennt sie nicht und spricht
   weder über Schule noch über Beruf. Ist der Führerschein aus dem CRM bekannt, fragt Dinko
   nicht mehr danach.
3. Dinko wartet, bis sich jemand meldet (Anrufbeantworter-Erkennung). Bei Mailbox: kurze
   Nachricht, dann auflegen.
4. Das Backend-Modell trägt das Ergebnis mit `record_outcome` ein, zuerst
   `interes_u_toku`, am Ende das abschließende Ergebnis, und legt mit `end_call` auf.
5. Am Ende schreibt der Agent `Dinko status` und den Transkript-Link und löscht den Raum.
   Damit ist die Leitung frei.

Sicherheitsnetze im Code:

- Meldet die Anrufbeantworter-Erkennung, dass niemand in der Leitung ist (nicht abgenommen,
  besetzt, während der Erkennung aufgelegt – `participant_missing`,
  `participant_disconnected`), legt der Code sofort auf. Vorher wartete er 4 Sekunden und
  sprach die Begrüßung in den leeren Raum; am 16.11. betraf das 160 von 273 Anrufen.
- Nimmt jemand ab und sagt 5 Sekunden lang nichts (`DINKO_AMD_NO_SPEECH_S`, 0 lässt den
  LiveKit-Standard von 10 Sekunden), sagt Dinko nur kurz „Halo?“ und wartet. Vorgestellt wird
  erst, wenn die Person antwortet.
- Bleibt Dinko nach dem Abheben still, begrüßt der Code nach 4 Sekunden
  (`DINKO_GREETING_FALLBACK_S`, 0 schaltet es ab).
- Ruft das Modell `end_call` nicht auf, legt der Code 30 Sekunden nach dem abschließenden
  Ergebnis auf. Ist es nach dem Ergebnis still, schon nach `DINKO_SILENCE_S`.
- Stille: Schweigen beide Seiten 7 Sekunden (`DINKO_SILENCE_S`), fragt Dinko „Halo, jesi li
  tu?“. Kommt 8 Sekunden danach nichts (`DINKO_SILENCE_HANGUP_S`), legt der Code auf.
  Höchstens zwei Nachfragen pro Anruf, bei der dritten Stille wird aufgelegt.
- Obergrenze: Nach 8 Minuten (`DINKO_MAX_CALL_S`) legt der Code in jedem Fall auf.
- Anrufbeantworter-Erkennung (livekit-agents 1.9): nur Klassifizierung
  (`gate_replies=False`), weil GPT-Live Sprecherwechsel selbst erkennt. Der Agent antwortet
  ohne Wartezeit; erkennt AMD eine Maschine, unterbricht der Code ihn. Mailbox
  (`machine-vm`): kurze Nachricht, dann auflegen. `machine-unavailable` und `machine-ivr`:
  sofort auflegen. Anruf-Screening (`machine-screening`): weiter wie bei einem Menschen.
  Ohne ein Wort nach `DINKO_AMD_NO_SPEECH_S` (`idle_timeout`) sagt der Agent „Halo?“.
  Der Klassifizierer-Prompt ist ab 1.9 fest eingebaut; den bosnischen Zusatz und
  `DINKO_AMD_PROMPT` gibt es nicht mehr.
- Datum und Uhrzeit rechnet der Code (`dinko_kampagne/zeit.py`), nicht das Modell.

## Airtable

Basis „GIG Casting“, Tabelle „Dinko – Kandidati“ (`tbl7UjnrJQXGzFPKH`).

| Wer | Schreibt |
|---|---|
| Import | `Ime`, `Prezime`, `Telefon (E.164)`, `Kvalifikacija (školovanje)`, `Vozačka dozvola`, `Vozačke kategorije`, `Lista`, `Prioritet`, `Redoslijed poziva`, `Poziv odobren`, dazu CRM-Felder, die Dinko nicht nutzt |
| Wählautomat (n8n) | `Dinko status` = „u toku“, `Broj pokušaja`, `Zadnji poziv`, `Sljedeći pokušaj`, `Pokušaj ID` |
| Agent im Gespräch | `Ishod`, `Može na casting`, `Odgovori`, `Napomena za kolegu`, `Željeni poziv (tekst)`, `Željeni poziv (vrijeme)`, `Ne zovi (DNC)` |
| Agent am Ende | `Dinko status` (razgovor obavljen / nije se javio / govorna pošta), `Link transkript`, `Ishod` = „nejasno“, falls gesprochen wurde und nichts eingetragen ist |
| Meldung (n8n) | `Obavijest poslana`, `Obavijest poslana (vrijeme)`, `Podsjetnik poslan` |
| Kollege | `Kolega preuzeo`, `Rezultat kolege` |

## Meldung an die Kollegen (n8n)

Bedingung: `Ishod` ist `interes_u_toku`, `zainteresovan_moze` oder `kasniji_poziv`,
`Dinko status` ist nicht „u toku“ (das Gespräch ist beendet) und `Obavijest poslana` ist
leer. Die Meldung geht also erst nach dem Gespräch hinaus: Der Kollege ruft nicht an,
während der Kandidat noch mit Dinko spricht, und die Wunschzeit steht schon fest.

`Željeni poziv (vrijeme)` leer = jetzt anrufen. Gefüllt = zu dieser Zeit anrufen, mit einer
Erinnerung kurz vorher.

## Rückrufzeit

Standard: Kollege ruft in den nächsten Minuten an. Nennt der Kandidat eine andere Zeit,
gilt seine Zeit. Der Code nimmt nur Zeiten an, die in der Zukunft liegen, zwischen 09:00
und 19:30 und vor `DINKO_CALLBACK_DEADLINE` (Standard Dienstag 17.11.2026, 19:30; Annahme,
vom Auftraggeber noch nicht bestätigt). Sonst bekommt Dinko den Hinweis, nach einer anderen
Zeit zu fragen.

## Sprachmodell

Standard ist `gpt-live-1.1` (`VOICE_MODEL_STANDARD` in `config.py`), überschreibbar mit
`DINKO_VOICE_MODEL`. Laut OpenAI transkribiert 1.1 genauer und hält Akzent und Stimme über
Sprachen hinweg konsistenter als `gpt-live-1`; Preis und Schnittstelle sind gleich.

Der Stimm-Prompt unterscheidet sich je Modell nur in den Delegations-Auslösern: für
`gpt-live-1.1` „Delegate to the backend“ / „Do not delegate“, für `gpt-live-1`
`Generate <|SpawnThinking|>` / `Do not generate <|SpawnThinking|>` ([Prompting
GPT-Live](https://developers.openai.com/api/docs/guides/live-prompting), abgerufen
14.12.2026). `prompts.voice_instructions(ctx, model)` setzt die passende Fassung ein; die
Fassung für `gpt-live-1` ist byte-gleich zum Stand vor dem Upgrade (Test).

Rollback ohne Codeänderung: `DINKO_VOICE_MODEL=gpt-live-1` als Secret setzen und den Agent
neu starten; sonst Revert des PR.

Abhängigkeiten: `livekit-agents` und Plugins `1.9.2` (Upgrade aus [Issue
#4](https://github.com/dsactivi-2/Dinko_pet_13_hormoni/issues/4), Anrufbeantworter-Erkennung
auf die Schnittstelle ab 1.9.0 umgebaut).

Datenstandort (Entscheidung Denis, 14.12.2026): Dinko telefoniert außerhalb der EU und
braucht keine EU-Verarbeitung. GPT-Live läuft direkt über den eigenen OpenAI-Schlüssel mit
dem Plugin (`GPTLiveModel`, Standard-Endpunkt `api.openai.com`), ohne `OPENAI_BASE_URL`,
ohne EU-Projekt und ohne LiveKit Inference.

Neues Modell oder neue Pakete zuerst unter eigenem Agent-Namen (`DINKO_AGENT_NAME`) testen,
nie gegen den produktiven Agenten.

## Gesprächslage (Hormone)

Dinko nutzt das Paket voice-hormones v0.3.0 (privates Repo `dsactivi-2/voice-hormones`). Das Wheel
liegt unter `vendor/` und steht in `requirements.txt`; der Docker-Build braucht dafür keinen
GitHub-Zugang. Profil: `dinko_kampagne/hormones.toml` (auf Basis `recruiting_bs`, freigegeben von
Denis am 14.12.2026).

- Schalter nur im Code: `DINKO_HORMONES`. **Standard an**; nur `false` schaltet aus. Kein
  Airtable-Feld, kein Dashboard. Beim Gesprächsstart steht im Log `Hormone: an` bzw. `aus`.
- Aus ist aus: Mit `DINKO_HORMONES=false` sind Stimm-Prompt, Backend-Prompt und Tools byte-gleich
  zum Stand ohne Hormone (Test).
- Ablauf an: Der Stimm-Prompt bekommt den Abschnitt „Situacija u razgovoru“ mit dem Auslöser
  „Delegate to the backend“ bei einem Lagewechsel; das Backend meldet die Lage mit dem Tool
  `update_hormones`; bei einem Profilwechsel geht ein kurzer Hinweis per `append_instructions` an
  GPT-Live. Bei `gpt-live-1` setzt der Code die Auslöser auch im Hormon-Abschnitt in die
  `<|SpawnThinking|>`-Fassung.
- Am Gesprächsende stehen die Tags (`hormones:on`, `hormone_profile:…`) im Abschluss des
  Protokolls und im Log. Der Grund aus dem Tool wird nie gespeichert oder geloggt (Test).
- Im Betrieb ausschalten: Secret `DINKO_HORMONES=false` setzen und den Agent neu starten.
- Offen: EU AI Act (zählt die Lage als Emotionserkennung?) ist rechtlich nicht geklärt. Das Profil
  wertet nur Gesagtes aus, nicht die Stimme („Ne zaključuj o osjećajima na osnovu glasa“).

Vergleichsszenen mit und ohne Modul: [hormone-szenen.md](hormone-szenen.md).

## Lejla (weibliche Kopie)

Lejla ist eine eigene Kopie der Kampagne: `lejla_kampagne/` und `lejla_kampagne_livekit.py`,
Agent-Name `lejla-kampagne`, Stimme standardmäßig `gleam` (eingebaute OpenAI-Stimme, nordamerikanisches
Englisch; tauschen mit `DINKO_VOICE_ID`). Dinkos Code bleibt unverändert; Änderungen an Lejla
wirken nicht auf Dinko und umgekehrt (Verbesserungen bei Bedarf in beiden nachziehen).

Unterschiede zu Dinko: Name und weibliche Formen in allen Prompts und im Hormon-Profil
(`lejla_kampagne/hormones.toml`, Name `lejla_kampagne`), im Abschnitt JEZIK zwei Sätze zum
Sarajevo-Akzent, Transkript mit `Lejla:`, Logger `lejla.*`. Laut OpenAI („Prompting GPT-Live for
languages and regional accents“, abgerufen 14.12.2026) ist ein Akzent per Prompt nicht garantiert;
für einen echten Sarajevo-Akzent wäre eine eigene Stimme per Beschreibung (Prompt-to-voice) der
nächste Schritt.

Lokaler Test mit eigener Datei `.env.lejla` (Kopie von `.env.local`, durch `.gitignore` ausgeschlossen):

```zsh
cp .env.local .env.lejla && chmod 600 .env.lejla
sed -i '' -E '/^DINKO_(PERSONA|VOICE_ID)=.*/d' .env.lejla
source .venv-test/bin/activate
set -a; source .env.lejla; set +a
lk agent dev lejla_kampagne_livekit.py
```

Stimmen vergleichen: lokales Dashboard `tools/voice_testing/` (Hörprobe, Live-Start je Stimme, Bewertung 0–10, Auswahl), siehe dortiges README.

Deploy in LiveKit Cloud: `lk agent deploy` baut aus dem Arbeitsordner mit dessen `Dockerfile`
(LiveKit-Doku „Deploy agents“, abgerufen 14.12.2026). Das `Dockerfile` im Repo startet Dinko;
für Lejla ist der Deploy-Weg noch offen.

### Lejla V2

Lejla V2 ist eine weitere Kopie, damit Lejla selbst unverändert bleibt: `lejla_v2_kampagne/` und
`lejla_v2_kampagne_livekit.py`, Agent-Name `lejla-v2-kampagne`, Hormon-Profil `lejla_v2_kampagne`
(Werte, Regeln und Hinweise wie bei Lejla). Unterschiede zu Lejla (Stand 15.12.2026, Wunsch von
Denis: keine einzige Anweisung auf Englisch oder Deutsch):

- Akzent-Absatz im Abschnitt JEZIK neu: positiv beschrieben (Melodie, kurzes gerolltes `r`,
  Betonung am Wortanfang, Beispielwörter), ohne das Wort „engleski“.
- Alle Überschriften und Auslöser auf Bosnisch, auch die der Delegation:
  `Signali slušanja:`, `Prekidanje:`, `Prosljeđivanje:`, `Alati pozadinskog modela:`,
  `Proslijedi pozadinskom modelu kada:`, `Ne prosljeđuj kada:`. „Backend“ heißt „pozadinski model“.
- Werkzeuge: `zabiljezi_ishod` (statt `record_outcome`), `zavrsi_poziv` (statt LiveKits `end_call`,
  gleiches Verhalten, bosnische Beschreibung, Klasse `ZavrsiPoziv`), `javi_situaciju`
  (statt `update_hormones`).
- Kontext heißt `PODACI_POZIVA`, alle Schlüssel bosnisch (`kandidat`, `ponuda`, `pitanja_o_uslovima` …).
- Hormon-Profil: Situationen, Stärken (`slabo`, `srednje`, `jako`), Antwort des Werkzeugs und
  Beschreibungen auf Bosnisch.
- LiveKit stellt jeder Anweisung an GPT-Live einen englischen Satz voran; V2 ersetzt ihn beim Start
  (interne Konstanten in `livekit/agents/llm/_realtime/gpt_live.py`, livekit-agents 1.9.2).

Weicht bewusst vom Leitfaden `skills/gpt-live-prompting-guide` ab, der die Auslöser englisch
verlangt. Ob GPT-Live mit bosnischen Auslösern zuverlässig delegiert (Ergebnis in Airtable,
Auflegen), zeigt nur der Test. Englisch bleiben nur Dinge, die das Modell nicht als Text liest:
die Parameternamen `situation`, `intensity`, `reason` im Schema von `javi_situaciju` (fest im Paket
voice-hormones) und die internen Profilnamen der Hormone. Lejlas Prompts bleiben byte-gleich
(Test `test_lejla_bleibt_unveraendert` in `tests/test_lejla_v2.py`).

Lokaler Test im Ordner mit `.env.lejla` (Agent-Name überschreiben, weil `.env.lejla`
`DINKO_AGENT_NAME=lejla-kampagne` setzt):

```zsh
source .venv/bin/activate
set -a; source .env.lejla; set +a
export DINKO_AGENT_NAME=lejla-v2-kampagne
lk agent dev lejla_v2_kampagne_livekit.py
```

## Repository und Prüfungen

Haupt-Repo ist seit 14.12.2026 das private `dsactivi-2/Dinko_pet_13_hormoni`. Das frühere
öffentliche Repo `d-selmanovic/Dinko_Petak_13th` bleibt auf dem Stand `47db558` (GPT-Live 1.1,
ohne Hormone) und wird nicht weiterentwickelt. Lokale Arbeitskopien müssen auf das private Repo
zeigen (`git remote -v`), sonst fehlen Hormone und Security-Workflow.

`main` ist per Ruleset „main schützen“ geschützt: Änderungen nur per Pull Request, kein
Force-Push, kein Löschen; Pflicht-Prüfungen `Kampagne unit tests with LiveKit packages`,
`V2 LiveKit configuration`, `Secret-Scan (gitleaks)` und `Abhängigkeiten (pip-audit)`.

Lokaler Test vor jedem Deploy: `lk agent dev dinko_kampagne_livekit.py` mit
`DINKO_TEST_RECORD_ID` (Testdatensatz in „Dinko – Kandidati“) und dem Link zur Agent Console aus
der Ausgabe (`deployment=dev-…`). Im Log müssen `GPT-Live-Modell: gpt-live-1.1` und
`Hormone: an` stehen. Der Airtable-Token braucht `data.records:read` und `data.records:write`.

Schlüssel für den lokalen Test liegen in `.env.local` (Kopie von `.env.example`, `chmod 600`,
durch `.gitignore` ausgeschlossen). Der Code lädt keine `.env`-Datei selbst; vor dem Start:

```zsh
source .venv-test/bin/activate
set -a; source .env.local; set +a
export DINKO_TEST_RECORD_ID='rec…'
lk agent dev dinko_kampagne_livekit.py
```

`DINKO_VOICE_MODEL`, `DINKO_VOICE_ID` und `DINKO_HORMONES` leer lassen: dann gelten
`gpt-live-1.1`, die eigene Stimme und Hormone an. Schlüssel nie in `.env.example` eintragen.
Leere Zeilen wie `LANGFUSE_PUBLIC_KEY=` überschreiben beim `source` bereits gesetzte Werte
(Folge: „Langfuse nicht konfiguriert – Tracing aus“). Nicht genutzte Zeilen daher löschen oder ausfüllen.

## Deployment in LiveKit Cloud

Dinko nutzt die Telefonleitung von Lina, läuft also als eigener Agent im Projekt
`lina-oai`. Secrets des Agents (Namen in `.env.example`): `OPENAI_API_KEY`,
`AIRTABLE_API_KEY`, `R2_*`, `LANGFUSE_*`, optional `DINKO_VOICE_ID`, `DINKO_VOICE_MODEL` und `DINKO_HORMONES`. Ohne `R2_*` gibt es
kein Transkript, ohne `LANGFUSE_*` kein Tracing; der Anruf läuft trotzdem.

Die Anrufbeantworter-Erkennung und die Rauschunterdrückung laufen über LiveKit Cloud.

Angelegt am 16.11.2026: Agent-ID `CA_g54xPLuXH2bE`, Projekt `lina-oai-kk6g8p5z`, Region
eu-central. `lk agent create` hat dabei lokal eine `livekit.toml` geschrieben; sie steht in
`.gitignore` und bleibt auf dem Rechner, von dem deployt wird. Neuer Stand:
`git pull`, dann `lk agent deploy`.

## Offen

- Voraussetzungsfragen (`PITANJA` in `config.py`) sind vorbelegt, nicht endgültig.
- Casting-Uhrzeit und Adresse nennt der Kollege.
- Weiterleitung an einen Kollegen kommt mit dem nächsten Update.
