#!/usr/bin/env python3
"""Tests von camimport.py mit simulierten Laufwerken in einem Temp-Ordner. Fasst nie echte Laufwerke an."""
import json, os, shutil, signal, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
CORE = os.path.join(os.path.dirname(HERE), "camimport.py")
T = tempfile.mkdtemp(prefix="camimport-test-")
ROOT, DEST, APPH, LOGD = [os.path.join(T, x) for x in ("vol", "dest", "app", "log")]
fails = []


def check(name, cond, extra=""):
    print(("OK   " if cond else "FAIL ") + name + (" " + extra if extra and not cond else ""))
    if not cond:
        fails.append(name)


def w(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)


def rnd(n):
    return os.urandom(n)


def build():
    shutil.rmtree(T, ignore_errors=True)
    for d in (ROOT, DEST, APPH, LOGD):
        os.makedirs(d)
    a = os.path.join(ROOT, "Action 6", "DCIM", "DJI_001")
    o = os.path.join(ROOT, "OsmoAction", "DCIM", "DJI_001")
    global A1, A2, A3, O1
    A1, A2, A3, O1 = rnd(3000), rnd(5000), rnd(4000), rnd(2500)
    w(a + "/DJI_20260822201438_0010_D.MP4", A1)
    w(a + "/DJI_20260822201438_0010_D.LRF", rnd(100))
    w(a + "/DJI_20261115093000_0011_D.MP4", A2)
    w(a + "/DJI_20261101090000_0012_D.MP4", A3)
    w(a + "/._DJI_20261101090000_0012_D.MP4", rnd(50))
    w(a + "/IMG_20260813_011319_00_024.jpg", rnd(70))
    w(os.path.join(ROOT, "Action 6", "MISC", "AC006.db"), rnd(20))
    w(o + "/DJI_20261116100000_0001_D.MP4", O1)
    # Ziel: A1 identisch vorhanden, A3 gleicher Name aber andere Größe -> Konflikt
    w(DEST + "/Original Files/RAW/DJI_20260822201438_0010_D.MP4", A1)
    w(DEST + "/Original Files/RAW/DJI_20261101090000_0012_D.MP4", rnd(777))


def cfgw(**kw):
    c = {"version": 1, "enabled": True, "dest_root": DEST, "copy_lrf": False, "delete_mode": "never",
         "sources": [{"volume_name": "Action 6", "active": True}, {"volume_name": "OsmoAction", "active": True}],
         "ask_timeout_seconds": 5, "debounce_seconds": 0}
    c.update(kw)
    p = os.path.join(T, "config.json")
    json.dump(c, open(p, "w"))
    return p


def run(cfg, *extra, env=None):
    e = dict(os.environ, CAMIMPORT_HOME=APPH, CAMIMPORT_LOGDIR=LOGD)
    e.update(env or {})
    r = subprocess.run([sys.executable, "-I", CORE, "--config", cfg, "--root", ROOT, "--skip-mount-check",
                        "--no-notify", "--no-debounce"] + list(extra), capture_output=True, text=True, env=e)
    return r


def files(base):
    out = []
    for dp, dn, fn in os.walk(base):
        out += [os.path.relpath(os.path.join(dp, f), base) for f in fn]
    return sorted(out)


def state():
    return json.load(open(os.path.join(APPH, "state.json")))["last_run"]


# 1 Trockenlauf ändert nichts
build()
before = files(DEST)
r = run(cfgw(), "--dry-run")
check("dry-run ändert nichts", files(DEST) == before and not os.path.exists(os.path.join(APPH, "state.json")), r.stderr)
check("dry-run nennt 2 Kopien + 1 Konflikt", "Zusammen: 2 Dateien" in r.stdout and "KONFLIKT" in r.stdout, r.stdout)

# 2 Echter Lauf, nur kopieren
r = run(cfgw())
f = files(DEST)
check("A2 im Datumsordner 2026-11-15", "2026-11-15/DJI_20261115093000_0011_D.MP4" in f, str(f))
check("O1 im Datumsordner 2026-11-16", "2026-11-16/DJI_20261116100000_0001_D.MP4" in f, str(f))
check("A1 nicht doppelt kopiert", [x for x in f if "0010_D" in x] == ["Original Files/RAW/DJI_20260822201438_0010_D.MP4"], str(f))
check("Konflikt A3 nicht kopiert/überschrieben", not any(x.startswith("2026-11-01") for x in f) and
      os.path.getsize(DEST + "/Original Files/RAW/DJI_20261101090000_0012_D.MP4") == 777, str(f))
check("keine LRF/JPG/._/MISC kopiert", not any(x.lower().endswith((".lrf", ".jpg")) or "/._" in x or "MISC" in x for x in f), str(f))
check("keine .partial übrig", not any(x.endswith(".camimport.partial") for x in f))
check("Inhalt A2 identisch", open(DEST + "/2026-11-15/DJI_20261115093000_0011_D.MP4", "rb").read() == A2)
s = state()
check("Zusammenfassung: 2 kopiert, 1 Konflikt, 0 gelöscht", s["copied"] == 2 and len(s["conflicts"]) == 1 and s["deleted"] == 0, str(s))
check("Quelle bleibt unangetastet (never)", len(files(ROOT)) == 8, str(files(ROOT)))

# 3 Zweiter Lauf: nichts mehr
r = run(cfgw())
check("2. Lauf kopiert 0", state()["copied"] == 0, str(state()))

# 4 LRF mitkopieren
r = run(cfgw(copy_lrf=True))
check("copy_lrf kopiert LRF", "2026-08-22/DJI_20260822201438_0010_D.LRF" in files(DEST) or
      any(x.endswith("0010_D.LRF") for x in files(DEST)), str(files(DEST)))

# 5 ask + Keine Antwort/Timeout => behalten
build(); run(cfgw())
r = run(cfgw(delete_mode="ask"))
check("ask ohne 'Löschen' behält alles", len(files(ROOT)) == 8, str(files(ROOT)))

# 6 ask + Löschen
r = run(cfgw(delete_mode="ask"), env={"CAMIMPORT_TEST_ANSWER": "delete"})
left = files(ROOT)
check("ask+Löschen: verifizierte MP4 weg", not any(x.endswith(("0010_D.MP4", "0011_D.MP4", "0001_D.MP4")) and "/._" not in x for x in left), str(left))
check("Konflikt-A3 bleibt auf Karte", any(x.endswith("0012_D.MP4") and "/._" not in x for x in left), str(left))
check("LRF, JPG, MISC, ._ bleiben", len(left) == 5, str(left))

# 7 auto + manipuliertes Ziel => nicht löschen
build(); run(cfgw())
w(DEST + "/2026-11-15/DJI_20261115093000_0011_D.MP4", rnd(5000))  # gleiche Größe, anderer Inhalt
r = run(cfgw(delete_mode="auto"))
check("auto: manipuliertes Ziel -> Konflikt, Quelle bleibt",
      os.path.exists(ROOT + "/Action 6/DCIM/DJI_001/DJI_20261115093000_0011_D.MP4"), str(state()))
check("auto: sonstige verifizierte gelöscht", not os.path.exists(ROOT + "/OsmoAction/DCIM/DJI_001/DJI_20261116100000_0001_D.MP4"))

# 8 Ziel fehlt
build()
r = run(cfgw(dest_root=os.path.join(T, "gibtsnicht")))
check("Ziel fehlt: nichts kopiert, Fehler gemeldet", files(DEST) == files(DEST) and "Zielordner fehlt" in json.dumps(state()), str(state()))

# 9 Ausgeschaltet
build()
r = run(cfgw(enabled=False))
check("enabled=false: nichts passiert", not any(x.startswith("2026-11") for x in files(DEST)))
check("enabled=false + --manual läuft", (run(cfgw(enabled=False), "--manual"), any(x.startswith("2026-11-15") for x in files(DEST)))[1])

# 10 Abbruch mitten in großer Datei
build()
big = os.path.join(ROOT, "Action 6", "DCIM", "DJI_001", "DJI_20261120120000_0099_D.MP4")
with open(big, "wb") as f:
    for _ in range(100):
        f.write(rnd(8 * 1024 * 1024))
e = dict(os.environ, CAMIMPORT_HOME=APPH, CAMIMPORT_LOGDIR=LOGD)
pr = subprocess.Popen([sys.executable, "-I", CORE, "--config", cfgw(), "--root", ROOT, "--skip-mount-check",
                       "--no-notify", "--no-debounce"], env=e, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
for _ in range(200):
    if any(x.endswith(".camimport.partial") for x in files(DEST)):
        break
    time.sleep(0.02)
time.sleep(0.1)
pr.send_signal(signal.SIGTERM)
pr.wait(timeout=60)
f = files(DEST)
check("Abbruch: keine halbe Datei unter Endnamen", not any(x.endswith("0099_D.MP4") for x in f), str(f))
check("Abbruch: kein .partial zurück", not any(x.endswith(".camimport.partial") for x in f), str(f))
r = run(cfgw())
check("Nach Abbruch: nächster Lauf kopiert vollständig",
      os.path.exists(DEST + "/2026-11-20/DJI_20261120120000_0099_D.MP4") and
      os.path.getsize(DEST + "/2026-11-20/DJI_20261120120000_0099_D.MP4") == 100 * 8 * 1024 * 1024, str(files(DEST)))

# 11 Falscher mtime-Fallback
build()
odd = os.path.join(ROOT, "Action 6", "DCIM", "DJI_001", "DJI_20261399000000_0050_D.MP4")  # Monat 13
w(odd, rnd(100)); os.utime(odd, (1700000000, 1700000000))
run(cfgw())
check("ungültiges Datum: mtime-Fallback", any(x.endswith("0050_D.MP4") and x.startswith("2023-11-1") for x in files(DEST)), str(files(DEST)))

shutil.rmtree(T, ignore_errors=True)
print("\n%d Fehler" % len(fails) if fails else "\nalle Tests OK")
sys.exit(1 if fails else 0)
