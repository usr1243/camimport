#!/usr/bin/env python3
"""CamImport – kopiert Videos von DJI-Kamera-Laufwerken auf eine Zielplatte.

Läuft per launchd (StartOnMount). Nur Standardbibliothek, Python 3.9-Syntax.
Löschen auf der Quelle nur nach frisch verifizierter Prüfsumme (nie standardmäßig).
"""
import argparse
import datetime
import fcntl
import hashlib
import json
import logging
import os
import re
import signal
import subprocess
import sys
import time
import unicodedata
from logging.handlers import RotatingFileHandler

HOME = os.path.expanduser("~")
APP = os.environ.get("CAMIMPORT_HOME") or os.path.join(HOME, "Library/Application Support/CamImport")
LOGDIR = os.environ.get("CAMIMPORT_LOGDIR") or os.path.join(HOME, "Library/Logs")
CHUNK = 8 * 1024 * 1024
RESERVE = 1024 ** 3
NAME_RE = re.compile(r"^DJI_(\d{4})(\d{2})(\d{2})\d{6}_\d{4}_D\.(MP4|LRF)$", re.I)
PARTIAL = ".camimport.partial"

DEFAULTS = {
    "version": 1,
    "enabled": True,
    "dest_root": "/Volumes/Meine Platte/DJI Osmo Action 6",
    "sources": [
        {"volume_name": "Action 6", "active": True},
        {"volume_name": "OsmoAction", "active": True},
    ],
    "copy_lrf": False,
    "delete_mode": "never",  # never | ask | auto
    "ask_timeout_seconds": 600,
    "debounce_seconds": 8,
}

log = logging.getLogger("camimport")
ABORT = {"flag": False}
NO_NOTIFY = {"flag": False}


# ---------- Hilfsfunktionen ----------
def p(name):
    return os.path.join(APP, name)


def write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def read_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def load_config(path):
    with open(path, "r", encoding="utf-8") as f:
        raw = json.load(f)
    cfg = dict(DEFAULTS)
    cfg.update(raw)
    if cfg["delete_mode"] not in ("never", "ask", "auto"):
        raise ValueError("delete_mode ungültig: %r" % cfg["delete_mode"])
    if not isinstance(cfg["dest_root"], str) or not os.path.isabs(cfg["dest_root"]):
        raise ValueError("dest_root muss ein absoluter Pfad sein")
    if not isinstance(cfg["sources"], list):
        raise ValueError("sources muss eine Liste sein")
    cfg["copy_lrf"] = bool(cfg["copy_lrf"])
    cfg["enabled"] = bool(cfg["enabled"])
    return cfg


def notify(msg):
    log.info("Mitteilung: %s", msg)
    if NO_NOTIFY["flag"]:
        return
    try:
        subprocess.run(
            ["osascript", "-e", "on run a", "-e",
             'display notification (item 1 of a) with title "CamImport"', "-e", "end run", msg],
            timeout=15, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:  # Mitteilung ist nie kritisch
        log.warning("Mitteilung fehlgeschlagen: %s", e)


def ask_delete(text, timeout):
    """Dialog. True nur bei ausdrücklichem 'Löschen'. Timeout/Fehler/Abbruch = behalten."""
    if NO_NOTIFY["flag"]:
        return os.environ.get("CAMIMPORT_TEST_ANSWER") == "delete"
    try:
        r = subprocess.run(
            ["osascript", "-e", "on run a", "-e",
             'display dialog (item 1 of a) with title "CamImport" buttons {"Behalten", "Löschen"} '
             'default button "Behalten" cancel button "Behalten" giving up after ' + str(int(timeout)),
             "-e", "end run", text],
            capture_output=True, text=True, timeout=timeout + 30)
        out = r.stdout
        return r.returncode == 0 and "button returned:Löschen" in out and "gave up:true" not in out
    except Exception as e:
        log.warning("Dialog fehlgeschlagen, behalte Dateien: %s", e)
        return False


def norm(name):
    return unicodedata.normalize("NFC", name).casefold()


def gb(n):
    return "%.1f GB" % (n / 1024 ** 3)


def date_for(path, name):
    m = NAME_RE.match(name)
    if m:
        try:
            return datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat(), "Name"
        except ValueError:
            pass
    ts = os.stat(path).st_mtime
    return datetime.datetime.fromtimestamp(ts).date().isoformat(), "mtime"


def sha256_file(path, nocache=False):
    h = hashlib.sha256()
    fd = os.open(path, os.O_RDONLY)
    try:
        if nocache:
            try:
                fcntl.fcntl(fd, fcntl.F_NOCACHE, 1)
            except Exception:
                pass
        while True:
            b = os.read(fd, CHUNK)
            if not b:
                break
            if ABORT["flag"]:
                raise InterruptedError("abgebrochen")
            h.update(b)
    finally:
        os.close(fd)
    return h.hexdigest()


class State:
    def __init__(self, enabled_write):
        self.w = enabled_write
        self.d = read_json(p("state.json"), {})
        self._t = 0

    def set(self, force=True, **kw):
        self.d.update(kw)
        if self.w and (force or time.time() - self._t > 1.5):
            self._t = time.time()
            try:
                write_json(p("state.json"), self.d)
            except Exception:
                pass


# ---------- Kern ----------
def find_sources(cfg, args, summary):
    out = []
    for s in cfg["sources"]:
        if not s.get("active", True):
            continue
        path = os.path.join(args.root, s["volume_name"])
        if not os.path.isdir(path) or not (args.skip_mount_check or os.path.ismount(path)):
            continue
        try:
            os.listdir(os.path.join(path, "DCIM"))
        except PermissionError as e:
            msg = "Keine Berechtigung für %s (%s) – siehe Anleitung" % (s["volume_name"], e)
            log.error(msg)
            summary["errors"].append(msg)
            summary["found"] = True
            if not args.dry_run:
                notify(msg)
            continue
        except OSError:
            continue  # kein DCIM = keine Kamera (z. B. Time Machine, DMG)
        out.append({"name": s["volume_name"], "path": path})
    return out


def check_dest(cfg, args):
    d = cfg["dest_root"]
    if not os.path.isdir(d):
        return "Zielordner fehlt: %s" % d
    if not os.access(d, os.W_OK):
        return "Zielordner nicht beschreibbar: %s" % d
    if not args.skip_mount_check:
        parts = d.split(os.sep)
        if len(parts) > 2 and parts[1] == "Volumes":
            mp = os.path.join("/Volumes", parts[2])
            if not os.path.ismount(mp):
                return "Zielplatte nicht angesteckt: %s" % mp
    return None


def build_dest_index(dest, errors):
    idx = {}
    for dp, dns, fns in os.walk(dest, onerror=errors.append):
        dns[:] = [d for d in dns if not d.startswith(".")]
        for fn in fns:
            if fn.startswith(".") or fn.endswith(PARTIAL):
                continue
            fp = os.path.join(dp, fn)
            try:
                sz = os.stat(fp).st_size
            except OSError:
                continue
            idx.setdefault(norm(fn), []).append((fp, sz))
    return idx


def cleanup_partials(dest, dry):
    for dp, dns, fns in os.walk(dest):
        dns[:] = [d for d in dns if not d.startswith(".")]
        for fn in fns:
            if fn.endswith(PARTIAL):
                log.info("Räume Rest auf: %s", os.path.join(dp, fn))
                if not dry:
                    try:
                        os.remove(os.path.join(dp, fn))
                    except OSError:
                        pass


def scan_candidates(src, cfg, errors):
    exts = (".mp4", ".lrf") if cfg["copy_lrf"] else (".mp4",)
    out = []
    for dp, dns, fns in os.walk(os.path.join(src["path"], "DCIM"), onerror=errors.append):
        dns[:] = [d for d in dns if not d.startswith(".")]
        for fn in sorted(fns):
            if fn.startswith(".") or not fn.lower().endswith(exts):
                continue
            fp = os.path.join(dp, fn)
            try:
                st = os.stat(fp)
            except OSError:
                continue
            date, how = date_for(fp, fn)
            out.append({"vol": src["name"], "path": fp, "name": fn, "size": st.st_size,
                        "mtime_ns": st.st_mtime_ns, "mtime": st.st_mtime, "date": date, "how": how})
    return out


def copy_verified(c, dest_dir, state):
    """Kopiert nach .partial, verifiziert Größe+SHA256 vom Ziel, benennt um. Gibt Zielpfad zurück."""
    os.makedirs(dest_dir, exist_ok=True)
    final = os.path.join(dest_dir, c["name"])
    part = final + PARTIAL
    if os.path.exists(final):
        raise FileExistsError(final)
    h = hashlib.sha256()
    done = 0
    sfd = os.open(c["path"], os.O_RDONLY)
    dfd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    try:
        while True:
            b = os.read(sfd, CHUNK)
            if not b:
                break
            if ABORT["flag"]:
                raise InterruptedError("abgebrochen")
            h.update(b)
            view = memoryview(b)
            while view:
                n = os.write(dfd, view)
                view = view[n:]
            done += len(b)
            state.set(force=False, current=c["name"], current_done=done, current_size=c["size"])
        try:
            fcntl.fcntl(dfd, fcntl.F_FULLFSYNC)
        except Exception:
            os.fsync(dfd)
    except BaseException:
        os.close(sfd)
        os.close(dfd)
        try:
            os.remove(part)
        except OSError:
            pass
        raise
    os.close(sfd)
    os.close(dfd)
    try:
        os.utime(part, (c["mtime"], c["mtime"]))
        if os.stat(part).st_size != c["size"] or done != c["size"]:
            raise IOError("Größe stimmt nicht nach dem Kopieren")
        if sha256_file(part, nocache=True) != h.hexdigest():
            raise IOError("Prüfsumme stimmt nicht")
        if os.path.exists(final):
            raise FileExistsError(final)
        os.rename(part, final)
    except BaseException:
        try:
            os.remove(part)
        except OSError:
            pass
        raise
    return final, h.hexdigest()


def run_round(cfg, args, st, summary):
    sources = find_sources(cfg, args, summary)
    if not sources:
        log.debug("Keine Kamera-Quelle da")
        return False
    summary["found"] = True
    names = ", ".join(s["name"] for s in sources)
    err = check_dest(cfg, args)
    if err:
        log.error(err)
        summary["errors"].append(err)
        if not args.dry_run:
            notify("Nichts kopiert: " + err)
        return False
    dest = cfg["dest_root"]
    cleanup_partials(dest, args.dry_run)
    st.set(running=True, message="Scanne %s" % names)
    walk_err = []
    idx = build_dest_index(dest, walk_err)
    if walk_err:  # unlesbares Ziel sähe leer aus -> Duplikate würden neu kopiert
        msg = "Zielordner nicht vollständig lesbar (%s) – nichts kopiert" % walk_err[0]
        log.error(msg)
        summary["errors"].append(msg)
        if not args.dry_run:
            notify(msg)
        return False
    delete_on = cfg["delete_mode"] != "never"
    hcache = read_json(p("hashcache.json"), {})

    # Quellen-Gerät darf nicht das Zielgerät sein
    try:
        ddev = os.stat(dest).st_dev
    except OSError:
        ddev = None

    plan = []
    for s in sources:
        if ddev is not None and os.stat(s["path"]).st_dev == ddev and not args.skip_mount_check:
            log.error("Quelle %s liegt auf demselben Gerät wie das Ziel", s["name"])
            continue
        scan_err = []
        found = scan_candidates(s, cfg, scan_err)
        if scan_err:
            msg = "Quelle %s nicht vollständig lesbar (%s)" % (s["name"], scan_err[0])
            log.error(msg)
            summary["errors"].append(msg)
        if not found:
            summary["empty"].append(s["name"])
        plan.extend(found)
    if not plan:
        log.info("Quellen (%s): keine Videos", names)
        return False

    to_copy = []
    verified = {}  # vol -> list
    for c in plan:
        if ABORT["flag"]:
            break
        ex = idx.get(norm(c["name"]), [])
        same = [e for e in ex if e[1] == c["size"]]
        if ex and not same:
            msg = "Konflikt (gleicher Name, andere Größe): %s" % c["name"]
            log.warning(msg)
            summary["conflicts"].append(c["name"])
            continue
        if same:
            if delete_on:
                try:
                    sh = sha256_file(c["path"])
                    ok = False
                    matched = None
                    for fp, sz in same:
                        stt = os.stat(fp)
                        key = fp
                        ent = hcache.get(key)
                        if ent and ent[0] == sz and ent[1] == stt.st_mtime_ns:
                            dh = ent[2]
                        else:
                            dh = sha256_file(fp)
                            hcache[key] = [sz, stt.st_mtime_ns, dh]
                        if dh == sh:
                            ok = True
                            matched = fp
                            break
                except InterruptedError:
                    break
                except OSError as e:
                    summary["errors"].append("%s: %s" % (c["name"], e))
                    continue
                if not ok:
                    log.warning("Konflikt (gleicher Name+Größe, andere Prüfsumme): %s", c["name"])
                    summary["conflicts"].append(c["name"])
                    continue
                verified.setdefault(c["vol"], []).append((c, matched))
            log.info("Schon vorhanden, übersprungen: %s", c["name"])
            summary["skipped"] += 1
            continue
        to_copy.append(c)

    if args.max_files:  # nur für Tests
        to_copy = sorted(to_copy, key=lambda c: c["size"])[:args.max_files]
    total = sum(c["size"] for c in to_copy)
    log.info("Plan: %d kopieren (%s), %d übersprungen, %d Konflikte; Quellen: %s",
             len(to_copy), gb(total), summary["skipped"], len(summary["conflicts"]), names)
    if args.dry_run:
        for c in to_copy:
            summary.setdefault("plan", []).append(
                {"vol": c["vol"], "name": c["name"], "date": c["date"], "size": c["size"]})
        summary["sources_found"] = [s["name"] for s in sources]
        for c in to_copy:
            print("KOPIEREN  %s/%s -> %s/%s/%s  (%s, Datum aus %s)" % (
                c["vol"], c["name"], dest, c["date"], c["name"], gb(c["size"]), c["how"]))
        for n in summary["conflicts"]:
            print("KONFLIKT  %s" % n)
        print("Zusammen: %d Dateien, %s; übersprungen %d" % (len(to_copy), gb(total), summary["skipped"]))
        return False

    if to_copy:
        free = os.statvfs(dest).f_bavail * os.statvfs(dest).f_frsize
        if total + RESERVE > free:
            msg = "Zu wenig Platz auf dem Ziel (%s nötig, %s frei)" % (gb(total), gb(free))
            summary["errors"].append(msg)
            notify(msg)
            to_copy = []

    done_count = 0
    for i, c in enumerate(to_copy):
        if ABORT["flag"]:
            break
        st.set(message="Kopiere %d/%d: %s" % (i + 1, len(to_copy), c["name"]))
        try:
            fp, sh = copy_verified(c, os.path.join(dest, c["date"]), st)
        except InterruptedError:
            summary["errors"].append("Abgebrochen bei %s" % c["name"])
            break
        except FileExistsError:
            summary["conflicts"].append(c["name"])
            continue
        except PermissionError as e:
            summary["errors"].append("Keine Berechtigung (%s) – siehe Anleitung" % e)
            notify("Keine Berechtigung beim Kopieren – siehe Anleitung")
            break
        except OSError as e:
            summary["errors"].append("%s: %s" % (c["name"], e))
            log.error("Fehler bei %s: %s", c["name"], e)
            if not os.path.exists(c["path"]):
                break  # Quelle weg
            continue
        summary["copied"] += 1
        summary["bytes"] += c["size"]
        done_count += 1
        idx.setdefault(norm(c["name"]), []).append((fp, c["size"]))
        verified.setdefault(c["vol"], []).append((c, fp))
        log.info("Kopiert+verifiziert: %s -> %s", c["name"], fp)
        if delete_on:
            try:
                stt = os.stat(fp)
                hcache[fp] = [stt.st_size, stt.st_mtime_ns, sh]
            except OSError:
                pass

    try:
        write_json(p("hashcache.json"), hcache)
    except Exception:
        pass

    # Löschphase
    if delete_on and not ABORT["flag"]:
        for vol, items in verified.items():
            if not items:
                continue
            nbytes = sum(c["size"] for c, _ in items)
            doit = cfg["delete_mode"] == "auto"
            if cfg["delete_mode"] == "ask":
                doit = ask_delete("%d verifizierte Dateien (%s) von \"%s\" löschen?\n"
                                  "Sie sind geprüft auf der Zielplatte vorhanden." % (len(items), gb(nbytes), vol),
                                  cfg["ask_timeout_seconds"])
            if not doit:
                log.info("Löschen auf %s: nein / behalten", vol)
                continue
            for c, fp in items:
                try:
                    s2 = os.stat(c["path"])
                    d2 = os.stat(fp)
                    if s2.st_size != c["size"] or s2.st_mtime_ns != c["mtime_ns"] or d2.st_size != c["size"]:
                        log.warning("Nicht gelöscht (Datei hat sich geändert): %s", c["name"])
                        continue
                    os.remove(c["path"])
                    summary["deleted"] += 1
                    log.info("Von Quelle gelöscht: %s", c["path"])
                except OSError as e:
                    summary["errors"].append("Löschen %s: %s" % (c["name"], e))
    return True


def summarize(summary):
    parts = []
    if summary["copied"]:
        parts.append("%d kopiert (%s)" % (summary["copied"], gb(summary["bytes"])))
    if summary["skipped"]:
        parts.append("%d schon da" % summary["skipped"])
    if summary["deleted"]:
        parts.append("%d von Karte gelöscht" % summary["deleted"])
    if summary["conflicts"]:
        parts.append("%d Konflikte" % len(summary["conflicts"]))
    if summary["errors"]:
        parts.append("%d Fehler" % len(summary["errors"]))
    return ", ".join(parts)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config")
    ap.add_argument("--root", default="/Volumes")
    ap.add_argument("--dest")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-debounce", action="store_true")
    ap.add_argument("--manual", action="store_true")
    ap.add_argument("--skip-mount-check", action="store_true")
    ap.add_argument("--no-notify", action="store_true")
    ap.add_argument("--verbose", action="store_true")
    ap.add_argument("--max-files", type=int, default=0, help="Test: nur die N kleinsten Dateien")
    args = ap.parse_args()
    NO_NOTIFY["flag"] = args.no_notify

    os.makedirs(APP, exist_ok=True)
    os.makedirs(LOGDIR, exist_ok=True)
    log.setLevel(logging.DEBUG if args.verbose else logging.INFO)
    fh = RotatingFileHandler(os.path.join(LOGDIR, "CamImport.log"), maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(fh)
    if args.dry_run or args.verbose:
        sh = logging.StreamHandler(sys.stderr)
        sh.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
        log.addHandler(sh)

    try:
        cfg = load_config(args.config or p("config.json"))
    except Exception as e:
        log.error("Konfiguration ungültig: %s", e)
        notify("Konfiguration ungültig – keine Aktion: %s" % e)
        return 1
    if args.dest:
        cfg["dest_root"] = args.dest

    check_token = None
    if os.path.exists(p("check.flag")):  # "Prüfen" aus der Oberfläche: Trockenlauf mit Ergebnisdatei
        try:
            check_token = open(p("check.flag")).read().strip() or "x"
            os.remove(p("check.flag"))
        except OSError:
            check_token = "x"
        args.dry_run = True
        args.no_debounce = True
    manual = args.manual or os.path.exists(p("manual.flag"))
    if not cfg["enabled"] and not manual and not args.dry_run:
        log.debug("Dienst ist ausgeschaltet")
        return 0
    if not (manual or args.no_debounce or args.dry_run):
        time.sleep(cfg["debounce_seconds"])

    lock = None
    if not args.dry_run:
        lock = open(p("run.lock"), "w")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            open(p("rescan.flag"), "w").close()
            log.info("Es läuft schon ein Import – Nachprüfung vorgemerkt")
            return 0
        signal.signal(signal.SIGTERM, lambda *_: ABORT.update(flag=True))
        signal.signal(signal.SIGINT, lambda *_: ABORT.update(flag=True))
        try:
            subprocess.Popen(["caffeinate", "-i", "-m", "-w", str(os.getpid())])
        except Exception:
            pass

    st = State(not args.dry_run)
    summary = {"copied": 0, "bytes": 0, "skipped": 0, "deleted": 0, "conflicts": [], "errors": [], "empty": [],
               "found": False}
    started = time.strftime("%Y-%m-%d %H:%M:%S")
    st.set(running=True, pid=os.getpid(), started=started, message="Start", current="")
    did = False
    try:
        for rnd_i in range(3):
            for f in ("rescan.flag", "manual.flag"):
                try:
                    os.remove(p(f))
                except OSError:
                    pass
            summary["empty"] = []
            skipped_before = summary["skipped"]
            round_did = run_round(cfg, args, st, summary)
            if rnd_i > 0:  # Nachprüfung: gerade kopierte Dateien nicht als "schon da" zählen
                summary["skipped"] = skipped_before
            summary["conflicts"] = list(dict.fromkeys(summary["conflicts"]))
            summary["errors"] = list(dict.fromkeys(summary["errors"]))
            did = round_did or did
            if ABORT["flag"] or args.dry_run:
                break
            # Mount während des Laufs kann untergehen: nach echter Arbeit immer einmal neu scannen
            again = os.path.exists(p("rescan.flag")) or os.path.exists(p("manual.flag"))
            if not again and not (rnd_i == 0 and round_did):
                break
    except Exception:
        log.exception("Unerwarteter Fehler")
        summary["errors"].append("Unerwarteter Fehler, siehe Log")
    if check_token is not None:
        plan = summary.get("plan", [])
        write_json(p("check.json"), {
            "token": check_token, "time": time.strftime("%Y-%m-%d %H:%M:%S"),
            "found": summary["found"], "sources": summary.get("sources_found", []),
            "empty": sorted(set(summary["empty"])), "plan": plan, "bytes": sum(x["size"] for x in plan),
            "skipped": summary["skipped"], "conflicts": summary["conflicts"], "errors": summary["errors"]})
        return 0
    text = summarize(summary)
    empty = ", ".join(sorted(set(summary["empty"])))
    if empty:
        text = (text + " · " if text else "") + "leer: " + empty
    if not args.dry_run:
        if text:
            notify("Import: " + text)
        upd = dict(running=False, pid=None, message="Bereit", current="")
        if summary["found"] or summary["errors"]:  # fremde Mounts (DMG, Platte allein) überschreiben nichts
            upd["last_run"] = {
                "time": time.strftime("%Y-%m-%d %H:%M:%S"), "summary": text or "nichts zu tun",
                "copied": summary["copied"], "skipped": summary["skipped"], "deleted": summary["deleted"],
                "conflicts": summary["conflicts"], "errors": summary["errors"]}
        st.set(**upd)
    return 1 if summary["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
