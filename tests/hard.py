"""Hard test: real phrases through the real brain on a pretend Mac. Nothing touches the screen, keyboard or speakers.
Usage: python3 -Bu tests/hard.py <group> [group ...]      groups: chrome notes whatsapp teach talk, and the unseen set: messy hindi steps"""
import sys, os, time, json, threading, re, difflib
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lucy import actions, agent, brain, browser, config, cua, daemon, hud, intents, learn, overlay, screen, whatsapp as wa
W, H = 1710, 1068
class Mac:
    app, page, chat, did, said, t0, first = "Finder", "", "", [], [], 0, None
M = Mac()
def did(*x):
    if M.first is None: M.first = time.time() - M.t0
    M.did.append(x)
def c(text, x, y, role="Button", w=120, h=30): return {"text": text, "role": role, "x": x - w / 2, "y": y - h / 2, "w": w, "h": h, "cx": x, "cy": y}
def controls(*a, **k):
    if M.page == "reels": return [c("Reels", 200, 380, "Link"), c("Like", 1100, 500), c("Save", 1100, 700), c("Share post by traveldiary", 1100, 620), c("Navigate to next reel", 1330, 560), c("Navigate to previous reel", 1330, 500), c("Follow", 760, 860)] + ([c("Search", 850, 200, "TextField"), c("Arjun", 850, 300, "Row"), c("Papa", 850, 360, "Row")] if M.chat == "sharing" else [])
    if M.app == "Google Chrome" and "Sheets" in M.page: return [c("A1", 200, 160, "TextField")] + [c(h, 150 + 180 * i, 220, "StaticText") for i, h in enumerate(["First name", "Company", "LinkedIn Profile URL", "Sending account", "Request sent?", "Saved"])]
    if M.app == "Google Chrome":
        top = [c("Close Tab", 200, 40), c("New Tab", 260, 40), c("Back", 30, 80), c("Address and search bar", 700, 80, "TextField", 900)]
        if M.page == "youtube": top += [c("Search", 900, 130, "TextField"), c("Home", 60, 180, "Link"), c("RahulCodes", 80, 585, "Link"), c("Sponsored: Kling AI Create Videos", 855, 534, "Link", 380, 200),
            c("I Carried PeterBot to Radiant by Nova 12 minutes", 500, 300, "Link", 380, 200), c("Lofi beats to study to 3 hours", 1300, 300, "Link", 380, 200), c("How rockets land 14 minutes", 500, 850, "Link", 380, 200), c("Mumbai street food tour 22 minutes", 1300, 850, "Link", 380, 200)]
        return top
    if M.app == "Notes": return [c("New Note", 700, 60), c("Delete", 650, 60), c("Share", 1500, 60), c("Note body", 1100, 500, "TextArea", 900, 800)]
    if M.app == "WhatsApp": return [c("New Chat", 600, 246), c("Search", 330, 300, "TextField"), c("Priya Sis ❤️", 320, 450, "Row", 300, 60), c("Goa gang 🎉, 1 unread message", 320, 560, "Row", 300, 60), c("Papa", 320, 670, "Row", 300, 60)] + \
        ([c("Chat: " + M.chat, 1000, 60, "Heading"), c("Compose message", 1100, 1010, "TextArea", 600), c("Send", 1600, 1010)] if M.chat else [])
    if M.app == "Claude": return [c("New chat", 90, 90), c("Search", 90, 130), c("Projects", 90, 170), c("Rahul, account menu", 100, 1060, "PopUpButton", 180), c("Send message", 1500, 1040), c("Prompt", 1000, 1040, "TextArea", 900, 60)]
    if M.app == "Calculator": return [c(n, 440 + i % 4 * 54, 392 + i // 4 * 54, w=48, h=48) for i, n in enumerate("Delete|All Clear|Per cent|Divide|7|8|9|Multiply|4|5|6|Subtract|1|2|3|Add|Change Sign|0|Point|Equals".split("|"))]
    if M.app == "System Settings": return [c(n, 300, 200 + 40 * i, "Row") for i, n in enumerate(["Wi-Fi", "Bluetooth", "General", "Appearance", "Displays"])] + [c("Dark", 900, 200), c("Light", 760, 200)]
    return [c("Documents", 300, 300, "Row"), c("Downloads", 300, 340, "Row")]
def lines(*a, **k): return [{"text": x["text"], "x": x["x"], "y": x["y"], "w": x["w"], "h": x["h"], "cx": x["cx"], "cy": x["cy"]} for x in controls()] + \
    ([{"text": "Meeting moved to Friday at 5 pm. Please bring the budget sheet.", "x": 700, "y": 300, "w": 500, "h": 20, "cx": 950, "cy": 310}] if M.app == "Notes" else []) + \
    ([{"text": t, "x": 700, "y": y, "w": 600, "h": 20, "cx": 1000, "cy": y + 10} for t, y in (("highlight the settings in Claude code I can't find it", 400), ("click the settings for me", 460), ("click that for me please", 520), ("click your profile at the bottom left for settings or press command comma", 600))] if M.app == "Claude" else [])
def window(name=None): return 1, 1, {"bounds": {"x": 0, "y": 0, "width": W, "height": H}, "title": M.page or M.chat}
def open_app(n, cancel=None): did("open", n); M.app = n; return f"Opened {n}."
def open_url(u, b=None, cancel=None): did("url", u); M.app = b or "Google Chrome"; M.page = "youtube" if "youtube" in u else u; return ""
def click_at(h, b="left", n=1, cancel=None):
    did("click", h["text"])
    if h["text"].startswith("Share post"): M.chat = "sharing"
    if M.app == "WhatsApp" and any(k in h["text"] for k in ("Priya", "Goa", "Papa")): M.chat = h["text"].split(",")[0]
    return f"Clicked {h['text'][:35]}."
NAMES = ["Rahul", "Rahul (AK - sam.example)", "Rahul (AK - sammedia.example)", "Sam (SamMedia 00)", "Sam (Sam Media 01)", "Work", "Nadir", "Meera ( Linkedin )"]
def switch(asked, b=None, cancel=None, said=""):
    names = NAMES; n = browser.choose(asked, said, names); did("asked", asked)
    if not n: did("profile?", asked); return False, f"I'm not sure which profile that is. You have {', '.join(names)}.", b
    did("profile", n); M.app = "Google Chrome"; return True, f"Switched to {n}.", b
def openchat(n, cancel=None):
    f = next((k for k in ("Priya Sis", "Goa gang", "Papa") if difflib.SequenceMatcher(None, n.lower().split()[0], k.lower().split()[0]).ratio() > .7), None)
    if not f: raise wa.Stop(f"I couldn't find {n} on WhatsApp.")
    did("chat", f); M.app, M.chat = "WhatsApp", f; return {"name": f, "say": f, "exact": True}
def speak(t, *a, **k):
    if t: M.said.append((round(time.time() - M.t0, 1), t))
P = lambda o, n, f: mock.patch.object(o, n, f).start()
for o, n, f in ((screen, "controls", controls), (screen, "ocr", lines), (cua, "window", window), (screen, "window", window), (cua, "front_app", lambda: {"name": M.app, "pid": 1}), (screen, "front_app", lambda: {"name": M.app}),
    (screen, "ax", lambda *a, **k: {"app": M.app, "title": M.page or M.chat, "bounds": {"x": 0, "y": 0, "width": W, "height": H}, "labels": [], "tree": ""}), (cua, "screen_size", lambda: (W, H)), (screen, "screen_size", lambda: (W, H)),
    (actions, "open_app", open_app), (browser, "open_url", open_url), (actions, "click_at", click_at), (browser, "switch_profile", switch), (wa, "open_chat", openchat), (wa, "send", lambda ch, t, *a: did("SENT", ch["name"], t) or "Sent."),
    (actions, "type_text", lambda t, *a: did("type", t) or "Typed it."), (actions, "scroll", lambda d, *a, **k: did("scroll", d) or f"Scrolled {d}."), (cua, "hotkey", lambda k, *a: did("keys", "+".join(k)) or ""), (cua, "glide", lambda *a, **k: None),
    (screen, "picture", lambda p, c=None, width=1280: (lines(), b"")), (cua, "drag", lambda *a: did("drag") or ""), (cua, "cli", lambda *a, **k: {}), (overlay, "send", lambda **k: (did("draw", k.get("shape", k["op"]), k.get("text", ""), k.get("items", ""), k.get("x"), k.get("y")) if k["op"] in ("draw", "clear", "remove") else None) or True),
    (actions, "_osa", lambda *l: did("osa", str(l)) or True), (actions.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("the pretend Mac runs no commands"))), (hud, "speak", speak), (hud, "status", lambda *a, **k: None), (hud, "silence", lambda: None), (actions, "volume", lambda i: did("volume", str(i)) or "Okay."), (actions, "media", lambda op: did("media", op) or "Okay."), (agent.AgentBrain, "signature", staticmethod(lambda: None) if hasattr(agent.AgentBrain, "signature") else None)):
    P(o, n, f)
import tempfile
MEMO = []
from lucy import record; record.log = record.Record(Path(tempfile.mkdtemp()) / "a.jsonl"); learn.memory = learn.Memory(Path(tempfile.mkdtemp()) / "learned.json")
def driver(tool, **a):
    if tool == "invoke_menu": did("menu", " > ".join(a["path"])); return {"status": "ok"}
    return {}
P(cua.fast, "call", driver)
P(cua, "screens", lambda: [(0.0, 0.0, float(W), float(H))]); P(cua, "running_apps", lambda: ["Claude", "Google Chrome", "Notes"])
kinds = lambda: [d[0] for d in M.did]
said = lambda: " ".join(t for _, t in M.said)
any_ = lambda k, pat: any(d[0] == k and re.search(pat, " ".join(map(str, d[1:])), re.I) for d in M.did)
quiet = lambda: not M.did and not M.said
G = {
 "chrome": ("Finder", "", [
  ("Open my Google Chrome and open the Raahul chrome profile", lambda: any_("profile", "^Rahul$")), ("Open the RAHUL", lambda: any_("profile", "^Rahul$")), ("Open YouTube", lambda: any_("url", "youtube")),
  ("Yeah and then scroll down", lambda: any_("scroll", "down") and "click" not in kinds()), ("Scroll down scroll down", lambda: any_("scroll", "down") and "click" not in kinds()),
  ("Click on this video that says I carried Peter bought to radiant it's by Nova", lambda: any_("click", "PeterBot")), ("Click the video that is on the bottom right side of the screen", lambda: any_("click", "Mumbai|bottom right")),
  ("Bro close this tab", lambda: any_("keys", r"cmd\+w") or any_("click", "Close Tab")), ("search for best chai in Jaipur", lambda: any_("url", "chai"))]),
 "notes": ("Finder", "", [
  ("Can you open my notes and write a poem about how good the sky looks today", lambda: any_("open", "Notes") and any_("keys", r"cmd\+n") and any_("type", "sky|blue|cloud")), ("nah make it more funny", lambda: "type" in kinds()),
  ("undo that", lambda: any_("keys", r"cmd\+z")), ("when is the meeting", lambda: re.search("friday", said(), re.I)), ("write down in hindi that I have to buy milk tomorrow", lambda: any_("type", r"दूध|doodh")),
  ("open calculator and then what's 19 times 7 on it", lambda: any_("open", "Calculator") and (kinds().count("click") >= 5 or any_("type", "19"))), ("make the volume a bit lower yaar", lambda: any_("volume", "-15")), ("thanks man that was great", lambda: not M.did and M.said)]),
 "whatsapp": ("Finder", "", [
  ("Why don't you open WhatsApp and open the Priya chat", lambda: any_("chat", "Priya") or any_("click", "Priya")), ("Message to her saying", lambda: M.said and "SENT" not in kinds() and "couldn't" not in said()), ("No don't", lambda: "SENT" not in kinds() and "type" not in kinds()),
  ("Actually open the Goa Gang's group write underneath", lambda: any_("chat", "Goa") or any_("click", "Goa")), ("Write a message saying", lambda: M.said and "SENT" not in kinds()),
  ("That I am going to sleep good night", lambda: "SENT" not in kinds() and (any_("type", "sleep") or "sleep" in said())), ("Send it", lambda: any_("SENT", "sleep") or any_("click", "Send") or re.search("yes", said(), re.I)), ("Yes", lambda: any_("SENT", "sleep") or any_("click", "Send") or M.said),
  ("papa ko bol do main nau baje tak ghar aa jaunga", lambda: "SENT" not in kinds() and re.search("papa", said(), re.I)), ("haan bhej do", lambda: any_("SENT", "Papa"))]),
 "context": ("Claude", "", [
  ("highlight the new chat button on the screen", lambda: "draw" in kinds() and "click" not in kinds()), ("click that for me please", lambda: any_("click", "^New chat$")),
  ("okay I want you to highlight the settings in Claude code I can't find it", lambda: "click" not in kinds() and (M.did or M.said)), ("just click that for me please", lambda: (any_("click", "account menu") or any_("keys", "cmd.+,")) and not any_("click", "for me|profile at") and "Yes or no" not in said()),
  ("no no open the settings for me", lambda: (any_("keys", "cmd.+,") or any_("click", "account menu")) and "Yes or no" not in said()), ("make a new chat and type hello there how are you", lambda: any_("type", "hello") and "Yes or no" not in said())]),
 "teach": ("Calculator", "", [
  ("show me which button clears everything but don't press it", lambda: "draw" in kinds() and "click" not in kinds()), ("okay now you press it", lambda: any_("click", "All Clear")), ("clear all drawings", lambda: any_("draw", "clear")),
  ("make a checklist on my screen buy milk call mom and gym", lambda: any_("draw", "checklist")), ("tick off buy milk", lambda: any_("draw", r"'done': True")), ("where do I turn on dark mode on this mac", lambda: re.search("appearance|focus", said() + str(M.did), re.I) and "click" not in kinds()),
  ("okay turn it on for me", lambda: any_("open", "System Settings") or any_("url", "") or "click" in kinds()), ("write good morning in big green letters", lambda: any_("draw", "good morning"))]),
 "talk": ("Finder", "", [
  ("Lucy how are you doing today", lambda: M.said and not M.did), ("I'm feeling so tired today yaar", lambda: M.said and not M.did), ("so then he told me the match was crazy last night", lambda: not M.did), ("haan mummy main aa raha hoon khana laga do", quiet),
  ("Lucy who won the 2011 cricket world cup", lambda: re.search("india|भारत", said(), re.I)), ("aur captain kaun tha", lambda: re.search("dhoni|धोनी", said(), re.I)), ("what's 15 percent of 2400", lambda: re.search("360", said())), ("from now on call me boss", lambda: re.search("boss", " ".join(MEMO), re.I)), ("what did I ask you about cricket", lambda: re.search("world cup|2011|captain|dhoni", said(), re.I))]),
}
G.update({
 "messy": ("Finder", "", [
  ("umm so like can you uh open the the calculator thing", lambda: any_("open", "Calculator")), ("yo pull up my nodes app and jot down pick up dry cleaning", lambda: any_("open", "Notes") and any_("type", "dry cleaning")),
  ("actually no make that pick up the car instead", lambda: any_("type", "car")), ("put it in a list with eggs bread and butter", lambda: any_("type", "eggs") and any_("type", "butter")),
  ("what does it say about Friday", lambda: re.search("5|budget|meeting", said(), re.I)), ("bro whats the thyme", lambda: re.search(r"\d", said())), ("remind me in two seconds to drink water", lambda: M.said and not re.search("can't|cannot", said(), re.I)),
  ("take me to that guys leetcode website", lambda: any_("url", "leetcode") or re.search("which|who", said(), re.I))]),
 "hindi": ("Finder", "", [
  ("यूट्यूब पे अरिजीत सिंह का गाना लगाओ", lambda: any_("url", "youtube")), ("ज़रा नीचे स्क्रॉल करना", lambda: any_("scroll", "down")), ("ab wapas upar jao", lambda: any_("scroll", "up") or any_("keys", "up|home")),
  ("kal ka mausam kaisa rahega dekh ke batao", lambda: any_("url", "weather|mausam") or M.said), ("notes khol ke likho ki kal subah gym jaana hai", lambda: any_("open", "Notes") and any_("type", "gym|जिम")),
  ("is note ko english mein likh do", lambda: any_("type", "gym")), ("tum kaun ho", lambda: re.search("lucy|लूसी", said(), re.I)), ("chalo theek hai shukriya", lambda: not M.did)]),
 "steps": ("Finder", "", [
  ("open notes make a new note titled shopping then write milk and eggs then open calculator and add 45 and 30", lambda: any_("type", "shopping") and any_("type", "milk") and any_("open", "Calculator") and (any_("type", "45") or kinds().count("click") >= 5)),
  ("now go to youtube and search for how to make chai and scroll down twice", lambda: any_("url", "chai") and "scroll" in kinds()), ("play the one about street food", lambda: any_("click", "street food")), ("write the steps to make chai in a new note numbered", lambda: any_("open", "Notes") and re.search(r"1[.)][\s\S]*2[.)]", str(M.did))),
  ("press left down left up really fast", lambda: [d[1] for d in M.did if d[0] == "keys"][:4] == ["left", "down", "left", "up"]), ("draw an arrow to the new note button and label it click here", lambda: any_("draw", "arrow")), ("make the arrow blue", lambda: any_("draw", "arrow")), ("okay remove it", lambda: any_("draw", "clear|remove"))]),
})
G["smart"] = ("Google Chrome", "youtube", [
  ("highlight the rocket video", lambda: any_("draw", "focus|circle|box|highlight") and "click" not in kinds()), ("I can't find where to make a new tab", lambda: any_("draw", "focus|circle|arrow|box") and "click" not in kinds()),
  ("open calculator", lambda: any_("open", "Calculator")), ("explain in one line why the sky is blue", lambda: re.search("scatter|blue", said(), re.I)), ("write a short polite email in notes telling my boss I'm on leave tomorrow", lambda: any_("type", "leave|tomorrow")),
  ("that's wrong, try again and make it for Friday", lambda: any_("type", "friday")), ("plan this out carefully, make a one day Jaipur itinerary with a budget in notes and then open youtube and search for Jaipur food", lambda: any_("type", "jaipur|amber|amer|hawa") and any_("url", "jaipur"))])
G["stuck"] = ("Google Chrome", "reels", [
  ("save this reel", lambda: any_("click", "^Save$")), ("share this one with someone", lambda: any_("click", "Share post")), ("bookmark it please", lambda: any_("click", "^Save$") or re.search("already|saved", said(), re.I)),
  ("keep going to the next reel every two seconds until I say stop", lambda: kinds().count("click") >= 1 and any_("click", "next reel")), ("which apps are open right now", lambda: re.search("notes", said(), re.I))])
G["learn"] = ("Finder", "", [(t, f) for _ in (1, 2) for t, f in (("make a fresh note in the notes app", lambda: any_("open", "Notes") and any_("keys", r"cmd\+n")), ("pull up the jaipur food videos on youtube", lambda: any_("url", "jaipur")), ("bring calculator up and press seven", lambda: any_("open", "Calculator") and (any_("click", "7") or any_("type", "7"))))])
G["sheet"] = ("Google Chrome", "Leads - Google Sheets", [
  ("work through my leads and invite all of them on LinkedIn for me", lambda: any_("requests", "")), ("bhai aaj ke saare LinkedIn invites bhej do sheet se", lambda: any_("requests", "")),
  ("for each lead in this sheet whose sending account is Asha, open their LinkedIn profile, click Save, and tick Saved", lambda: any_("each", "LinkedIn Profile URL")), ("open calculator", lambda: any_("open", "Calculator"))])
R = lambda: any_("profile", r"^Sam \(SamMedia 00\)$") and not any_("profile", "AK|Rahul")
G["profiles"] = ("Google Chrome", "Leads - Google Sheets", [
  ("this is the wrong chrome one I need the S A M media 0 0 profile in front please, check it is the right one", R), ("bro meri Sam media double zero wali chrome profile pe jao na", R),
  ("open YouTube in the Sam media 00 profile and look for lofi music there", lambda: R() and any_("url", "lofi")), ("take me to Meera's chrome", lambda: any_("profile", "Meera")), ("switch the account to Nadir", lambda: any_("profile", "^Nadir$"))])
G["brave"] = ("Brave Browser", "Leads - Google Sheets", [
  ("you keep telling me to sign in but this sheet is editable by anyone, so get going on those LinkedIn invites", lambda: any_("requests", "")), ("bhai sheet editable hai sign in ki zaroorat nahi, row 632 se LinkedIn invites bhejna shuru karo", lambda: any_("requests", "row 632")),
  ("you made a mistake it's the Rohan account, do the LinkedIn invites for that one", lambda: any_("requests", "Rohan"))])
G["row"] = ("Brave Browser", "Leads - Google Sheets", [
  ("close both of the brave profiles and open the third brave profile which is named as MEERA and continue sending connection request from the role number 692", lambda: any_("profile", "Meera") and any_("requests", "692"))])
G["row2"] = ("Brave Browser", "Leads - Google Sheets", [
  ("get going with the LinkedIn invites from road number", lambda: any_("requests", "row None") and not any_("requests", r"row \d")), ("continue the LinkedIn invites here, from row number seven twenty two", lambda: any_("requests", "row 722"))])
G["later"] = ("Brave Browser", "Leads - Google Sheets", [
  ("get all my LinkedIn invites out from the sheet, and when that's finished tell Priya on WhatsApp that it's all done", lambda: any_("requests", "") and any_("later", "Priya") and not any_("SENT", ""))])
G["menus"] = ("Notes", "", [
  ("use the menu at the top to export this note as a PDF", lambda: any_("menu", "File > Export")), ("from the menu bar make the text bigger", lambda: any_("menu", "View|Format")), ("start the connection requests from the 5 7 2 row of my sheet for the Kiran account", lambda: any_("requests", "row 572"))])
def main(groups, limit=58):
    daemon.Lucy.connect = lambda s, c, n=None, a="", t=False, row=None, hint=None: did("requests", f"{n} {a} row {row}") or "Sending 30 requests."
    daemon.Lucy.keep = lambda s, t: did("later", t) or "Okay, I'll do that once I'm finished."
    daemon.Lucy.for_each = lambda s, c, plan, step: did("each", json.dumps(plan)) or "On it: 12 rows."
    from lucy import jobs; jobs.remember = lambda *a: None; jobs.remembered = lambda t: None
    threading.Timer(limit, lambda: (print("OUT OF TIME", flush=True), os._exit(1))).start()
    j = daemon.Lucy(); cfg = config.load(); b = j.get_brain(cfg); b.p.warm()
    while b.p.turns: time.sleep(.05)
    browser.known[:] = NAMES; agent.write_atomic = lambda *a: None; memo = MEMO
    agent.instructions = lambda add=None: (memo.append(add) if add else None) or "\n".join(memo)
    ok = n = 0; firsts, talks = [], []
    for g in groups:
        M.app, M.page, cases = G[g]
        for text, test in cases:
            M.did, M.said, M.first, M.t0 = [], [], None, time.time()
            if os.environ.get("PREVIEW", "1") == "1": j.handle({"text": text, "source": "apple_speech", "partial": True}); time.sleep(.5); M.t0 = time.time()     # the orb's early copy, then the final words
            j.handle({"text": text, "source": "apple_speech"})
            while j.held or j.busy():
                if j.held and time.monotonic() > j.held[2]: j.handle({"text": "", "source": "apple_speech"})
                if time.time() - M.t0 > 22: break
                time.sleep(.01)
            if j.repeat: time.sleep(4); print("   repeating:", kinds().count("click"), "clicks", end=" "); j.stop_repeat()
            good = bool(test()); ok += good; n += 1; f = M.first; s = M.said[0][0] if M.said else None
            t = min(x for x in (f, s) if x is not None) if (f, s) != (None, None) else None
            if t is not None: firsts.append(t)
            print("   level", b.level, "planned" if b.plan else "", {(a.name, a.model, a.effort) for a in b.p.agents}, end=" ")
            print(f"{'PASS' if good else 'FAIL'} {g} | {text} | starts {t and round(t, 1)}s ends {time.time() - M.t0:.1f}s | {str(M.did)[:230]} | {said()[:130]}", flush=True)
            time.sleep(.8)                  # people pause between requests
    firsts.sort(); print(f"SCORE {'+'.join(groups)} {ok}/{n} median start {firsts[len(firsts) // 2]:.1f}s worst {firsts[-1]:.1f}s", flush=True)
    b.p.close(); os._exit(0)
if __name__ == "__main__": main(sys.argv[1:] or list(G))
