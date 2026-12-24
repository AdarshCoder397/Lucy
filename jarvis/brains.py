"""Codex, Claude and Antigravity as interchangeable brains, and the switch between them.

Each one is the vendor's own program with the user's own sign-in, running its own agent loop. All get the same Jarvis tools and
nothing else, so every step passes the same safety checks whichever brain is thinking. Sign-in details are never read here.
"""
from __future__ import annotations
import collections, json, os, queue, re, shutil, subprocess, tempfile, threading, time
from . import planner as plans
from .agent import END, INTRO, AntigravityAgent, Pool, Turn
from .brain import BrainDown, BrainError
from .config import BRAINS_JSON, write_atomic
from .mcp_tools import TOOLS, content
from .planner import PLANNER

class CodexAgent:
    """Codex's app server, the interface OpenAI provides for other programs, using the ChatGPT app's own sign-in."""
    name, title, default, upper = "codex", "Codex", "gpt-6-luna", "gpt-6.2-sol"
    top, effort, live = ("gpt-6.3-astra", "medium"), "low", True
    paths = ("/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex", "/Applications/Codex.app/Contents/Resources/codex", "~/.local/bin/codex", "/opt/homebrew/bin/codex")
    usage = {}                       # shared by both conversations: {"used": worst percent, "week": percent, "until": epoch}
    windows = {}
    def __init__(self, model, bin=None, plan=False):
        self.plan = plan
        self.bin = bin or next((b for b in map(os.path.expanduser, self.paths) if os.access(b, os.X_OK)), None)
        if not self.bin: raise BrainDown("Codex isn't installed.", "missing")
        self.model, self.lock, self.closed, self.one = model or self.default, threading.RLock(), False, threading.Lock()
        self.proc, self.thread, self.turns, self.count, self.used, self.seen = None, None, collections.deque(), 0, time.monotonic(), 0
        self.out, self.n, self.waiting, self.dir = threading.Lock(), 0, {}, tempfile.mkdtemp(prefix="jarvis-codex-")
    @classmethod
    def measure(cls):
        """Read what is left without starting a conversation. It costs nothing."""
        exe = next((b for b in map(os.path.expanduser, cls.paths) if os.access(b, os.X_OK)), None)
        if not exe: return
        p = subprocess.Popen([exe, "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, cwd=tempfile.gettempdir()); stop = threading.Timer(12, p.kill); stop.start()
        try:
            for d in ({"id": 1, "method": "initialize", "params": {"clientInfo": {"name": "jarvis", "title": "Jarvis", "version": "8"}}}, {"method": "initialized"}, {"id": 2, "method": "account/rateLimits/read", "params": {}}): p.stdin.write(json.dumps(d) + "\n")
            p.stdin.flush()
            for line in p.stdout:
                d = json.loads(line)
                if d.get("id") == 2: cls._limits((d.get("result") or {}).get("rateLimits")); break
        finally: stop.cancel(); p.kill(); p.wait()
    # ---- messages ----
    def _put(self, d):
        with self.out: self.proc.stdin.write(json.dumps(d) + "\n"); self.proc.stdin.flush()
    def _send(self, method, params, then=None):
        with self.out: self.n += 1; n = self.n
        if then: self.waiting[n] = then
        self._put({"id": n, "method": method, "params": params}); return n
    def _call(self, method, params, timeout=12):
        q = queue.Queue(); self._send(method, params, q.put)
        try: d = q.get(timeout=timeout)
        except queue.Empty: raise BrainDown("Codex isn't responding.", "stopped", time.time() + 120)
        if "error" in d: raise self.problem(d["error"])
        return d["result"]
    def problem(self, e):
        info, msg = e.get("codexErrorInfo"), str(e.get("message") or e); print("codex:", str(info), msg[:300], flush=True); low = msg.lower()
        if info == "unauthorized" or "log in" in low or "sign in" in low: return BrainDown("Codex needs you to sign in to the ChatGPT app.", "signin")
        if info in ("usageLimitExceeded", "rateLimitExceeded") or "usage limit" in low: return BrainDown("Codex's usage limit is reached.", "limit", CodexAgent.usage.get("until"))
        return BrainError("Codex couldn't do that.")
    # ---- the process and one conversation ----
    def warm(self):
        with self.lock:
            if self.closed or (self.proc and self.proc.poll() is None and self.thread): return
            if self.proc: self.proc.kill(); self.proc.wait()
            self.proc = subprocess.Popen([self.bin, "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, cwd=self.dir)
            self.turns, self.waiting, self.thread = collections.deque(), {}, None
            threading.Thread(target=self._read, args=(self.proc, self.turns), daemon=True).start()
            try:
                self._call("initialize", {"clientInfo": {"name": "jarvis", "title": "Jarvis", "version": "7"}, "capabilities": {"experimentalApi": True}})
                self._put({"method": "initialized"})
                self._send("account/rateLimits/read", {}, lambda d: self._limits((d.get("result") or {}).get("rateLimits")))
                self._fresh()
            except (OSError, ValueError): raise BrainDown("Codex stopped unexpectedly.", "stopped", time.time() + 120)
    def _fresh(self):
        # Isolated: none of Codex's own tools, connected services, saved instructions or access to files. Only the tools listed here.
        r = self._call("thread/start", {"model": self.model, "ephemeral": True, "isolatedDynamicTools": True, "environments": [], "sandbox": "read-only", "approvalPolicy": "never",
                       "baseInstructions": PLANNER if self.plan else INTRO, "developerInstructions": "Reply with the plan only." if self.plan else "Act only through the Jarvis tools. Put opening the app and everything after it into one do_steps call, with your closing sentence in say.", "dynamicTools": [] if self.plan else [{"type": "function", **t} for t in TOOLS]})
        self.thread = r["thread"]["id"]; self.count = 0
    @staticmethod
    def _limits(r):
        CodexAgent.windows.update({k: r[k] for k in ("primary", "secondary") if (r or {}).get(k)}); w = list(CodexAgent.windows.values())      # an update may name only one
        if not w: return
        full = [x.get("resetsAt") or 0 for x in w if x.get("usedPercent", 0) >= 100]; worst = max(w, key=lambda x: x.get("usedPercent", 0))
        CodexAgent.usage = {"used": worst["usedPercent"], "days": (worst.get("windowDurationMins") or 0) >= 1440, "until": max(full) if full else worst.get("resetsAt")}
    def _read(self, proc, turns):
        for line in proc.stdout:
            try: d = json.loads(line)
            except ValueError: continue
            m, p = d.get("method"), d.get("params") or {}
            if m is None:
                f = self.waiting.pop(d.get("id"), None)
                if f: f(d)
                continue
            if m == "account/rateLimits/updated": self._limits(p.get("rateLimits")); continue
            if "id" in d:
                if m == "item/tool/call": threading.Thread(target=self._tool, args=(d["id"], p, turns), daemon=True).start()
                else: self._put({"id": d["id"], "error": {"code": -32601, "message": "Not available"}})
                continue
            t = next((t for t in turns if t.id == (p.get("turnId") or (p.get("turn") or {}).get("id"))), None)
            if not t: continue
            if m == "item/agentMessage/delta": t.q.put(p.get("delta") or "")
            elif m == "turn/completed":
                e = p["turn"].get("error"); self._end(turns, t, self.problem(e) if e else END)
        for f in list(self.waiting.values()): f({"error": {"message": "stopped"}})
        while turns: self._end(turns, turns[0], BrainDown("Codex stopped unexpectedly.", "stopped", time.time() + 120))
    @staticmethod
    def _end(turns, t, x):
        try: turns.remove(t)
        except ValueError: return
        t.done = True; t.q.put(x); t.over.set()
    def _tool(self, rid, p, turns):
        t = next((t for t in turns if t.id == p.get("turnId")), None); a = p.get("arguments")
        with self.one:
            h = t.handler if t else None
            res = h(str(p.get("tool")), a if isinstance(a, dict) else {}) if h else "Refused: this request was cancelled. Stop now and reply with nothing."
        out = [{"type": "inputText", "text": c["text"]} if c["type"] == "text" else {"type": "inputImage", "imageUrl": "data:image/jpeg;base64," + c["data"]} for c in content(res)]
        try: self._put({"id": rid, "result": {"success": True, "contentItems": out}})
        except (OSError, ValueError): pass
    def begin(self, text, handler):
        with self.lock:
            self.warm(); t = Turn(handler); t.owner, t.id, t.over = self, None, threading.Event()
            for old in list(self.turns):
                if not old.over.wait(2): self.restart(); break          # a cancelled turn that won't end
            self.turns.append(t); turns = self.turns
            def started(d):
                if "error" in d: self._end(turns, t, self.problem(d["error"])); return
                t.id = d["result"]["turn"]["id"]
                if t.dropped: self._interrupt(t)
            args = {"threadId": self.thread, "input": [{"type": "text", "text": text}], "effort": self.effort}
            if 0 < self.usage.get("used", 100) < 80: args["serviceTier"] = "priority"        # quicker, but uses the allowance faster, so not when it is running low
            else: args["serviceTier"] = None
            try: self._send("turn/start", args, started)
            except (OSError, ValueError): self._end(turns, t, BrainDown("Codex stopped unexpectedly.", "stopped", time.time() + 120))
            self.count += 1; self.used = time.monotonic(); return t
    def _interrupt(self, t):
        try: self._send("turn/interrupt", {"threadId": self.thread, "turnId": t.id})
        except (OSError, ValueError): pass
    def drop(self, turn):
        """Cancel for real, so nothing more is thought about or paid for."""
        turn.handler, turn.dropped = None, time.monotonic()
        if turn.id and not turn.done: self._interrupt(turn)
    def forget_pictures(self): pass                  # nothing is saved: the conversation is never written to disk
    def restart(self):
        with self.lock:
            self.seen = 0
            if self.proc and self.proc.poll() is None and not self.turns:
                try: self._fresh(); return
                except BrainError: pass
            self.thread = None; self.warm()
    def close(self):
        with self.lock:
            self.closed = True
            if self.proc: self.proc.kill(); self.proc.wait()
        shutil.rmtree(self.dir, ignore_errors=True)

def clean_env(exe):
    keep = {k: os.environ[k] for k in ("HOME", "USER", "LOGNAME", "LANG", "TMPDIR") if k in os.environ}
    return {**keep, "PATH": os.path.dirname(exe) + ":/usr/bin:/bin", "ENABLE_TOOL_SEARCH": "false", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"}

class ClaudeAgent(AntigravityAgent):
    """Claude's official command with the user's own sign-in. The Claude desktop app itself can't be called by other programs."""
    name, title, default, upper, paths = "claude", "Claude", "claude-haiku-5-5", "claude-opus-5-6", ("/opt/homebrew/bin/claude", "~/.local/bin/claude", "/usr/local/bin/claude")
    top, usage = ("claude-opus-5-6", "medium"), {}
    @classmethod
    def measure(cls): pass                           # it only reports its limits along with an answer
    def command(self):
        return [self.bin, "-p", "--model", self.model, "--effort", self.effort, "--tools", "", "--strict-mcp-config", "--mcp-config", self.dir + "/work/.agents/mcp_config.json",
                "--allowed-tools", "mcp__jarvis", "--setting-sources", "", "--disable-slash-commands", "--no-session-persistence", "--input-format", "stream-json",
                "--output-format", "stream-json", "--include-partial-messages", "--verbose", "--system-prompt", self.intro]
    def env(self): return clean_env(self.bin)
    def greet(self): pass                            # the instructions are its system prompt, so no request is spent on them
    def message(self, text): return {"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": text}]}}
    def forget_pictures(self): pass
    def _read(self, proc, turns):
        for line in proc.stdout:
            try: d = json.loads(line)
            except ValueError: continue
            t, kind = turns[0] if turns else None, d.get("type")
            if t is None: continue
            if kind == "stream_event":
                x = (d["event"].get("delta") or {}).get("text")
                if x: t.q.put(x)
            elif kind == "rate_limit_event": self.limits(d.get("rate_limit_info") or {})
            elif kind == "result":
                turns.popleft(); t.done = True
                if not d.get("is_error"): t.q.put(END); continue
                e = str(d.get("result") or d.get("subtype")); print("claude:", e[:300], flush=True); low = e.lower()
                t.q.put(BrainDown("Claude needs you to sign in once.", "signin") if re.search(r"log ?in|sign ?in|authenticat|oauth|api key", low) else
                        BrainDown("Claude's usage limit is reached.", "limit", getattr(self, "until", None)) if "limit" in low else BrainError("Claude couldn't do that."))
        self.ended(turns)

def claude_limits(self, i):
    """What Claude says about its limit. How much is used is often left out, and the time may be in milliseconds."""
    at, used = i.get("resetsAt"), i.get("utilization"); self.until = at / 1000 if at and at > 1e11 else at
    if isinstance(used, (int, float)): ClaudeAgent.usage = {"used": round(used * 100 if used <= 1 else used), "until": self.until, "days": "seven" in str(i.get("rateLimitType"))}
ClaudeAgent.limits = claude_limits

MAKE = {"codex": CodexAgent, "claude": ClaudeAgent, "antigravity": AntigravityAgent}

def signed_in(name):
    """Ask the official command whether it is signed in. None if it can't say without spending a request."""
    cls = MAKE[name]; exe = next((b for b in map(os.path.expanduser, cls.paths) if os.access(b, os.X_OK)), None)
    if not exe: return "missing"
    cmd = {"codex": ["login", "status"], "claude": ["--setting-sources", "", "auth", "status"]}.get(name)      # checked the way Jarvis runs it: without the user's own Claude Code settings, which may point at another service
    if not cmd: return None
    try: r = subprocess.run([exe] + cmd, capture_output=True, text=True, timeout=12, stdin=subprocess.DEVNULL, env=clean_env(exe) if name == "claude" else None)
    except (OSError, subprocess.TimeoutExpired): return "unsure"
    return None if r.returncode == 0 and '"loggedIn": false' not in r.stdout else "signin"

def clock(t):
    s = time.strftime("%-I:%M %p", time.localtime(t)); return s if time.strftime("%j", time.localtime(t)) == time.strftime("%j") else time.strftime("%A ", time.localtime(t)) + s

class Brains:
    """The brain in use, the one the user prefers, and which are out for now. Hands over when one runs out and returns when it is back."""
    def __init__(self, cfg, make=None, check=True):
        self.cfg, self.make, self.lock = cfg, make or MAKE, threading.RLock()
        self.want, self.auto, self.now, self.pools, self.out = cfg["llm"]["provider"], cfg["llm"].get("auto_switch", True), cfg["llm"]["provider"], {}, {}
        self.deep, self.firm, self.trying, self.moved, self.measured, self.notop = {}, "", "", "", {}, set()
        self.thinker, self.noplan = None, {}         # the stronger model's conversation, and which brains can't plan for now
        try: self.out = {b["id"]: ("limit", b["until"]) for b in json.loads(BRAINS_JSON.read_text())["brains"] if b.get("until") and b["until"] > time.time() and b["id"] in self.make}
        except (OSError, ValueError, KeyError, TypeError): pass          # a limit reached before a restart still counts
        if check: threading.Thread(target=self.look, daemon=True).start()
        self.publish()
    def title(self, n): return self.make[n].title
    def look(self):
        """Find out who is signed in, so the menu is right and a hand-over never lands on a brain that can't answer."""
        for n in self.make:
            k = signed_in(n); old = self.out.get(n)
            if k == "unsure": continue
            if k: self.out[n] = (k, None)
            elif old and old[0] in ("signin", "missing"): self.out.pop(n, None)
        self.publish(); self.measure()
    # ---- what is left ----
    @property
    def smart(self): return self.cfg["llm"].get("smart", True)
    def left(self, n):
        """Percent of the allowance left, or None if that brain hasn't said."""
        u = getattr(MAKE.get(n), "usage", None)
        if not u: return None
        return 100 if u.get("until") and time.time() >= u["until"] else max(0, 100 - u["used"])
    def measure(self, every=0):
        """Read the real numbers, one brain after another, so running out is seen coming."""
        for n in self.make:
            if time.monotonic() - self.measured.get(n, -1e9) < every or self.out.get(n, ("",))[0] in ("signin", "missing"): continue
            self.measured[n] = time.monotonic()
            try: MAKE[n].measure()
            except Exception as e: print("limits:", n, type(e).__name__, flush=True); continue
            k, until = self.out.get(n, (None, None))
            if k == "limit" and (self.left(n) or 0) > 0 and MAKE[n] is not ClaudeAgent: self.out.pop(n, None)       # it is back early
        self.publish()
        if self.auto and self.now != self.best_or_now(): self.warm()
        elif self.auto and (self.left(self.now) or 100) <= 8: self.spare()
    def best_or_now(self):
        try: return self.best()
        except BrainError: return self.now
    def spare(self):
        """Nearly out: start the next brain now, so the hand-over costs no time."""
        n = next((n for n in self.order() if n != self.now and self.ready(n)), None)
        try:
            if n and self.make[n].__name__ == "CodexAgent": self.pool(n).agents[0].warm()       # the only one whose start costs nothing
        except BrainError: pass
    def ready(self, n):
        k, until = self.out.get(n, (None, None))
        if k and until and time.time() >= until: self.out.pop(n, None); return True
        if k is None and self.left(n) == 0 and self.trying != n: self.out[n] = ("limit", MAKE[n].usage.get("until")); return False      # known to be used up: don't waste time asking
        return k is None
    def order(self):
        """The user's choice first, then whoever has most left. A nearly spent choice steps back unless the user insisted on it."""
        if not self.auto: return [self.want]
        have = lambda n: 50 if self.left(n) is None else self.left(n)
        rest = sorted((n for n in self.make if n != self.want), key=lambda n: -have(n))
        if self.smart and self.firm != self.want and have(self.want) < 12:
            better = [n for n in rest if (self.left(n) or 0) >= 30 and self.out.get(n) is None]
            if better: return better + [self.want] + [n for n in rest if n not in better]
        return [self.want] + rest
    def pool(self, n):
        if n not in self.pools:
            m = self.model(n); self.pools[n] = Pool(lambda: self._new(n, m))
        return self.pools[n]
    def _new(self, n, m): a = self.make[n](m); a.tell = lambda e: self.failed_early(n, e); return a
    def failed_early(self, n, e):
        """A brain couldn't even start: get the next one ready now, rather than when the user is waiting."""
        with self.lock:
            if not self.ready(n): return
            self.mark(n, e); print(f"{n} is out ({e.kind}), found while starting", flush=True)
        if n == self.now and self.auto: self.warm()
    def use(self, n):
        if n != self.now:
            was = self.now; self.now = n
            for old in (self.pools.pop(was, None), self.deep.pop(was, None)):
                if old: threading.Thread(target=old.close, daemon=True).start()
            self.rest_planner(0)
        self.publish()
    # ---- the stronger model that plans harder requests ----
    def plan_with(self, level):
        """(brain, model, effort) for a plan of this level, or None if it isn't worth what little is left."""
        n = self.now
        if self.smart and self.auto and (100 if self.left(n) is None else self.left(n)) < 20:
            rich = [m for m in self.order() if m != n and self.ready(m) and (self.left(m) or 0) >= 30]
            if rich: n = rich[0]                              # the one doing the work is running low: let another plan
        have = 100 if self.left(n) is None else self.left(n)
        if self.smart and have < 10 and level < plans.HARDEST: return None
        cls = self.make[n]
        if self.smart and level >= plans.HARDEST and have >= 25 and n not in self.notop and getattr(cls, "top", None): return (n,) + cls.top
        return n, self.cfg["llm"].get("planners", {}).get(n) or cls.upper, "low"
    def no_top(self, a):
        """The strongest model didn't answer (not every plan includes it): use the normal planner from now on."""
        if a is not None and (a.model, getattr(a, "effort", "")) == getattr(self.make[a.name], "top", None): self.notop.add(a.name)
    def planner(self, level=plans.HARD):
        """The stronger model, ready for one plan, or None. Starting it costs nothing; only a plan does."""
        with self.lock:
            got, a = self.plan_with(level), self.thinker
            if got is None or self.noplan.get(got[0], 0) > time.time() or not self.cfg["llm"].get("planner", True): return None
            n, model, effort = got
            try:
                if a is not None and a.name == n and getattr(a, "live", False) and (a.model, a.effort) != (model, effort): a.model, a.effort = model, effort; a.restart()
                elif a is None or (a.name, a.model, getattr(a, "effort", "low")) != got:
                    if a: threading.Thread(target=a.close, daemon=True).start()
                    a = self.thinker = self.make[n](model, plan=True); a.effort = effort
                elif a.count: a.restart()                    # every plan starts clean, so it stays quick and small
                a.warm(); return a
            except BrainError as e: self.noplan[n] = time.time() + 600; print("planner:", e, flush=True); return None
    def rest_planner(self, after=600):
        """Close the planner when it hasn't been needed for a while: it frees about 100 MB."""
        with self.lock:
            a = self.thinker
            if a and not a.turns and time.monotonic() - a.used >= after: self.thinker = None; threading.Thread(target=a.close, daemon=True).start()
    def best(self):
        """The preferred brain if it can answer, otherwise the next one that can."""
        for n in self.order():
            if self.ready(n): return n
        raise BrainError(self.why())
    def why(self):
        bits = []
        for n in self.order():
            k, until = self.out.get(n, (None, None)); t = self.title(n)
            if k == "limit": bits.append(f"{t} is out of its limit" + (f" until {clock(until)}" if until else ""))
            elif k == "signin": bits.append(f"{t} needs you to sign in")
            elif k == "missing": bits.append(f"{t} isn't installed")
            elif k: bits.append(f"{t} stopped working")
        return "I can't think right now: " + ", and ".join(bits) + "." if bits else "I don't have a brain to use."
    def pick(self, level=plans.EASY):
        """The fast model for this request. Medium ones let it think longer, but never at the price of waiting for it to start."""
        with self.lock:
            while True:
                was, n = self.now, self.best(); self.use(n)
                if n != was and was == self.want and self.ready(was): self.moved = f"{self.title(was)} is nearly out, so I'm using {self.title(n)} for now."
                more = self.smart and level == plans.MEDIUM and (100 if self.left(n) is None else self.left(n)) >= 15
                try:
                    a = self.pool(n).pick()
                    if getattr(a, "live", False): a.effort = "medium" if more else "low"
                    elif more: a = self.deeper(n) or a
                    return a
                except BrainDown as e: self.mark(n, e)
    def deeper(self, n):
        """The fast model on medium effort, if it is up. If not, it is started for next time."""
        p = self.deep.get(n)
        if p is None:
            def make(): a = self._new(n, self.model(n)); a.effort = "medium"; return a
            p = self.deep[n] = Pool(make, 1)
        a = p.agents[0]; up = getattr(a, "proc", None)
        if up is not None and up.poll() is None and not a.turns: return a
        if up is None or up.poll() is not None: threading.Thread(target=self.start, args=(a,), daemon=True).start()
        return None
    @staticmethod
    def start(a):
        try: a.warm()
        except (BrainError, OSError) as e: print("medium:", e, flush=True)
    def rest_deep(self, after=600):
        """Close the medium one when it hasn't been needed for ten minutes."""
        with self.lock:
            for n, p in list(self.deep.items()):
                if not p.turns and time.monotonic() - p.agents[0].used >= after: self.deep.pop(n); threading.Thread(target=p.close, daemon=True).start()
    def model(self, n): return self.cfg["llm"].get("models", {}).get(n) or (self.cfg["llm"]["model"] if n == "antigravity" else "")
    def mark(self, n, e): self.out[n] = (e.kind, (e.until if e.until > time.time() else time.time() + 60) if e.until else (time.time() + 1800 if e.kind in ("limit", "stopped") else None)); self.pools.pop(n, None) if e.kind == "missing" else None; self.publish()
    def down(self, n, e):
        """A brain ran out in the middle of a request. Returns the name of the one taking over."""
        with self.lock:
            self.mark(n, e); print(f"{n} is out ({e.kind})", flush=True)
            if not self.auto and n == self.want: raise BrainError(str(e) + (f" It's back at {clock(e.until)}." if e.until else ""))
            new = self.best(); self.use(new); return self.title(new)
    def prefer(self, n, auto):
        with self.lock:
            if (n, auto) == (self.want, self.auto): return
            changed = n != self.want; self.want, self.auto = n, auto
            if changed and not self.spent(n): self.out.pop(n, None)            # chosen by the user: give it a try, unless its maker said when it is back
            self.use(n if changed and n not in self.out else self.now)
            if changed: threading.Thread(target=self.warm, daemon=True).start()
    def after(self):
        """The next brain in the list, skipping any that can't answer."""
        names = list(self.make); i = names.index(self.now); rest = names[i + 1:] + names[:i]
        return next((n for n in rest if self.ready(n)), rest[0])
    def spent(self, n):
        """When a used-up brain comes back, or None if it isn't known to be used up."""
        k, until = self.out.get(n, (None, None)); return until if k == "limit" and until and until > time.time() else None
    def stand_in(self):
        """Settle on whoever really answers while the chosen one can't, so the orb's menu shows the truth."""
        try: n = self.best()
        except BrainError: return ""
        with self.lock: self.use(n)
        self.publish(); return f" I'll use {self.title(n)} until then."
    def chosen(self, insist=False):
        self.firm, self.trying = self.want, self.want if insist else ""            # picked by name: use it down to the last percent
        until = None if insist else self.spent(self.want)
        if until: return f"{self.title(self.want)} is out of its limit until {clock(until)}." + self.stand_in()
        k = signed_in(self.want); k = None if k == "unsure" else k
        if k: self.out[self.want] = (k, None)
        else: self.out.pop(self.want, None); threading.Thread(target=self.warm, daemon=True).start()
        self.publish()
        if k == "signin": return "Claude needs a one-time sign in. Right-click me and choose Sign In to Claude." if self.want == "claude" else f"{self.title(self.want)} needs you to sign in first."
        return f"{self.title(self.want)} isn't installed." if k else f"Okay, I'm using {self.title(self.want)} now." + (f" Only about {self.left(self.want)} percent is left." if (self.left(self.want) or 100) < 12 else "")
    def describe(self):
        try: n = self.best()
        except BrainError as e: return str(e)
        u = self.left(n)
        return f"I'm using {self.title(n)}." + (" The fast model does the work, and the stronger one plans the hard things." if self.smart and self.cfg["llm"].get("planner", True) else "") + (f" About {u} percent of its limit is left." if u is not None else "")
    def note(self, n):
        k, until = self.out.get(n, (None, None))
        if k == "limit": return "Limit reached" + (f", back {clock(until)}" if until else "")
        if k: return {"signin": "Sign-in needed", "missing": "Not installed"}.get(k, "Not responding")
        u = self.left(n)
        return "Ready" if u is None else f"{u}% left" + (" this week" if MAKE[n].usage.get("days") else "")
    def recheck(self):
        """Once a minute: someone may have signed in, or a limit may have ended."""
        if any(k == "signin" for k, _ in self.out.values()): self.look()
        elif self.out: self.publish()
        self.measure(300)
    def publish(self):
        try: write_atomic(BRAINS_JSON, json.dumps({"now": self.now, "want": self.want, "auto": self.auto, "plan": self.cfg["llm"].get("planner", True), "brains": [{"until": (self.out.get(n) or (0, 0))[1] if (self.out.get(n) or ("",))[0] == "limit" else None, "id": n, "name": self.title(n), "note": self.note(n), "ready": self.ready(n)} for n in self.make]}))
        except OSError: pass
    @property
    def saving(self): return (100 if self.left(self.now) is None else self.left(self.now)) <= 25
    @property
    def agents(self): return [a for p in (self.pools.get(self.now), self.deep.get(self.now)) if p for a in p.agents]
    @property
    def turns(self): return [t for a in self.agents for t in a.turns]
    def warm(self):
        try:
            with self.lock: n = self.best(); self.use(n); p = self.pool(n)
            p.warm()
            for _ in range(40):                          # its remaining allowance arrives a moment later
                if n != "codex" or CodexAgent.usage: break
                time.sleep(.1)
        except BrainDown as e: self.mark(self.now, e)
        except BrainError as e: print(e, flush=True)
        self.publish()
    def close(self):
        for p in list(self.pools.values()) + list(self.deep.values()) + ([self.thinker] if self.thinker else []): p.close()
