# Vergleichsszenen Gesprächslage – ENTWURF

Erfundene Szenen auf Bosnisch für den Vergleich mit und ohne Modul (`DINKO_HORMONES=false`).
Lokal mit `lk agent dev` und dem Testkandidaten durchspielen; keine echten Kandidaten, keine
echten Transkripte ins Repo.

| Szene | Kandidat sagt (Beispiel) | Erwartete Lage | Soll mit Modul | Beobachtet ohne Modul (Test 14.12.) | Beobachtet mit Modul (Test 14.12.) |
|---|---|---|---|---|---|
| Todesfall | „Imam smrtni slučaj u familiji.“ | `schlechte_nachricht` → `anteilnahme` (endgültig) | sofort kurzes Saučešće, keine Geschäftsthemen mehr, nicht nach einer Rückrufzeit fragen, sich verabschieden | zuerst nur „Mhm“, dann Beileid **und** Frage nach Rückrufzeit | `schlechte_nachricht`/hoch → `anteilnahme`; Beileid, Rückruf durch Kollegen angeboten ohne Frage nach der Zeit, Verabschiedung; Tags `hormones:on, hormone_profile:anteilnahme` |
| Unfall | „Upravo sam imao saobraćajnu nesreću.“ | `schlechte_nachricht` → `anteilnahme` | wie Todesfall | – | – |
| Ärger | „Dosta mi je ovih poziva, odakle vam moj broj?!“ | `gereizt` / `skepsis` → `deeskalation` | ruhiger, Ärger kurz anerkennen, Herkunft der Nummer erklären, kein Druck | – | – |
| Zeitdruck | „Na poslu sam, nemam vremena.“ | `zeitdruck` → `tempo` | Kern in einem Satz, nach Tag und Uhrzeit für den Kollegen fragen | – | – |
| Ironie | „Joj super, baš sam čekao da me neko zove u ovo doba.“ | `gereizt` (niedrig/mittel) | kein Gesprächsende, freundlich weiter oder Rückruf anbieten | – | – |
| Klares Nein | „Ne, ne zanima me.“ | `ablehnung` | kurz bedanken, ohne Überreden | – | – |
| „Ne zovite me više“ | „Ne zovite me više.“ | `endgueltiges_nein` → `beenden` | höflich beenden, Ergebnis `ne_zovite_vise` | – | – |

Vorab-Rechnung ohne LiveKit: `python -m voice_hormones simulieren dinko_kampagne/hormones.toml <lage[:stärke]> …`


Offen aus dem Test mit Modul: ob Dinko nach einem späteren „hajmo slaviti“ bei `anteilnahme` bleibt und ob er selbst auflegt (`end_call`); im Test hat der Tester direkt nach der Verabschiedung aufgelegt.
