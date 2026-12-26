#!/usr/bin/env python3
"""CamImport Oberfläche: lokale Seite auf 127.0.0.1 (Token + Host-Prüfung).
Greift nie auf Dateien der Laufwerke zu, nur auf config/state/Log und die Namensliste von /Volumes."""
import json
import os
import secrets
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer

HOME = os.path.expanduser("~")
APP = os.environ.get("CAMIMPORT_HOME") or os.path.join(HOME, "Library/Application Support/CamImport")
LOG = os.path.join(os.environ.get("CAMIMPORT_LOGDIR") or os.path.join(HOME, "Library/Logs"), "CamImport.log")
LABEL = "com.camimport.agent"
IDLE_SECONDS = 120  # Seite fragt alle 2 s nach; ohne Fenster beendet sich der Server
DEFAULTS = {
    "version": 1, "enabled": True,
    "dest_root": "/Volumes/Meine Platte/DJI Osmo Action 6",
    "sources": [{"volume_name": "Action 6", "active": True}, {"volume_name": "OsmoAction", "active": True}],
    "copy_lrf": False, "delete_mode": "never", "ask_timeout_seconds": 600, "debounce_seconds": 8,
}
PREFERRED_PORT = 47831
STATE = {"token": secrets.token_urlsafe(24), "port": 0, "last": time.time()}
try:  # Token bleibt über Neustarts gleich -> Lesezeichen im Browser funktioniert dauerhaft
    with open(os.path.join(APP, "ui.json"), encoding="utf-8") as _f:
        _t = json.load(_f).get("token")
    if isinstance(_t, str) and len(_t) >= 20:
        STATE["token"] = _t
except Exception:
    pass


def pth(n):
    return os.path.join(APP, n)


def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def load_cfg():
    c = dict(DEFAULTS)
    c.update(read_json(pth("config.json"), {}))
    return c


def mounted_cam_volumes():
    out = []
    try:
        for n in sorted(os.listdir("/Volumes")):
            if os.path.isdir(os.path.join("/Volumes", n, "DCIM")):
                out.append(n)
    except OSError:
        pass
    return out


def service_loaded():
    try:
        r = subprocess.run(["launchctl", "print", "gui/%d/%s" % (os.getuid(), LABEL)],
                           capture_output=True, timeout=10)
        return r.returncode == 0
    except Exception:
        return False


def tail_log(n=14):
    try:
        with open(LOG, encoding="utf-8", errors="replace") as f:
            return f.read().splitlines()[-n:]
    except OSError:
        return []


def running_pid(state):
    pid = state.get("pid")
    if not pid:
        return None
    try:
        os.kill(pid, 0)
        return pid
    except OSError:
        return None


def api_state():
    st = read_json(pth("state.json"), {})
    pid = running_pid(st)
    cfg = load_cfg()
    free = None
    try:
        if os.path.isdir(cfg["dest_root"]):
            free = int(shutil.disk_usage(cfg["dest_root"]).free / 1024 ** 3)
    except OSError:
        pass
    return {
        "dest_free": free, "check": read_json(pth("check.json"), None),
        "config": cfg, "state": st, "running": bool(pid), "service_loaded": service_loaded(),
        "mounted": mounted_cam_volumes(), "dest_exists": os.path.isdir(cfg["dest_root"]),
        "log": tail_log(),
    }


def choose_folder(start):
    script = 'on run a\nset d to item 1 of a\ntry\nset f to choose folder with prompt "Speicherort wählen" default location (POSIX file d)\non error\nset f to choose folder with prompt "Speicherort wählen"\nend try\nreturn POSIX path of f\nend run'
    start = start if os.path.isdir(start) else "/Volumes"
    r = subprocess.run(["osascript", "-e", script, start], capture_output=True, text=True, timeout=600)
    return r.stdout.strip().rstrip("/") if r.returncode == 0 else None


def load_html():
    for base in (APP, os.path.dirname(os.path.abspath(__file__))):
        try:
            with open(os.path.join(base, "ui.html"), encoding="utf-8") as f:
                return f.read()
        except OSError:
            continue
    return "<p>ui.html fehlt – install.sh ausführen.</p>"


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _ok_request(self):
        host = self.headers.get("Host", "")
        if host not in ("127.0.0.1:%d" % STATE["port"], "localhost:%d" % STATE["port"]):
            return False
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        return secrets.compare_digest(q.get("t", [""])[0], STATE["token"])

    def _send(self, code, body, ctype="application/json"):
        b = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if not self._ok_request():
            return self._send(403, '{"error":"forbidden"}')
        STATE["last"] = time.time()
        path = urllib.parse.urlparse(self.path).path
        if path == "/":
            return self._send(200, load_html(), "text/html")
        if path == "/ping":
            return self._send(200, '{"ok":true}')
        if path == "/api/state":
            return self._send(200, json.dumps(api_state()))
        self._send(404, "{}")

    def do_POST(self):
        if not self._ok_request():
            return self._send(403, '{"error":"forbidden"}')
        STATE["last"] = time.time()
        path = urllib.parse.urlparse(self.path).path
        try:
            n = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(n) or b"{}")
        except Exception:
            return self._send(400, '{"error":"bad json"}')
        if path == "/api/config":
            return self._send(200, json.dumps(self.save_config(body)))
        if path == "/api/choose-dest":
            return self._send(200, json.dumps({"path": choose_folder(str(body.get("start", "")))}))
        if path == "/api/check":
            return self._send(200, json.dumps(check_now()))
        if path == "/api/run":
            return self._send(200, json.dumps({"msg": run_now()}))
        if path == "/api/quit":
            self._send(200, '{"ok":true}')
            threading.Thread(target=lambda: (time.sleep(0.3), os._exit(0)), daemon=True).start()
            return
        self._send(404, "{}")

    def save_config(self, b):
        try:
            c = dict(DEFAULTS)
            c.update(read_json(pth("config.json"), {}))
            if b.get("delete_mode") not in ("never", "ask", "auto"):
                return {"ok": False, "error": "delete_mode"}
            dest = str(b.get("dest_root", "")).strip()
            if not dest.startswith("/"):
                return {"ok": False, "error": "Speicherort muss ein absoluter Pfad sein"}
            srcs = []
            for s in b.get("sources", []):
                name = str(s.get("volume_name", "")).strip()
                if name and "/" not in name:
                    srcs.append({"volume_name": name, "active": bool(s.get("active", True))})
            c.update({"enabled": bool(b.get("enabled")), "delete_mode": b["delete_mode"],
                      "copy_lrf": bool(b.get("copy_lrf")), "dest_root": dest.rstrip("/") or "/", "sources": srcs})
            os.makedirs(APP, exist_ok=True)
            write_json(pth("config.json"), c)
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}


def check_now():
    """Prüfen = Trockenlauf im Hintergrunddienst (gleiche Rechte wie beim echten Import), Ergebnis in check.json."""
    token = "%.3f" % time.time()
    try:
        with open(pth("check.flag"), "w") as f:
            f.write(token)
        r = subprocess.run(["launchctl", "kickstart", "gui/%d/%s" % (os.getuid(), LABEL)],
                           capture_output=True, text=True, timeout=15)
        if r.returncode != 0:
            subprocess.Popen([sys.executable, os.path.join(APP, "camimport.py")],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return {"token": token}
    except Exception as e:
        return {"token": token, "error": str(e)}


def run_now():
    try:
        open(pth("manual.flag"), "w").close()
        r = subprocess.run(["launchctl", "kickstart", "gui/%d/%s" % (os.getuid(), LABEL)],
                           capture_output=True, text=True, timeout=15)  # nie -k: läuft schon einer, bleibt er
        if r.returncode == 0:
            return "Prüfung gestartet"
        subprocess.Popen([sys.executable, os.path.join(APP, "camimport.py"), "--manual"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return "Dienst nicht geladen – direkt gestartet (Rechte können abweichen)"
    except Exception as e:
        return "Fehler: %s" % e


def open_browser(url):
    """Öffnet ein eigenes Programmfenster (WKWebView, unabhängig von Safari-"Nur HTTPS").
    Scheitert das, Fallback auf den Standardbrowser mit 'localhost'-Adresse."""
    url = url.replace("127.0.0.1", "localhost", 1)
    script = os.path.join(APP, "ui_window.js")
    try:
        proc = subprocess.Popen(["/usr/bin/osascript", "-l", "JavaScript", script, url],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(3)
        if proc.poll() is None or proc.returncode == 0:
            return
    except Exception:
        pass
    subprocess.run(["open", url])


def ping_existing():
    info = read_json(pth("ui.json"), {})
    if not info.get("port"):
        return None
    try:
        import urllib.request
        url = "http://127.0.0.1:%d/ping?t=%s" % (info["port"], info["token"])
        with urllib.request.urlopen(url, timeout=1.5) as r:
            if r.status == 200:
                return "http://localhost:%d/?t=%s" % (info["port"], info["token"])
    except Exception:
        pass
    return None


def main():
    os.makedirs(APP, exist_ok=True)
    url = ping_existing()
    if url:
        if "--no-open" not in sys.argv:
            open_browser(url)
        return
    try:
        srv = HTTPServer(("127.0.0.1", PREFERRED_PORT), H)
    except OSError:
        srv = HTTPServer(("127.0.0.1", 0), H)
    STATE["port"] = srv.server_address[1]
    write_json(pth("ui.json"), {"port": STATE["port"], "token": STATE["token"], "pid": os.getpid()})

    def idle():
        while True:
            time.sleep(30)
            if time.time() - STATE["last"] > IDLE_SECONDS:
                os._exit(0)
    threading.Thread(target=idle, daemon=True).start()
    if "--no-open" not in sys.argv:
        open_browser("http://localhost:%d/?t=%s" % (STATE["port"], STATE["token"]))
    srv.serve_forever()


if __name__ == "__main__":
    main()
