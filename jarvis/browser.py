"""Chrome and Brave: open pages and switch profiles through the app's own Profiles menu."""
from __future__ import annotations
import difflib, re, subprocess, time
from .cua import fast, front_app, window, pause, check, refused

last = ""              # the browser used most recently, for when another app is in front
def default_browser():
    global last
    f = front_app().get("name", "").lower(); last = "Brave Browser" if "brave" in f else "Google Chrome" if "chrome" in f else last
    return last or "Google Chrome"

def open_url(url, browser=None, cancel=None):
    browser = browser or default_browser()
    check(cancel)
    r = subprocess.run(["/usr/bin/open", "-a", browser, url], capture_output=True, text=True)
    if r.returncode: return f"I couldn't open {browser}."
    global last; last = browser; return ""

def menu_items(res):
    """The driver lists a menu's items when asked for one that does not exist."""
    msg = refused(res)
    return re.findall(r'"([^"]+)"', msg.split("Items there:", 1)[1]) if "Items there:" in msg else []

known = []             # profile names seen this session, so the brain and the parser can recognise them

def spelled(s):
    """Letters and digits said one by one become words: 'S A M media 0 0' -> 'SAM media 00'."""
    return re.sub(r"\b[a-z](?:[ .]+[a-z]\b){1,}|\b\d(?: \d\b)+", lambda m: re.sub(r"[ .]", "", m.group(0)), s, flags=re.I)

def _tokens(s):
    s = spelled(re.sub(r"(?<=[a-z])(?=[A-Z])", " ", s).lower())
    for pat, to in ((r"\b(?:zero|oh|o) (?:zero|oh|o)\b|\bdouble (?:zero|o)\b|\boo\b", "00"), (r"\b(?:zero|oh|o) one\b", "01"), (r"\blinked in\b", "linkedin")):
        s = re.sub(pat, to, s)
    return re.findall(r"[a-z]+|\d+", s)

NOISE = set("a an the my this that it its is was i you me we want need to of for in on into with from by as and or then so just please now no not okay ok hey while can could would will "
            "open opened opening switch switched change launch use using go start select click paste copy put named name called which what one chrome google brave browser profile profiles account window "
            "kholo khol karo kar do wala wali ko mein se par jarvis bro".split())
def _said(s): return [t for t in _tokens(s) if t not in NOISE]

def _fit(q, name):
    """How many of the asked words this profile has. 0 if a number is missing: 00 and 01 are different people."""
    t = _tokens(name)
    return 0 if any(x.isdigit() and x not in t for x in q) else sum(1 for x in q if x in t or (len(x) > 3 and not x.isdigit() and difflib.get_close_matches(x, t, 1, .8)))

def match_profile(asked, names):
    """Best profile, or None if nothing fits or two fit equally."""
    exact = [n for n in names if n.lower().strip() == asked.lower().strip()]
    if len(exact) == 1 or asked in exact: return asked if asked in exact else exact[0]
    q = _said(asked) or _tokens(asked)
    if not q: return None
    ranked = sorted(((h / len(q), -abs(len(_tokens(n)) - len(q)), n) for n in names for h in [_fit(q, n)] if h), reverse=True)
    if not ranked or ranked[0][0] < .5: return None
    if len(ranked) > 1 and ranked[0][:2] == ranked[1][:2]: return None
    return ranked[0][2]

def named_in(said, names):
    """The profiles the user named beside the word "profile", in their own words."""
    ws, out = _tokens(said), []
    for i, w in enumerate(ws):
        if w not in ("profile", "profiles"): continue
        for part in ([ws[max(0, i - n):i] for n in range(9, 0, -1)], [ws[i + 1:i + 1 + n] for n in range(9, 0, -1)]):        # "the X profile", "the profile named X"
            hit = None
            for q in part:                                   # the longest run of words that all belong to one profile
                q = [t for t in q if t not in NOISE]
                if not any(len(t) > 2 and not t.isdigit() and t != "linkedin" for t in q): continue
                full = [n for n in names if _fit(q, n) == len(q)]
                if full: hit = match_profile(" ".join(q), full); break
            if hit: out.append(hit); break
    return list(dict.fromkeys(out))

def choose(asked, said, names):
    """The profile to open. The user's own words win over a name the brain picked that they never said."""
    pick, own = match_profile(asked, names) if asked else None, named_in(said, names) if said else []
    if pick and (pick in own or set(_tokens(pick)) <= set(_tokens(said))): return pick
    return own[0] if len(own) == 1 else pick

IGNORE = re.compile(r"^(?:edit|add|manage|guest|customi[sz]e|open guest|new)\b|…$|\.\.\.$", re.I)

def profiles(pid, wid):
    """The names in the menu bar's Profiles menu, read without opening it."""
    names = [i for i in menu_items(fast.call("invoke_menu", pid=pid, window_id=wid, path=["Profiles", "__jarvis_list__"])) if not IGNORE.search(i)]
    known[:] = names or known
    return names

def learn_names():
    """At the start: read the names if the browser is already open, so they are heard and understood."""
    pid, wid, _ = window("Google Chrome")
    if wid: profiles(pid, wid)

def showing(pid, wid):
    """(the profile this window belongs to, how much of the window is readable). Chrome ends its window titles with the profile's name."""
    els = fast.call("get_window_state", pid=pid, window_id=wid, include_screenshot=False, tree_format="elements", max_elements=40).get("elements") or []
    title = next((str(e.get("label") or "") for e in els if e.get("role") == "AXWindow"), "")
    m = re.search(r" [-–—] (?:Google Chrome|Brave(?: Browser)?) [-–—] (.+)$", title)
    return m.group(1).strip() if m else "", len(els)

def arrived(name, before, browser, cancel, patience=5.0):
    """Wait for a window of this profile to come to the front. Returns '' once it has, else the profile that is there instead."""
    end, cur, quiet = time.monotonic() + patience, "", 0
    while True:
        pid, wid, _ = window(browser); cur, n = showing(pid, wid) if wid else ("", 0)
        if cur == name or (cur and name.startswith(cur + " (") and wid != before): 
            for _ in range(8):                               # a new window names its controls a moment later
                if n >= 12: break
                pause(.15, cancel); n = showing(pid, wid)[1]
            return ""
        quiet = quiet + 1 if n > 3 and not cur else 0
        if quiet > 8: return ""                              # this browser doesn't say which profile a window is
        if time.monotonic() > end: return cur or "another profile"
        pause(.15, cancel)

def switch_profile(asked, browser=None, cancel=None, said=""):
    """Choose a profile in the menu bar's Profiles menu, and make sure its window came to the front. (ok, message, browser)"""
    browser = browser or default_browser()
    subprocess.run(["/usr/bin/open", "-a", browser], capture_output=True)
    pid = wid = None
    for _ in range(20):
        pid, wid, _w = window(browser)
        if wid: break
        pause(.15, cancel)
    if not pid: return False, f"I can't find {browser}.", browser
    names = []
    for _ in range(4):
        names = profiles(pid, wid)
        if names: break
        pause(.3, cancel); pid, wid, _w = window(browser)
    if not names: return False, f"I couldn't read {browser}'s Profiles menu.", browser
    name = choose(asked, said, names)
    if not name: return False, (f"No single profile fits “{asked}”. " if asked else "Which profile? ") + f"You have {', '.join(names)}.", browser
    cur = ""
    for _ in range(2):                                       # choosing it twice does no harm: it only brings the same window forward
        check(cancel); before = wid
        r = fast.call("invoke_menu", pid=pid, window_id=wid, path=["Profiles", name])
        if refused(r): return False, f"{browser} refused to switch profile: {refused(r)[:120]}", browser
        cur = arrived(name, before, browser, cancel)
        if not cur: globals()["last"] = browser; print("profile:", asked[:60], "->", name, flush=True); return True, f"Switched to {name}.", browser
        pid, wid, _w = window(browser)
    return False, f"I chose {name}, but {browser} still shows {cur}.", browser
