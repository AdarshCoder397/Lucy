"""Watches the inbox every 20 ms and feeds one cancellable worker."""
from __future__ import annotations
import json, os, re, signal, subprocess, threading, time, traceback
from . import actions, brain, brains, browser, critical, cua, ears, hands, hud, intents, jobs, learn, mission, overlay, planner, record, screen, whatsapp
from .config import BASE, INBOX, HINTS, load, save, save_llm, write_atomic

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

GRAVE = re.compile(r"send\b|type\b|click .*\b(?:send|pay|buy|purchase|order|transfer|delete)|press return", re.I)          # only a clear, separate yes will do
ASIDE = {"time", "date", "battery", "volume", "media", "set"}          # answered on the side while a task goes on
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

HERE = re.compile(r"\b(?:from|in|with|using|on) (?:this|the current|the same) (?:chrome |brave |linked ?in )*(?:profile|account|window|browser|one)\b|\bfrom here\b|\bisi (?:profile|account)\b", re.I)
BLAME = re.compile(r"\b(?:mistakes?|why did you|you didn'?t|you did not|i (?:already )?told you|i said|not what i|i didn'?t ask|what are you (?:doing|opening))\b", re.I)

class Lucy:
    def __init__(self): self.cancel, self.thread, self.brain, self.sig, self.last_ask, self.quit = None, None, None, None, 0, threading.Event(); self.signing = None; self.by_voice = False; self.held = self.now = None; self.later, self.later_at, self.next = [], 0, ""; self.early, self.solo, self.over = None, "", False; self.repeat = None; self.latest = ("", 0.0); self.moved, self.moving = (-1e9, ""), ""; self.spot, self.refused, self.doubt, self.mine, self.words = (-1e9, None), ("", -1e9), None, "", ""
    def get_brain(self, cfg):
        name = cfg["llm"]["provider"]; same = isinstance(getattr(self.brain, "p", None), brains.Brains) and name in brains.MAKE
        sig = json.dumps({k: v for k, v in cfg["llm"].items() if k not in ("provider", "auto_switch", "planner") or name not in brains.MAKE}, sort_keys=True)
        if same and sig == self.sig: self.brain.p.prefer(name, cfg["llm"]["auto_switch"])      # same conversation, another brain
        if self.brain is None or sig != self.sig:           # a config edit applies on the next question
            b = brain.make_brain(cfg)
            if b is None: return None
            if self.brain: self.brain.p.close()
            self.brain, self.sig = b, sig
        self.brain.cfg = cfg; self.brain.repeat = self.keep_doing; self.brain.connect = self.connect; self.brain.for_each = self.for_each; self.brain.after_job, self.brain.at_work = self.keep, self.at_work; critical.free = cfg.get("free", True)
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
        """Picking Claude while signed out opens Claude's own sign-in page. The user signs in there; Lucy only notices when it is done, then switches."""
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
    def keep_doing(self, label, tick, every):
        self.stop_repeat(); talk = lambda: bool(actions.pending.kind or self.held or self.busy() or hud.speaking() or time.monotonic() < getattr(self.brain, "hold", 0))
        self.repeat = mission.Repeat(label, tick, every, talk, lambda: cua.front_app().get("name", ""), lambda why: getattr(self.brain, "due", []).append(why))
    def stop_repeat(self):
        r, self.repeat = self.repeat, None
        if r: r.stop()
        return bool(r and r.thread.is_alive())
    def reels(self, every):
        """Next reel or short, again and again."""
        name = next((c["text"] for n in mission.NEXT for c in screen.controls() if screen.norm(c["text"]) == screen.norm(n)), None)
        if not name: raise actions.Unsure("no reel or short is open. Open Instagram reels (https://www.instagram.com/reels/) or YouTube shorts, whichever fits, then use keep_doing with the control for the next one.")
        def tick(c):
            hit = next((x for x in screen.controls() if x["text"] == name), None); return bool(hit) and actions.click_at(hit, "left", 1, c).startswith("Clicked")
        self.keep_doing("Next reel", tick, max(1, every) if every else mission.REEL_SECONDS); return "Okay, going through them until you say stop."
    def talking(self): return bool(actions.pending.kind or self.held or self.busy() or hud.speaking() or time.monotonic() < getattr(self.brain, "hold", 0))
    def or_brain(self, text, c, job):
        """Do a job; if Lucy can't by itself, the brain takes over instead of giving up."""
        try: return job()
        except actions.Unsure as e:
            b = self.get_brain(load())
            if b is None or not hasattr(b, "notes"): return hud.Loud(str(e)[:160])
            b.notes.append(str(e)); b.ask(text, c); self.last_ask = time.monotonic(); return ""
    def no(self, why):
        """Refuse something, but never the same way twice: the second time, the brain has to look for itself and find another way."""
        old, at = self.refused; self.refused = (ears.norm(why), time.monotonic())
        if old == ears.norm(why) and time.monotonic() - at < 600: raise actions.Unsure(f"Lucy's own check already told the user “{why}”, and they asked again, so the check may be wrong. Don't repeat it. Call look, see what is really on the screen, and get the job done another way; if something truly blocks it, say exactly what you see.")
        return hud.Loud(why)
    def finished(self, why, args):
        """A job has ended. If LinkedIn is somebody else's here, sort that out without asking: go to the right profile, or do that person's rows."""
        j = self.repeat; w = getattr(j, "wrong", None); due = getattr(self.brain, "due", [])
        if j is not None and not w and self.later and time.monotonic() - self.later_at < 7200: threading.Thread(target=self.go_on, args=(j, why), name="go on", daemon=True).start()
        if w: threading.Thread(target=self.sort_out, args=(j, w, args), name="sort out", daemon=True).start(); return
        if isinstance(j, jobs.Job): self.spot = (-1e9, None)     # that starting row is used up
        if isinstance(j, jobs.Job) and sum(j.count.values()) and isinstance(j.each, jobs.Connect) and j.each.account and j.where: jobs.store(places={**(jobs.stored().get("places") or {}), j.each.account: j.where})
        due.append(hud.Loud(why))
    def at_work(self): r = self.repeat; return bool(r and r.alive() and isinstance(r, jobs.Job))
    def keep(self, task):
        """Remember what to do when the running job is finished."""
        task = " ".join(str(task).split())[:400]
        if time.monotonic() - self.later_at > 7200: self.later = []          # never something from long ago
        if task and task not in self.later: self.later.append(task)
        self.later_at = time.monotonic()
        return hud.Loud("Okay, I'll do that once I'm finished.")
    def go_on(self, j, why):
        """The job is over: do what the user asked for afterwards, as if they had said it now."""
        if why.startswith("I stopped"):
            left, self.later = self.later, []; self.recall("(the job ended early)", f"Not done yet, because the job stopped early: {'; '.join(left)}"); getattr(self.brain, "due", []).append(hud.Loud("So I haven't done the next step you asked for. Tell me if you want it anyway.")); return
        still = 0
        while still < 5:                                          # after the report, and never over something the user is saying or being asked
            if self.quit.wait(.1) or self.repeat is not j: return
            still = 0 if self.busy() or self.talking() or getattr(self.brain, "due", None) or actions.pending.kind and time.monotonic() < actions.pending.until else still + 1
        if self.later:
            task = self.later.pop(0)
            if hasattr(self.brain, "notes"): self.brain.notes.append(f"The sheet job is over ({why}). The user asked earlier for this next step, so do it now, and keep any message true to that result.")
            self.next = task
    def recall(self, said, did):
        """Things done without the brain belong to the conversation too."""
        if hasattr(self.brain, "log"): self.brain.log.append(f"User: {said}\nYou: {did}")
    def sort_out(self, j, w, args):
        who, me, other = w; count, _, today, start, chosen, tries = args; want = (jobs.stored().get("places") or {}).get(who); here = j.where or ["", ""]
        for _ in range(100):                                      # the user may be saying something; that goes first
            if not self.talking(): break
            time.sleep(.1)
        if self.repeat is not j: return                           # stopped, or something else has begun
        if not tries and other and not chosen: return self.start("", lambda c: self.connect(c, count, other, today, tries=1))
        if not tries and want and not (want[0] == here[0] and self.like(here[1], want[1])):
            def go(c):
                ok, _, b = browser.switch_profile(want[1], want[0], c)
                if not ok: return self.tell(who, me, args)
                self.moved = (time.monotonic(), want[1]); s = jobs.Sheet(j.sheet.url, j.sheet.title, b); s.show(c); jobs.store(sheet={"url": s.url, "title": s.title, "app": b}); return self.connect(c, count, who, today, start, tries=1)
            return self.start("", go)
        self.start("", lambda c: self.tell(who, me, args))
    def tell(self, who, me, args):
        """Nothing Lucy can do alone: say what is needed, once. If the user asks for it again anyway, that settles it."""
        self.doubt = (time.monotonic() + 1800, who, me, args); return hud.Loud(f"This LinkedIn is {me}'s, not {who}'s, so I sent nothing. Open {who}'s profile, or tell me to continue here.")
    @staticmethod
    def like(a, b): return bool(a and b) and (a == b or b.startswith(a + " (") or a.startswith(b + " ("))
    def owner(self, app):
        """The account whose requests were sent from the profile in front before, or ''."""
        a, name = self.place(app); return next((k for k, v in (jobs.stored().get("places") or {}).items() if v[0] == a and self.like(name, v[1])), "")
    def place(self, app):
        """(browser, profile) of its front window."""
        try: pid, wid, _ = cua.window(app); return [app, browser.showing(pid, wid)[0] if wid else ""]
        except Exception: return [app, ""]
    def home(self, sheet, who, c):
        """If this window is known to be another account's, go to the one where this account's requests were sent before."""
        ps = jobs.stored().get("places") or {}; want = ps.get(who)
        if not want or time.monotonic() - self.moved[0] < 900: return sheet
        same = lambda a, b: a[0] == b[0] and bool(a[1]) and (a[1] == b[1] or b[1].startswith(a[1] + " (")); here = self.place(sheet.app)
        if same(here, want) or not any(same(here, v) for k, v in ps.items() if k != who): return sheet
        ok, _, b = browser.switch_profile(want[1], want[0], c)
        if not ok: return sheet
        self.moved = (time.monotonic(), want[1]); s = jobs.Sheet(sheet.url, sheet.title, b); s.show(c); return s
    def go_row(self, c, row):
        """Select a row of the open sheet, and remember it: "start sending" then means from there."""
        p = jobs.page(browser.default_browser())
        if not jobs.SHEET.search(p["url"]): raise actions.Unsure()
        s = jobs.Sheet.find(c); s.go(f"A{row}", c); self.spot = (time.monotonic(), row); return f"Row {row}."
    def run_job(self, sheet, rows, tick, each, label, args=()):
        """Hand a list of rows to a worker that needs no brain. 'Stop' ends it; anything else only makes it wait."""
        self.stop_repeat(); jobs.store(sheet={"url": sheet.url, "title": sheet.title, "app": sheet.app}); print(f"job: {label}, {len(rows)} rows from row {rows[0]['row']}", flush=True)
        self.repeat = jobs.Job(sheet, rows, tick, each, label, self.talking, lambda why: self.finished(why, args)); self.repeat.where = self.place(sheet.app)
    def move(self, c, i):
        """Open the sheet in use in another Chrome profile and, if asked, carry on with the requests from there."""
        hud.status("RUNNING", "Finding the sheet", detail="sheet"); s = jobs.Sheet.find(c)
        if not s: raise actions.Unsure("no sheet is open to take along; find it first.")
        ok, msg, b = browser.switch_profile("", i.get("browser") or s.app, c, said=re.sub(r"\bfrom (?:the |my )?[\w ]{2,30}? (?=to\b)", "", i["text"], flags=re.I))
        if not ok: raise actions.Unsure(msg)
        name = msg[len("Switched to "):].rstrip("."); self.moved = (time.monotonic(), name)
        if not jobs.SHEET.search(jobs.page(b)["url"] or "") or s.id not in jobs.page(b)["url"]:
            e = browser.open_url(s.url, b, c)
            if e: return hud.Loud(e)
        got, p = jobs.until(lambda q: s.id in q["url"] and len(q["controls"]) > 8 or "accounts.google.com" in q["url"], b, c, 15); why = jobs.access(b, c) if got else jobs.locked(p)
        if why: return self.no(why)
        if not got: return hud.Loud(f"I'm in {name}, but the sheet didn't load.")
        jobs.store(sheet={"url": s.url, "title": s.title, "app": b})
        return self.connect(c, None, i["account"], False, i["row"], name) if i["again"] else f"The sheet is open in {name}."
    def connect(self, c, count=None, account="", today=False, start=None, hint=None, tries=0, trust=False):
        """LinkedIn requests for the rows that are due in the sheet."""
        if self.at_work():
            r = self.repeat; who_ = getattr(r.each, "account", ""); rows_ = [x["row"] for x in r.rows]
            other = account and who_ and not screen.score(account, who_) >= .7 and not jobs.spelt_like(account, who_)
            if intents.diverts(self.words) and (other or start and start not in rows_): self.stop_repeat()
            elif other or start and start > max(rows_): return self.keep(f"send {count or ''} connection requests".replace("  ", " ") + (f" from the {account} account" if account else "") + (f" from row {start}" if start else ""))
            else: return hud.Loud(f"Okay, {r.only(count)}.") if count and count < len(r.rows) else f"Already on it: {r.progress()}."
        chosen = bool(account or start); trust = trust or bool(chosen and not tries and HERE.search(self.words))          # "send row 692's from this profile": the user has decided
        if start: self.spot = (time.monotonic(), start)
        near = not start and time.monotonic() - self.spot[0] < 1500
        if near: start = self.spot[1]                         # the row the user sent it to a moment ago
        hud.status("RUNNING", "Reading the sheet", detail="sheet"); sheet = jobs.Sheet.find(c)
        if not sheet: raise actions.Unsure("no Google Sheet with the leads is open. Open it, then call connection_requests.")
        try:
            sheet.show(c); why = jobs.access(sheet.app, c)
            if why: return self.no(why)
            if not account and not start:                         # whose turn it is follows from the profile in front
                account = self.owner(sheet.app)
                if not account and hint is None and time.monotonic() - self.moved[0] < 1800: hint = self.moved[1]
            rows, who, tick = jobs.requests(sheet, count, account, today, c, start=start, hint=hint)
            if near and not rows: start = None; rows, who, tick = jobs.requests(sheet, count, account, today, c, hint=hint)
            if rows and who: sheet = self.home(sheet, who, c)
        except (jobs.Halt, jobs.Skip) as e: return self.no(str(e))
        if who: jobs.store(account=who)
        if not rows: return hud.Loud("There are no more requests due today" + (f" for {who}." if who else "."))
        d, self.doubt = self.doubt, None
        if d and d[1] == who and time.monotonic() < d[0]: jobs.learn_name(who, d[2]); trust = True          # told once, and asked for again: do it
        self.run_job(sheet, rows, tick, jobs.Connect(sheet, who, trust), "connection requests", (count, who, today, start, chosen or near, tries)); self.refused = ("", -1e9)
        return f"Sending {len(rows)} request{'s' * (len(rows) > 1)}" + (f" from {who}" if who else "") + (f", starting at row {rows[0]['row']}." if start else ".")
    def for_each(self, c, plan, step):
        """The same steps for every matching row of the open sheet."""
        sheet = jobs.Sheet.find(c)
        if not sheet: raise actions.Unsure("no Google Sheet is open. Open it first.")
        head, rows, tick = jobs.matching(sheet, plan.get("where") or {}, plan.get("tick") or "", plan.get("limit"), c)
        if not rows: return "There are no rows left to do."
        self.run_job(sheet, rows, tick, jobs.Each(sheet, head, plan["steps"], step), str(plan.get("what") or "rows")[:40]); return f"On it: {len(rows)} rows."
    def names(self):
        """The user's own profile names, for the ear and the brain."""
        try: browser.learn_names()
        except Exception as e: print("profiles:", type(e).__name__, flush=True)
        write_atomic(HINTS, json.dumps(sorted(set(intents.APPS.values())) + browser.known + list(load()["contacts"])))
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
        self.words = text or self.words
        if intents.is_stop(text) and not (actions.pending.kind and not self.busy()):
            left, self.later, self.next = self.later, [], ""
            self.stop_repeat(); self.interrupt(); actions.pending.clear(); return self.start(text, lambda c: hud.Loud("Stopped. I won't do the next step either.") if left else "Stopped.")
        if early:                                           # part of this was already carried out while the user was talking
            left = early.left(text)
            if not left: return self.start(text, lambda c: early.result(c))
            if intents.parse(left): text = left
        parts = intents.afterwards(text) if not actions.pending.kind else None          # "once you're done, open WhatsApp and …"
        if parts and not parts[0]:
            if self.at_work():
                def keep(c): r = self.keep(parts[1]); self.recall(text, f"{r} [waiting for the job to end: {parts[1]}]"); return r
                return self.start(text, keep)
            if not self.busy() and self.repeat and isinstance(self.repeat, jobs.Job): text = parts[1]          # it is over already: now, then
        elif parts and (intents.parse(parts[0]) or {}).get("kind") in ("connect", "move"):
            text = parts[0]; self.later, self.later_at = [parts[1]], time.monotonic(); self.recall(item["text"], f"Started the requests. Waiting for them to end: {parts[1]}")
        same = intents.same_again(text)
        if same and time.monotonic() - self.moved[0] < 600:   # "then do the same": the job, in the profile just opened
            if self.moving and self.busy(): text = self.moving + " " + text
            else: return self.start(text, lambda c: self.or_brain(text, c, lambda: self.connect(c, None, "", False, same["row"], self.moved[1])))
        elif same and self.moving and self.busy(): text = self.moving + " " + text
        self.moving = ""
        if self.doubt and not actions.pending.kind:           # "It's her account": remember that, and go on
            until, who, me, args = self.doubt; said = intents.agrees(text) if time.monotonic() < until else None
            if said or time.monotonic() >= until: self.doubt = None
            if said == "yes":
                jobs.learn_name(who, me); self.moved = (time.monotonic(), self.moved[1]); return self.start(text, lambda c: self.or_brain(text, c, lambda: self.connect(c, args[0], who, args[2], args[3], tries=1, trust=True)))
            if said == "no": return self.start(text, lambda c: "Okay.")
        cfg = load(); intent = intents.parse(text); p = actions.pending; alt = str(item.get("alt") or "")
        if intent and intent["kind"] in ("connect", "move") and not intent.get("row") and intents.names_row(text):
            if not held and not typed and intents.UNHEARD.search(intents._plain(text)): self.held = (text, True, time.monotonic() + 3.5); return          # "… from row number": the number is coming
            row = intents._row(intents._plain(alt).lower())[0]           # the other listener may have caught it
            if row and row > 9: intent = {**intent, "row": row}
        if cfg.get("learn", True):
            slip = record.log.react(text, bool(planner.complaint(text) or BLAME.search(text)))
            if slip: learn.memory.trouble(slip["said"], slip["app"], f"Lucy answered: {slip['result']}. The user then said: {slip.get('then', '')}")
        waiting = p.kind if time.monotonic() < p.until else None
        if waiting == "confirm" and self.over and intents.is_yes(text) and (GRAVE.match(p.data[0]) or set(ears.norm(w) for w in text.split()) <= set(ears.norm(w) for w in hud._said["text"].split())): return           # its own question had these words, so this may be its echo
        if waiting == "confirm":
            said_ = intents.answer(text, p.data[0], "" if GRAVE.match(p.data[0]) else str(item.get("alt") or ""))
            if said_ == "echo" and not typed: return          # only its own question, heard back
            if said_ and said_ != "echo" and said_ != intents._plain(text).lower(): text = said_; intent = intents.parse(text)
        if waiting != "body" and intent and intent["kind"] in ("free", "connect", "sheet", "move", "row"):
            p.clear(); self.now = None
            def quick(c):
                if intent["kind"] == "free":
                    save({"free": intent["on"]}); critical.free = intent["on"]
                    return hud.Loud("Got it. I'll only check with you before messages, payments and deleting things." if intent["on"] else "Okay, I'll ask first.")
                try:
                    if intent["kind"] == "connect": return self.connect(c, intent["count"], intent["account"], intent["today"], intent.get("row"))
                    if intent["kind"] == "move": return self.move(c, intent)
                    if intent["kind"] == "row": return self.go_row(c, intent["row"])
                    s = jobs.Sheet.find(c)
                    if not s: raise actions.Unsure("no sheet is known yet; look for it in the browser's tabs.")
                    return "Here's the sheet."
                except (jobs.Halt, jobs.Skip) as e: return hud.Loud(str(e))
                except actions.Unsure as e:
                    if b_ is None or not hasattr(b_, "notes"): return "Open the sheet first."
                    if str(e): b_.notes.append(str(e))
                    b_.ask(text, c); self.last_ask = time.monotonic(); return ""
            try: b_ = self.get_brain(cfg)
            except brain.BrainError: b_ = None
            def told(c): r = quick(c); r and self.recall(text, str(r)); return r
            self.start(text, told); self.moving = text if intent["kind"] == "move" else ""; return
        plan = jobs.remembered(text) if not waiting else None          # a sheet job the brain worked out before
        if plan and hasattr(self.brain, "job_step"):
            def redo(c):
                try: return self.for_each(c, plan, self.brain.job_step(text))
                except (jobs.Halt, jobs.Skip, actions.Unsure) as e: self.brain.notes.append(str(e)); self.brain.ask(text, c); return ""
            p.clear(); self.now = None; return self.start(text, redo)
        more = intents.yes_and(text) if waiting == "confirm" and not GRAVE.match(p.data[0]) else ""
        if more:                                             # "yes, share it to Arjun": the yes counts, and the rest is the next job
            def both(c):
                r = actions.answer_pending("yes", cfg, c)
                if actions.pending.kind: return r
                b = self.get_brain(cfg)
                if hasattr(b, "notes"): b.notes.append(f"The user approved the last step ({r or 'done'}) and went on:")
                if b is None: return r
                b.ask(more, c); self.last_ask = time.monotonic(); return ""
            return self.start(text, both)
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
        if working and intent and intent["kind"] in ASIDE and not intents.diverts(text):      # a quick question doesn't end the job
            def aside():
                hud.bind(None)
                try:
                    r = actions.run(intent, cfg, None)
                    if r and intent["kind"] in SPOKEN: hud.speak(r, text)
                except Exception: traceback.print_exc()
            threading.Thread(target=aside, daemon=True).start(); return
        if intent and intent["kind"] == "repeat":
            p.clear(); self.now = None
            def again(c):
                try: return self.reels(intent["every"])
                except actions.Unsure as e:
                    if not agent: return "Open a reel first."
                    b.notes.append(str(e)); b.ask(text, c); self.last_ask = time.monotonic(); return ""
            return self.start(text, again)
        if intent and not (agent and intent["kind"] == "read"):
            p.clear(); self.now = None
            def built_in(c):
                if early: early.result(c)               # finish what was started while the user was talking
                try:
                    r = actions.run(intent, cfg, c, escalate=agent)
                    if agent and r: b.notes[:] = b.notes[-5:] + [f"The user said “{text[:120]}” and Lucy did it directly: {r[:120]}"]           # so the brain knows what "it" and "that" are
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
            if not self.busy(): hud.status("LISTENING", "Say “Lucy …” to ask me anything", text)
            return
        if waiting and agent: b.notes.append(f"Asked whether to {p.data[0]} (for the job: {str(getattr(b, 'wish', ''))[:300]}), the user gave no clear yes but said this.")
        p.clear(); steer = ""
        if self.busy() and (self.now or {}).get("brain"): steer = f"You were working on: {self.now['text']}. Tool calls made so far: {b.calls if agent else 0}."
        said = []                                           # already spoken; kept so the orb can show it
        def think(c):
            if b is None: return "I don't have a brain connected yet, so I can only do built-in commands."
            if agent: b.before = early.result if early else None
            if early and agent: b.notes.append(f"While the user was still talking, Lucy already did this part: {'; '.join(early.jobs)}. That app may only just be opening, so the screen above can be out of date. Do only the rest, and don't open it again.")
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
        if hud.lately(): self.mine = hud.lately()                 # Lucy was speaking during this sentence, even if it ends only later
        said = self.mine
        if kind == "final": self.mine = ""
        if kind == "final" and actions.pending.kind == "confirm" and said and not intents.is_yes(text):          # its own question and the answer, heard as one sentence
            q = actions.pending.data[0]; got = intents.answer(text, q, "" if GRAVE.match(q) else alt)
            if got in ("yes", "no"): self.over = False; return {**item, "text": got, "partial": False}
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
        if hud.speaking() and (intents.is_stop(text) or intents.addressed(text) or (aimed and len(text.split()) >= 2)):        # talking over Lucy: it goes quiet at once
            if hasattr(b, "active") and b.active: hud.silence()
            else: self.interrupt()
        if self.busy() and hasattr(b, "hold") and aimed: b.hold = time.monotonic() + 1.6              # next step waits until the user has finished
        if kind == "pause" and intents.is_stop(text) and (self.repeat or self.busy()): self.stop_repeat(); self.interrupt(); return None      # the final words will confirm it aloud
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
        self.interrupt(); self.now = None; c = self.cancel = threading.Event(); began = time.monotonic(); calls = getattr(self.brain, "started", None)
        def note(shown, ok, app=""):
            if text and not isinstance(shown, hud.Quiet) and load().get("learn", True): record.log.add(text, app, "brain" if getattr(self.brain, "started", None) != calls else "built-in", shown, ok, time.monotonic() - began)
        def work():
            hud.bind(c, text); screen.heard = text
            try:
                if not quiet: hud.status("PROCESSING", text, text, detail="working")
                msg = job(c)
                if msg and (actions.pending.kind or hud.loud(msg, text, load().get("talk"))): hud.speak(msg, text, c)
                if said and said[-1] is None: hud.status("LISTENING", "Listening", ""); return
                shown = msg or (said[-1] if said else "") or (getattr(self.brain, "last_words", "") if getattr(self.brain, "started", None) != calls else "")
                if msg != text: note(shown or "Done", not hud.trouble(str(shown)), cua.front_app().get("name", ""))
                if text: print(time.strftime("%H:%M:%S"), text[:100], "->", str(shown or "done")[:140], flush=True)
                hud.status("NEEDS YOU" if actions.pending.kind else "DONE", shown or "Done", text, shown, 1, 1)
            except cua.Cancelled: pass
            except (whatsapp.Stop, brain.BrainError, RuntimeError) as e: note(str(e), False); self.fail(text, str(e), c)
            except Exception: traceback.print_exc(); note("Something went wrong.", False); self.fail(text, "Something went wrong. The details are in the log.", c)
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
        cua.apps(); threading.Thread(target=self.names, daemon=True).start()
        try:
            b = self.get_brain(cfg)
            if b: threading.Thread(target=b.p.warm, daemon=True).start()
        except brain.BrainError as e: print(e, flush=True)
        if not err: self.start("", lambda c: "Lucy is ready.")
        ping = time.monotonic()
        while not self.quit.wait(.02):
            try:
                items = inbox.read()
                stop = next((x for x in items if not x.get("partial") and x.get("kind") in (None, "final") and intents.is_stop(x["text"])), None)
                for x in ([stop] if stop else items): self.handle(x)
                if (self.busy() or self.repeat and self.repeat.alive()) and esc.poll(): self.stop_repeat(); self.interrupt(); actions.pending.clear(); self.start("", lambda c: "Stopped.")
                if not self.busy() and getattr(self.brain, "due", None):
                    note = self.brain.due.popleft(); self.start(note, lambda c: note)
                if self.next and not self.busy(): text, self.next = self.next, ""; self.handle({"text": text, "source": "typed"})
                if self.held and time.monotonic() > self.held[2]: self.handle({"text": "", "source": "apple_speech"})
                if time.monotonic() - ping > 60:            # the driver ends an idle cursor after 5 minutes
                    ping = time.monotonic()
                    threading.Thread(target=self.keep_cursor, daemon=True).start()
            except Exception: traceback.print_exc()
        self.stop_repeat(); self.interrupt(); hud.bind(None); hud.status("IDLE", "Lucy is off"); cua.cli("end_session", session="Lucy"); cua.fast.close(); overlay.close()
        if self.brain: self.brain.p.close()
    def keep_cursor(self):
        """The driver ends an idle session after 5 minutes; the overlay restarts itself if it ever dies."""
        if cua.refused(cua.cli("get_agent_cursor_state", session="Lucy")): cua.ensure_cursor()
        overlay.send(op="show")
        if hasattr(self.brain, "idle") and not self.busy(): self.brain.idle()
        if hasattr(getattr(self.brain, "p", None), "recheck"): self.brain.p.recheck()
