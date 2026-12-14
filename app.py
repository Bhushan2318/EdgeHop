"""The EdgeHop window: set up, see what is happening, start and stop.

It only controls the background program; closing it leaves EdgeHop running.
"""
import json, os, queue, socket, subprocess, sys, threading, time
import tkinter as tk
from tkinter import ttk

import control, core

SHOW_PORT = core.PORT + 3       # a second copy asks the first to show its window
SIDES = ("left", "right", "top", "bottom")
SIDE_TEXT = {"left": "Left", "right": "Right", "top": "Above", "bottom": "Below"}
MAC = sys.platform == "darwin"
PRIVACY = "x-apple.systempreferences:com.apple.preference.security?Privacy_"


class App:
    def __init__(self, root, host, setup=False):
        self.root, self.host = root, host
        self.results = queue.Queue()
        self.asking = False
        self.wanted = True              # False after "Stop EdgeHop"
        self.started_at = 0.0
        self.busy_until = 0.0
        self.running = False
        self.problem_kind = None
        self.note = tk.StringVar()
        root.title("EdgeHop")
        root.resizable(False, False)
        self.page = None
        if setup or host.read_config() is None:
            self.show_setup()
        else:
            self.show_status()
            self._ensure_running()
        self._tick()

    def _new_page(self):
        if self.page is not None:
            self.page.destroy()
        self.page = ttk.Frame(self.root, padding=20)
        self.page.grid(sticky="nsew")
        self.note.set("")
        return self.page

    def _heading(self, page, text):
        ttk.Label(page, text=text, font=("", 16, "bold")).pack(anchor="w", pady=(0, 10))

    # ------------------------------------------------------------ setup page
    def show_setup(self):
        old = self.host.read_config() or {}
        self.on_status = False
        page = self._new_page()
        self._heading(page, "Set up EdgeHop")
        self.role = tk.StringVar(value=old.get("role", "main" if MAC else "other"))
        ttk.Label(page, text="Where are the keyboard and mouse plugged in?").pack(anchor="w")
        for value, text in (("main", "Into this computer"), ("other", "Into the other computer")):
            ttk.Radiobutton(page, text=text, value=value, variable=self.role,
                            command=self._role_changed).pack(anchor="w", padx=12)

        ttk.Label(page, text="Seen from the computer with the keyboard and mouse,\n"
                             "the other screen is on the:").pack(anchor="w", pady=(12, 2))
        row = ttk.Frame(page)
        row.pack(anchor="w", padx=12)
        self.side = tk.StringVar(value=old.get("side", "right"))
        for s in SIDES:
            ttk.Radiobutton(row, text=SIDE_TEXT[s], value=s, variable=self.side).pack(
                side="left", padx=(0, 12))

        self.other_box = ttk.Frame(page)
        ttk.Label(self.other_box, text="Pairing code (shown on the other computer)").pack(anchor="w")
        self.code = tk.StringVar(value=old.get("code", "") if old.get("role") == "other" else "")
        ttk.Entry(self.other_box, textvariable=self.code, width=34).pack(anchor="w")
        ttk.Label(self.other_box, text="Its address (leave empty to find it automatically)").pack(
            anchor="w", pady=(8, 0))
        self.address = tk.StringVar(value=old.get("host", ""))
        ttk.Entry(self.other_box, textvariable=self.address, width=34).pack(anchor="w")
        self.swap = tk.BooleanVar(value=bool(old.get("swap_cmd_ctrl", False)))
        ttk.Checkbutton(self.other_box, variable=self.swap,
                        text="The keyboard is a Mac keyboard (swap ⌘ and Ctrl)").pack(
            anchor="w", pady=(10, 0))

        self.buttons = ttk.Frame(page)
        self.buttons.pack(anchor="w", pady=(16, 0))
        ttk.Button(self.buttons, text="Save and start", command=self._save).pack(side="left")
        if old:
            ttk.Button(self.buttons, text="Cancel", command=self._cancel).pack(side="left", padx=8)
        ttk.Label(page, textvariable=self.note, foreground="#d0342c", wraplength=380).pack(
            anchor="w", pady=(8, 0))
        self._role_changed()

    def _role_changed(self):
        if self.role.get() == "other":
            self.other_box.pack(anchor="w", pady=(12, 0), before=self.buttons)
        else:
            self.other_box.pack_forget()

    def _cancel(self):
        self.show_status()
        self._ensure_running()

    def _save(self):
        if self.role.get() == "other" and not self.code.get().strip():
            self.note.set("Enter the pairing code shown on the other computer.")
            return
        old = self.host.read_config()
        cfg = self.host.new_config(old, self.role.get(), self.side.get(), self.code.get(),
                                   self.address.get(), self.swap.get())
        self.wanted = True
        self.busy_until = time.monotonic() + 10

        def work():
            self._quit_engine()     # first: it would write its old settings back over these
            try:
                self.host.save(cfg)
            except OSError as e:
                return ("note", f"The settings could not be saved: {e}")
            note = self._start_engine()
            return ("saved", note[1])
        self.show_status(cfg)
        self._background(work)

    # ------------------------------------------------------------ status page
    def show_status(self, cfg=None):
        cfg = cfg or self.host.read_config() or {}
        self.on_status = True
        page = self._new_page()
        head = ttk.Frame(page)
        head.pack(anchor="w", fill="x")
        self.dot = ttk.Label(head, text="●", font=("", 18))
        self.dot.pack(side="left")
        self.title = ttk.Label(head, text="Starting…", font=("", 16, "bold"))
        self.title.pack(side="left", padx=(8, 0))
        self.detail = ttk.Label(page, text="", wraplength=420, justify="left")
        self.detail.pack(anchor="w", pady=(6, 0))

        self.fix_box = ttk.Frame(page)
        if MAC:
            ttk.Button(self.fix_box, text="Open Accessibility",
                       command=lambda: self._open(PRIVACY + "Accessibility")).pack(side="left")
            ttk.Button(self.fix_box, text="Open Input Monitoring",
                       command=lambda: self._open(PRIVACY + "ListenEvent")).pack(side="left", padx=8)
        ttk.Button(self.fix_box, text="Try again", command=self._try_again).pack(side="left")

        self.info = ttk.Frame(page)
        self.info.pack(anchor="w", pady=(12, 0))
        if cfg.get("role") == "main":
            ttk.Label(self.info, text="Pairing code").grid(row=0, column=0, sticky="w")
            code = ttk.Entry(self.info, width=22)
            code.insert(0, cfg.get("code", ""))
            code.configure(state="readonly", show="•")
            code.grid(row=0, column=1, padx=8)
            show = ttk.Button(self.info, text="Show")
            show.configure(command=lambda: self._reveal(code, show))
            show.grid(row=0, column=2)
            ttk.Label(self.info, text="This computer's address").grid(row=1, column=0, sticky="w")
            ttk.Label(self.info, text=", ".join(core.local_addresses()) or "no network").grid(
                row=1, column=1, sticky="w", padx=8)

        row = ttk.Frame(page)
        row.pack(anchor="w", pady=(14, 0))
        self.arrange = ttk.Button(row, text="Arrange screens", command=self._arrange)
        self.arrange.pack(side="left")
        ttk.Button(row, text="Settings", command=self.show_setup).pack(side="left", padx=8)
        self.power = ttk.Button(row, text="Stop EdgeHop", command=self._power)
        self.power.pack(side="left")

        self.auto = tk.BooleanVar(value=False)
        ttk.Checkbutton(page, text="Start EdgeHop when I sign in", variable=self.auto,
                        command=self._autostart).pack(anchor="w", pady=(12, 0))
        self._background(lambda: ("autostart", self.host.autostart_enabled()))

        ttk.Label(page, text="Closing this window keeps EdgeHop running.",
                  font=("", 11, "bold")).pack(anchor="w", pady=(8, 0))
        ttk.Label(page, justify="left", text=(
            "Ctrl+Alt+Shift+S  switch computer\n"
            "Ctrl+Alt+Shift+L  arrange screens\n"
            "Ctrl+Alt+Shift+Q  stop EdgeHop") if not MAC else (
            "⌃⌥⇧S  switch computer\n⌃⌥⇧L  arrange screens\n⌃⌥⇧Q  stop EdgeHop")).pack(
            anchor="w", pady=(4, 0))
        ttk.Label(page, textvariable=self.note, foreground="#d0342c", wraplength=420).pack(
            anchor="w", pady=(6, 0))
        self.activity = ttk.Label(page, text="", justify="left", wraplength=420,
                                  font=("", 10))
        self.activity.pack(anchor="w", pady=(6, 0))

    def _reveal(self, entry, button):
        hidden = bool(str(entry.cget("show")))
        entry.configure(show="" if hidden else "•")
        button.configure(text="Hide" if hidden else "Show")

    def _open(self, url):
        subprocess.Popen(["open", url])

    def _arrange(self):
        self.host.open_layout_window()

    def _autostart(self):
        on = self.auto.get()

        def work():
            ok, text = self.host.set_autostart(on)
            if sys.platform == "win32":
                time.sleep(3)           # the administrator copy does it on its own
            return ("autostart_done", (ok, text, self.host.autostart_enabled()))
        self._background(work)

    def _power(self):
        if self.running:
            self.wanted = False
            self._background(lambda: ("quit", self._quit_engine()))
        else:
            self.wanted = True
            self._ensure_running()

    def _try_again(self):
        self.wanted = True
        self.problem_kind = None
        self._restart()

    # ------------------------------------------------------------ the background program
    def _quit_engine(self):
        try:
            control.ask(self.host.HOME, {"cmd": "quit"})
        except (OSError, ValueError):
            return False
        for _ in range(80):             # until it has let go of its place
            if not self._engine_there():
                return True
            time.sleep(0.1)
        return False

    def _engine_there(self):
        """True if something holds the engine's place. Only knocks: taking the place for a
        moment could make a starting engine give up."""
        try:
            socket.create_connection(("127.0.0.1", self.host.LOCK_PORT), timeout=0.5).close()
            return True
        except OSError:
            return False

    def _start_engine(self):
        self.started_at = time.monotonic()
        self.busy_until = self.started_at + 6
        try:
            self.host.start_engine()
        except OSError as e:
            return ("note", f"EdgeHop could not start: {e}")
        return ("note", "")

    def _ensure_running(self):
        self.busy_until = time.monotonic() + 6

        def work():
            try:
                control.ask(self.host.HOME, {"cmd": "status"}, timeout=1.0)
                return ("note", "")
            except (OSError, ValueError):
                return self._start_engine()
        self._background(work)

    def _restart(self):
        self.busy_until = time.monotonic() + 10

        def work():
            self._quit_engine()
            return self._start_engine()
        self._background(work)

    def _background(self, work):
        def run():
            try:
                self.results.put(work())
            except Exception as e:
                self.results.put(("note", str(e)))
        threading.Thread(target=run, daemon=True).start()

    def _poll(self):
        def work():
            try:
                return ("status", control.ask(self.host.HOME, {"cmd": "status"}, timeout=1.0))
            except (OSError, ValueError) as e:
                try:
                    problem = json.loads(self.host.STATUS.read_text())
                except (OSError, ValueError):
                    problem = None
                return ("down", (problem, self._engine_there(), str(e)))
        self.asking = True
        self._background(work)

    def _tick(self):
        while True:
            try:
                kind, value = self.results.get_nowait()
            except queue.Empty:
                break
            if kind == "note":
                self.note.set(value)
            elif kind == "saved":
                self.note.set(value)
            elif kind == "quit" and not value:
                self.note.set("EdgeHop did not answer. An older copy may be running: "
                              "close its window or restart the computer.")
            elif kind == "autostart" and self.on_status:
                self.auto.set(value)
            elif kind == "autostart_done":
                ok, text, now = value
                if self.on_status:
                    self.auto.set(now)
                self.note.set("" if ok else text)
            elif kind == "status":
                self.asking = False
                if self.on_status:
                    self._render_up(value)
            elif kind == "down":
                self.asking = False
                if self.on_status:
                    self._render_down(*value)
        if self.on_status and not self.asking:
            self._poll()
        self.root.after(500, self._tick)

    def _set(self, color, title, detail, fix=False):
        self.dot.configure(foreground=color)
        self.title.configure(text=title)
        self.detail.configure(text=detail)
        if fix:
            self.fix_box.pack(anchor="w", pady=(10, 0), before=self.info)
        else:
            self.fix_box.pack_forget()

    def _render_up(self, s):
        self.running = True
        self.problem_kind = None
        self.power.configure(text="Stop EdgeHop")
        self.arrange.state(["!disabled"])
        role = (self.host.read_config() or {}).get("role")
        if s.get("connected"):
            who = s.get("name") or s.get("address") or "the other computer"
            self._set("#2e9e44", "Connected",
                      f"Linked with {who}. Move the mouse to the edge of the screen to cross over."
                      if role == "main" else f"Controlled by {who}.")
        else:
            self._set("#d98c00", "Waiting for the other computer",
                      "Open EdgeHop on the other computer and give it this pairing code."
                      if role == "main" else
                      "Looking for the computer with the keyboard. Check that EdgeHop is open "
                      "there, both are on the same network and the pairing code matches.")
        self.activity.configure(text="\n".join(s.get("log", [])[-4:]))

    def _render_down(self, problem, held, why):
        self.running = False
        if held:                        # something holds the place but does not answer
            if time.monotonic() > self.busy_until:
                self._set("#d0342c", "Another copy is running",
                          "An older EdgeHop is still open. Close it (or restart the computer), "
                          "then open EdgeHop again.")
            return
        self.power.configure(text="Start EdgeHop")
        self.arrange.state(["disabled"])
        if problem and problem.get("kind") == "permission":
            self._set("#d0342c", "Permission needed", problem.get("problem", ""), fix=True)
        elif problem:
            self._set("#d0342c", "EdgeHop could not start", problem.get("problem", ""), fix=True)
        elif self.wanted and time.monotonic() < self.busy_until:
            self._set("#999999", "Starting…", "")
        else:
            self._set("#999999", "Stopped", "Press Start EdgeHop to use it again.")


def _claim_window():
    """A socket the first window holds. None if a window is open already (it is told to
    come forward)."""
    s = socket.socket()
    if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
        s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    else:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        s.bind(("127.0.0.1", SHOW_PORT))
        s.listen(2)
        return s
    except OSError:
        s.close()
        if sys.platform == "win32":     # the open window may come to the front
            import ctypes
            ctypes.windll.user32.AllowSetForegroundWindow(0xFFFFFFFF)
        try:
            socket.create_connection(("127.0.0.1", SHOW_PORT), timeout=1).close()
        except OSError:
            pass
        return None


def run(host, setup=False):
    held = _claim_window()
    if held is None:
        return
    if sys.platform == "win32":
        import ctypes
        try:                            # sharp text on scaled screens
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
    root = tk.Tk()
    app = App(root, host, setup)
    wake = threading.Event()

    def listen():
        while True:
            try:
                held.accept()[0].close()
            except OSError:
                return
            wake.set()

    def lift():
        root.deiconify()
        root.lift()
        root.attributes("-topmost", True)
        root.after(600, lambda: root.attributes("-topmost", False))
        root.focus_force()

    def check():
        if wake.is_set():
            wake.clear()
            lift()
        root.after(300, check)

    def leave(*_):
        # End this program at once (the background one is separate and carries on). A
        # leftover process with no window would swallow the next "open EdgeHop".
        os._exit(0)

    threading.Thread(target=listen, daemon=True).start()
    root.protocol("WM_DELETE_WINDOW", leave)
    if MAC:
        root.createcommand("tk::mac::ReopenApplication", lift)
        root.createcommand("tk::mac::Quit", leave)
    lift()
    check()
    root.mainloop()
    leave()
