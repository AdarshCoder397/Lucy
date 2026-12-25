"""Pure speech-to-intent parser (English, Hindi, Hinglish). No side effects, so it is fully testable."""
from __future__ import annotations
import difflib, re
from pathlib import Path

ALIASES = {
    "chrome": "Google Chrome", "google chrome": "Google Chrome", "brave": "Brave Browser", "brave browser": "Brave Browser",
    "whatsapp": "WhatsApp", "whats app": "WhatsApp", "what's app": "WhatsApp", "settings": "System Settings",
    "system preferences": "System Settings", "zoom": "zoom.us", "vs code": "Visual Studio Code", "vscode": "Visual Studio Code",
    "wispr": "Wispr Flow", "whisper flow": "Wispr Flow", "chat gpt": "ChatGPT", "docs": "Google Docs", "sheets": "Google Sheets",
    "slides": "Google Slides", "anti gravity": "Antigravity", "calender": "Calendar", "music app": "Music",
}
SITES = {
    "youtube": "https://www.youtube.com", "linkedin": "https://www.linkedin.com/feed/", "instagram": "https://www.instagram.com",
    "gmail": "https://mail.google.com", "google": "https://www.google.com", "github": "https://github.com",
    "reddit": "https://www.reddit.com", "twitter": "https://x.com", "x": "https://x.com",
    "wikipedia": "https://en.wikipedia.org", "whatsapp web": "https://web.whatsapp.com", "facebook": "https://www.facebook.com", "netflix": "https://www.netflix.com",
}

def discover_apps() -> dict:
    found = {}
    for root in ("/System/Applications", "/System/Applications/Utilities", "/Applications", Path.home() / "Applications"):
        for e in Path(root).glob("*.app"):
            found[e.stem.lower()] = e.stem
    if Path("/System/Library/CoreServices/Finder.app").exists():
        found["finder"] = "Finder"
    names = set(found.values())
    found.update({k: v for k, v in ALIASES.items() if v in names})
    return found

APPS = discover_apps()

def names(app, said):
    """True if the user's words name this app."""
    return any(re.search(rf"\b{re.escape(k)}\b", said, re.I) for k in [app.lower(), app.lower().split()[-1]] + [k for k, v in ALIASES.items() if v == app])

def match_app(name, apps=None):
    apps = APPS if apps is None else apps
    n = re.sub(r"^(?:the|my|a)\s+|\s+(?:app|application)$", "", name.lower().strip()).strip()
    if not n or len(n.split()) > 4:
        return None
    if n in apps:
        return apps[n]
    pre = [v for k, v in apps.items() if len(n) >= 4 and k.startswith(n)]
    if pre:
        return min(pre, key=len)
    c = difflib.get_close_matches(n, apps, 1, .8)
    return apps[c[0]] if c else None

_DEV = [("व्हाट्सएप", "whatsapp"), ("व्हाट्सऐप", "whatsapp"), ("वॉट्सऐप", "whatsapp"), ("क्रोम", "chrome"), ("ब्रेव", "brave"),
        ("यूट्यूब", "youtube"), ("गूगल", "google"), ("इंस्टाग्राम", "instagram"), ("कैलकुलेटर", "calculator"), ("नोट्स", "notes"),
        ("प्रोफाइल", "profile"), ("प्रोफ़ाइल", "profile"), ("स्क्रीनशॉट", "screenshot"), ("स्क्रीन", "screen"), ("मैसेज", "message"),
        ("बंद करो", "band karo"), ("बंद कर दो", "band karo"), ("खोल दो", "kholo"), ("खोलो", "kholo"), ("ओपन", "open"), ("रुको", "ruko"),
        ("करो", "karo"), ("नीचे", "neeche"), ("ऊपर", "upar"), ("स्क्रॉल", "scroll"), ("आवाज़", "volume"), ("आवाज", "volume"),
        ("बढ़ाओ", "badhao"), ("कम", "kam"), ("टाइम", "time"), ("समय", "time"), ("क्या", "kya"), ("कितने बजे", "kitne baje"),
        ("बैटरी", "battery"), ("लूसी", "lucy"), ("लुसी", "lucy"), ("ल्यूसी", "lucy"), ("हाँ", "haan"), ("हां", "haan"), ("नहीं", "nahi"), ("भेजो", "bhejo"), ("भेज दो", "bhej do")]

_LEAD = (r"^(?:(?:now )?what i (?:want|need)(?: you)? to do(?: is| and)?(?: just)?|okay|ok|alright|hey|hi|hello|yo|lucy|buddy|bro|bhai|yaar|yar|bandha|please|so|now|well|listen|just|like|uh+|um+|hmm+|and|"
         r"right(?:\s+right)*\s+now|go ahead(?:\s+and)?|"
         r"(?:can|could|would|will) you(?: please)?|(?:i|we) (?:want|need|would like|'d like) (?:you )?to|i wanna|how are you|let'?s|"
         r"zara|suno|acha|accha|mera|meri|mere)(?=[\s,]|$)[\s,]*")
_DIVERT = (r"^(?:no[\s,]+wait|wait[\s,]+wait|wait[\s,]+no|wait|hold on|instead|actually|change of plans?|forget (?:that|it)|never\s?mind|scratch that|"
           r"stop and|no no|nahi|arre)(?=[\s,]|$)[\s,]*")
_TAIL = r"[\s,]+(?:bitch|dude|dawg|right now|right|now|please|buddy|bro|yaar|yar|bhai|man|okay|ok|thanks|thank you|instead|(?<!to )(?<!message )(?<!text )(?<!tell )(?<!call )(?<!for )(?<!with )(?<!named )lucy|na|zara|for me)$"
STOP = re.compile(r"(?:please )?(?:stop|cancel|abort|wait|hold on|pause|ruko|ruk jao|ruk ja|bas|band karo|rehne do|chhodo|chodo|never ?mind|forget it)"
                  r"(?: (?:that|it|this|now|please|buddy|bro|lucy|yaar|bhai|everything|karo))*", re.I)
YES = re.compile(r"(?:yes|yeah|yep|yup|sure|ok(?:ay)?|haan?|ha|confirm|confirmed|do it|go ahead|send|send it|bhej do|bhejo|kar do|theek hai|correct)"
                 r"(?:[ ,]+(?:yes|please|send it|do it|go ahead|bhej do|kar do|bro|buddy|bhai|yaar|lucy))*", re.I)
NO = re.compile(r"(?:no|nope|nah|nahi|mat|mat bhejo|don'?t(?: send)?(?: it)?|do not(?: send)?(?: it)?|cancel(?: it| that)?|leave it|rehne do)(?:[ ,]+(?:no|please|don'?t send it|bro|bhai|yaar|lucy))*", re.I)

def romanise(s):
    for d, r in _DEV:
        s = s.replace(d, r)
    return s

def _strip(s, *pats):
    prev = None
    while prev != s:
        prev = s
        for p in pats:
            s = re.sub(p, "", s, flags=re.I).strip(" ,")
    return s

def clean(raw):
    s = romanise(raw.strip()).replace("’", "'")
    s = re.sub(r"\bminimise\b", "minimize", s, flags=re.I)
    s = re.sub(r"[?!।]+", " ", s)
    s = re.sub(r"[.,;\s]+$", "", re.sub(r"\s+", " ", s)).strip()
    return _strip(s, _DIVERT, _LEAD, _TAIL)

def _plain(raw):
    return re.sub(r"\s+", " ", re.sub(r"[^\w' \u0900-\u097f]", " ", romanise(raw))).strip()

def is_stop(raw): return bool(STOP.fullmatch(re.sub(r"^(?:(?:hey|ok|okay|no) )?lucy ", "", _plain(raw), flags=re.I)))
def is_yes(raw): return bool(YES.fullmatch(_plain(raw)))
def yes_and(raw):
    """'Yes, share it to Arjun' -> 'share it to Arjun'. '' if it isn't a yes, or takes it back."""
    m = re.match(r"(?:yes|yeah|yep|yup|sure|haan?|go ahead)\b\s+(?:and |aur |please |bro |lucy )*(.+)", _plain(raw), re.I)
    return m.group(1) if m and not re.search(r"\b(?:but|not|no|don'?t|wait|nahi|mat|lekin|except|instead|change|stop|cancel|first|pehle)\b", m.group(1), re.I) else ""
_FINE = set("yes yeah yep yup sure ok okay haan han ha please do it that this click press send go ahead and you have full freedom to things anything everything with without asking permission me my can always just bro buddy bhai yaar lucy kar karo do bhej the all full complete already told said i thing now".split())
def answer(text, question, alt=""):
    """What the user said to a yes/no question, when the microphone may have caught Lucy asking it: 'yes', 'no', 'echo' (only its own voice), or what is left once the question is taken out."""
    def cut(t):
        ws, q = _plain(t).lower().split(), _plain("should i " + question).lower().split(); best = (0, 0)
        for i in range(len(ws)):
            for n in range(min(3, len(q)), len(q) + 1):
                part = ws[i:i + n]
                if len(part) == n:
                    s = difflib.SequenceMatcher(None, " ".join(part), " ".join(q[-n:])).ratio()
                    if s >= .8 and i <= 2 and n * s > best[0]: best = (n * s, i + n)
        return " ".join(ws[best[1]:]), bool(best[1])
    def read(t):
        rest, asked = cut(t); ws = rest.split()
        if not ws: return "echo" if asked else ""
        if is_no(rest) or re.search(r"\b(?:no|not|don'?t|nahi|mat|wait|stop|cancel|instead|but)\b", rest): return "no" if is_no(rest) else rest
        if is_yes(rest) or (ws[0] in ("yes", "yeah", "yep", "yup", "sure", "haan", "ok", "okay") and set(ws) <= _FINE): return "yes"
        return rest
    a = read(text); return "yes" if a == "echo" and alt and read(alt) == "yes" else a

FREEDOM = re.compile(r"\b(?:full|complete|total|all the) (?:freedom|permission|control)\b|\b(?:don'?t|do not|stop|never|no need to) (?:keep )?ask(?:ing)? (?:me )?(?:for )?(?:my )?(?:permissions?|anything|questions|every ?time|again(?: and again)?|small things|for (?:every|each)thing)\b|\bwithout asking(?: me| for my permission)?$", re.I)
def frees(raw):
    """'You have full freedom, don't ask me': only that, with no job in the same sentence."""
    return bool(FREEDOM.search(_plain(raw))) and set(_plain(raw).lower().split()) <= _FINE | set("small basic question questions ask asking asked again don't dont not stop never no need for every each everything everytime time i want your own on things from or permissions keep of a from control total little anymore".split())

_TIMES = {"five": 5, "ten": 10, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50}
def connecting(raw):
    """'start sending the connection requests from my sheet, 30 today from the Asha account' -> the job, or None."""
    row, low = _row(_plain(raw).lower()); going = bool(row or re.search(r"\b(?:start|continue|resume|keep|carry on)\b", low))
    if re.search(r"\b(?:close|quit|open|switch|change)\b.{0,70}\b(?:brave|chrome)\b.{0,40}\bprofiles?\b|\b(?:close|quit|switch|change)\b.{0,40}\bprofiles?\b", low): return None          # there is more to do than the requests
    if not re.search(r"\bsend(?:ing)? (?:out )?(?:the |more |these |those |\d+ )*connections" + "?" * going + r"\b|\b(?:connection|connect|linked ?in|linkin)\b.*\b(?:requests?|invit\w*)\b|\b(?:requests?|invit\w*)\b.*\b(?:linked ?in|linkin|leads|connection)\b", low): return None
    if not re.search(r"\b(?:send(?:ing)?|start|continue|resume|keep|carry on|bhej\w*|do)\b", low) or re.search(r"\b(?:don'?t|do not|how|why|did|have you|stop|cancel|accept\w*|withdraw|mat|nahi|latest lead|message)\b(?!.*\b(?:start|now) (?:sending|start))", low): return None
    if not going and not re.search(r"\b(?:connections|requests|invites|invitations|sheet|leads|each|every|one by one|all|today'?s?|\d+|" + "|".join(_TIMES) + r")\b", low): return None
    n = re.findall(r"(?<!till )(?<!until )(?<!upto )(?<!up to )\b(\d{1,3}|" + "|".join(_TIMES) + r")\b(?= (?:\w+ ){0,3}?(?:requests?|connections?|invit\w*|leads|profiles|people))", low); a = re.findall(r"\b(?:from|using|with|for|it'?s|it is|that'?s|on|under|as) (?:the |my )?(\w+?)(?:'?s)? (?:linked ?in )?account\b", low)
    return {"kind": "connect", "count": (_TIMES.get(n[-1]) or int(n[-1])) if n else None, "account": a[-1] if a and a[-1] not in ("my", "this", "same", "some", "linkedin", "that", "the", "her", "his", "their", "your", "our", "wrong", "right", "correct", "other", "another", "different", "sending", "an", "one", "google", "new") else "", "today": bool(re.search(r"\b(?:today|aaj)\b", low)), **({"row": row} if row else {})}

_ONES = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split())}; _ONES.update(oh=0)
_TENS = {w: 10 * i for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
_NUM = "|".join([*_ONES, *_TENS, "hundred"])
def _said_number(m):
    """'six ninety two', 'six nine two' and 'six hundred and ninety two' -> 692. A lone 'six' may be half a number, so it stays a word."""
    out, ws = "", [w for w in m.group(0).split() if w != "and"]
    if len(ws) < 2: return m.group(0)
    for i, w in enumerate(ws):
        if w == "hundred": out += "" if i + 1 < len(ws) else "00"; out += "0" if ws[i + 1:i + 2] and len(ws[i + 1:]) == 1 and ws[i + 1] in _ONES and _ONES[ws[i + 1]] < 10 else ""
        elif w in _TENS: out += str(_TENS[w])
        else: out = out[:-1] + str(_ONES[w]) if i and ws[i - 1] in _TENS and 0 < _ONES[w] < 10 else out + str(_ONES[w])
    return out
_ROWS = r"(?:road|role|roll|raw|roe|rule|wrong|rho|rope)"
UNHEARD = re.compile(rf"\b(?:row|{_ROWS}) (?:number|no)(?: is)?$", re.I)          # the number itself is still to come
def names_row(raw): return bool(re.search(rf"\b(?:row|{_ROWS}) (?:number|no)\b", _plain(raw), re.I))
def digits(raw): return set(re.findall(r"\d+", _row(_plain(raw).lower())[1])) | {str(_row(_plain(raw).lower())[0])}

def _row(low):
    """(row number or None, the sentence without it): 'from the 5 7 2 row' -> 572."""
    low = re.sub(rf"\b(?:{_NUM})(?: (?:and )?(?:{_NUM}))*\b", _said_number, low)
    low = re.sub(r"\b\d(?: \d\b)+", lambda m: m.group(0).replace(" ", ""), low); m = re.search(r"\b(?:row (?:number |no )?|(?:road|role|roll|raw|roe|rule|wrong|rho|rope) (?:number|no) )(?:is )?(\d{1,5})\b|\b(\d{1,5})(?:st|nd|rd|th)? row\b", low)          # "row" is often heard as "road"
    return (int(m.group(1) or m.group(2)), low[:m.start()] + " " + low[m.end():]) if m else (None, low)

AGAIN = r"(?:do|start|repeat|continue|carry on|keep)(?: doing)?(?: with)? the same(?: things?| work| task| job)?|same thing|wahi (?:kaam )?(?:karo|kar do)|send(?:ing)? (?:out )?(?:the |more |those )*(?:linked ?in |connection )*(?:requests|connections|invit\w+)"
def same_again(raw):
    """'then do the same from row 572' -> {'row': 572}, or None if that isn't all it says."""
    row, low = _row(_plain(raw).lower())
    return {"row": row} if re.fullmatch(rf"(?:(?:and|then|aur|now|please|bro|lucy|okay|ok|phir) )*(?:{AGAIN})(?: (?:again|there|here|now|please|in|on|for|from|with|it|this|that|the|one|profile|account|sheet|too|as|well|onwards?|starting))*", re.sub(r"\s+", " ", low).strip()) else None

def to_row(raw):
    """'go to the row number 632' -> 632, if that is all it says."""
    row, low = _row(_plain(clean(raw)).lower())
    return row if row and re.fullmatch(r"(?:(?:go|jump|move|scroll|take|me|back|down|up|over|to|on|the|and|now|i|want|you|please|straight|directly|in|sheet|this) ?)+", re.sub(r"\s+", " ", low).strip() + " ") and re.search(r"\b(?:go|jump|move|scroll|take)\b", low) else None

def agrees(raw):
    """The answer to "is this really the right account?": 'yes', 'no' or None if it is about something else."""
    low = _plain(raw).lower()
    if is_no(raw) or re.search(r"\b(?:not|isn'?t|wrong|no|nahi|don'?t|different)\b", low): return "no" if is_no(raw) or re.search(r"\b(?:wrong|not (?:the |her |his |their |my )?(?:right|same|account|her|his|him))\b", low) else None
    if is_yes(raw) or re.match(r"(?:yes|yeah|yep|haan)\b", low) or re.search(r"\b(?:it'?s|its|that'?s|this is|it is|that is|they'?re|she'?s|he'?s)\b(?: \w+){0,3}? (?:her|his|their|my|hers|theirs|mine|right|same|correct|fine|okay|ok)\b", low) or re.match(r"(?:just )?(?:continue|carry on|go on|keep going|go ahead|same person|chalu rakho|haan)\b", low): return "yes"
    return None

def moving(raw):
    """'copy the sheet link and open it in the X profile, then do the same from row 572' -> the job, or None."""
    row, low = _row(_plain(raw).lower()); work = re.search(rf"\b(?:{AGAIN})\b|\bsend(?:ing)? (?:out )?(?:the |more |those )*(?:linked ?in |connection )*(?:requests?|connections?|invit\w+)\b", low)
    if not (work or re.search(r"\b(?:sheet|spreadsheet)\b", low)) or not re.search(r"(?<!linkedin )\bprofile\b", low) or not re.search(r"\b(?:open|paste|pay|switch|change|kholo|khol|go to)\b", low): return None
    if re.search(r"\b(?:close|quit|band|untitled|new sheet|blank|another|each|every|don'?t|why|how|did)\b", low): return None
    who = [a for a in re.findall(r"\b(\w+)(?:'?s)? sending account\b|\bsending account (?:is |as )?(\w+)", low)]; who = next((x for t in who for x in t if x), "")
    return {"kind": "move", "browser": "Brave Browser" if re.search(r"\bbrave\b", low) else "Google Chrome" if re.search(r"\bchrome\b", low) else None, "text": raw, "row": row, "again": bool(work), "account": "" if who in ("the", "my", "same", "their", "a") else who}

_DO = r"(?:(?:then|please|just|also|and|now) )*(?:(?:i|we) (?:want|need|would like) (?:you )?to|you (?:have|need|can|should|must|will)|can you|could you|open|text|send|message|tell|play|close|quit|go|switch|start|remind|say|let|ask|search|lock|write|make|turn|show|call|do|take|put|copy|continue)\b"
_ENDED = r"(?:done|finish\w*|complet\w*|over|through|ends?|sent)"
_JOBS = r"(?:you(?:'re|r| are| have)?|it(?:'s| is)?|that(?:'s| is)?|this|everything|all|(?:the |these |those |all )*(?:linked ?in |connection )*(?:requests?|connections?|invit\w+|job|task|work|sheet|rows))"
def afterwards(raw):
    """(what to do now, what to do when the running job is finished), or None. 'Once you're done sending the requests, open WhatsApp and …'"""
    t = re.sub(r"^(?:(?:so|okay|ok|and|also|now|hey|listen|remember|please|yes|bro|bhai) )+", "", re.sub(r"[,.]+(?=\s|$)", "", " ".join(raw.split())), flags=re.I); f = re.I
    m = re.match(rf"(?:once|when|whenever|after|as soon as) (?=(?:\w|')+)(?!i\b|i'm\b|he\b|she\b|they\b)(?:{_JOBS}\b.{{0,70}}?\b{_ENDED}|{_ENDED}|sending|that|this|it)\b(?: (?:with )?(?:sending |doing )?{_JOBS}(?=\s))?(?: (?:sending|doing|with|out|the|all|of|these|those|linked ?in|connections?|requests?|invit\w+|it|that|them|this|job|work|everything|been|sent|done|finished|\d+))* (?={_DO})(.+)$", t, f)
    if m: return "", m.group(1)
    m = re.match(r"(?:(?:jab|jaise hi) .{0,60}?\b(?:ho ja\w*|khatam\w*(?: ho ja\w*)?|complete ho\w*)|(?:.{0,60}\b(?:hone|ho jane|bhejne|khatam karne) ke|(?:uske|iske)) baad)\b (?:to |toh |tab )?(.+)$", t, f)
    if m: return "", m.group(1)
    m = re.match(rf"(.+?) (?:and |then |and then )*((?:once|when|after|as soon as) (?:{_JOBS} ).*)$", t, f)
    if m and re.match(_DO, t, f):
        rest = afterwards(m.group(2))
        if rest and not rest[0]: return m.group(1), rest[1]
        told = re.search(r"\b(?:that|saying|ki)\b", m.group(1), f)          # "text them that we'll meet once it is over": that is the message
        if re.search(rf"\b{_ENDED}\b", m.group(2), f) and len(m.group(2).split()) <= 12 and (not told or re.search(r"\b(?:requests?|connections?|sending|you(?:'re|r)?)\b", m.group(2), f)): return "", m.group(1)
    m = re.match(rf"(.*\b(?:requests?|connections?|invit\w+)\b.*?) (?:and then|then|and after that|after that|uske baad) (?={_DO}|whatsapp)(.+)$", t, f)
    return (m.group(1), m.group(2)) if m else None

def diverts(raw): return bool(re.match(_DIVERT, _plain(raw), re.I))
def is_no(raw): return bool(NO.fullmatch(_plain(raw))) or is_stop(raw)
def addressed(raw): return bool(re.search(r"\blucy\b", romanise(raw), re.I))

def message_body(raw):
    """Strip 'just say that ...' wrappers from dictated message text, keep the rest as spoken."""
    s = _strip(raw.strip(), r"^(?:okay|ok|lucy|just|please)[\s,]+(?=(?:just|say|tell|write|type|bolo|likho)\b)")
    s = re.sub(r"^(?:(?:just )?(?:say|write|type)(?: that)?|tell (?:him|her|them)(?: that)?|(?:bolo|likho)(?: ki)?)[\s,]+", "", s, flags=re.I)
    return s.strip(" ,") or raw.strip()

SHORTCUTS = {
    "new tab": ["cmd", "t"], "close tab": ["cmd", "w"], "close this tab": ["cmd", "w"], "close the tab": ["cmd", "w"], "refresh": ["cmd", "r"], "reload": ["cmd", "r"], "copy": ["cmd", "c"],
    "paste": ["cmd", "v"], "undo": ["cmd", "z"], "redo": ["cmd", "shift", "z"], "save": ["cmd", "s"], "select all": ["cmd", "a"],
    "find": ["cmd", "f"], "enter": ["return"], "return": ["return"], "escape": ["escape"], "tab": ["tab"], "space": ["space"],
    "go back": ["cmd", "["], "go forward": ["cmd", "]"], "minimize": ["cmd", "m"], "minimize this": ["cmd", "m"], "minimize this window": ["cmd", "m"], "minimize the window": ["cmd", "m"], "next tab": ["ctrl", "tab"], "new window": ["cmd", "n"],
}
SHORTCUTS.update({k + t: ["cmd", "r"] for k in ("reload", "refresh") for t in (" the page", " this page", " page", " it", " this")})
_BRAIN = r"(codex|codecs|kodex|chat ?gpt|open ?ai|claude|claud|cloud|anti ?gravity|gemini)"
def brain_name(w): return "antigravity" if re.match(r"anti|gem", w) else "claude" if w.startswith("cl") else "codex"
TWO = re.compile(r"\b(?:and|then|aur|phir)\s+(?:then\s+|phir\s+)?(?:scroll|open|click|play|pause|write|type|press|go|close|search|send|make|draw|tell|show|read|copy|save|pick|find|work|calculate|add|put|turn|start|minimi[sz]e|message|switch)\b", re.I)
VAGUE = re.compile(r"(?:to |a |an |the )*(?:me|us|him|her|them|it|this|that|everyone|someone|somebody|saying|again|back)\b", re.I)      # needs context
DESCRIBED = re.compile(r"\b(?:that (?:says|is|was|has)|which|side|corner|first|second|third|last|next to|below|above|under|near|video|picture|photo|one|wala|wali|it|this)\b", re.I)
_WA = r"(?:\s+(?:on|in|pe|par)\s+whats\s?app)?"

COMPOSE = re.compile(r"\b(?:poems?|haikus?|essays?|story|stories|paragraphs?|e-?mails?|letters?|lines?|jokes?|summary|captions?|lists?|repl(?:y|ies)|about|"
                     r"something|kuch|(?:in|into|on) (?:the |my )?(?:notes?|textedit|word|pages|docs?|chrome|whats ?app|mail|gmail|excel|sheets?))\b", re.I)
STEER = re.compile(r"(?:no|nahi|not|wait|actually|instead|also|and|now|then|next|make|change|use|open|close|go|write|type|click|press|put|add|remove|delete|don'?t|do|"
                   r"move|draw|scroll|send|try|stop|faster|slower|bigger|smaller|more|less|again|undo|show|find|search|play|select|save|create|start|bro|lucy|"
                   r"karo|likho|kholo|aur|ab|phir|can you|could you|i want|i said|i need|let'?s)\b", re.I)
def steers(raw): return addressed(raw) or bool(STEER.match(_strip(_plain(raw), r"^(?:ok(?:ay)?|hey|bro|please|yaar|bhai)\b\s*")))

def _open_target(t):
    t = re.sub(r"^(?:the|my|app|a)\s+", "", t.strip(), flags=re.I)
    t = re.sub(r"\s+(?:app|application|website|site)$", "", t, flags=re.I).strip()
    low = t.lower()
    if low in SITES:
        return {"kind": "url", "url": SITES[low], "label": t}
    dom = re.sub(r"\s*(?:\.|\bdot\b)\s*", ".", low)
    if re.fullmatch(r"(?:[a-z0-9-]+\.)+(?:com|org|net|io|ai|in|co|xyz|dev|app)(?:/\S*)?", dom):
        return {"kind": "url", "url": "https://" + dom, "label": dom}
    app = match_app(low)
    return {"kind": "open", "app": app} if app else None

def _profile(s):
    m = re.fullmatch(r"(?:.{0,30}\b)?(?:switch|change)(?: over)?(?: to)?(?: the| my)?(?: google| chrome| brave)* (?:account|profile)s?(?: (?:in|on) (?:google |chrome |brave )+)?(?: (?:to|into) (?:the |my )?(.{2,40}))?", s, re.I) or re.fullmatch(r"(?:switch|change)(?: over)? to (?:the |my )?(.{2,40}?) (?:chrome )?account", s, re.I)
    if m and not re.search(r"\bprofile\b", m.group(1) or "", re.I): return {"kind": "profile", "name": (m.group(1) or "").strip(), "browser": "Brave Browser" if re.search(r"\bbrave\b", s, re.I) else None, "then": "", "account": not re.search(r"\b(?:profile|chrome|brave)\b", s, re.I)}
    if not re.search(r"\bprofile\b", s, re.I) or re.search(r"\blinked ?in profile\b|\b(?:sheet|spreadsheet|tab|document|file|link|video)\b(?=.*\bprofile\b)", s, re.I):
        return None
    if re.search(r"\b(?:youtube|gmail|website|site|page|search|look for|play|write|type|send|message|check (?!it|that))\b(?=.*\bprofile\b)", s, re.I): return None          # more than a switch: the brain does all of it
    if re.search(r"\b(?:close|quit|band)\b", s, re.I): return None          # nothing of it may be dropped
    whole = s; b = "Brave Browser" if re.search(r"\bbrave\b", s, re.I) else "Google Chrome" if re.search(r"\bchrome\b", s, re.I) else None
    then = ""
    m = re.match(r"(.*?\bprofile\b.*?)\s+(?:and|aur)\s+(?:then\s+)?(.+)$", s, re.I)
    if m:
        s, then = m.group(1), m.group(2)
        if (parse(then) or {"kind": "read"})["kind"] in ("read", "find", "seq", "type", "keys", "scroll"): return None          # the rest needs thinking, and must not be dropped
    s = re.sub(r"\b(?:while|no|nope|okay|ok|now|i|want|need|you|can|could|it|this|that|just|with|open|switch|change|launch|use|go|and|then|aur|please|up|to|the|my|in|on|google|chrome|brave|browser|kholo|khol|do|karo|wala|wali|ko|mein|me|se)\b", " ", s, flags=re.I)
    a, _, z = re.sub(r"\s+", " ", s).partition("profile")
    name = re.sub(r"^(?:\s*(?:named|called|name|as|is|of|for))+", "", z, flags=re.I).strip() or a.strip()
    return {"kind": "profile", "name": name, "browser": b, "then": then, "said": whole} if name and len(name.split()) <= 9 else None

def parse(raw):
    """Return an intent dict, or None if this is not a built-in command."""
    s = re.sub(r"^(open|close|launch|click|find|search|switch to),\s*", r"\1 ", clean(raw), flags=re.I); low = s.lower(); plain = _plain(raw).lower()
    if is_stop(raw):
        return {"kind": "stop"}
    low = re.sub(r"\b(?:thoda|thodi|zara)(?: sa| si)?\s+", "", low)
    if re.fullmatch(r"(?:quit|exit|shut ?down|band karo)(?: down)? (?:lucy|yourself|everything|the orb|orb)|(?:lucy )?(?:quit|exit|shut ?down)", plain) \
            or re.fullmatch(r"(?:close|turn off|switch off|stop running|band ho ja\w*|band kar\w*)(?: (?:yourself|yourself down|lucy|the orb|khud ko))|(?:turn|switch|shut|close) yourself (?:off|down)|(?:lucy |khud ko |tum )?band ho ja\w*", re.sub(r"\s+", " ", re.sub(r"^(?:(?:hey|ok|okay) )?lucy[ ,]+(?=\w)|(?<=yourself)[ ,]+lucy\W*$|(?<=yourself down)[ ,]+lucy\W*$", "", raw.lower())).strip(" .!?,")):
        return {"kind": "quit"}
    if frees(raw): return {"kind": "free", "on": True}
    if re.fullmatch(r"(?:always |please )?ask me (?:first|before (?:you )?(?:do|click|send)(?:ing)? (?:anything|everything|connection requests|requests))", plain): return {"kind": "free", "on": False}
    job = moving(raw) or connecting(raw)
    if job: return job
    if to_row(raw): return {"kind": "row", "row": to_row(raw)}
    if re.fullmatch(r"(?:show |tell |give )?(?:me )?(?:what (?:all )?(?:have|did) you (?:do|done|get done)(?: for me)?(?: today| so far)*|(?:your |the )?(?:track record|activity|report|stats)(?: for today| today)?|how (?:are|have) you (?:doing|been doing|done)(?: today| so far)+|what (?:did you get|have you got(?:ten)?|did you do) wrong(?: today)?)", low): return {"kind": "learned", "op": "track"}
    if re.fullmatch(r"(?:open|show|go to|kholo)(?: me)? (?:my |the |that )?(?:leads? |outreach |google |linkedin )*(?:spread ?)?sheets?(?: again| kholo)?", low) and "google sheets" not in low: return {"kind": "sheet"}
    if not low:
        return {"kind": "hello"} if re.search(r"\b(?:hi|hello|hey|yo|lucy)\b", plain) else None

    # information
    if re.fullmatch(r"(?:what(?:'s| is)? (?:the )?|tell me (?:the )?|current )?time(?: is it| kya (?:hua|hai|ho raha hai)| batao)?|what time is it.*|kitne baje(?: hain| hai)?", low):
        return {"kind": "time"}
    if re.fullmatch(r"(?:what(?:'s| is)? |tell me )?(?:the |today'?s )?(?:date|day)(?: is it| today| is it today)?|what(?:'s| is) today'?s (?:date|day)|aaj (?:kya|kaun sa|konsa) (?:date|din|tareekh) hai", low):
        return {"kind": "date"}
    if re.fullmatch(r"(?:what(?:'s| is)? |how much |check )?(?:the |my )?battery(?: (?:level|percentage|status|left|do i have|kitni hai))*", low):
        return {"kind": "battery"}
    if re.fullmatch(r"(?:take |capture |grab )?(?:a |the )?screen ?shot(?: lo| le lo| karo)?", low):
        return {"kind": "screenshot"}

    # reading the screen
    m = re.fullmatch(r"read (?:the )?(?:(top|bottom|left|right|middle)(?: side| half| part)?(?: of (?:the |my )?(?:screen|page|window))?|(?:my |the |this )?(?:screen|page|window)|this)", low)
    if m:
        return {"kind": "read", "region": m.group(1)}
    if re.fullmatch(r"(?:what(?:'s| is)|describe|tell me what(?:'s| is)) (?:there )?(?:on |in )?(?:my |the |this )?(?:screen|page|window)(?: right now| showing)?|what (?:do|can) you see(?: on (?:my |the )?screen)?|what am i looking at|(?:meri |mere )?screen (?:pe|par) kya hai", low):
        return {"kind": "read", "region": None}

    # messaging: before open/click so "open whatsapp and message X" lands here
    pre = r"(?:open (?:my |the )?whats ?app and (?:then )?)?"
    m = re.fullmatch(pre + r"(?:send (?:a |the )?(?:whats ?app )?(?:message|text|msg) to|send (?:a )?whats ?app to|message|text|whats ?app|tell) (.+?)" + _WA + r"\s*(?:,|:|saying(?: that)?|that says|that|ki|and (?:say|tell (?:him|her|them)))\s+(.+)", s, re.I)
    if m and not VAGUE.match(m.group(1)):
        return {"kind": "wa", "contact": m.group(1).strip(), "body": m.group(2).strip()}
    m = re.fullmatch(r"(.+?) ko (?:whats ?app |ek )?(?:pe |par )?(?:message|msg|text)(?: karo| bhejo| bhej do| kar do)?(?: ki (.+))?", s, re.I)
    if m:
        return {"kind": "wa", "contact": m.group(1).strip(), "body": (m.group(2) or "").strip()}
    m = re.fullmatch(pre + r"(?:send (?:a |the )?(?:whats ?app )?(?:message|text|msg) to|message|text|open (?:the |my )?chat (?:with|of)) (.+?)" + _WA, s, re.I)
    if m and not VAGUE.match(m.group(1)) and m.group(1).lower() != "whatsapp" and len(m.group(1).split()) <= 4:
        return {"kind": "wa", "contact": m.group(1).strip(), "body": ""}

    p = _profile(s)
    if p:
        return p

    if re.fullmatch(r"(?:clear|remove|erase|hide|get rid of) (?:the |all |all the |my |your )*(?:drawings?|annotations?|markings?|marks)(?: (?:on|from) (?:the |my )?screen)?", low):
        return {"kind": "undraw"}

    # what it has learnt, and jobs that go on until "stop"
    if re.fullmatch(r"(?:what|kya)(?: all)? (?:have|did|do) you (?:learn(?:ed|t)?|know how to do)(?: so far| from me| yet| by yourself)*|(?:tell me |show me )?what you(?:'ve| have)? learn(?:ed|t)", low): return {"kind": "learned", "op": "tell"}
    if re.fullmatch(r"(?:forget|delete|clear|erase|wipe) (?:everything |all |all of |what(?:ever)? |the things )*(?:that )?(?:you(?:'ve| have)? learn(?:ed|t)|your (?:memory|learning|lessons))(?: so far| from me)?", low): return {"kind": "learned", "op": "forget"}
    m = re.fullmatch(r"(?:keep (?:on )?|continuously |automatically |auto ?)(?:scroll|swip|go|chang|play|watch)(?:p?ing|e|ing)?(?: (?:through|on|to|down|the|my|instagram|youtube|next))* (?:reels?|shorts)(?: (?:on|in) (?:instagram|youtube))?(?: every (\w+) sec(?:ond)?s?)?(?: (?:until|till|unless|jab tak)\b.*| continuously| forever| automatically)?", low)
    if m:
        n = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen".split())} | {"twenty": 20, "thirty": 30, "sixty": 60}
        return {"kind": "repeat", "every": int(m.group(1)) if (m.group(1) or "").isdigit() else n.get(m.group(1))}
    m = re.fullmatch(r"(?:close|quit|exit|band karo) (?:down )?(?:all|every|sab|saare)(?: of)?(?: (?:the|my|other|open|running))* ?(?:apps?|applications?|programs?|apps? band karo)?(?: (?:except|but|other than|apart from)(?: for)? (?:the |my )?(.+))?", low)
    if m and re.search(r"app|prog", low): return {"kind": "close_all", "keep": m.group(1) or ""}

    # scrolling, typing, shortcuts
    if re.fullmatch(r"(?:again|once more|(?:a (?:little |bit )?|little |some )?more|keep going|aur|thoda aur|phir se)", low): return {"kind": "more"}
    m = re.fullmatch(r"(?:please )?(?:(?:keep (?:on )?|continuously |slowly )scroll(?:ing)?(?: (?:the page|slowly))*(?: (down|up))?(?: (?:the page|slowly))*|scroll (?:the page )?(down|up) (?:slowly|continuously|until i (?:say|tell you to) stop)|scroll karte raho)", low)
    if m: return {"kind": "glide", "direction": "up" if "up" in m.groups() else "down", "end": False}
    m = re.fullmatch(r"(?:please )?(?:scroll|go|take me|jump)(?: (?:all the way|right|down|up))*(?: to)? (?:the )?(?:very )?(bottom|end|top|start|beginning)(?: of (?:the |this )?(?:page|document|chat))?", low)
    if m: return {"kind": "glide", "direction": "down" if m.group(1) in ("bottom", "end") else "up", "end": True}
    m = re.fullmatch(r"(?:(?:keep |please )?scroll(?: (?:to|a bit|a little|the page))* (down|up)(?: a bit| a little| more)?|(neeche|upar)(?: scroll)?(?: karo| kar do)?|scroll (neeche|upar)(?: karo)?)", low)
    if m:
        return {"kind": "scroll", "direction": "up" if set(m.groups()) & {"up", "upar"} else "down"}
    m = re.fullmatch(r"type(?: (?:out|that))? (.+)", s, re.I)          # only "type" is literal; "write ..." needs thought
    if m and not COMPOSE.search(m.group(1)):
        return {"kind": "type", "text": m.group(1)}
    k = re.sub(r"^(?:press|hit|open (?:a )?|do )\s*(?:the )?|\s+(?:key|button)$", "", low).strip()
    if k in SHORTCUTS and not (k == "find" and low != "find"):
        return {"kind": "keys", "keys": SHORTCUTS[k], "label": k}

    m = re.fullmatch(r"(?:(?:make|turn|put) (?:it|this|that|the (?:video|window)|video)(?: in(?:to)?| on)? |go |enter |open (?:in )?)?(?:full ?screen)(?: mode)?(?: please| karo| kar do)?|((?:exit|leave|close|come out of|get out of|minimi[sz]e|stop) (?:the )?full ?screen(?: mode)?)(?: please)?", low)
    if m: return {"kind": "fullscreen", "on": not m.group(1)}

    # pointing and clicking
    if not re.search(r"\b(?:and|then|aur|phir)\b", low) and len(low.split()) <= 12:
        t = re.sub(r"^(?:(?:can|could|will) you |please |just |help me )+|(?: (?:please|for me|to me))+$", "", s, flags=re.I)
        t, _, tint = re.fullmatch(r"(.+?)(?:( in| with)(?: a)? (red|blue|cyan|green|yellow|orange|purple|pink|white)(?: colou?r)?)?", t, re.I).groups()
        m = re.fullmatch(r"(highlight|spotlight|circle|underline)(?: (?:out|around))? (?!back\b)(.+)|(?:draw|put|make) (?:a |an )?(circle|box|line|arrow)(?: (?:around|on|over|under|below|at|to|towards|pointing (?:at|to)))+ (.+)|"
                         r"(?:i )?(?:can'?t|cannot|can not|couldn'?t|am not able to) (?:find|see|spot|locate) (.+)|(?:show me )?where(?:'s| is| are)? (.+?)(?: is| are)?|(?:find|locate|show me) (.+?) on (?:my |the |this )?(?:screen|page|window)|(.+?) (?:kahan|kaha|kidhar) (?:hai|he|h)(?: .*)?", t, re.I)
        if m:
            verb, thing = (m.group(1) or m.group(3) or "").lower(), next(g for g in (m.group(2), m.group(4), m.group(5), m.group(6), m.group(7), m.group(8)) if g)
            thing = re.sub(r"^(?:to me )?(?:where )?(?:is )?", "", re.sub(r"(?: (?:on|in) (?:my |the |this )?(?:screen|page|window))$", "", thing, flags=re.I), flags=re.I)
            every = re.match(r"(?:all(?: of)?|every|each)(?: the)? ", thing, re.I); thing = re.sub(r"^(?:all(?: of)?|every|each)?\s*(?:the |my |a |an |word |words )*", "", thing, flags=re.I)
            thing = re.sub(r"(?: (?:button|link|icon|tab|option|word|text|menu|is|are))+$", "", thing, flags=re.I).strip()
            asked = bool(verb) or re.search(r"screen|page|window|button|link|icon|\btab\b|option|find|spot|locate|kahan|kaha|kidhar", low)
            if thing and asked and not DESCRIBED.search(thing) and len(thing.split()) <= 6 and thing.lower() not in ("anything", "something", "everything", "text", "links", "buttons", "words", "mouse", "cursor", "mistakes", "errors"):
                return {"kind": "highlight", "target": thing, "shape": {"highlight": "focus", "spotlight": "focus", "line": "underline", "": "focus"}.get(verb, verb), "color": (tint or "").lower() or None, "all": bool(every)}
            if verb: return None                             # a description, not a name: the brain looks for it
    t = re.sub(r"^(?:(?:can|could|will) you |please |just |now |then |okay |ok |yes |lucy )+|(?: (?:please|for me|to me|now|right now|once|then))+$", "", re.sub(r"[.,!?]+", "", s), flags=re.I)
    m = re.fullmatch(r"(double|right)?[ -]*(click|tap|press|hit|select|open)(?: on)? (?:that|it|this|there|here|(?:that|this|the same)(?: (?:one|button|link|icon|option|thing|menu|tab))|(?:the (?:one|thing|button|link) |what )(?:that )?you (?:just )?(?:showed|highlighted|marked|pointed|circled)(?: (?:me|at|to|out))*)", t, re.I) or \
        re.fullmatch(r"(?:(double|right)[ -]*)?(?:us+|is+|usi|isi|wahan?|vahan?|yahan?)(?: (?:pe|par|per|ko|wale))* (click|tap)(?: (?:kar\w*|do|de|dena|na))*", t, re.I)
    if m:                                                   # what was just pointed out; if nothing was, the brain works it out
        w = (m.group(1) or "").lower(); return {"kind": "click_shown", "sure": m.group(2).lower() in ("click", "tap"), "button": "right" if w == "right" else "left", "clicks": 2 if w == "double" else 1}
    if re.match(r"(?:double |right )?(?:click|tap)\b", t, re.I): s = t
    m = re.fullmatch(r"(double|right|triple)?[ -]*(?:click|tap)(?: on)?(?: the| that)? (.+?)(?: button| link| icon)?(?: on (?:the |my )?screen)?", s, re.I)
    if m and DESCRIBED.search(m.group(2)): return None              # a description, not a label: the brain finds it
    if m and (m.group(1) or "").lower() != "triple":
        w = (m.group(1) or "").lower()
        return {"kind": "click", "target": m.group(2), "button": "right" if w == "right" else "left", "clicks": 2 if w == "double" else 1}
    m = re.fullmatch(r"(?:where(?:'s| is)|find|point (?:at|to)|hover (?:over|on)|move (?:the cursor )?to|look for)(?: the)? (.+?)(?: on (?:my |the )?screen)?", s, re.I)
    if m and DESCRIBED.search(m.group(1)): return None
    if m and (re.match(r"point|hover|move", low) or re.search(r"screen$", low) or len(m.group(1).split()) <= 4):
        return {"kind": "find", "target": m.group(1)}

    # which AI does the thinking
    if re.fullmatch(r"(?:which|what|kaun ?sa) (?:ai )?(?:brain|model|ai)(?: are you (?:using|on|running(?: on)?)| is (?:this|that|it|active|on)| use kar rahe ho| hai)?(?: right now| now)?", low): return {"kind": "brain", "op": "status"}
    if re.fullmatch(r"(?:change|switch|swap)(?: to)?(?: the| your| another| a different)* (?:ai )?brains?|(?:use |try )?(?:another|the other|a different|the next) brain", low): return {"kind": "brain", "op": "next"}
    m = re.fullmatch(r"turn (on|off) smart (?:model )?switching|turn smart (?:model )?switching (on|off)", low)
    if m: return {"kind": "brain", "op": "smart", "on": "on" in m.groups()}
    m = re.fullmatch(r"turn (on|off) auto(?:matic)?(?: brain)? switching|turn auto(?:matic)?(?: brain)? switching (on|off)", low)
    if m: return {"kind": "brain", "op": "auto", "on": "on" in m.groups()}
    m = re.fullmatch(r"turn (on|off) planning|turn planning (on|off)|(stop|start) planning", low)
    if m: return {"kind": "brain", "op": "plan", "on": bool({"on", "start"} & set(m.groups()))}
    m = re.fullmatch(r"(?:(?:i think |maybe )?(?:you|we) (?:should|can|could|need to|have to|must) |let'?s |(?:can|could) you |i want (?:you )?to )?(?:(?:please |just |now )*(?:use|switch|change|move|go back|shift|swap)(?: over)?(?: back)?(?: to| the| your| ai| brain)* )" + _BRAIN + r"(?: (?:app|ai|brain|model|as|the|your|now|instead|please|for thinking))*|" + _BRAIN.replace("(", "(", 1) + r" (?:use|laga|chala|kar)\w*(?: (?:karo|kar do|do|lo))?", low)
    if m: return {"kind": "brain", "op": "use", "name": brain_name(m.group(1) or m.group(2))}

    # how Lucy talks and moves
    m = re.fullmatch(r"(?:change|switch|try) (?:your |the )?(?:a )?(?:different |another )?voice(?: to (\w+))?|use (?:the )?(\w+) voice|(?:apni )?(?:awaaz|awaz) (?:badlo|change karo)", low)
    if m: return {"kind": "set", "what": "voice", "name": m.group(1) or m.group(2) or ""}
    m = re.fullmatch(r"(?:talk|speak) (?:a (?:bit|little) )?(faster|slower|quicker)", low)
    if m: return {"kind": "set", "what": "rate", "delta": -25 if m.group(1) == "slower" else 25}
    m = re.fullmatch(r"(?:set (?:your |the )?speed to |(?:move|work|go) (?:at )?)(fast|balanced|deliberate|normal|slow|slowly|slower|faster)(?: speed)?", low)
    if m: return {"kind": "set", "what": "speed", "speed": {"fast": "fast", "faster": "fast", "balanced": "balanced", "normal": "balanced"}.get(m.group(1), "deliberate")}

    # volume and media
    low = re.sub(r"^(?:make|turn) (?:the |my )?(volume|sound) (?:a (?:bit|little) )?(lower|down|less|higher|up|louder|more)$", lambda m: m.group(1) + (" down" if m.group(2) in ("lower", "down", "less") else " up"), low)
    if re.fullmatch(r"(?:turn (?:the )?|increase (?:the )?|raise (?:the )?)?(?:volume|sound)(?: (?:up|badhao|zyada karo))?|louder|turn it up|turn up the volume", low) and low not in ("volume", "sound"):
        return {"kind": "volume", "delta": 15}
    if re.fullmatch(r"(?:turn (?:the )?|decrease (?:the )?|reduce (?:the )?|lower (?:the )?)?(?:volume|sound) ?(?:down|kam karo|ghatao)?|quieter|turn it down|turn down the volume", low) and low not in ("volume", "sound"):
        return {"kind": "volume", "delta": -15}
    m = re.fullmatch(r"(?:set )?(?:the )?volume (?:to |at )?(\d{1,3})(?: percent| ?%)?", low)
    if m:
        return {"kind": "volume", "level": min(100, int(m.group(1)))}
    if low in ("mute", "mute the volume", "mute volume", "mute the sound"): return {"kind": "volume", "mute": True}
    if low in ("unmute", "unmute the volume", "unmute volume", "unmute the sound"): return {"kind": "volume", "mute": False}
    m = re.fullmatch(r"(play|pause|resume|next|previous|skip)(?: (?:the )?(?:music|song|track|this song))?", low)
    if m:
        return {"kind": "media", "op": {"resume": "play", "skip": "next"}.get(m.group(1), m.group(1))}

    # search
    if TWO.search(s) and re.search(r"\b(?:search|google|youtube|look up|play|find)\b", low): return None        # more than one job: the brain plans it
    if re.match(r"(?:search )?youtube (?:pe|par|पे|पर)\b", low): return None
    m = re.fullmatch(r"(?:search (?:on )?youtube (?:for )?|youtube (?:search )?(?:for )?)(.+)|(?:search (?:for )?|find |play )(.+?) on youtube", s, re.I)
    if m:
        return {"kind": "url", "site": "youtube", "query": (m.group(1) or m.group(2)).strip()}
    m = re.fullmatch(r"(?:search (?:for |about |up )?|look up |find )(.+?) (?:on|in) wikipedia(?: only)?|search wikipedia (?:for|about) (.+)", s, re.I)
    if m: return {"kind": "url", "site": "wikipedia", "query": (m.group(1) or m.group(2)).strip()}
    m = re.fullmatch(r"(?:search (?:on )?(?:google |the web )?(?:for )?|google (?:for )?|look up )(.+?)(?: on google)?", s, re.I)
    if m and m.group(1).lower() not in ("chrome", "docs", "sheets", "slides", "drive"):
        return {"kind": "url", "site": "google", "query": re.sub(r"^about ", "", m.group(1).strip(), flags=re.I), **({"said_google": True} if "google" in low else {})}

    # close, open
    m = re.fullmatch(r"(?:close|quit|exit|kill) (.+)|(.+?) (?:ko )?band (?:karo|kar do|kar)", s, re.I)
    if m:
        app = match_app(m.group(1) or m.group(2))
        return {"kind": "close", "app": app} if app else None
    m = re.fullmatch(r"(?:open|launch|start|switch to|go (?:back )?(?:to|on)|take me (?:back )?to|bring up|show(?: me)?)(?: up)? (.+?)(?: karo| kar do)?|(.+?) (?:ko )?(?:kholo|khol do|khol|open karo|open kar do|chalu karo|chalao)", s, re.I)
    if m:
        t = m.group(1) or m.group(2)
        parts = re.split(r"\s+(?:and|aur)\s+(?:then\s+)?", t, maxsplit=1, flags=re.I)
        first = _open_target(t) or _open_target(parts[0])
        if first and len(parts) == 2 and not _open_target(t):
            nxt = parse(parts[1])
            return {"kind": "seq", "steps": [first, nxt]} if nxt else None
        return first
    return None
