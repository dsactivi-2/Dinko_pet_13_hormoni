# Dokumentpflege und Ablaufprüfung

Nach einem Push auf main (einschließlich Merge, Squash und Rebase) liest
`scripts/sync_docs.py` die eingecheckten Projektdateien und die Git-Historie.
Der Workflow aktualisiert einen gemeinsamen Pull Request für die markierten
Abschnitte in README, AGENTS, Architektur, Kampagnenunterlagen, Index und
Changelog. Der Changelog folgt der Hauptlinie. Automatische Dokument-Merges
werden anhand des Bot-Branches oder des Standardtitels ausgefiltert. Für einen
Squash-Merge des Dokument-PRs den vorgeschlagenen Titel beibehalten.

Alle eingecheckten Markdown-Dateien erscheinen im [Dokumentindex](INDEX.md).
Fachliche Regeln, Beispiele, Prompts und historische Prüfergebnisse werden beim
Code-Review mit den geänderten Quellen verglichen. Ein Paketstand im generierten
Abschnitt ist keine Bestätigung, dass ein früherer Live-Test wiederholt wurde.

## Einrichtung auf GitHub

GitHub Actions muss Pull Requests erstellen dürfen (Settings → Actions →
General → Workflow permissions). Für verlässlich ausgelöste Pflichtprüfungen
auf Bot-PRs kann ein für dieses Repository freigegebenes Token als Actions-Secret
`DOCS_PR_TOKEN` hinterlegt werden (Contents und Pull requests mit Schreibrecht).
Ein mit GITHUB_TOKEN erstellter PR kann eine Freigabe für seine Workflows
benötigen. Der Schutz von main gilt auch für den Dokumentations-PR.

Für das Wiki einmal die erste Wiki-Seite in GitHub anlegen. Der Wiki-Job
schreibt nur den markierten Index in Projektindex.md. Seine Links führen jeweils
zur aktuellen Fassung der Unterlagen auf main. Fehler beim Zugriff erscheinen
separat im Wiki-Job. Nach Beheben der Ursache den Workflow erneut ausführen.

## Lokal prüfen

Im Projektordner `python3 scripts/sync_docs.py` ausführen und den Git-Diff lesen.
Neue Dateien zuerst zum Git-Index hinzufügen. Für ein vollständiges Changelog
wird die vollständige Git-Historie benötigt.

Mit installierten Kampagnenpaketen startet
`python -m unittest discover -s tests -p test_call_workflow.py -v` die
Simulation. Der reguläre Testlauf entdeckt sie ebenfalls. Der Test ruft beide
echten Kampagneneinstiege auf, führt das Gesprächswerkzeug mit synthetischem
Interesse aus, meldet das Sitzungsende und prüft die registrierten
Abschlussfunktionen einschließlich Raumfreigabe. Ein zweiter Durchlauf prüft
das Anrufverbot vor dem Sitzungsstart.

LiveKit-Transport, Audio, Modellausgabe, Airtable, Telemetrie und
Transkriptspeicher sind an ihren Grenzen ersetzt. Die Simulation prüft die
Airtable-Felder für die Übergabe an n8n. Eine tatsächliche Nachricht,
Kalenderbuchung oder Webhook-Zustellung braucht einen separaten Test der
entsprechenden Integration. Der n8n-Workflow liegt hier nicht als ausführbarer
Export vor.

Beim ersten Durchlauf auf Basis von 1c94780 fordert Dinko nach dem
Close-Ereignis das Job-Ende an. Bei Lejla fehlt dieser Aufruf im Close-Handler.
Der Test meldet das am Übergang vom Sitzungsende zum Job-Ende.

## Versionierte Ablaufberichte

`python3 scripts/describe_calls.py` liest die eingecheckten LiveKit-Einstiege
und Gesprächswerkzeuge für Dinko und Lejla. Unter `docs/ablaeufe/` entsteht
pro erkanntem Quellstand ein eigener Markdown-Bericht mit Git-Kennung und Links
zu den untersuchten Zeilen. Ein erneuter Lauf prüft die vorhandene Fassung.
Das Skript beschreibt bekannte Aufrufe. Externe n8n-Schritte und die tatsächliche
Zustellung beim Zielsystem müssen separat geprüft werden.
