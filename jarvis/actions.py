"""Runs intents. Every action checks for cancellation and reports what really happened."""
from __future__ import annotations
import datetime, re, subprocess, time
from pathlib import Path
from urllib.parse import quote_plus
from . import browser, critical, cua, hud, intents, learn, overlay, record, screen, whatsapp as wa
from .config import SESSION, load, save

RISKY = re.compile(r"\b(?:send|post|publish|submit|delete|remove|erase|trash|discard|pay|buy|purchase|order|checkout|check out|subscribe|transfer|"
                   r"confirm|accept|agree|allow|sign out|log ?out|share|invite|connect|follow|empty|reset|uninstall|format|bhejo|send now)\b", re.I)
TERMINALS = ("terminal", "iterm", "warp", "ghostty", "kitty")

class Pending:
    """One open question: a message body to dictate, or a yes/no confirmation. Expires after 60 s."""
    def __init__(self): self.clear()
    def clear(self): self.kind, self.data, self.until = None, None, 0
    def ask(self, kind, data): self.kind, self.data, self.until = kind, data, time.monotonic() + 60
    def take(self):
        k, d = (self.kind, self.data) if time.monotonic() < self.until else (None, None)
        self.clear(); return k, d

pending = Pending()

def _osa(*lines):
    r = subprocess.run(["/usr/bin/osascript"] + [x for l in lines for x in ("-e", l)], capture_output=True, text=True, timeout=15)
    return r.returncode == 0

def ask_send(chat, text, cfg, cancel):
    if cfg["confirm_sends"] == "inexact" and chat["exact"]:
        return wa.send(chat, text, cancel)
    pending.ask("confirm", (f"send to {chat['say']}", lambda c: wa.send(chat, text, c)))
    return f"Send “{text[:80]}” to {chat['say']}?"

def click(target, button="left", clicks=1, cancel=None, escalate=False):
    hit = shown_again(cancel, target)
    hit, s = (hit, 1.0) if hit else screen.locate(target, cancel, click=True)
    if s < .7 and escalate: raise Unsure(f"no button or link called '{target}' is visible. Reach it another way: a standard shortcut, a menu, or whatever contains it.")
    if not hit or s < .7: return f"I can't see {target} on the screen."
    kind = critical.needs_yes(hit.get("whole", hit["text"]), hud.said_now(), hit.get("role", ""))
    if kind:
        pending.ask("confirm", (f"click {hit['text'][:30]}", lambda c: click_at(hit, button, clicks, c)))
        return f"Should I click {hit['text'][:40]}?"
    return click_at(hit, button, clicks, cancel)

def shown_again(cancel=None, name=None, within=180):
    """The control last pointed out to the user, found afresh. None if there is none, it has gone, or `name` is something else."""
    s = overlay.shown
    if not s or time.monotonic() - s["at"] > within or (name and screen.score(name, s["text"]) < .9): return None
    at = screen.front()
    if s["window_id"] and at["window_id"] != s["window_id"]: return None
    far = lambda c: abs(c["cx"] - s["cx"]) + abs(c["cy"] - s["cy"])
    cs = screen.controls(at); same = sorted((c for c in cs if screen.norm(c["text"]) == screen.norm(s["text"]) and c["role"] != "StaticText"), key=far)
    if same: return same[0]                                      # it may have moved a little since
    near = screen.snap(s["cx"], s["cy"], cs)
    if near: return near
    if at["title"] != s["title"]: return None
    if s["role"]: return None                                    # it was a real control, and that has gone
    try: lines = [l for l in screen.ocr(cancel=cancel) if screen.score(s["text"], l["text"]) >= .7]
    except RuntimeError: return None
    lines = sorted((screen.aim(s["text"], l) for l in lines), key=far)
    if lines and far(lines[0]) < 60: return lines[0]
    return {"text": s["text"], "cx": s["cx"], "cy": s["cy"]} if time.monotonic() - s["at"] < 45 else None      # an icon without any name

PRESS = {"Button", "Link", "MenuItem", "MenuButton", "CheckBox", "RadioButton", "Tab", "Switch", "DisclosureTriangle"}       # pressed by their handle; anything else gets a real click

def click_at(hit, button, clicks, cancel):
    link = hit.get("url", "").startswith("http") and "#" not in hit["url"] and button == "left" and clicks == 1
    was = screen.front()["title"] if link else ""
    direct = hit.get("token") and hit.get("role") in PRESS and button == "left" and clicks == 1 and not hit.get("by_mouse")
    err = cua.press(hit, cancel) if direct else "mouse"
    if err: err = cua.click_xy(hit["cx"], hit["cy"], cancel, button, clicks)
    if err: return "The click was refused."
    if link and not followed(was, hit, cancel):                  # the page didn't move: press that exact link instead of a spot on the screen
        cua.overlay.tap(); cua.hands.mark()
        r = cua.fast.call("click", pid=hit["pid"], window_id=hit["window_id"], element_token=hit["again"]) if hit.get("again") else {"error": "gone"}
        if cua.refused(r) or not followed(was, hit, cancel): return f"The link “{hit['text'][:35]}” was clicked, but the page didn't change."
    return f"Clicked {hit['text'][:35]}."

def followed(was, hit, cancel, patience=1.6):
    """True once a clicked link has led somewhere. Otherwise hit["again"] is a fresh handle on the same link."""
    end = time.monotonic() + patience
    while time.monotonic() < end:
        cua.pause(.08, cancel); at = screen.front()
        if at["title"] != was or at["window_id"] != hit["window_id"]: return True
    same = [c for c in screen.controls(at) if c.get("url") == hit["url"] and abs(c["cx"] - hit["x"] - hit["w"] / 2) < 6 and abs(c["cy"] - hit["y"] - hit["h"] / 2) < 6]
    hit["again"] = same[0]["token"] if same else None
    return not same                                              # the link has gone, so something did happen

def open_app(app, cancel=None):
    r = subprocess.run(["/usr/bin/open", "-a", app], capture_output=True, text=True)
    if r.returncode: return f"I couldn't open {app}."
    for _ in range(30):                                     # ready means: in front, with a window
        if app.lower() in cua.front_app().get("name", "").lower() and cua.window()[1]: break
        cua.pause(.08, cancel)
    cua.glide_to_window(app, cancel)
    return f"Opened {app}."

def type_text(text, cancel=None):
    cua.glide_to_window(None, cancel); cua.check(cancel)
    err = cua.refused(cua.cli("type_text", session=SESSION, scope="desktop", text=text, delivery_mode="foreground"))
    return "I couldn't type there." if err else "Typed it."

class Unsure(Exception):
    """A built-in command couldn't be matched for certain, so the brain should take the request."""

def scroll(direction, cancel=None, amount=10):
    pid, wid, w = cua.window()
    if not wid: return "There's no window to scroll."
    b = w["bounds"]
    cua.glide(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2, cancel, .05)
    err = cua.desktop("scroll", cancel, x=round(b["x"] + b["width"] / 2), y=round(b["y"] + b["height"] / 2), direction=direction, amount=amount)
    return "I couldn't scroll that." if err else f"Scrolled {direction}."

_last = {"at": 0.0, "way": "down"}
def glide(way, end, cancel):
    """Scroll slowly for reading until the user says stop, or quickly to the end of the page. Stops by itself when the page no longer moves."""
    from .agent import AgentBrain
    old, still, t0 = AgentBrain.signature(), 0, time.monotonic()
    while time.monotonic() - t0 < (25 if end else 240):
        r = scroll(way, cancel, 50 if end else 2)
        if not r.startswith("Scrolled"): return r
        cua.pause(.15 if end else .7, cancel); new = AgentBrain.signature(); still = still + 1 if new == old else 0; old = new
        if still >= (2 if end else 6): break
    return f"That's the {'end' if way == 'down' else 'top'}." if end else "That's as far as it goes."

def screenshot(cancel=None):
    p = Path.home() / "Desktop" / f"Jarvis {datetime.datetime.now():%Y-%m-%d %H.%M.%S}.png"
    return "I couldn't take the screenshot." if cua.refused(screen.capture(str(p))) or not p.exists() else "Screenshot saved to your Desktop."

def media(op):
    for app in ("Spotify", "Music"):
        if subprocess.run(["/usr/bin/pgrep", "-x", app], capture_output=True).returncode == 0:
            verb = {"next": "next track", "previous": "previous track"}.get(op, op)
            return f"{op.capitalize()}." if _osa(f'tell application "{app}" to {verb}') else f"{app} didn't respond."
    return "Music and Spotify aren't running."

def volume(i):
    if "mute" in i: ok, m = _osa(f"set volume output muted {'true' if i['mute'] else 'false'}"), "Muted." if i["mute"] else "Unmuted."
    elif "level" in i: ok, m = _osa(f"set volume output volume {i['level']}"), f"Volume {i['level']}."
    else: ok, m = _osa(f"set volume output volume ((output volume of (get volume settings)) + {i['delta']})"), "Volume up." if i["delta"] > 0 else "Volume down."
    return m if ok else "I couldn't change the volume."

def set_voice(i):
    """Change how Jarvis speaks and moves, and remember it."""
    cfg = load(); r = cfg["voice_rate"]
    if i["what"] == "voice":
        have = subprocess.run(["/usr/bin/say", "-v", "?"], capture_output=True, text=True).stdout
        vs = [v for v in ("Aman", "Tara", "Rishi") if re.search(rf"^{v}\b.*en_IN", have, re.M)] or [cfg["voice_en"]]
        want = i.get("name", "").capitalize(); new = want if want in vs else vs[(vs.index(cfg["voice_en"]) + 1) % len(vs)] if cfg["voice_en"] in vs else vs[0]
        save({"voice_en": new}); return f"How's this? I'm {new} now."
    if i["what"] == "rate": save({"voice_rate": max(140, min(320, r + i["delta"]))}); return "Okay, talking like this now."
    save({"speed": i["speed"]}); overlay.pace = overlay.PACES[i["speed"]]; return f"Okay, moving at {i['speed']} speed."

def run(i, cfg, cancel, escalate=False) -> str:
    """Execute one intent and return the sentence to speak."""
    k, now = i["kind"], datetime.datetime.now()
    if k in ("open", "url", "profile", "wa", "close"): overlay.forget()
    if k == "hello": return "Yes?"
    if k == "undraw": overlay.erase(); return "Cleared."
    if k == "time": return f"It's {now.strftime('%I:%M %p').lstrip('0')}."
    if k == "date": return f"It's {now.strftime('%A, %d %B')}."
    if k == "battery":
        o = subprocess.run(["/usr/bin/pmset", "-g", "batt"], capture_output=True, text=True).stdout
        m = re.search(r"\d+%", o)
        return f"Battery {m.group(0)}, {'plugged in' if 'AC Power' in o else 'on battery'}." if m else "I can't read the battery."
    if k == "read": return screen.describe(i["region"], cancel)
    if k == "set": return set_voice(i)
    if k == "fullscreen":
        video = cua.front_app().get("name") in ("Google Chrome", "Brave Browser", "Safari") and "youtube" in ((cua.window()[2] or {}).get("title", "")).lower()
        e = cua.hotkey((["f"] if i["on"] else ["escape"]) if video else ["ctrl", "cmd", "f"], cancel)          # f is YouTube's own key
        return "That didn't work." if e else ("Full screen." if i["on"] else "Back to normal.")
    if k == "find":
        hit, s = screen.locate(i["target"], cancel)
        if escalate and s < .7: raise Unsure()
        if not hit: return f"I can't see {i['target']} on the screen."
        overlay.point_out([hit]); overlay.remember(hit, screen.front()); return f"It's {screen.place(hit['cx'], hit['cy'])}."
    if k == "highlight":
        hits = screen.everywhere(i["target"], cancel) if i.get("all") else []
        if not hits:
            hit, s = screen.locate(i["target"], cancel)
            if escalate and s < .7: raise Unsure(f"no control or text called '{i['target']}' was found. If it is a picture or an icon, look, then draw a focus around it with fade 4.")
            if not hit: return f"I can't see {i['target']} on the screen."
            hits = [hit]
        overlay.point_out(hits, i.get("shape") or "focus", i.get("color")); h = hits[0]
        if len(hits) == 1: overlay.remember(h, screen.front()); return f"Here, {screen.place(h['cx'], h['cy'])}."
        return f"I've marked all {len(hits)}."
    if k == "click_shown":
        hit = shown_again(cancel, within=180 if i.get("sure") else 60)
        if not hit:
            if escalate: raise Unsure("nothing was pointed out just now that is still there. Work out from the conversation what they mean.")
            return "I'm not sure what to click."
        kind = critical.needs_yes(hit["text"], hud.said_now(), hit.get("role", ""))
        if kind:
            pending.ask("confirm", (f"click {hit['text'][:30]}", lambda c: click_at(hit, i["button"], i["clicks"], c))); return f"Should I click {hit['text'][:40]}?"
        return click_at(hit, i["button"], i["clicks"], cancel)
    if k == "click": return click(i["target"], i["button"], i["clicks"], cancel, escalate)
    if k == "open":
        if escalate and i["app"] == "System Settings" and cua.front_app().get("name") not in ("Finder", "System Settings", None) and not re.search(r"\bsystem\b|\bmac\b|preferences", hud.said_now(), re.I):
            raise Unsure("'settings' can mean the app they are using or talking about (cmd+comma opens those) or the Mac's own. Go by the conversation; if nothing was said about an app, open System Settings.")
        return open_app(i["app"], cancel)
    if k == "close_all":
        keep = [a for a in (intents.match_app(x) for x in re.split(r",|\band\b|\baur\b", i["keep"])) if a]
        if i["keep"] and not keep: raise Unsure(f"the user wants every app closed except “{i['keep']}”, but that isn't an app Jarvis knows.")
        todo = [a for a in cua.running_apps() if a != "Finder" and a not in keep]; left = []
        for a in todo:
            cua.check(cancel)
            if not _osa(f'quit app "{a}"'): left.append(a)
        return "Nothing else is open." if not todo else f"Closed {len(todo) - len(left)} app{'s' * (len(todo) - len(left) != 1)}." + (f" {', '.join(left)} didn't close." if left else "")
    if k == "learned":
        if i["op"] == "tell": return hud.Loud(learn.memory.describe())
        if i["op"] == "track": return hud.Loud(record.log.describe())
        from . import jobs
        learn.memory.forget(); record.log.forget(); jobs.store(accounts={}, places={}, jobs={}); return hud.Loud("Done, I've forgotten all of it.")
    if k == "close": return f"Closing {i['app']}." if _osa(f'quit app "{i["app"]}"') else f"{i['app']} didn't close."
    if k == "url":
        q = i.get("query")
        base = {"youtube": "https://www.youtube.com/results?search_query=", "google": "https://www.google.com/search?q=", "wikipedia": "https://en.wikipedia.org/w/index.php?search="}
        if q and i["site"] == "google" and not i.get("said_google"):            # "search for orange" on Wikipedia means Wikipedia
            title = (cua.window()[2] or {}).get("title", "") if cua.front_app().get("name") in ("Google Chrome", "Brave Browser", "Safari") else ""
            i = {**i, "site": next((s for s in ("wikipedia", "youtube") if s in title.lower()), "google")}
        err = browser.open_url(base[i["site"]] + quote_plus(q) if q else i["url"], i.get("browser"), cancel)
        return err or (f"Searching {i['site'].capitalize()} for {q}." if q else f"Opening {i['label']}.")
    if k == "profile":
        if i.get("account") and escalate and not any(b in cua.front_app().get("name", "") for b in ("Chrome", "Brave")): raise Unsure("the user may mean an account inside this app, not a Chrome profile.")
        ok, msg, b = browser.switch_profile(i["name"], i["browser"], cancel, said=i.get("said") or i["name"] + " profile")
        if not ok and msg.startswith("Which profile?"): return hud.Loud("Which profile should I switch to?")
        if not ok and escalate: raise Unsure(msg)
        nxt = intents.parse(i["then"]) if ok and i.get("then") else None
        if nxt:
            if nxt["kind"] == "url": nxt["browser"] = b
            try: msg += " " + run(nxt, cfg, cancel)
            except Unsure as e: raise Unsure(f"already done: {msg} Don't do that again. Still to do: {i['then']}. {e}")
        return msg
    if k == "wa":
        try: chat = wa.open_chat(i["contact"], cancel)
        except wa.Stop as e:
            if escalate: raise Unsure(str(e))
            raise
        if i["body"]: return ask_send(chat, i["body"], cfg, cancel)
        pending.ask("body", chat); return f"Opened {chat['say']}. What should I say?"
    if k == "seq":
        out = ""
        for n, s in enumerate(i["steps"], 1):
            hud.status("RUNNING", out or "Working…", done=n - 1, total=len(i["steps"]), detail=s["kind"])
            out = run(s, cfg, cancel)
            if s["kind"] == "open": cua.pause(.6, cancel)
        return out
    if k == "more":
        if time.monotonic() - _last["at"] > 15: raise Unsure()           # "more" of what? The brain knows the conversation
        i = {"direction": _last["way"]}; k = "scroll"
    if k == "scroll":
        r = scroll(i["direction"], cancel); _last.update(at=time.monotonic(), way=i["direction"]); return r
    if k == "glide":
        hud.status("RUNNING", "Scrolling. Say stop when you like", detail="scrolling"); return glide(i["direction"], i["end"], cancel)
    if k == "type": return type_text(i["text"], cancel)
    if k == "keys": return "That key was refused." if cua.hotkey(i["keys"], cancel) else f"{i['label'].capitalize()}."
    if k == "volume": return volume(i)
    if k == "media": return media(i["op"])
    if k == "screenshot": return screenshot(cancel)
    raise Unsure(f"Jarvis has no built-in way to do the “{k}” part of this from here.")

def answer_pending(text, cfg, cancel):
    """Handle a reply to an open question. Returns the sentence to speak, or None if there was none."""
    kind, data = pending.take()
    if kind is None: return None
    if intents.is_no(text): return "Okay, cancelled."
    if kind == "confirm":
        if intents.is_yes(text): return data[1](cancel)
        pending.ask(kind, data)
        return f"Should I {data[0]}?"
    return ask_send(data, intents.message_body(text), cfg, cancel)
