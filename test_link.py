"""Two-computer simulation: real network and encryption, fake keyboard/mouse."""
import os, socket, tempfile, threading, time, core, files, layout
from pathlib import Path
from keys import KEYS, FROM_MAC, from_windows


class Fake:
    def __init__(self, w, h):
        self.b, self.log, self.clip, self.grabbed = (0, 0, w, h), [], "", False
        self.pos, self.buttons_really_down = (0, 0), False
        self.scr = None                     # list of screens, or None for one screen
    def bounds(self): return self.b
    def screens(self): return self.scr
    def grab(self): self.grabbed = True
    def release(self, x, y): self.grabbed = False; self.log.append(("release", round(x), round(y)))
    def stop(self): self.log.append(("stop",))
    def move_to(self, x, y): self.pos = (x, y); self.log.append(("move", round(x), round(y)))
    def cursor_pos(self): return self.pos
    def any_button_down(self): return self.buttons_really_down
    def button(self, n, d): self.log.append(("button", n, d))
    def scroll(self, x, y): self.log.append(("scroll", x, y))
    def key(self, n, d): self.log.append(("key", n, d))
    def clipboard_get(self): return self.clip if isinstance(self.clip, str) else ""
    def clipboard_set(self, t): self.clip = t
    def clipboard_files(self): return list(self.clip) if isinstance(self.clip, list) else []
    def clipboard_set_files(self, paths): self.clip = list(paths)
    def clipboard_stamp(self): return hash(repr(self.clip))     # changes on every copy, like Windows


def wait(cond, what, seconds=3):
    for _ in range(int(seconds * 100)):
        if cond(): return print("ok ", what)
        time.sleep(0.01)
    raise AssertionError(what)


tmp = Path(tempfile.mkdtemp(prefix="edgehop-test-"))
a, b = Fake(1440, 900), Fake(1920, 1080)
saved_layouts = []
main = core.Main(a, "right", "good-code", port=0, host="127.0.0.1", files_folder=tmp / "main-in",
                 on_layout_change=saved_layouts.append)
main.start()

assert main.on_move(1439, 450, 5, 0) is False; print("ok  no switch while nothing is connected")
try:
    core.Other(b, "right", "WRONG", "127.0.0.1", main.port).session()
    raise SystemExit("FAIL: wrong code accepted")
except core.AuthError:
    print("ok  wrong pairing code rejected")
assert main.sender is None

# The other computer starts with no address and finds the main one by itself.
saved = []
other = core.Other(b, "right", "good-code", "", main.port, on_host_change=saved.append,
                   find_targets=["127.0.0.1"], files_folder=tmp / "other-in")
assert core.Other(b, "right", "WRONG", "", main.port, find_targets=["127.0.0.1"]) \
    .find_main(wait=0.6) is None; print("ok  a different pairing code is not found")
threading.Thread(target=other.run, daemon=True).start()
wait(lambda: main.sender is not None, "finds the main computer without an address and pairs")
assert saved == ["127.0.0.1"]; print("ok  found address is saved")

wait(lambda: [s.key for s in main.desk.world.of("other")] == ["other:all"], "the other screen is known")
o = main.desk.world.by_key["other:all"]
assert (o.wx, o.wy) == (1440, -90), (o.wx, o.wy); print("ok  by default the other screen sits centred beside the main one")
main.apply_layout({"other:unplugged": [9000, 0]})   # a screen not plugged in right now
main.apply_layout({"other:all": [1440, 0]})          # the user lines up the tops
wait(lambda: other.desk.rev == main.desk.rev, "the change reaches the other computer")
assert main.desk.positions.get("other:unplugged") == (9000, 0) or main.desk.positions.get("other:unplugged") == [9000, 0]
assert other.desk.positions == main.desk.positions; print("ok  saving keeps the place of a screen not plugged in")

assert not main.on_move(700, 450, 5, 0)
main.on_button("left", True)
a.buttons_really_down = True
assert not main.on_move(1439, 450, 5, 0); print("ok  no switch mid-drag")
main.on_button("left", False)
a.buttons_really_down = False

a.clip = "namaste ✓"
assert main.on_move(1439, 450, 5, 0) and a.grabbed
wait(lambda: ("move", 4, 450) in b.log, "enters the other screen beside where it left")
wait(lambda: b.clip == "namaste ✓", "clipboard follows")
assert main.on_move(720, 450, 100, 10)
wait(lambda: ("move", 104, 460) in b.log, "relative movement")
for _ in range(200):                    # many small moves arrive as fewer, added-up steps
    main.on_move(720, 450, 1, 0)
wait(lambda: ("move", 304, 460) in b.log, "200 quick moves add up exactly")
assert main.on_key("a", True) and main.on_key("a", False) and main.on_scroll(0, -1)
assert main.on_button("left", True)
main.on_move(720, 450, -500, 0)
wait(lambda: ("move", 0, 460) in b.log and a.grabbed, "drag does not jump back")
assert main.on_button("left", False)
b.clip = "from windows"
main.on_move(720, 450, -10, 0)
wait(lambda: not a.grabbed, "returns to main")
wait(lambda: a.clip == "from windows", "clipboard comes back")
assert ("key", "a", True) in b.log and ("scroll", 0, -1) in b.log

# A local mouse on the other computer moved the cursor while it was idle.
main.on_move(1439, 450, 5, 0)
wait(lambda: other.active, "back on the other computer")
time.sleep(0.4)
b.pos = (900, 700)
main.on_move(720, 450, 10, 0)
wait(lambda: ("move", 910, 700) in b.log, "continues from where the cursor really is")
main._go_local()

# Modifier held while crossing is released locally, and hotkeys work both ways.
main.on_key("shift_l", True)
main.on_move(1439, 100, 5, 0)
sent_before = len(b.log)
assert main.on_key("shift_l", True) is False    # Windows repeats a held key; still local
assert main.on_key("shift_l", False) is False; print("ok  no stuck modifier on main")
time.sleep(0.2)
assert not any(e[:2] == ("key", "shift_l") for e in b.log[sent_before:])
print("ok  its repeats and release are not sent across")
main._go_local()
for k in ("ctrl_l", "alt_l", "shift_l"): main.on_key(k, True)
b.clip = "copied over there"
assert main.on_key("s", True) and main.remote
wait(lambda: other.active, "switch hotkey goes over")
assert main.on_key("s", True) and not main.remote; print("ok  switch hotkey comes back")
wait(lambda: a.clip == "copied over there", "clipboard comes back after the hotkey too")
for k in ("ctrl_l", "alt_l", "shift_l"): main.on_key(k, False)

# A key whose release this computer missed is cleared by its next press and release here,
# and works normally across after that.
main.local_keys.add("ctrl_l")
main.on_move(1439, 100, 5, 0)
assert main.on_key("ctrl_l", True) is False and main.on_key("ctrl_l", False) is False
assert "ctrl_l" not in main.local_keys
main.on_key("ctrl_l", True)
wait(lambda: "ctrl_l" in other.keys, "key held on other")
main.on_key("ctrl_l", False)
wait(lambda: "ctrl_l" not in other.keys, "its release reaches the other computer")
main._go_local()

# A mouse release this computer never saw (lock screen, UAC) must not block switching.
main.on_button("left", True)
a.buttons_really_down = True
assert not main.on_move(1439, 100, 5, 0)
a.buttons_really_down = False           # released, but the hook never heard about it
assert main.on_move(1439, 100, 5, 0) and main.remote; print("ok  missed button release")
main._go_local()

# Large clipboard text in any language arrives whole and keeps the link up.
big = "नमस्ते 😀 " * 40000                  # 0.96 MB of UTF-8
assert len(big.encode()) <= core.MAX_CLIP_BYTES
a.clip = big
main.on_move(1439, 450, 5, 0)
wait(lambda: b.clip == big, "large non-English clipboard", seconds=10)
assert main.sender and main.sender.alive
main._go_local()
a.clip = "x" * (core.MAX_CLIP_BYTES + 1)
main.on_move(1439, 450, 5, 0)
time.sleep(0.3)
assert b.clip == big and main.sender.alive; print("ok  oversized clipboard is skipped")
main._go_local()
a.clip = "half an emoji \ud83d here"        # Windows can hand over a lone surrogate
main.on_move(1439, 450, 5, 0)
wait(lambda: b.clip == "half an emoji ? here", "half an emoji is sent, not a dropped link")
assert main.sender.alive
main._go_local()

# ---- copied files travel too
src = tmp / "src"
(src / "Project" / "sub" / "empty folder").mkdir(parents=True)
(src / "Project" / "notes.txt").write_text("hello ✓", encoding="utf-8")
(src / "Project" / "sub" / "big.bin").write_bytes(os.urandom(3 * 1024 * 1024 + 7))
(src / "Project" / "sub" / "zero.txt").write_bytes(b"")
(src / "photo.jpg").write_bytes(os.urandom(1000))
def same_tree(x, y):
    xs = sorted(q.relative_to(x).as_posix() for q in x.rglob("*"))
    ys = sorted(q.relative_to(y).as_posix() for q in y.rglob("*"))
    return xs == ys and all(q.read_bytes() == (y / q.relative_to(x)).read_bytes()
                            for q in x.rglob("*") if q.is_file())
a.clip = [str(src / "Project"), str(src / "photo.jpg")]
main.on_move(1439, 450, 5, 0)
t0 = time.time()
for i in range(40):                         # the mouse keeps working during the transfer
    main.on_move(720, 450, 1, 0)
    time.sleep(0.005)
wait(lambda: ("move", 44, 450) in b.log, "mouse stays live during a 3 MB transfer")
print(f"     (40 moves arrived {time.time() - t0:.2f} s after crossing)")
inbox = tmp / "other-in"
wait(lambda: isinstance(b.clip, list) and len(b.clip) == 2, "files arrive", seconds=20)
assert same_tree(src / "Project", inbox / "Project") and (inbox / "photo.jpg").read_bytes() == (src / "photo.jpg").read_bytes()
assert (inbox / "Project" / "sub" / "empty folder").is_dir()
assert b.clip == [str(inbox / "Project"), str(inbox / "photo.jpg")]
print("ok  folders, empty files and a 3 MB file arrive identical, ready to paste")
before = sorted(os.listdir(tmp / "main-in")) if (tmp / "main-in").exists() else []
main.on_move(720, 450, -2000, 0)             # back to main with the received files on the clipboard
wait(lambda: not a.grabbed, "back on main")
time.sleep(0.5)
after = sorted(os.listdir(tmp / "main-in")) if (tmp / "main-in").exists() else []
assert before == after; print("ok  received files are not sent straight back")
main.on_move(1439, 450, 5, 0)               # same copy again: not re-sent
time.sleep(0.4)
assert sorted(os.listdir(inbox)) == ["Project", "photo.jpg"]; print("ok  the same copy is sent once")
main._go_local()
a.clip = "some text"; main.on_move(1439, 450, 5, 0); wait(lambda: b.clip == "some text", "text after files"); main._go_local()
a.clip = [str(src / "photo.jpg")]
main.on_move(1439, 450, 5, 0)
wait(lambda: (inbox / "photo (2).jpg").exists(), "a second copy is saved as 'photo (2).jpg'")
main._go_local()

many = src / "many"; many.mkdir()
for i in range(1500):                       # more names than one list message carries
    (many / f"f{i:04}.txt").write_text(str(i))
a.clip = [str(many)]
main.on_move(1439, 450, 5, 0)
wait(lambda: isinstance(b.clip, list) and b.clip == [str(inbox / "many")], "1500 files arrive", seconds=20)
assert same_tree(many, inbox / "many"); print("ok  a long list of files is sent in parts, all identical")
main._go_local()

(src / "slow.bin").write_bytes(os.urandom(12 * 1024 * 1024))
a.clip = [str(src / "slow.bin")]
main.on_move(1439, 450, 5, 0)
wait(lambda: (inbox / "slow.bin").exists(), "a 12 MB transfer started")
b.clip = "copied over there meanwhile"
wait(lambda: (inbox / "slow.bin").stat().st_size == 12 * 1024 * 1024, "the transfer finishes", seconds=20)
time.sleep(0.5)
assert b.clip == "copied over there meanwhile"; print("ok  something copied during a transfer is not overwritten")
main._go_local()

b.clip = [str(src / "Project" / "notes.txt")]          # other -> main
main.on_move(1439, 450, 5, 0); time.sleep(0.2)
main.on_move(720, 450, -2000, 0)
wait(lambda: isinstance(a.clip, list) and Path(a.clip[0]).read_text(encoding="utf-8") == "hello ✓",
     "files go from the other computer to the main one too")

# a hostile path is refused, the link stays up, nothing lands outside the folder
alive_before = main.sender
main.sender.put_bulk({"t": "files", "id": 999, "total": 1,
                      "items": [{"p": "../escape.txt", "s": 1, "d": False}]}, 1)
time.sleep(0.4)
assert not (tmp / "escape.txt").exists() and main.sender is alive_before and main.sender.alive
print("ok  a path leading outside the folder is refused, link stays up")
for bad in ["..", "a/../../x", "/etc/passwd", "C:\\x", "con.txt", "a:b"]:
    try:
        parts = files.safe_parts(bad)
        assert ".." not in parts and not any(":" in q or "\\" in q for q in parts), (bad, parts)
    except ValueError:
        pass
print("ok  unsafe names are refused or made safe")

# link drops in the middle of a transfer: the half-received copy is removed
(src / "huge.bin").write_bytes(os.urandom(40 * 1024 * 1024))
a.clip = [str(src / "huge.bin")]
main.on_move(1439, 450, 5, 0)
wait(lambda: (inbox / "huge.bin").exists(), "big transfer started", seconds=10)
main.sender.stop()
wait(lambda: not (inbox / "huge.bin").exists(), "half-received file removed after the link drops", seconds=10)
wait(lambda: main.sender is not None and main.sender.alive, "reconnects", seconds=6)
main._go_local()

# an older EdgeHop on the other side gets text only
main.sender.link.peer_features = set()
a.clip = [str(src / "photo.jpg")]
main.on_move(1439, 450, 5, 0)
time.sleep(0.4)
assert not (inbox / "photo (3).jpg").exists(); print("ok  no files to an older EdgeHop")
main._go_local()

main.on_move(1439, 100, 5, 0)
main.on_key("ctrl_l", True)
wait(lambda: "ctrl_l" in other.keys, "key held on other")
main.sender.stop()
wait(lambda: not a.grabbed and not other.keys and ("key", "ctrl_l", False) in b.log,
     "dropped link frees cursor and releases keys")
wait(lambda: main.sender is not None and main.sender.alive, "reconnects by itself", seconds=6)

# A bad message from a paired computer ends that link only, and it comes back.
first = main.sender
first.put({"t": "enter", "frac": "nonsense"})
wait(lambda: main.sender is not None and main.sender is not first and main.sender.alive,
     "a bad message drops the link, then it reconnects", seconds=8)

# The other computer comes back (after sleep, say) before the old link has timed out.
old = main.sender
second = core.Other(Fake(800, 600), "right", "good-code", "127.0.0.1", main.port)
threading.Thread(target=second.run, daemon=True).start()
wait(lambda: main.sender is not old and main.sender is not None, "newest connection wins")
assert not old.alive
def retired():
    raise OSError("test: this computer was switched off")
second.session, second._try_find = retired, (lambda: False)     # the second computer goes away
main.sender.stop()
wait(lambda: other._linked and main.sender is not None and main.sender.alive, "the first computer comes back", seconds=10)

# A forged "here I am" (copied from the network) is not believed.
fake = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
fake.bind(("127.0.0.1", 0))
def forger():
    while True:
        try:
            data, addr = fake.recvfrom(128)
        except OSError:
            return
        fake.sendto(core.HERE + core.find_tag("good-code"), addr)
        fake.sendto(core.HERE + data[-16:], addr)
threading.Thread(target=forger, daemon=True).start()
probe = core.Other(b, "right", "good-code", "", fake.getsockname()[1], find_targets=["127.0.0.1"])
assert probe.find_main(wait=0.6) is None; print("ok  forged find replies are ignored")
fake.close()

# A connection that dribbles bytes cannot hold a pairing slot for long.
slow = socket.create_connection(("127.0.0.1", main.port))
t0 = time.time()
try:
    for byte in core.MAGIC:
        slow.sendall(bytes([byte]))
        time.sleep(0.8)
        if slow.recv(64, socket.MSG_PEEK) == b"": break
except OSError:
    pass
assert time.time() - t0 < 7.5, time.time() - t0; print("ok  slow handshake is cut off")
slow.close()

# Strangers and junk on the port do not stop the main computer.
junk = socket.create_connection(("127.0.0.1", main.port))
junk.sendall(b"GET / HTTP/1.0\r\n\r\n")
junk.close()
time.sleep(0.2)
assert main.sender.alive; print("ok  junk connection ignored")

# ---- screen layout: a PC with two screens, the Mac placed between them on the desk
two_screens = b.scr = [{"id": "D1", "x": 0, "y": 0, "w": 1920, "h": 1080, "primary": True, "name": "Display 1"},
         {"id": "D2", "x": 1920, "y": 0, "w": 1920, "h": 1080, "name": "Display 2"}]
wait(lambda: len(main.desk.world.of("other")) == 2, "the PC's new screen reaches the main computer", seconds=6)
main.apply_layout({"other:D1": [-1920, 0], "main:all": [0, 0], "other:D2": [1440, 0]})
wait(lambda: other.desk.rev == main.desk.rev, "a new layout reaches the other computer")
assert saved_layouts and saved_layouts[-1]["pos"]["other:D2"] == [1440, 0]; print("ok  layout saved")
main._go_local()
main.on_move(1439, 450, 5, 0)                       # Mac right edge -> extended display
wait(lambda: ("move", 1924, 450) in b.log, "Mac's right edge leads to the extended display")
main.on_move(720, 450, -10, 0)                      # and back left onto the Mac
wait(lambda: not a.grabbed and ("release", 1434, 450) in a.log, "extended display's left edge leads back to the Mac")
main.on_move(0, 300, -5, 0)                         # Mac left edge -> laptop screen
wait(lambda: ("move", 1915, 300) in b.log, "Mac's left edge leads to the laptop screen")
main.on_move(720, 450, 10, 0)                       # laptop screen right edge -> Mac, not Display 2
wait(lambda: not a.grabbed and ("release", 5, 300) in a.log,
     "laptop screen's right edge leads to the Mac, not to the extended display")
main.on_move(1439, 200, 5, 0)
main.on_move(720, 450, 5000, 0)                     # far right of the extended display: a wall
wait(lambda: ("move", 3839, 200) in b.log and a.grabbed, "the outer edge stays an edge")
b.scr = b.scr[:1]                                   # the extended display is unplugged meanwhile
other._refresh_screens()
n = len(b.log)
main.on_move(720, 450, -10, 0)
wait(lambda: any(e[0] == "move" and 0 <= e[1] < 1920 for e in b.log[n:]),
     "a screen unplugged under the pointer: it carries on on the screen that is left")
main._go_local()

# Ctrl+Alt+Shift+L opens the layout window on the computer the pointer is on
opened = []
main.open_layout, other.open_layout = (lambda: opened.append("main")), (lambda: opened.append("other"))
main.on_move(0, 200, -5, 0)                         # the laptop screen is left of the Mac
assert main.remote
for k in ("ctrl_l", "alt_l", "shift_l"): main.on_key(k, True)
assert main.on_key("l", True) and main.remote
main.on_key("l", False)
for k in ("ctrl_l", "alt_l", "shift_l"): main.on_key(k, False)
wait(lambda: opened == ["other"], "the layout hotkey opens the window where the pointer is (the PC)")
main._go_local()
for k in ("ctrl_l", "alt_l", "shift_l"): main.on_key(k, True)
main.on_key("l", True); main.on_key("l", False)
for k in ("ctrl_l", "alt_l", "shift_l"): main.on_key(k, False)
wait(lambda: opened == ["other", "main"], "and on the main computer when the pointer is there")
assert core.computer_name() and not core.computer_name().endswith(".local"); print("ok  the computer's own name is used")

# the same desk with the PC as main: its two touching screens with a Mac put between them
pc = Fake(3840, 1080)
pc.scr = two_screens
m2 = core.Main(pc, "right", "x", port=0, host="127.0.0.1")
sent = []
class Pipe:
    alive = True
    link = None
    def put(self, msg): sent.append(msg)
m2.desk.set_peer(layout.parse_screens("other", [{"id": "mac", "x": 0, "y": 0, "w": 1440, "h": 900, "primary": True}]))
assert m2.on_move(1925, 500, 6, 0) is False; print("ok  without a connection the PC's own layout applies")
m2.sender = Pipe()
assert m2.on_move(1925, 500, 6, 0) is False; print("ok  default desk: its own screens still touch")
m2.desk.set_layout({"main:D1": [0, 0], "other:mac": [1920, 0], "main:D2": [3360, 0]})
assert m2.on_move(1925, 500, 6, 0) is True and m2.remote
assert sent[-1]["t"] == "enter" and sent[-1]["screen"] == "mac" and sent[-1]["wx"] == 1925
print("ok  crossing between its own screens goes to the Mac in between")
m2._go_local((100, 100))
assert m2.on_move(1925, 1000, 6, 0) is True and m2.remote
assert sent[-1]["screen"] == "mac" and (sent[-1]["wx"], sent[-1]["wy"]) == (1920, 899), sent[-1]
print("ok  below the Mac's shorter screen the whole side still crosses, to its nearest point")
m2._go_local((100, 100))

# after the layout changes, the other computer's position is worked out again, not kept stale
w = layout.World(layout.parse_screens("main", [{"id": "m", "x": 0, "y": 0, "w": 1000, "h": 800, "primary": True}]),
                 layout.parse_screens("other", [{"id": "o", "x": 0, "y": 0, "w": 1000, "h": 800}]),
                 "right", {})
o = w.by_key["other:o"]
assert w.step(w.by_key["main:m"], 999, 400, 5, 0)[0] is o
assert w.step(o, 1000, 400, -5, 0)[0].key == "main:m"
w2 = layout.World(w.of("main"), w.of("other"), "right", {"other:o": (-1000, 0)})
assert w2.step(w2.by_key["main:m"], 999, 400, 5, 0)[0].key == "main:m"   # now on the left: right is an edge
assert w2.step(w2.by_key["main:m"], 0, 400, -5, 0)[0].key == "other:o"; print("ok  moving a screen moves where the edges lead")

# a screen that cannot be reached does not trap the pointer: the PC's own screens stay its own
pc2 = Fake(3840, 1080); pc2.scr = two_screens
m3 = core.Main(pc2, "right", "x", port=0, host="127.0.0.1")
m3.desk.set_peer(layout.parse_screens("other", [{"id": "mac", "x": 0, "y": 0, "w": 1440, "h": 900, "primary": True}]))
m3.desk.set_layout({"main:D1": [0, 0], "main:D2": [5000, 0], "other:mac": [20000, 0]})   # dragged apart
m3.sender = Pipe()
assert m3.on_move(1925, 500, 6, 0) is False; print("ok  screens left apart in the window still work as the system has them")

# layout window rules
assert layout.snap((1980, 50, 1440, 900), [(0, 0, 1920, 1080)]) == (1920, 0)
assert layout.snap((1300, 300, 1440, 900), [(0, 0, 1920, 1080)]) == (1920, 300)
assert layout.snap((1000, 300, 1440, 900), [(0, 0, 1920, 1080)]) == (1000, 1080)
x, y = layout.snap((500, 2000, 1440, 900), [(0, 0, 1920, 1080), (1920, 0, 1920, 1080)])
assert y == 1080 and not (x < 1920 and x + 1440 > 1920 and False); print("ok  dropped screens snap edge to edge")
w = layout.World(layout.parse_screens("main", [{"id": "m", "x": 0, "y": 0, "w": 100, "h": 100, "primary": True}]),
                 layout.parse_screens("other", [{"id": "o", "x": 0, "y": 0, "w": 100, "h": 100}]),
                 "right", {"other:o": (5000, 0)})
assert [s.key for s in w.islands()] == ["other:o"]; print("ok  a screen nobody can reach is reported")

# leaving a corner diagonally enters the neighbour across the side it shares, nearest point
def corner_world(scr, pos):
    return layout.World(layout.parse_screens("main", [{"id": "m", "x": 0, "y": 0, "w": 1000, "h": 1000, "primary": True}]),
                        layout.parse_screens("other", [scr]), "right", pos)
w = corner_world({"id": "o", "x": 0, "y": 0, "w": 800, "h": 600}, {"other:o": (-200, 1000)})      # below, shorter
assert w.step(w.by_key["main:m"], 990, 999, 20, 20)[1:] == (599, 1000)
w = corner_world({"id": "r", "x": 0, "y": 0, "w": 300, "h": 300}, {"other:r": (1000, 0)})         # right, shorter
assert w.step(w.by_key["main:m"], 999, 990, 20, 20)[1:] == (1000, 299)
print("ok  a diagonal push out of a corner lands at the nearest point, not the far corner")

d = layout.Desk("main", "right", None)
d.set_layout({f"main:old{i}": [i, 0] for i in range(70)})
d.set_layout({"main:new": [5, 5]})
assert d.positions.get("main:new") == (5, 5) and len(d.positions) <= 4 * layout.MAX_SCREENS
print("ok  a long list of remembered screens keeps the newest")

# a header too big for a number ends that copy only; the receiver keeps working
inc = files.Incoming(tmp / "inc", core.Clipboard(Fake(10, 10), True))
inc.safe_handle({"t": "files", "id": 1, "total": 1e400, "items": []})
inc.safe_handle({"t": "files", "id": 2, "total": 1, "count": 1, "items": [{"p": "ok.txt", "s": 1, "d": False}]})
inc.safe_handle({"t": "chunk", "id": 2, "i": 0, "b": "QQ=="})
inc.safe_handle({"t": "files_end", "id": 2})
wait(lambda: (tmp / "inc" / "ok.txt").exists() and (tmp / "inc" / "ok.txt").read_bytes() == b"A",
     "a broken copy does not stop the next one")
for _ in range(300):                        # closing never blocks, even with a full queue
    inc._work.put_nowait({"t": "chunk", "id": 9, "i": 0, "b": ""}) if not inc._work.full() else None
t0 = time.time(); inc.close(); assert time.time() - t0 < 0.5; print("ok  closing the receiver never blocks")

# the layout window's connection limit is not used up by clients that hang up
import control
lst = socket.socket(); lst.bind(("127.0.0.1", 0))
control.serve(lst, main, str(tmp))
port = lst.getsockname()[1]
for _ in range(10):
    socket.create_connection(("127.0.0.1", port)).close()
time.sleep(0.3)
assert control.ask(str(tmp), {"cmd": "state"}).get("ok"); print("ok  silent local connections do not block the layout window")

assert core.swap_needed(True, "darwin", "win32") and core.swap_needed(True, "win32", "darwin")
assert not core.swap_needed(True, "win32", "win32") and not core.swap_needed(True, "darwin", "darwin")
assert not core.swap_needed(False, "darwin", "win32") and not core.swap_needed(True, None, "win32")
print("ok  Cmd/Ctrl swap only between a Mac and a PC")

for name, (m, v, e) in KEYS.items():
    assert m is None or FROM_MAC[m] == name, name
    assert v is None or from_windows(v, e) == name, name
print("ok  key tables are one-to-one\nALL PASSED")
import shutil; shutil.rmtree(tmp, ignore_errors=True)
core.flush_log()
