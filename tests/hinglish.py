"""What the two listeners really wrote for spoken Hinglish, through the real brain on a pretend Mac.   python3 -Bu tests/hinglish.py a|b"""
import os, re, sys, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hard
from hard import M, any_, kinds, said, browser, agent, config, daemon, actions
S = {"a": [
 ("Priya ko bol Do Main Agha", "priya ko bol do mah le aa", lambda: any_("chat", "Priya") and "SENT" not in kinds()),
 ("Priya ko bol Do Main Le Jaoonga", "priya Co bol do main Ley aaun ga", lambda: any_("chat", "Priya") and "SENT" not in kinds() and re.search("late|लेट", said(), re.I)),
 ("notes kholo aur Likho kal Suba gym jaana Hai", "notes Kholo aur Likho kal subah Jim jaana hai", lambda: any_("open", "Notes") and any_("type", "gym|जिम")),
 ("YouTube Pe Arijit Singh ka Gaana lagao", "Hai. YouTube Pe Arijit Singh ka gaana lagao", lambda: any_("url", "youtube.*arijit")),
 ("Thoda Neeche call karo", "thoda neeche scroll karo", lambda: any_("scroll", "down")),
 ("Vibha Se kholo aur papa ko message karo", "adai Kholo aur papa ko message karo", lambda: "SENT" not in kinds() and (any_("chat", "Papa") or re.search("papa|पापा", said(), re.I)))],
"b": [
 ("Aaj ka Mausam Kaisa Hai", "aaj ka Mausam kaisa hai", lambda: any_("url", "weather|mausam") or M.said),
 ("room Band kar Do", "Hai? Ch Band kar do", lambda: M.said or any_("osa", "Chrome")),
 ("screen Pe Kya Likha Hai kar Ke batao", "screen Pe kya likha hai Badke Batao", lambda: re.search("budget|friday|meeting|मीटिंग|बजट|chrome|google|weather|mausam|मौसम|finder|document", said(), re.I)),
 ("volume Thoda Kam karo", "volume thoda kam karo", lambda: any_("volume", "-15")),
 ("write a line poem about China Notes", "Writeter to line poem about chaiin notes", lambda: any_("open", "Notes") and any_("type", "chai|tea|sip|cup|steam|चाय") and not any_("type", "china")),
 ("Bruce Crow down a little bit More", "Bruce crawled down a little bit more", lambda: any_("scroll", "down"))]}
threading.Timer(85, lambda: (print("OUT OF TIME", flush=True), os._exit(1))).start()
j = daemon.Jarvis(); b = j.get_brain(config.load()); b.p.warm()
while b.p.turns: time.sleep(.05)
browser.known[:] = ["Rahul", "Work"]; agent.write_atomic = lambda *a: None; agent.instructions = lambda add=None: ""
ok = 0; group = S[sys.argv[1]]; M.app = "Finder"
for text, alt, test in group:
    M.did, M.said, M.first, M.t0 = [], [], None, time.time(); actions.pending.clear()
    for k in ("words", "pause", "final"): j.handle({"text": text, "alt": alt, "kind": k, "ear": True, "partial": k != "final", "source": "apple_speech"}); time.sleep(.4 if k == "pause" else .02)
    t = time.time()
    while (j.busy() or j.held) and time.time() - t < 18: time.sleep(.01)
    good = bool(test()); ok += good
    print("PASS" if good else "FAIL", "|", text, "|", str(M.did)[:220], "|", said()[:150], flush=True); time.sleep(.8)
print(f"SCORE hinglish-{sys.argv[1]} {ok}/{len(group)}", flush=True); b.p.close(); os._exit(0)
