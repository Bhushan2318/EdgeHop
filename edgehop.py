#!/usr/bin/env python3
"""EdgeHop: one keyboard and mouse for two computers.

Opening EdgeHop shows its window. The work is done by a background program (the "engine")
that keeps running after the window is closed, until "Stop EdgeHop" is pressed.

Options:  --engine           run only the background program (used at sign-in)
          --setup            open the window on the settings page
          --layout           open the screen layout window
          --autostart on|off start EdgeHop at sign-in (Windows: as administrator)
          --no-admin         (Windows) do not ask for administrator rights
"""
import json, os, secrets, socket, subprocess, sys, threading, time
from pathlib import Path

import core

__version__ = "1.2.0"
FROZEN = bool(getattr(sys, "frozen", False))     # installed app, no Python needed
LOGIN_LABEL = "in.edgehop.app"

if sys.stdout is None:                           # a Windows program without a console
    sys.stdout = sys.stderr = open(os.devnull, "w")


def _home():
    """The home folder of the person who started EdgeHop. On a standard Windows account the
    administrator copy runs as the administrator, so it is told the original folder."""
    for a in sys.argv[1:]:
        if a.startswith("--home="):
            return Path(a[len("--home="):])
    return Path.home()


HOME = _home()
SAME_ACCOUNT = HOME == Path.home()
CONFIG = HOME / ".edgehop.json"
LOG = HOME / ".edgehop.log"
STATUS = HOME / ".edgehop.status.json"           # why the engine could not start
LOCK_PORT = int(os.environ.get("EDGEHOP_LOCK_PORT") or core.PORT + 1)   # tests run beside a real copy


def receive_folder(cfg):
    """Where files copied on the other computer are saved."""
    if cfg.get("receive_folder"):
        return Path(cfg["receive_folder"]).expanduser()
    downloads = HOME / "Downloads"
    return (downloads if downloads.is_dir() else HOME) / "EdgeHop"


# ---------------------------------------------------------------- settings
_save_lock = threading.Lock()


def save(cfg, **changes):
    """Several threads save (layout, found address): the change and the write happen one at
    a time, and a crash mid-save never leaves a half-written file."""
    with _save_lock:
        cfg.update(changes)
        text = json.dumps(cfg, indent=2)
        tmp = CONFIG.with_name(CONFIG.name + ".tmp")
        try:
            tmp.write_text(text)
            try:
                tmp.chmod(0o600)
            except OSError:
                pass
            for attempt in range(20):       # antivirus or an editor can hold it a moment
                try:
                    os.replace(tmp, CONFIG)
                    return
                except PermissionError:
                    if attempt == 19:
                        raise
                    time.sleep(0.1)
        finally:
            try:
                tmp.unlink()
            except OSError:
                pass


def read_config():
    """The saved settings, or None if setup is needed."""
    try:
        cfg = json.loads(CONFIG.read_text(encoding="utf-8-sig"))
        ok = (cfg.get("role") in ("main", "other") and cfg.get("side") in core.OPPOSITE
              and isinstance(cfg.get("code"), str) and cfg["code"]
              and (cfg["role"] == "main" or isinstance(cfg.get("host", ""), str)))
        float(cfg.get("speed", 1.0))
    except (OSError, ValueError, TypeError, AttributeError):
        return None
    return cfg if ok else None


def new_config(old, role, side, code="", host="", swap=False):
    """Settings from the setup page, keeping what the person tuned before."""
    cfg = dict(old or {})
    if cfg.get("side") != side or cfg.get("role") != role:
        cfg.pop("layout", None)             # the saved screen positions belong to the old side
    cfg.update(role=role, side=side, swap_cmd_ctrl=bool(swap))
    cfg.setdefault("speed", 1.0)
    if role == "main":
        keep = cfg.get("code") if old and old.get("role") == "main" else ""
        cfg["code"] = keep or "-".join(secrets.token_hex(2) for _ in range(4))
        cfg.pop("host", None)
    else:
        cfg["code"] = code.strip().lower()
        cfg["host"] = host.strip()
    return cfg


# ---------------------------------------------------------------- running programs
def command(*args):
    """The command line that runs this program again with `args`."""
    if FROZEN:
        return [sys.executable, *args]
    exe = sys.executable
    if sys.platform == "win32":             # pythonw has no console window
        pythonw = os.path.join(os.path.dirname(exe), "pythonw.exe")
        exe = pythonw if os.path.isfile(pythonw) else exe
    return [exe, os.path.abspath(__file__), *args]


def spawn(*args):
    """Starts another copy that lives on after this one ends."""
    env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
    quiet = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                 stderr=subprocess.DEVNULL, close_fds=True, env=env)
    if sys.platform == "win32":
        quiet["creationflags"] = 0x00000008 | 0x00000200      # detached, own process group
    else:
        quiet["start_new_session"] = True
    return subprocess.Popen(command(*args, f"--home={HOME}"), **quiet)


def start_engine():
    """Starts the background program (which does nothing if one is running already)."""
    try:
        STATUS.unlink()
    except OSError:
        pass
    if sys.platform == "win32":
        import win
        # The sign-in task has administrator rights already, so no Yes/No question.
        if not win.is_admin() and SAME_ACCOUNT and win.run_autostart_task():
            if engine_holds_lock(5.0):
                return
    spawn("--engine")


def engine_holds_lock(wait):
    """True once a background program holds its place, waiting up to `wait` seconds."""
    deadline = time.monotonic() + wait
    while True:
        try:
            socket.create_connection(("127.0.0.1", LOCK_PORT), timeout=0.5).close()
            return True
        except OSError:
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.2)


def open_layout_window():
    """Starts the layout window as its own program, so it never slows the input hooks."""
    try:
        spawn("--layout")
    except OSError as e:
        core.log("could not open the layout window:", e)


# ---------------------------------------------------------------- start at sign-in
def _login_plist():
    return HOME / "Library" / "LaunchAgents" / f"{LOGIN_LABEL}.plist"


def autostart_enabled():
    if sys.platform == "darwin":
        return _login_plist().exists()
    if sys.platform == "win32":
        import win
        return win.autostart_enabled()
    return False


def set_autostart(on):
    """Returns (ok, message)."""
    if sys.platform == "win32":
        import win
        if not SAME_ACCOUNT:
            return False, "Start at sign-in can only be set up from an administrator account."
        if win.is_admin():
            return win.set_autostart(on, str(HOME))
        ok = win.relaunch_as_admin(["--autostart", "on" if on else "off", f"--home={HOME}"])
        return ok, "" if ok else "Changing start at sign-in needs administrator rights."
    path = _login_plist()
    if on and FROZEN and (sys.executable.startswith("/Volumes/")
                         or "/AppTranslocation/" in sys.executable):
        return False, "Move EdgeHop to Applications first."
    try:
        if on:
            import plistlib
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "wb") as f:
                plistlib.dump({"Label": LOGIN_LABEL, "RunAtLoad": True,
                               "KeepAlive": {"SuccessfulExit": False},   # after a crash only
                               "ProgramArguments": command("--engine")}, f)
        elif path.exists():
            path.unlink()
    except OSError as e:
        return False, str(e)
    return True, ""


# ---------------------------------------------------------------- the background program
def single_instance():
    """A socket only one EdgeHop at a time can hold. None if another one is running."""
    s = socket.socket()
    if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
        s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    else:       # macOS holds a just-closed port for half a minute; a restart must not fail
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        s.bind(("127.0.0.1", LOCK_PORT))
        s.listen(1)
        return s
    except OSError:
        s.close()
        return None


def report_problem(kind, text):
    core.log(text)
    try:
        STATUS.write_text(json.dumps({"kind": kind, "problem": str(text).strip()}))
    except OSError:
        pass


def make_backend():
    if sys.platform == "darwin":
        import mac
        return mac.Backend()
    if sys.platform == "win32":
        import win
        return win.Backend()
    raise SystemExit("EdgeHop supports macOS and Windows.")


def elevate_engine(args):
    """Programs that run as administrator ignore input from a
    program that does not, so the engine asks Windows for the same rights. True if an
    administrator copy has taken over."""
    import win
    if win.is_admin() or "--no-admin" in args:
        return False
    args = [a for a in args if not a.startswith("--home=")] + [f"--home={HOME}"]
    if win.relaunch_as_admin(args):
        return True
    core.log("running without administrator rights: programs that run as administrator "
             "will not respond to this keyboard and mouse")
    return False


def build_engine(cfg, backend):
    def keep_layout(lay):
        save(cfg, layout=lay)

    common = dict(clipboard=cfg.get("clipboard", True), files_folder=receive_folder(cfg),
                  saved_layout=cfg.get("layout"), on_layout_change=keep_layout)
    if cfg["role"] == "main":
        core.log(f"MAIN computer. Address {', '.join(core.local_addresses()) or 'unknown'}")
        engine = core.Main(backend, cfg["side"], cfg["code"], **common)
    else:
        def remember(host):
            try:
                save(cfg, host=host)
            except OSError as e:
                core.log("the address could not be saved:", e)

        core.log("OTHER computer" + (f", looking for {cfg['host']}" if cfg.get("host") else ""))
        engine = core.Other(backend, cfg["side"], cfg["code"], cfg.get("host", ""),
                            speed=float(cfg.get("speed", 1.0)),
                            swap_cmd_ctrl=bool(cfg.get("swap_cmd_ctrl", True)),
                            on_host_change=remember, **common)
    engine.open_layout = open_layout_window
    return engine


def show_tray(engine):
    """Windows: EdgeHop's icon by the clock while the background program runs. Hover for
    the status, click to open the window, right-click for a menu."""
    try:
        import tray_win
    except Exception as e:                  # never stop EdgeHop over its icon
        core.log("no icon by the clock:", e)
        return

    def status():
        sender = engine._current_sender()
        if sender and sender.alive:
            names = engine.desk.state().get("names", {})
            return f"Connected to {names.get(engine.desk.peer_role) or 'the other computer'}"
        return ("Waiting for the other computer" if engine.desk.role == "main"
                else "Looking for the main computer")

    def open_window():
        try:
            spawn()
        except OSError as e:
            core.log("could not open the EdgeHop window:", e)

    def stop():
        core.log("stopped from the icon by the clock")
        last = threading.Timer(6.0, lambda: os._exit(0))
        last.daemon = True                  # only matters if something hangs
        last.start()
        engine.stop()

    icon = os.path.join(os.path.dirname(os.path.abspath(__file__)), "packaging", "icon.ico")
    tray = tray_win.start(status, [("Open EdgeHop", open_window),
                                   ("Arrange screens", open_layout_window), None,
                                   ("Stop EdgeHop", stop)], icon, on_click=open_window)
    if not tray.ok:
        core.log("the icon by the clock could not be shown")


def run_engine(args):
    held = single_instance()
    if held is None:
        return                              # already running: nothing to do
    if sys.platform == "win32":
        held.close()                        # the administrator copy takes the lock over
        if elevate_engine(args):
            return
        held = single_instance()
        if held is None:
            return
    core.log_to_file(LOG)
    try:
        STATUS.unlink()
    except OSError:
        pass
    try:
        cfg = read_config()
        if cfg is None:
            report_problem("setup", "EdgeHop needs to be set up: open EdgeHop.")
            return
        backend = make_backend()
        backend.ensure_permissions()
        backend.prepare(cfg["role"])
        engine = build_engine(cfg, backend)
        import control
        control.serve(held, engine, HOME)
        if sys.platform == "win32":
            show_tray(engine)
        if sys.platform == "darwin":
            import menubar
            menubar.run(engine, backend, open_app=spawn,
                        stop=lambda: control.stop_engine(engine))
        else:
            engine.run()
    except PermissionError as e:
        report_problem("permission", e)
    except (Exception, SystemExit) as e:
        report_problem("error", e)
    finally:
        core.flush_log()


def main():
    args = sys.argv[1:]
    if "--version" in args:
        print("EdgeHop", __version__)
    elif "--layout" in args:
        import layout_ui
        layout_ui.run(HOME)
    elif "--autostart" in args:
        i = args.index("--autostart")
        on = (args[i + 1:i + 2] or ["on"])[0].lower() != "off"
        ok, text = set_autostart(on)
        print(text)
        raise SystemExit(0 if ok else 1)
    elif "--engine" in args:
        run_engine(args)
    else:
        import app
        app.run(sys.modules[__name__], setup="--setup" in args)


if __name__ == "__main__":
    main()
