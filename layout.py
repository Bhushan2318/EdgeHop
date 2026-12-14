"""Where every screen of both computers sits on the desk, and how the pointer moves between them.

Each computer reports its screens in its own coordinates ("native"). The layout places every
screen on one shared desk ("world"), in the same units, so a screen keeps its size. The
pointer crosses wherever two screens touch on the desk, even between two screens of the same
computer that do not touch in that computer's own settings (a Mac placed between a laptop
screen and its extended display, say).
"""
import math, threading, time

GAP = 200           # screens up to this far apart on the desk still count as touching
MIN_TOUCH = 80      # screens must share at least this much edge for the pointer to cross
MAX_SCREENS = 16    # per computer


class Screen:
    def __init__(self, computer, sid, x, y, w, h, primary=False, name="", wx=None, wy=None):
        self.computer, self.sid = computer, str(sid)
        self.x, self.y, self.w, self.h = int(x), int(y), max(1, int(w)), max(1, int(h))
        self.primary, self.name = bool(primary), name
        self.wx = self.x if wx is None else wx
        self.wy = self.y if wy is None else wy

    @property
    def key(self):
        return f"{self.computer}:{self.sid}"

    def native_contains(self, x, y):
        return self.x <= x < self.x + self.w and self.y <= y < self.y + self.h

    def world_contains(self, x, y):
        return self.wx <= x < self.wx + self.w and self.wy <= y < self.wy + self.h

    def clamp_world(self, x, y):
        return (min(self.wx + self.w - 1, max(self.wx, x)),
                min(self.wy + self.h - 1, max(self.wy, y)))

    def clamp_native(self, x, y):
        return (min(self.x + self.w - 1, max(self.x, x)), min(self.y + self.h - 1, max(self.y, y)))

    def to_native(self, wx, wy):
        x, y = self.clamp_world(wx, wy)
        return self.x + (x - self.wx), self.y + (y - self.wy)

    def to_world(self, x, y):
        return self.wx + (x - self.x), self.wy + (y - self.y)

    def info(self):
        return {"id": self.sid, "x": self.x, "y": self.y, "w": self.w, "h": self.h,
                "primary": self.primary, "name": self.name}


def _finite(v, limit):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) \
            or abs(v) > limit:
        raise ValueError("bad number")
    return v


def parse_screens(computer, items):
    """Screens from the other computer (or the backend), checked: it is outside data."""
    out = []
    for i in (items if isinstance(items, list) else [])[:MAX_SCREENS]:
        try:
            x, y = _finite(i["x"], 10 ** 6), _finite(i["y"], 10 ** 6)
            w, h = _finite(i["w"], 10 ** 5), _finite(i["h"], 10 ** 5)
            if w < 1 or h < 1:
                continue
            out.append(Screen(computer, str(i["id"])[:64], x, y, w, h,
                              bool(i.get("primary", False)), str(i.get("name", ""))[:80]))
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    return out


def parse_positions(pos):
    """Saved or received screen positions, checked."""
    out = {}
    if isinstance(pos, dict):
        for k, v in list(pos.items())[-4 * MAX_SCREENS:]:     # the newest are last
            try:
                out[str(k)[:80]] = (int(_finite(v[0], 10 ** 7)), int(_finite(v[1], 10 ** 7)))
            except (TypeError, ValueError, IndexError, KeyError):
                continue
    return out


def placeholder(computer):
    """Stands in for a computer whose screens are not known yet (or an older EdgeHop)."""
    return [Screen(computer, "?", 0, 0, 1920, 1080, True, "Other computer")]


def _default_offset(main, other, side):
    """Without a saved layout: the other computer's screens beside the main computer's
    outermost screen on the chosen side, centred on it."""
    pick = {"right": lambda s: (s.x + s.w, s.primary), "left": lambda s: (-s.x, s.primary),
            "bottom": lambda s: (s.y + s.h, s.primary), "top": lambda s: (-s.y, s.primary)}[side]
    anchor = max(main, key=pick)
    near = max(other, key={"right": lambda s: (-s.x, s.primary), "left": lambda s: (s.x + s.w, s.primary),
                           "bottom": lambda s: (-s.y, s.primary), "top": lambda s: (s.y + s.h, s.primary)}[side])
    if side in ("right", "left"):
        wx = anchor.x + anchor.w if side == "right" else anchor.x - near.w
        wy = anchor.y + (anchor.h - near.h) // 2
    else:
        wy = anchor.y + anchor.h if side == "bottom" else anchor.y - near.h
        wx = anchor.x + (anchor.w - near.w) // 2
    return wx - near.x, wy - near.y


def _bbox(screens, world=False):
    xs = [(s.wx if world else s.x) for s in screens]
    ys = [(s.wy if world else s.y) for s in screens]
    return (min(xs), min(ys), max(x + s.w for x, s in zip(xs, screens)),
            max(y + s.h for y, s in zip(ys, screens)))


class World:
    """All screens of both computers placed on the desk. Never changed after it is built
    (a new layout builds a new World), so input hooks can read it without locking."""

    def __init__(self, main, other, side, positions=None):
        positions = positions or {}
        self.screens = []
        mb = _bbox(main)
        for computer, screens in (("main", main), ("other", other)):
            placed = [s for s in screens if s.key in positions]
            if placed:          # unplaced screens keep their own computer's arrangement
                ref = placed[0]
                ox = positions[ref.key][0] - ref.x
                oy = positions[ref.key][1] - ref.y
            elif computer == "main":
                ox = oy = 0
            else:
                ox, oy = _default_offset(main, screens, side)
            for s in screens:
                wx, wy = positions.get(s.key, (s.x + ox, s.y + oy))
                self.screens.append(Screen(s.computer, s.sid, s.x, s.y, s.w, s.h, s.primary,
                                           s.name, int(wx), int(wy)))
        self.by_key = {s.key: s for s in self.screens}
        self.island_keys = {s.key for s in self.islands()}

    def of(self, computer):
        return [s for s in self.screens if s.computer == computer]

    def find(self, computer, sid):
        return self.by_key.get(f"{computer}:{sid}")

    def native_screen(self, computer, x, y):
        for s in self.screens:
            if s.computer == computer and s.native_contains(x, y):
                return s
        return None

    def nearest_native(self, computer, x, y):
        best, dist = None, None
        for s in self.of(computer):
            cx, cy = s.clamp_native(x, y)
            d = (cx - x) ** 2 + (cy - y) ** 2
            if dist is None or d < dist:
                best, dist = s, d
        return best

    def world_screen(self, x, y):
        for s in self.screens:
            if s.world_contains(x, y):
                return s
        return None

    def primary(self, computer):
        mine = self.of(computer)
        return next((s for s in mine if s.primary), mine[0] if mine else None)

    def step(self, scr, x, y, dx, dy):
        """From desk point (x, y) on screen scr, moved by (dx, dy): (screen, x, y) where the
        pointer ends up. Stays on scr, against its edge, if nothing touches there."""
        nx, ny = x + dx, y + dy
        if scr.world_contains(nx, ny):
            return scr, nx, ny
        found = self.world_screen(nx, ny)
        if found:
            return found, nx, ny
        ex, ey = scr.clamp_world(nx, ny)
        ux = (dx > 0) - (dx < 0) if (nx < scr.wx or nx >= scr.wx + scr.w) else 0
        uy = (dy > 0) - (dy < 0) if (ny < scr.wy or ny >= scr.wy + scr.h) else 0
        if ux or uy:            # a small gap between screens: jump it
            for dist in range(1, GAP + 1, 4):
                found = self.world_screen(ex + ux * dist, ey + uy * dist)
                if found and found is not scr:
                    return (found,) + found.clamp_world(ex + ux * dist, ey + uy * dist)
            # Past the end of a shorter neighbour: still cross to the screen beside this
            # side, at its nearest point, so the whole side works (as it always did).
            best = None
            for other in self.screens:
                if other is scr or not touching(scr, other):
                    continue
                if ux > 0 and 0 <= other.wx - (scr.wx + scr.w) <= GAP or \
                        ux < 0 and 0 <= scr.wx - (other.wx + other.w) <= GAP:
                    d, way = abs(other.clamp_world(other.wx, ey)[1] - ey), (ux, 0)
                elif uy > 0 and 0 <= other.wy - (scr.wy + scr.h) <= GAP or \
                        uy < 0 and 0 <= scr.wy - (other.wy + other.h) <= GAP:
                    d, way = abs(other.clamp_world(ex, other.wy)[0] - ex), (0, uy)
                else:
                    continue
                if best is None or d < best[0]:
                    best = (d, other, way)
            if best:            # enter across the side it shares, nearest to where it left
                return (best[1],) + _entry(best[1], ex, ey, *best[2])
        return scr, ex, ey

    def islands(self):
        """Screens the pointer cannot reach from the main computer's primary screen."""
        start = self.primary("main")
        if not start:
            return []
        seen, todo = {start.key}, [start]
        while todo:
            a = todo.pop()
            for b in self.screens:
                if b.key not in seen and touching(a, b):
                    seen.add(b.key)
                    todo.append(b)
        return [s for s in self.screens if s.key not in seen]


def _entry(scr, x, y, ux, uy):
    """The point just inside scr's near edge, as close to (x, y) as it allows."""
    cx, cy = scr.clamp_world(x, y)
    if ux > 0:
        cx = scr.wx
    elif ux < 0:
        cx = scr.wx + scr.w - 1
    if uy > 0:
        cy = scr.wy
    elif uy < 0:
        cy = scr.wy + scr.h - 1
    return cx, cy


def touching(a, b, gap=GAP, min_touch=MIN_TOUCH):
    ax2, ay2, bx2, by2 = a.wx + a.w, a.wy + a.h, b.wx + b.w, b.wy + b.h
    shared_y = min(ay2, by2) - max(a.wy, b.wy)
    shared_x = min(ax2, bx2) - max(a.wx, b.wx)
    side_by_side = shared_y >= min_touch and (0 <= b.wx - ax2 <= gap or 0 <= a.wx - bx2 <= gap)
    stacked = shared_x >= min_touch and (0 <= b.wy - ay2 <= gap or 0 <= a.wy - by2 <= gap)
    return side_by_side or stacked


def snap(rect, others, align=60, min_touch=MIN_TOUCH):
    """Where a screen dropped at rect=(x, y, w, h) settles: touching the nearest screen edge
    to edge, sharing at least min_touch of that edge, overlapping none, with tops, bottoms
    or sides lined up when they are within `align`."""
    x, y, w, h = rect
    if not others:
        return x, y
    candidates = []
    for ox, oy, ow, oh in others:
        lo_y, hi_y = oy - h + min_touch, oy + oh - min_touch
        lo_x, hi_x = ox - w + min_touch, ox + ow - min_touch
        cy = min(hi_y, max(lo_y, y))
        for edge in (oy, oy + oh - h, oy + (oh - h) // 2):
            if abs(cy - edge) <= align:
                cy = edge
                break
        cx = min(hi_x, max(lo_x, x))
        for edge in (ox, ox + ow - w, ox + (ow - w) // 2):
            if abs(cx - edge) <= align:
                cx = edge
                break
        candidates += [(ox + ow, cy), (ox - w, cy), (cx, oy + oh), (cx, oy - h)]

    def overlaps(px, py):
        return any(px < ox + ow and ox < px + w and py < oy + oh and oy < py + h
                   for ox, oy, ow, oh in others)

    free = [(px, py) for px, py in candidates if not overlaps(px, py)]
    if not free:
        return x, y
    return min(free, key=lambda p: (p[0] - x) ** 2 + (p[1] - y) ** 2)


class Desk:
    """The layout both computers share: their screens, the saved positions, and the World
    built from them. Changes from the layout window are sent to the other computer."""

    def __init__(self, role, side, layout=None, on_change=None):
        self.role = role
        self.peer_role = "other" if role == "main" else "main"
        self.side = side
        layout = layout if isinstance(layout, dict) else {}
        try:
            self.rev = float(_finite(layout.get("rev", 0) or 0, 1e12))
        except ValueError:
            self.rev = 0.0
        self.positions = parse_positions(layout.get("pos"))
        self.screens = {"main": [], "other": []}
        self.names = {"main": "", "other": ""}
        # the other computer's screens as last seen, so they can be arranged while it is off
        self.screens[self.peer_role] = parse_screens(self.peer_role, layout.get("peer_screens"))
        self.names[self.peer_role] = str(layout.get("peer_name", ""))[:80]
        self.peer_known = False
        self.on_change = on_change          # saves the layout (and the other's screens)
        self.lock = threading.Lock()
        self.world = None
        self.version = 0
        self._rebuild()

    # --- building
    def _rebuild(self):
        main = self.screens["main"] or placeholder("main")
        other = self.screens["other"] or placeholder("other")
        self.world = World(main, other, self.side, self.positions)
        self.version += 1

    def layout(self):
        """What is sent to the other computer."""
        return {"rev": self.rev, "pos": {k: list(v) for k, v in self.positions.items()}}

    def saved(self):
        """What is kept in the settings file."""
        return dict(self.layout(), peer_name=self.names[self.peer_role],
                    peer_screens=[s.info() for s in self.screens[self.peer_role]])

    def _changed(self):
        if self.on_change:
            try:
                self.on_change(self.saved())
            except Exception as e:
                try:
                    import core
                    core.log("the screen layout could not be saved:", e)
                except Exception:
                    pass

    def set_local(self, screens, name=""):
        with self.lock:
            if [s.info() for s in screens] == [s.info() for s in self.screens[self.role]]:
                return False
            self.screens[self.role] = screens
            self.names[self.role] = name
            self._rebuild()
            return True

    def set_peer(self, screens, name=""):
        with self.lock:
            same = ([s.info() for s in screens] == [s.info() for s in self.screens[self.peer_role]]
                    and name == self.names[self.peer_role])
            self.screens[self.peer_role] = screens
            self.names[self.peer_role] = name
            self.peer_known = bool(screens)
            self._rebuild()
        if not same:
            self._changed()

    def forget_peer(self):
        with self.lock:
            self.peer_known = False

    def set_layout(self, positions, rev=None):
        """New positions from the layout window (rev None: added to the saved ones, so
        screens not plugged in right now keep theirs) or the whole layout from the other
        computer (its rev; taken only if newer). Returns True if taken."""
        positions = parse_positions(positions)
        with self.lock:
            if rev is not None:
                try:
                    rev = float(_finite(rev, 1e12))
                except ValueError:
                    return False
                if rev <= self.rev:
                    return False
                self.positions = positions
                self.rev = rev
            else:
                merged = {k: v for k, v in self.positions.items() if k not in positions}
                merged.update(positions)        # just saved = newest, kept if capped
                self.positions = parse_positions(merged)
                self.rev = max(time.time(), self.rev + 0.001)
            self._rebuild()
        self._changed()
        return True

    def state(self):
        """What the layout window shows."""
        w = self.world
        return {"role": self.role, "side": self.side, "peer_known": self.peer_known,
                "names": dict(self.names), "rev": self.rev,
                "screens": [dict(s.info(), computer=s.computer, key=s.key, wx=s.wx, wy=s.wy)
                            for s in w.screens],
                "islands": sorted(w.island_keys)}
