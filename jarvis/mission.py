"""Jobs that go on until the user says stop, such as going through reels. They run here without the brain, so they cost nothing and never tire."""
from __future__ import annotations
import threading, time, traceback
from . import cua, hud

REEL_SECONDS = 7
NEXT = ("Navigate to next reel", "Next video", "Next reel", "Next Short")          # what Instagram and YouTube call it

class Repeat:
    """Does `tick` every few seconds. It waits while anything else is being done or said, and carries on afterwards."""
    def __init__(self, label, tick, every, busy, app, done=None, patience=25, misses=3):
        self.label, self.tick, self.every, self.busy, self.app, self.done, self.patience, self.misses = label, tick, every, busy, app, done, patience, misses
        self.cancel = threading.Event(); self.home = app(); self.thread = threading.Thread(target=self._run, daemon=True); self.thread.start()
    def alive(self): return self.thread.is_alive() and not self.cancel.is_set()
    def stop(self): self.cancel.set()
    def _run(self):
        hud.bind(self.cancel); missed, away, said = 0, None, False
        while not self.cancel.wait(self.every if not missed else min(self.every, 1)):
            while self.busy() and not self.cancel.wait(.05): said = False
            if self.cancel.is_set(): return
            if self.app() != self.home:                        # the user went elsewhere: wait a while, then let it go
                away = away or time.monotonic()
                if time.monotonic() - away > self.patience: return self._end("")
                continue
            away = None
            if not said: hud.status("RUNNING", f"{self.label}. Say stop when you like", detail="repeating"); said = True
            try: ok = self.tick(self.cancel)
            except cua.Cancelled: return
            except Exception as e:
                if type(e).__name__ not in ("Fail", "Ask", "RuntimeError"): traceback.print_exc()
                ok = False
            missed = 0 if ok else missed + 1
            if missed >= self.misses: return self._end(f"I stopped, because “{self.label}” no longer does anything.")
    def _end(self, why):
        self.cancel.set()
        if why and self.done: self.done(why)
