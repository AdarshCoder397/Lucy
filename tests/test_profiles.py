"""Offline tests for switching Chrome profiles through the menu bar, taking a sheet along, menus, and keys the driver doesn't answer for. The menu has the shape of a real one; the names are made up."""
import threading, unittest
from unittest import mock
import test_engine as T
import test_jobs as J
from jarvis import actions, agent, browser, cua, daemon, ears, hud, intents, jobs, learn

MENU = ["ravi", "Asha", "Asha (Asha 512b)", "Asha (Asha Sam K)", "Asha (Asha Sam)", "Asha (AK - sam.example)", "Asha (AK - sammedia.example)", "Asha (Sam Asha)", "ForgeLab", "Sam (Sam Media 01)", "Sam (SamMedia 00)",
        "Sam Media (Sam Media HR)", "Nadir", "Nadir (Nadir Media House)", "tarun", "Tarun", "Meera ( Linkedin )"]
WRONG, RIGHT = "Asha (AK - sammedia.example)", "Sam (SamMedia 00)"

class Chrome:
    """A browser with one window per profile. `stuck`: how many times choosing a profile does nothing; `mute`: titles don't name the profile."""
    def __init__(self, now="Asha", stuck=0, mute=False, slow=0): self.now, self.stuck, self.mute, self.slow, self.chosen, self.reads = now, stuck, mute, slow, [], 0
    def call(self, tool, **a):
        if tool == "invoke_menu":
            if a["path"][-1] == "__jarvis_list__": return {"status": "refused", "refusal": {"message": 'path segment 1 "__jarvis_list__" was not found under "Profiles". Items there: ' + ", ".join(f'"{n}"' for n in MENU + ["Edit…", "Add Profile…"]) + "."}}
            self.chosen.append(a["path"][-1])
            if self.stuck: self.stuck -= 1
            else: self.now = a["path"][-1]
            return {"status": "ok"}
        self.reads += 1; n = 3 if self.reads <= self.slow else 30
        return {"elements": [{"role": "AXWindow", "label": "Leads - Google Sheets - Google Chrome" + ("" if self.mute else f" – {self.now}")}] + [{"role": "AXButton", "label": "x"}] * n}
    def window(self, name=None): return 7, 100 + (MENU.index(self.now) if self.now in MENU else 0), {"title": "Leads - Google Sheets", "bounds": {"x": 0, "y": 0, "width": 900, "height": 700}}
    def on(self): return (mock.patch.object(browser, "fast", self), mock.patch.object(browser, "window", self.window), mock.patch.object(browser.subprocess, "run"), mock.patch.object(browser, "pause", lambda *a: None))

class Names(unittest.TestCase):
    def test_spelled_names(self):
        for said, want in {"Sam media 00": RIGHT, "S A M media 0 0": RIGHT, "SAM media 0 0 chrome profile": RIGHT, "sam media zero one": "Sam (Sam Media 01)", "Asha": "Asha", "tarun": "tarun", "Tarun": "Tarun", "asha 512b": "Asha (Asha 512b)", "work": None, "sam media 07": None}.items():
            self.assertEqual(browser.match_profile(said, MENU), want, said)
    def test_the_users_words_beat_the_brains_guess(self):
        for said in ("I want you to copy the sheet link and open it in the Sam media 00 profile", "copy the sheet link and open the Google Chrome profile named as S A M media 0 0 and then do the same from the latest lead which is the 5 7 2 Row",
                     "while I want you to open the Sam media 00 chrome profile", "no I want you to open the S A M media 0 0 chrome profile open that and then paste the sheet link this is the wrong chrome profile"):
            self.assertEqual(browser.choose(WRONG, said, MENU), RIGHT, said)
    def test_the_brains_choice_stands_otherwise(self):
        self.assertEqual(browser.choose("Asha", "open the Sam media 00 profile and then go back to Asha", MENU), "Asha")
        self.assertEqual(browser.choose("Nadir", "open the other one", MENU), "Nadir")
        self.assertEqual(browser.choose(WRONG, "open each person's LinkedIn profile", MENU), WRONG)
        self.assertEqual(browser.choose(WRONG, "open their linked in profile", MENU), WRONG)
    def test_phrases(self):
        k = lambda t: (intents.parse(t) or {})
        self.assertEqual(k("switch the account to Nadir")["name"], "Nadir"); self.assertEqual(k("switch the account")["kind"], "profile"); self.assertEqual(k("while I want you to open the Sam media 00 chrome profile")["name"], "Sam media 00")
        m = k("copy the sheet link and open it in the S A M media 0 0 profile and then do the same from the 5 7 2 row"); self.assertEqual((m["kind"], m["row"], m["again"]), ("move", 572, True))
        self.assertEqual(k("start sending connection requests from the 5 7 2 row"), {"kind": "connect", "count": None, "account": "", "today": False, "row": 572})
        self.assertEqual(browser.choose("front check right one", k("this is the wrong chrome one I need the S A M media 0 0 profile in front please, check it is the right one")["said"], MENU), RIGHT)
        for t in ("open YouTube in the Sam media 00 profile and look for lofi music there", "open the Asha chrome profile and tidy up the tabs", "open the untitled sheet in the Asha chrome profile that is already open", "open their LinkedIn profile"): self.assertIsNone(intents.parse(t), t)
        self.assertEqual(intents.same_again("then do the same"), {"row": None}); self.assertIsNone(intents.same_again("then do the same for my homework essay"))

class Switching(unittest.TestCase):
    def go(self, c, asked, said=""):
        with c.on()[0], c.on()[1], c.on()[2], c.on()[3]: return browser.switch_profile(asked, "Google Chrome", None, said)
    def test_goes_through_the_menu_bar_and_checks(self):
        c = Chrome(slow=2); ok, msg, _ = self.go(c, WRONG, "open the Sam media 00 profile"); self.assertTrue(ok, msg); self.assertEqual((c.now, c.chosen), (RIGHT, [RIGHT]))
    def test_tries_again_then_says_so(self):
        with mock.patch.object(browser, "arrived", lambda n, w, b, c, patience=5: real(n, w, b, c, .05)):
            c = Chrome(stuck=1); self.assertTrue(self.go(c, "Nadir")[0]); self.assertEqual(len(c.chosen), 2)
            c = Chrome(stuck=9); ok, msg, _ = self.go(c, "Nadir"); self.assertFalse(ok); self.assertIn("still shows Asha", msg)
    def test_a_browser_that_does_not_name_the_profile(self): self.assertTrue(self.go(Chrome(mute=True), "Nadir")[0])
    def test_unknown_name_lists_them(self): ok, msg, _ = self.go(Chrome(), "Zebra"); self.assertFalse(ok); self.assertIn(RIGHT, msg)
real = browser.arrived

class Moving(J.Base if hasattr(J, "Base") else unittest.TestCase):
    def d(self): return daemon.Jarvis()
    def test_sheet_goes_along(self):
        s = jobs.Sheet(J.URL, "Leads - Google Sheets", "Google Chrome"); at = ["https://x.example"]; opened, sent = [], []
        d = self.d(); d.connect = lambda *a: sent.append(a[1:]) or "Sending 3 requests."
        page = lambda app: {"title": "", "url": at[0], "controls": [{"role": "Button", "text": f"b{i}"} for i in range(12)] + self.extra}
        def open_url(u, b=None, c=None): opened.append(u); at[0] = u; return ""
        with mock.patch.object(jobs.Sheet, "find", lambda c=None: s), mock.patch.object(browser, "switch_profile", lambda a, b, c, said="": (True, f"Switched to {browser.choose(a, said, MENU)}.", "Google Chrome")), mock.patch.object(jobs, "page", page), \
             mock.patch.object(browser, "open_url", open_url), mock.patch.object(jobs, "store"), mock.patch.object(hud, "status"):
            self.extra = []; r = d.move(threading.Event(), intents.parse("copy the sheet link and open it in the Sam media 00 profile")); self.assertEqual((r, opened, sent), (f"The sheet is open in {RIGHT}.", [J.URL], []))
            d.move(threading.Event(), intents.parse("open the sheet in the Sam media 00 profile and do the same from row 572")); self.assertEqual(sent, [(None, "", False, 572, RIGHT)]); self.assertEqual(len(opened), 1)       # already open there
            self.extra = [{"role": "Button", "text": "Sign in"}, {"role": "Button", "text": "View only"}]; sent.clear(); r = d.move(threading.Event(), intents.parse("open the sheet in the Sam media 00 profile and do the same")); self.assertIn("isn't signed in", r); self.assertEqual(sent, [])
    def test_do_the_same_joins_the_move(self):
        d = self.d(); d.get_brain = lambda cfg: None; moved, linked = [], []; go = threading.Event()
        def move(c, i): moved.append((i["again"], i["row"])); d.moved = (daemon.time.monotonic(), RIGHT); go.wait(.3); return "The sheet is open."
        d.move, d.connect = move, lambda *a: linked.append(a[1:]) or "Sending."
        with mock.patch.object(hud, "status"), mock.patch.object(hud, "speak"):
            d.handle({"text": "copy the sheet link and open it in the Sam media 00 profile", "source": "typed"}); daemon.time.sleep(.05); d.handle({"text": "then do the same", "source": "typed"}); d.thread.join(3)
            self.assertEqual(moved, [(False, None), (True, None)]); d.handle({"text": "do the same from row 572", "source": "typed"}); d.thread.join(3); self.assertEqual(linked, [(None, "", False, 572, RIGHT)])
    def test_start_row_and_account(self):
        t = [J.HEAD, J.row("Ann One"), J.row("Bob Two", who="Kiran"), J.row("Cat Three", who="Kiran"), J.row("Dan Four", who="Meera")]
        class S:
            def rows(self, cells="", cancel=None): return t
        with mock.patch.object(jobs, "stored", lambda: {"account": "Asha"}):
            rows, who, _ = jobs.requests(S(), None, "", False, None, J.DAY, start=4); self.assertEqual(([r["row"] for r in rows], who), ([4], "Kiran"))
            self.assertEqual(jobs.requests(S(), None, "", False, None, J.DAY, hint="Meera ( Linkedin )")[1], "Meera")
            with self.assertRaises(jobs.Halt) as e: jobs.requests(S(), None, "", False, None, J.DAY, hint=RIGHT)
            self.assertIn("Which account", str(e.exception)); self.assertEqual(jobs.requests(S(), None, "", False, None, J.DAY)[1], "Asha")

class Light(unittest.TestCase):
    def test_pages_are_read_less_while_waiting(self):
        n = []; now = [0.0]
        def pause(s, c=None): now[0] += s
        with mock.patch.object(jobs, "page", lambda a: n.append(1) or now.__setitem__(0, now[0] + .25) or {"title": "", "url": "", "controls": []}), mock.patch.object(jobs.time, "monotonic", lambda: now[0]), mock.patch.object(cua, "pause", pause):
            jobs.until(lambda p: None, "x", None, 15); slow = len(n); n.clear(); now[0] = 0
            with mock.patch.object(jobs, "title", lambda a: "Ann | LinkedIn" if now[0] > 3 else "New tab"): jobs.until(lambda p: True, "x", None, 15, first=lambda t: "LinkedIn" in t)
        self.assertLess(slow, 24); self.assertEqual(len(n), 1)

class Keys(unittest.TestCase):
    def press(self, keys, answers):
        sent = []; cli = lambda tool, **a: sent.append(tool) or answers.pop(0)
        with mock.patch.object(cua, "cli", cli), mock.patch.object(cua, "window", lambda *a: (1, 2, {})), mock.patch.object(cua, "pause", lambda *a: None): return cua.hotkey(keys), sent
    def test_silence_is_retried_only_when_harmless(self):
        e, s = self.press(["cmd", "l"], [{"error": "x", "silent": True}, {"status": "ok"}]); self.assertEqual((e, len(s)), ("", 2))
        e, s = self.press(["return"], [{"error": "x", "silent": True}]); self.assertIn("may or may not", e); self.assertEqual(len(s), 1)

class Menus(unittest.TestCase):
    def brain(self, wish): b = agent.AgentBrain.__new__(agent.AgentBrain); b.wish, b.agreed, b.cfg = wish, set(), {}; return b
    def run_menu(self, wish, text, items=("Export as PDF…", "Close Window", "Quit Notes", "Delete Note", "Empty Trash…")):
        got = []
        def call(tool, **a):
            if a["path"][-1] in items: got.append(a["path"][-1]); return {"status": "ok"}
            return {"status": "refused", "refusal": {"message": f'path segment 1 "{a["path"][-1]}" was not found under "File". Items there: ' + ", ".join(f'"{i}"' for i in items)}}
        with mock.patch.object(cua.fast, "call", call), mock.patch.object(cua, "window", lambda *a: (1, 2, {})), mock.patch.object(cua, "front_app", lambda: {"name": "Notes"}), mock.patch.object(cua, "pause", lambda *a: None):
            return self.brain(wish).menu(text, None, {}), got
    def test_chooses(self): self.assertEqual(self.run_menu("export this", "File > export as pdf")[1], ["Export as PDF…"])
    def test_missing_lists_what_is_there(self):
        with self.assertRaises(agent.Fail) as e: self.run_menu("print", "File > Print")
        self.assertIn("Close Window", str(e.exception))
    def test_critical_ones_ask(self):
        for wish, t in (("tidy up", "File > Quit Notes"), ("tidy up", "File > Delete Note"), ("tidy up", "File > Empty Trash")):
            with self.assertRaises(agent.Ask, msg=t): self.run_menu(wish, t)
        self.assertEqual(self.run_menu("delete this note", "File > Delete Note")[1], ["Delete Note"])

class Echo(unittest.TestCase):
    def test_its_own_sentence_heard_twice(self):
        said = "I just see the untitled spreadsheet in Chrome with a Sign in button at the top right. Can you see the sheet you want me to use?"
        self.assertEqual(ears.unecho("I just see the untitled spreadsheet in chrome with lowercase sign in button at the top right can you see the can you see the", said), "")

if __name__ == "__main__": unittest.main()
