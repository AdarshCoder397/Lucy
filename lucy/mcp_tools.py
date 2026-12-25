"""The Lucy tools the brain sees. This process only relays calls to the running Lucy, which decides what is allowed."""
import json, os, socket, sys

def _t(tool, desc, req=(), /, **props):
    return {"name": tool, "description": desc, "inputSchema": {"type": "object", "properties": props, "required": list(req)}}
_s = lambda d: {"type": "string", "description": d}
_n = lambda d: {"type": "number", "description": d}
STEP = {"type": "object", "required": ["do"], "properties": {
    "do": {"type": "string", "enum": ["open_app", "open_url", "switch_profile", "menu", "click", "type", "keys", "scroll", "drag", "wait", "volume", "media", "close_app"]},
    "name": _s("open_app, close_app: app name. switch_profile: profile name as the user said it. media: play, pause, next or previous"), "url": _s("open_url: full address"), "browser": {"type": "string", "enum": ["chrome", "brave"]},
    "text": _s("menu: the way through the menu bar, e.g. File > Export. type: the exact text. click: visible text to click (preferred over x,y)"), "x": _n("0-1000 across the screen"), "y": _n("0-1000 down the screen"),
    "x2": _n("drag end"), "y2": _n("drag end"), "what": _s("click by x,y: what the control is, e.g. 'send button'"), "button": {"type": "string", "enum": ["left", "right"]},
    "clicks": {"type": "integer", "enum": [1, 2]}, "keys": {"type": "array", "items": {"type": "string"}, "description": 'e.g. ["cmd","n"]'}, "times": {"type": "integer"},
    "direction": {"type": "string", "enum": ["up", "down"], "description": "scroll, volume"}, "level": _n("volume: 0-100, instead of direction"), "seconds": _n("wait: at most 8"), "until": _s("wait: stop as soon as this text is visible")}}
DRAWING = {"type": "object", "properties": {
    "id": _s("Short name. Reuse it to change a drawing"), "shape": {"type": "string", "enum": ["text", "focus", "circle", "underline", "box", "highlight", "arrow", "line", "checklist"], "description": "focus dims the rest of the screen: best for showing where something is"}, "fade": _n("Seconds until it fades away by itself. Use 4 when pointing something out; leave out for notes and drawings that should stay"),
    "text": _s("The words, or a label"), "target": _s("Visible text on screen to draw around, instead of x,y"), "x": _n("Centre, or arrow start, 0-1000"), "y": _n("0-1000"),
    "x2": _n("Arrow or line end"), "y2": _n("Arrow or line end"), "w": _n("Width, 0-1000"), "h": _n("Height, 0-1000"), "size": _n("Text size in points; 44 normal, 120 huge"),
    "color": {"type": "string", "enum": ["red", "blue", "cyan", "green", "yellow", "orange", "purple", "pink", "white", "black"]},
    "items": {"type": "array", "items": {"type": "object", "properties": {"text": {"type": "string"}, "done": {"type": "boolean"}}}}}}
TOOLS = [
    _t("do_steps", "Carry out several steps on the Mac in order, in one go. Plan ahead and send the whole sequence at once; it stops at the first failure and reports back.",
       ["steps"], steps={"type": "array", "items": STEP}, look_after={"type": "boolean", "description": "Also return the visible text afterwards"},
       say=_s("Last call only: your short closing sentence, spoken as soon as the steps succeed"),
       plan_step={"type": "integer", "description": "With a PLAN: the last plan step these steps complete"},
       more_after={"type": "boolean", "description": "True if the request still needs more work after these steps"}),
    _t("keep_doing", "Repeat a short action every few seconds until the user says stop, for example the next reel. Lucy carries on with it by itself; it pauses while the user asks for something else. Ends your turn.", ["steps", "every"],
       steps={"type": "array", "items": STEP, "description": "1-4 steps: click by exact name, keys or scroll only"}, every=_n("Seconds between repeats"), what=_s("Two or three words for the orb, e.g. 'Next reel'"), say=_s("Your short reply")),
    _t("connection_requests", "Send LinkedIn connection requests to the people in the user's Google Sheet, tick each row and go on to the next. Lucy does the whole job by itself, fast. ALWAYS use this for more than one connection request. Ends your turn.", [], count=_n("How many; leave out for today's"), account=_s("Sending account, if the user named one"), start_row=_n("First sheet row, if the user named one")),
    _t("for_each_row", "Do the same steps for every matching row of the open Google Sheet and tick its checkbox. For any repetitive job over a sheet: work the steps out once, then hand them over; Lucy goes on without you. Never for sending messages. Ends your turn.", ["steps"],
       steps={"type": "array", "items": STEP, "description": "Only open_url, click by exact name, type, keys, scroll, wait. Write {Column name} where a value from the row belongs, e.g. url '{Website}'"},
       where={"type": "object", "description": "Only rows with these values, e.g. {\"Owner\": \"Asha\"}"}, tick=_s("Name of the checkbox column to tick; ticked rows are skipped"), limit=_n("Most rows to do"), what=_s("Two or three words for the orb")),
    _t("look", "See the screen now: a picture plus its text with positions. Use it when the text you were given isn't enough."),
    _t("draw", "Write or draw on top of the screen: notes, ideas, circles around things, arrows, checklists.", drawings={"type": "array", "items": DRAWING},
       remove={"type": "array", "items": {"type": "string"}, "description": "Ids to remove"}, clear={"type": "boolean", "description": "Remove everything first"},
       say=_s("Last call only: your short closing sentence")),
    _t("send_whatsapp", "The only way to message someone. Opens the WhatsApp chat, shows the message and asks the user to approve it; it is sent only if they say yes. Also use it when the text is already typed in the chat.", ["contact", "text"],
       contact=_s("Contact name"), text=_s("The message")),
    _t("when_done", "Keep something for the moment the running sheet job (connection_requests or for_each_row) is finished. Use it whenever the user wants something after that job. Lucy then does it by itself. Call it BEFORE connection_requests or for_each_row if both come in one request, since those end your turn.", ["task"], task=_s("The next step as a complete instruction in the user's own words, with names and message text; empty to drop what was kept")),
    _t("remind", "Speak a reminder aloud later. It works while Lucy is running.", ["text", "seconds"], text=_s("What to say then, as a natural sentence"), seconds=_n("Seconds from now"),
       say=_s("Your short reply, spoken at once")),
    _t("remember", "Save a lasting preference or fact about the user, only when they ask you to remember something or say 'from now on'.", ["note"], note=_s("One short line"),
       say=_s("Your short reply, spoken at once")),
    _t("make_plan", "Get a step-by-step plan from the senior planner. Only for a job that is long or unclear, or after two failed attempts.", ["why"], why=_s("What is hard, or what went wrong")),
    _t("ask_user", "Ask the user one short question aloud and end your turn.", ["question"], question=_s("The question")),
]

def relay(name, args):
    s = socket.socket(socket.AF_UNIX); s.settimeout(120)
    try:
        s.connect(os.environ["LUCY_SOCK"])
        s.sendall(json.dumps({"token": os.environ["LUCY_TOKEN"], "name": name, "args": args}).encode() + b"\n")
        return json.loads(s.makefile().readline())["result"]
    except (OSError, ValueError, KeyError): return "Lucy isn't available."
    finally: s.close()

def content(res):
    if not isinstance(res, dict): return [{"type": "text", "text": str(res)}]
    return [{"type": "text", "text": res["text"]}, {"type": "image", "data": res["image"], "mimeType": "image/jpeg"}]

def main():
    for line in sys.stdin:
        try: m = json.loads(line)
        except ValueError: continue
        if "id" not in m: continue
        k, p = m.get("method"), m.get("params") or {}
        r = {"jsonrpc": "2.0", "id": m["id"]}
        if k == "initialize":
            r["result"] = {"protocolVersion": p.get("protocolVersion", "2025-06-18"), "capabilities": {"tools": {}}, "serverInfo": {"name": "lucy", "version": "1"}}
        elif k == "tools/list": r["result"] = {"tools": TOOLS}
        elif k == "tools/call": r["result"] = {"content": content(relay(p.get("name"), p.get("arguments") or {}))}
        elif k == "ping": r["result"] = {}
        else: r["error"] = {"code": -32601, "message": "Unknown method"}
        print(json.dumps(r), flush=True)

if __name__ == "__main__": main()
