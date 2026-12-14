"""Platform-independent part: encrypted link, edge switching, main/other roles."""
import atexit, collections, functools, hashlib, hmac, json, os, queue, socket, struct, sys, threading, time

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

import files, layout
from keys import SWAP

PORT = 24817
MAGIC = b"EDGEHOP1"
FIND, HERE = b"EDGEHOP-FIND", b"EDGEHOP-HERE"    # automatic finding on the local network (UDP)
MAX_FRAME = 4 * 1024 * 1024
MAX_CLIP_BYTES = 1_000_000  # clipboard text, UTF-8
TIMEOUT = 5.0               # seconds of silence before the link counts as dead
PING_EVERY = 1.0
RETRY_EVERY = 2.0
OPPOSITE = {"left": "right", "right": "left", "top": "bottom", "bottom": "top"}
FEATURES = ["files", "layout", "layout_window"]  # what this version understands, told to the other side
FILE_MESSAGES = ("files", "files_list", "chunk", "files_end")


# ---------------------------------------------------------------- logging
# Printing can block (on Windows, clicking into the console pauses all output) and the
# input hooks must never wait, so lines go through a queue to a writer thread.
_log_q = queue.SimpleQueue()
recent = collections.deque(maxlen=40)     # shown in the EdgeHop window
_log_file = None


def log_to_file(path, max_bytes=1_000_000):
    global _log_file
    try:
        if path.exists() and path.stat().st_size > max_bytes:
            path.replace(path.with_name(path.name + ".old"))
        _log_file = open(path, "a", encoding="utf-8", buffering=1)
    except OSError:
        _log_file = None


_log_lock = threading.Lock()
_log_closed = False


def _log_writer():
    while True:
        line = _log_q.get()
        with _log_lock:
            if _log_closed:
                continue
            _write_line(line)


def _write_line(line):
    try:
        print(line, flush=True)
    except Exception:
        pass
    if _log_file:
        try:
            _log_file.write(time.strftime("%Y-%m-%d ") + line + "\n")
        except Exception:
            pass


threading.Thread(target=_log_writer, daemon=True, name="log").start()


def log(*a):
    line = time.strftime("%H:%M:%S") + " " + " ".join(str(x) for x in a)
    recent.append(line)
    _log_q.put(line)


def flush_log(timeout=1.0):
    end = time.time() + timeout
    while not _log_q.empty() and time.time() < end:
        time.sleep(0.01)
    time.sleep(0.05)


@atexit.register
def _close_log():
    """Stops the writer thread before Python shuts down; printing from a background
    thread during shutdown can crash the interpreter."""
    global _log_closed
    flush_log(0.5)
    with _log_lock:
        _log_closed = True


class Quiet:
    """Logs a repeating problem once, and again only when it changes."""

    def __init__(self):
        self.last = None

    def __call__(self, *a):
        text = " ".join(str(x) for x in a)
        if text != self.last:
            self.last = text
            log(text)

    def reset(self):
        self.last = None


@functools.lru_cache(maxsize=1)
def computer_name():
    """The name people know the computer by ("Sam's MacBook Pro", "OFFICE-PC")."""
    if sys.platform == "darwin":
        try:
            import subprocess
            name = subprocess.run(["scutil", "--get", "ComputerName"], capture_output=True,
                                  text=True, timeout=2).stdout.strip()
            if name:
                return name[:80]
        except (OSError, subprocess.SubprocessError):
            pass
    name = socket.gethostname()
    if name.endswith(".local"):
        name = name[:-len(".local")]
    return name[:80]


def local_addresses():
    """This computer's IPv4 addresses on the local network, best guess first."""
    found = []
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))        # sends nothing; just picks the interface
        found.append(s.getsockname()[0])
    except OSError:
        pass
    finally:
        s.close()
    for ip in _named_addresses():
        if ip not in found and not ip.startswith(("127.", "169.254.")):
            found.append(ip)
    return found


_names = {"at": 0.0, "found": [], "thread": None}


def _named_addresses(wait=0.3):
    """Other addresses listed under this computer's name. A Mac can take half a minute to
    look its own name up, so that happens in the background and is never waited for long."""
    def look():
        try:
            _names["found"] = [i[4][0] for i in socket.getaddrinfo(
                socket.gethostname(), None, socket.AF_INET)]
        except OSError:
            pass

    t = _names["thread"]
    if t is None or (not t.is_alive() and time.monotonic() - _names["at"] > 60):
        t = _names["thread"] = threading.Thread(target=look, daemon=True, name="names")
        _names["at"] = time.monotonic()
        t.start()
        t.join(wait)
    return list(_names["found"])


# ---------------------------------------------------------------- keys from the pairing code
@functools.lru_cache(maxsize=8)
def master_key(code):
    return Scrypt(salt=MAGIC, length=32, n=2**14, r=8, p=1).derive(code.encode())


@functools.lru_cache(maxsize=8)
def find_tag(code):
    """Identifies a pair on the network without revealing the code."""
    return HKDF(hashes.SHA256(), 16, None, b"discover").derive(master_key(code))


@functools.lru_cache(maxsize=8)
def _find_key(code):
    return HKDF(hashes.SHA256(), 32, None, b"discover-reply").derive(master_key(code))


def find_proof(code, challenge):
    """Only a computer that knows the pairing code can answer a fresh challenge."""
    return hmac.new(_find_key(code), challenge, hashlib.sha256).digest()[:16]


# ---------------------------------------------------------------- encrypted link
def _recv_exact(sock, n, deadline=None):
    buf = bytearray()
    while len(buf) < n:
        if deadline is not None:
            left = deadline - time.monotonic()
            if left <= 0:
                raise ConnectionError("no answer in time")
            sock.settimeout(min(TIMEOUT, left))
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("connection closed")
        buf += chunk
    return bytes(buf)


class AuthError(ConnectionError):
    pass


class Link:
    """AES-GCM framed JSON. Both ends must know the same pairing code."""

    def __init__(self, sock, code, is_main):
        deadline = time.monotonic() + TIMEOUT       # for the whole handshake
        sock.settimeout(TIMEOUT)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        # A small send buffer keeps keyboard and mouse messages from queueing behind a
        # large file transfer.
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 128 * 1024)
        self.sock = sock
        mine = MAGIC + os.urandom(16)
        sock.sendall(mine)
        theirs = _recv_exact(sock, len(mine), deadline)
        if not theirs.startswith(MAGIC):
            raise AuthError("the other side is not EdgeHop, or a different version")
        salt = (mine + theirs) if is_main else (theirs + mine)
        master = master_key(code)

        def key(label):
            return AESGCM(HKDF(hashes.SHA256(), 32, salt, label).derive(master))

        m2o, o2m = key(b"main->other"), key(b"other->main")
        self._tx, self._rx = (m2o, o2m) if is_main else (o2m, m2o)
        self._tx_n = self._rx_n = 0
        self._lock = threading.Lock()
        # Prove both sides hold the code before anything else is accepted.
        self.send({"t": "auth", "os": sys.platform, "features": FEATURES})
        try:
            hello = self.recv(limit=256, deadline=deadline)
        except (ConnectionError, ValueError) as e:
            raise AuthError(f"pairing failed: {e}") from None
        if hello.get("t") != "auth":
            raise AuthError("pairing failed")
        sock.settimeout(TIMEOUT)
        self.peer_os = hello.get("os") if isinstance(hello.get("os"), str) else None
        feats = hello.get("features")
        self.peer_features = set(f for f in feats if isinstance(f, str)) \
            if isinstance(feats, list) else set()

    def _frame(self, msg):
        data = json.dumps(msg, ensure_ascii=False, separators=(",", ":")).encode("utf-8", "replace")
        ct = self._tx.encrypt(self._tx_n.to_bytes(12, "big"), data, None)
        self._tx_n += 1
        return struct.pack(">I", len(ct)) + ct

    def send(self, msg):
        self.send_many([msg])

    def send_many(self, msgs):
        with self._lock:
            self.sock.sendall(b"".join(self._frame(m) for m in msgs))

    def recv(self, limit=MAX_FRAME, deadline=None):
        (n,) = struct.unpack(">I", _recv_exact(self.sock, 4, deadline))
        if n > limit:
            raise ConnectionError("oversized message")
        ct = _recv_exact(self.sock, n, deadline)
        try:
            data = self._rx.decrypt(self._rx_n.to_bytes(12, "big"), ct, None)
        except Exception:
            raise ConnectionError("is the pairing code the same on both computers?") from None
        self._rx_n += 1
        msg = json.loads(data)
        if not isinstance(msg, dict) or not isinstance(msg.get("t"), str):
            raise ConnectionError("malformed message")
        return msg

    def close(self):
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.sock.close()


class Sender:
    """Sends from its own thread so input hooks never wait on the network.

    Whatever piled up while the last write was going out leaves as one write, and
    back-to-back mouse moves are added together, so a slow moment on Wi-Fi shows up as
    one bigger step instead of a growing delay.
    """

    def __init__(self, link):
        self.link, self.q = link, queue.Queue(maxsize=5000)
        self.bulk = queue.Queue(maxsize=8)      # file pieces: sent only between input
        self.work = threading.Event()           # set by both lanes, so neither waits on the other
        self.alive = True
        threading.Thread(target=self._run, daemon=True, name="sender").start()

    def put(self, msg):
        try:
            self.q.put_nowait(msg)
            self.work.set()
        except queue.Full:
            self.stop()

    def put_bulk(self, msg, timeout):
        """Queues a piece of a file transfer; waits while the lane is full. False if it
        could not be queued in time (try again while the link is alive)."""
        if not self.alive:
            return False
        try:
            self.bulk.put(msg, timeout=timeout)
            self.work.set()
            return True
        except queue.Full:
            return False

    def _run(self):
        try:
            while self.alive:
                quiet = False
                if self.q.empty() and self.bulk.empty():
                    quiet = not self.work.wait(PING_EVERY)
                self.work.clear()       # cleared before taking, so a later put wakes us again
                batch = []
                while len(batch) < 500:
                    try:
                        batch.append(self.q.get_nowait())
                    except queue.Empty:
                        break
                out = []
                for msg in batch:
                    if msg["t"] == "move" and out and out[-1]["t"] == "move":
                        out[-1] = {"t": "move", "dx": out[-1]["dx"] + msg["dx"],
                                   "dy": out[-1]["dy"] + msg["dy"]}
                    else:
                        out.append(msg)
                try:
                    out.append(self.bulk.get_nowait())
                except queue.Empty:
                    pass
                if not out:
                    if not quiet:
                        continue                # woken for something already sent
                    out = [{"t": "ping"}]       # a quiet second: keep the link known alive
                if self.alive:
                    self.link.send_many(out)
        except (OSError, ConnectionError, ValueError):
            pass
        finally:
            self.stop()

    def stop(self):
        if self.alive:
            self.alive = False
            self.work.set()         # the sending thread ends now, not after its wait
            self.link.close()       # wakes the reader, which cleans up


class Clipboard:
    """Copies text across when control moves, only if it changed.

    Reading the clipboard can take a moment (on a Mac it starts a helper program), so it
    happens on its own thread and never holds up the mouse.
    """

    def __init__(self, backend, enabled, files_folder=None):
        self.b, self.enabled, self.last = backend, enabled, None
        self.files_folder = files_folder
        self.last_files = None
        self._lock = threading.Lock()
        self._old_peer = Quiet()

    def _copied_files(self):
        get = getattr(self.b, "clipboard_files", None)
        if get is None or not self.files_folder:
            return None
        try:
            return [p for p in get() if p] or None
        except Exception:
            return None

    def outgoing(self):
        if not self.enabled:
            return None
        with self._lock:
            try:
                text = self.b.clipboard_get()
            except Exception:
                return None
            if text:        # half an emoji (a lone surrogate) cannot be sent as UTF-8
                text = text.encode("utf-8", "replace").decode("utf-8")
            if (not text or text == self.last
                    or len(text.encode("utf-8")) > MAX_CLIP_BYTES):
                return None
            self.last = text
            self.last_files = None
            return {"t": "clip", "text": text}

    def send_async(self, sender):
        if not self.enabled or sender is None:
            return

        def work():
            paths = self._copied_files()
            if paths:
                if "files" not in getattr(sender.link, "peer_features", ()):
                    self._old_peer("copied files not sent: update EdgeHop on the other "
                                   "computer to send files")
                else:
                    sig = files.signature(paths)
                    with self._lock:
                        if sig == self.last_files:
                            return          # already there, or just came from there
                        self.last_files = sig
                        self.last = None
                    if not files.Outgoing(sender, paths).run():
                        with self._lock:    # not delivered: try again next time across
                            if self.last_files == sig:
                                self.last_files = None
                    return
            msg = self.outgoing()
            if msg and sender.alive:
                sender.put(msg)
        threading.Thread(target=work, daemon=True, name="clipboard").start()

    def stamp(self):
        """Changes whenever anything is copied on this computer (None if unknown)."""
        get = getattr(self.b, "clipboard_stamp", None)
        try:
            return get() if get else None
        except Exception:
            return None

    def incoming_files(self, paths, stamp=None):
        """Received files go on the clipboard, ready to paste; not to be sent back. If
        something else was copied while they were on their way, that is left alone."""
        with self._lock:
            if stamp is not None and self.stamp() not in (None, stamp):
                log("the files are in the EdgeHop folder; the clipboard was left as it is "
                    "because something else was copied meanwhile")
                return
            self.last_files = files.signature(paths)
            self.last = None
            try:
                self.b.clipboard_set_files(paths)
            except Exception as e:
                log("received files could not be put on the clipboard:", e)

    def incoming(self, text):
        if self.enabled and isinstance(text, str):
            with self._lock:
                self.last = text
                self.last_files = None
                try:
                    self.b.clipboard_set(text)
                except Exception as e:
                    log("clipboard not set:", e)


def at_edge(x, y, dx, dy, bounds, side):
    left, top, right, bottom = bounds
    return {"left": x <= left and dx < 0, "right": x >= right - 1 and dx > 0,
            "top": y <= top and dy < 0, "bottom": y >= bottom - 1 and dy > 0}[side]


def fraction(x, y, bounds, side):
    """How far along the shared edge the cursor is, 0..1."""
    left, top, right, bottom = bounds
    v = (y - top) / max(1, bottom - top - 1) if side in ("left", "right") \
        else (x - left) / max(1, right - left - 1)
    return min(1.0, max(0.0, v))


def point_on_edge(frac, bounds, side, inset):
    left, top, right, bottom = bounds
    frac = min(1.0, max(0.0, frac))
    x = left + frac * (right - left - 1)
    y = top + frac * (bottom - top - 1)
    return {"left": (left + inset, y), "right": (right - 1 - inset, y),
            "top": (x, top + inset), "bottom": (x, bottom - 1 - inset)}[side]


def swap_needed(enabled, peer_os, my_os=None):
    """Cmd and Ctrl trade places only between a Mac and a PC, so shortcuts feel native on
    both. Two PCs or two Macs keep their keys as they are."""
    my_os = my_os or sys.platform
    return bool(enabled and peer_os and (peer_os == "darwin") != (my_os == "darwin"))


def _number(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v:
        raise ValueError("bad number")
    return v


def local_screens(backend, role):
    """This computer's screens, from the backend, or one screen covering all of them."""
    get = getattr(backend, "screens", None)
    items = None
    if get is not None:
        try:
            items = get()
        except Exception:
            items = None
    if not items:
        left, top, right, bottom = backend.bounds()
        items = [{"id": "all", "x": left, "y": top, "w": right - left, "h": bottom - top,
                  "primary": True, "name": "Screen"}]
    return layout.parse_screens(role, items)


class _Shared:
    """Screen layout handling both roles share."""

    def _init_desk(self, role, side, saved_layout, on_layout_change):
        self.desk = layout.Desk(role, side, saved_layout, on_layout_change)
        self._refresh_screens()

    def _refresh_screens(self):
        """Re-reads this computer's screens; tells the other computer if they changed."""
        changed = self.desk.set_local(local_screens(self.b, self.desk.role), computer_name())
        sender = self._current_sender()
        if changed and sender and sender.alive:
            self._announce(sender, layout_too=False)
        return changed

    def _watch_screens(self):
        while True:
            time.sleep(2.0)
            try:
                if self._refresh_screens():
                    log("screens changed:", ", ".join(
                        f"{s.w}x{s.h}" for s in self.desk.world.of(self.desk.role)))
            except Exception as e:
                log("could not read the screens:", e)

    def _start_watching(self):
        if not getattr(self, "_watching", False):
            self._watching = True
            threading.Thread(target=self._watch_screens, daemon=True, name="screens").start()

    def _announce(self, sender, layout_too=True):
        mine = self.desk.world.of(self.desk.role)
        sender.put({"t": "screens", "name": computer_name(),
                    "screens": [x.info() for x in mine if x.sid != "?"]})
        if layout_too and self.desk.rev:
            sender.put(dict(self.desk.layout(), t="layout"))

    def _desk_message(self, msg):
        """Handles 'screens' and 'layout' from the other computer. True if it was one."""
        if msg["t"] == "screens":
            self.desk.set_peer(layout.parse_screens(self.desk.peer_role, msg.get("screens")),
                               str(msg.get("name", ""))[:80])
            return True
        if msg["t"] == "layout":
            pos = msg.get("pos")
            if isinstance(pos, dict):
                self.desk.set_layout(pos, float(_number(msg.get("rev", 0))))
            return True
        return False

    def apply_layout(self, positions):
        """From the layout window: use, save and share new screen positions."""
        self.desk.set_layout(positions)
        sender = self._current_sender()
        if sender and sender.alive:
            sender.put(dict(self.desk.layout(), t="layout"))


# ---------------------------------------------------------------- main computer
class Main(_Shared):
    """The computer with the keyboard and mouse plugged in.

    The backend calls on_move/on_button/on_scroll/on_key from its input hook;
    a True return means "swallow this event locally".
    """

    def __init__(self, backend, side, code, port=PORT, clipboard=True, host="0.0.0.0",
                 files_folder=None, saved_layout=None, on_layout_change=None):
        self.b, self.side, self.code, self.port, self.host = backend, side, code, port, host
        self.clip = Clipboard(backend, clipboard, files_folder if clipboard else None)
        self.lock = threading.RLock()
        self.sender = None
        self.remote = False
        self.local_keys, self.local_buttons = set(), set()
        self.remote_keys, self.remote_buttons = set(), set()
        self._rejected = Quiet()
        self._handshakes = threading.BoundedSemaphore(4)
        self._init_desk("main", side, saved_layout, on_layout_change)

    def _current_sender(self):
        return self.sender

    peer_address = ""

    def stop(self):
        self.b.stop()          # run() then hands the pointer back and returns

    # --- switching
    def _go_remote(self, screen, wx, wy, x, y):
        """Hands the pointer to the other computer, on `screen` at desk point (wx, wy)."""
        frac = fraction(x, y, self.b.bounds(), self.side)    # for an older EdgeHop
        self.remote = True
        self.b.grab()
        self.sender.put({"t": "enter", "frac": frac, "screen": screen.sid,
                         "wx": wx, "wy": wy})
        self.clip.send_async(self.sender)
        log("-> other computer")

    def _go_local(self, point=None, notify=True):
        if not self.remote:
            return
        self.remote = False
        self.remote_keys.clear()
        self.remote_buttons.clear()
        if notify and self.sender:
            self.sender.put({"t": "release"})
        if point is None:
            point = point_on_edge(0.5, self.b.bounds(), self.side, 3)
        self.b.release(*point)
        log("<- this computer")

    def _arrival(self, msg):
        """Where the pointer comes back, from a 'leave' message."""
        world = self.desk.world
        target = world.find("main", msg["screen"]) if "screen" in msg else None
        if target is not None:
            return target.to_native(_number(msg["wx"]), _number(msg["wy"]))
        return point_on_edge(float(_number(msg["frac"])), self.b.bounds(), self.side, 3)

    def _buttons_held_here(self):
        """True if a button is really held. A release the hook never saw (lock screen,
        UAC prompt) would otherwise block switching for good."""
        if self.local_buttons:
            check = getattr(self.b, "any_button_down", None)
            if check is not None:
                try:
                    if not check():
                        self.local_buttons.clear()
                except Exception:
                    pass
        return bool(self.local_buttons)

    # --- input hook callbacks
    def on_move(self, x, y, dx, dy):
        """(x, y) is where the pointer is going (Windows: may be past a screen edge;
        Mac: already there, held at the edge), (dx, dy) how far the mouse moved."""
        with self.lock:
            if self.remote:
                if dx or dy:
                    self.sender.put({"t": "move", "dx": dx, "dy": dy})
                return True
            if not (self.sender and self.sender.alive) or not (dx or dy):
                return False            # nothing to cross to: the computer's own layout
            world = self.desk.world
            cur = (world.native_screen("main", x - dx, y - dy)
                   or world.native_screen("main", x, y) or world.nearest_native("main", x, y))
            inside = cur.native_contains(x, y)
            pushing = inside and ((dx > 0 and x >= cur.x + cur.w - 1) or (dx < 0 and x <= cur.x)
                                  or (dy > 0 and y >= cur.y + cur.h - 1) or (dy < 0 and y <= cur.y))
            if inside and not pushing:
                return False            # moving within a screen: the fast, common case
            ix, iy = (x + dx, y + dy) if pushing else (x, y)
            sx, sy = cur.clamp_native(ix, iy)
            wx, wy = cur.to_world(sx, sy)
            target, tx, ty = world.step(cur, wx, wy, ix - sx, iy - sy)
            natively = world.native_screen("main", x, y)
            if target.computer == "other" and self._buttons_held_here():
                # No crossing mid-drag; a window may still be dragged to this computer's
                # own next screen, as its own settings allow.
                return False
            if target is cur:           # an edge with nothing beside it on the desk
                if (natively is not None and natively is not cur
                        and cur.key not in world.island_keys
                        and natively.key not in world.island_keys):
                    self.b.release(sx, sy)      # this computer would cross; the desk says no
                    return True
                return False            # (a screen the desk cannot reach is never a trap)
            if target.computer == "main":
                if natively is target:
                    return False        # the computer's own layout agrees
                self.b.release(*target.to_native(tx, ty))
                return True
            self._go_remote(target, tx, ty, x, y)
            return True

    def on_button(self, button, down):
        with self.lock:
            if self.remote and not (not down and button in self.local_buttons):
                if down:
                    self.local_buttons.discard(button)    # a new press ends any old one
                    self.remote_buttons.add(button)
                else:
                    self.remote_buttons.discard(button)
                self.sender.put({"t": "button", "b": button, "down": down})
                return True
            (self.local_buttons.add if down else self.local_buttons.discard)(button)
            return False

    def on_scroll(self, dx, dy):
        with self.lock:
            if self.remote:
                self.sender.put({"t": "scroll", "dx": dx, "dy": dy})
            return self.remote

    def on_key(self, key, down):
        with self.lock:
            if down and self._hotkey(key):
                return True
            # A key pressed here before switching stays here until released, including the
            # repeats Windows sends while it is held (Ctrl held while crossing, say).
            if self.remote and key not in self.local_keys:
                (self.remote_keys.add if down else self.remote_keys.discard)(key)
                self.sender.put({"t": "key", "k": key, "down": down})
                return True
            (self.local_keys.add if down else self.local_keys.discard)(key)
            return False

    open_layout = None      # set by the program: opens the screen layout window

    def toggle(self):
        """Moves the keyboard and mouse to the other computer, or back."""
        with self.lock:
            if self.remote:
                self._go_local()
            elif self.sender and self.sender.alive:
                left, top, right, bottom = self.b.bounds()
                target = self.desk.world.primary("other")
                self._go_remote(target, target.wx + target.w // 2, target.wy + target.h // 2,
                                (left + right) / 2, (top + bottom) / 2)
            else:
                log("the other computer is not connected yet")

    def _hotkey(self, key):
        """Ctrl+Alt+Shift+S switches, Ctrl+Alt+Shift+Q quits, Ctrl+Alt+Shift+L opens the
        screen layout window."""
        if key not in ("s", "q", "l"):
            return False
        held = {k.split("_")[0] for k in self.local_keys | self.remote_keys}
        if not {"ctrl", "alt", "shift"} <= held:
            return False
        if key == "l":                  # opens on the computer the pointer is on
            if self.remote and "layout_window" in getattr(self.sender.link, "peer_features", ()):
                self.sender.put({"t": "open_layout"})
            else:
                self._go_local()
                if self.open_layout:
                    threading.Thread(target=self.open_layout, daemon=True).start()
        elif key == "q":
            self._go_local()
            log("quit hotkey pressed")
            self.b.stop()
        else:
            self.toggle()
        return True

    # --- network
    def _accept(self, listener):
        while True:
            try:
                conn, addr = listener.accept()
            except OSError as e:
                log("network error:", e)
                time.sleep(1)
                continue
            threading.Thread(target=self._connection, args=(conn, addr),
                             daemon=True, name="connection").start()

    def _connection(self, conn, addr):
        if not self._handshakes.acquire(blocking=False):
            self._rejected(f"refused {addr[0]}: too many connections at once")
            conn.close()
            return
        try:
            link = Link(conn, self.code, is_main=True)
        except Exception as e:
            self._rejected(f"rejected {addr[0]}: {e}")
            conn.close()
            return
        finally:
            self._handshakes.release()
        self._rejected.reset()
        sender = Sender(link)
        with self.lock:
            self.peer_address = addr[0]
            old, self.sender = self.sender, sender
            if old:             # the other computer came back before its old link timed out
                self._go_local(notify=False)
                old.stop()
        self._announce(sender)
        log(f"connected: {addr[0]}. Move the mouse onto the other computer's screen.")
        incoming = files.Incoming(self.clip.files_folder, self.clip) \
            if self.clip.files_folder else None
        try:
            while True:
                msg = link.recv()
                if msg["t"] in FILE_MESSAGES:
                    if incoming:
                        incoming.safe_handle(msg)
                    continue
                if self._desk_message(msg):
                    continue
                if msg["t"] == "leave":
                    with self.lock:
                        if self.sender is sender:
                            self._go_local(self._arrival(msg))
                elif msg["t"] == "clip":
                    self.clip.incoming(msg.get("text"))
        except Exception as e:
            if sender.alive:
                log("disconnected:", e)
        finally:
            if incoming:
                incoming.close()
            sender.stop()
            with self.lock:
                if self.sender is sender:
                    self._go_local(notify=False)
                    self.sender = None

    def _answer_finds(self, udp):
        """Answers the other computer's "where are you?", so its saved address can go stale."""
        want = FIND + find_tag(self.code)
        while True:
            try:
                data, addr = udp.recvfrom(128)
                if len(data) == len(want) + 16 and hmac.compare_digest(data[:len(want)], want):
                    udp.sendto(HERE + find_proof(self.code, data[len(want):]), addr)
            except OSError:         # Windows reports an earlier unreachable reply here
                time.sleep(0.05)

    def start(self):
        s = socket.socket()
        if os.name != "nt":
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind((self.host, self.port))
        except OSError as e:
            s.close()
            raise SystemExit(f"Port {self.port} is in use. Is EdgeHop already running? ({e})")
        s.listen(4)
        self.port = s.getsockname()[1]
        threading.Thread(target=self._accept, args=(s,), daemon=True, name="accept").start()
        self._start_watching()
        udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            udp.bind((self.host, self.port))
            threading.Thread(target=self._answer_finds, args=(udp,), daemon=True,
                             name="find").start()
        except OSError as e:
            udp.close()
            log("automatic finding is off:", e)

    def run(self):
        self.start()
        try:
            self.b.capture(self)        # blocks running the OS event loop
        finally:
            with self.lock:
                self._go_local()


# ---------------------------------------------------------------- other computer
class Other(_Shared):
    """The computer being controlled. `side` is where IT sits, seen from main."""

    RESYNC_AFTER = 0.3      # seconds without movement before re-reading the real cursor
    open_layout = None      # set by the program: opens the screen layout window

    def __init__(self, backend, side, code, host, port=PORT, clipboard=True, speed=1.0,
                 swap_cmd_ctrl=True, on_host_change=None, find_targets=None,
                 files_folder=None, saved_layout=None, on_layout_change=None):
        self.b, self.code, self.host, self.port, self.speed = backend, code, host, port, speed
        self.back = OPPOSITE[side]       # edge that leads back to main
        self.clip = Clipboard(backend, clipboard, files_folder if clipboard else None)
        self.incoming = None
        self.keys, self.buttons = set(), set()
        self.active = False
        self.cur_key, self.wx, self.wy = None, 0.0, 0.0     # where the pointer is on the desk
        self.native = (0, 0)
        self._sender = None
        self._last_move = 0.0
        self._linked = False
        self.swap_cmd_ctrl = swap_cmd_ctrl
        self._swap = False
        self.on_host_change = on_host_change
        self._saved_host = host
        self.find_targets = find_targets
        self._status = Quiet()
        self._stopping = threading.Event()
        self._init_desk("other", side, saved_layout, on_layout_change)

    def _current_sender(self):
        return self._sender

    @property
    def peer_address(self):
        return self.host or ""

    def stop(self):
        self._stopping.set()
        if self._sender:
            self._sender.stop()     # wakes the reader; the session releases held keys

    def release_all(self):
        for k in list(self.keys):
            self.b.key(k, False)
        for btn in list(self.buttons):
            self.b.button(btn, False)
        self.keys.clear()
        self.buttons.clear()
        self.active = False

    def _resync(self):
        """Start from where the cursor really is: a local mouse, touchpad or program may
        have moved it since we last did."""
        get = getattr(self.b, "cursor_pos", None)
        if get is None:
            return
        try:
            x, y = get()
        except Exception:
            return
        world = self.desk.world
        scr = world.native_screen("other", x, y) or world.nearest_native("other", x, y)
        self._set_from_native(world, scr, x, y)

    def _set_from_native(self, world, scr, x, y):
        self.cur_key = scr.key
        self.native = scr.clamp_native(x, y)
        self.wx, self.wy = scr.to_world(*self.native)
        self._version = self.desk.version

    def _place(self, scr, wx, wy):
        self.cur_key = scr.key
        self.wx, self.wy = scr.clamp_world(wx, wy)
        self.native = scr.to_native(self.wx, self.wy)
        self._version = self.desk.version
        self.b.move_to(*self.native)

    def _current(self, world):
        """The screen under the pointer in the current layout, its desk point updated if the
        layout changed (saved in a layout window, or a screen plugged in or out)."""
        cur = world.by_key.get(self.cur_key)
        if cur is None:
            self._resync()
            cur = world.by_key.get(self.cur_key)
        if cur is None:                 # screens gone and no cursor to read (lock screen)
            cur = world.primary("other")
            self._set_from_native(world, cur, cur.x + cur.w // 2, cur.y + cur.h // 2)
        elif getattr(self, "_version", None) != self.desk.version:
            self._set_from_native(world, cur, *self.native)
        return cur

    def handle(self, msg, sender):
        t = msg["t"]
        if t == "enter":
            self.active = True
            world = self.desk.world
            scr = world.find("other", msg["screen"]) if "screen" in msg else None
            if scr is not None:
                self._place(scr, _number(msg["wx"]), _number(msg["wy"]))
            else:                       # an older EdgeHop on the main computer
                x, y = point_on_edge(float(_number(msg["frac"])), self.b.bounds(), self.back, 3)
                scr = world.native_screen("other", x, y) or world.nearest_native("other", x, y)
                self._place(scr, *scr.to_world(x, y))
            self._last_move = time.monotonic()
        elif t == "release":            # main took control back with the hotkey
            was_active = self.active
            self.release_all()
            if was_active:
                self.clip.send_async(sender)
        elif t == "clip":
            self.clip.incoming(msg.get("text"))
        elif self._desk_message(msg):
            pass
        elif t in FILE_MESSAGES:
            if self.incoming:
                self.incoming.safe_handle(msg)
        elif t == "open_layout":        # the hotkey, pressed while the pointer is here
            if self.open_layout:
                threading.Thread(target=self.open_layout, daemon=True).start()
        elif not self.active:
            return                      # input still in flight after leaving
        elif t == "move":
            now = time.monotonic()
            if now - self._last_move > self.RESYNC_AFTER:
                self._resync()
            self._last_move = now
            dx, dy = _number(msg["dx"]) * self.speed, _number(msg["dy"]) * self.speed
            world = self.desk.world
            cur = self._current(world)
            target, nx, ny = world.step(cur, self.wx, self.wy, dx, dy)
            if target.computer == "main" and self.buttons:
                target, (nx, ny) = cur, cur.clamp_world(nx, ny)      # no leaving mid-drag
            if target.computer == "main":
                ex, ey = cur.to_native(*cur.clamp_world(nx, ny))
                frac = fraction(ex, ey, self.b.bounds(), self.back)    # for an older EdgeHop
                self.release_all()
                sender.put({"t": "leave", "frac": frac, "screen": target.sid,
                            "wx": nx, "wy": ny})
                self.clip.send_async(sender)
            else:
                self._place(target, nx, ny)
        elif t == "button":
            name, down = msg["b"], bool(msg["down"])
            if down and time.monotonic() - self._last_move > self.RESYNC_AFTER:
                self._resync()
            (self.buttons.add if down else self.buttons.discard)(name)
            self.b.button(name, down)
        elif t == "scroll":
            self.b.scroll(_number(msg["dx"]), _number(msg["dy"]))
        elif t == "key":
            name, down = msg["k"], bool(msg["down"])
            if self._swap:              # Cmd+C on a Mac keyboard becomes Ctrl+C on Windows
                name = SWAP.get(name, name)
            (self.keys.add if down else self.keys.discard)(name)
            self.b.key(name, down)

    def find_main(self, wait=1.5):
        """Asks the local network where the main computer is. Returns its address or None."""
        targets = self.find_targets
        if targets is None:
            targets = ["255.255.255.255"] + [ip.rsplit(".", 1)[0] + ".255"
                                             for ip in local_addresses()]
        challenge = os.urandom(16)
        ask = FIND + find_tag(self.code) + challenge
        want = HERE + find_proof(self.code, challenge)
        u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            u.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            u.settimeout(0.25)
            end = time.monotonic() + wait
            next_ask = 0.0
            while time.monotonic() < end:
                if time.monotonic() >= next_ask:
                    for target in targets:
                        try:
                            u.sendto(ask, (target, self.port))
                        except OSError:
                            pass
                    next_ask = time.monotonic() + 0.5
                try:
                    data, addr = u.recvfrom(128)
                except OSError:
                    continue
                if hmac.compare_digest(data, want):
                    return addr[0]
        finally:
            u.close()
        return None

    def session(self):
        sock = socket.create_connection((self.host, self.port), timeout=TIMEOUT)
        try:
            link = Link(sock, self.code, is_main=False)
        except BaseException:
            sock.close()
            raise
        self._linked = True
        if self.host != self._saved_host and self.on_host_change:
            try:                        # only an address that really paired is kept
                self.on_host_change(self.host)
                self._saved_host = self.host
            except Exception as e:
                log("could not save the new address:", e)
        self._swap = swap_needed(self.swap_cmd_ctrl, link.peer_os)
        self._status.reset()
        log("connected to", self.host)
        sender = Sender(link)
        self._sender = sender
        self._refresh_screens()
        self._announce(sender)
        self._start_watching()
        self.incoming = files.Incoming(self.clip.files_folder, self.clip) \
            if self.clip.files_folder else None
        try:
            while True:
                self.handle(link.recv(), sender)
        finally:
            if self.incoming:
                self.incoming.close()
            sender.stop()
            self.release_all()

    def _try_find(self):
        found = self.find_main()
        if found and found != self.host:
            log(f"found the main computer at {found}")
            self.host = found
            return True
        return False

    def run(self):
        if not self.host:
            log("looking for the main computer on the network...")
        while not self._stopping.is_set():
            self._linked = False
            try:
                if self.host:
                    self.session()
            except Exception as e:
                if self._stopping.is_set():
                    break
                why = str(e) or type(e).__name__
                if self._linked:
                    log(f"disconnected ({why}); reconnecting...")
                else:
                    self._status(f"not connected ({why}); retrying...")
            if not self._linked and self._try_find():
                continue
            self._stopping.wait(RETRY_EVERY)
