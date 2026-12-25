"""Repetitive jobs over a Google Sheet, done row by row without an AI: open the link, do the same few clicks, check that it worked, tick the row, next.

The sheet itself remembers what is done, so a stopped job simply carries on at the first row that isn't ticked. Nothing is ticked that wasn't seen to work.
"""
from __future__ import annotations
import collections, csv, datetime, difflib, getpass, io, json, re, subprocess, threading, time, traceback, urllib.request
from . import actions, browser, cua, hud, overlay, record, screen
from .config import CFG_DIR, write_atomic

_turn = threading.local()            # .wait: set only on a running job's own thread, so that it, and nothing else, waits while the user is asking for something
def gate(cancel): getattr(_turn, "wait", lambda c: None)(cancel)
MOST, DAILY, STORE = 50, 30, CFG_DIR / "jobs.json"
norm = screen.norm

class Skip(Exception): "This row can't be done; go on with the next one."
class Halt(Exception): "Stop the whole job and tell the user why."
class Wrong(Halt):
    """LinkedIn is signed in as somebody else than these rows are for; `other` is whose account it is, if the sheet has them."""
    def __init__(self, me, account, other=""): self.me, self.account, self.other = me, account, other; super().__init__(f"LinkedIn here is signed in as {me}, but these rows are for {account}")

def stored():
    try: d = json.loads(STORE.read_text()); return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}
def store(**new):
    CFG_DIR.mkdir(mode=0o700, exist_ok=True); write_atomic(STORE, json.dumps({**stored(), **new}, ensure_ascii=False, indent=1)); STORE.chmod(0o600)

# ---- the browser ----
def page(app):
    """The browser's front window in one reading: title, address and controls."""
    pid, wid, w = cua.window(app)
    if not wid: return {"title": "", "url": "", "controls": []}
    r = cua.fast.call("get_window_state", pid=pid, window_id=wid, include_screenshot=False, tree_format="elements", max_elements=4000); els = r.get("elements") or []
    return {"title": (w.get("title") or "").strip(), "url": next((str(e.get("url") or "") for e in els if e.get("role") == "AXWebArea" and e.get("url")), ""), "controls": screen.named(els, w["bounds"], pid, wid)}

def title(app): return ((cua.window(app)[2] or {}).get("title") or "").strip()

def until(test, app, cancel, patience, every=.12, first=None):
    """The first page for which `test` gives something, as (that, page). (None, last page) if it never does.
    Reading a page makes the browser work hard, so it is read less often the longer it takes, and not at all before `first(window title)` holds."""
    now = time.monotonic(); end, peek = now + patience, now + min(4, patience / 2)
    while first and time.monotonic() < peek and not first(title(app)): gate(cancel); cua.pause(.1, cancel)
    while True:
        gate(cancel); cua.check(cancel); p = page(app); got = test(p)
        if got or time.monotonic() > end: return got or None, p
        cua.pause(every, cancel); every = min(.6, every * 1.35)

def front(app, cancel):
    if cua.front_app().get("name") != app:
        subprocess.run(["/usr/bin/open", "-a", app], capture_output=True)
        for _ in range(20):
            if cua.front_app().get("name") == app: return
            cua.pause(.1, cancel)
        raise Halt(f"{app} didn't come to the front.")

def press(hit, cancel):
    gate(cancel)
    if not actions.click_at(hit, "left", 1, cancel).startswith("Clicked"): raise Skip(f"“{hit['text'][:30]}” didn't take the click")
def keys(app, ks, cancel):
    gate(cancel)
    front(app, cancel)
    if cua.hotkey(ks, cancel): raise Skip("a key was refused")

# ---- the sheet ----
SHEET = re.compile(r"docs\.google\.com/spreadsheets/(?:u/\d+/)?d/([\w-]{20,})")
CELL = re.compile(r"[A-Z]{1,3}\d+(?::[A-Z]{1,3}\d+)?$|\d+:\d+$|[A-Z]{1,3}:[A-Z]{1,3}$")          # also "692:692", a whole row, and "G:G"
def spelt_like(a, b):
    """The same first name in another spelling: Katarina, Katharina."""
    a, b = norm(a), norm(b); return a == b or min(len(a), len(b)) >= 5 and difflib.SequenceMatcher(None, a, b).ratio() > .81
def named(t):
    """A name as people have them. LinkedIn shows a placeholder such as {:memberName} until the page is ready."""
    t = t.strip(); return t if re.fullmatch(r"[^\W\d_][^{}\[\]<>:;%$\d]*", t) and not re.fullmatch(r"(?:member|user|first|last|full)\s?name", t, re.I) else ""
def aliases(account):
    a = (stored().get("accounts") or {}).get(account) or []; return [x for x in ([a] if isinstance(a, str) else a) if named(x)]
def learn_name(account, me):
    if named(me) and norm(me) not in map(norm, aliases(account)): store(accounts={**(stored().get("accounts") or {}), account: aliases(account) + [me]})
def letter(i):
    s = ""; i += 1
    while i: i, r = divmod(i - 1, 26); s = chr(65 + r) + s
    return s

class Sheet:
    def __init__(self, url, title, app):
        self.url, self.title, self.app = url, title, app; self.id = SHEET.search(url).group(1); m = re.search(r"[#?&]gid=(\d+)", url); self.gid = m.group(1) if m else "0"
    @classmethod
    def find(cls, cancel=None):
        """The sheet in front, one in another tab, or the one used last time. That one is opened in the browser in use now, not the one it was in before."""
        app = browser.default_browser(); p = page(app)
        if SHEET.search(p["url"]): return cls(p["url"], p["title"], app)
        for t in [c for c in p["controls"] if c["role"] in ("RadioButton", "Tab") and "Google Sheets" in c["text"]][:3]:
            press(t, cancel); got, q = until(lambda q: SHEET.search(q["url"]), app, cancel, 8)
            if got: return cls(q["url"], q["title"], app)
        old = stored().get("sheet")
        if not old: return None
        s = cls(old["url"], old["title"], app if browser.last else old.get("app") or app); s.show(cancel); return s
    def show(self, cancel):
        """Bring the sheet's tab to the front."""
        here = lambda p: self.id in p["url"]; p = page(self.app)
        if here(p): return p
        for t in [c for c in p["controls"] if c["role"] in ("RadioButton", "Tab") and self.title and c["text"].startswith(self.title.split(" - Google Sheets")[0])][:4]:
            press(t, cancel); got, q = until(here, self.app, cancel, 6)
            if got: return q
        browser.open_url(self.url, self.app, cancel); got, q = until(here, self.app, cancel, 15)
        if not got: raise Halt("I couldn't get back to the sheet.")
        return q
    def _fetch(self, cells=""):
        u = f"https://docs.google.com/spreadsheets/d/{self.id}/gviz/tq?tqx=out:csv&gid={self.gid}&headers={0 if cells else 1}" + (f"&range={cells}" if cells else "")
        try:
            with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0", "Cache-Control": "no-cache"}), timeout=12) as r: t, kind = r.read().decode("utf-8", "replace"), r.headers.get("Content-Type", "")
        except OSError: return None
        return list(csv.reader(io.StringIO(t))) if "csv" in kind else None
    def _copy(self, cells, cancel):
        """For a sheet that isn't shared by link: select, copy and read the clipboard, then put back what was there."""
        clip = lambda: subprocess.run(["/usr/bin/pbpaste"], capture_output=True, text=True).stdout
        put = lambda t: subprocess.run(["/usr/bin/pbcopy"], input=t, text=True)
        old = clip(); self.go(cells, cancel); put(""); keys(self.app, ["cmd", "c"], cancel); t = ""
        for _ in range(30):
            t = clip()
            if t: break
            cua.pause(.1, cancel)
        put(old); return list(csv.reader(io.StringIO(t), delimiter="\t")) if t else None
    def rows(self, cells="", cancel=None):
        r = self._fetch(cells)
        if r is None: r = self._copy(cells or "A1:AZ3000", cancel)
        if not r: raise Halt("I couldn't read the sheet.")
        return r
    def go(self, cell, cancel):
        """Select a cell through the Name box, and make sure it is the one selected."""
        front(self.app, cancel); p = self.show(cancel); box = lambda p: next((c for c in p["controls"] if c["role"] in ("TextField", "ComboBox") and CELL.fullmatch(c["text"].strip())), None)
        b = box(p) or until(box, self.app, cancel, 6)[0]
        if not b: raise Halt("I can't find the sheet's Name box.")
        near = lambda c: abs(c["x"] - b["x"]) < 60 and abs(c["y"] - b["y"]) < 25
        def landed(p):
            """Where the address was typed. A click that missed the Name box would leave it in a cell, over what the user has there."""
            has = [c for c in p["controls"] if c["role"] in ("TextField", "TextArea", "ComboBox") and c["text"].strip() == cell]
            return "cell" if any(not near(c) for c in has) else "box" if has else None
        for left in (2, 1, 0):
            press(b, cancel); same = b["text"].strip() == cell; typed = actions.type_text(cell, cancel).startswith("Typed")
            if same: cua.pause(.4, cancel)                      # the box said this before, so give the formula bar time to show a stray one
            at, p = until(landed, self.app, cancel, 1.2) if typed else ("", None)
            if at == "box" or at is None and not left: break     # shown nowhere, not even in the formula bar: it isn't in a cell
            self.undo_typing(landed, cancel)
            if not left: raise Halt(f"I couldn't get to {cell} in the sheet, and changed nothing.")
        keys(self.app, ["return"], cancel)
        got, p = until(lambda p: (box(p) or {}).get("text", "").strip() == cell or None, self.app, cancel, 3)
        if not got and ":" not in cell: raise Halt(f"I couldn't select {cell} in the sheet.")
        return p
    def undo_typing(self, landed, cancel):
        """Leave the cell or box without keeping what was typed."""
        for _ in range(6):
            try: keys(self.app, ["escape"], cancel)
            except Skip: cua.pause(.2, cancel); continue
            cua.pause(.2, cancel)
            if landed(page(self.app)) != "cell": return
        raise Halt("I typed in the wrong place in the sheet and couldn't take it back. Press Escape there.")
    @staticmethod
    def shown(p):
        """TRUE or FALSE as the formula bar has it, or ''."""
        return next((c["text"].strip() for c in p["controls"] if c["role"] in ("TextArea", "TextField", "ComboBox") and c["text"].strip() in ("TRUE", "FALSE")), "")
    def tick(self, row, col, cancel):
        cell = f"{letter(col)}{row}"; p = self.go(cell, cancel); is_on = lambda: str((self._fetch(f"{cell}:{cell}") or [[""]])[0][0]).upper() == "TRUE"
        now = self.shown(p) or ("TRUE" if is_on() else "FALSE")
        if now == "TRUE": return
        keys(self.app, ["space"], cancel)
        if until(lambda p: self.shown(p) == "TRUE", self.app, cancel, 1.5)[0]: return
        for _ in range(8):
            if is_on(): return
            cua.pause(.6, cancel)
        raise Halt(f"I couldn't tick {cell}")

TOOLS = re.compile(r"(?:undo|redo|paint format|bold|italic|insert (?:chart|link|comment)|(?:in|de)crease decimal places|borders|merge cells|format as (?:currency|per ?cent)|fill colou?r|text colou?r)\b", re.I)
def editing(p):
    """Whether the sheet shows its editing tools. Anyone with the link may be allowed to edit, so a "Sign in" link beside them means nothing."""
    return sum(1 for c in p["controls"] if c["role"] in ("Button", "CheckBox", "PopUpButton", "MenuButton") and TOOLS.match(c["text"])) >= 3
def access(app, cancel, patience=8):
    """Wait until the page shows whether the sheet can be edited; '' if it can, else why not. The tools appear a moment after the sheet."""
    got, p = until(lambda p: editing(p) or re.search(r"accounts\.google\.com", p["url"]) or viewing(p), app, cancel, patience); return locked(p)
def viewing(p): return any(c["text"].strip().lower() in ("request edit access", "view only", "view-only", "comment only") for c in p["controls"] if c["role"] != "Cell")
def locked(p):
    """Why the sheet in this page can't be changed, or ''. Only clear signs count: when in doubt, the job tries."""
    if editing(p) and not viewing(p): return ""
    if re.search(r"accounts\.google\.com", p["url"]): return "This profile isn't signed in to Google, so I can't open the sheet there."
    said = {c["text"].strip().lower() for c in p["controls"] if c["role"] in ("Button", "Link", "PopUpButton", "MenuButton", "StaticText") and len(c["text"]) < 40}
    if viewing(p): return "The sheet is view-only in this profile" + (", which isn't signed in to Google." if "sign in" in said else ".")
    return ""

def column(head, *wanted, avoid=r"$^"):
    for w in wanted:
        for i, h in enumerate(head):
            if re.search(w, h, re.I) and not re.search(avoid, h, re.I): return i
    return None

# ---- LinkedIn connection requests ----
LIMIT = re.compile(r"weekly invitation limit|invitation limit|reached the (?:weekly|limit|maximum)|too many (?:requests|invitations)|unusual activity|temporarily restricted|account (?:is |has been )?restricted|quick security check|verify (?:it'?s you|you'?re|your identity)|captcha", re.I)
WALL = re.compile(r"linkedin\.com/(?:login|authwall|checkpoint|uas/|signup)", re.I)
KNOWN = re.compile(r"enter (?:their|his|her|the member'?s) email|verify this member knows you|how do you know", re.I)

def person(title): m = re.match(r"(?:\(\d+\+?\) )?(.+?) \| LinkedIn", title); return m.group(1).strip() if m else ""
def about(text, name): a, b = norm(text), norm(name); return bool(b) and b in a

def invite(p, name): return next((c for c in p["controls"] if c["role"] in ("Button", "MenuItem", "Link") and norm(c["text"]) == norm(f"Invite {name} to connect")), None)
def bar(p, name):
    """The profile's own row of buttons, not those of the people suggested beside it."""
    cs = [c for c in p["controls"] if c["role"] in ("Button", "Link", "PopUpButton", "MenuButton")]
    for m in (c for c in cs if c["text"] in ("More", "More actions", "More…")):
        row = [c for c in cs if abs(c["cy"] - m["cy"]) < 14 and c["cx"] <= m["cx"]]
        if any(re.match(r"(?:Message|Follow|Following|Connect|Pending|Invite|Unfollow)\b", c["text"]) and (len(c["text"].split()) == 1 or about(c["text"], name) or c["text"].startswith("Pending")) for c in row): return m, row
    return None, []
def waiting(p, name):
    """Whether an invitation to this person is already out."""
    return any(re.match(r"(?:Pending|Withdraw)\b", c["text"]) and about(c["text"], name) for c in p["controls"]) or any(c["text"].startswith("Pending") for c in bar(p, name)[1])
def refuse(p):
    if WALL.search(p["url"]): raise Halt("LinkedIn wants you to sign in or prove it's you")
    bad = next((c["text"] for c in p["controls"] if len(c["text"]) < 260 and LIMIT.search(c["text"])), "")
    if bad: raise Halt(f"LinkedIn says: “{bad[:90]}”")

class Connect:
    """What to do for one row. Returns 'sent' or 'already'."""
    soon = staticmethod(lambda: None)                            # called once the request is on its way
    def __init__(self, sheet, account, trust=False): self.sheet, self.account, self.checked, self.blank = sheet, account, trust, 0
    def same(self, me):
        """Whether this LinkedIn name belongs to the account in the sheet."""
        return self.is_of(self.account, me)
    @staticmethod
    def is_of(account, me): return norm(me) in map(norm, aliases(account)) or any(spelt_like(a, b) for a in account.split() for b in me.split() if len(a) > 2)
    def check(self, me):
        """Never from the wrong account, and never a question about it: a name that belongs to another account in the sheet is wrong, a new one is learnt."""
        if not self.account or self.same(me): return
        other = next((a for a in getattr(self.sheet, "accounts", []) if a != self.account and self.is_of(a, me)), "")
        if other or aliases(self.account): raise Wrong(me, self.account, other)
        print(f"job: {self.account}'s LinkedIn is {me}", flush=True); learn_name(self.account, me)
    def __call__(self, row, cancel):
        app = self.sheet.app; e = browser.open_url(row["url"], app, cancel)
        if e: raise Halt(e)
        def ready(p):
            refuse(p); n = person(p["title"])
            if re.search(r"linkedin\.com/(?:404|in/unavailable)", p["url"]) or re.search(r"page (?:not found|doesn.t exist)", p["title"], re.I): raise Skip("the profile no longer exists")
            return n if n and "linkedin.com/in/" in p["url"] and (bar(p, n)[0] or invite(p, n)) else None
        opened = False
        try:
            name, p = until(ready, app, cancel, 15, first=lambda t: re.search(r"LinkedIn|not found", t) and not t.startswith("LinkedIn")); opened = "linkedin.com" in p["url"]
            if not name and opened and not WALL.search(p["url"]):          # a slow or half-loaded page: once more before giving up
                keys(app, ["cmd", "r"], cancel); name, p = until(ready, app, cancel, 12)
            if not name: raise Skip("the profile didn't load")
            return self.send(row, name, p, cancel)
        finally:
            q = page(app)                                        # close only the tab that was opened here
            if "linkedin.com" in q["url"] and not cancel.is_set() and (opened or person(q["title"])) and not WALL.search(q["url"]) and not self.stopped(q):
                try: keys(app, ["cmd", "w"], cancel); until(lambda z: z["url"] != q["url"], app, cancel, 2)
                except Skip: pass                                # a tab left open is no reason to forget what was done
    @staticmethod
    def stopped(p): return any(len(c["text"]) < 260 and LIMIT.search(c["text"]) for c in p["controls"])
    def send(self, row, name, p, cancel):
        app = self.sheet.app
        if not self.checked:                                     # never from the wrong account
            who = lambda q: next((named(m.group(1)) for m in (re.match(r"(.+?) Me$", c["text"]) for c in q["controls"] if c["role"] == "Button") if m and named(m.group(1))), ""); me = who(p)
            if not me and self.blank < 2:                        # that button, or the name in it, can come a moment after the rest
                me, q = until(who, app, cancel, 4); p = q if person(q["title"]) == name else p; self.blank += not me
            if me: self.check(me); self.checked = True
        if row["name"] and not any(len(norm(w)) > 1 and norm(w) in norm(name) for w in row["name"].split()): raise Skip(f"the link opens {name} instead")
        if waiting(p, name): return "already"
        hit, more = invite(p, name), bar(p, name)[0]; menu = not hit
        if menu:
            press(more, cancel); got, p = until(lambda q: invite(q, name) or waiting(q, name), app, cancel, 3); hit = invite(p, name)
            if waiting(p, name): return "already"
            if not hit: raise Skip("already connected" if any(re.match(r"Remove (?:your )?connection", c["text"], re.I) for c in p["controls"]) else "there is no Connect option")
        press(hit, cancel)
        def asked(q):
            refuse(q)
            if any(KNOWN.search(c["text"]) for c in q["controls"]): raise Skip("LinkedIn asks for their email address")
            b = next((c for c in q["controls"] if c["role"] == "Button" and re.fullmatch(r"Send without a note|Send now|Send invitation", c["text"], re.I)), None)
            return b or (waiting(q, name) and "sent")
        got, p = until(asked, app, cancel, 6)
        if not got: raise Skip("LinkedIn's invitation window didn't open")
        if got != "sent":
            press(got, cancel); self.soon()
            def over(q):
                refuse(q); return not any(c["role"] == "Button" and c["text"] == got["text"] for c in q["controls"]) and (bar(q, name)[0] or waiting(q, name)) and "closed"
            closed, p = until(over, app, cancel, 6)
            if not closed: raise Skip("the invitation window didn't close")
            seen = lambda q: refuse(q) or waiting(q, name) or any(c["role"] == "StaticText" and re.search(r"\binvit(?:e|ation)\b.{0,80}\bsent\b", c["text"], re.I) and about(c["text"], name.split()[0]) and not re.match(r"Pending|Withdraw", c["text"]) for c in q["controls"])
            if until(seen, app, cancel, .8 if menu else 3)[0]: return "sent"
            m = bar(page(app), name)[0]                          # LinkedIn shows it only inside the More menu for some people
            if m: press(m, cancel)
            got, p = until(lambda q: seen(q) or (invite(q, name) and "no"), app, cancel, 3)
            if got == "no" or not got: raise Skip("I couldn't confirm that it was sent")
        return "sent"

def due(planned, today):
    """Whether a row's planned day has come. Anything that isn't a date counts as due."""
    for f in ("%d %b %Y", "%Y-%m-%d", "%d/%m/%Y", "%d %B %Y"):
        try: return datetime.datetime.strptime(planned.strip(), f).date() <= today
        except ValueError: pass
    return True

def requests(sheet, count=None, account="", today_only=True, cancel=None, today=None, start=None, hint=None):
    """The rows to do, from a sheet with LinkedIn links and a 'request sent' checkbox: (rows, account, checkbox column)."""
    t = sheet.rows(cancel=cancel); head, today = t[0], today or datetime.date.today()
    link = column(head, r"linkedin.*(?:url|link|profile)", r"^linkedin$", r"profile", avoid=r"sales|company"); tick = column(head, r"request.*sent", r"(?:invit|connect).*sent", r"^sent")
    if link is None or tick is None: raise actions.Unsure("the open sheet has no LinkedIn link column and 'request sent' checkbox. Look at it and work out which columns to use, then use for_each_row.")
    who, nxt, plan, at = column(head, r"sending account", r"^account", r"^sender"), column(head, r"next action", r"^status"), column(head, r"planned"), column(head, r"requested at", r"sent (?:at|on)")
    names = [column(head, r"^first"), column(head, r"^last"), column(head, r"^(?:full )?name")]; get = lambda r, i: r[i].strip() if i is not None and i < len(r) else ""
    if who is not None:
        have = sorted({get(r, who) for r in t[1:]} - {""}); sheet.accounts = have; pick = lambda w: next((a for a in have if w and (norm(a) == norm(w) or len(norm(w)) > 3 and screen.score(w, a) >= .75)), "")
        if not account and start and start <= len(t): account = get(t[start - 1], who)          # "from row 572": that row says who sends
        if not account and hint is not None: account = next((a for a in have if norm(a) in norm(hint) or any(spelt_like(a, w) for w in re.findall(r"\w+", hint))), "") or (have[0] if len(have) == 1 else "")          # another profile was opened for this, so last time's account is no guide
        chosen = pick(account) if account else "" if hint is not None else pick(stored().get("account", "")) or next((a for a in have if len(a) > 2 and a.lower() in getpass.getuser().lower()), "") or (have[0] if len(have) == 1 else "")
        if not chosen: raise Halt((f"There is no account called {account} in this sheet." if account else "Which account should I send from?") + f" It has {', '.join(have[:6])}.")
    else: chosen = account
    mine = [(n, r) for n, r in enumerate(t[1:], 2) if who is None or get(r, who) == chosen]; want = count or DAILY
    if today_only or not count: want = max(0, want - sum(get(r, at).startswith(today.isoformat()) for _, r in mine if at is not None and get(r, tick).upper() == "TRUE"))
    skipped = stored().get("skipped") or {}; out = []
    for n, r in mine:
        if start and n < start: continue
        u = get(r, link)
        if get(r, tick).upper() == "TRUE" or not re.match(r"https?://(?:[\w-]+\.)?linkedin\.com/in/[^\s\"']+$", u) or u in skipped or not due(get(r, plan), today) or re.search(r"pause|do not contact|check assignment|closed|blocked", get(r, nxt), re.I): continue
        out.append({"row": n, "url": u, "name": " ".join(filter(None, (get(r, i) for i in names))), "link": link})
    return out[:min(want, MOST)], chosen, tick

FINAL = re.compile(r"already connected|no longer exists|no Connect option|email address|opens .+ instead|is empty")          # trying again can't change these

class Job:
    """Runs `each` for every row on its own thread. Waits while the user asks for something else; stop() ends it at once."""
    def __init__(self, sheet, rows, tick, each, label, busy, done):
        self.sheet, self.rows, self.tick, self.each, self.label, self.busy, self.done = sheet, rows, tick, each, label, busy, done
        self.wrong, self.where, self.early, self.most = None, None, None, None; self.cancel = threading.Event(); self.count = {"sent": 0, "already": 0}; self.skipped, self.took = [], []; self.thread = threading.Thread(target=self._run, daemon=True); self.thread.start()
    def alive(self): return self.thread.is_alive() and not self.cancel.is_set()
    def stop(self): self.cancel.set()
    def only(self, count):
        """Fewer rows than planned: 'send 10 only'."""
        self.most = max(count, 1); return f"{self.most} in all"
    def progress(self): n = sum(self.count.values()); return f"{n} of {len(self.rows)} done" + (f", {len(self.skipped)} skipped" if self.skipped else "")
    def _wait(self, cancel=None):
        while self.busy(): cua.pause(.1, self.cancel)
    def _peek(self, r):
        """Read the row again while LinkedIn finishes, instead of afterwards."""
        got = []; t = threading.Thread(target=lambda: got.append(self.sheet._fetch(f"A{r['row']}:AZ{r['row']}")), daemon=True); t.start(); self.early = (r["row"], t, got)
    def _now(self, r):
        e, self.early = self.early, None
        if e and e[0] == r["row"]:
            e[1].join(6)
            if e[2] and e[2][0]: return e[2][0][0]
        return self.sheet.rows(f"A{r['row']}:AZ{r['row']}", self.cancel)[0]
    def _tick(self, r):
        self.sheet.show(self.cancel); now = self._now(r)
        if r.get("url") and r["link"] < len(now) and now[r["link"]].strip() != r["url"]:        # the sheet was sorted or changed meanwhile
            r["row"] = next((n for n, x in enumerate(self.sheet.rows(cancel=self.cancel), 1) if r["link"] < len(x) and x[r["link"]].strip() == r["url"]), 0)
            if not r["row"]: raise Halt("its row is gone from the sheet")
        self.sheet.tick(r["row"], self.tick, self.cancel)
    def _run(self):
        pace, good, rested = overlay.pace, 0, False
        hud.bind(self.cancel); why, bad = "", 0; _turn.wait = self._wait
        try:
            todo, again = collections.deque(self.rows), []; i = 0
            while todo or again:
                if not todo: todo.extend(again); again = None; bad = 0; print(f"job: going back to {len(todo)} skipped", flush=True)       # once more at the end; whoever got a request is only ticked
                if self.most is not None and sum(self.count.values()) >= self.most: break
                r = todo.popleft(); i += 1; second = again is None; again = again or ([] if not second else None)
                self._wait()
                if i > 1 and cua.tight(): cua.pause(1.2, self.cancel)            # the Mac is short of memory: let the closed page go before opening the next
                overlay.pace = min(pace, .45) if good >= 3 else pace              # it is going well: stop taking its time
                if hasattr(self.each, "soon"): self.each.soon = lambda r=r: self._peek(r)
                hud.status("RUNNING", f"{min(i, len(self.rows))} of {len(self.rows)}: {r['name'] or 'row ' + str(r['row'])}", done=min(i, len(self.rows)) - 1, total=len(self.rows), detail=self.label); t0 = time.monotonic()
                try: got = self.each(r, self.cancel); bad, rested = 0, False
                except (Skip, RuntimeError) as e:
                    self.skipped.append((r, str(e))); bad += 1; good = 0; print("job: row", r["row"], "skipped:", e, flush=True)
                    if not FINAL.search(str(e)) and not second: self.skipped.pop(); again.append(r)
                    if re.search(r"already connected|no longer exists|no Connect option|email address", str(e)): store(skipped={**(stored().get("skipped") or {}), r["url"]: str(e)})      # it will be the same next time
                    if bad >= 3 and not FINAL.search(str(e)) and not rested: rested, bad = True, 0; print("job: resting a moment", flush=True); cua.pause(2, self.cancel); continue          # a slow patch, perhaps; if it stays bad, stop
                    if bad >= 3 and not FINAL.search(str(e)): self.skipped += [(x, "it didn't work this time") for x in again or []]; again = []; raise Halt(f"three in a row didn't work: {e}")
                    continue
                self.count[got if got in self.count else "sent"] += 1; good += 1
                if self.tick is not None:
                    try:
                        for left in (2, 1, 0):                   # ticking looks first, so trying again can't untick
                            try: self._tick(r); break
                            except (Halt, Skip) as e:
                                if not left: raise
                                print("job: ticking row", r["row"], "again:", e, flush=True); cua.pause(.6, self.cancel)
                    except (Halt, Skip) as e: raise Halt(f"{r['name'] or 'the last one'} went through, but the sheet isn't ticked: {e}")
                self.took.append(time.monotonic() - t0)
        except cua.Cancelled: return
        except Wrong as e: why, self.wrong = str(e), (e.account, e.me, e.other)
        except Halt as e: why = str(e)
        except Exception: traceback.print_exc(); why = "something went wrong; the details are in the log"
        finally:
            overlay.pace = pace
            if self.took or why: record.log.add(self.label, self.sheet.app, "job", why or self.progress(), not why, sum(self.took) / len(self.took) if self.took else 0, done=len(self.took), skipped=sorted({s for _, s in self.skipped})[:5])
        if self.cancel.is_set(): return
        self.cancel.set(); self.done(self.report(why))
        if self.took: print(f"job: {len(self.took)} rows, {sum(self.took) / len(self.took):.1f} s each", flush=True)
    def report(self, why=""):
        a, b, k = self.count["sent"], self.count["already"], len(self.skipped); parts = [f"{a} done"] + ([f"{b} were already sent"] if b else []) + ([f"{k} skipped, for example {self.skipped[0][0]['name']}: {self.skipped[0][1]}"] if k else [])
        return ("I stopped: " + why.rstrip(".") + ". " if why else "Finished. ") + ", ".join(parts) + "."

# ---- any other job over a sheet, worked out once by the brain ----
def fill(step, head, row):
    """A step with {Column name} replaced by this row's values."""
    def put(m):
        i = column(head, rf"^{re.escape(m.group(1).strip())}$")
        if i is None: raise Halt(f"the sheet has no column called {m.group(1)}")
        v = row[i].strip() if i < len(row) else ""
        if not v: raise Skip(f"{m.group(1)} is empty")
        return v
    return {k: re.sub(r"\{([^{}]{1,60})\}", put, v) if isinstance(v, str) else v for k, v in step.items()}

def matching(sheet, where, tick, limit, cancel):
    """(header, rows to do, tick column) for the rows whose columns have these values and whose checkbox isn't ticked."""
    t = sheet.rows(cancel=cancel); head = t[0]; cols = {k: column(head, rf"^{re.escape(k)}$") for k in where}; box = column(head, rf"^{re.escape(tick)}$") if tick else None
    lost = [k for k, i in cols.items() if i is None] + ([tick] if tick and box is None else [])
    if lost: raise actions.Unsure(f"the sheet has no column called {', '.join(lost)}. Its columns: {', '.join(h for h in head if h)[:600]}")
    key = column(head, r"url|link|e-?mail|phone") or 0; val = lambda r, i: r[i].strip() if i < len(r) else ""
    rows = [{"row": n, "values": r, "name": val(r, 0), "url": val(r, key), "link": key} for n, r in enumerate(t[1:], 2) if any(r) and all(norm(val(r, i)) == norm(str(where[k])) for k, i in cols.items()) and (box is None or val(r, box).upper() != "TRUE")]
    return head, rows[:max(1, min(MOST, int(limit or DAILY)))], box

class Each:
    """The same steps for every row, through the usual checks. `step(do, s, state, cancel)` is the brain's own."""
    def __init__(self, sheet, head, steps, step): self.sheet, self.head, self.steps, self.step = sheet, head, steps, step
    def __call__(self, row, cancel):
        st, opened, todo = {}, False, [fill(s, self.head, row["values"]) for s in self.steps]
        try:
            for s in todo:
                gate(cancel); cua.check(cancel)
                try: self.step(s["do"], s, st, cancel)
                except (cua.Cancelled, Halt, Skip): raise
                except Exception as e:
                    if type(e).__name__ == "Ask": raise Halt(f"this needs your yes each time: {e.what}")
                    if type(e).__name__ == "Fail": raise Skip(str(e)[:120])
                    raise
                opened = opened or s["do"] == "open_url"
            return "sent"
        finally:
            q = page(self.sheet.app) if opened and not cancel.is_set() else {"url": ""}
            if q["url"] and self.sheet.id not in q["url"]: keys(self.sheet.app, ["cmd", "w"], cancel)

def alike(text): return re.sub(r"\d+", "#", norm(text))
def remember(text, plan): old = stored().get("jobs") or {}; old.pop(alike(text), None); store(jobs=dict(list({**old, alike(text): plan}.items())[-20:]))
def remembered(text): return (stored().get("jobs") or {}).get(alike(text))
