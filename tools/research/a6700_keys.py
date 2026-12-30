"""Plan AT: the power-on launcher's key socket (the protocol server of the panel's ``KeysLink``).

Python, not Rust: runner orchestration glue next to a6700.py; the pure parts (request parse, route table, hello
builder, Darwin event schedule) have unit tests.

Any number of clients (the web panel, a script of your own) connect to ``<run>/keys.sock`` and speak the
``ap-keys-live`` JSON lines (E6700008); a ``power-on --keys FILE`` script feeds the same queue without a socket.
``scheduled`` and ``refused`` go to the sender only, ``fired`` to every client. The launcher queues every request
and handles the queue only at a lockstep boundary (all machines paused), in arrival order:
- AP keys (control wheel, C1): these are AP hardware inputs on the real camera (wheel = AP ADC 0.0, C1 = AP
  GPIO 17.18, E6700017), not Darwin pins. The same line goes to the AP's own ``ap-keys-live`` chardev
  (``apk.sock``), which sets the ADC/GPIO level at ceil(AP guest ms) + 10 ms; its answers are relayed.
- Darwin keys: the pin level is set at this boundary with ``qom-set dw board-pin`` (press = pin low, release = high;
  the machine re-samples the EXTI). A tap releases at the first boundary at or after the hold.
The two routes do NOT act at one guest instant: the Darwin pin changes at the boundary, the AP key up to 10 ms later
(its fixed lead, plus the rounding up to a whole ms). Nothing compensates for that. Every answer carries
``request_epoch`` (the boundary that took the request); a Darwin ``fired`` answer also carries ``epoch`` (the
boundary that applied it) and its guest_ns. Darwin events have no ap-keys schedule input (no replay).
"""
from __future__ import annotations

import json
import select
import socket
import time
from pathlib import Path

from tools.research.a6700_timebase import QmpClosed, TimebaseError

PANEL_SOCK = "keys.sock"
AP_SOCK = "apk.sock"
AP_CHARDEV = "apk"
LEAD_MS = 10                        # the AP's fixed lead (A6700_AP_KEYS_LIVE_LEAD_MS), reported in the hello
HOLD_MS = (10, 10000)
MAX_LINE = 120
MAX_PENDING = 64
AP_ANSWER_WAIT_S = 2.0
DARWIN_SEQ0 = 1_000_000             # Darwin events number apart from the AP's own seq
SCRIPT_LOG = "keys.script.jsonl"    # answers to the --keys script and, once it exists, every fired event
SCRIPT = object()                   # KeyServer.origin of a script request

#: Darwin pin per key (plan AT section 1, all [I]: bit position and polarity, no record names the pins) and the
#: pin level while pressed (the frame byte holds NOT pin, so pressed = low).
#: The power switch (P2A) is not a momentary key: "power on" and "power off" set its two positions (low = ON, the
#: default; front word bit 0 = NOT P2A, plan AT section 1).
POWER_PIN, POWER_LEVEL = "P2A", {"on": 0, "off": 1}
#: The web panel's ON/OFF ring sends a position's "press" and the previous position's "release" (which moves nothing).
POWER_POSITIONS = {f"power-{p}": p for p in POWER_LEVEL}
DARWIN_KEYS = {"play": ("P2B", 0), "menu": ("P30", 0), "shutter-half": ("P32", 0), "af-on": ("P32", 0)}

#: CP controls (bv-controls.md), driven through the CP machine's setters ``cp-gpio-pin`` (port.pin=level) and
#: ``cp-adc-port`` (unit.port=code). Momentary keys: key -> (pin, pressed level); idle is the other level.
#: Pins are [I] names (the map B GPIO records give polarity [O]: pressed = line reads 0).
#: ``shutter-half`` and ``af-on`` are in BOTH tables: one switch, two lines.  Both set front word bit 4 on the
#: Darwin side (E6700017, one bit for both), and only the CP pin tells them apart (XS1_BD_INT 17.13, XAFON_INT
#: 17.6, names [O]).  Run cw-k4: P32 alone reaches the CP front word but not the AP; the CP pin alone gives the AP
#: the half press.  That the real switch drives both lines is [I].
CP_GPIO_KEYS = {"af-on": ("17.6", 0), "shutter-half": ("17.13", 0), "shutter-full": ("17.14", 0),
                "movie": ("17.9", 0), "c2": ("17.10", 0), "fn": ("17.12", 0), "c3": ("17.18", 0),
                "eye": ("17.23", 0)}
_IDLE_ADC = {"1.4": 0x3FF, "1.5": 0x3FF}
_DIAL = {  # position -> (port, band midpoint); the other port of unit 1 reads 0x3FF
    "p": ("1.4", 0x2D), "auto": ("1.4", 0xB6), "mr3": ("1.4", 0x164), "mr2": ("1.4", 0x208),
    "mr1": ("1.5", 0x2D), "m": ("1.5", 0xB6), "s": ("1.5", 0x164), "a": ("1.5", 0x208)}
_LEVER = {"sq": 0x080, "photo": 0x200, "movie": 0x380}
#: hinge pins (P7.18, P7.19, P7.20, P11.20) per state; stowed is the idle state (0x71BC = 5)
_HINGE = {"stowed": (1, 0, 1, 0), "out": (1, 0, 1, 1), "selfie": (0, 0, 1, 1), "turned": (0, 1, 0, 1)}
_HINGE_PINS = ("7.18", "7.19", "7.20", "11.20")
#: State controls (set by "press" only): name -> (cp property, "/"-separated settings)
CP_STATES = {
    **{f"mode-dial-{p}": ("cp-adc-port", "/".join(f"{k}={v:#x}" for k, v in
                                                  {**_IDLE_ADC, port: mid}.items()))
       for p, (port, mid) in _DIAL.items()},
    **{f"lever-{n}": ("cp-adc-port", f"0.11={v:#x}") for n, v in _LEVER.items()},
    **{f"hinge-{n}": ("cp-gpio-pin", "/".join(f"{p}={lv}" for p, lv in zip(_HINGE_PINS, lvs)))
       for n, lvs in _HINGE.items()},
}
#: AP keys: the names the AP's own hello offers over ADC 0.0 / GPIO 17.18 (E6700008).
AP_KEYS = ("enter", "up", "left", "down", "right", "custom")

#: Dials, through the CP setter ``cp-dial`` (positive = clockwise [A]): "<dial> +n|-n" turns n detents;
#: "<dial>-cw|-ccw" (the panel's buttons) turns one detent per press.
DIALS = {"dial-rear": "rear", "wheel": "wheel", "dial-front": "front"}
DETENTS = {f"{d}-{s}": (d, n) for d in DIALS for s, n in (("cw", 1), ("ccw", -1))}
DIAL_STEP_MS = 40                   # [A] one detent per step, two CP dial polls apart
DIAL_MAX = 32
#: Touch panel, through ``cp-touch``: "touch X Y <action> [hold_ms]" in panel coordinates (720x480) or the web
#: panel's "touch <action> X Y [hold_ms]" in screen pixels (640x480).
TOUCH_ACTIONS = ("press", "move", "release", "tap")
TOUCH_PANEL, TOUCH_SCREEN = (720, 480), (640, 480)
TOUCH_HOLD_MS = 100

_UNPROVEN = "no proven input path [U]: "
UNPROVEN = {
    "c1": _UNPROVEN + "body position of GPIO 17.18 not decoded (use custom)",
    "trash": _UNPROVEN + "producer unknown",
}


def parse_touch(tok: list[str]) -> tuple[str, str, tuple]:
    """The tokens of a touch line -> ("touch", action, ((raw x, y), (screen x, y), hold_ms))."""
    usage = "expected 'touch X Y press|move|release|tap [hold_ms]' (720x480)"
    if len(tok) not in (4, 5):
        raise ValueError(usage)
    if tok[1] in TOUCH_ACTIONS:             # the web panel's order, screen pixels
        action, pos, (width, height) = tok[1], tok[2:4], TOUCH_SCREEN
    else:
        action, pos, (width, height) = tok[3], tok[1:3], TOUCH_PANEL
    if action not in TOUCH_ACTIONS or not all(v.isdigit() for v in pos + tok[4:]):
        raise ValueError(usage)
    x, y = int(pos[0]), int(pos[1])
    if x >= width or y >= height:
        raise ValueError(f"touch position outside {width}x{height}")
    hold = int(tok[4]) if len(tok) == 5 else TOUCH_HOLD_MS
    if (len(tok) == 5 and action != "tap") or not HOLD_MS[0] <= hold <= HOLD_MS[1]:
        raise ValueError(f"only tap takes a hold, {HOLD_MS[0]}..{HOLD_MS[1]} guest ms")
    screen_w = TOUCH_SCREEN[0]
    if width == screen_w:
        raw, screen = (round(x * (TOUCH_PANEL[0] - 1) / (screen_w - 1)), y), (x, y)
    else:
        raw, screen = (x, y), (round(x * (screen_w - 1) / (TOUCH_PANEL[0] - 1)), y)
    return "touch", action, (raw, screen, hold)


def parse_request(line: str) -> tuple[str, str, object]:
    """One request line -> (key, action, argument); ("keys", "hello", None) for the hello request. action is
    press, release, tap (argument: hold_ms or None), turn (a dial, argument: detents) or a touch action (argument
    of parse_touch). ValueError carries the refusal text."""
    if len(line) > MAX_LINE:
        raise ValueError(f"request longer than {MAX_LINE} bytes")
    tok = line.split()
    if tok == ["keys"]:
        return "keys", "hello", None
    if tok[:1] == ["touch"]:
        return parse_touch(tok)
    if tok[:1] == ["power"]:
        if len(tok) != 2 or tok[1] not in POWER_LEVEL:
            raise ValueError("the power switch takes 'power on' or 'power off'")
        return "power", tok[1], None
    if len(tok) == 2 and tok[0] in DIALS:
        digits = tok[1][1:] if tok[1][:1] in ("+", "-") else tok[1]
        if not digits.isdigit() or not 1 <= int(digits) <= DIAL_MAX:
            raise ValueError(f"{tok[0]} turns by +1..+{DIAL_MAX} or -1..-{DIAL_MAX} detents")
        return tok[0], "turn", int(tok[1])
    if len(tok) == 3 and tok[1] == "tap":
        if not tok[2].isdigit() or not HOLD_MS[0] <= int(tok[2]) <= HOLD_MS[1]:
            raise ValueError(f"tap needs a hold of {HOLD_MS[0]}..{HOLD_MS[1]} guest ms")
        hold = int(tok[2])
    elif len(tok) == 2 and tok[1] in ("press", "release"):
        hold = None
    else:
        raise ValueError("expected '<key> press|release' or '<key> tap <hold_ms>'")
    if len(tok[0]) > 39:
        raise ValueError("key name longer than 39 characters")
    return tok[0], tok[1], hold


def route(key: str, ap_names=AP_KEYS) -> tuple[str, str | None]:
    """(route, refusal): route is "ap", "darwin", "cp", "both" (Darwin and CP) or "none"; the refusal is None when
    the key can be sent."""
    if key == "power" or key in POWER_POSITIONS:
        return "darwin", None
    if key in DARWIN_KEYS:
        return "both" if key in CP_GPIO_KEYS else "darwin", None
    if key in CP_GPIO_KEYS or key in CP_STATES or key in DIALS or key in DETENTS or key == "touch":
        return "cp", None
    if key in ap_names:
        return "ap", None
    if key in UNPROVEN:
        return "none", UNPROVEN[key]
    return "none", f"unknown key '{key}'"


def cp_events(key: str, action: str, hold, ap_ns: int, seq0: int) -> list[dict]:
    """The CP setter events of one request (same timing as darwin_events). A state control (mode dial, lever,
    hinge) is set by "press" and has no release; ValueError carries the refusal text. A dial detent's release
    has prop None: it sets nothing."""
    ms = ap_ns // 1_000_000
    if key == "touch":
        (x, y), (sx, sy), ms_down = hold
        plan = {"press": [("press", ms, "down")], "move": [("move", ms, "move")], "release": [("release", ms, "up")],
                "tap": [("press", ms, "down"), ("release", ms + ms_down, "up")]}[action]
        return [{"seq": seq0 + i, "key": key, "action": a, "guest_ms": t, "args": f" {sx} {sy}", "prop": "cp-touch",
                 "value": f"{x},{y},{what}"} for i, (a, t, what) in enumerate(plan)]
    if key in DIALS:
        name, step = DIALS[key], 1 if hold > 0 else -1
        return [{"seq": seq0 + i, "key": key, "action": "press", "guest_ms": ms + i * DIAL_STEP_MS,
                 "prop": "cp-dial", "value": f"{name}:{step:+d}"} for i in range(abs(hold))]
    if key in DETENTS:
        dial, step = DETENTS[key]
        turn = {"prop": "cp-dial", "value": f"{DIALS[dial]}:{step:+d}"}
        plan = [("press", ms, turn)] if action != "release" else []
        if action != "press":
            plan.append(("release", ms + (hold or 0), {"prop": None, "value": None}))
        return [{"seq": seq0 + i, "key": key, "action": a, "guest_ms": t, **what}
                for i, (a, t, what) in enumerate(plan)]
    if key in CP_STATES:
        if action != "press":
            raise ValueError(f"{key} is a state: send 'press' to select it (it has no release)")
        prop, val = CP_STATES[key]
        return [{"seq": seq0, "key": key, "action": "press", "guest_ms": ms, "prop": prop, "value": val}]
    pin, pressed = CP_GPIO_KEYS[key]
    plan = [("press", ms)] if action in ("press", "tap") else [("release", ms)]
    if action == "tap":
        plan.append(("release", ms + hold))
    return [{"seq": seq0 + i, "key": key, "action": a, "guest_ms": t, "prop": "cp-gpio-pin",
             "value": f"{pin}={pressed if a == 'press' else 1 - pressed}"} for i, (a, t) in enumerate(plan)]


def darwin_events(key: str, action: str, hold: int | None, ap_ns: int, seq0: int) -> list[dict]:
    """The Darwin pin events of one request taken at a boundary at AP guest time ap_ns. A press (and a tap's first
    event) is due now; a tap's release is due hold ms after the boundary's whole ms."""
    ms = ap_ns // 1_000_000
    if key == "power":
        return [{"seq": seq0, "key": key, "action": action, "guest_ms": ms, "pin": POWER_PIN,
                 "level": POWER_LEVEL[action]}]
    if key in POWER_POSITIONS:
        return [] if action == "release" else [{"seq": seq0, "key": key, "action": "press", "guest_ms": ms,
                                                "pin": POWER_PIN, "level": POWER_LEVEL[POWER_POSITIONS[key]]}]
    pin, pressed = DARWIN_KEYS[key]
    plan = [("press", ms)] if action in ("press", "tap") else [("release", ms)]
    if action == "tap":
        plan.append(("release", ms + hold))
    return [{"seq": seq0 + i, "key": key, "action": a, "guest_ms": t, "pin": pin,
             "level": pressed if a == "press" else 1 - pressed} for i, (a, t) in enumerate(plan)]


def schedule_text(ev: dict) -> str:
    return f"{ev['guest_ms']} {ev['key']} {ev['action']}{ev.get('args', '')}"


def parse_script(text: str) -> list[tuple[int, str]]:
    """A key script: lines ``<AP guest ms> <key> press|release`` or ``<AP guest ms> <key> tap <hold_ms>``; ``#``
    starts a comment. Returns (ms, request line) sorted by time; ValueError names the line."""
    out = []
    for n, raw in enumerate(text.splitlines(), 1):
        tok = raw.split("#", 1)[0].split()
        if not tok:
            continue
        line = " ".join(tok[1:])
        try:
            if not tok[0].isdigit():
                raise ValueError("expected '<guest_ms> <key> press|release|tap <hold_ms>'")
            key, action, hold = parse_request(line)
            where, why = route(key)
            if why:
                raise ValueError(why)
            if where in ("cp", "both"):
                cp_events(key, action, hold, 0, 0)
        except ValueError as exc:
            raise ValueError(f"key script line {n}: {exc}") from None
        out.append((int(tok[0]), line))
    return sorted(out, key=lambda e: e[0])


def build_hello(ap_hello: dict | None, guest_ns: int, icount: int, epoch: int, cp_on: bool = True) -> dict:
    """The hello the panel reads: the AP's own entries (copied, or unavailable while the AP socket is down),
    the Darwin keys, the CP controls and every other control as unavailable."""
    ap_entries = {k.get("name"): k for k in (ap_hello or {}).get("keys", []) if isinstance(k, dict)}
    keys = []
    for name in AP_KEYS:
        keys.append(ap_entries.get(name) or {"name": name, "input": "ap", "available": False,
                                              "needs": "the AP key socket (apk.sock) is not connected yet"})
    for name, (pin, _level) in DARWIN_KEYS.items():
        both = f" + cp cp-gpio-pin {CP_GPIO_KEYS[name][0]}" if name in CP_GPIO_KEYS else ""
        keys.append({"name": name, "input": f"darwin {pin}{both}", "available": cp_on or not both})
    for name in [n for n in [*CP_GPIO_KEYS, *CP_STATES] if n not in DARWIN_KEYS]:
        prop, val = CP_STATES[name] if name in CP_STATES else ("cp-gpio-pin", CP_GPIO_KEYS[name][0])
        entry = {"name": name, "input": f"cp {prop} {val}", "available": cp_on}
        if not cp_on:
            entry["needs"] = "the CP machine client is not connected"
        keys.append(entry)
    for name, prop in [*((n, "cp-dial") for n in (*DIALS, *DETENTS)), ("touch", "cp-touch")]:
        keys.append({"name": name, "input": f"cp {prop}", "available": cp_on,
                     **({} if cp_on else {"needs": "the CP machine client is not connected"})})
    keys += [{"name": n, "input": f"darwin {POWER_PIN}", "available": True} for n in POWER_POSITIONS]
    keys += [{"name": n, "input": "none", "available": False, "needs": why} for n, why in UNPROVEN.items()]
    return {"ap_keys_live": "hello", "version": 1, "lead_ms": LEAD_MS, "hold_ms": list(HOLD_MS),
            "guest_ns": guest_ns, "icount": icount, "epoch": epoch, "keys": keys, "raw": []}


class KeyServer:
    """The listener and the boundary queue. ``boundary`` is the only place that reads or writes a socket."""

    def __init__(self, run: Path, script: list[tuple[int, str]] | None = None):
        self.script = list(script or [])      # (AP guest ms, request line), sorted: parse_script
        self.script_log = Path(run) / SCRIPT_LOG
        self.path = Path(run) / PANEL_SOCK
        self.ap_path = Path(run) / AP_SOCK
        self.path.unlink(missing_ok=True)
        self.listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.listener.bind(str(self.path))
        self.listener.listen(8)
        self.listener.setblocking(False)
        self.clients: dict[socket.socket, bytes] = {}    # connected client -> unread bytes
        self.origin: object = None        # the client (or SCRIPT) whose request is being handled
        self.ap: socket.socket | None = None
        self.abuf = b""
        self.ap_hello: dict | None = None
        self.hello_has_ap = False         # the last hello sent to the clients carried the AP's entries
        self.pending: list[dict] = []     # Darwin events not yet applied (a tap's release)
        self.request_epoch: dict[int, int] = {}   # AP seq -> boundary that took the request
        self.seq = DARWIN_SEQ0
        self.epoch = 0
        self.ns = 0
        self.icount = None
        self.live_used = False    # a client (not the script) pressed a key: the run is no longer what its script says
        self.cp_seen = False      # the launcher passed a CP client at a boundary
        self.cp = None

    def close(self) -> None:
        for s in (*self.clients, self.ap, self.listener):
            if s is not None:
                s.close()
        self.clients.clear()
        self.path.unlink(missing_ok=True)

    # ---- sockets
    def _send(self, obj: dict) -> None:
        """A fired line, and a hello nobody asked for, goes to every client; any other answer to ``origin``."""
        line = json.dumps(obj, separators=(",", ":"))
        kind = obj.get("ap_keys_live")
        everyone = kind == "fired" or (kind == "hello" and self.origin is None)
        if self.origin is SCRIPT or (obj.get("ap_keys_live") == "fired" and self.script_log.exists()):
            with open(self.script_log, "a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        for client in list(self.clients) if everyone else [self.origin]:
            if client not in self.clients:
                continue
            try:
                client.sendall(line.encode() + b"\n")
            except OSError:
                client.close()
                del self.clients[client]

    def _lines(self, sock: socket.socket | None, buf: bytes, timeout: float = 0.0):
        """(lines, rest, sock): non-blocking read of one socket; sock becomes None on EOF."""
        if sock is None:
            return [], buf, None
        while select.select([sock], [], [], timeout)[0]:
            timeout = 0.0
            try:
                data = sock.recv(65536)
            except OSError:
                data = b""
            if not data:
                sock.close()
                return [], b"", None
            buf += data
        lines = buf.split(b"\n")
        return [x.decode("utf-8", "replace") for x in lines[:-1]], lines[-1], sock

    def _ap_connect(self) -> None:
        if self.ap is None and self.ap_path.exists():
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                s.connect(str(self.ap_path))
            except OSError:
                s.close()
                return
            self.ap, self.abuf = s, b""

    def _from_ap(self, timeout: float = 0.0) -> int:
        """Relay the AP's answers to the panel; returns the number of scheduled/refused lines relayed."""
        lines, self.abuf, self.ap = self._lines(self.ap, self.abuf, timeout)
        answers = 0
        for line in lines:
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            kind = obj.get("ap_keys_live")
            if kind == "hello":
                self.ap_hello = obj
                continue
            if kind == "scheduled":
                self.request_epoch[obj.get("seq")] = self.epoch
            if kind in ("scheduled", "fired"):
                obj["request_epoch"] = self.request_epoch.get(obj.get("seq"), self.epoch)
            if kind == "fired":
                obj["relay_epoch"] = self.epoch
            if kind in ("scheduled", "refused"):
                answers += 1
            self._send(obj)
        return answers

    # ---- the boundary
    def hello(self) -> dict:
        self.hello_has_ap = self.ap_hello is not None
        return build_hello(self.ap_hello, self.ns, self.icount or 0, self.epoch, cp_on=self.cp_seen)

    def _icount(self, ap) -> int:
        if self.icount is None:
            self.icount = ap.icount()
        return self.icount

    def next_ns(self) -> int | None:
        """AP guest time of the next event this server knows of; None: nothing is planned."""
        due = [ms * 1_000_000 for ms, _ in self.script[:1]] + [ev["guest_ms"] * 1_000_000 for ev in self.pending]
        return min(due, default=None)

    def boundary(self, epoch: int, ap_ns: int, ap, dw, cp=None) -> None:
        """All machines are paused. ap, dw and cp are the drive clients (icount, qom-set); the CP controls need cp."""
        self.epoch, self.ns, self.icount = epoch, ap_ns, None
        self.cp, self.cp_seen = cp, cp is not None
        self._ap_connect()
        self.origin = None
        self._from_ap()
        while True:
            try:
                client, _ = self.listener.accept()
            except BlockingIOError:
                break
            client.setblocking(False)
            self.clients[client] = b""
            self.origin = client
            self._send(self.hello())
            self.origin = None
        self._apply_due(ap_ns, ap, dw)
        if self.clients and self.ap_hello is not None and not self.hello_has_ap:
            self._send(self.hello())            # the AP's hello came after a client's: send the keys again
        for client in list(self.clients):
            lines, rest, alive = self._lines(client, self.clients[client])
            if alive is None:
                del self.clients[client]
                continue
            self.clients[client] = rest
            for line in lines:
                self.origin = client
                self._request(line.strip(), ap, dw)
        while self.script and self.script[0][0] * 1_000_000 <= ap_ns:
            line = self.script[0][1]
            if route(line.split()[0])[0] == "ap" and self.ap_hello is None:
                break                           # the AP's key chardev is not up yet: keep the order and wait
            self.script.pop(0)
            self.origin = SCRIPT
            self._request(line, ap, dw)
        self.origin = None

    def _refuse(self, line: str, why: str) -> None:
        self._send({"ap_keys_live": "refused", "request": line, "error": why})

    def _request(self, line: str, ap, dw) -> None:
        if not line:
            return
        try:
            key, action, hold = parse_request(line)
        except ValueError as exc:
            return self._refuse(line, str(exc))
        if key == "keys":
            return self._send(self.hello())
        self.live_used |= self.origin is not SCRIPT
        where, why = route(key)
        if why:
            return self._refuse(line, why)
        if where == "ap":
            if self.ap is None:
                return self._refuse(line, "the AP key socket is not connected")
            self.ap.sendall(line.encode() + b"\n")
            want, got, end = (2 if action == "tap" else 1), 0, time.monotonic() + AP_ANSWER_WAIT_S
            while got < want and time.monotonic() < end and self.ap is not None:
                got += self._from_ap(0.05)
            if got < want:      # a refusal already counts as the answer; a silent AP does not
                self._refuse(line, "the AP did not answer in time")
            return
        if where != "darwin" and self.cp is None:
            return self._refuse(line, "the CP machine client is not connected")
        events = darwin_events(key, action, hold, self.ns, self.seq) if where != "cp" else []
        if where != "darwin":
            try:
                events += cp_events(key, action, hold, self.ns, self.seq + len(events))
            except ValueError as exc:
                return self._refuse(line, str(exc))
        if len(self.pending) + len(events) > MAX_PENDING:
            return self._refuse(line, f"{MAX_PENDING} events are already pending")
        self.seq += len(events)
        for ev in events:
            ev["request_epoch"] = self.epoch
            ev["origin"] = self.origin      # a refusal at a later boundary goes to the same requester
        for ev in events:
            self._send({"ap_keys_live": "scheduled", "seq": ev["seq"], "key": key, "action": ev["action"],
                        "guest_ms": ev["guest_ms"], "schedule": schedule_text(ev),
                        "request_guest_ns": self.ns, "request_icount": self._icount(ap),
                        "request_epoch": self.epoch})
        self.pending += events
        self._apply_due(self.ns, ap, dw)

    def _apply_due(self, ap_ns: int, ap, dw) -> None:
        caller = self.origin
        for ev in [e for e in self.pending if e["guest_ms"] * 1_000_000 <= ap_ns]:
            self.pending.remove(ev)
            self.origin = ev["origin"]
            self._apply(ev, ap, dw)
        self.origin = caller

    def _apply(self, ev: dict, ap, dw) -> None:
        if "prop" in ev:      # a CP control: one setter call (hold ADC states at least 120 ms: key debounce)
            if self.cp is None:
                return self._refuse(schedule_text(ev), "the CP machine client is not connected")
            if ev["prop"] is None:      # a detent's release sets nothing
                effect = "none"
            else:
                try:
                    self.cp.command("qom-set", {"path": "/machine", "property": ev["prop"], "value": ev["value"]})
                except QmpClosed:
                    raise
                except TimebaseError as exc:    # the setter refused (move or release without a finger)
                    return self._refuse(schedule_text(ev), str(exc))
                effect = f"cp {ev['prop']} {ev['value']}"
        else:
            dw.command("qom-set", {"path": "/machine", "property": "board-pin", "value": f"{ev['pin']}={ev['level']}"})
            effect = f"darwin pin {ev['pin']} = {ev['level']}"
        self._send({"ap_keys_live": "fired", "seq": ev["seq"], "key": ev["key"], "action": ev["action"],
                    "guest_ms": ev["guest_ms"], "schedule": schedule_text(ev), "guest_ns": self.ns,
                    "icount": self._icount(ap), "late_ns": self.ns - ev["guest_ms"] * 1_000_000,
                    "effect": effect, "epoch": self.epoch,
                    "request_epoch": ev.get("request_epoch", self.epoch)})
