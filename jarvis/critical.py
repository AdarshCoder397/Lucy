"""Which steps need the user's yes. Only what can't be undone or reaches other people; everything else is simply done.

A word the user said themselves counts as their yes ("delete this note"), except for messages, money, and anything permanent.
Only the user's own words count, never text on the screen.
"""
import re, urllib.parse

INVITE = re.compile(r"(?:send (?:without a note|(?:the |an? )?(?:connection |friend )?(?:invit\w*|requests?))|connect|invite .{1,60} to connect|follow(?: .{1,60})?|subscribe)$", re.I)          # harmless and easy to take back
FREE = {"subscribe"}          # done without asking, unless the user wants to be asked ("ask me first")
free = True

ALWAYS = re.compile(r"\b(?:send(?: now)?|bhejo|pay(?: now)?|buy(?: now)?|purchase|place (?:the |your )?order|order now|check ?out|subscribe (?:and|&) pay|donate|transfer|uninstall|factory reset|erase all|empty (?:the )?(?:trash|bin)|delete (?:permanently|forever|account|all)|permanently|deactivate|"
                    r"allow|authori[sz]e|grant)\b", re.I)
SAID = {"subscribe": r"subscribe|follow|join|sub", "post": r"post|publish|share|tweet|upload|daal|publish", "submit": r"submit|apply|register|book|file", "delete": r"delete|remove|erase|trash|bin|clear|discard|reset|hata\w*|mita\w*|nikal\w*|get rid",
        "connect": r"unfollow|block|report|withdraw|remove", "log out": r"(?:log|sign) ?out", "install": r"install|update|download|get", "book": r"book|call|reserve", "agree": r"agree|accept|sign up|join|register"}
ASK = re.compile(r"\b(?:(?P<post>(?<!share )(?<!save )(?<!like )(?<!this )(?<!view )(?<!open )post(?! ?(?:s\b|office|code|by\b))|publish|tweet)|(?P<subscribe>subscribe)|(?P<submit>submit)|(?P<delete>delete|erase|remove|move to (?:trash|bin)|trash|discard|don'?t save|reset|overwrite|format disk)|(?P<connect>unfollow|block|report|withdraw)|"
                 r"(?P<logout>sign out|log ?out)|(?P<install>install)|(?P<book>book now|confirm booking|call|facetime)|(?P<agree>i agree|agree))\b", re.I)
CONTROL = {"Button", "MenuItem", "MenuButton", "PopUpButton", "CheckBox", "RadioButton", "Switch", ""}

def needs_yes(label, wish="", role="", what=""):
    """The kind of critical step this control is, or ''. Long texts such as headlines, chats and e-mail rows only mention such words."""
    kinds = []
    for t, most in ((label, 9 if role in CONTROL else 3), (what, 6)):
        t = (t or "").strip()
        if not t or len(t.split()) > most or re.search(r"cookie|search|filter|sort", t, re.I): continue
        if INVITE.fullmatch(t):
            if not free and not re.search(r"connect|invit|request|follow|subscribe|join", wish, re.I): kinds.append("connect")
            continue
        if ALWAYS.search(t): return ALWAYS.search(t).group(0).lower()
        m = ASK.search(t)
        if m:
            k = m.lastgroup.replace("logout", "log out")
            if free and k in FREE: continue
            if not re.search(rf"\b(?:{SAID[k]})\b", wish, re.I): kinds.append(k)
    return kinds[0] if kinds else ""

def link_needs_yes(url, wish, asked):
    """Opening a page is harmless. An address nobody asked for that carries a lot of text could be leaking something, so that one is checked."""
    p = urllib.parse.urlsplit(url); extra = p.query + p.fragment
    return not asked and (bool(p.username) or len(extra) > 60 or len(url) > 300 or bool(re.fullmatch(r"[\d.]+", p.hostname or "")))
