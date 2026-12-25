"""Paths and user settings (~/.jarvis/config.json). Keys live only in that file."""
from __future__ import annotations
import json, os
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]   # works from any folder
BRAINS_JSON = BASE / "brains.json"           # what the orb's menu shows about each brain
ROUTES = BASE / "routes.jsonl"              # which model did what and how fast; never what was said
STATUS_JSON, INBOX, HINTS = BASE / "status.json", BASE / "inbox.jsonl", BASE / "hints.json"
SPEAKING_FLAG, WARM_PID = BASE / "speaking.flag", BASE / "warm.pid"
ORB_APP, OCR_BIN = BASE / "JarvisOrb.app", BASE / "ocr"
CFG_DIR = Path.home() / ".jarvis"
CFG_FILE = CFG_DIR / "config.json"
_cua = Path.home() / ".local/bin/cua-driver"
CUA_BIN = str(_cua) if _cua.exists() else "/Applications/CuaDriver.app/Contents/MacOS/cua-driver"
SESSION = "Jarvis"

DEFAULTS = {
    "llm": {
        "provider": "auto",       # codex | claude | antigravity | auto (local servers only) | openai | anthropic | claude_cli | none
        "auto_switch": True,      # when one of codex, claude and antigravity runs out, carry on with another
        "smart": True,            # pick the model and effort by how hard the request is, and the brain by what is left
        "models": {},             # e.g. {"codex": "gpt-6.1-terra"}; empty means the fastest
        "planner": True,          # harder requests are planned by a stronger model first
        "planners": {},           # e.g. {"codex": "gpt-6.3-astra"}; empty means the best one for each brain
        "base_url": "",           # openai-compatible: Ollama, LM Studio, MLX, OpenRouter, Gemini
        "model": "",
        "api_key": "",
        "send_screenshot": False,  # True also sends a picture for visual questions
        "timeout_s": 30,
    },
    "brain_needs_name": False,    # True: speech reaches the brain only after "Jarvis"
    "confirm_sends": "always",    # always | inexact (ask only if the contact is not an exact match)
    "talk": "answers",            # answers: ordinary actions are done silently | all: every result is spoken
    "voice_en": "Aman", "voice_hi": "Lekha", "voice_rate": 215,
    "speed": "fast",              # fast | balanced | deliberate: how quickly the cursor moves
    "free": True,                 # do ordinary things without asking; messages, money and permanent deletions are always checked
    "learn": True,                # remember what worked and what didn't (~/.jarvis/learned.json)
    "contacts": [],               # names to help speech recognition
}

def load() -> dict:
    cfg = json.loads(json.dumps(DEFAULTS))
    try:
        user = json.loads(CFG_FILE.read_text())
    except FileNotFoundError:
        CFG_DIR.mkdir(mode=0o700, exist_ok=True)
        fd = os.open(CFG_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(DEFAULTS, f, indent=2)
        return cfg
    except ValueError as e:
        raise RuntimeError(f"~/.jarvis/config.json is not valid JSON: {e}")
    for k, v in user.items():
        if isinstance(v, dict) and isinstance(cfg.get(k), dict):
            cfg[k].update(v)
        else:
            cfg[k] = v
    return cfg

def save(changes: dict) -> None:
    """Change a few settings in the user's file, leaving the rest as they are."""
    load(); user = json.loads(CFG_FILE.read_text()); user.update(changes)
    with open(CFG_FILE, "r+") as f: f.truncate(0); json.dump(user, f, indent=2, ensure_ascii=False)

def save_llm(**changes) -> None:
    save({"llm": {**json.loads(CFG_FILE.read_text()).get("llm", {}), **changes}})

def instructions(add=None) -> str:
    """The user's standing instructions (~/.jarvis/instructions.txt), which they can edit."""
    p = CFG_DIR / "instructions.txt"
    old = p.read_text(encoding="utf-8") if p.exists() else ""
    if add and add.strip() not in old:
        old = (old.rstrip() + "\n" + add.strip()).lstrip() + "\n"
        with os.fdopen(os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f: f.write(old)
    return old[-2500:]

def write_atomic(path: Path, text: str) -> None:
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)
