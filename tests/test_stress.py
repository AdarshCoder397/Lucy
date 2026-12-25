"""Stress tests: the evening the sheet job got stuck in Brave, replayed, and hundreds of jobs in a browser that keeps misbehaving. All pages and names are made up."""
import random, threading, time, unittest
from unittest import mock
import test_engine as T
import test_jobs as J
import test_profiles as P
from jarvis import actions, browser, cua, daemon, hud, intents, jobs, record

c = lambda role, text: {"role": role, "text": text, "cx": 1, "cy": 1, "x": 1, "y": 1, "w": 9, "h": 9, "url": ""}
TOOLBAR = [c("Button", "Undo (⌘Z)"), c("Button", "Redo (⌘Y)"), c("CheckBox", "Bold (⌘B)"), c("Button", "Insert chart"), c("Button", "Increase decimal places"), c("PopUpButton", "Borders")]
SIGNIN = [c("Link", "Sign in"), c("StaticText", "Sign in")]
page = lambda *cs, url=J.URL: {"title": "Leads - Google Sheets", "url": url, "controls": [x for l in cs for x in l]}

class Sheets(unittest.TestCase):
    def test_a_sign_in_link_does_not_lock_an_editable_sheet(self): self.assertEqual(jobs.locked(page(SIGNIN, TOOLBAR)), ""); self.assertEqual(jobs.locked(page(SIGNIN)), "")
    def test_what_really_locks_it(self):
        self.assertIn("view-only", jobs.locked(page(SIGNIN, [c("Button", "View only")]))); self.assertIn("view-only", jobs.locked(page([c("Button", "Request edit access")]))); self.assertIn("isn't signed in", jobs.locked(page(url="https://accounts.google.com/v3/signin")))
        self.assertEqual(jobs.locked(page(TOOLBAR, [c("Cell", "View only")])), "")

class Phrases(unittest.TestCase):
    def test_what_was_really_said(self):
        k = lambda t: intents.parse(t) or {}
        for t, n in (("now I want you to go on the road number 542", 542), ("go to The Road number 632 bitch", 632), ("go on the road number 572", 572), ("go to row 6 3 2", 632), ("Jarvis jump to the row number 12 please", 12)): self.assertEqual(k(t), {"kind": "row", "row": n}, t)
        for t, n in (("Okay now what I want you to do is go to go to the road number 632 and start sending out connection request one by one and just continue doing what I've told you before", 632),
                     ("this is an editable sheet so just start start sending out connections and start checking the boxes just start working bitch", None),
                     ("Jarvis start sending out connections from the road number 572", 572), ("send out 20 connections from the Ravi account", None)): i = k(t); self.assertEqual((i.get("kind"), i.get("row")), ("connect", n), t)
        self.assertEqual(k("send out 20 connections from the Ravi account")["account"], "ravi"); self.assertEqual(k("open the sheet in the personal brave profile and do the same from row 632")["browser"], "Brave Browser")
        for t in ("go to row 5 and delete it", "you dialled the wrong number 602", "go to the road", "copy the sheet and close this chrome profile and then open a brave profile named as personal and start sending out connections from Road number 632"): self.assertNotIn(k(t).get("kind"), ("row", "move"), t)
    def test_which_account(self):
        for t, a in (("you made a mistake it's the Rohan account, do the LinkedIn invites for that one", "rohan"), ("send the connection requests on Asha's account", "asha"), ("it's the wrong account, send the connection requests again", ""), ("send the connection requests, it's her account", "")): self.assertEqual(intents.connecting(t)["account"], a, t)
    def test_her_account(self):
        for t in ("continue doing that it's her account only", "it's the same person", "yes", "yeah that's her", "carry on", "this is the right account"): self.assertEqual(intents.agrees(t), "yes", t)
        for t in ("no", "that's not her account", "it's the wrong account"): self.assertEqual(intents.agrees(t), "no", t)
        for t in ("open Notes", "what time is it", "should I carry on with this one", "it's not loading"): self.assertIsNone(intents.agrees(t), t)

class Stage(T.Base): world, go = J.Jobs.world, J.Jobs.go
class Evening(Stage):
    """Said to the engine itself, with a pretend brain that records what it is asked."""
    def setUp(self):
        super().setUp(); self.said = []; b = self.b = mock.Mock(spec=["due", "hold", "notes", "ask", "last", "calls", "log", "started"]); b.due, b.hold, b.notes, b.last, b.calls, b.log, b.started = [], 0, [], 0, 0, [], 0; b.ask.side_effect = lambda t, c, **k: "ok"
        self.j = daemon.Jarvis(); self.j.get_brain = lambda cfg: b; self.j.brain = b; p = mock.patch.object(jobs, "due", lambda *a: True); p.start(); self.addCleanup(p.stop); record.log.forget(); browser.last = ""
    def say(self, t):
        T.spoken.clear(); self.j.latest = ("", 0.0); self.j.handle({"text": t, "source": "apple_speech"}); self.j.thread.join(9)
        if self.j.repeat: self.j.repeat.thread.join(20)
        return list(T.spoken)
    def test_brave_signed_out_but_editable(self):
        w = self.world([J.row("Lena Fischer"), J.row("Omar Haddad")]); real = w.page
        with mock.patch.object(jobs, "page", lambda app: (lambda p: {**p, "controls": p["controls"] + (SIGNIN + TOOLBAR if p["url"] == J.URL else [])})(real(app))): self.say("this is an editable sheet so just start sending out connections and start checking the boxes")
        self.assertEqual(w.ticked(), ["Lena Fischer", "Omar Haddad"])
    def test_never_the_same_refusal_twice(self):
        w = self.world([J.row("Lena Fischer")]); real = w.page
        with mock.patch.object(jobs, "page", lambda app: (lambda p: {**p, "controls": p["controls"] + SIGNIN + [c("Button", "View only")]})(real(app))):
            a = self.say("send all the connection requests"); self.assertIn("view-only", a[0]); self.assertFalse(self.b.ask.called)
            for _ in range(5): self.assertEqual(self.say("send all the connection requests"), [])
        self.assertEqual(self.b.ask.call_count, 5); self.assertIn("Don't repeat it", self.b.notes[-1]); self.assertEqual(w.sent, [])
    def test_starts_at_the_row_it_was_sent_to(self):
        w = self.world([J.row("Lena Fischer"), J.row("Omar Haddad"), J.row("Nina Costa", who="Ravi"), J.row("Ada Lane", who="Ravi")]); w.me = "Ravi Kumar"
        self.say("go on the road number 4"); self.assertEqual(w.cell, "A4"); self.say("okay now start sending out connection requests one by one"); self.assertEqual(w.ticked(), ["Nina Costa", "Ada Lane"])
    def test_another_name_is_asked_about_once(self):
        w = self.world([J.row("Lena Fischer"), J.row("Omar Haddad")]); w.me = "Ravi Kumar"; self.say("send all the connection requests from the Asha account"); self.assertEqual(w.sent, []); self.assertIn("Should I carry on", self.b.due[-1])
        self.say("continue doing that it's her account only"); self.assertEqual(w.ticked(), ["Lena Fischer", "Omar Haddad"]); self.assertEqual(jobs.stored()["accounts"], {"Asha": "Ravi Kumar"})
        for r in w.t[1:]: r[6] = "FALSE"
        w.sent.clear(); self.b.due.clear(); self.say("send all the connection requests from the Asha account"); self.assertEqual(self.b.due, ["Finished. 2 done."])
    def test_a_finished_job_does_not_block_the_next_request(self):
        w = self.world([J.row("Lena Fischer"), J.row("Omar Haddad")]); self.say("send 1 connection requests from the Asha account"); jobs.gate(None)
        self.say("go to the row number 3"); self.assertEqual(w.cell, "A3"); self.say("send all the connection requests"); self.assertEqual(w.ticked(), ["Lena Fischer", "Omar Haddad"])
    def test_a_question_during_a_job_is_answered_and_the_job_goes_on(self):
        w = self.world([J.row(f"P{i} Lee{i}") for i in range(8)]); self.j.handle({"text": "send all the connection requests", "source": "apple_speech"}); self.j.thread.join(5)
        while not w.sent: time.sleep(.001)
        self.j.handle({"text": "what time is it", "source": "apple_speech"}); self.j.thread.join(5); self.assertFalse(self.j.thread.is_alive()); self.j.repeat.thread.join(20); self.assertEqual(len(w.ticked()), 8)
    def test_no_means_no(self):
        w = self.world([J.row("Lena Fischer")]); w.me = "Ravi Kumar"; self.say("send all the connection requests"); self.say("no that's the wrong account"); self.assertEqual(w.sent, []); self.assertNotIn("accounts", jobs.stored())
    def test_the_sheet_opens_in_the_browser_in_use(self):
        w = self.world([J.row("Lena Fischer")]); w.tabs = ["https://x.example"]; w.page = lambda app: {"title": "", "url": "https://x.example" if not used else J.URL, "controls": []}; used = []; jobs.store(sheet={"url": J.URL, "title": "Leads - Google Sheets", "app": "Google Chrome"})
        with mock.patch.object(jobs, "page", w.page), mock.patch.object(browser, "default_browser", lambda: "Brave Browser"), mock.patch.object(browser, "last", "Brave Browser"), mock.patch.object(browser, "open_url", lambda u, b=None, c=None: used.append(b) or ""): self.assertEqual(jobs.Sheet.find().app, "Brave Browser")
        self.assertEqual(used, ["Brave Browser"])
    def test_its_own_voice_heard_late(self):
        self.world([]); own = "This profile isn't signed in to Google, so I couldn't tick anything in the sheet."; at = time.monotonic(); hud._said.update(text=own, end=at)
        self.j.hear({"text": "this profile is", "alt": "", "kind": "words"}); hud._said.update(end=at - 6)
        self.assertIsNone(self.j.hear({"text": "this profile is signed into Google so I couldn't take anything in the sheet", "alt": "", "kind": "final"}))
        got = self.j.hear({"text": "this is an editable sheet", "alt": "", "kind": "final"}); hud._said.update(text="", end=0); self.assertEqual(got["text"], "this is an editable sheet")
    def test_goes_back_to_the_right_profile(self):
        self.world([J.row("Lena Fischer")]); jobs.store(places={"Asha": ["Google Chrome", "Asha"], "Ravi": ["Brave Browser", "Personal"]}); s = jobs.Sheet(J.URL, "Leads", "Google Chrome"); went = []
        with mock.patch.object(self.j, "place", lambda app: ["Google Chrome", "Asha"]), mock.patch.object(browser, "switch_profile", lambda n, b, c=None, said="": went.append((b, n)) or (True, "", b)), mock.patch.object(jobs.Sheet, "show"):
            self.assertIs(self.j.home(s, "Asha", None), s); self.assertEqual(self.j.home(s, "Ravi", None).app, "Brave Browser"); self.assertIs(self.j.home(s, "Ravi", None), s)          # just moved: leave it
        self.assertEqual(went, [("Brave Browser", "Personal")])

class Unreliable(J.World):
    """Clicks that miss, keys that get lost, pages that load late or half, and a sheet that is slow to agree."""
    def __init__(self, rows, seed, rate): super().__init__(rows); self.r, self.rate, self.faults, self.untick = random.Random(seed), rate, 0, []
    def bad(self):
        x = self.r.random() < self.rate; self.faults += x; return x
    def page(self, app):
        p = super().page(app)
        if p["url"] != J.URL and self.bad(): return {**p, "controls": p["controls"][:2], "title": "LinkedIn"}
        return p
    def click(self, hit, *a): return "The click was refused." if self.bad() else super().click(hit, *a)
    def key(self, ks, c=None):
        if self.bad(): return "refused"
        if ks == ["space"] and self.tabs[self.at] == J.URL and self.t[int(self.cell[1:]) - 1][6] == "TRUE": self.untick.append(self.cell)
        return super().key(ks, c)

class Storm(Stage):
    def run_one(self, seed, rate):
        rows = [J.row(f"P{i} Lee{i}") for i in range(6)]; w = Unreliable(rows, seed, rate); t0 = time.monotonic()
        with mock.patch.object(J, "World", lambda r, **k: w), mock.patch.object(J, "PATIENCE", .3): self.go(rows)
        self.assertFalse(self.j.thread.is_alive(), seed); self.assertEqual(len(self.said), 1, seed); self.assertEqual(len(w.sent), len(set(w.sent)), f"sent twice, seed {seed}"); self.assertLessEqual(set(w.ticked()), set(w.sent), f"ticked but not sent, seed {seed}"); self.assertEqual(w.untick, [], seed)
        self.assertLessEqual(len(set(w.sent) - set(w.ticked())), 3, seed); return len(w.ticked()), w.faults, time.monotonic() - t0
    def storm(self, seeds, rate, least):
        got = [self.run_one(s, rate) for s in seeds]; done = sum(g[0] for g in got) / (6 * len(got)); print(f"{len(got)} jobs, {sum(g[1] for g in got)} faults, {done:.0%} of rows done, slowest {max(g[2] for g in got):.1f} s"); self.assertGreaterEqual(done, least)
    def test_little_1(self): self.storm(range(0, 15), .01, .95)
    def test_little_2(self): self.storm(range(15, 30), .01, .95)
    def test_little_3(self): self.storm(range(30, 45), .01, .95)
    def test_little_4(self): self.storm(range(45, 60), .01, .95)
    def test_lots_1(self): self.storm(range(100, 110), .05, .5)
    def test_lots_2(self): self.storm(range(110, 120), .05, .5)
    def test_lots_3(self): self.storm(range(120, 130), .05, .5)
    def test_lots_4(self): self.storm(range(130, 140), .05, .5)
    def test_none(self): self.storm(range(200, 205), 0, 1)

class Track(unittest.TestCase):
    def log(self): return record.Record(T.tmp / f"a{time.monotonic_ns()}.jsonl")
    def test_learns_that_it_went_wrong(self):
        r = self.log(); r.add("start sending the connection requests", "Brave Browser", "built-in", "The sheet is view-only.", True, 2); r.react("you are making a lot of mistakes, it is editable", True)
        self.assertFalse(r.rows[-1]["ok"]); a = r.advice("start sending connection requests now"); self.assertEqual(len(a), 1); self.assertIn("it is editable", a[0])
        r.add("start sending the connection requests", "Brave Browser", "built-in", "Sending 3 requests.", True, 2); self.assertEqual(r.advice("start sending connection requests now"), [])
        self.assertEqual(len(record.Record(r.path).rows), 2); self.assertEqual(r.path.stat().st_mode & 0o777, 0o600)
    def test_private_words_are_not_kept(self):
        r = self.log(); r.add("send a message to Priya saying I'm late", "WhatsApp", "brain", "Sent I'm late", True, 2); self.assertNotIn("late", r.path.read_text()); self.assertIsNone(r.react("that's wrong", True))
    def test_tells(self):
        r = self.log(); self.assertEqual(r.describe(), "Nothing yet today."); r.add("open Notes", "", "built-in", "Done", True, 1); r.add("requests", "", "job", "", True, 7, done=30); self.assertIn("30 rows, at about 7 seconds", r.describe())
        for t in ("what have you done today", "show me your track record", "what did you get wrong today"): self.assertEqual(intents.parse(t), {"kind": "learned", "op": "track"}, t)

if __name__ == "__main__": unittest.main(verbosity=1)
