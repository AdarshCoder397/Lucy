"""Chrome and Brave: open pages and switch profiles through the app's own Profiles menu."""
from __future__ import annotations
import difflib, re, subprocess
from .cua import fast, front_app, window, glide, glide_to_window, pause, check, refused

def default_browser():
    return "Brave Browser" if "brave" in front_app().get("name", "").lower() else "Google Chrome"

def open_url(url, browser=None, cancel=None):
    browser = browser or default_browser()
    check(cancel)
    r = subprocess.run(["/usr/bin/open", "-a", browser, url], capture_output=True, text=True)
    return "" if r.returncode == 0 else f"I couldn't open {browser}."

def menu_items(res):
    """The driver lists a menu's items when asked for one that does not exist."""
    msg = refused(res)
    return re.findall(r'"([^"]+)"', msg.split("Items there:", 1)[1]) if "Items there:" in msg else []

known = []             # profile names seen this session, so the brain and the parser can recognise them

def _tokens(s):
    s = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", s).lower()
    for pat, to in ((r"\b(?:zero|oh|o) (?:zero|oh|o)\b|\bdouble (?:zero|o)\b", "00"),
                    (r"\b(?:zero|oh|o) one\b", "01")):
        s = re.sub(pat, to, s)
    return re.findall(r"[a-z]+|\d+", s)

def match_profile(asked, names):
    """Best profile, or None if nothing fits or two fit equally."""
    q = _tokens(asked)
    if not q: return None
    ranked = []
    for n in names:
        t = _tokens(n)
        hit = sum(1 for x in q if x in t or (len(x) > 3 and not x.isdigit() and difflib.get_close_matches(x, t, 1, .8)))
        digits = [x for x in q if x.isdigit()]
        if hit == 0 or any(d not in t for d in digits): continue
        ranked.append((hit / len(q), -abs(len(t) - len(q)), n))
    ranked.sort(reverse=True)
    if not ranked or ranked[0][0] < .5: return None
    if len(ranked) > 1 and ranked[0][:2] == ranked[1][:2]: return None
    return ranked[0][2]

IGNORE = re.compile(r"^(?:edit|add|manage|guest|customi[sz]e|open guest|new)\b|…$|\.\.\.$", re.I)

def switch_profile(asked, browser=None, cancel=None):
    """(ok, message, browser)"""
    browser = browser or default_browser()
    subprocess.run(["/usr/bin/open", "-a", browser], capture_output=True)
    pid = wid = None
    for _ in range(20):
        pid, wid, _w = window(browser)
        if wid: break
        pause(.15, cancel)
    if not wid: return False, f"I can't find a {browser} window.", browser
    names = [i for i in menu_items(fast.call("invoke_menu", pid=pid, window_id=wid, path=["Profiles", "__jarvis_list__"])) if not IGNORE.search(i)]
    known[:] = names or known
    if not names: return False, f"I couldn't read {browser}'s Profiles menu.", browser
    name = match_profile(asked, names)
    if not name: return False, f"I'm not sure which profile that is. You have {', '.join(names[:5])}.", browser
    check(cancel)
    r = fast.call("invoke_menu", pid=pid, window_id=wid, path=["Profiles", name])
    if refused(r): return False, f"{browser} refused to switch profile.", browser
    pause(.4, cancel); glide_to_window(browser, cancel)
    return True, f"Switched to {name}.", browser
