import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from jarvis import intents as I
I.APPS = {n.lower(): n for n in ("WhatsApp", "Google Chrome", "Brave Browser", "Notes", "Calculator", "Finder", "Discord", "Terminal", "Music")}
I.APPS.update({"chrome": "Google Chrome", "brave": "Brave Browser"})

CASES = {   # phrases, many taken from real voice transcripts -> expected fields
    "Can you open my WhatsApp?": dict(kind="open", app="WhatsApp"),
    "Okay, I want you to open my WhatsApp right right now, buddy": dict(kind="open", app="WhatsApp"),
    "Okay so now I want you to open my WhatsApp yaar": dict(kind="open", app="WhatsApp"),
    "How are you open, my Google Chrome?": dict(kind="open", app="Google Chrome"),
    "Open brave browser": dict(kind="open", app="Brave Browser"),
    "chrome khol do bhai": dict(kind="open", app="Google Chrome"),
    "व्हाट्सएप खोलो": dict(kind="open", app="WhatsApp"),
    "open calculater": dict(kind="open", app="Calculator"),
    "Notes band karo": dict(kind="close", app="Notes"),
    "Bandha Rahul profile": dict(kind="profile", name="Rahul", browser=None),
    "Open my Google Chrome profile named Rahul": dict(kind="profile", name="Rahul", browser="Google Chrome"),
    "Can you open the Google Chrome profile named as Sam media 00": dict(kind="profile", name="Sam media 00", browser="Google Chrome"),
    "Open the personal profile": dict(kind="profile", name="personal", browser=None),
    "Open the brave personal profile": dict(kind="profile", name="personal", browser="Brave Browser"),
    "open chrome profile Rahul and open youtube": dict(kind="profile", name="Rahul", then="open youtube"),
    "Can you open my WhatsApp and message Arjun": dict(kind="wa", contact="Arjun", body=""),
    "I want you to send a message to Priya": dict(kind="wa", contact="Priya", body=""),
    "Send a message to my notes on WhatsApp": dict(kind="wa", contact="my notes", body=""),
    "message Priya saying I will be late": dict(kind="wa", contact="Priya", body="I will be late"),
    "Priya ko message karo ki main aa raha hoon": dict(kind="wa", contact="Priya", body="main aa raha hoon"),
    "no wait what time is it": dict(kind="time"), "time kya hua hai": None, "kitne baje": dict(kind="time"),
    "what's on my screen": dict(kind="read", region=None), "read the top": dict(kind="read", region="top"),
    "find New Conversation on screen": dict(kind="highlight", target="New Conversation"),
    "click on Sign in": dict(kind="click", target="Sign in", clicks=1), "double-click Report": dict(kind="click", clicks=2),
    "right click the file": dict(kind="click", button="right", target="file"),
    "press enter": dict(kind="keys", keys=["return"]), "new tab": dict(kind="keys"),
    "neeche scroll karo": dict(kind="scroll", direction="down"), "scroll up": dict(kind="scroll", direction="up"),
    "type hello world": dict(kind="type", text="hello world"),
    "volume up": dict(kind="volume", delta=15), "volume kam karo": dict(kind="volume", delta=-15), "set volume to 40": dict(kind="volume", level=40),
    "search youtube for lofi beats": dict(kind="url", site="youtube", query="lofi beats"),
    "google weather in Jaipur": dict(kind="url", site="google", query="weather in Jaipur"),
    "open youtube": dict(kind="url", label="youtube"), "open github.com": dict(kind="url", url="https://github.com"),
    "open notes and type buy milk": dict(kind="seq"),
    "stop": dict(kind="stop"), "ruko": dict(kind="stop"), "wait wait": None, "band karo": dict(kind="stop"), "cancel that": dict(kind="stop"),
    "jarvis": dict(kind="hello"), "quit jarvis": dict(kind="quit"), "battery": dict(kind="battery"),
    # ordinary conversation must never trigger anything
    "What the heck it's killing bro": None, "Meet you for what": None, "Ask me before you send a message okay": None,
    "Hey Arjun": None, "I was telling him that we should close the deal tomorrow": None, "the volume of work is high": None,
    "tell me that story again": None, "you should open up more to people": None, "close the door": None,
    "I sent a message to Priya yesterday": None, "why did he quit": None,
}
class T(unittest.TestCase):
    def test_cases(self):
        for text, want in CASES.items():
            with self.subTest(text):
                got = I.parse(text)
                if want is None:
                    self.assertIsNone(got)
                else:
                    self.assertIsNotNone(got)
                    self.assertEqual({k: got.get(k) for k in want}, want)
    def test_yes_no(self):
        for t in ("yes", "Haan", "yes send it", "okay", "bhej do"): self.assertTrue(I.is_yes(t), t)
        for t in ("no", "don't send it", "cancel", "stop", "nahi"): self.assertTrue(I.is_no(t), t)
        for t in ("yesterday was fun", "okay so he said no", "send it to Priya", "What the heck"): self.assertFalse(I.is_yes(t), t)
    def test_smart_switching(self): self.assertEqual([I.parse(t)["on"] for t in ("turn off smart switching", "turn smart model switching on")], [False, True])
    def test_highlight(self):
        for t, want in {"highlight the save button": ("save", "focus", None, False), "can you highlight save in red": ("save", "focus", "red", False), "circle the File menu": ("File", "circle", None, False),
                        "I can't find the settings button": ("settings", "focus", None, False), "highlight all the word Florida": ("Florida", "focus", None, True), "show me where bluetooth is on the screen": ("bluetooth", "focus", None, False),
                        "underline every total in green": ("total", "underline", "green", True), "draw an arrow to Export": ("Export", "arrow", None, False), "settings kahan hai": ("settings", "focus", None, False)}.items():
            i = I.parse(t); self.assertEqual((i["kind"], i["target"], i["shape"], i["color"], i["all"]), ("highlight",) + want, t)
        for t in ("highlight the video on the right", "highlight the text", "highlight the save button and click it", "circle back to that later please"): self.assertNotEqual((I.parse(t) or {}).get("kind"), "highlight", t)
    def test_body(self):
        self.assertEqual(I.message_body("Just say that I'm on my way"), "I'm on my way")
        self.assertEqual(I.message_body("Okay see you"), "Okay see you")
if __name__ == "__main__": unittest.main()
