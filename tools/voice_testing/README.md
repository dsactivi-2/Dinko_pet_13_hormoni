# Lejla Voice-Testing (lokal)

Lokales Dashboard zum Anhören, Live-Testen und Bewerten von Stimmen für Lejla. Läuft nur auf
`127.0.0.1:8765`, braucht nur die Python-Standardbibliothek. Schlüssel kommen aus `.env.lejla`
im Projektordner und werden nie ausgegeben.

- Start: `python tools/voice_testing/voice_testing.py`, dann `http://127.0.0.1:8765` öffnen.
  Auf Denis' Mac: Doppelklick auf „Lejla Voice-Testing.command“ (Schreibtisch, Kopie unter `~/Downloads/lejla-stimmen`).
- „Lejla mit dieser Stimme starten“ startet `lk agent dev lejla_kampagne_livekit.py` mit `DINKO_VOICE_ID`;
  der Server läuft unabhängig vom Agenten weiter. Beenden mit „Dashboard beenden“.
- Hörproben (`mp3/`), Bewertungen (`bewertungen.jsonl`, jede Bewertung ein neuer Eintrag) und die
  Auswahl (`auswahl.json`) bleiben lokal und kommen nicht ins Repo.
- Design nach job-step.com (Roboto, #6097A0, Radius 20px).
