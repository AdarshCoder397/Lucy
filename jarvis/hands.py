"""Notices the user's own hands: moving the mouse makes Jarvis wait, Escape twice stops it. Reads counters only; no permission needed."""
from __future__ import annotations
import ctypes, time
_q = ctypes.CDLL("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
_q.CGEventSourceSecondsSinceLastEventType.restype = ctypes.c_double
_q.CGEventSourceSecondsSinceLastEventType.argtypes = [ctypes.c_int32, ctypes.c_uint32]
_q.CGEventSourceKeyState.restype = ctypes.c_bool
_q.CGEventSourceKeyState.argtypes = [ctypes.c_int32, ctypes.c_uint16]
class _Pt(ctypes.Structure): _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]
_q.CGEventCreate.restype = ctypes.c_void_p; _q.CGEventCreate.argtypes = [ctypes.c_void_p]
_q.CGEventGetLocation.restype = _Pt; _q.CGEventGetLocation.argtypes = [ctypes.c_void_p]
_q.CFRelease.argtypes = [ctypes.c_void_p]
def pointer():
    """Where the Mac's pointer is now."""
    e = _q.CGEventCreate(None)
    if not e: return None
    p = _q.CGEventGetLocation(e); _q.CFRelease(e); return p.x, p.y
_q.CGWarpMouseCursorPosition.argtypes = [_Pt]
def put_back(at):
    """Return the user's mouse to where it was before Jarvis had to borrow it for a click."""
    if at: _q.CGWarpMouseCursorPosition(_Pt(*at)); _q.CGAssociateMouseAndMouseCursorPosition(1); mark()
HID, MOVED, ESC = 1, 5, 53
ours = 0.0                      # when Jarvis last used the pointer or keyboard itself
def mark():
    global ours; ours = time.monotonic()
def since_move(): return _q.CGEventSourceSecondsSinceLastEventType(HID, MOVED)
def user_moving():
    s = since_move(); return s < .3 and time.monotonic() - s > ours + .08
def yield_to_user(cancel, pause, limit=5):
    """Wait while the user is moving the mouse."""
    end = time.monotonic() + limit
    while user_moving() and time.monotonic() < end: pause(.05, cancel)
class Escape:
    """poll() is True once, on the second press within a second."""
    def __init__(self): self.down, self.last = False, 0.0
    def poll(self, state=None):
        now, d = time.monotonic(), _q.CGEventSourceKeyState(HID, ESC) if state is None else state
        press, self.down = d and not self.down, d
        if not press or now - ours < .25: return False
        twice, self.last = now - self.last < 1, now
        if twice: self.last = 0.0
        return twice
