"""Makes sense of live speech: drops Lucy's own voice, repairs names, and finds finished commands inside an unfinished sentence."""
from __future__ import annotations
import difflib, re
from . import intents

norm = lambda w: re.sub(r"[^\w\u0900-\u097f]", "", w.lower())
EAGER = {"open", "scroll", "volume"}                    # harmless and easy to undo, so they may run before the sentence ends
PLAIN = EAGER | {"time", "date", "battery", "media", "undraw"}       # may be taken from the second listener alone
STOPS = {"stop", "ruko", "cancel", "wait", "bas"}

def unecho(heard, spoken):
    """What is left of `heard` once the words Lucy itself just said are taken out. '' if it was only Lucy."""
    ws = heard.split(); mine = [norm(w) for w in spoken.split() if norm(w)]
    if not mine: return heard
    own, at = [], 0
    for w in ws:                                        # walk along Lucy's sentence in order, allowing misheard words
        n = norm(w); near = [i for i in range(at, min(len(mine), at + 7)) if mine[i] == n or (len(n) > 3 and difflib.SequenceMatcher(None, mine[i], n).ratio() > .68)]
        if not near and not own: near = [i for i, m in enumerate(mine) if m == n][:1]
        own.append(bool(near)); at = near[0] + 1 if near else at
    rest = [w for w, o in zip(ws, own) if not o]
    if any(norm(w) in STOPS and norm(w) not in mine for w in rest): return next(norm(w) for w in rest if norm(w) in STOPS)
    called = next((i for i, w in enumerate(ws) if norm(w) == "lucy" and "lucy" not in mine), None)
    if called is not None: return " ".join(ws[called:])                 # calling its name always gets through
    if sum(own) == 0: return heard
    last = max((i for i, o in enumerate(own) if o), default=-1); tail = ws[last + 1:]
    if tail and " ".join(map(norm, tail)) in " ".join(map(norm, ws[:last + 1])): return ""      # the end of its own sentence, heard twice
    if len(tail) >= 2 and sum(own) >= 2: return " ".join(tail)          # the user talked over the end of the reply
    if len(rest) >= 3 and len(rest) > .6 * len(ws): return heard        # only a few words in common
    return ""

def late_yes(text, alt):
    """'... yes or no? Yes': the answer came right after Lucy's own question, in one breath. Both listeners must have heard it."""
    said = lambda t: re.search(r"\byes or no\W+(?:okay |oh |um )?(yes|yeah|yep|haan|ha|ok|okay|sure)(?: please)?\W*$", t or "", re.I)
    return bool(said(text) and said(alt))

CLAUDE = r"(?:cloud|clod|clude|clawed|clot)"
def repair(text, alt, names):
    """Where the second recogniser heard a name that exists on this Mac and the first did not, believe the second."""
    known = {n.lower(): n for n in names if len(n) > 2}
    a, b = text.split(), re.sub(r"[.,?!]", " ", alt or "").split()
    if b:
        out = []
        for op, i, j, k, l in difflib.SequenceMatcher(None, [norm(w) for w in a], [norm(w) for w in b], autojunk=False).get_opcodes():
            seg, other = " ".join(a[i:j]), " ".join(b[k:l])
            hit = known.get(other.lower()) if op == "replace" else None
            out += [hit] if hit and seg.lower() not in known else a[i:j]
        text = " ".join(out)
    if not any(k.split()[0] == "bruce" for k in known): text = re.sub(r"^bruce\b", "Bro", text, flags=re.I)
    text = re.sub(r"\b(?:lucie|lucey|luci|lusi|lucee|loosy|loosie|lucy's)\b(?=[ ,]|$)|^(?:(hey|ok|okay) )?(?:lousy|lucid|lose he|loose e|lou see|lu see|juicy)\b(?=[ ,])", lambda m: (m.group(1) + " " if m.group(1) else "") + ("Lucy's" if m.group(0).lower() == "lucy's" else "Lucy"), text, flags=re.I)
    text = re.sub(r"^(lucy),? (?:store|top|stock|stopped|shop|step|stuff)$", r"\1 stop", text, flags=re.I)
    if "claude" in known:
        text = re.sub(rf"\b{CLAUDE}\b(?=\s+(?:app|application|code|desktop)\b)", "Claude", text, flags=re.I)
        text = re.sub(rf"^(.*\b(?:open|close|quit|launch|to|kholo)\s+(?:the\s+)?){CLAUDE}$", r"\1Claude", text, flags=re.I)
    return text

def finished(text):
    """(commands already complete, what follows): 'open Notes and then write a' -> (['open Notes'], 'write a')."""
    done, rest = [], text
    while True:
        m = intents.TWO.search(rest)
        if not m: return done, rest
        head = rest[:m.start()].strip(" ,"); i = intents.parse(head)
        if not i or i["kind"] not in EAGER or i.get("app") == "System Settings": return done, rest
        done.append(head); rest = re.sub(r"^(?:and|then|aur|phir)\s+(?:then\s+|phir\s+)?", "", rest[m.start():], flags=re.I)
