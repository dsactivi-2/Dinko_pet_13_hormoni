"""Write one immutable German flow report per committed campaign source revision."""
import ast
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AGENTS = ("dinko", "lejla")
# These translations describe calls, not successful external operations.
OPERATIONS = {
    "_record_id": "Die Kennung des Kandidatendatensatzes ermitteln.",
    "store.ucitaj": "Den Datensatz aus Airtable anfordern.",
    "session.start": "Die LiveKit-Gesprächssitzung starten.",
    "detector.execute": "Die Erkennung für Mensch oder Anrufbeantworter ausführen.",
    "obradi_ishod": "Das gemeldete Gesprächsergebnis in Datenfelder übersetzen.",
    "self._store.azuriraj": "Das Ergebnis für diesen Datensatz an Airtable senden.",
    "r2.stavi": "Die Speicherung eines vorhandenen Transkripts anfordern.",
    "store.azuriraj": "Die Abschlussfelder an Airtable senden.",
    "_auflegen": "Die Freigabe des Gesprächsraums anfordern.",
    "_session_zavrsena": "Die projektspezifische Funktion für das Sitzungsende aufrufen.",
    "ctx.shutdown": "Das Ende des LiveKit-Auftrags anfordern.",
}
REASONS = {
    "no record_id": "Die Datensatz-ID fehlt oder ist ungültig",
    "pre-call fetch failed": "Das Laden der Daten ist fehlgeschlagen",
    "do not call": "Für diesen Datensatz gilt ein Anrufverbot",
    "voicemail": "Ein Anrufbeantworter wurde erkannt",
}


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def local_calls(function):
    """Nested callbacks and timers execute separately from their enclosing function."""
    def walk(node):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            return
        if isinstance(node, ast.Call):
            yield node
        for child in ast.iter_child_nodes(node):
            yield from walk(child)
    return sorted((call for stmt in function.body for call in walk(stmt)), key=lambda n: n.lineno)


def describe(source, path, revision, sections):
    tree = ast.parse(source)
    lines = []
    for name, heading in sections:
        matches = [n for n in ast.walk(tree) if isinstance(n, ast.AsyncFunctionDef | ast.FunctionDef)
                   and n.name == name]
        if not matches and name == "_session_zavrsena":
            continue
        lines.extend(["", f"### {heading}", ""])
        steps = []
        for fn in matches:
            for call in local_calls(fn):
                target = ast.unparse(call.func)
                if target not in OPERATIONS:
                    continue
                message = OPERATIONS[target]
                if name == "entrypoint" and target == "_auflegen":
                    continue  # The following shutdown call identifies the actual exit reason.
                if target == "ctx.shutdown":
                    reason = next((kw.value for kw in call.keywords if kw.arg == "reason"), None)
                    if isinstance(reason, ast.Constant) and reason.value in REASONS:
                        message = REASONS[reason.value] + ". Der Agent fordert das Job-Ende an."
                    elif name == "entrypoint":
                        message = "Ein weiterer bedingter Ausstieg fordert das Job-Ende an."
                url = f"https://github.com/dsactivi-2/Dinko_pet_13_hormoni/blob/{revision}/{path}#L{call.lineno}"
                steps.append(f"- {message} [Code]({url})")
        lines.extend(steps or ["Für diesen Abschnitt wurde kein bekannter Aufruf erkannt."])
    return lines


def write_report():
    paths = [p for name in AGENTS for p in (f"{name}_kampagne_livekit.py", f"{name}_kampagne/agent.py")]
    revision = git("log", "-1", "--format=%H", "HEAD", "--", *paths, "scripts/describe_calls.py")
    lines = ["# Ablauf von Dinko und Lejla", "", f"Untersuchter Git-Stand: `{revision}`.", "",
             "Die Abschnitte zeigen erkannte Aufrufe im Python-Code. Bedingte Ausstiege sind Alternativen. "
             "Ein Werkzeug oder Abschluss wird erst bei seinem jeweiligen Ereignis ausgeführt. "
             "Ob externe Dienste die Anfrage ausführen, braucht einen Integrationstest."]
    for name in AGENTS:
        entry, agent = f"{name}_kampagne_livekit.py", f"{name}_kampagne/agent.py"
        lines.extend(["", f"## {name.title()}"])
        for path, sections in [
            (entry, [("entrypoint", "Start und mögliche Ausstiege")]),
            (agent, [("record_outcome", "Wenn ein Ergebnis gemeldet wird")]),
            (entry, [("_kraj", "Wenn die Sitzung schließt"), ("_session_zavrsena", "Hilfsfunktion beim Sitzungsende"),
                     ("spremi_na_kraju", "Beim Beenden des Jobs")]),
        ]:
            lines.extend(describe(git("show", f"{revision}:{path}"), path, revision, sections))
    report = ROOT / "docs" / "ablaeufe" / f"{revision}.md"
    report.parent.mkdir(parents=True, exist_ok=True)
    content = "\n".join(lines) + "\n"
    try:
        with report.open("x", encoding="utf-8") as stream:
            stream.write(content)
    except FileExistsError:
        if report.read_text(encoding="utf-8") != content:
            raise ValueError(f"Vorhandene Berichtsversion weicht ab: {report}")
    return report


if __name__ == "__main__":
    print(write_report().relative_to(ROOT))
