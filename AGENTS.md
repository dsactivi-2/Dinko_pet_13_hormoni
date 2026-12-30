# Dinko Petak 13

- Der Projektordner ist die Git-Grenze. Vor Git-Aktionen muss `git rev-parse --show-toplevel` auf diesen Ordner zeigen.
- Einstieg, lokaler Test und Abhängigkeiten stehen im [README](README.md). Der [Datenfluss](docs/architecture.md) beschreibt die Schnittstellen und den Stand der Anbindungen.
- Bei Änderungen an GPT-Live-Prompts oder ihrer LiveKit-Anbindung zuerst [SKILL.md](skills/gpt-live-prompting-guide/SKILL.md) und die zum Auftrag passenden Referenzen lesen.
- Änderungen an der Gesprächslogik mit dem synthetischen Testkontext prüfen. Bei Änderungen an Startparametern den LiveKit-Einstieg mit dem synthetischen Testkontext prüfen.
- Kandidatenexporte, echte Gesprächskontexte, Zugangsdaten und Gesprächsprotokolle bleiben lokal. Live-Anrufe, Airtable-Schreibzugriffe und Deployments nur im ausdrücklich beauftragten Umfang ausführen.
- Parallele Arbeiten ab einem gemeinsamen Commit auf getrennten Branches in getrennten Arbeitskopien führen. Gemeinsame Dateien vor Bearbeitung abstimmen und Änderungen vor der Zusammenführung vergleichen.
- Gesprächslage (voice-hormones): Profil `dinko_kampagne/hormones.toml` ist Prompting und wird nur nach Freigabe von Denis geändert. Schalter `DINKO_HORMONES`, Standard an, nur `false` schaltet aus. Mit `false` müssen Prompts und Tools byte-gleich zum Stand ohne Hormone bleiben. Paket nur als Wheel mit fester Version unter `vendor/`; Skills `voice-hormones-einbau`, `-profil`, `-anweisungen`.
- Lejla (`lejla_kampagne/`, `lejla_kampagne_livekit.py`) ist eine eigene Kopie von Dinko. Änderungen an der einen Kopie ändern die andere nicht; Dinkos Prompts bleiben byte-gleich (Test in `tests/test_lejla.py`). Prompts von Lejla sind Entscheidung von Denis.

<!-- project-doc-sync:start -->
## Dokumentpflege

Bei Änderungen am Verhalten die betroffenen Anleitungen im selben Pull Request aktualisieren. Nach Übernahme auf main erzeugt der Workflow die markierten Abschnitte.

Vorhandene Testmodule:

- [tests/test_auflegen.py](<./tests/test_auflegen.py>)
- [tests/test_call_workflow.py](<./tests/test_call_workflow.py>)
- [tests/test_flow_report.py](<./tests/test_flow_report.py>)
- [tests/test_kampagne.py](<./tests/test_kampagne.py>)
- [tests/test_lejla.py](<./tests/test_lejla.py>)
<!-- project-doc-sync:end -->
