"""The track record: what was asked, what Jarvis did, how long it took and whether it was right. Kept only on this Mac, in ~/.jarvis/activity.jsonl.

A request counts as gone wrong when Jarvis says so itself, when the user complains, or when they have to say the same thing again.
Requests about messages, passwords or money are counted, but their words are not kept.
"""
from __future__ import annotations
import json, os, re, threading, time
from . import learn
from .config import CFG_DIR

MOST = 1200
_words = lambda t: set(learn.key(t).split())
def alike(a, b):
    a, b = _words(a), _words(b); return len(a & b) / max(1, len(a | b))

class Record:
    def __init__(self, path=None):
        self.path, self.lock, self.rows = path or CFG_DIR / "activity.jsonl", threading.RLock(), []
        try:
            for l in self.path.read_text().splitlines()[-MOST:]:
                try: d = json.loads(l)
                except ValueError: continue
                if isinstance(d, dict) and "at" in d: self.rows.append(d)
        except OSError: pass
    def save(self):
        with self.lock:
            self.rows = self.rows[-MOST:]
            try:
                self.path.parent.mkdir(mode=0o700, exist_ok=True); tmp = self.path.with_name(self.path.name + ".tmp")
                with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f: f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in self.rows)
                os.replace(tmp, self.path)
            except OSError as e: print("record:", e, flush=True)
    def add(self, said, app, how, result, ok, secs, **more):
        hide = learn._PRIVATE.search(said) and not re.search(r"\bconnections?\b|linked ?in", said, re.I)
        with self.lock:
            self.rows.append({"at": round(time.time()), "said": "(private)" if hide else said[:240], "app": app, "how": how, "ok": bool(ok), "secs": round(secs, 1), "result": "" if hide else str(result)[:200], **more}); self.save()
    def react(self, text, complaint):
        """The user's next words. A complaint, or the same request again, means the last one went wrong. Returns that entry, or None."""
        with self.lock:
            last = next((r for r in reversed(self.rows) if r["how"] != "job"), None)
            if not last or time.time() - last["at"] > 90 or last["said"] == "(private)" or last.get("then"): return None
            again = len(_words(text)) >= 3 and alike(text, last["said"]) >= .6 and not last["ok"]
            if not complaint and not again: return None
            last.update(ok=False, then="(private)" if learn._PRIVATE.search(text) else text[:200]); self.save(); return last
    def advice(self, text, most=2):
        """For the brain: how requests like this one went wrong before, and what the user said about it."""
        near = sorted(((alike(text, r["said"]), r["at"], r) for r in self.rows if not r["ok"] and r["said"] != "(private)" and (r.get("then") or r["result"])), key=lambda x: x[:2], reverse=True)
        out, at = [], {id(r): n for n, r in enumerate(self.rows)}
        for s, _, r in near[:most]:
            if s < .4: break
            if any(x["ok"] and at[id(x)] > at[id(r)] and alike(x["said"], r["said"]) >= .7 for x in self.rows): continue            # it has worked since
            out.append(f"“{r['said'][:120]}” went wrong before: “{r['result'][:120]}”." + (f" The user then said: “{r['then'][:120]}”." if r.get("then") else ""))
        return out
    def describe(self, now=None):
        now = now or time.time(); day = time.strftime("%Y%j", time.localtime(now)); today = [r for r in self.rows if time.strftime("%Y%j", time.localtime(r["at"])) == day]
        asks = [r for r in today if r["how"] != "job"]; jobs_ = [r for r in today if r["how"] == "job"]
        if not today: return "Nothing yet today."
        good = sum(r["ok"] for r in asks); out = [f"Today you asked me {len(asks)} thing{'s' * (len(asks) != 1)}, and {good} went right." if asks else ""]
        n = sum(r.get("done", 0) for r in jobs_)
        if n: out.append(f"I also got through {n} rows, at about {sum(r.get('done', 0) * r['secs'] for r in jobs_) / n:.0f} seconds each.")
        bad = [r for r in asks if not r["ok"] and r["said"] != "(private)"]
        if bad: out.append(f"The last one I got wrong was “{bad[-1]['said'][:80]}”.")
        old = [r["secs"] for r in self.rows if r["how"] != "job" and r["at"] < now - 86400][-60:]; new = [r["secs"] for r in asks]
        if len(old) >= 10 and len(new) >= 10 and sum(new) / len(new) < sum(old) / len(old) * .9: out.append(f"I'm quicker too: {sum(new) / len(new):.1f} seconds on average, down from {sum(old) / len(old):.1f}.")
        return " ".join(filter(None, out))
    def forget(self):
        with self.lock: self.rows = []; self.save()

log = Record()
