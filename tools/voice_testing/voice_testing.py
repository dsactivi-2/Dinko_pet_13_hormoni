#!/usr/bin/env python3
"""Lejla Voice-Testing: lokales Dashboard zum Anhören, Live-Starten und Bewerten der Stimmen.

Start: Doppelklick auf „Lejla Voice-Testing.command“ (Schreibtisch). Der Server läuft danach im Hintergrund,
unabhängig von Terminal und Agent; beenden mit dem Knopf „Dashboard beenden“.
Nur lokal (127.0.0.1). Schlüssel kommen aus .env.lejla im Projektordner und werden nie ausgegeben.
Jede Bewertung wird angehängt (bewertungen.jsonl), nichts wird überschrieben.
"""
import csv, io, json, os, re, shutil, signal, subprocess, threading, time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HIER = os.path.dirname(os.path.abspath(__file__))
_IM_REPO = os.path.abspath(os.path.join(HIER, "..", ".."))
REPO = os.environ.get("LEJLA_REPO") or (
    _IM_REPO if os.path.exists(os.path.join(_IM_REPO, "lejla_kampagne_livekit.py"))
    else "/Users/activi/Code/Projects/Dinko_Petak_13th")
ENV_DATEI = os.path.join(REPO, ".env.lejla")
BEWERTUNGEN = os.path.join(HIER, "bewertungen.jsonl")
AUSWAHL = os.path.join(HIER, "auswahl.json")
PORT = 8765
STIMMEN = [
    {"id": "marin", "nr": "04", "herkunft": "OpenAI-Standardstimme", "probe": "04-marin.mp3"},
    {"id": "pearl", "nr": "05", "herkunft": "Englisch, australisch", "probe": "05-pearl.mp3"},
    {"id": "halo", "nr": "06", "herkunft": "Englisch, britisch", "probe": "06-halo.mp3"},
    {"id": "nuri", "nr": "08", "herkunft": "Deutsch", "probe": "08-nuri.mp3"},
    {"id": "juni", "nr": "09", "herkunft": "Deutsch", "probe": "09-juni.mp3"},
    {"id": "quartz", "nr": "12", "herkunft": "Englisch, australisch", "probe": "12-quartz.mp3"},
]
KRIT = ["akzent", "natur", "verst", "waerme", "gesamt"]
lock = threading.Lock()
live = {"proc": None, "stimme": None, "konsole": None, "log": [], "start": None}


def env_laden():
    env = dict(os.environ)
    for zeile in open(ENV_DATEI, encoding="utf-8"):
        zeile = zeile.strip()
        if not zeile or zeile.startswith("#") or "=" not in zeile:
            continue
        k, v = zeile.split("=", 1)
        env[k.strip()] = v.strip().strip('"').strip("'")
    for k in ("DINKO_HORMONES", "DINKO_VOICE_MODEL", "DINKO_PERSONA"):
        env.pop(k, None)
    venv = os.path.join(REPO, ".venv-test")
    env["VIRTUAL_ENV"] = venv
    env["PATH"] = os.pathsep.join([os.path.join(venv, "bin"), "/opt/homebrew/bin", "/usr/local/bin", env.get("PATH", "")])
    return env


def stoppen():
    p = live["proc"]
    if p and p.poll() is None:
        try:
            os.killpg(p.pid, signal.SIGINT)
            p.wait(timeout=8)
        except Exception:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except Exception:
                pass
    live.update(proc=None, stimme=None, konsole=None)


def mitlesen(p):
    try:
        _mitlesen(p)
    except Exception as e:  # Agent-Ende darf das Dashboard nie beenden
        with lock:
            live["log"].append(f"(Log beendet: {type(e).__name__})")
    with lock:
        live["log"].append("=== Agent beendet – Dashboard läuft weiter ===")


def _mitlesen(p):
    for roh in p.stdout:
        z = roh.rstrip("\n")
        z = re.sub(r"sk-[A-Za-z0-9_\-]{8,}", "sk-***", z)
        z = re.sub(r"pat[A-Za-z0-9.]{14,}", "pat***", z)
        with lock:
            live["log"] = (live["log"] + [z])[-200:]
            if live["konsole"] is None and "Agent console: " in z:
                live["konsole"] = z.split("Agent console: ", 1)[1].strip()


def starten(stimme):
    with lock:
        stoppen()
        env = env_laden()
        env["DINKO_VOICE_ID"] = stimme
        lk = shutil.which("lk", path=env["PATH"]) or "lk"
        p = subprocess.Popen([lk, "agent", "dev", "lejla_kampagne_livekit.py"], cwd=REPO, env=env,
                             stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, bufsize=1, start_new_session=True, close_fds=True)
        live.update(proc=p, stimme=stimme, konsole=None, log=[f"=== Lejla mit Stimme {stimme} startet ==="],
                    start=time.time())
    threading.Thread(target=mitlesen, args=(p,), daemon=True).start()


def bewertungen():
    if not os.path.exists(BEWERTUNGEN):
        return []
    return [json.loads(z) for z in open(BEWERTUNGEN, encoding="utf-8") if z.strip()]


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def antwort(self, code, body, typ="application/json; charset=utf-8", extra=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False)
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", typ)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def json_in(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            return self.antwort(200, open(os.path.join(HIER, "voice_testing.html"), encoding="utf-8").read(), "text/html; charset=utf-8")
        if self.path == "/logo.png":
            return self.antwort(200, open(os.path.join(HIER, "logo.png"), "rb").read(), "image/png")
        if self.path.startswith("/mp3/"):
            name = os.path.basename(self.path)
            pfad = os.path.join(HIER, "mp3", name)
            if os.path.isfile(pfad):
                return self.antwort(200, open(pfad, "rb").read(), "audio/mpeg")
            return self.antwort(404, {"fehler": "nicht gefunden"})
        if self.path == "/api/stimmen":
            return self.antwort(200, STIMMEN)
        if self.path == "/api/bewertungen":
            return self.antwort(200, bewertungen())
        if self.path == "/api/auswahl":
            return self.antwort(200, json.load(open(AUSWAHL)) if os.path.exists(AUSWAHL) else {})
        if self.path == "/api/status":
            with lock:
                p = live["proc"]
                laeuft = bool(p and p.poll() is None)
                return self.antwort(200, {"laeuft": laeuft, "stimme": live["stimme"] if laeuft else None,
                                          "konsole": live["konsole"] if laeuft else None, "log": live["log"][-60:]})
        if self.path == "/api/export.csv":
            buf = io.StringIO()
            w = csv.writer(buf, delimiter=";")
            w.writerow(["zeit", "rater", "stimme", *KRIT, "schnitt", "notiz"])
            for b in bewertungen():
                w.writerow([b["zeit"], b["rater"], b["stimme"], *[b[k] for k in KRIT],
                            f'{sum(b[k] for k in KRIT) / len(KRIT):.1f}', b.get("notiz", "")])
            return self.antwort(200, "﻿" + buf.getvalue(), "text/csv; charset=utf-8",
                                {"Content-Disposition": 'attachment; filename="lejla-stimmen-bewertung.csv"'})
        return self.antwort(404, {"fehler": "nicht gefunden"})

    def do_POST(self):
        ids = {s["id"] for s in STIMMEN}
        if self.path == "/api/bewertung":
            d = self.json_in()
            if d.get("stimme") not in ids:
                return self.antwort(400, {"fehler": "unbekannte Stimme"})
            e = {"zeit": datetime.now().isoformat(timespec="seconds"), "rater": str(d.get("rater") or "ohne Name")[:60],
                 "stimme": d["stimme"], "notiz": str(d.get("notiz") or "")[:1000]}
            for k in KRIT:
                e[k] = max(0, min(10, int(d.get(k, 0))))
            with lock, open(BEWERTUNGEN, "a", encoding="utf-8") as f:
                f.write(json.dumps(e, ensure_ascii=False) + "\n")
            return self.antwort(200, e)
        if self.path == "/api/start":
            d = self.json_in()
            if d.get("stimme") not in ids:
                return self.antwort(400, {"fehler": "unbekannte Stimme"})
            if not os.path.exists(ENV_DATEI):
                return self.antwort(400, {"fehler": ".env.lejla fehlt im Projektordner"})
            if not os.path.exists(os.path.join(REPO, "lejla_kampagne_livekit.py")):
                return self.antwort(400, {"fehler": "Lejla-Code fehlt: im Projektordner git switch feat/lejla"})
            starten(d["stimme"])
            return self.antwort(200, {"ok": True})
        if self.path == "/api/beenden":
            with lock:
                stoppen()
            threading.Thread(target=lambda: (time.sleep(0.3), os._exit(0)), daemon=True).start()
            return self.antwort(200, {"ok": True})
        if self.path == "/api/stop":
            with lock:
                stoppen()
            return self.antwort(200, {"ok": True})
        if self.path == "/api/auswahl":
            d = self.json_in()
            if d.get("stimme") not in ids:
                return self.antwort(400, {"fehler": "unbekannte Stimme"})
            a = {"stimme": d["stimme"], "zeit": datetime.now().isoformat(timespec="seconds")}
            json.dump(a, open(AUSWAHL, "w"))
            return self.antwort(200, a)
        return self.antwort(404, {"fehler": "nicht gefunden"})


if __name__ == "__main__":
    # Läuft unabhängig vom Terminal und vom Agenten: Signale vom Terminal oder vom Agenten beenden es nicht.
    for sig in (signal.SIGHUP, signal.SIGINT, signal.SIGPIPE):
        signal.signal(sig, signal.SIG_IGN)
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
    srv.daemon_threads = True
    print(f"Lejla Voice-Testing läuft: http://127.0.0.1:{PORT}  (Beenden: Ctrl+C)")
    try:
        srv.serve_forever()
    finally:
        with lock:
            stoppen()
