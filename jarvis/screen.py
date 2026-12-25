"""Screen reading: accessibility text first, Apple Vision OCR second."""
from __future__ import annotations
import difflib, json, os, re, subprocess, tempfile, time
from .config import OCR_BIN
from .cua import cli, fast, window, front_app, glide, click_xy, check, pause, refused, screen_size, screens, screen_at, screen_of

def capture(path, size=2200) -> dict:
    return fast.call("get_desktop_state", screenshot_out_file=path, max_image_dimension=size)

def ocr(sharp=False, cancel=None, keep=None) -> list:
    """Visible lines with logical screen coordinates. sharp: from a full-size picture, for small text. keep: also save the picture there.
    Vision's own "accurate" mode isn't used: on macOS 27 it takes over 14 seconds and finds nothing."""
    check(cancel)
    fd, tmp = tempfile.mkstemp(suffix=".png", prefix="jarvis_"); os.close(fd)
    try:
        pid, wid, win = window(); b, dx, dy = win.get("bounds"), 0, 0
        if wid and b and screen_of(b) != screens()[0]:          # the full picture shows only the main screen, so photograph the window itself
            cap = fast.call("get_window_state", pid=pid, window_id=wid, include_accessibility_tree=False, display_only=True, screenshot_out_file=tmp, max_image_dimension=0 if sharp else 2200)
            b = cap.get("window_bounds") or b; dx, dy = b["x"], b["y"]; cap = {**cap, "screen_width": b["width"], "screen_height": b["height"]}
        else: cap = capture(tmp, 0 if sharp else 2200)
        if refused(cap) or os.path.getsize(tmp) == 0:
            raise RuntimeError("I couldn't capture the screen: " + (refused(cap) or "empty picture"))
        check(cancel)
        w, h = cap.get("screen_width"), cap.get("screen_height")
        if not w:
            w, h = screen_size()
        out = subprocess.run([str(OCR_BIN), "--fast", "--screen-w", str(w),
                              "--screen-h", str(h), tmp], capture_output=True, text=True, timeout=20)
        if out.returncode:
            raise RuntimeError("Text recognition failed.")
        if keep:
            with open(tmp, "rb") as a, open(keep, "wb") as b:
                b.write(a.read())
        check(cancel)
        lines = json.loads(out.stdout)["lines"]
        if dx or dy:
            for l in lines: l.update(x=l["x"] + dx, y=l["y"] + dy, cx=l["cx"] + dx, cy=l["cy"] + dy, words=[[q[0], q[1] + dx, q[2] + dy, *q[3:]] for q in l.get("words") or []])
        return lines
    finally:
        os.unlink(tmp)            # screenshots are never left behind

ROW = re.compile(r'\[(\d+)\] (AX\w+)([^\n]*)')

def ax(query=None, limit=80) -> dict:
    pid, wid, w = window()
    r = {"app": front_app().get("name", "Unknown"), "title": (w.get("title") or "").strip(), "pid": pid,
         "window_id": wid, "bounds": w.get("bounds") or {}, "labels": [], "tree": ""}
    if pid and wid:
        a = dict(pid=pid, window_id=wid, include_screenshot=False, max_elements=limit)
        if query:
            a["query"] = query
        st = fast.call("get_window_state", **a)
        r["tree"] = st.get("tree_markdown", "")
        for _, role, rest in ROW.findall(r["tree"]):
            m = re.search(r'"([^"\n]{2,120})"', rest) or re.match(r' \(([^)\n]{2,80})\)', rest)
            if m and not role.startswith("AXMenu") and role != "AXWindow" and m.group(1) not in r["labels"]:
                r["labels"].append(m.group(1))
    return r

def norm(s):
    return re.sub(r"[^a-z0-9\u0900-\u097f]+", "", s.lower())

def score(query, text) -> float:
    """1.0 exact ... 0 unrelated."""
    q, t = norm(query), norm(text)
    if not q or not t:
        return 0
    if q == t:
        return 1.0
    if re.search(r"(?<!\w)" + re.escape(query.lower()) + r"(?!\w)", text.lower()):
        return .98 - min(.2, .004 * (len(t) - len(q)))    # shorter lines are likelier to be the control
    qt, tt = set(re.findall(r"\w+", query.lower())), set(re.findall(r"\w+", text.lower()))
    overlap = len(qt & tt) / len(qt) * .75 if qt else 0
    return max(overlap, difflib.SequenceMatcher(None, q, t).ratio() * .9)

def aim(query, line):
    """OCR may join neighbours into one line, so point at the matching words, not the line's middle."""
    q, ws = [norm(w) for w in re.findall(r"\w+", query)], line.get("words") or []
    for i in range(len(ws) - len(q) + 1 if q else 0):
        run = ws[i:i + len(q)]
        if [norm(w[0]) for w in run] == q:
            x, y, r, b = run[0][1], min(w[2] for w in run), run[-1][1] + run[-1][3], max(w[2] + w[4] for w in run)
            return {**line, "text": " ".join(w[0] for w in run), "whole": line["text"], "x": x, "y": y, "w": r - x, "h": b - y, "cx": (x + r) / 2, "cy": (y + b) / 2}
    m = re.search(r"(?<!\w)" + re.escape(query.lower()) + r"(?!\w)", line["text"].lower())
    if not m or not line.get("w"):
        return line
    n = len(line["text"])
    return {**line, "text": line["text"][m.start():m.end()], "whole": line["text"], "x": line["x"] + line["w"] * m.start() / n, "w": line["w"] * (m.end() - m.start()) / n, "cx": line["x"] + line["w"] * (m.start() + m.end()) / 2 / n}

def best(query, lines, floor=.52):
    ranked = sorted(((score(query, l["text"]), -len(l["text"]), i) for i, l in enumerate(lines)), reverse=True)
    if ranked and ranked[0][0] >= floor:
        return aim(query, lines[ranked[0][2]]), ranked[0][0]
    return None, 0

CLICKABLE = {"AXButton", "AXLink", "AXMenuItem", "AXMenuButton", "AXPopUpButton", "AXCheckBox", "AXRadioButton", "AXTextField", "AXTextArea", "AXComboBox", "AXTab",
             "AXCell", "AXRow", "AXDisclosureTriangle", "AXSlider", "AXSwitch", "AXSearchField", "AXStaticText", "AXImage", "AXHeading"}

def front() -> dict:
    """The app in front and its window, in one go."""
    pid, wid, w = window()
    return {"app": w.get("app_name") or front_app().get("name", "Unknown"), "title": (w.get("title") or "").strip(), "pid": pid, "window_id": wid, "bounds": w.get("bounds") or {}, "w": w}

def controls(at=None, limit=4000):
    """Named controls of the front window with exact screen positions, straight from macOS. `at` is a front() read a moment ago."""
    pid, wid, w = (at["pid"], at["window_id"], at["w"]) if at else window()
    if not wid: return []
    r = fast.call("get_window_state", pid=pid, window_id=wid, include_screenshot=False, tree_format="elements", max_elements=limit)
    return named(r.get("elements") or [], w["bounds"], pid, wid)

def named(elements, b, pid, wid):
    """The visible, named controls among what macOS listed."""
    out = []
    for e in elements:
        f, t = e.get("frame") or {}, str(e.get("label") or e.get("title") or "").strip()
        if e.get("role") not in CLICKABLE or not t or not f.get("w") or not f.get("h") or f["w"] < 3 or f["h"] < 3: continue
        cx, cy = f["x"] + f["w"] / 2, f["y"] + f["h"] / 2
        if not (b["x"] <= cx <= b["x"] + b["width"] and b["y"] <= cy <= b["y"] + b["height"]): continue     # scrolled out of view
        out.append({"text": re.sub(r"[\u200e\u200f]", "", t), "role": e["role"][2:], "x": f["x"], "y": f["y"], "w": f["w"], "h": f["h"], "cx": cx, "cy": cy,
                    "url": str(e.get("url") or ""), "token": e.get("element_token"), "pid": pid, "window_id": wid})
    return out

def twins(hit, cs):
    """Where the controls with exactly this name are. A row and the button inside it count as one."""
    if hit["role"] == "StaticText": return []
    out = []
    for c in cs:
        if norm(c["text"]) != norm(hit["text"]) or not norm(c["text"]) or c["role"] in ("StaticText", "Heading", "Image"): continue
        if any(o["x"] - 2 <= c["cx"] <= o["x"] + o["w"] + 2 and o["y"] - 2 <= c["cy"] <= o["y"] + o["h"] + 2 or c["x"] - 2 <= o["cx"] <= c["x"] + c["w"] + 2 and c["y"] - 2 <= o["cy"] <= c["y"] + c["h"] + 2 for o in out): continue
        out.append(c)
    if len({c.get("url") for c in out}) == 1 and out[0].get("url"): return []          # several links to the same page: any of them will do
    return [(c["cx"], c["cy"]) for c in out]

def settled(hit, cancel=None):
    """A link that wraps onto a second line has its middle in empty space or on other words, so aim at one of its own words."""
    if hit.get("role") != "Link" or hit["h"] < 30 or len(hit["text"].split()) < 2: return hit
    inside = lambda w: hit["x"] - 3 <= w[1] + w[3] / 2 <= hit["x"] + hit["w"] + 3 and hit["y"] - 3 <= w[2] + w[4] / 2 <= hit["y"] + hit["h"] + 3
    own = {norm(w) for w in hit["text"].split()}
    try: seen = [w for l in ocr(cancel=cancel) for w in l.get("words") or [] if norm(w[0]) in own and inside(w)]
    except RuntimeError: return hit
    if not seen: return hit
    w = max(seen, key=lambda w: len(w[0])); return {**hit, "cx": w[1] + w[3] / 2, "cy": w[2] + w[4] / 2}

def snap(x, y, cs, reach=9):
    """Positions from the brain are rounded, so move a near miss onto the small control it was meant for."""
    best_, far = None, reach
    for c in cs:
        if c["role"] in ("StaticText", "Heading", "Image", "TextArea", "Slider") or c["w"] > 260 or c["h"] > 60: continue
        d = ((max(c["x"] - x, 0, x - c["x"] - c["w"])) ** 2 + (max(c["y"] - y, 0, y - c["y"] - c["h"])) ** 2) ** .5
        if d < far or (d == far == 0 and c["w"] * c["h"] < best_["w"] * best_["h"]): best_, far = c, d
    return best_

def appear(query, cancel=None, patience=1.4, least=.45):
    """A control named ahead of time, as soon as the changing window shows it. None once the window is still without it. (Idea from OsmoDive.)"""
    t0, old = time.monotonic(), None
    while time.monotonic() - t0 < patience:
        check(cancel); cs = controls(); now = [(c["text"], c["x"], c["y"]) for c in cs]
        if now == old:                                  # two readings agree, so nothing is still moving
            hit = next((c for c in cs if score(query, c["text"]) >= .99 and c["role"] != "StaticText"), None)
            if hit: return {**settled(hit, cancel), "twins": twins(hit, cs)}
            if time.monotonic() - t0 > least: return None
        old = now; pause(.07, cancel)
    return None

heard = ""          # the user's latest words: they may be on screen too, in a chat box or a transcript, and are never what to click

def is_prose(query, line, cs):
    """Whether this text only mentions the name: in a sentence, in a box being typed in, or as the user's own request."""
    whole, q = line.get("whole") or line["text"], norm(query)
    if len(whole.split()) > len(query.split()) + 4: return True
    said = norm(heard)
    if len(norm(whole)) > len(q) + 3 and said and (norm(whole) in said or said in norm(whole)): return True
    return any(c["role"] in ("TextArea", "TextField") and c["x"] <= line["cx"] <= c["x"] + c["w"] and c["y"] <= line["cy"] <= c["y"] + c["h"] and c["h"] < 400 for c in cs)

def locate(query, cancel=None, click=False):
    """click: only something that can be pressed will do, not a sentence that mentions it.
    (line, score). Exact control names first, then text in a picture, then text in a full-size picture."""
    at = front(); cs = controls(at) if at["window_id"] else []; b = at["bounds"]
    boxes = cs
    if click: cs = [c for c in cs if not (c["role"] in ("TextArea", "StaticText", "Heading") and is_prose(query, c, []))]
    ranked = sorted(((score(query, c["text"]), c["role"] != "StaticText", -c["w"] * c["h"], i) for i, c in enumerate(cs)), reverse=True)
    if ranked and ranked[0][0] >= .93: return {**settled(cs[ranked[0][3]], cancel), "twins": twins(cs[ranked[0][3]], cs)}, ranked[0][0]
    check(cancel)
    def read(sharp):
        lines = ocr(sharp, cancel=cancel)                   # the window in front comes first; the menu bar, Dock and windows behind only if it isn't there
        if click: lines = [l for l in lines if not is_prose(query, aim(query, l), boxes)]
        mine = [l for l in lines if b and b["x"] <= l["cx"] <= b["x"] + b["width"] and b["y"] <= l["cy"] <= b["y"] + b["height"]]
        got = best(query, mine); return got if got[1] >= .8 else max(got, best(query, lines), key=lambda g: g[1])
    hit, s = read(False)
    if s < .8:
        hit2, s2 = read(True)
        if s2 > s:
            hit, s = hit2, s2
    return hit, s

def everywhere(query, cancel=None, most=12):
    """Every place in the front window with this name or text."""
    at = front(); b = at["bounds"]; out = []
    apart = lambda a, o: abs(a["cx"] - o["cx"]) > max(a["w"], o["w"]) / 2 or abs(a["cy"] - o["cy"]) > max(a["h"], o["h"]) / 2
    words = [w for w in re.findall(r"\w+", query)]
    for l in ocr(True, cancel=cancel):
        if b and not (b["x"] <= l["cx"] <= b["x"] + b["width"] and b["y"] <= l["cy"] <= b["y"] + b["height"]): continue
        ws = l.get("words") or []
        for i in range(len(ws) - len(words) + 1):           # a line can hold it more than once
            if [norm(w[0]) for w in ws[i:i + len(words)]] == [norm(w) for w in words]: out.append(aim(query, {**l, "words": ws[i:i + len(words)]}))
    for c in controls(at) if at["window_id"] else []:
        if score(query, c["text"]) >= .99 and all(apart(c, o) for o in out): out.append(c)
    return out[:most]

def place(x, y):
    """Where on the screen that is, in words."""
    x0, y0, w, h = screen_at(x, y); x, y = x - x0, y - y0; v = "top" if y < h / 3 else "bottom" if y > h * 2 / 3 else ""; s = "left" if x < w / 3 else "right" if x > w * 2 / 3 else ""
    return f"at the {v} {s}".rstrip() if v and s else f"at the {v}" if v else f"on the {s}" if s else "in the middle"

def region_lines(lines, region):
    x0, y0, w, h = screen_of(window()[2].get("bounds"))
    keep = {"top": lambda l: l["cy"] - y0 < h * .35, "bottom": lambda l: l["cy"] - y0 > h * .65, "left": lambda l: l["cx"] - x0 < w * .45,
            "right": lambda l: l["cx"] - x0 > w * .55, "middle": lambda l: h * .28 < l["cy"] - y0 < h * .72}.get(region, lambda l: True)
    return [l for l in lines if keep(l) and len(l["text"]) > 2]

def describe(region=None, cancel=None) -> str:
    a = ax(); lines = ocr(True, cancel=cancel)
    b = a["bounds"]
    if region:
        seen = region_lines(lines, region)
        return f"On the {region}: " + ". ".join(l["text"] for l in seen[:4])[:240] if seen else f"I don't see text on the {region}."
    if b:   # prefer text inside the front window
        inside = [l for l in lines if b["x"] <= l["cx"] <= b["x"] + b["width"] and b["y"] + 30 <= l["cy"] <= b["y"] + b["height"]]
        lines = inside or lines
    big = sorted((l for l in lines if len(l["text"]) > 3), key=lambda l: -l["h"])[:3]
    out = f"{a['app']} is open" + (f", showing {a['title'][:60]}" if a["title"] else "")
    return out + (". I see: " + ", ".join(l["text"][:48] for l in big) if big else "") + "."

def picture(path, cancel=None, width=1200):
    """(text lines, JPEG bytes) of the current screen. Nothing is left on disk here."""
    lines = ocr(cancel=cancel, keep=path); jpg = path + ".jpg"
    try:
        subprocess.run(["/usr/bin/sips", "-Z", str(width), "-s", "format", "jpeg", "-s", "formatOptions", "60", path, "--out", jpg], capture_output=True, timeout=10)
        with open(jpg, "rb") as f: return lines, f.read()
    finally:
        for p in (path, jpg):
            if os.path.exists(p): os.unlink(p)
