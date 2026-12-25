"""cua-driver access: a fast persistent pipe for reads, a CLI-owned session for the visible cursor.

The driver lets one connection own a session name. "Jarvis" is owned by the CLI, so every
call that names it goes through cli(). The pipe has a session of its own.
"""
from __future__ import annotations
import ctypes, json, os, subprocess, tempfile, threading, time, uuid
from . import hands, overlay
from .config import BASE, CUA_BIN, SESSION

class Cancelled(Exception):
    pass

def check(cancel):
    if cancel is not None and cancel.is_set():
        raise Cancelled()

def pause(sec, cancel=None):
    if cancel is None:
        time.sleep(sec)
    elif cancel.wait(sec):
        raise Cancelled()

def refused(r) -> str:
    """Reason text if the driver refused or errored, else ''."""
    if r.get("status") == "refused" or r.get("refusal") or r.get("error"):
        x = r.get("refusal") or r.get("error")
        return (x.get("message") if isinstance(x, dict) else str(x)) or "refused"
    if isinstance(r.get("code"), str): return r["code"]         # some refusals carry only a code and a hint
    return ""

def cli(tool, **args) -> dict:
    try:
        p = subprocess.run([CUA_BIN, "call", tool, json.dumps(args)], capture_output=True, text=True, timeout=20)
        if not p.stdout.strip(): return {"error": f"no answer from the driver ({p.stderr.strip()[:120] or p.returncode})", "silent": True}
        return json.loads(p.stdout)
    except (ValueError, OSError, subprocess.TimeoutExpired) as e:
        return {"error": f"cua-driver {tool}: {e}"}

EYED = {"click", "invoke_menu", "get_window_state", "list_windows"}

class FastCUA:
    """Persistent `cua-driver mcp --legacy-mcp`. Reopens itself if the pipe dies."""
    def __init__(self):
        self._lock, self._p, self._id = threading.Lock(), None, 0
        self.eyes = "JarvisEyes-" + uuid.uuid4().hex[:6]            # one line to the driver owns one session

    def _open(self):
        self._p = subprocess.Popen([CUA_BIN, "mcp", "--legacy-mcp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, text=True, bufsize=1)
        self._rpc("initialize", {"protocolVersion": "2024-11-05", "capabilities": {},
                                 "clientInfo": {"name": "jarvis", "version": "6"}})
        self._write({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}}); self._eyes()

    def _eyes(self):
        """The driver draws a pointer of its own for every session unless told not to. Jarvis shows only the Mac's."""
        for tool, more in (("start_session", {}), ("set_agent_cursor_enabled", {"enabled": False})): self._rpc("tools/call", {"name": tool, "arguments": {"session": self.eyes, **more}})

    def _write(self, d):
        self._p.stdin.write(json.dumps(d) + "\n"); self._p.stdin.flush()

    def _rpc(self, method, params):
        self._id += 1; rid = self._id
        self._write({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
        while True:
            line = self._p.stdout.readline()
            if not line:
                raise BrokenPipeError("driver pipe closed")
            m = json.loads(line)
            if m.get("id") == rid:
                return m

    def call(self, tool, **args) -> dict:
        with self._lock:
            if self._p is None or self._p.poll() is not None:
                self._open()
            if tool in EYED: args.setdefault("session", self.eyes)
            try:
                m = self._rpc("tools/call", {"name": tool, "arguments": args})
                if '"session_ended"' in json.dumps(m)[:3000]: self._eyes(); m = self._rpc("tools/call", {"name": tool, "arguments": args})      # refused before doing anything
            except (BrokenPipeError, OSError) as e:
                # Not replayed: the action may already have happened.
                self._p = None
                return {"error": f"driver connection lost: {e}"}
        if "error" in m:
            return {"error": m["error"]}
        r = m.get("result", {})
        if isinstance(r.get("structuredContent"), dict):
            return r["structuredContent"]
        return {"error": str(r.get("content"))[:300]} if r.get("isError") else r

    def close(self):
        if self._p and self._p.poll() is None:
            self._p.terminate()

fast = FastCUA()

def screen_size():
    cg = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
    cg.CGMainDisplayID.restype = ctypes.c_uint32
    for f in (cg.CGDisplayPixelsWide, cg.CGDisplayPixelsHigh):
        f.argtypes, f.restype = [ctypes.c_uint32], ctypes.c_size_t
    d = cg.CGMainDisplayID()
    return float(cg.CGDisplayPixelsWide(d)), float(cg.CGDisplayPixelsHigh(d))

class _Rect(ctypes.Structure): _fields_ = [(n, ctypes.c_double) for n in ("x", "y", "w", "h")]
_seen = [0.0, []]
def screens():
    """Every screen as (x, y, width, height). The main one comes first; one to its left has a negative x."""
    if time.monotonic() - _seen[0] > 2:
        cg = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
        ids, n = (ctypes.c_uint32 * 16)(), ctypes.c_uint32()
        cg.CGDisplayBounds.argtypes, cg.CGDisplayBounds.restype = [ctypes.c_uint32], _Rect
        cg.CGGetActiveDisplayList(16, ids, ctypes.byref(n)); rs = [cg.CGDisplayBounds(ids[i]) for i in range(n.value)]
        _seen[:] = [time.monotonic(), sorted(((r.x, r.y, r.w, r.h) for r in rs), key=lambda r: (r[0], r[1]) != (0, 0))]
    return _seen[1] or [(0.0, 0.0, *screen_size())]
def screen_at(x, y):
    """The screen this point is on, or the main one."""
    all_ = screens(); return next((r for r in all_ if r[0] <= x < r[0] + r[2] and r[1] <= y < r[1] + r[3]), all_[0])
def screen_of(b):
    """The screen a window is on."""
    return screen_at(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2) if b else screens()[0]

# ---- visible cursor: drawn by overlay.py. The driver's own cursor sits below other windows, so it stays off ----
def under_orb(x, y):
    """Is this point covered by Jarvis's own orb? It steps aside when asked."""
    if x is None or y is None: return False
    try: o = json.loads((BASE / "orb.json").read_text()); return o["x"] <= x <= o["x"] + o["w"] and o["y"] <= y <= o["y"] + o["h"]
    except (OSError, ValueError, KeyError, TypeError): return False

def desktop(tool, cancel=None, **args) -> str:
    """Pointer action at screen points. The driver wants this session to have read the desktop first, and says so before sending anything."""
    w, h = screen_size()
    a = dict(session=SESSION, scope="desktop", delivery_mode="foreground", coordinate_space={"width": w, "height": h}, **args)
    hands.yield_to_user(cancel, pause); home = hands.pointer()
    if any(under_orb(args.get(i), args.get(j)) for i, j in (("x", "y"), ("from_x", "from_y"), ("to_x", "to_y"))): (BASE / "aside").write_text("1"); pause(.12, cancel)
    r = cli(tool, **a)
    if r.get("code") == "screenshot_context_missing":
        read_desktop(); check(cancel); r = cli(tool, **a)
    if r.get("code") == "session_ended" or "has ended" in refused(r): ensure_cursor(); check(cancel); r = cli(tool, **a)
    hands.mark()
    if home: time.sleep(.05); hands.put_back(home)
    if refused(r): print("driver refused", tool, json.dumps(r)[:200], flush=True)
    return refused(r)

def read_desktop():
    fd, path = tempfile.mkstemp(suffix=".png", prefix="jarvis_"); os.close(fd)
    try: cli("get_desktop_state", session=SESSION, screenshot_out_file=path, max_image_dimension=0)
    finally: os.unlink(path)

def ensure_cursor() -> str:
    """Open the driver session used for clicks, and show the cursor. Returns '' or the reason it failed."""
    r = cli("start_session", session=SESSION)
    if refused(r):
        return refused(r)
    cli("set_agent_cursor_enabled", session=SESSION, enabled=False); read_desktop()
    return "" if overlay.send(op="show") else "the cursor program is missing; run ./build.sh"

def glide(x, y, cancel=None, dwell=0.03):
    check(cancel)
    pause(overlay.move(round(x, 1), round(y, 1)) + dwell, cancel)

def drag(x1, y1, x2, y2, cancel=None) -> str:
    glide(x1, y1, cancel)
    return desktop("drag", cancel, from_x=x1, from_y=y1, to_x=x2, to_y=y2, duration_ms=300)

def click_xy(x, y, cancel=None, button="left", clicks=1) -> str:
    """Glide, then click at logical screen points. Returns '' or the refusal reason."""
    glide(x, y, cancel)          # returns once the cursor has landed
    check(cancel); overlay.tap()
    a = dict(x=round(x, 1), y=round(y, 1))
    if button != "left":
        a["button"] = button
    return desktop("double_click" if clicks == 2 else "click", cancel, **a)

def press(hit, cancel=None) -> str:
    """Press a control by its own handle: on any screen, even under something else, and without borrowing the mouse. Returns '' or the refusal."""
    check(cancel); pause(overlay.move(round(hit["cx"], 1), round(hit["cy"], 1)) * .75, cancel); overlay.tap()
    r = fast.call("click", pid=hit["pid"], window_id=hit["window_id"], element_token=hit["token"]); return refused(r)

def click_token(token, cancel=None, at=None) -> str:
    if at:
        glide(at[0], at[1], cancel)
    check(cancel); overlay.tap()
    return refused(cli("click", session=SESSION, element_token=token, delivery_mode="foreground"))

# ---- windows ----
def apps():
    return fast.call("list_apps").get("apps", [])

def running_apps():
    """Apps with a window open, by name. Jarvis's own programs don't count."""
    ws = fast.call("list_windows").get("windows", [])
    return sorted({str(w.get("app_name") or "").strip("\u200e ") for w in ws if w["bounds"]["height"] > 100 and w.get("layer", 0) == 0} - {"", "JarvisOrb", "overlay", "CuaDriver"})

def front_app() -> dict:
    return next((a for a in apps() if a.get("active")), {})

def window(app_name=None):
    """(pid, window_id, window) for the named app, or the front app."""
    if app_name:
        al = apps(); n = app_name.lower()
        a = next((a for a in al if a.get("running") and a.get("name", "").lower() == n), None) or \
            next((a for a in al if a.get("running") and n in a.get("name", "").lower()), {})
    else:
        a = front_app()
    if not a.get("pid"):
        return None, None, {}
    ws = [w for w in fast.call("list_windows", pid=a["pid"]).get("windows", []) if w["bounds"]["height"] > 100]
    ws.sort(key=lambda w: (not w.get("is_on_screen"), w.get("z_index") if w.get("z_index") is not None else 1e9))
    w = ws[0] if ws else {}
    return a["pid"], w.get("window_id"), w

def glide_to_window(app_name=None, cancel=None):
    check(cancel)                                               # typing and opening need no pointer, so it stays where the user left it

def tight():
    """Whether the Mac is short of memory. Then nothing is started that can wait."""
    try: n, size = ctypes.c_int(0), ctypes.c_size_t(4); ctypes.CDLL(None).sysctlbyname(b"kern.memorystatus_vm_pressure_level", ctypes.byref(n), ctypes.byref(size), None, 0); return n.value >= 2
    except (OSError, AttributeError): return False

HARMLESS = {("cmd", "l"), ("cmd", "c"), ("cmd", "a"), ("cmd", "f"), ("escape",)}          # pressing these twice changes nothing
def hotkey(keys, cancel=None) -> str:
    check(cancel)
    pid, wid, _ = window()
    if not pid:
        return "no front app"
    a = dict(session=SESSION, pid=pid)
    if wid:
        a.update(window_id=wid, delivery_mode="foreground")
    send = lambda: cli("press_key", key=keys[0], **a) if len(keys) == 1 else cli("hotkey", keys=list(keys), **a)
    hands.mark(); r = send(); hands.mark()
    if r.get("silent"):                                       # the driver gave no answer, so nobody knows whether the keys arrived
        if tuple(keys) not in HARMLESS: return "the driver didn't answer, so the keys may or may not have arrived. Look before pressing them again"
        pause(.2, cancel); r = send(); hands.mark()
    if refused(r) and (not wid or "not_found" in refused(r)): r = cli("press_key", key=keys[0], scope="desktop", session=SESSION) if len(keys) == 1 else cli("hotkey", keys=list(keys), scope="desktop", session=SESSION); hands.mark()      # no window open: to whatever is in front
    if refused(r): print("driver refused keys", json.dumps(r)[:200], flush=True)
    return refused(r)
