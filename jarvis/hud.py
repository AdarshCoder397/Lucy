"""Orb status file and interruptible speech with the echo lock."""
from __future__ import annotations
import json, re, subprocess, threading, time, uuid
from .config import STATUS_JSON, SPEAKING_FLAG, write_atomic, load
from .cua import Cancelled, check

_lock = threading.Lock()
_me = threading.local()       # .cancel: the current task's cancel event
_voice = {"proc": None, "token": None}
_said = {"text": "", "end": 0.0}

class Quiet(str): "Only shown, never spoken."
class Loud(str): "Always spoken."
_TROUBLE = re.compile(r"\b(?:can'?t|cannot|couldn'?t|didn'?t|isn'?t|aren'?t|wasn'?t|don'?t|won'?t|not sure|unable|failed|refused|stuck|went wrong|no longer|sorry|safety stop|nothing was|needs? you|there'?s (?:no|already)|nahi|nahin)\b|नहीं", re.I)
_ANSWER = re.compile(r"\?\s*$|^(?:hey |ok(?:ay)? |so |and |jarvis |bro |yo )*(?:what|where|who|whose|when|why|how|which|is|are|was|were|does|did|do (?:i|we|you|they)|has|have|kya|kaun|kab|kitn\w*|kaise|kyu\w*)\b|\b(?:tell (?:me|us)|let me know|read (?:it|this|that|out|the|my)|explain|summari[sz]e|describe|calculate|"
                     r"check (?:if|whether|what|how|my|the)|find out|how (?:many|much)|batao|bata do|samjhao|padho|padh ke|kitn\w*)\b|\d\s*(?:x|\*|\+|-|/|times|plus|minus|into|divided by|percent)\s*(?:of\s*)?\d", re.I)
def trouble(text): return bool(_TROUBLE.search(text))
def wants_answer(said): return bool(_ANSWER.search(re.sub(r"^(?:can|could|will|would) you (?:please )?", "", said.strip(), flags=re.I)))
def loud(msg, said="", talk="answers"):
    """Whether a built-in command's result is spoken."""
    if isinstance(msg, (Quiet, Loud)): return isinstance(msg, Loud) or talk == "all"
    return talk == "all" or msg.rstrip().endswith("?") or bool(re.search(r"yes or no\.?$", msg, re.I)) or trouble(msg)

def bind(cancel, said=""):
    _me.cancel, _me.said = cancel, said
def said_now():
    """The request being carried out on this thread, in the user's words."""
    return getattr(_me, "said", "")

def status(state, task, transcript="", reply="", done=0, total=0, detail="ready"):
    c = getattr(_me, "cancel", None)
    if c is not None and c.is_set():
        return                 # a cancelled task may not overwrite the new task's status
    write_atomic(STATUS_JSON, json.dumps({
        "state": state, "task": task, "transcript": transcript, "reply": reply, "done": done, "total": total,
        "cursors": [{"label": "Jarvis", "short": "J1", "detail": detail, "active": True}], "epoch": time.time()}))

def _release(token):
    with _lock:
        if _voice["token"] == token:      # only the current speaker may lift the echo lock
            _voice.update(proc=None, token=None)
            SPEAKING_FLAG.unlink(missing_ok=True)

def silence():
    """Stop any speech now and lift the echo lock."""
    with _lock:
        if _voice["proc"] and _voice["proc"].poll() is None:
            _voice["proc"].kill()
        _voice.update(proc=None, token=None)
        subprocess.run(["/usr/bin/pkill", "-x", "say"], capture_output=True)
        SPEAKING_FLAG.unlink(missing_ok=True)

def speaking(): return _voice["token"] is not None

def lately(tail=2.5):
    """The words Jarvis is saying, or said moments ago: the microphone hears them too."""
    return _said["text"] if speaking() or time.monotonic() - _said["end"] < tail else ""

def speak(text, transcript="", cancel=None):
    text = text.strip()
    if not text:
        return
    check(cancel)
    cfg, token = load(), uuid.uuid4().hex
    hindi = re.search(r"[\u0900-\u097F]", text)
    with _lock:
        if _voice["proc"] and _voice["proc"].poll() is None:
            _voice["proc"].kill()
        SPEAKING_FLAG.write_text(token)               # lock before any sound
        subprocess.run(["/usr/bin/pkill", "-x", "say"], capture_output=True)
        # Text goes through stdin so a reply starting with "-" is never read as an option.
        p = subprocess.Popen(["/usr/bin/say", "-v", cfg["voice_hi"] if hindi else cfg["voice_en"],
                              "-r", str(cfg["voice_rate"])], stdin=subprocess.PIPE,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        _said["text"] = ((_said["text"] + " ") if time.monotonic() - _said["end"] < 3 else "") + text; _said["text"] = _said["text"][-700:]
        _voice.update(proc=p, token=token)
    status("SPEAKING", text, transcript, text, detail="speaking")
    try:
        try:
            p.stdin.write(text.encode()); p.stdin.close()
        except BrokenPipeError:
            pass
        while p.poll() is None:
            if cancel is not None and cancel.wait(0.02):
                p.kill(); raise Cancelled()
            if cancel is None:
                time.sleep(0.02)
        if p.returncode == 0:
            (cancel.wait if cancel is not None else time.sleep)(0.05)
        check(cancel)
    finally:
        _said["end"] = time.monotonic(); _release(token)
