"""Watches the inbox every 20 ms and feeds one cancellable worker."""
from __future__ import annotations
import json, os, re, signal, subprocess, threading, time, traceback
from . import actions, brain, brains, browser, cua, ears, hands, hud, intents, overlay, screen, whatsapp
from .config import BASE, INBOX, HINTS, load, save_llm, write_atomic

class Inbox:
    def __init__(self, path=INBOX):
        self.path = path; path.touch(); self.pos, self.rest = path.stat().st_size, b""
    def read(self):
        n = self.path.stat().st_size if self.path.exists() else 0
        if n < self.pos: self.pos, self.rest = 0, b""
        if n == self.pos: return []
        with open(self.path, "rb") as f: f.seek(self.pos); d = self.rest + f.read(); self.pos = f.tell()
        *lines, self.rest = d.split(b"\n"); out = []
        for l in lines:
            try: out.append(json.loads(l))
            except ValueError: pass
        return [x for x in out if isinstance(x, dict) and str(x.get("text", "")).strip()]

SPOKEN = {"hello", "time", "date", "battery", "read", "set"}          # built-in commands whose whole point is the answer

class Early:
    """Harmless commands carried out while the user is still talking."""
    def __init__(self, cfg): self.cfg, self.jobs, self.out, self.cancel, self.lock = cfg, [], [], threading.Event(), threading.Lock(); self.t = None
    def add(self, clauses):
        for c in clauses[len(self.jobs):]:
            self.jobs.append(c); prev = self.t; self.t = threading.Thread(target=self.work, args=(c, prev), daemon=True); self.t.start()
    def work(self, clause, prev):
        if prev: prev.join()
        hud.bind(self.cancel)
        try:
            hud.status("RUNNING", clause, clause, detail="working"); self.out.append(actions.run(intents.parse(clause), self.cfg, self.cancel, escalate=False) or "Done.")
        except Exception as e: self.out.append(f"{clause}: failed ({e}).")
    def result(self, cancel):
        while self.t and self.t.is_alive(): cua.pause(.02, cancel)
        return " ".join(self.out)
    def left(self, text):
        """The part of the finished sentence that has not been done. The whole text if the words changed."""
        for c in self.jobs:
            if intents.parse(text) and intents.parse(text) == intents.parse(c): return ""
            n = len(c.split()); ws = text.split()
            if [ears.norm(w) for w in ws[:n]] != [ears.norm(w) for w in c.split()]: return text
            text = re.sub(r"^(?:(?:and|then|aur|phir)\b\s*)+", "", " ".join(ws[n:]), flags=re.I)
        return text

class Jarvis:
    def __init__(self): self.cancel, self.thread, self.brain, self.sig, self.last_ask, self.quit = None, None, None, None, 0, threading.Event(); self.signing = None; self.by_voice = False; self.held = self.now = None; self.early, self.solo, self.over = None, "", False; self.latest = ("", 0.0)
    def get_brain(self, cfg):
        name = cfg["llm"]["provider"]; same = isinstance(getattr(self.brain, "p", None), brains.Brains) and name in brains.MAKE
        sig = json.dumps({k: v for k, v in cfg["llm"].items() if k not in ("provider", "auto_switch", "planner") or name not in brains.MAKE}, sort_keys=True)
        if same and sig == self.sig: self.brain.p.prefer(name, cfg["llm"]["auto_switch"])      # same conversation, another brain
        if self.brain is None or sig != self.sig:           # a config edit applies on the next question
            b = brain.make_brain(cfg)
            if b is None: return None
            if self.brain: self.brain.p.close()
            self.brain, self.sig = b, sig
        self.brain.cfg = cfg
        if isinstance(getattr(self.brain, "p", None), brains.Brains): self.brain.p.cfg = cfg
        return self.brain
    def interrupt(self):
        if self.cancel: self.cancel.set()
        if self.early: self.early.cancel.set(); self.early = None
        hud.silence()
        if self.thread and self.thread.is_alive(): self.thread.join(.35)
    def set_brain(self, i):
        """Which AI does the thinking: asked for by voice, by the orb's menu or by its shortcut."""
        cfg = load(); b = self.get_brain(cfg); have = isinstance(getattr(b, "p", None), brains.Brains)
        if i["op"] == "status": return b.p.describe() if have else "I don't have a brain connected."
        if i["op"] == "auto":
            save_llm(auto_switch=i["on"]); self.get_brain(load()); return "Okay, I'll switch by myself when one runs out." if i["on"] else "Okay, I'll stay on the one you choose."
        if i["op"] == "smart":
            save_llm(smart=i["on"]); self.get_brain(load()); return "Okay, I'll pick the model by how hard the job is." if i["on"] else "Okay, I'll keep to the fast model."
        if i["op"] == "plan":
            save_llm(planner=i["on"]); b = self.get_brain(load())
            if have: b.p.cfg = b.cfg; b.p.publish()
            return "Okay, I'll plan the harder things first." if i["on"] else "Okay, I'll skip the planning."
        name = i.get("name") or (b.p.after() if have else "codex")
        again = have and b.p.want == name                      # picked twice: try it even if it said it was used up
        save_llm(provider=name); b = self.get_brain(load())
        said = b.p.chosen(insist=again)
        if name == "claude" and b.p.out.get("claude", ("",))[0] == "signin": return self.sign_in(b)
        return said
    def sign_in(self, b, every=2.5, limit=600):
        """Picking Claude while signed out opens Claude's own sign-in page. The user signs in there; Jarvis only notices when it is done, then switches."""
        meanwhile = b.p.stand_in()
        if self.signing and self.signing.is_alive(): return "I'm still waiting for you to finish signing in to Claude." + meanwhile
        if subprocess.run(["/usr/bin/open", str(BASE / "sign-in-claude.command")], capture_output=True).returncode: return "I couldn't open Claude's sign-in window."
        def watch():
            end = time.monotonic() + limit
            while time.monotonic() < end and not self.quit.wait(every):
                if brains.signed_in("claude") is not None: continue
                b.p.out.pop("claude", None)
                if b.p.want == "claude": said = b.p.chosen(); b.due.append("You're signed in. " + said)
                else: b.p.publish()
                return
        self.signing = threading.Thread(target=watch, daemon=True); self.signing.start()
        return "Claude needs you to sign in once. I've opened the page, and I'll switch as soon as you're done." + meanwhile
    def busy(self): return bool(self.thread and self.thread.is_alive())
    def handle(self, item):
        if item.get("ear"):
            item = self.hear(item)
            if item is None: return
        if item.get("partial"): return self.preview(item["text"].strip())
        new = " ".join(ears.norm(w) for w in item["text"].split()); old, at = self.latest; self.latest = (new, time.monotonic())
        if len(new.split()) >= 3 and new == old and time.monotonic() - at < 1.5: return              # the same sentence delivered twice
        early, self.early = self.early, None
        text = item["text"].strip(); typed = item.get("source") not in ("apple_speech", None)
        held, self.held = self.held, None
        if held and not intents.is_stop(text): text = (held[0] + " " + text).strip()
        if intents.is_stop(text) and not (actions.pending.kind and not self.busy()):
            self.interrupt(); actions.pending.clear(); return self.start(text, lambda c: "Stopped.")
        if early:                                           # part of this was already carried out while the user was talking
            left = early.left(text)
            if not left: return self.start(text, lambda c: early.result(c))
            if intents.parse(left): text = left
        cfg = load(); intent = intents.parse(text); p = actions.pending
        waiting = p.kind if time.monotonic() < p.until else None
        if waiting == "confirm" and self.over and intents.is_yes(text): return           # a yes over Jarvis's own voice could be its echo
        if waiting == "body" or (waiting == "confirm" and (intents.is_yes(text) or intents.is_no(text))):
            if waiting == "confirm" and hasattr(self.brain, "notes"): self.brain.notes.append(f"Asked to {p.data[0]}, the user said: {text}.")
            return self.start(text, lambda c: actions.answer_pending(text, cfg, c))
        if intent and intent["kind"] == "brain":
            p.clear(); return self.start(text, lambda c: (hud.Loud if intent["op"] == "status" else str)(self.set_brain(intent)))
        if intent and intent["kind"] == "quit": self.interrupt(); self.by_voice = True; self.quit.set(); return
        try: b = self.get_brain(cfg)
        except brain.BrainError as e: b = None; print(e, flush=True)
        agent = hasattr(b, "log")                           # an agent, which can judge what is meant for it
        working = self.busy() and (self.now or {}).get("brain") and agent and not waiting
        if working and b.calls and (typed or intents.steers(text)) and (not intent or re.match(r"(?:also|and|then|aur|phir|plus)\b", text, re.I)) and b.steer(text):
            hud.status("RUNNING", "Changing course", text, detail="listening"); return
        if intent and not (agent and intent["kind"] == "read"):
            p.clear(); self.now = None
            def built_in(c):
                if early: early.result(c)               # finish what was started while the user was talking
                try:
                    r = actions.run(intent, cfg, c, escalate=agent)
                    if agent and r: b.notes[:] = b.notes[-5:] + [f"The user said “{text[:120]}” and Jarvis did it directly: {r[:120]}"]           # so the brain knows what "it" and "that" are
                    return hud.Loud(r) if intent["kind"] in SPOKEN else r
                except actions.Unsure as e:             # not certain: let the brain work it out
                    if str(e): b.notes.append("The built-in command said: " + str(e))
                    b.ask(text, c); self.last_ask = time.monotonic(); return ""
            return self.start(text, built_in)
        words, named = len(text.split()), typed or intents.addressed(text)
        recent = time.monotonic() - max(self.last_ask, b.last if b else 0) < 25
        if not named and not waiting and words <= 2 and not (held and held[1]):
            self.held = (text, True, time.monotonic() + 1.3); return        # maybe the start of a longer sentence
        if self.busy() and not named:
            now = self.now or {}
            if now.get("brain") and b and b.calls == 0 and intents.steers(text): text = now["text"] + " " + text
            elif not intents.steers(text): return           # background talk never interrupts a task
        ambient = not (named or recent or waiting or intents.steers(text))
        if ambient and (cfg["brain_needs_name"] or not agent):
            if not self.busy(): hud.status("LISTENING", "Say “Jarvis …” to ask me anything", text)
            return
        if waiting and agent: b.notes.append(f"The user did not approve '{p.data[0]}'.")
        p.clear(); steer = ""
        if self.busy() and (self.now or {}).get("brain"): steer = f"You were working on: {self.now['text']}. Tool calls made so far: {b.calls if agent else 0}."
        said = []                                           # already spoken; kept so the orb can show it
        def think(c):
            if b is None: return "I don't have a brain connected yet, so I can only do built-in commands."
            if agent: b.before = early.result if early else None
            if early and agent: b.notes.append(f"While the user was still talking, Jarvis already did this part: {'; '.join(early.jobs)}. That app may only just be opening, so the screen above can be out of date. Do only the rest, and don't open it again.")
            r = b.ask(text, c, ambient=ambient, steer=steer) if agent else b.ask(text, c)
            if agent and not r: said.append(None); return ""
            said.append(r); self.last_ask = time.monotonic(); return ""
        self.start(text, think, said, quiet=ambient); self.now = {"text": text, "at": time.monotonic(), "brain": True}
    def hear(self, item):
        """Live words from the always-open microphone. Returns the item to act on, or None."""
        text, alt, kind, b = item["text"].strip(), str(item.get("alt") or ""), item.get("kind"), self.brain
        if item.get("playing") and not (intents.addressed(text) or intents.addressed(alt) or intents.is_stop(text) or actions.pending.kind): self.solo = ""; return None      # a video is playing and this microphone can't filter it out: only its name gets through
        if not self.solo: self.over = bool(hud.lately(.5))
        self.solo = "" if kind == "final" else text
        if hasattr(b, "glance") and not self.busy(): b.glance()
        said = hud.lately()
        if said and kind == "final" and actions.pending.kind == "confirm" and not hud.speaking() and ears.late_yes(text, alt): self.over = False; return {**item, "text": "yes", "partial": False}
        if said:
            text = ears.unecho(text, said); alt = ears.unecho(alt, said) if alt else ""
            if not text and (intents.addressed(alt) or intents.is_stop(alt)): text = alt          # either listener may catch the name or "stop"
            if not text: return None
        text = ears.repair(text, alt, list(intents.APPS.values()) + list(load()["contacts"]) + browser.known)
        if alt and kind != "words" and not intents.parse(text) and not actions.pending.kind and (intents.parse(alt) or {}).get("kind") in ears.PLAIN: text, alt = alt, text     # only the second listener understood a simple command
        if hasattr(b, "alt"): b.alt = alt
        aimed = intents.steers(text)
        if kind == "final": return {**item, "text": text, "partial": False}
        if hud.speaking() and (intents.is_stop(text) or intents.addressed(text) or (aimed and len(text.split()) >= 2)):        # talking over Jarvis: it goes quiet at once
            if hasattr(b, "active") and b.active: hud.silence()
            else: self.interrupt()
        if self.busy() and hasattr(b, "hold") and aimed: b.hold = time.monotonic() + 1.6              # next step waits until the user has finished
        if kind == "pause" and intents.is_stop(text) and self.busy(): self.interrupt(); return None      # the final words will confirm it aloud
        if actions.pending.kind or self.held or (self.busy() and not self.early): return None
        done, rest = ears.finished(text); whole = kind == "pause" and not done and intents.parse(text)
        if whole and whole["kind"] in ears.EAGER and whole.get("app") != "System Settings": done, rest = [text], ""
        if done and (self.early or not self.busy()):
            if not self.early: self.early = Early(load())
            self.early.add(done)
            return None
        return {**item, "text": text, "partial": True} if kind == "pause" and not self.early else None
    def preview(self, text):
        """You paused but may not have finished: let the brain start thinking, silently."""
        b = self.brain
        if self.busy() or self.held or actions.pending.kind or not hasattr(b, "think_ahead") or len(text.split()) < 3: return
        if (b.cfg["brain_needs_name"] and not intents.addressed(text)) or intents.parse(text) or intents.is_stop(text): return
        b.think_ahead(text)
    def start(self, text, job, said=(), quiet=False):
        self.interrupt(); self.now = None; c = self.cancel = threading.Event()
        def work():
            hud.bind(c, text); screen.heard = text
            try:
                if not quiet: hud.status("PROCESSING", text, text, detail="working")
                msg = job(c)
                if msg and (actions.pending.kind or hud.loud(msg, text, load().get("talk"))): hud.speak(msg, text, c)
                if said and said[-1] is None: hud.status("LISTENING", "Listening", ""); return
                shown = msg or (said[-1] if said else "")
                hud.status("NEEDS YOU" if actions.pending.kind else "DONE", shown or "Done", text, shown, 1, 1)
            except cua.Cancelled: pass
            except (whatsapp.Stop, brain.BrainError, RuntimeError) as e: self.fail(text, str(e), c)
            except Exception: traceback.print_exc(); self.fail(text, "Something went wrong. The details are in the log.", c)
        self.thread = threading.Thread(target=work, daemon=True); self.thread.start()
    def fail(self, text, msg, c):
        try: hud.speak(msg, text, c); hud.status("NEEDS YOU", msg, text, msg)
        except cua.Cancelled: pass
    def run(self):
        signal.signal(signal.SIGTERM, lambda *_: self.quit.set())
        cfg = load(); inbox = Inbox(); esc = hands.Escape(); overlay.pace = overlay.PACES.get(cfg["speed"], 1.0)
        write_atomic(HINTS, json.dumps(sorted(set(intents.APPS.values())) + browser.known + list(cfg["contacts"])))
        err = cua.ensure_cursor(); w, h = cua.screen_size()
        if err: hud.status("NEEDS YOU", "Cursor control isn't available: " + err)
        cua.fast.call("get_screen_size")
        cua.apps()
        try:
            b = self.get_brain(cfg)
            if b: threading.Thread(target=b.p.warm, daemon=True).start()
        except brain.BrainError as e: print(e, flush=True)
        if not err: self.start("", lambda c: "Jarvis is ready.")
        ping = time.monotonic()
        while not self.quit.wait(.02):
            try:
                items = inbox.read()
                stop = next((x for x in items if not x.get("partial") and x.get("kind") in (None, "final") and intents.is_stop(x["text"])), None)
                for x in ([stop] if stop else items): self.handle(x)
                if self.busy() and esc.poll(): self.interrupt(); actions.pending.clear(); self.start("", lambda c: "Stopped.")
                if not self.busy() and getattr(self.brain, "due", None):
                    note = self.brain.due.popleft(); self.start(note, lambda c: note)
                if self.held and time.monotonic() > self.held[2]: self.handle({"text": "", "source": "apple_speech"})
                if time.monotonic() - ping > 60:            # the driver ends an idle cursor after 5 minutes
                    ping = time.monotonic()
                    threading.Thread(target=self.keep_cursor, daemon=True).start()
            except Exception: traceback.print_exc()
        self.interrupt(); hud.bind(None); hud.status("IDLE", "Jarvis is off"); cua.cli("end_session", session="Jarvis"); cua.fast.close(); overlay.close()
        if self.brain: self.brain.p.close()
    def keep_cursor(self):
        """The driver ends an idle session after 5 minutes; the overlay restarts itself if it ever dies."""
        if cua.refused(cua.cli("get_agent_cursor_state", session="Jarvis")): cua.ensure_cursor()
        overlay.send(op="show")
        if hasattr(self.brain, "idle") and not self.busy(): self.brain.idle()
        if hasattr(getattr(self.brain, "p", None), "recheck"): self.brain.p.recheck()
