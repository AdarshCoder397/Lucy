"""Offline tests for repetitive sheet jobs and for not asking needlessly. The pretend pages use the names LinkedIn and Google Sheets really give their controls."""
import csv, datetime, io, tempfile, threading, time, unittest
from pathlib import Path
from unittest import mock
import test_engine as T
import test_mission as M
from lucy import actions, agent, browser, critical, cua, daemon, hud, intents, jobs, learn

DAY = datetime.date(2026, 12, 25)
HEAD = ["First name", "Last name", "Company", "LinkedIn Profile URL", "Sending account", "Next action", "Request sent?", "Requested at", "Planned date"]
URL = "https://docs.google.com/spreadsheets/d/1abcdefghijklmnopqrstuvwxyz/edit?gid=7#gid=7"
def row(name, sent="FALSE", who="Asha", at="", plan="25 Dec 2026", nxt="Check history / send request"): f, l = name.split(); return [f, l, "Co", f"https://www.linkedin.com/in/{f.lower()}-{l.lower()}", who, nxt, sent, at, plan]

PATIENCE = .15
class World:
    """A browser with a sheet tab and LinkedIn. `kind` says how each profile behaves."""
    def __init__(self, rows, **kind):
        self.t, self.kind = [HEAD] + rows, kind; self.tabs, self.at, self.cell, self.typed, self.inbox, self.miss = [URL], 0, "A1", None, False, 0; self.menu = self.dialog = False; self.sent, self.log, self.toast, self.clicked = [], [], "", []; self.opened = []; self.me = "Asha Rao"; self.sticky = False
    def who(self): u = self.tabs[self.at]; return next(f"{r[0]} {r[1]}" for r in self.t[1:] if r[3] == u)
    def page(self, app):
        out = []; add = lambda role, text, x=100, y=100: out.append({"role": role, "text": text, "cx": x, "cy": y, "x": x, "y": y, "w": 20, "h": 20, "url": ""})
        for i, u in enumerate(self.tabs): add("RadioButton", "Leads - Google Sheets" if u == URL else "Someone | LinkedIn", 20, 100 + 40 * i)
        u = self.tabs[self.at]
        if u == URL:
            add("TextField", self.typed if self.inbox and self.typed else self.cell); r, c = int(self.cell[1:]), ord(self.cell[0]) - 65; add("TextArea", self.typed if self.typed and not self.inbox else self.t[r - 1][c] if r <= len(self.t) else "", 300); return {"title": "Leads - Google Sheets", "url": u, "controls": out}
        n = self.who(); k = self.kind.get(n.split()[0], "more")
        if k == "wall": return {"title": "Sign in", "url": "https://www.linkedin.com/checkpoint/x", "controls": out}
        if k == "gone": return {"title": "Page not found | LinkedIn", "url": "https://www.linkedin.com/404/", "controls": out}
        if self.dialog: add("Button", "Dismiss"); add("Link", "Add a note"); add("Button", "Send without a note"); return {"title": f"(3) {n} | LinkedIn", "url": u, "controls": out}
        add("Button", "Asha Rao Me" if self.me == "Asha Rao" else self.me + " Me", 760, 31); add("Link", "Message", 270, 590); add("Button", "Follow " + n, 330, 590); add("Button", "More", 372, 590)
        if k == "direct" and n not in self.sent: add("Button", f"Invite {n} to connect", 300, 590)
        if k == "pending" or (k == "direct" and n in self.sent): add("Button", f"Pending, click to withdraw invitation sent to {n}", 300, 590)
        add("Button", "Invite Paul Example to connect", 781, 560); add("Button", "Pending, click to withdraw invitation sent to Kate Example", 781, 640)
        if self.menu:
            add("MenuItem", "Send profile in a message", 437, 194)
            if k == "friend": add("MenuItem", "Remove your connection", 437, 300)
            elif n in self.sent and k != "lost": add("MenuItem", f"Pending, click to withdraw invitation sent to {n}", 437, 362)
            else: add("MenuItem", f"Invite {n} to connect", 437, 362)
            add("MenuItem", "Block " + n.split()[0], 437, 473)
        if self.toast: add("StaticText", self.toast)
        return {"title": f"(3) {n} | LinkedIn", "url": u, "controls": out}
    def click(self, hit, *a):
        t = hit["text"]; self.clicked.append(t)
        if hit["role"] == "RadioButton": self.at = (hit["y"] - 100) // 40
        elif t == "More": self.menu = not self.menu
        elif t.startswith("Invite "): self.dialog, self.menu = True, False
        elif t == "Send without a note":
            self.dialog = False
            if self.kind.get(self.who().split()[0]) == "limit": self.toast = "You've reached the weekly invitation limit"
            else: self.sent.append(self.who())
        elif hit["role"] == "TextField":
            if self.typed and not self.inbox: self.put()                  # leaving a cell keeps what was typed in it
            self.inbox, self.typed = not self.miss, None; self.miss = max(0, self.miss - 1)
        return f"Clicked {t}."
    def type(self, text, c=None): self.typed = text; return "Typed it."
    def key(self, ks, c=None):
        k = "+".join(ks)
        if k == "return" and self.typed and not self.inbox: self.put()
        elif k == "return" and self.typed: self.cell, self.typed, self.inbox = self.typed, None, False
        elif k == "escape": self.typed, self.inbox = None, False
        elif k == "space" and self.tabs[self.at] == URL:
            r, c = int(self.cell[1:]) - 1, ord(self.cell[0]) - 65
            if not self.sticky: self.t[r][c] = "FALSE" if self.t[r][c] == "TRUE" else "TRUE"
        elif k == "cmd+w": self.tabs.pop(self.at); self.at = 0; self.menu = self.dialog = False
        return ""
    def put(self): self.t[int(self.cell[1:]) - 1][ord(self.cell[0]) - 65], self.typed = self.typed, None
    def open(self, url, app=None, c=None): self.tabs.append(url); self.at = len(self.tabs) - 1; self.menu = self.dialog = False; self.opened.append(url); return ""
    def fetch(self, cells=""):
        if not cells: return [list(r) for r in self.t]
        a, b = cells.split(":"); n = int("".join(filter(str.isdigit, a))); r = self.t[n - 1]; return [[r[ord(a[0]) - 65]]] if a == b else [list(r)]
    def ticked(self): return [f"{r[0]} {r[1]}" for r in self.t[1:] if r[6] == "TRUE"]

class Jobs(T.Base):
    def world(self, rows, **kind):
        w = self.w = World(rows, **kind); d = tempfile.TemporaryDirectory(); self.addCleanup(d.cleanup)
        for o, n, f in ((jobs, "page", w.page), (jobs, "title", lambda app: w.page(app)["title"]), (jobs, "STORE", Path(d.name) / "jobs.json"), (jobs, "CFG_DIR", Path(d.name)), (jobs, "front", lambda *a: None), (actions, "click_at", w.click), (actions, "type_text", w.type), (cua, "hotkey", w.key),
                        (browser, "open_url", w.open), (browser, "default_browser", lambda: "Google Chrome"), (jobs.Sheet, "_fetch", lambda s, cells="": w.fetch(cells)), (cua, "pause", lambda s, c=None: cua.check(c) or time.sleep(min(s, .003)))):
            p = mock.patch.object(o, n, f); p.start(); self.addCleanup(p.stop)
        real = jobs.until; p = mock.patch.object(jobs, "until", lambda t, a, c, patience, every=.12, first=None: real(t, a, c, min(patience, PATIENCE), every, first)); p.start(); self.addCleanup(p.stop); return w
    def go(self, rows, count=None, account="Asha", stop_after=None, **kind):
        w = self.world(rows, **kind); s = jobs.Sheet.find(); todo, who, tick = jobs.requests(s, count, account, today=DAY); self.said = []
        self.j = jobs.Job(s, todo, tick, jobs.Connect(s, who), "requests", lambda: False, self.said.append); self.j.thread.join(20); return w
    def test_sends_and_ticks_each_row(self):
        w = self.go([row("Lena Fischer"), row("Omar Haddad"), row("Other Person", who="Ravi")], Omar="direct"); self.assertEqual(w.sent, ["Lena Fischer", "Omar Haddad"]); self.assertEqual(w.ticked(), w.sent)
        self.assertEqual(w.tabs, [URL]); self.assertEqual(self.said, ["Finished. 2 done."]); self.assertFalse([c for c in w.clicked if "Paul" in c or c.startswith(("Pending", "Block"))])
    def test_pending_counts_but_is_never_withdrawn(self):
        w = self.go([row("Lena Fischer")], Lena="pending"); self.assertEqual((w.sent, w.ticked()), ([], ["Lena Fischer"])); self.assertFalse([c for c in w.clicked if "withdraw" in c])
    def test_already_connected_is_skipped_unticked_and_remembered(self):
        w = self.go([row("Lena Fischer"), row("Omar Haddad")], Lena="friend"); self.assertEqual(w.ticked(), ["Omar Haddad"]); self.assertIn("already connected", self.said[0]); self.assertEqual(len(jobs.stored()["skipped"]), 1)
    def test_limit_stops_everything(self):
        w = self.go([row("Lena Fischer"), row("Omar Haddad"), row("Nina Costa")], Omar="limit"); self.assertEqual(w.ticked(), ["Lena Fischer"]); self.assertEqual(len(w.opened), 2); self.assertIn("weekly invitation limit", self.said[0])
    def test_security_check_stops(self):
        w = self.go([row("Lena Fischer"), row("Omar Haddad")], Lena="wall"); self.assertEqual(len(w.opened), 1); self.assertTrue(self.said[0].startswith("I stopped"))
    def test_unconfirmed_is_not_ticked(self): self.assertEqual(self.go([row("Lena Fischer")], Lena="lost").ticked(), [])
    def test_a_tick_that_does_not_stick_stops_the_job(self):
        w = self.world([row("Lena Fischer"), row("Omar Haddad")]); w.sticky = True; s = jobs.Sheet.find(); r, who, t = jobs.requests(s, None, "Asha", today=DAY); said = []; jobs.Job(s, r, t, jobs.Connect(s, who), "x", lambda: False, said.append).thread.join(20); self.assertEqual(w.sent, ["Lena Fischer"]); self.assertIn("isn't ticked", said[0])
    def test_never_types_an_address_into_a_cell(self):
        for miss, cell in ((1, "G2"), (2, "G2"), (99, "A1")):
            w = self.world([row("Lena Fischer")]); w.miss = miss; s = jobs.Sheet.find(); s.app = "Google Chrome"; before = [list(r) for r in w.t]
            if miss < 3: s.go("G2", None)
            else:
                with self.assertRaises(jobs.Halt): s.go("G2", None)
            self.assertEqual((w.t, w.cell, w.typed), (before, cell, None), miss)
    def test_wrong_account_or_person(self):
        w = self.world([row("Lena Fischer")]); w.me = "Ravi Kumar"; jobs.store(accounts={"Asha": ["Asha Rao"]}); s = jobs.Sheet.find(); r, who, t = jobs.requests(s, None, "Asha", today=DAY); said = []; jobs.Job(s, r, t, jobs.Connect(s, who), "x", lambda: False, said.append).thread.join(20); self.assertEqual(w.sent, []); self.assertIn("Ravi Kumar", said[0])
    def test_which_rows(self):
        rows = [row("A Done", "TRUE", at="2026-12-25 09:00:00"), row("B Later", plan="26 Dec 2026"), row("C Paused", nxt="Pause outreach"), row("D Due"), row("E Due")]; self.world(rows); s = jobs.Sheet.find()
        self.assertEqual([r["row"] for r in jobs.requests(s, None, "asha", today=DAY)[0]], [5, 6]); self.assertEqual(len(jobs.requests(s, 1, "Asha", False, today=DAY)[0]), 1); self.assertEqual(len(jobs.requests(s, 2, "Asha", True, today=DAY)[0]), 1)
        with self.assertRaises(jobs.Halt): jobs.requests(s, None, "Nobody", today=DAY)
    def test_stop_ends_it_at_once(self):
        w = self.world([row(f"P{i} Lee") for i in range(9)]); fast = w.type; actions.type_text = lambda *a: time.sleep(.03) or fast(*a); s = jobs.Sheet.find(); r, who, t = jobs.requests(s, None, "Asha", today=DAY); j = jobs.Job(s, r, t, jobs.Connect(s, who), "x", lambda: False, lambda m: None)
        while len(w.sent) < 2: time.sleep(.001)
        j.stop(); j.thread.join(2); self.assertFalse(j.thread.is_alive()); self.assertLess(len(w.sent), 9)
    def test_a_sheet_that_was_sorted_meanwhile(self):
        w = self.world([row("Lena Fischer"), row("Omar Haddad")]); s = jobs.Sheet.find(); r, who, t = jobs.requests(s, 1, "Asha", today=DAY); w.t[1], w.t[2] = w.t[2], w.t[1]; jobs.Job(s, r, t, jobs.Connect(s, who), "x", lambda: False, lambda m: None).thread.join(20); self.assertEqual(w.ticked(), ["Lena Fischer"])
    def test_any_other_job_over_rows(self):
        w = self.world([row("Lena Fischer"), row("Omar Haddad")]); s = jobs.Sheet.find(); did = []
        def step(do, x, st, c): did.append((do, x.get("url") or x.get("text"))); w.open(x["url"]) if do == "open_url" else None
        head, r, tick = jobs.matching(s, {"Sending account": "Asha"}, "Request sent?", 5, None); jobs.Job(s, r, tick, jobs.Each(s, head, [{"do": "open_url", "url": "{LinkedIn Profile URL}"}, {"do": "click", "text": "Save {First name}"}], step), "x", lambda: False, lambda m: None).thread.join(20)
        self.assertEqual(did[1], ("click", "Save Lena")); self.assertEqual(w.ticked(), ["Lena Fischer", "Omar Haddad"]); self.assertEqual(w.tabs, [URL])
    def test_by_voice_without_the_brain(self):
        self.world([row("Lena Fischer")]); j = daemon.Lucy(); j.get_brain = lambda cfg: None; j.brain = mock.Mock(due=[], hold=0, spec=["due", "hold"])
        with mock.patch.object(jobs, "due", lambda *a: True): j.handle({"text": "send all the connection requests from the Asha account", "source": "apple_speech"}); j.thread.join(5); j.repeat.thread.join(10)
        self.assertEqual(self.w.ticked(), ["Lena Fischer"]); self.assertEqual(j.brain.due, ["Finished. 1 done."])

Q = "click Send without a note"
class Questions(T.Base):
    def test_the_real_answers(self):
        for t, alt, want in (("should I click send without a note yes you have the full freedom to do and click things", "", "yes"), ("should I click send without a note yes", "", "yes"), ("should I click send without a note", "should I click send without a note? Yes", "yes"),
                             ("yes click it", "", "yes"), ("should I click send without a note", "", "echo"), ("should I click send without a note no", "", "no"), ("yes but not that one", "", None), ("send it to Priya instead", "", None)):
            got = intents.answer(t, Q, alt); self.assertEqual(got, want, t) if want else self.assertNotIn(got, ("yes", "no", "echo"), t)
        self.assertNotEqual(intents.answer("should I send that to Priya yes or no", "send that to Priya, yes or no"), "yes")
    def test_the_answer_reaches_the_question(self):
        for first in ("should I click delete this note yes you have the full freedom to do and click things", "yes click it"):
            did = []; j = daemon.Lucy(); actions.pending.ask("confirm", ("click delete this note", lambda c: did.append(1) or "Clicked.")); hud._said.update(text="Should I click delete this note?", end=time.monotonic())
            j.handle({"text": first, "alt": "", "kind": "final", "ear": True, "source": "apple_speech"}); j.thread.join(2); hud._said.update(text="", end=0); self.assertEqual(did, [1], first)
    def test_only_its_own_echo_changes_nothing(self):
        j = daemon.Lucy(); actions.pending.ask("confirm", ("click delete this note", lambda c: "x")); j.handle({"text": "should I click delete this note", "source": "apple_speech"}); self.assertEqual(actions.pending.kind, "confirm"); self.assertIsNone(j.thread)
    def test_invitations_are_not_messages(self):
        for l in ("Send without a note", "Invite Lena Fischer to connect", "Connect", "Follow Asha Rao", "Send invitation"): self.assertEqual(critical.needs_yes(l, "", "Button"), "", l)
        for l in ("Send", "Send now", "Pay now", "Delete", "Block Lena", "Log out", "Submit", "Withdraw"): self.assertTrue(critical.needs_yes(l, "", "Button"), l)
    def test_what_starts_the_job(self):
        for t, n in (("send 30 connection requests from the Asha account", 30), ("start sending the connection requests from the sheet", None), ("continue sending connection requests one by one", None), ("send thirty LinkedIn requests today", 30)): i = intents.parse(t); self.assertEqual((i or {}).get("kind"), "connect", t); self.assertEqual(i["count"], n, t)
        for t in ("did you send the connection requests", "send Lena a connection request", "how many connection requests are left", "stop sending connection requests", "accept all the connection requests", "send a message to all my leads"): self.assertNotEqual((intents.parse(t) or {}).get("kind"), "connect", t)
    def test_freedom_is_heard_but_not_instead_of_a_job(self):
        for t in ("you have the full freedom to do and click things", "don't ask me for permission again", "stop asking me questions"): self.assertEqual(intents.parse(t), {"kind": "free", "on": True}, t)
        self.assertNotEqual((intents.parse("open Notes without asking me") or {}).get("kind"), "free")

class ByTheBrain(M.Base):
    def test_needless_questions_are_refused(self):
        b = self.brain([("ask_user", {"question": "Shall I open it?"}), ("ask_user", {"question": "Shall I open it now?"}), "Opened."]); self.ask(b, "open my profile page"); self.assertEqual(sum("NOT ASKED" in r for r in self.a.results), 2)
    def test_a_job_with_messages_cannot_be_handed_over_silently(self):
        self.assertIn("for_each_row", {t["name"] for t in agent.TOOLS}); self.assertIn("connection_requests", {t["name"] for t in agent.TOOLS})

if __name__ == "__main__": unittest.main()
