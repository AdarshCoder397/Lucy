#!/usr/bin/python3
"""Jarvis control: mc.py launch | warm | stop | status | say <command> | bench | test"""
from __future__ import annotations
import json, os, statistics, subprocess, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from jarvis import cua, hud
from jarvis.config import BASE, INBOX, ORB_APP, SESSION, SPEAKING_FLAG, STATUS_JSON, WARM_PID

ME = str(BASE / "mc.py")

def daemon_pids():
    out = subprocess.run(["/usr/bin/pgrep", "-f", ME + " warm"], capture_output=True, text=True).stdout.split()
    return [int(p) for p in out if int(p) != os.getpid()]

def stop_daemon():
    for p in daemon_pids():
        try: os.kill(p, 15)
        except ProcessLookupError: pass
    end = time.time() + 2
    while daemon_pids() and time.time() < end: time.sleep(.05)
    for p in daemon_pids():
        try: os.kill(p, 9)
        except ProcessLookupError: pass
    WARM_PID.unlink(missing_ok=True); hud.silence()

def stop():
    """The one way everything shuts down; the orb's x button and 'quit Jarvis' both use it."""
    stop_daemon(); cua.cli("end_session", session=SESSION)
    subprocess.run(["/usr/bin/pkill", "-x", "JarvisOrb"], capture_output=True)

def driver_ready():
    if not cua.refused(cua.cli("get_screen_size")): return True
    subprocess.run(["/usr/bin/open", "-g", "-a", "CuaDriver"], capture_output=True)
    for _ in range(20):
        time.sleep(.25)
        if not cua.refused(cua.cli("get_screen_size")): return True
    return False

def launch():
    stop_daemon()
    hud.status("PROCESSING", "Starting Jarvis…", detail="starting")
    if not driver_ready():
        hud.status("NEEDS YOU", "Cua Driver isn't running. Open CuaDriver from Applications."); print("cua-driver is not reachable", file=sys.stderr)
    if INBOX.exists():                       # keep only recent speech on disk
        lines = INBOX.read_text(errors="replace").splitlines()[-50:]
        INBOX.write_text("\n".join(lines) + ("\n" if lines else ""))
    if subprocess.run(["/usr/bin/pgrep", "-x", "JarvisOrb"], capture_output=True).returncode:
        subprocess.run(["/usr/bin/open", "-a", str(ORB_APP)], check=True)
    with open(BASE / "warm.log", "w") as log:
        p = subprocess.Popen(["/usr/bin/python3", ME, "warm"], stdout=log, stderr=log, stdin=subprocess.DEVNULL, start_new_session=True)
    WARM_PID.write_text(str(p.pid))

def bench():
    for t in ("list_apps", "get_screen_size"):
        def med(f): 
            r = []
            for _ in range(10): s = time.perf_counter(); f(t); r.append((time.perf_counter() - s) * 1000)
            return statistics.median(r)
        cua.fast.call(t); a, b = med(cua.fast.call), med(cua.cli)
        print(f"{t}: pipe {a:.1f} ms, CLI {b:.1f} ms, {b / a:.1f}x faster")

def main():
    c = sys.argv[1] if len(sys.argv) > 1 else "launch"
    if c == "launch": launch()
    elif c == "warm":
        from jarvis.daemon import Jarvis
        j = Jarvis(); j.run()
        if not WARM_PID.exists() or WARM_PID.read_text() == str(os.getpid()):
            WARM_PID.unlink(missing_ok=True)
            if j.by_voice: subprocess.run(["/usr/bin/pkill", "-x", "JarvisOrb"], capture_output=True)
    elif c == "stop": stop()
    elif c == "say":
        with open(INBOX, "a") as f: f.write(json.dumps({"text": " ".join(sys.argv[2:]), "source": "cli", "epoch": time.time()}) + "\n")
    elif c == "status":
        print("daemon", daemon_pids() or "off"); print("cursor program", "on" if subprocess.run(["/usr/bin/pgrep", "-f", str(BASE / "overlay")], capture_output=True).returncode == 0 else "off")
        print("status", STATUS_JSON.read_text() if STATUS_JSON.exists() else "none"); print("speaking", SPEAKING_FLAG.exists())
    elif c == "bench": bench()
    elif c == "test": sys.exit(subprocess.call(["/usr/bin/python3", "-m", "unittest", "discover", "-s", str(BASE / "tests")]))
    else: print(__doc__); sys.exit(1)

if __name__ == "__main__": main()
