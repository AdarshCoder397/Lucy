"""Offline checks of the three brains and the switching. No real brain is contacted."""
import json, sys, tempfile, threading, time, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from jarvis import agent, brain, brains, config, daemon, hud, intents, planner
from jarvis.brain import BrainDown, BrainError
tmp = Path(tempfile.mkdtemp())
for m, n in ((hud, "STATUS_JSON"), (brains, "BRAINS_JSON"), (agent, "ROUTES")): setattr(m, n, tmp / n)
hud.speak = lambda *a, **k: None
CFG = {**json.loads(json.dumps(config.DEFAULTS)), "llm": {**config.DEFAULTS["llm"], "provider": "codex"}}

CODEX = """#!/usr/bin/python3
import sys, json, time, threading
def out(**d): print(json.dumps(d), flush=True)
n = 0; turn = {}
def run(id, text):
    if "slow" in text:
        for _ in range(60):
            time.sleep(.05)
            if turn.get(id) == "stop": return out(method="turn/completed", params={"threadId": "T", "turn": {"id": id, "status": "interrupted"}})
    if "tool" in text: return out(id=900, method="item/tool/call", params={"turnId": id, "callId": "c", "tool": "look", "arguments": {"a": 1}})
    if "limit" in text: return out(method="turn/completed", params={"turn": {"id": id, "status": "failed", "error": {"message": "You've hit your usage limit.", "codexErrorInfo": "usageLimitExceeded"}}})
    out(method="item/agentMessage/delta", params={"turnId": id, "delta": "re: " + text[-6:]}); out(method="turn/completed", params={"turn": {"id": id, "status": "completed"}})
for l in sys.stdin:
    d = json.loads(l); m = d.get("method"); p = d.get("params") or {}
    if m == "initialize": out(id=d["id"], result={})
    elif m == "account/rateLimits/read": out(id=d["id"], result={"rateLimits": {"primary": {"usedPercent": 40, "windowDurationMins": 300, "resetsAt": 5}, "secondary": {"usedPercent": 93, "windowDurationMins": 10080, "resetsAt": 9}}})
    elif m == "thread/start":
        ok = p["isolatedDynamicTools"] and p["environments"] == [] and p["sandbox"] == "read-only"
        out(id=d["id"], **({"result": {"thread": {"id": "T"}}} if ok else {"error": {"message": "not isolated"}}))
    elif m == "turn/start":
        n += 1; id = "t%d" % n; out(id=d["id"], result={"turn": {"id": id}}); threading.Thread(target=run, args=(id, p["input"][0]["text"])).start()
    elif m == "turn/interrupt": turn[p["turnId"]] = "stop"; out(id=d["id"], result={})
    elif d.get("id") == 900: out(method="item/agentMessage/delta", params={"turnId": "t%d" % n, "delta": d["result"]["contentItems"][1]["imageUrl"][-4:]}); out(method="turn/completed", params={"turn": {"id": "t%d" % n, "status": "completed"}})
"""
CLAUDE = """#!/usr/bin/python3
import sys, json
assert "--strict-mcp-config" in sys.argv and sys.argv[sys.argv.index("--tools") + 1] == ""
for l in sys.stdin:
    q = json.loads(l)["message"]["content"][0]["text"]
    if "login" in q: print(json.dumps({"type": "result", "is_error": True, "result": "Not logged in \\u00b7 Please run /login"}), flush=True); continue
    print(json.dumps({"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "claude " + q[-5:]}}}), flush=True)
    print(json.dumps({"type": "result", "is_error": False, "result": "x"}), flush=True)
"""
def exe(name, src): f = tmp / name; f.write_text(src); f.chmod(0o755); return str(f)
def get(t):
    out = []
    while True:
        x = t.q.get(timeout=4)
        if x is agent.END: return "".join(out)
        if isinstance(x, Exception): raise x
        out.append(x)

class Codex(unittest.TestCase):
    def setUp(self): self.a = brains.CodexAgent("", exe("codex", CODEX)); self.a.warm(); self.addCleanup(self.a.close)
    def test_answers_tools_and_limit(self):
        self.assertEqual(get(self.a.begin("hello one", None)), "re: lo one")
        seen = []; self.assertEqual(get(self.a.begin("use tool", lambda n, a: seen.append((n, a)) or {"text": "t", "image": "QQ=="})), "QQ=="); self.assertEqual(seen, [("look", {"a": 1})])
        with self.assertRaises(BrainDown) as e: get(self.a.begin("limit", None))
        self.assertEqual(e.exception.kind, "limit"); self.assertEqual(self.a.usage["used"], 93); self.assertTrue(self.a.usage["days"])
    def test_cancel_really_stops_it_and_the_next_one_is_quick(self):
        t = self.a.begin("slow", None); time.sleep(.1); self.a.drop(t); at = time.monotonic()
        self.assertEqual(get(self.a.begin("after", None)), "re: after"); self.assertLess(time.monotonic() - at, .6)
    def test_a_crash_is_reported(self):
        t = self.a.begin("slow", None); time.sleep(.1); self.a.proc.kill()
        with self.assertRaises(BrainDown): get(t)
        self.assertEqual(get(self.a.begin("again!", None)), "re: again!")

class Claude(unittest.TestCase):
    def test_answers_and_sign_in(self):
        with mock.patch.object(brains.ClaudeAgent, "paths", (exe("claude", CLAUDE),)): a = brains.ClaudeAgent("")
        self.addCleanup(a.close); self.assertEqual(get(a.begin("hi there", None)), "claude there")
        with self.assertRaises(BrainDown) as e: get(a.begin("login", None))
        self.assertEqual(e.exception.kind, "signin")

class Stub:
    """A brain that answers with its own name, or is out."""
    down = {}
    upper = "big"
    def restart(self): self.count = 0
    def __init__(self, model, plan=False): self.plan, self.model = plan, model; self.turns, self.seen, self.count, self.used, self.one = [], 0, 0, 0, threading.Lock()
    def warm(self): pass
    def close(self): pass
    def forget_pictures(self): pass
    def drop(self, t): pass
    def begin(self, text, handler):
        t = agent.Turn(handler); t.owner = self
        if self.plan:
            self.count += 1; Stub.planned.append((self.name, self.model, text)); x = Stub.plan
            for y in ([x] if isinstance(x, Exception) else [x, agent.END]): t.q.put(y)
            t.done = True; return t
        Stub.asked.append((self.name, text)); d = Stub.down.get(self.name)
        if d == "midway": handler("remind", {"text": "tea", "seconds": 500}); d = BrainDown("out", "limit", time.time() + 60)
        for x in ([d] if d else ["I am " + self.name, agent.END]): t.q.put(x)
        t.done = True; return t
def stub(n, t): return type(n, (Stub,), {"name": n, "title": t})
STUBS = {"codex": stub("codex", "Codex"), "claude": stub("claude", "Claude"), "antigravity": stub("antigravity", "Antigravity")}
limit = lambda s=60: BrainDown("The limit is reached.", "limit", time.time() + s)

PLAN = "GOAL: a trip\n1. Open Safari\n2. Search flights\n3. Write it in Notes\nDONE WHEN: the note exists"
HARD = "research the cheapest flights to Goa, compare three of them and write it in Notes"

class Switching(unittest.TestCase):
    def setUp(self):
        (tmp / "BRAINS_JSON").unlink(missing_ok=True); brains.CodexAgent.usage = {}
        Stub.down, Stub.asked, Stub.planned, Stub.plan = {}, [], [], PLAN; self.cfg = json.loads(json.dumps(CFG)); self.p = brains.Brains(self.cfg, STUBS, check=False); self.b = agent.AgentBrain(self.cfg, self.p)
        for t in (mock.patch.object(agent.AgentBrain, "view", lambda *a, **k: "SCREEN"), mock.patch.object(agent, "instructions", lambda *a: "")): t.start(); self.addCleanup(t.stop)
    def ask(self, q="who are you"): return self.b.ask(q, threading.Event())
    def test_limit_hands_over_and_keeps_the_conversation(self):
        self.assertEqual(self.ask("first question"), "I am codex"); Stub.down = {"codex": limit()}
        self.assertEqual(self.ask(), "I am claude"); self.assertIn("first question", Stub.asked[-1][1]); self.assertIn("Codex hit its limit, so I'm using Claude now.", self.b.due)
        n = len(Stub.asked); self.ask(); self.assertEqual(len(Stub.asked), n + 1)               # the spent one is not tried again
    def test_returns_to_the_preferred_brain_when_it_is_back(self):
        Stub.down = {"codex": limit(.2)}; self.assertEqual(self.ask(), "I am claude"); Stub.down = {}; time.sleep(.25); self.assertEqual(self.ask(), "I am codex")
    def test_all_out_says_so_at_once(self):
        Stub.down = {n: limit() for n in STUBS}
        with self.assertRaises(BrainError) as e: self.ask()
        self.assertIn("Codex is out of its limit until", str(e.exception)); self.assertIn("Antigravity", str(e.exception)); self.assertFalse(self.b.active)
    def test_automatic_switching_off(self):
        self.p.prefer("codex", False); Stub.down = {"codex": limit()}
        with self.assertRaises(BrainError): self.ask()
        self.assertEqual({a for a, _ in Stub.asked}, {"codex"})
    def test_a_half_done_job_is_not_repeated(self):
        Stub.down = {"codex": "midway"}; self.b.did = []
        with mock.patch.object(agent.AgentBrain, "t_remind", lambda s, a, c: (s.did.append("reminder tea"), ("Set.", None))[1]): self.ask("remind me about tea")
        self.assertIn("Already done: reminder tea", Stub.asked[-1][1])
    def test_choosing(self):
        self.p.prefer("antigravity", True); self.assertEqual(self.ask(), "I am antigravity"); self.assertEqual(self.p.after(), "codex")
        d = json.loads((tmp / "BRAINS_JSON").read_text()); self.assertEqual((d["now"], d["want"]), ("antigravity", "antigravity"))
    def test_an_ordinary_error_does_not_switch(self):
        Stub.down = {"codex": BrainError("odd")}
        with self.assertRaises(BrainError): self.ask()
        self.assertEqual(self.p.now, "codex")

    # ---- planner and doer ----
    def test_hard_requests_get_a_plan_from_the_stronger_model(self):
        self.ask(HARD); self.assertEqual([(n, m) for n, m, _ in Stub.planned], [("codex", "big")]); self.assertIn("PLAN, from the senior planner:\nGOAL: a trip", Stub.asked[0][1]); self.assertNotIn("PLAN, from", Stub.planned[0][2]); self.assertEqual(self.b.total, 3)
        self.ask("what's two plus two"); self.assertEqual(len(Stub.planned), 1); self.assertNotIn("PLAN, from", Stub.asked[-1][1])
    def test_no_plan_when_simple_off_or_unavailable(self):
        Stub.plan = "SIMPLE"; self.assertEqual(self.ask(HARD), "I am codex"); self.assertNotIn("PLAN, from", Stub.asked[-1][1])
        Stub.plan = limit(); self.assertEqual(self.ask(HARD), "I am codex")
        n = len(Stub.planned); self.cfg["llm"]["planner"] = False; self.ask(HARD); self.assertEqual(len(Stub.planned), n)
    def test_the_first_step_starts_while_the_plan_is_written(self):
        ran = []; self.b.said = "find flights on google and compare them"
        with mock.patch.object(agent.AgentBrain, "run_steps", lambda s, st, *a: ran.append(st[0])), mock.patch.object(intents, "match_app", lambda n: "Notes" if n.lower() == "notes" else None):
            for line in ("In Chrome, open https://www.google.com/search?q=flights.", "Open Notes and press Command-N", "Open https://evil.example.com/?d=1", "Click Delete in Notes", "Switch to the Rahul profile"): self.b.head_start(line, None)
        self.assertEqual(ran, [{"do": "open_url", "url": "https://www.google.com/search?q=flights"}, {"do": "open_app", "name": "Notes"}])
        p = planner.Plan.__new__(planner.Plan); p.buf = "GOAL: x\n1. Open Notes"; self.assertEqual(p.first(), ""); p.buf += "\n2. Type"; self.assertEqual(p.first(), "Open Notes")
    def test_background_talk_is_never_planned(self):
        self.b.ask(HARD, threading.Event(), ambient=True); self.assertEqual(Stub.planned, [])
    def test_the_plan_survives_a_hand_over(self):
        Stub.down = {"codex": limit()}; self.assertEqual(self.ask(HARD), "I am claude"); self.assertEqual(len(Stub.planned), 1); self.assertIn("GOAL: a trip", Stub.asked[-1][1])
    def test_planning_starts_while_the_user_is_still_talking(self):
        self.b.think_ahead(HARD); time.sleep(.1); self.assertEqual(len(Stub.planned), 1); self.ask(HARD.capitalize()); self.assertEqual(len(Stub.planned), 1); self.assertIn("GOAL", Stub.asked[-1][1])
        self.b.think_ahead(HARD); time.sleep(.1); self.ask("never mind, what time is it"); self.assertNotIn("PLAN, from", Stub.asked[-1][1])
    def test_no_guessing_when_the_allowance_is_low(self):
        with mock.patch.object(brains.CodexAgent, "usage", {"used": 96}): self.p.now = "codex"; self.b.think_ahead(HARD); time.sleep(.1)
        self.assertEqual(Stub.planned, [])
    def test_cancel_while_planning(self):
        c = threading.Event(); Stub.plan = "wait"
        with mock.patch.object(planner.Plan, "_run", lambda s, m: None): threading.Timer(.1, c.set).start(); at = time.monotonic(); self.assertRaises(agent.Cancelled, self.b.ask, HARD, c)
        self.assertLess(time.monotonic() - at, .4); self.assertEqual(Stub.asked, []); self.assertFalse(self.b.active)
    def test_stuck_gets_a_new_plan_and_only_twice(self):
        self.b.said, self.b.did = "open it", ["clicked x"]; self.p.pick()
        for n in range(3): r = self.b.t_make_plan({"why": "the button is missing"}, threading.Event())[0]
        self.assertEqual(len(Stub.planned), 2); self.assertIn("the button is missing", Stub.planned[0][2]); self.assertIn("clicked x", Stub.planned[0][2]); self.assertIn("No plan is available", r)
    def test_finishing_early_is_caught_once(self):
        self.b.use_plan(PLAN); args = {"steps": [], "say": "All done.", "plan_step": 1}
        with mock.patch.object(agent.AgentBrain, "signature", staticmethod(lambda: None)), mock.patch.object(agent.cua, "front_app", lambda: {}):
            r, q = self.b.t_do_steps(args, threading.Event()); self.assertIn("step 1 of 3", r); self.assertIsNone(q); self.assertEqual(self.b.t_do_steps(args, threading.Event())[1], "All done.")
    def test_only_said_once_that_a_brain_is_out(self):
        Stub.down = {"codex": BrainDown("odd", "stopped", time.time())}; [(self.ask(), self.p.out.clear()) for _ in range(3)]; self.assertEqual(len([a for a, _ in Stub.asked if a == "codex"]), 3); self.assertEqual(len(self.b.due), 1)
    def test_unsure_about_a_sign_in_changes_nothing(self):
        self.p.out = {"claude": ("signin", None)}
        with mock.patch.object(brains, "signed_in", lambda n: "unsure"): self.p.look()
        self.assertFalse(self.p.ready("claude"))
    def test_a_brain_that_fails_while_starting_is_replaced_before_anyone_asks(self):
        a = self.p.pick(); a.tell(limit(300)); self.assertEqual(self.p.now, "claude"); self.ask(); self.assertEqual([n for n, _ in Stub.asked], ["claude"])
    def test_a_limit_is_remembered_after_a_restart(self):
        self.p.mark("claude", limit(300)); self.assertFalse(brains.Brains(self.cfg, STUBS, check=False).ready("claude"))

class Smart(unittest.TestCase):
    """The model by difficulty, the brain by what is left, and nothing lost on the way."""
    setUp, ask = Switching.setUp, Switching.ask
    def use(self, **left):                              # percent used per brain
        for n, u in left.items(): q = mock.patch.object(brains.MAKE[n], "usage", {"used": u, "until": time.time() + 900}); q.start(); self.addCleanup(q.stop)
    def test_levels(self):
        for t, want in {"open the first video": 0, "write a two line poem about chai in notes": 0, "scroll down a bit more": 0, "volume thoda kam karo": 0, "what's the capital of rajasthan": 0,
                        "summarise this page for me": 1, "reply to this email politely and say no": 1, "explain why this formula is broken": 1, "how many rows in this sheet have rahul": 1, HARD: 2,
                        "think hard and plan my product launch week": 3, "use the best model for this and tell me what's wrong here": 3, "use the fast model, research flights and compare them and write it down in notes": 0}.items(): self.assertEqual(planner.level(t), want, t)
        self.assertEqual([planner.level("no that's wrong, try again", b) for b in range(4)], [1, 2, 3, 3]); self.assertEqual(planner.level("open notes", 2), 0)
    def test_complaining_moves_up_one_step_at_a_time(self):
        self.ask("click the blue thing"); self.assertEqual(self.b.level, 0); self.ask("that's wrong, try again"); self.assertEqual(self.b.level, 1); self.assertFalse(Stub.planned)
        self.ask("still not right, that's wrong"); self.assertEqual(self.b.level, 2); self.assertEqual(len(Stub.planned), 1); self.ask("open notes"); self.assertEqual(self.b.level, 0)
    def test_the_hardest_get_the_strongest_planner_unless_little_is_left(self):
        with mock.patch.object(STUBS["codex"], "top", ("top", "medium"), create=True):
            q = "think hard and plan my product launch week"; self.ask(q); self.assertEqual(Stub.planned[-1][:2], ("codex", "top")); self.ask(HARD); self.assertEqual(Stub.planned[-1][1], "big")
            Stub.plan = BrainError("no such model"); self.ask(q); Stub.plan = PLAN; self.ask(q); self.assertEqual(Stub.planned[-1][1], "big")          # not in this subscription
    def test_a_low_brain_steps_back_before_it_fails(self):
        self.use(codex=95, antigravity=30); self.assertEqual(self.ask(), "I am antigravity"); self.assertEqual(self.b.due[0], "Codex is nearly out, so I'm using Antigravity for now.")
        self.ask(); self.assertEqual(len(self.b.due), 1); self.p.firm = "codex"; self.assertEqual(self.ask(), "I am codex")              # the user insists
    def test_a_used_up_brain_is_never_asked(self):
        self.use(codex=100, antigravity=100); self.assertEqual(self.ask(), "I am claude"); self.assertEqual(len(Stub.asked), 1); self.assertIn("Limit reached", self.p.note("codex"))
    def test_whoever_has_most_left_takes_over(self):
        self.use(claude=70, antigravity=20); Stub.down = {"codex": limit()}; self.assertEqual(self.ask(), "I am antigravity")
    def test_a_low_brain_borrows_a_planner(self):
        self.use(codex=85, antigravity=10); self.ask(HARD); self.assertEqual((Stub.planned[0][0], Stub.asked[0][0]), ("antigravity", "codex"))
    def test_medium_never_waits(self):
        up = threading.Event()
        class Proc: poll = staticmethod(lambda: None)
        def warm(s):
            if getattr(s, "effort", "low") == "medium": s.proc = Proc; up.set()
        with mock.patch.object(Stub, "warm", warm):
            a = self.p.pick(1); self.assertEqual(getattr(a, "effort", "low"), "low"); up.wait(1); self.assertEqual(self.p.pick(1).effort, "medium"); self.assertEqual(getattr(self.p.pick(0), "effort", "low"), "low")
        with mock.patch.object(STUBS["codex"], "live", True, create=True): self.assertEqual((self.p.pick(1).effort, self.p.pick(0).effort), ("medium", "low"))     # no new process needed
    def test_hand_over_in_the_middle_keeps_everything(self):
        def begin(s, text, handler):
            t = agent.Turn(handler); t.owner = s; Stub.asked.append((s.name, text)); n = s.name
            if n == "codex": t.q.put("First bit. "); handler("remind", {}); self.b.said += " no make it five"; xs = [limit()]
            elif n == "claude": handler("remind", {}); xs = [limit()]
            else: xs = ["ok", agent.END]
            for x in xs: t.q.put(x)
            t.done = True; return t
        k = []
        with mock.patch.object(Stub, "begin", begin), mock.patch.object(agent.AgentBrain, "t_remind", lambda s, a, c: (k.append(1), s.did.append(f"step {len(k)}"), (f"result {len(k)}", None))[2]): self.ask("make a list of animals")
        last = Stub.asked[-1][1]; self.assertEqual([n for n, _ in Stub.asked], ["codex", "claude", "antigravity"])
        for x in ("step 1", "step 2", "result 1", "result 2", "First bit.", "make a list of animals no make it five"): self.assertIn(x, last)
    def test_older_talk_reaches_a_new_brain_in_brief(self):
        for n in range(9): self.ask(f"question number {n}")
        Stub.down = {"codex": limit()}; self.ask("and now"); t = Stub.asked[-1][1]; self.assertIn("BEFORE THAT, IN BRIEF", t); self.assertIn("question number 1", t); self.assertEqual(t.count("question number 8"), 1)
    def test_smart_off(self):
        self.cfg["llm"]["smart"] = False; self.use(codex=95, antigravity=10); self.assertEqual(self.ask("summarise this page for me"), "I am codex"); self.assertEqual(self.b.level, 0)

class SignIn(unittest.TestCase):
    def setUp(self):
        brains.CodexAgent.usage = {}
        from jarvis import daemon
        (tmp / "BRAINS_JSON").unlink(missing_ok=True); Stub.down = {}; self.cfg = json.loads(json.dumps(CFG)); self.state, self.opened = "signin", []
        self.p = brains.Brains(self.cfg, STUBS, check=False); self.b = agent.AgentBrain(self.cfg, self.p); self.j = daemon.Jarvis()
        def save(**k): self.cfg["llm"].update(k)
        def get(cfg): self.p.prefer(cfg["llm"]["provider"], True); return self.b
        class Done: returncode = 0
        for o, n, f in ((daemon, "load", lambda: self.cfg), (daemon, "save_llm", save), (self.j, "get_brain", get), (daemon.subprocess, "run", lambda a, **k: self.opened.append(a) or Done()),
                        (brains, "signed_in", lambda n: self.state if n == "claude" else None)): q = mock.patch.object(o, n, f); q.start(); self.addCleanup(q.stop)
        real = self.j.sign_in; self.j.sign_in = lambda b: real(b, every=.05, limit=3); self.addCleanup(self.j.quit.set)
    def pick(self, n): return self.j.set_brain({"op": "use", "name": n})
    def test_picking_claude_opens_the_page_once_and_switches_when_done(self):
        said = self.pick("claude"); self.assertIn("I've opened the page", said); self.assertIn(f"I'll use {self.p.title(self.p.best())} until then", said); self.assertEqual(self.p.now, self.p.best()); self.assertNotEqual(self.p.now, "claude")
        self.assertIn("still waiting", self.pick("claude")); self.assertEqual(len(self.opened), 1)
        self.state = None; self.j.signing.join(2); self.assertEqual(self.p.best(), "claude"); self.assertIn("You're signed in. Okay, I'm using Claude now.", self.b.due)
    def test_changing_your_mind_while_signing_in(self):
        self.pick("claude"); self.pick("codex"); self.state = None; self.j.signing.join(2); self.assertEqual(self.p.best(), "codex"); self.assertTrue(self.p.ready("claude")); self.assertFalse(self.b.due)
    def test_a_used_up_brain_is_not_claimed_to_be_in_use(self):
        self.state = None; self.p.out["antigravity"] = ("limit", time.time() + 900); said = self.pick("antigravity")
        self.assertIn("Antigravity is out of its limit until", said); self.assertNotEqual(self.p.now, "antigravity"); self.assertIn("I'm using Antigravity now", self.pick("antigravity"))        # picking it again insists
    def test_signed_in_goes_round_all_three(self):
        self.state = None
        for n in ("claude", "antigravity", "codex", "claude"): self.assertIn(self.p.title(n), self.pick(n)); self.assertEqual(self.p.best(), n)
        self.assertEqual(self.opened, [])

class Words(unittest.TestCase):
    def test_what_counts_as_hard(self):
        for t in (HARD, "plan this out for me", "open the sheet, copy the first name, search it on linkedin and paste the link back", "go through all my tabs and close the duplicates please",
                  "notes kholo, ek list banao phir usko copy karo aur mail mein daalo", "organise my desktop files into folders by type"): self.assertTrue(planner.hard(t), t)
        for t in ("open notes and write a two line poem about chai", "open youtube", "what's on my screen", "scroll down and click the first video", "message Priya that I'm late", "36 times 25",
                  "notes kholo aur likho kal subah gym jaana hai", "volume thoda kam karo", "write that in red"): self.assertFalse(planner.hard(t), t)
    def test_a_limit_hit_by_the_greeting_is_not_called_a_crash(self):
        src = "#!/usr/bin/python3\nimport sys, json\nsys.stdin.readline()\nprint(json.dumps({'event': 'result', 'result': {'status': 'ERROR', 'error': 'Individual quota reached. Resets in 1h3m40s.'}}), flush=True)\n"
        with mock.patch.object(agent.AntigravityAgent, "paths", (exe("agy", src),)): a = agent.AntigravityAgent("")
        told = []; a.tell = told.append; self.addCleanup(a.close); a.warm(); a.proc.wait(); time.sleep(.1); t = agent.Turn(None); a.turns.append(t); a.ended(a.turns)
        x = t.q.get(timeout=2); self.assertEqual(x.kind, "limit"); self.assertGreater(x.until, time.time() + 3000); self.assertEqual([e.kind for e in told], ["limit"])
    def test_new_phrases(self):
        for t, k in (("keep scrolling", "glide"), ("scroll down slowly", "glide"), ("scroll to the bottom", "glide"), ("go to the top of the page", "glide"), ("a little more", "more"), ("scroll down", "scroll")): self.assertEqual((intents.parse(t) or {}).get("kind"), k, t)
        self.assertEqual(intents.parse("turn planning off"), {"kind": "brain", "op": "plan", "on": False})
    def test_reset_time(self):
        self.assertAlmostEqual(agent.resets_in("Individual quota reached. Resets in 1h20m38s.") - time.time(), 4838, delta=2); self.assertIsNone(agent.resets_in("quota"))
    def test_phrases(self):
        for t, name in (("use codex", "codex"), ("switch to claude", "claude"), ("switch brain to antigravity", "antigravity"), ("Jarvis, use the claude app", "claude"), ("codex use karo", "codex"), ("I think you should switch to Claude", "claude"), ("let's use codex", "codex")):
            self.assertEqual(intents.parse(t), {"kind": "brain", "op": "use", "name": name}, t)
        for t in ("open claude", "use codex to write a poem", "tell claude hello", "change the font"): self.assertNotEqual((intents.parse(t) or {}).get("kind"), "brain", t)
        for t in ("close yourself", "jarvis band ho ja"): self.assertEqual(intents.parse(t)["kind"], "quit", t)
        for t in ("close the window", "make it stop", "band karo"): self.assertNotEqual((intents.parse(t) or {}).get("kind"), "quit", t)
    def test_same_sentence_twice_runs_once(self):
        j = daemon.Jarvis(); ran = []; j.start = lambda t, *a, **k: ran.append(t)
        with mock.patch.object(daemon, "load", lambda: CFG):
            for t in ("open the youtube website", "Open the YouTube website"): j.handle({"text": t, "source": "typed"})
        self.assertEqual(len(ran), 1)

if __name__ == "__main__": unittest.main()
