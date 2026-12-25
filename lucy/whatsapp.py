"""WhatsApp: open a chat by contact name, then send only after the header and draft are verified."""
from __future__ import annotations
import re, subprocess
from .config import SESSION
from .cua import cli, window, glide, click_token, pause, check, refused
from .screen import score, norm

class Stop(Exception):
    """Message for the user; nothing was sent."""

def _tidy(s): return re.sub(r"[\u200e\u200f\u202a-\u202e]", "", s).strip()

def elements(tree):
    """[(index, role, value, label, id)] from the driver's text tree."""
    out = []
    for m in re.finditer(r"- \[(\d+)\] (AX\w+)(.*?)(?=\n\s*- \[\d+\] |\Z)", tree, re.S):
        body = m.group(3)
        attrs = re.search(r" \[(?:id=|help=|actions=|enabled=|custom_actions=).*\Z", body, re.S)
        head = body[:attrs.start()] if attrs else body
        ident = re.search(r"\[id=([^\]\s]+)", body)
        v = re.match(r' = "(.*)"(?= \(|\s*\Z)', head, re.S)
        rest = head[v.end():] if v else head
        l = re.match(r" \((.*)\)\s*\Z", rest, re.S)
        out.append((int(m.group(1)), m.group(2), _tidy(v.group(1)) if v else "", _tidy(l.group(1)) if l else "",
                    ident.group(1) if ident else ""))
    return out

def _read():
    for left in (3, 2, 1, 0):                                 # a window that is still opening has nothing to read yet
        pid, wid, w = window("WhatsApp"); st = {}
        if wid: st = cli("get_window_state", session=SESSION, pid=pid, window_id=wid, include_screenshot=False, max_elements=400)
        if wid and not refused(st) and st.get("snapshot_id") and elements(st.get("tree_markdown", "")): break
        if left: pause(.4)
        else: raise Stop("I can't read WhatsApp right now." if wid else "I can't find the WhatsApp window.")
    return st["snapshot_id"], elements(st.get("tree_markdown", "")), w["bounds"], pid, wid

def _by_id(els, ident): return next((e for e in els if e[4] == ident), None)

def chat_rows(els):
    """[(index, contact name)] from the chat list only, never from message text."""
    rows, on = [], False
    for e in els:
        if e[4] == "ChatListView_TableView": on = True; continue
        if on and e[1] == "AXSplitter": break
        if on and e[3] and e[1] in ("AXButton", "AXStaticText") and e[2]:
            rows.append((e[0], re.sub(r",\s*\d+ unread messages?.*$", "", e[3])))
    return rows

def pick(contact, names):
    """(name, exact). Raises Stop when nobody, or more than one person, fits."""
    want = re.sub(r"^my (?=notes)", "", contact.lower())
    s = sorted(((score(want, re.sub(r"[^\w\s\u0900-\u097f]", " ", n)), n) for n in names), reverse=True)
    s = [x for x in s if x[0] >= .7]
    if not s:
        raise Stop(f"I can't see {contact} in your recent chats.")
    if len(s) > 1 and s[0][0] < 1 and s[0][0] - s[1][0] < .06:
        raise Stop(f"Did you mean {speakable(s[0][1])} or {speakable(s[1][1])}? Say the full name.")
    return s[0][1], norm(contact) == norm(s[0][1])

def speakable(n): return re.sub(r"\s+", " ", re.sub(r"[^\w\s().,'\u0900-\u097f-]", "", n)).strip()

def _search(contact, cancel):
    """Type the name into WhatsApp's own search box. Returns a fresh reading once the results have settled."""
    snap, els, b, pid, wid = _read(); box = _by_id(els, "TokenizedSearchBar_TextView")
    if not box or click_token(f"{snap}:{box[0]}", cancel, at=(b["x"] + b["width"] * .24, b["y"] + 90)): return None
    pause(.25, cancel); snap, els, *_ = _read(); box = _by_id(els, "TokenizedSearchBar_TextView")
    if not box or refused(cli("type_text", session=SESSION, element_token=f"{snap}:{box[0]}", text=re.sub(r"[^\w\s\u0900-\u097f]", " ", contact).strip(), delivery_mode="foreground")): return None
    old = None
    for _ in range(12):
        pause(.2, cancel); got = _read(); now = [n for _, n in chat_rows(got[1])]
        if now and now == old: return got
        old = now
    return got

def open_chat(contact, cancel=None) -> dict:
    subprocess.run(["/usr/bin/open", "-a", "WhatsApp"], capture_output=True)
    for _ in range(20):
        pause(.15, cancel)
        if window("WhatsApp")[1]: break
    snap, els, b, *_ = _read()
    head = _by_id(els, "NavigationBar_HeaderViewButton")
    if head and norm(contact) == norm(speakable(head[3])): return {"name": head[3], "say": speakable(head[3]), "exact": True}          # it is already open
    rows = chat_rows(els)
    try: name, exact = pick(contact, [n for _, n in rows])
    except Stop as e:
        if "Did you mean" in str(e): raise
        got = _search(contact, cancel)
        if not got: raise
        snap, els, b, *_ = got; rows = chat_rows(els)
        try: name, exact = pick(contact, [n for _, n in rows])
        except Stop as e: raise e if "Did you mean" in str(e) else Stop(f"I searched WhatsApp, but couldn't find {contact}.")
    if not head or norm(head[3]) != norm(name):
        i = next(k for k, (_, n) in enumerate(rows) if n == name)
        err = click_token(f"{snap}:{rows[i][0]}", cancel, at=(b["x"] + b["width"] * .24, b["y"] + min(150 + i * 72, b["height"] - 40)))
        if err: raise Stop("WhatsApp didn't accept the click.")
        for _ in range(12):
            pause(.15, cancel)
            head = _by_id(_read()[1], "NavigationBar_HeaderViewButton")
            if head and norm(head[3]) == norm(name): break
        else:
            raise Stop(f"Safety stop: the open chat isn't {speakable(name)}.")
    return {"name": name, "say": speakable(name), "exact": exact}

def _draft(els):
    e = _by_id(els, "ChatBar_ComposerTextView")
    if not e: raise Stop("I can't find the message box.")
    return e

def send(chat, text, cancel=None) -> str:
    def verified():
        snap, els, b, *_ = _read()
        h = _by_id(els, "NavigationBar_HeaderViewButton")
        if not h or norm(h[3]) != norm(chat["name"]):
            raise Stop(f"Safety stop: {chat['say']}'s chat is no longer open. Nothing was sent.")
        return snap, els, b
    snap, els, b = verified()
    box = _draft(els)
    typed = bool(box[2]) and norm(box[2]) == norm(text)         # this very message is already in the box
    if box[2] and not typed:
        raise Stop("There's already a different draft in that chat, so I left it alone.")
    check(cancel)
    if not typed:
        r = cli("type_text", session=SESSION, element_token=f"{snap}:{box[0]}", text=text, delivery_mode="foreground")
        if refused(r): raise Stop("I couldn't type into WhatsApp. Nothing was sent.")
    pause(.3, cancel)
    snap, els, b = verified()
    if norm(_draft(els)[2]) != norm(text):
        raise Stop("The typed text doesn't match, so I didn't send it. Please check the draft.")
    btn = _by_id(els, "ChatBar_SendButton")
    if not btn: raise Stop("The Send button didn't appear. Your message is still a draft.")
    err = click_token(f"{snap}:{btn[0]}", cancel, at=(b["x"] + b["width"] - 36, b["y"] + b["height"] - 36))
    if err: raise Stop("Send was refused. Your message is still a draft.")
    pause(.4)
    if _draft(_read()[1])[2]: raise Stop("I pressed Send, but the text is still in the box. Please check WhatsApp.")
    return f"Sent to {chat['say']}."
