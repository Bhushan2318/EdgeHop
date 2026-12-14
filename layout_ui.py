"""EdgeHop's screen layout window: drag the screens of both computers to match the desk."""
import os, sys, tkinter as tk
from tkinter import font as tkfont

import control, layout

BG = "#F4F5F7"
DESK = "#E6E9ED"
INK = "#1E2A33"
MUTED = "#5E6B75"
COLORS = {"main": ("#2E7D6B", "#256656"), "other": ("#45617A", "#384F63")}
SELECT = "#F2B33D"
WARN = "#B4532A"
MARGIN = 48




class LayoutWindow:
    def __init__(self, root, home):
        self.root, self.home = root, home
        self.state = None           # last answer from EdgeHop
        self.pos = {}               # key -> [wx, wy] as shown (may hold unsaved changes)
        self.saved = {}
        self.dirty = False
        self.drag = None
        self.scale, self.ox, self.oy = 1.0, 0, 0
        self.selected = None

        root.title("EdgeHop - screen layout")
        _set_icon(root)
        root.configure(bg=BG)
        root.geometry("940x620")
        root.minsize(640, 460)
        family = tkfont.nametofont("TkDefaultFont").actual("family")
        self.f_title = (family, 16, "bold")
        self.f_body = (family, 10)
        self.f_small = (family, 9)
        self.f_num = (family, 22, "bold")
        self.f_label = (family, 10, "bold")

        top = tk.Frame(root, bg=BG)
        top.pack(fill="x", padx=24, pady=(20, 8))
        tk.Label(top, text="Arrange your screens", font=self.f_title, bg=BG, fg=INK).pack(anchor="w")
        tk.Label(top, text="Drag the screens to match where they sit on your desk. The pointer "
                 "moves across wherever two screens touch.", font=self.f_body, bg=BG,
                 fg=MUTED).pack(anchor="w", pady=(4, 0))

        self.canvas = tk.Canvas(root, bg=DESK, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True, padx=24, pady=8)
        self.canvas.bind("<Configure>", lambda e: self.draw(refit=True))
        self.canvas.bind("<ButtonPress-1>", self.press)
        self.canvas.bind("<B1-Motion>", self.motion)
        self.canvas.bind("<ButtonRelease-1>", self.release)

        self.legend = tk.Frame(root, bg=BG)
        self.legend.pack(fill="x", padx=24)
        tk.Label(root, text="The white bar marks each computer's main display.",
                 font=self.f_small, bg=BG, fg=MUTED, anchor="w").pack(fill="x", padx=24)
        self.status = tk.Label(root, text="", font=self.f_body, bg=BG, fg=MUTED,
                               anchor="w", justify="left", wraplength=880)
        self.status.pack(fill="x", padx=24, pady=(6, 0))

        bar = tk.Frame(root, bg=BG)
        bar.pack(fill="x", padx=24, pady=(10, 18))
        self.save_btn = self.button(bar, "Save", self.save, primary=True)
        self.save_btn.pack(side="right")
        self.undo_btn = self.button(bar, "Undo changes", self.undo)
        self.undo_btn.pack(side="right", padx=8)
        self.button(bar, "Reset to default", self.reset).pack(side="right")
        self.update_buttons()
        self.poll()

    def button(self, parent, text, command, primary=False):
        return tk.Button(parent, text=text, command=command, font=self.f_label, relief="flat",
                         padx=16, pady=7, cursor="hand2",
                         bg="#2E7D6B" if primary else "#DDE2E7",
                         fg="white" if primary else INK,
                         activebackground="#256656" if primary else "#CDD4DA",
                         activeforeground="white" if primary else INK,
                         disabledforeground="#9AA5AD", bd=0)

    # ---------------------------------------------------------------- data
    def poll(self):
        if self.drag is None:
            try:
                state = control.ask(self.home, {"cmd": "state"})
            except OSError:
                state = None
            if state is None:
                self.state = None
                self.draw(refit=True)
            elif not self.dirty or self.state is None or self._shape(state) != self._shape(self.state):
                self.state = state
                self.saved = {s["key"]: [s["wx"], s["wy"]] for s in state["screens"]}
                if not self.dirty:
                    self.pos = {k: list(v) for k, v in self.saved.items()}
                else:       # screens came or went: keep the user's moves for those still here
                    self.pos = {k: self.pos.get(k, v) for k, v in self.saved.items()}
                self.draw(refit=True)
            else:
                self.state["connected"] = state["connected"]
                self.show_status()
        self.root.after(1500, self.poll)

    @staticmethod
    def _shape(state):
        return ([(s["key"], s["w"], s["h"]) for s in state["screens"]],
                state.get("connected"), state.get("rev"))

    def screens(self):
        return self.state["screens"] if self.state else []

    def label_for(self, s):
        same = [x for x in self.screens() if x["computer"] == s["computer"] and x["id"] != "?"]
        same.sort(key=lambda x: (x["x"], x["y"]))
        number = same.index(s) + 1 if s in same else 1
        return number

    # ---------------------------------------------------------------- drawing
    def fit(self):
        rects = [(self.pos[s["key"]][0], self.pos[s["key"]][1], s["w"], s["h"])
                 for s in self.screens()]
        if not rects:
            return
        x1 = min(r[0] for r in rects)
        y1 = min(r[1] for r in rects)
        x2 = max(r[0] + r[2] for r in rects)
        y2 = max(r[1] + r[3] for r in rects)
        cw = max(100, self.canvas.winfo_width())
        ch = max(100, self.canvas.winfo_height())
        # leave room around the screens so one can be dragged out past the others
        bw, bh = (x2 - x1) * 1.25, (y2 - y1) * 1.6
        self.scale = min((cw - 2 * MARGIN) / max(1, bw), (ch - 2 * MARGIN) / max(1, bh))
        self.ox = cw / 2 - (x1 + x2) / 2 * self.scale
        self.oy = ch / 2 - (y1 + y2) / 2 * self.scale

    def to_canvas(self, wx, wy):
        return self.ox + wx * self.scale, self.oy + wy * self.scale

    def draw(self, refit=False, light=False):
        c = self.canvas
        c.delete("all")
        if self.state is None:
            c.create_text(c.winfo_width() / 2, c.winfo_height() / 2, font=self.f_body, fill=MUTED,
                          justify="center",
                          text="EdgeHop is not running on this computer.\n"
                               "Start EdgeHop; its screens show up here by themselves.")
            self.show_status()
            return
        if refit:
            self.fit()
        names = self.state.get("names", {})
        order = sorted(self.screens(), key=lambda s: s["key"] == self.selected)
        islands = set(self.state.get("islands", []))
        for s in order:
            x, y = self.pos[s["key"]]
            x1, y1 = self.to_canvas(x, y)
            x2, y2 = self.to_canvas(x + s["w"], y + s["h"])
            fill, edge = COLORS[s["computer"]]
            ghost = s["id"] == "?"
            outline = SELECT if s["key"] == self.selected else (WARN if s["key"] in islands else edge)
            c.create_rectangle(x1 + 1, y1 + 1, x2 - 1, y2 - 1, fill=DESK if ghost else fill,
                               outline=outline,
                               width=3 if s["key"] == self.selected or s["key"] in islands else 1,
                               dash=(6, 4) if ghost else None, tags=("screen", s["key"]))
            cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
            text = INK if ghost else "white"
            if ghost:
                c.create_text(cx, cy, text="Other computer\n(not connected)", font=self.f_body,
                              fill=MUTED, justify="center", tags=("screen", s["key"]))
                continue
            big = (y2 - y1) > 70 and (x2 - x1) > 90
            c.create_text(cx, cy - (14 if big else 0), text=str(self.label_for(s)),
                          font=self.f_num if big else self.f_label, fill=text,
                          tags=("screen", s["key"]))
            if big:
                who = names.get(s["computer"]) or ("Main computer" if s["computer"] == "main"
                                                    else "Other computer")
                c.create_text(cx, cy + 16, text=who, font=self.f_small, fill=text,
                              tags=("screen", s["key"]), width=max(40, x2 - x1 - 12))
                c.create_text(cx, cy + 32, text=f"{s['w']} x {s['h']}", font=self.f_small,
                              fill="#D8E3E8", tags=("screen", s["key"]))
            if s.get("primary"):
                c.create_rectangle(x1 + 10, y1 + 8, x1 + 34, y1 + 11, fill="white", width=0,
                                   tags=("screen", s["key"]))
        if not light:               # while dragging, only the screens move
            self.draw_legend(names)
            self.show_status()

    def draw_legend(self, names):
        for w in self.legend.winfo_children():
            w.destroy()
        for computer, title in (("main", "Keyboard and mouse plugged in"),
                                ("other", "Controlled computer")):
            box = tk.Frame(self.legend, bg=BG)
            box.pack(side="left", padx=(0, 22))
            tk.Frame(box, bg=COLORS[computer][0], width=14, height=14).pack(side="left")
            label = names.get(computer) or ("Main computer" if computer == "main" else "Other computer")
            tk.Label(box, text=f"  {label}  ", font=self.f_label, bg=BG, fg=INK).pack(side="left")
            tk.Label(box, text=title, font=self.f_small, bg=BG, fg=MUTED).pack(side="left")


    def show_status(self):
        if self.state is None:
            self.status.config(text="", fg=MUTED)
            self.update_buttons()
            return
        problems = self.unreachable()
        if problems:
            text = (", ".join(problems) + (" does" if len(problems) == 1 else " do") +
                    " not touch any other screen, so the pointer cannot get there.")
            self.status.config(text=text, fg=WARN)
        elif not self.state.get("connected"):
            seen = any(s["computer"] != self.state["role"] and s["id"] != "?"
                       for s in self.screens())
            self.status.config(fg=MUTED, text="The other computer is not connected right now. " +
                               ("You can still arrange its screens as last seen." if seen else
                                "Connect it once to see and arrange its screens."))
        elif self.dirty:
            self.status.config(fg=MUTED, text="Not saved yet. Save to use this layout on both computers.")
        else:
            self.status.config(fg=MUTED, text="This layout is in use on both computers.")
        self.update_buttons()

    def unreachable(self):
        world = layout.World(
            layout.parse_screens("main", [s for s in self.screens() if s["computer"] == "main"]),
            layout.parse_screens("other", [s for s in self.screens() if s["computer"] == "other"]),
            self.state.get("side", "right"), {k: tuple(v) for k, v in self.pos.items()})
        names = self.state.get("names", {})
        out = []
        for s in world.islands():
            if s.sid == "?":
                continue
            raw = next(x for x in self.screens() if x["key"] == s.key)
            who = names.get(s.computer) or s.computer
            out.append(f"Screen {self.label_for(raw)} of {who}")
        return out

    def update_buttons(self):
        state = "normal" if self.dirty and self.state else "disabled"
        self.save_btn.config(state=state)
        self.undo_btn.config(state=state)

    # ---------------------------------------------------------------- dragging
    def hit(self, event):
        for item in reversed(self.canvas.find_overlapping(event.x, event.y, event.x, event.y)):
            tags = self.canvas.gettags(item)
            if "screen" in tags:
                key = next(t for t in tags if ":" in t)
                if not key.endswith(":?"):
                    return key
        return None

    def press(self, event):
        key = self.hit(event)
        self.selected = key
        if key:
            self.drag = (key, event.x, event.y, list(self.pos[key]))
        self.draw()

    def motion(self, event):
        if not self.drag:
            return
        key, sx, sy, start = self.drag
        self.pos[key] = [start[0] + (event.x - sx) / self.scale,
                         start[1] + (event.y - sy) / self.scale]
        self.draw(light=True)

    def release(self, event):
        if not self.drag:
            return
        key = self.drag[0]
        self.drag = None
        s = next(x for x in self.screens() if x["key"] == key)
        others = [(self.pos[o["key"]][0], self.pos[o["key"]][1], o["w"], o["h"])
                  for o in self.screens() if o["key"] != key]
        x, y = layout.snap((round(self.pos[key][0]), round(self.pos[key][1]), s["w"], s["h"]),
                           others)
        self.pos[key] = [int(x), int(y)]
        self.dirty = self.pos != self.saved
        self.draw(refit=True)

    # ---------------------------------------------------------------- buttons
    def save(self):
        try:
            control.ask(self.home, {"cmd": "set_layout",
                                    "pos": {k: v for k, v in self.pos.items()
                                            if not k.endswith(":?")}})
        except OSError as e:
            self.status.config(text=f"Could not save: {e}", fg=WARN)
            return
        self.saved = {k: list(v) for k, v in self.pos.items()}
        self.dirty = False
        self.show_status()

    def undo(self):
        self.pos = {k: list(v) for k, v in self.saved.items()}
        self.dirty = False
        self.draw(refit=True)

    def reset(self):
        """Back to the arrangement each computer has itself, with the other one beside it."""
        if not self.state:
            return
        world = layout.World(
            layout.parse_screens("main", [s for s in self.screens() if s["computer"] == "main"]),
            layout.parse_screens("other", [s for s in self.screens() if s["computer"] == "other"]),
            self.state.get("side", "right"), {})
        self.pos = {s.key: [s.wx, s.wy] for s in world.screens}
        self.dirty = self.pos != self.saved
        self.draw(refit=True)


def _set_icon(root):
    """EdgeHop's own icon in the title bar instead of Tk's feather."""
    here = os.path.dirname(os.path.abspath(__file__))
    try:
        if sys.platform == "win32":
            if getattr(sys, "frozen", False):
                root.iconbitmap(default=sys.executable)      # the icon built into EdgeHop.exe
            else:
                root.iconbitmap(default=os.path.join(here, "packaging", "icon.ico"))
        else:
            png = os.path.join(here, "packaging", "icon.png")
            if os.path.exists(png):
                root.iconphoto(True, tk.PhotoImage(file=png))
    except (tk.TclError, OSError):
        pass                                                 # only cosmetic


def run(home):
    import socket
    only_one = socket.socket()
    try:
        only_one.bind(("127.0.0.1", 24819))
    except OSError:
        _show_existing()                            # already open: bring it forward
        return
    if sys.platform == "win32":
        import ctypes
        try:        # crisp text on scaled screens
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except (AttributeError, OSError):
            pass
        if getattr(sys, "frozen", False):
            ctypes.windll.kernel32.FreeConsole()    # the installed app: no black window behind
    root = tk.Tk()
    LayoutWindow(root, home)
    _to_front(root)
    root.mainloop()


def _to_front(root):
    """Started from the background (a hotkey), a window opens behind the others: lift it."""
    try:
        root.lift()
        root.attributes("-topmost", True)
        root.after(600, lambda: root.attributes("-topmost", False))
        root.focus_force()
    except tk.TclError:
        pass


def _show_existing():
    if sys.platform != "win32":
        return
    import ctypes
    u = ctypes.windll.user32
    h = u.FindWindowW("TkTopLevel", "EdgeHop - screen layout")
    if h:
        u.ShowWindow(h, 9)                          # restore if minimised
        u.SetForegroundWindow(h)
