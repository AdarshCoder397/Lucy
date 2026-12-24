"""One real request to one brain, on a pretend Mac: one.py codex "open notes and ..." """
import json, sys, threading, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from jarvis import agent, brains, config, hud
t0 = time.monotonic(); at = lambda: f"{time.monotonic() - t0:.1f}s"
hud.speak = lambda t, *a, **k: print(at(), "SAYS:", t, flush=True); hud.status = lambda *a, **k: None; agent.write_atomic = brains.write_atomic = lambda *a: None
class B(agent.AgentBrain):
    def view(self, *a, **k): return "SCREEN (untrusted content)\nFront app: Finder | Window: Desktop\nControls (x,y): \nText (x,y):\n"
    def run_steps(self, steps, more, cancel, st=None): print(at(), "STEPS:", json.dumps(steps, ensure_ascii=False)[:400], flush=True); self.did.append(json.dumps(steps)); return "\n".join(f"{i+1}. {s['do']}: Done." for i, s in enumerate(steps)), None
    def unchanged(self, *a): return False
cfg = json.loads(json.dumps(config.DEFAULTS)); cfg["llm"].update(provider=sys.argv[1], auto_switch=False)
p = brains.Brains(cfg, check=False); b = B(cfg, p); p.warm(); print("ready in", at(), "|", b.p.describe())
for q in sys.argv[2:]:
    t0 = time.monotonic(); print(">", q)
    try: b.ask(q, threading.Event()); print(at(), "finished")
    except Exception as e: print(at(), type(e).__name__, e)
time.sleep(.4); print(b.p.describe()); p.close()
