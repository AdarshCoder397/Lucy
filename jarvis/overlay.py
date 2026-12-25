"""The visible Jarvis cursor and drawings, shown by the small `overlay` program above every window."""
from __future__ import annotations
import json, math, subprocess, threading, time
from .config import BASE

_lock, _p, _pos = threading.Lock(), None, [855.0, 450.0]

def send(**c) -> bool:
    global _p
    with _lock:
        try:
            if _p is None or _p.poll() is not None:
                _p = subprocess.Popen([str(BASE / "overlay")], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, text=True)
            _p.stdin.write(json.dumps(c) + "\n"); _p.stdin.flush(); return True
        except OSError: _p = None; return False

PACES = {"fast": .8, "balanced": 1.15, "deliberate": 2.0}
pace = PACES["fast"]

def move(x, y) -> float:
    """Glide there. Returns the seconds the glide takes: it grows gently with distance, like a hand does. The user's own mouse stays where it is."""
    d = math.hypot(x - _pos[0], y - _pos[1]); _pos[:] = [x, y]
    ms = 0 if d < 2 else min(460, 120 + 9.5 * d ** .5) * pace
    send(op="move", x=x, y=y, ms=ms); return ms / 1000

def tap(): send(op="click", x=_pos[0], y=_pos[1])
def position(): return tuple(_pos)
def running(): return _p is not None and _p.poll() is None

def close():
    global _p
    with _lock:
        if _p and _p.poll() is None:
            _p.stdin.close()
            try: _p.wait(1)
            except subprocess.TimeoutExpired: _p.kill()
        _p = None

specs = {}
items = {}          # what is drawn now: id -> short description, so the brain can change or remove it

def draw(item):
    old = specs.get(item["id"], {})
    item = {**{k: v for k, v in old.items() if k in ("x", "y", "x2", "y2", "w", "h", "color", "size", "shape")}, **item}      # a change keeps what it doesn't mention
    specs[item["id"]] = item
    items[item["id"]] = f"{item.get('shape', 'text')} {str(item.get('text') or '')[:60]} {item.get('color', '')} size {item.get('size', '')} at ({item.get('x', '')},{item.get('y', '')})"
    if item.get("fade"):                                    # it fades by itself, so forget it too, unless it has been redrawn since
        def gone():
            if specs.get(item["id"]) is item: items.pop(item["id"], None); specs.pop(item["id"], None)
        t = threading.Timer(float(item["fade"]) + .9, gone); t.daemon = True; t.start()
    return send(op="draw", **item)

shown = None        # the last thing pointed out to the user, so "click that" means exactly this, even after the drawing has faded

def remember(hit, at=None):
    """`at` is the window it was in (screen.front())."""
    global shown
    shown = {"text": str(hit.get("text") or "that"), "cx": hit["cx"], "cy": hit["cy"], "role": hit.get("role", ""), "window_id": (at or {}).get("window_id"), "title": (at or {}).get("title", ""), "at": time.monotonic()}
def forget():
    global shown; shown = None

STAY = 4.0          # seconds a highlight stays before it fades

def around(hit):
    """The box around something found on screen: centre and size, with a little air."""
    x, y, w, h = hit.get("x"), hit.get("y"), hit.get("w") or 60, hit.get("h") or 20
    cx, cy = (x + w / 2, y + h / 2) if x is not None and y is not None else (hit["cx"], hit["cy"])
    return {"x": cx, "y": cy, "w": w + 16, "h": h + 12}

def point_out(hits, shape="focus", color=None, fade=STAY):
    """Draw attention to one or more things for a moment."""
    for k in [k for k in list(specs) if k.startswith("mark")]: erase(k)
    bs = [around(h) for h in hits]
    if shape == "circle":
        for b in bs:                                         # an ellipse needs more room than a box, but stays on the screen
            b["w"], b["h"] = max(54, b["w"] * 1.25), max(46, b["h"] * 1.45); l, r = max(8, b["x"] - b["w"] / 2), b["x"] + b["w"] / 2; b["x"], b["w"] = (l + r) / 2, r - l
    if shape == "arrow":
        for b in bs:
            left = b["x"] > 260; tip = b["x"] + (-1 if left else 1) * (b["w"] / 2 + 4); b.update(x=tip + (-130 if left else 130), y=b["y"] + (80 if b["y"] < 300 else -80), x2=tip, y2=b["y"])
    if shape == "focus" and len(bs) > 1: bs = [{**bs[0], "also": [[b["x"], b["y"], b["w"], b["h"]] for b in bs[1:]]}]        # one dimmed screen with several openings
    for n, b in enumerate(bs): draw({"id": f"mark{n}", "shape": shape, "color": color or "yellow", "fade": fade, **b})

def erase(ident=None):
    if ident is None: items.clear(); specs.clear(); return send(op="clear")
    items.pop(ident, None); specs.pop(ident, None); return send(op="remove", id=ident)
