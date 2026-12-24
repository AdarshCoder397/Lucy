"""Live test: speech arrives word by word at talking speed, with changes of mind mid-task. Real brain, pretend Mac.
Usage: python3 -Bu tests/live.py a|b"""
import os, re, sys, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hard
from hard import M, any_, kinds, said, browser, agent, config, daemon, actions
from unittest import mock
real_type, real_draw = actions.type_text, agent.overlay.send
def slow(f, s):
    def g(*a, **k): time.sleep(s); return f(*a, **k)
    return g
actions.type_text = slow(actions.type_text, .5); actions.click_at = slow(actions.click_at, .3)
log = []
_did = hard.did
def did(*x): log.append((time.time(), x)); _did(*x)
hard.did = did
WPS = 2.8
def talk(j, text, alt=""):
    ws = text.split(); send = lambda t, k: j.handle({"text": t, "alt": alt, "kind": k, "ear": True, "partial": k != "final", "source": "apple_speech"})
    for n in range(1, len(ws) + 1): send(" ".join(ws[:n]), "words"); time.sleep(1 / WPS)
    time.sleep(.1); send(text, "pause"); time.sleep(.4); end = time.time() - .65; send(text, "final"); return end
def settle(j, limit=20):
    t = time.time()
    while (j.busy() or j.held) and time.time() - t < limit:
        if j.held and time.monotonic() > j.held[2]: j.handle({"text": "", "source": "apple_speech"})
        time.sleep(.01)
def until(k, limit=10):
    t = time.time()
    while k not in kinds() and time.time() - t < limit: time.sleep(.01)
def typed(): return " ".join(str(d[1]) for d in M.did if d[0] == "type")
# (name, start app, [(what is said, wait for this action first, or None)], test)
S = {"a": [
 ("acts while talking", "Finder", [("open notes and then write a two line poem about chai", None)], lambda: any_("open", "Notes") and re.search("chai|चाय|tea|steam|spice|cup", typed(), re.I) and kinds().count("open") == 1),
 ("changes subject mid task", "Finder", [("open notes and write a short list of five fruits then five vegetables", None), ("no wait make it five animals instead", "open")], lambda: re.search("lion|dog|cat|tiger|elephant", typed(), re.I)),
 ("adds to a running task", "Finder", [("write a checklist on my screen with milk and eggs", None), ("also add bread", None)], lambda: re.search("bread", str(M.did), re.I) and re.search("milk", str(M.did), re.I)),
 ("background talk is ignored", "Finder", [("draw a big red circle in the middle of the screen", None), ("so she told him the train was late", None)], lambda: any_("draw", "circle|ellipse") and kinds().count("draw") <= 2),
 ("name heard wrong", "Finder", [("go back to the cloud application", None)], lambda: any_("open", "Claude"))],
"b": [
 ("stop mid task", "Finder", [("open notes and type the numbers one to thirty each on its own line", None), ("stop", "open")], lambda: len(typed()) < 200),
 ("change colour mid drawing", "Finder", [("draw a house on my screen with lots of parts", None), ("actually make it all green", "draw")], lambda: re.search("green", str(log), re.I) or any(re.search("green|#0|#2|#3", str(v), re.I) for v in agent.overlay.specs.values())),
 ("switch task completely", "Finder", [("open notes and write a long story about a dog", None), ("forget that open calculator", "open")], lambda: any_("open", "Calculator")),
 ("two commands in one breath", "Finder", [("open calculator and work out twelve times twelve", None)], lambda: any_("open", "Calculator") and (kinds().count("click") >= 5 or any_("type", "12"))),
 ("mixed hindi", "Finder", [("notes kholo aur likho kal subah gym jaana hai", None), ("nahi shaam ko likho", None)], lambda: re.search("shaam|शाम", typed(), re.I))]}
threading.Timer(100, lambda: (print("OUT OF TIME", flush=True), os._exit(1))).start()
j = daemon.Jarvis(); b = j.get_brain(config.load()); b.p.warm()
while b.p.turns: time.sleep(.05)
browser.known[:] = ["Rahul", "Sam (SamMedia 00)", "Work"]; agent.write_atomic = lambda *a: None; agent.instructions = lambda add=None: ""
ok = 0; group = S[sys.argv[1]]
for name, app, lines, test in group:
    M.app, M.page, M.did, M.said, M.first, M.t0 = app, "", [], [], None, time.time(); log.clear(); marks = []
    for text, after in lines:
        if after: until(after)
        elif marks: time.sleep(.5)
        marks.append(talk(j, text))
    settle(j); good = bool(test()); ok += good
    first = lambda m, nxt: next((round(t - m, 1) for t, _ in log if t > (m - 30 if m == marks[0] else m)), None)
    print(f"{'PASS' if good else 'FAIL'} {name} | first action {first(marks[0], None)}s after the end of the first sentence" + (f", next action {first(marks[1], None)}s after the change" if len(marks) > 1 else "") + f" | {[x for _, x in log]!s:.420} | {said()[:140]}", flush=True)
    actions.pending.clear(); time.sleep(1)
print(f"SCORE live-{sys.argv[1]} {ok}/{len(group)}", flush=True); b.p.close(); os._exit(0)
