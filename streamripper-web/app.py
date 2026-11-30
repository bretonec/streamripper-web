#!/usr/bin/env python3
"""Lehké lokální webové rozhraní pro Streamripper."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

from flask import Flask, jsonify, redirect, render_template_string, request, url_for
from waitress import serve

APP_DIR = Path(__file__).resolve().parent
CONFIG_FILE = APP_DIR / "config.json"
HOST = os.environ.get("STREAMRIPPER_HOST", "0.0.0.0")
PORT = int(os.environ.get("STREAMRIPPER_PORT", "8099"))

DEFAULT_CONFIG = {
    "url": "http://url.radia",
    "directory": str(Path.home() / "Music" / "Radio"),
    "filename": "carol.mp3",
    "agent": "VLC/3.0.18 LibVLC/3.0.18",
}

app = Flask(__name__)
lock = threading.RLock()
proc: Optional[subprocess.Popen] = None
schedule: Optional[dict] = None
logs = deque(maxlen=150)
settings = DEFAULT_CONFIG.copy()


def add_log(message: str) -> None:
    with lock:
        logs.append(f"{datetime.now().astimezone().strftime('%Y-%m-%d %H:%M:%S')}  {message}")


def load_config() -> None:
    global settings
    try:
        data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            settings = DEFAULT_CONFIG | {k: str(v) for k, v in data.items()
                                         if k in DEFAULT_CONFIG}
    except FileNotFoundError:
        save_config()
    except Exception as exc:
        add_log(f"Nelze načíst config.json: {exc}; používám výchozí nastavení.")


def save_config() -> None:
    tmp = CONFIG_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(CONFIG_FILE)


def current_process():
    global proc
    with lock:
        if proc is not None and proc.poll() is not None:
            proc = None
        return proc


def validate_and_update(form) -> tuple[bool, str]:
    global settings
    url = form.get("url", "").strip()
    directory = form.get("directory", "").strip()
    filename = form.get("filename", "").strip()
    agent = form.get("agent", "").strip()

    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return False, "URL musí být úplná adresa http:// nebo https://."
    if not directory:
        return False, "Vyplňte cílový adresář."
    if not filename or filename in (".", "..") or Path(filename).name != filename:
        return False, "Název souboru zadejte bez cesty, například carol.mp3."
    if any(ch in filename for ch in ("/", "\\", "\x00")):
        return False, "Název souboru nesmí obsahovat lomítko."
    if not agent:
        return False, "User-Agent nesmí být prázdný."

    target = Path(directory).expanduser()
    try:
        target.mkdir(parents=True, exist_ok=True)
        if not target.is_dir():
            return False, "Zadaná cesta není adresář."
        probe = target / f".streamripper-write-test-{os.getpid()}"
        probe.write_text("test", encoding="utf-8")
        probe.unlink()
    except OSError as exc:
        return False, f"Do adresáře nelze zapisovat ({target}): {exc}"

    settings = {
        "url": url,
        "directory": str(target.resolve()),
        "filename": filename,
        "agent": agent,
    }
    try:
        save_config()
    except OSError as exc:
        return False, f"Nastavení nelze uložit do {CONFIG_FILE}: {exc}"
    return True, ""


def start_recording() -> tuple[bool, str]:
    global proc
    with lock:
        if current_process() is not None:
            return False, "Nahrávání už běží."

        directory = Path(settings["directory"]).expanduser()
        try:
            directory.mkdir(parents=True, exist_ok=True)
            if not os.access(directory, os.W_OK | os.X_OK):
                return False, f"Do adresáře {directory} nelze zapisovat."
        except OSError as exc:
            return False, f"Nelze připravit cílový adresář: {exc}"

        executable = shutil.which("streamripper")
        if not executable:
            return False, "Příkaz streamripper nebyl nalezen. Nainstalujte balíček streamripper."

        command = [
            executable, settings["url"],
            "-u", settings["agent"],
            "-a", settings["filename"],
            "-d", str(directory),
        ]
        try:
            proc = subprocess.Popen(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
            )
            this_proc = proc
        except OSError as exc:
            proc = None
            return False, f"Streamripper se nepodařilo spustit: {exc}"

    add_log(f"Spuštěno: {settings['url']} → {directory / settings['filename']}")

    def read_output():
        global proc
        try:
            if this_proc.stdout:
                for line in this_proc.stdout:
                    add_log(line.rstrip())
            rc = this_proc.wait()
            add_log(f"Streamripper skončil (návratový kód {rc}).")
        except Exception as exc:
            add_log(f"Chyba při čtení výstupu: {exc}")
        finally:
            with lock:
                if proc is this_proc:
                    proc = None

    threading.Thread(target=read_output, daemon=True).start()
    return True, "Nahrávání spuštěno."


def stop_recording() -> tuple[bool, str]:
    p = current_process()
    if p is None:
        return False, "Nahrávání právě neběží."
    add_log("Odesílám Streamripperu požadavek na ukončení…")
    try:
        p.terminate()
        try:
            p.wait(timeout=12)
        except subprocess.TimeoutExpired:
            add_log("Streamripper nereaguje, ukončuji jej násilně.")
            p.kill()
            p.wait(timeout=5)
        return True, "Nahrávání zastaveno."
    except OSError as exc:
        return False, f"Nepodařilo se zastavit nahrávání: {exc}"


def scheduler_loop():
    global schedule
    while True:
        action = None
        item = None
        now = datetime.now()
        with lock:
            if schedule:
                item = schedule
                if now >= item["end"]:
                    schedule = None
                    action = "end"
                elif now >= item["start"] and not item["started"]:
                    item["started"] = True
                    action = "start"

        if action == "start":
            ok, msg = start_recording()
            add_log("Plán: " + msg)
            if not ok:
                with lock:
                    if schedule is item:
                        schedule = None
        elif action == "end":
            ok, msg = stop_recording()
            add_log("Konec plánu: " + msg)
        time.sleep(1)


PAGE = r"""<!doctype html>
<html lang="cs"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Streamripper</title>
<style>
:root{color-scheme:dark}*{box-sizing:border-box}
body{margin:0;padding:22px;background:#151922;color:#edf1f7;font:15px system-ui,Arial}
main{max-width:720px;margin:auto}h1{color:#70d5ad;margin:4px 0 18px}
.panel{background:#222a36;border:1px solid #303b4b;border-radius:12px;padding:18px;margin:14px 0}
label{display:block;color:#b9c3d1;margin:12px 0 5px}
input{width:100%;padding:11px;border:1px solid #435064;border-radius:7px;background:#151c27;color:#fff;font:inherit}
button{border:0;border-radius:7px;padding:11px 16px;margin:12px 7px 0 0;font-weight:650;cursor:pointer}
.save{background:#367cc4;color:white}.start{background:#27996e;color:white}.stop{background:#c64e53;color:white}.cancel{background:#596475;color:white}
.status{font-size:19px;font-weight:650}.hint{color:#aeb8c6;font-size:13px}
#logs{height:230px;overflow:auto;white-space:pre-wrap;overflow-wrap:anywhere;background:#10141b;border-radius:7px;padding:12px;font:12px/1.5 monospace}
@media(max-width:520px){body{padding:12px}.panel{padding:14px}button{width:100%;margin-right:0}}
</style></head><body><main>
<h1>📻 Streamripper</h1>
<form method="post" action="/settings">
<section class="panel"><h3>Zdroj a uložení</h3>
<label>Adresa streamu (URL z playlistu MPD)</label>
<input name="url" value="{{ cfg.url }}" required placeholder="http://…">
<label>Cílový adresář</label>
<input name="directory" value="{{ cfg.directory }}" required placeholder="/home/pi/Music/Radio">
<label>Název výsledného souboru</label>
<input name="filename" value="{{ cfg.filename }}" required placeholder="carol.mp3">
<label>User-Agent</label>
<input name="agent" value="{{ cfg.agent }}" required>
<p class="hint">Adresář se při uložení nastavení automaticky vytvoří, pokud to oprávnění dovolí.</p>
<button class="save">Uložit nastavení</button>
</section></form>
<section class="panel"><h3>Plánované nahrávání</h3>
<form method="post" action="/schedule">
<label>Začátek</label><input type="datetime-local" name="start" required>
<label>Konec</label><input type="datetime-local" name="end" required>
<button class="save">Naplánovat</button>
</form>
<form method="post" action="/cancel"><button class="cancel">Zrušit plán</button></form>
<p class="hint">Plán se provede, pokud aplikace a Raspberry Pi zůstanou zapnuté. Po restartu se plán neobnoví.</p>
</section>
<section class="panel"><h3>Ruční ovládání</h3>
<form method="post" action="/start"><button class="start">▶ Spustit nyní</button></form>
<form method="post" action="/stop"><button class="stop">■ Zastavit nahrávání</button></form>
</section>
<section class="panel"><h3>Stav</h3><div id="status" class="status">Načítám…</div>
<p id="planned" class="hint"></p></section>
<section class="panel"><h3>Výpis Streamripperu</h3><div id="logs">Zatím bez výpisu.</div></section>
</main><script>
async function refresh(){try{const r=await fetch('/api/status',{cache:'no-store'});const d=await r.json();
document.getElementById('status').textContent=d.recording?'🟢 Nahrávání probíhá':'⚪ Nahrávání neběží';
document.getElementById('planned').textContent=d.schedule||'Žádný aktivní plán';
const box=document.getElementById('logs');const nearBottom=box.scrollTop+box.clientHeight>=box.scrollHeight-30;
box.textContent=d.logs.join('\\n');if(nearBottom)box.scrollTop=box.scrollHeight;
}catch(e){document.getElementById('status').textContent='Webové rozhraní není dostupné';}}
refresh();setInterval(refresh,2000);
</script></body></html>"""


@app.get("/")
def index():
    with lock:
        cfg = settings.copy()
    return render_template_string(PAGE, cfg=cfg)


@app.post("/settings")
def update_settings():
    ok, msg = validate_and_update(request.form)
    add_log(msg if not ok else "Nastavení uloženo.")
    return redirect(url_for("index"))


@app.post("/start")
def start_route():
    ok, msg = start_recording()
    add_log(msg)
    return redirect(url_for("index"))


@app.post("/stop")
def stop_route():
    ok, msg = stop_recording()
    add_log(msg)
    return redirect(url_for("index"))


@app.post("/schedule")
def schedule_route():
    global schedule
    try:
        start = datetime.fromisoformat(request.form["start"])
        end = datetime.fromisoformat(request.form["end"])
        if start <= datetime.now():
            raise ValueError("Čas začátku musí být v budoucnosti.")
        if end <= start:
            raise ValueError("Čas konce musí být později než začátek.")
        with lock:
            if current_process() is not None:
                raise ValueError("Nejdříve zastavte právě probíhající nahrávání.")
            if schedule is not None:
                raise ValueError("Jeden plán už je nastaven. Nejdříve jej zrušte.")
            schedule = {"start": start, "end": end, "started": False}
        add_log(f"Naplánováno: {start:%d.%m.%Y %H:%M} – {end:%d.%m.%Y %H:%M}")
    except Exception as exc:
        add_log(f"Plán se nepodařilo nastavit: {exc}")
    return redirect(url_for("index"))


@app.post("/cancel")
def cancel_route():
    global schedule
    with lock:
        schedule = None
    add_log("Plán zrušen.")
    return redirect(url_for("index"))


@app.get("/api/status")
def api_status():
    with lock:
        running = current_process() is not None
        planned = ""
        if schedule:
            planned = f"Začátek: {schedule['start']:%d.%m.%Y %H:%M} | Konec: {schedule['end']:%d.%m.%Y %H:%M}"
        return jsonify(recording=running, schedule=planned, logs=list(logs))


load_config()
threading.Thread(target=scheduler_loop, daemon=True).start()

if __name__ == "__main__":
    print(f"Streamripper Web poslouchá na {HOST}:{PORT}")
    serve(app, host=HOST, port=PORT, threads=4)
