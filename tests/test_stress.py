"""Stress tests: the evening the sheet job got stuck in Brave, replayed, and hundreds of jobs in a browser that keeps misbehaving. All pages and names are made up."""
import random, threading, time, unittest
from unittest import mock
import test_engine as T
import test_jobs as J
import test_profiles as P
from lucy import actions, browser, cua, daemon, hud, intents, jobs, record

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
        for t, n in (("now I want you to go on the road number 542", 542), ("go to The Road number 632 bitch", 632), ("go on the road number 572", 572), ("go to row 6 3 2", 632), ("Lucy jump to the row number 12 please", 12)): self.assertEqual(k(t), {"kind": "row", "row": n}, t)
        for t, n in (("Okay now what I want you to do is go to go to the road number 632 and start sending out connection request one by one and just continue doing what I've told you before", 632),
                     ("this is an editable sheet so just start start sending out connections and start checking the boxes just start working bitch", None),
                     ("Lucy start sending out connections from the road number 572", 572), ("send out 20 connections from the Ravi account", None)): i = k(t); self.assertEqual((i.get("kind"), i.get("row")), ("connect", n), t)
        self.assertEqual(k("send out 20 connections from the Ravi account")["account"], "ravi"); self.assertEqual(k("open the sheet in the personal brave profile and do the same from row 632")["browser"], "Brave Browser")
        for t in ("go to row 5 and delete it", "you dialled the wrong number 602", "go to the road", "copy the sheet and close this chrome profile and then open a brave profile named as personal and start sending out connections from Road number 632"): self.assertNotIn(k(t).get("kind"), ("row", "move"), t)
    def test_which_account(self):
        for t, a in (("you made a mistake it's the Rohan account, do the LinkedIn invites for that one", "rohan"), ("send the connection requests on Asha's account", "asha"), ("it's the wrong account, send the connection requests again", ""), ("send the connection requests, it's her account", "")): self.assertEqual(intents.connecting(t)["account"], a, t)
    def test_her_account(self):
        for t in ("continue doing that it's her account only", "it's the same person", "yes", "yeah that's her", "carry on", "this is the right account"): self.assertEqual(intents.agrees(t), "yes", t)
        for t in ("no", "that's not her account", "it's the wrong account"): self.assertEqual(intents.agrees(t), "no", t)
        for t in ("open Notes", "what time is it", "should I carry on with this one", "it's not loading"): self.assertIsNone(intents.agrees(t), t)

class Understands(unittest.TestCase):
    def test_tonight(self):
        k = lambda t: intents.parse(t) or {}
        self.assertNotIn(k("close both of the brave profiles and open the third brave profile which is named as KATARINA open that and continue sending connection request from the role number 692").get("kind"), ("connect", "move"))
        i = k("switch the brave profile from personal to NADIR profile and open the same sheet and continue sending request from the Road number 662 and keep doing It till 730 connections"); self.assertEqual((i["kind"], i["row"], i["again"], i["browser"]), ("move", 662, True, "Brave Browser"))
        for t, r in (("go on to the road number 692 and then start sending out connection from this profile", 692), ("continue sending connection request from the row number six ninety two", 692), ("start sending connections from row number six hundred and ninety two", 692), ("start sending out connection from Road number six I need to", None)): self.assertEqual((k(t)["kind"], k(t).get("row")), ("connect", r), t)
        self.assertNotEqual(k("send connection request to Priya").get("kind"), "connect")
    def test_a_second_step_never_crashes(self):
        with mock.patch.object(browser, "switch_profile", lambda *a, **k: (True, "Switched to Work.", "Brave Browser")), mock.patch.object(hud, "status"):
            for then in ("send all the connection requests", "go to row number 5"):
                with self.assertRaises(actions.Unsure) as e: actions.run({"kind": "profile", "name": "Work", "browser": None, "then": then, "said": ""}, {}, threading.Event())
                self.assertIn(then, str(e.exception))
    def test_the_name(self):
        from lucy import ears
        for heard in ("Lucy stop", "Luci stop", "lucy store", "Lousy stop", "लूसी stop", "hey loosy stop"): self.assertTrue(intents.is_stop(ears.repair(heard, "", {}) if heard[0] < "z" else heard), heard)
        self.assertTrue(intents.addressed("Lucy what time is it")); self.assertFalse(intents.addressed("what a lousy movie")); self.assertFalse(intents.addressed("friday what time is it"))
        self.assertEqual(intents.parse("Lucy open Notes please")["kind"], intents.parse("open Notes")["kind"]); self.assertEqual(intents.parse("close yourself Lucy")["kind"], "quit")
    def test_afterwards(self):
        k = intents.afterwards
        for t, now, then in (("So once you are done sending all the connection request I want you to open WhatsApp and text Priya Jaipur Bhai that all the connections have been sent", "", "I want you to open WhatsApp and text Priya Jaipur Bhai that all the connections have been sent"),
            ("when it's finished play some music", "", "play some music"), ("once all the requests are sent, message Priya that it is done", "", "message Priya that it is done"), ("after that open Notes", "", "open Notes"), ("open YouTube once you're done", "", "open YouTube"),
            ("text Priya that everything is sent once you are done with the requests", "", "text Priya that everything is sent"), ("jab ho jaye to WhatsApp kholo", "", "WhatsApp kholo"), ("uske baad Priya ko message kar dena", "", "Priya ko message kar dena"),
            ("start sending connections from row number 692 and once you're done open WhatsApp", "start sending connections from row number 692", "open WhatsApp"), ("send 30 connection requests and then open WhatsApp and text Priya", "send 30 connection requests", "open WhatsApp and text Priya")): self.assertEqual(k(t), (now, then), t)
        for t in ("text Priya that we'll meet once it is over", "when I am done with lunch I will call you", "open Notes and then write a poem", "what do you do when you are done", "start sending connections from row number 692", "once upon a time there was a king", "are you done", "tell me when the next match is", "keep sending connection requests until you are done"): self.assertIsNone(k(t), t)
    def test_whatsapp_still_opening(self):
        from lucy import whatsapp as wa
        full = {"snapshot_id": "s1", "tree_markdown": '- [1] AXButton (Priya) [id=x]\n'}; seen = [{}, {"snapshot_id": "s0", "tree_markdown": ""}, full]
        with mock.patch.object(wa, "window", lambda n: (1, 2, {"bounds": {}})), mock.patch.object(wa, "cli", lambda *a, **k: seen.pop(0) if len(seen) > 1 else seen[0]), mock.patch.object(wa, "pause", lambda *a: None):
            self.assertEqual(wa._read()[0], "s1"); seen[:] = [{}]
            with self.assertRaises(wa.Stop): wa._read()
    def test_names(self):
        for t in ("{:memberName}", "member name", "Member Name", "%s", "", "undefined1"): self.assertEqual(jobs.named(t), "", t)
        for t in ("Katharina Lind", "José Díaz", "Anne-Marie O'Neil", "सुमन राव"): self.assertEqual(jobs.named(t), t)
        with mock.patch.object(jobs, "stored", lambda: {}): self.assertTrue(jobs.Connect.is_of("Katarina", "Katharina Lind")); self.assertFalse(jobs.Connect.is_of("Robin", "Tobin Ray")); self.assertFalse(jobs.Connect.is_of("Meera", "Farida Noor"))
    def test_a_whole_row_selected(self):
        for t in ("692:692", "G:G", "A1", "A1:B7"): self.assertTrue(jobs.CELL.match(t), t)
        for t in ("11", "100%", "Zoom", "12:30 pm"): self.assertFalse(jobs.CELL.match(t), t)

class Stage(T.Base): world, go = J.Jobs.world, J.Jobs.go
class Evening(Stage):
    """Said to the engine itself, with a pretend brain that records what it is asked."""
    def setUp(self):
        super().setUp(); self.said = []; b = self.b = mock.Mock(spec=["due", "hold", "notes", "ask", "last", "calls", "log", "started"]); b.due, b.hold, b.notes, b.last, b.calls, b.log, b.started = [], 0, [], 0, 0, [], 0; b.ask.side_effect = lambda t, c, **k: "ok"
        self.j = daemon.Lucy(); self.j.get_brain = lambda cfg: b; self.j.brain = b; p = mock.patch.object(jobs, "due", lambda *a: True); p.start(); self.addCleanup(p.stop); record.log.forget(); browser.last = ""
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
    def asked(self): return [x for x in [*self.said_all, *map(str, self.b.due)] if "?" in x]
    def run_all(self, *said):
        if said: self.said_all = []
        for t in said or [""]:
            if t: self.said_all += self.say(t)
            for _ in range(400):                                # until it has settled by itself
                r = self.j.repeat
                if not (r and r.alive()) and not (self.j.thread and self.j.thread.is_alive()) and not any(x.name == "sort out" for x in threading.enumerate()): break
                time.sleep(.01)
    def two(self, me="Katharina Lind"):
        w = self.world([J.row("Lena Fischer", who="Katarina"), J.row("Omar Haddad", who="Katarina"), J.row("Nina Costa"), J.row("Ada Lane")]); w.me = me; return w
    def test_a_placeholder_is_not_a_name(self):
        w = self.two("{:memberName}"); self.run_all("send all the connection requests from the Katarina account"); self.assertEqual(w.ticked(), ["Lena Fischer", "Omar Haddad"]); self.assertEqual(self.asked(), []); self.assertNotIn("accounts", jobs.stored())
    def test_the_name_comes_after_the_placeholder(self):
        w = self.two("{:memberName}"); real, n = w.page, [0]
        def page(app):
            n[0] += "linkedin" in w.tabs[w.at]; w.me = "{:memberName}" if n[0] < 3 else "Katharina Lind"; return real(app)
        with mock.patch.object(jobs, "page", page): self.run_all("send all the connection requests from the Katarina account")
        self.assertEqual(w.ticked(), ["Lena Fischer", "Omar Haddad"]); self.assertEqual(self.asked(), [])
    def test_another_spelling_is_the_same_person(self):
        w = self.two(); self.run_all("okay go onto the road number 2 and then start sending out connection from this profile"); self.assertEqual(w.ticked(), ["Lena Fischer", "Omar Haddad"]); self.assertEqual(self.asked(), [])
    def test_a_new_name_is_learnt_without_a_question(self):
        w = self.two("Farida Noor"); self.run_all("send all the connection requests from the Asha account"); self.assertEqual(w.ticked(), ["Nina Costa", "Ada Lane"]); self.assertEqual(self.asked(), []); self.assertEqual(jobs.stored()["accounts"], {"Asha": ["Farida Noor"]})
    def test_does_the_rows_of_whoever_is_signed_in(self):
        w = self.two(); jobs.store(account="Asha"); self.run_all("start sending connection requests"); self.assertEqual(w.ticked(), ["Lena Fischer", "Omar Haddad"]); self.assertEqual(self.asked(), [])
    def test_goes_to_the_right_profile_by_itself(self):
        w = self.two(); jobs.store(places={"Asha": ["Google Chrome", "Asha"]}); went = []
        def switch(n, b, c=None, said=""): went.append(n); w.me = "Asha Rao"; return True, f"Switched to {n}.", b
        with mock.patch.object(browser, "switch_profile", switch): self.run_all("send all the connection requests from the Asha account")
        self.assertEqual(went, ["Asha"]); self.assertEqual(w.ticked(), ["Nina Costa", "Ada Lane"]); self.assertEqual(self.asked(), [])
    def test_told_once_then_does_as_it_is_told(self):
        for again in ("yes yes yes yes", "send all the connection requests from the Asha account", "it's her account only, continue"):
            self.b.due.clear(); w = self.two(); self.assertEqual(jobs.stored(), {}); self.run_all("send all the connection requests from the Asha account"); self.assertEqual(w.sent, []); told = [x for x in self.said_all + list(T.spoken) if "so I sent nothing" in x]; self.assertEqual(len(told), 1); self.assertEqual(self.asked(), [])
            self.run_all(again); self.assertEqual(w.ticked(), ["Nina Costa", "Ada Lane"], again); self.assertFalse([x for x in T.spoken if "sent nothing" in x]); w.sent.clear()
    def test_a_known_account_under_a_strange_name_is_not_used(self):
        w = self.two("Farida Noor"); jobs.store(accounts={"Asha": ["Asha Rao"]}); self.run_all("send all the connection requests from the Asha account"); self.assertEqual(w.sent, []); self.assertEqual(self.asked(), [])
    def test_old_answers_still_count(self):
        w = self.two("Farida Noor"); jobs.store(accounts={"Asha": "Farida Noor"}); self.run_all("send all the connection requests from the Asha account"); self.assertEqual(len(w.sent), 2)
    def after(self, *said):
        did = []; self.j.quit.clear()
        self.b.log, self.b.notes = [], []
        with mock.patch.object(actions, "run", mock.Mock(side_effect=actions.Unsure(""))), mock.patch.object(self.b, "ask", lambda text, c, **k: did.append((text, list(self.b.notes)))):
            hold = [True]; self.j.talking = lambda: hold[0]; self.said_all = []          # everything is said before the first row is done
            for t in said: self.j.handle({"text": t, "source": "typed"}); self.j.thread.join(5)
            self.said_all += map(str, T.spoken); hold[0] = False; self.j.repeat.thread.join(10)
            for _ in range(300):
                while self.b.due: self.said_all.append(str(self.b.due.pop(0)))
                if self.j.next: t, self.j.next = self.j.next, ""; self.j.handle({"text": t, "source": "typed"}); self.j.thread.join(5); break
                if not any(x.name == "go on" for x in threading.enumerate()): break
                time.sleep(.01)
        return did
    def test_does_the_next_step_when_the_job_is_over(self):
        for said in (("send all the connection requests from the Katarina account", "So once you are done sending all the connection request I want you to open the notes and tell Priya sis that all the connections have been sent"), ("send all the connection requests from the Katarina account and once you're done sending them open the notes and tell Priya sis that all the connections have been sent",)):
            w = self.two(); did = self.after(*said); self.assertEqual(w.ticked(), ["Lena Fischer", "Omar Haddad"]); self.assertEqual([d[0] for d in did], [did[0][0]] if did else ["missing"]); self.assertIn("Priya sis that all the connections have been sent", did[0][0]); self.assertIn("2 done", " ".join(did[0][1])); self.assertEqual(self.j.later, []); self.assertIn("Priya", " ".join(self.b.log)); self.assertFalse([x for x in self.said_all if "Already on it" in x])
    def test_not_after_a_job_that_stopped_early(self):
        w = self.two("Farida Noor"); w.limit = True; self.j.later = ["tell Priya it is all sent"]; self.j.later_at = time.monotonic(); j = mock.Mock(); self.j.repeat = j; self.j.go_on(j, "I stopped: LinkedIn shows a limit. 1 done."); self.assertEqual((self.j.later, self.j.next), ([], "")); self.assertIn("haven't done the next step", str(self.b.due[-1]))
    def test_stop_drops_the_next_step(self):
        self.two(); self.j.later = ["open the notes"]; self.run_all("stop"); self.assertEqual(self.j.later, [])
    def test_waits_for_the_number(self):
        w = self.two(); T.spoken.clear(); self.j.handle({"text": "Okay now I want you to start sending out connection from Road number", "source": "apple_speech"}); self.assertTrue(self.j.held); self.assertEqual(w.sent, [])
        self.run_all("3"); self.assertEqual(w.sent[:1] or ["-"], w.sent[:1] or ["-"]); self.assertNotIn("Lena Fischer", w.sent)
    def test_the_other_listener_heard_the_number(self):
        got = []; self.two(); self.j.connect = lambda c, n=None, a="", t=False, row=None, *x, **k: got.append(row) or "ok"
        self.j.handle({"text": "continue sending connection request from the row number I need to", "alt": "continue sending connection request from row number six ninety two", "source": "apple_speech"}); self.j.thread.join(5); self.assertEqual(got, [692])
    def test_a_finished_job_does_not_block_the_next_request(self):
        w = self.world([J.row("Lena Fischer"), J.row("Omar Haddad")]); self.say("send 1 connection requests from the Asha account"); jobs.gate(None)
        self.say("go to the row number 3"); self.assertEqual(w.cell, "A3"); self.say("send all the connection requests"); self.assertEqual(w.ticked(), ["Lena Fischer", "Omar Haddad"])
    def test_a_question_during_a_job_is_answered_and_the_job_goes_on(self):
        w = self.world([J.row(f"P{i} Lee{i}") for i in range(8)]); self.j.handle({"text": "send all the connection requests", "source": "apple_speech"}); self.j.thread.join(5)
        while not w.sent: time.sleep(.001)
        self.j.handle({"text": "what time is it", "source": "apple_speech"}); self.j.thread.join(5); self.assertFalse(self.j.thread.is_alive()); self.j.repeat.thread.join(20); self.assertEqual(len(w.ticked()), 8)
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
    def click(self, hit, *a):
        if hit["role"] == "TextField" and self.bad(): self.miss = 1          # says it clicked, but the Name box never got it
        return "The click was refused." if self.bad() else super().click(hit, *a)
    def key(self, ks, c=None):
        if self.bad(): return "refused"
        if self.inbox and not self.typed and ks == ["space"]: return ""
        if ks == ["space"] and self.tabs[self.at] == J.URL and self.t[int(self.cell[1:]) - 1][6] == "TRUE": self.untick.append(self.cell)
        return super().key(ks, c)

class Storm(Stage):
    def run_one(self, seed, rate):
        rows = [J.row(f"P{i} Lee{i}") for i in range(6)]; w = Unreliable(rows, seed, rate); was = [l[:6] for l in w.t]; t0 = time.monotonic()
        with mock.patch.object(J, "World", lambda r, **k: w), mock.patch.object(J, "PATIENCE", .3): self.go(rows)
        self.assertFalse(self.j.thread.is_alive(), seed); self.assertEqual(len(self.said), 1, seed); self.assertEqual(len(w.sent), len(set(w.sent)), f"sent twice, seed {seed}"); self.assertLessEqual(set(w.ticked()), set(w.sent), f"ticked but not sent, seed {seed}"); self.assertEqual(w.untick, [], seed); self.assertEqual([l[:6] for l in w.t], was, f"a cell was overwritten, seed {seed}")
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
