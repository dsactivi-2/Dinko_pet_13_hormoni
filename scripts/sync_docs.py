"""Generate factual documentation sections from the tracked project and first-parent history."""
import argparse
import ast
import os
import re
import subprocess
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
START = "<!-- project-doc-sync:start -->"
END = "<!-- project-doc-sync:end -->"
BOT_TITLE = "docs: Projektunterlagen synchronisieren"


def git(*args):
    return subprocess.check_output(["git", *args], text=True, cwd=ROOT)


def section(path, body):
    text = path.read_text() if path.exists() else ""
    if START in text or END in text:
        if text.count(START) != 1 or text.count(END) != 1 or text.index(END) < text.index(START):
            raise ValueError(f"Ungültige Abschnittsmarkierung in {path}")
        before, block = text.split(START)
        _, after = block.split(END)
    else:
        before, after = text + ("\n" if text else ""), "\n"
    path.write_text(before + START + "\n" + body.rstrip() + "\n" + END + after)


def link(path, base="."):
    return f"[{path}](<{base}/{quote(path)}>)"


def changelog():
    rows = ["## Änderungen auf dem Hauptzweig", ""]
    for line in git("log", "--first-parent", "--format=%h%x09%cs%x09%s%x09%f").splitlines():
        sha, date, title, _ = line.split("\t", 3)
        if title.startswith(BOT_TITLE) or re.fullmatch(r"Merge pull request #\d+ from [^ ]+/automation/docs-sync", title):
            continue
        if title.startswith("Merge pull request #"):
            body = git("show", "-s", "--format=%b", sha).strip().splitlines()
            if body:
                title += " – " + body[0]
        # Keep commit text literal, including Markdown or HTML in a PR title.
        fence = "`" * (1 + max((len(x) for x in re.findall(r"`+", title)), default=0))
        rows.append(f"- {date} · {sha} · {fence} {title} {fence}")
    return "\n".join(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wiki", type=Path, help="Pfad zur Projektindex-Seite im Wiki")
    args = parser.parse_args()
    os.chdir(ROOT)
    files = sorted(git("ls-files", "-z").rstrip("\0").split("\0"))
    docs = sorted({p for p in files if p.lower().endswith(".md")} | {"CHANGELOG.md", "docs/INDEX.md"})
    docs = sorted(set(docs) | {p.as_posix() for p in Path("docs/ablaeufe").glob("*.md")})
    if args.wiki:
        repo = os.environ["GITHUB_REPOSITORY"]
        section(args.wiki, "# Projektunterlagen\n\n" + "\n".join(
            "- " + link(p, f"https://github.com/{repo}/blob/main") for p in docs))
        return
    section(Path("docs/INDEX.md"), "## Dokumente im Repository\n\n" + "\n".join(
        "- " + link(p, "..") for p in docs if p != "docs/INDEX.md"))
    section(Path("README.md"), "## Projektunterlagen\n\n" + " · ".join(
        link(p) for p in ("docs/INDEX.md", "CHANGELOG.md", "docs/architecture.md")))
    section(Path("AGENTS.md"), "## Dokumentpflege\n\nBei Änderungen am Verhalten die betroffenen Anleitungen im selben Pull Request aktualisieren. "
            "Nach Übernahme auf main erzeugt der Workflow die markierten Abschnitte.\n\n"
            "Vorhandene Testmodule:\n\n" + "\n".join("- " + link(p) for p in files if p.startswith("tests/test_") and p.endswith(".py")))
    section(Path("docs/kampagne.md"), "## Paketstand der Kampagne\n\nQuelle: "
            + link("requirements.txt", "..") + "\n\n" + "\n".join(
                "- `" + line + "`" for line in Path("requirements.txt").read_text().splitlines()
                if line.strip() and not line.startswith("#")))
    tools = []
    for path in files:
        if path.endswith("_kampagne/agent.py"):
            for node in ast.walk(ast.parse(Path(path).read_text())):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and any(
                        isinstance(d, ast.Name) and d.id == "function_tool" for d in node.decorator_list):
                    tools.append(f"- {link(path, '..')} · `{node.name}`")
    section(Path("docs/architecture.md"), "## Im Agentencode deklarierte Gesprächswerkzeuge\n\n" + "\n".join(tools))
    section(Path("CHANGELOG.md"), changelog())


if __name__ == "__main__":
    main()
