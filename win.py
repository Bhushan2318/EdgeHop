"""Windows input capture (low-level hooks) and injection (SendInput)."""
import atexit, ctypes, os, subprocess, sys, time
from ctypes import wintypes as W

from keys import KEYS, from_windows

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)

try:    # real pixels on scaled and multi-monitor setups
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
except AttributeError:
    user32.SetProcessDPIAware()

LRESULT = ctypes.c_ssize_t
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, W.WPARAM, W.LPARAM)
ULONG_PTR = ctypes.c_size_t


class MSLL(ctypes.Structure):
    _fields_ = [("pt", W.POINT), ("mouseData", W.DWORD), ("flags", W.DWORD),
                ("time", W.DWORD), ("extra", ULONG_PTR)]


class KBDLL(ctypes.Structure):
    _fields_ = [("vk", W.DWORD), ("scan", W.DWORD), ("flags", W.DWORD),
                ("time", W.DWORD), ("extra", ULONG_PTR)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", W.LONG), ("dy", W.LONG), ("mouseData", W.DWORD),
                ("flags", W.DWORD), ("time", W.DWORD), ("extra", ULONG_PTR)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("vk", W.WORD), ("scan", W.WORD), ("flags", W.DWORD),
                ("time", W.DWORD), ("extra", ULONG_PTR)]


class _U(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", W.DWORD), ("u", _U)]


class MONITORINFOEXW(ctypes.Structure):
    _fields_ = [("cbSize", W.DWORD), ("rcMonitor", W.RECT), ("rcWork", W.RECT),
                ("dwFlags", W.DWORD), ("szDevice", W.WCHAR * 32)]


MONITORENUMPROC = ctypes.WINFUNCTYPE(W.BOOL, W.HMONITOR, W.HDC, ctypes.POINTER(W.RECT), W.LPARAM)


class MOUSEKEYS(ctypes.Structure):
    _fields_ = [("cbSize", W.UINT), ("dwFlags", W.DWORD), ("iMaxSpeed", W.DWORD),
                ("iTimeToMaxSpeed", W.DWORD), ("iCtrlSpeed", W.DWORD),
                ("dwReserved1", W.DWORD), ("dwReserved2", W.DWORD)]


def _sig(fn, res, *args):
    fn.restype, fn.argtypes = res, list(args)


_sig(user32.SetWindowsHookExW, W.HHOOK, ctypes.c_int, HOOKPROC, W.HINSTANCE, W.DWORD)
_sig(user32.CallNextHookEx, LRESULT, W.HHOOK, ctypes.c_int, W.WPARAM, W.LPARAM)
_sig(user32.UnhookWindowsHookEx, W.BOOL, W.HHOOK)
_sig(user32.SendInput, W.UINT, W.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
_sig(user32.GetCursorPos, W.BOOL, ctypes.POINTER(W.POINT))
_sig(user32.SetCursorPos, W.BOOL, ctypes.c_int, ctypes.c_int)
_sig(user32.GetAsyncKeyState, ctypes.c_short, ctypes.c_int)
_sig(user32.GetSystemMetrics, ctypes.c_int, ctypes.c_int)
_sig(user32.MapVirtualKeyW, W.UINT, W.UINT, W.UINT)
_sig(user32.PeekMessageW, W.BOOL, ctypes.POINTER(W.MSG), W.HWND, W.UINT, W.UINT, W.UINT)
_sig(user32.MsgWaitForMultipleObjects, W.DWORD, W.DWORD, ctypes.c_void_p, W.BOOL, W.DWORD, W.DWORD)
_sig(user32.OpenClipboard, W.BOOL, W.HWND)
_sig(user32.CloseClipboard, W.BOOL)
_sig(user32.EmptyClipboard, W.BOOL)
_sig(user32.GetClipboardData, W.HANDLE, W.UINT)
_sig(user32.SetClipboardData, W.HANDLE, W.UINT, W.HANDLE)
_sig(user32.IsClipboardFormatAvailable, W.BOOL, W.UINT)
_sig(user32.GetClipboardSequenceNumber, W.DWORD)
_sig(user32.RegisterClipboardFormatW, W.UINT, W.LPCWSTR)
_sig(shell32.DragQueryFileW, W.UINT, W.HANDLE, W.UINT, W.LPWSTR, W.UINT)
_sig(user32.EnumDisplayMonitors, W.BOOL, W.HDC, ctypes.c_void_p, MONITORENUMPROC, W.LPARAM)
_sig(user32.GetMonitorInfoW, W.BOOL, W.HMONITOR, ctypes.POINTER(MONITORINFOEXW))
_sig(user32.GetForegroundWindow, W.HWND)
_sig(user32.GetWindowThreadProcessId, W.DWORD, W.HWND, ctypes.POINTER(W.DWORD))
_sig(user32.SystemParametersInfoW, W.BOOL, W.UINT, W.UINT, ctypes.c_void_p, W.UINT)
_sig(kernel32.GetModuleHandleW, W.HMODULE, W.LPCWSTR)
_sig(kernel32.GlobalAlloc, W.HGLOBAL, W.UINT, ctypes.c_size_t)
_sig(kernel32.GlobalFree, W.HGLOBAL, W.HGLOBAL)
_sig(kernel32.GlobalLock, ctypes.c_void_p, W.HGLOBAL)
_sig(kernel32.GlobalSize, ctypes.c_size_t, W.HGLOBAL)
_sig(kernel32.GlobalUnlock, W.BOOL, W.HGLOBAL)
_sig(kernel32.GetStdHandle, W.HANDLE, W.DWORD)
_sig(kernel32.GetConsoleMode, W.BOOL, W.HANDLE, ctypes.POINTER(W.DWORD))
_sig(kernel32.SetConsoleMode, W.BOOL, W.HANDLE, W.DWORD)
_sig(kernel32.GetCurrentProcess, W.HANDLE)
_sig(kernel32.SetPriorityClass, W.BOOL, W.HANDLE, W.DWORD)
_sig(kernel32.OpenProcess, W.HANDLE, W.DWORD, W.BOOL, W.DWORD)
_sig(kernel32.CloseHandle, W.BOOL, W.HANDLE)
_sig(kernel32.QueryFullProcessImageNameW, W.BOOL, W.HANDLE, W.DWORD, W.LPWSTR,
     ctypes.POINTER(W.DWORD))
_sig(advapi32.OpenProcessToken, W.BOOL, W.HANDLE, W.DWORD, ctypes.POINTER(W.HANDLE))
_sig(advapi32.GetTokenInformation, W.BOOL, W.HANDLE, ctypes.c_int, ctypes.c_void_p, W.DWORD,
     ctypes.POINTER(W.DWORD))
_sig(shell32.IsUserAnAdmin, W.BOOL)
_sig(shell32.ShellExecuteW, W.HINSTANCE, W.HWND, W.LPCWSTR, W.LPCWSTR, W.LPCWSTR, W.LPCWSTR,
     ctypes.c_int)

# button name -> (down flag, up flag, mouseData)
BUTTONS = {"left": (0x0002, 0x0004, 0), "right": (0x0008, 0x0010, 0),
           "middle": (0x0020, 0x0040, 0), "x1": (0x0080, 0x0100, 1), "x2": (0x0080, 0x0100, 2)}
BUTTON_MSGS = {0x201: ("left", True), 0x202: ("left", False), 0x204: ("right", True),
               0x205: ("right", False), 0x207: ("middle", True), 0x208: ("middle", False)}
BUTTON_VKS = (0x01, 0x02, 0x04, 0x05, 0x06)

RELAUNCHED = 75         # exit code: an administrator copy has taken over (unusual on purpose)
TASK_NAME = "EdgeHop"


def _signed_high(value):
    return ctypes.c_short((value >> 16) & 0xFFFF).value


def _log(*a):
    import core
    core.log(*a)


# ---------------------------------------------------------------- administrator rights
def is_admin():
    try:
        return bool(shell32.IsUserAnAdmin())
    except OSError:
        return False


FROZEN = bool(getattr(sys, "frozen", False))      # the installed EdgeHop.exe, no Python
APP_DIR = (os.path.dirname(sys.executable) if FROZEN
           else os.path.dirname(os.path.abspath(__file__)))


def _launcher():
    """What starts EdgeHop: the installed EdgeHop.exe, or start-windows.bat."""
    if FROZEN:
        return sys.executable
    bat = os.environ.get("EDGEHOP_LAUNCHER")
    if bat and os.path.isfile(bat):
        return bat
    bat = os.path.join(os.path.dirname(os.path.abspath(__file__)), "start-windows.bat")
    return bat if os.path.isfile(bat) else None


def relaunch_as_admin(args):
    """Starts an administrator copy (Windows shows its Yes/No prompt). True if it started."""
    bat = _launcher() if os.environ.get("EDGEHOP_LAUNCHER") and not FROZEN else None
    if FROZEN:
        exe, params = sys.executable, subprocess.list2cmdline(list(args))
    elif bat:   # through the .bat, so the new window stays open to show messages
        exe = os.environ.get("COMSPEC", "cmd.exe")
        params = '/c ""' + bat + '" ' + subprocess.list2cmdline(args) + '"'
    else:
        exe = sys.executable
        params = subprocess.list2cmdline([os.path.abspath(sys.argv[0])] + list(args))
    rc = shell32.ShellExecuteW(None, "runas", exe, params, APP_DIR, 1)
    return (rc or 0) > 32


def engine_command(home):
    """(program, arguments) that start the background engine with no window."""
    args = ["--engine", f"--home={home}"]
    if FROZEN:
        return sys.executable, args
    pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    script = os.path.join(APP_DIR, "edgehop.py")
    return (pythonw if os.path.isfile(pythonw) else sys.executable), [script] + args


def set_autostart(on, home=None):
    """Start EdgeHop with administrator rights at sign-in, without a prompt each time.
    Returns (ok, message). Needs administrator rights to change."""
    program, args = engine_command(home or os.path.expanduser("~"))
    script = (
        "$ErrorActionPreference = 'Stop';"
        "$u = [Security.Principal.WindowsIdentity]::GetCurrent().Name;"
        "$a = New-ScheduledTaskAction -Execute $env:EDGEHOP_EXE -Argument $env:EDGEHOP_ARGS"
        " -WorkingDirectory (Split-Path $env:EDGEHOP_EXE);"
        "$t = New-ScheduledTaskTrigger -AtLogOn -User $u;"
        "$p = New-ScheduledTaskPrincipal -UserId $u -LogonType Interactive -RunLevel Highest;"
        "$s = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries"
        " -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew;"
        f"Register-ScheduledTask -TaskName '{TASK_NAME}' -Action $a -Trigger $t -Principal $p"
        " -Settings $s -Force | Out-Null"
    ) if on else f"Unregister-ScheduledTask -TaskName '{TASK_NAME}' -Confirm:$false"
    env = dict(os.environ, EDGEHOP_EXE=program, EDGEHOP_ARGS=subprocess.list2cmdline(args))
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                           capture_output=True, text=True, env=env, timeout=60,
                           creationflags=0x08000000)       # no extra console window
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, str(e)
    if r.returncode != 0:
        out = (r.stderr or r.stdout or "").strip()
        return False, out.splitlines()[0] if out else "failed"
    return True, ("EdgeHop will start when you sign in." if on else "Start at sign-in is off.")


def run_autostart_task():
    """Starts the engine through the sign-in task, if there is one. True if it started."""
    try:
        r = subprocess.run(["schtasks", "/Run", "/TN", TASK_NAME], capture_output=True,
                           timeout=15, creationflags=0x08000000)
        return r.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def autostart_enabled():
    try:
        r = subprocess.run(["schtasks", "/Query", "/TN", TASK_NAME], capture_output=True,
                           timeout=15, creationflags=0x08000000)
        return r.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _foreground_blocked():
    """Name of the program in front if Windows will block our input to it, else None.
    Only matters when EdgeHop itself is not running as administrator."""
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None
    pid = W.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    proc = kernel32.OpenProcess(0x1000, False, pid.value)      # query limited information
    if not proc:
        return "a protected window"
    try:
        name = ctypes.create_unicode_buffer(520)
        size = W.DWORD(520)
        label = (os.path.basename(name.value) if kernel32.QueryFullProcessImageNameW(
            proc, 0, name, ctypes.byref(size)) else f"process {pid.value}")
        token = W.HANDLE()
        if not advapi32.OpenProcessToken(proc, 0x0008, ctypes.byref(token)):   # TOKEN_QUERY
            return label
        try:
            elevated, got = W.DWORD(), W.DWORD()
            if advapi32.GetTokenInformation(token, 20, ctypes.byref(elevated), 4,
                                            ctypes.byref(got)):            # TokenElevation
                return label if elevated.value else None
            return None
        finally:
            kernel32.CloseHandle(token)
    finally:
        kernel32.CloseHandle(proc)


# ---------------------------------------------------------------- backend
class Backend:
    def __init__(self):
        self._running = True
        self._admin = is_admin()
        self._next_check = 0.0
        self._warned = None

    def ensure_permissions(self):
        pass

    def prepare(self, role):
        # Clicking into a console window pauses its output; with "quick edit" on, one stray
        # click there used to freeze EdgeHop. Selecting text in the window is turned off.
        h = kernel32.GetStdHandle(ctypes.c_ulong(-10).value)
        mode = W.DWORD()
        if h and kernel32.GetConsoleMode(h, ctypes.byref(mode)):
            kernel32.SetConsoleMode(h, (mode.value & ~0x0040) | 0x0080)
        # Stay smooth while a heavy program (camera, video) keeps the processor busy.
        kernel32.SetPriorityClass(kernel32.GetCurrentProcess(), 0x00008000)   # above normal
        if role == "other":
            self._show_cursor_without_mouse()

    def _show_cursor_without_mouse(self):
        """Windows hides the pointer on a PC with no mouse plugged in. Mouse Keys (an
        accessibility setting) makes it visible; the old setting comes back on exit."""
        if user32.GetSystemMetrics(19):                 # SM_MOUSEPRESENT
            return
        old = MOUSEKEYS(cbSize=ctypes.sizeof(MOUSEKEYS))
        if not user32.SystemParametersInfoW(0x36, old.cbSize, ctypes.byref(old), 0):
            return
        if old.dwFlags & 0x1:                           # already on
            return
        new = MOUSEKEYS.from_buffer_copy(old)
        new.dwFlags |= 0x1 | 0x2                        # on, available
        if user32.SystemParametersInfoW(0x37, new.cbSize, ctypes.byref(new), 0x2):
            _log("no mouse plugged into this PC: Mouse Keys switched on so the pointer shows")
            self._mousekeys_old = old

            def restore(*_):
                user32.SystemParametersInfoW(0x37, old.cbSize, ctypes.byref(old), 0x2)
                return False                            # let Windows go on closing
            atexit.register(restore)
            # Closing the console window skips atexit; this handler still runs then.
            self._close_handler = ctypes.WINFUNCTYPE(W.BOOL, W.DWORD)(restore)
            kernel32.SetConsoleCtrlHandler(self._close_handler, True)

    def bounds(self):
        x, y = user32.GetSystemMetrics(76), user32.GetSystemMetrics(77)
        return (x, y, x + user32.GetSystemMetrics(78), y + user32.GetSystemMetrics(79))

    def screens(self):
        """Every monitor, in real pixels: id, position, size, and which one is the main one."""
        found = []

        def each(monitor, hdc, rect, data):
            info = MONITORINFOEXW(cbSize=ctypes.sizeof(MONITORINFOEXW))
            if user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
                r = info.rcMonitor
                device = info.szDevice.lstrip("\\.") or f"DISPLAY{len(found) + 1}"
                number = "".join(c for c in device if c.isdigit())
                found.append({"id": device, "x": r.left, "y": r.top, "w": r.right - r.left,
                              "h": r.bottom - r.top, "primary": bool(info.dwFlags & 1),
                              "name": f"Display {number}" if number else device})
            return True
        user32.EnumDisplayMonitors(None, None, MONITORENUMPROC(each), 0)
        return found

    def cursor_pos(self):
        p = W.POINT()
        if not user32.GetCursorPos(ctypes.byref(p)):
            raise OSError("no cursor position")
        return p.x, p.y

    def any_button_down(self):
        return any(user32.GetAsyncKeyState(vk) & 0x8000 for vk in BUTTON_VKS)

    # ---- main role
    def grab(self):
        """Park the cursor mid-screen; swallowed moves then read as deltas."""
        user32.SetCursorPos(user32.GetSystemMetrics(0) // 2, user32.GetSystemMetrics(1) // 2)

    def release(self, x, y):
        user32.SetCursorPos(int(x), int(y))

    def stop(self):
        self._running = False

    def capture(self, main):
        def mouse(msg, info):
            if info.flags & 1:                      # injected by software
                return False
            if msg == 0x200:
                here = W.POINT()
                user32.GetCursorPos(ctypes.byref(here))
                return main.on_move(info.pt.x, info.pt.y, info.pt.x - here.x, info.pt.y - here.y)
            if msg in BUTTON_MSGS:
                return main.on_button(*BUTTON_MSGS[msg])
            if msg in (0x20B, 0x20C):
                name = "x1" if (info.mouseData >> 16) == 1 else "x2"
                return main.on_button(name, msg == 0x20B)
            if msg == 0x20A:
                return main.on_scroll(0, _signed_high(info.mouseData) / 120)
            if msg == 0x20E:
                return main.on_scroll(_signed_high(info.mouseData) / 120, 0)
            return False

        def keyboard(msg, info):
            if info.flags & 0x10 or info.scan == 0x21D:     # injected, or AltGr's fake Ctrl
                return False
            name = from_windows(info.vk, bool(info.flags & 1))
            return bool(name) and main.on_key(name, msg in (0x100, 0x104))

        def make(handler, struct):
            def proc(code, wparam, lparam):
                if code == 0:
                    try:
                        if handler(wparam, ctypes.cast(lparam, ctypes.POINTER(struct)).contents):
                            return 1
                    except Exception as e:      # never leave the user locked out
                        _log("input error:", e)
                return user32.CallNextHookEx(None, code, wparam, lparam)
            return HOOKPROC(proc)

        procs = [(14, make(mouse, MSLL)), (13, make(keyboard, KBDLL))]
        module = kernel32.GetModuleHandleW(None)
        hooks = [user32.SetWindowsHookExW(kind, p, module, 0) for kind, p in procs]
        if not all(hooks):
            raise SystemExit(f"Could not install input hooks (error {ctypes.get_last_error()})")
        msg = W.MSG()
        try:
            while self._running:
                user32.MsgWaitForMultipleObjects(0, None, False, 250, 0x04FF)
                while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                    pass
        finally:
            for h in hooks:
                user32.UnhookWindowsHookEx(h)

    # ---- other role
    def _send(self, item):
        user32.SendInput(1, ctypes.byref(item), ctypes.sizeof(INPUT))

    def _check_blocked(self):
        """Windows silently drops input meant for administrator windows unless EdgeHop is
        an administrator too. Say so, instead of looking broken."""
        if self._admin or time.monotonic() < self._next_check:
            return
        self._next_check = time.monotonic() + 2.0
        try:
            blocked = _foreground_blocked()
        except OSError:
            return
        if blocked and blocked != self._warned:
            _log(f"Windows is blocking input to {blocked} because it runs as administrator. "
                 "Restart EdgeHop and answer Yes when Windows asks for permission.")
        self._warned = blocked

    def _mouse(self, flags, dx=0, dy=0, data=0):
        self._send(INPUT(0, _U(mi=MOUSEINPUT(dx, dy, data & 0xFFFFFFFF, flags, 0, 0))))

    def move_to(self, x, y):
        # Windows turns 0..65535 back into pixels by rounding down, so aim at pixel centres.
        left, top, right, bottom = self.bounds()
        ax = min(65535, max(0, int((x - left + 0.5) * 65536 / max(1, right - left))))
        ay = min(65535, max(0, int((y - top + 0.5) * 65536 / max(1, bottom - top))))
        self._mouse(0x0001 | 0x8000 | 0x4000, ax, ay)   # move, absolute, all monitors

    def button(self, name, down):
        if name not in BUTTONS:
            return
        if down:
            self._check_blocked()
        press, release, data = BUTTONS[name]
        self._mouse(press if down else release, data=data)

    def scroll(self, dx, dy):
        if dy:
            self._mouse(0x0800, data=int(round(dy * 120)))
        if dx:
            self._mouse(0x1000, data=int(round(dx * 120)))

    def key(self, name, down):
        _, vk, ext = KEYS.get(name, (None, None, False))
        if vk is None:
            return
        if down:
            self._check_blocked()
        flags = (1 if ext else 0) | (0 if down else 2)
        scan = user32.MapVirtualKeyW(vk, 0)
        self._send(INPUT(1, _U(ki=KEYBDINPUT(vk, scan, flags, 0, 0))))

    # ---- clipboard
    def _open(self):
        for _ in range(10):
            if user32.OpenClipboard(None):
                return
            time.sleep(0.02)
        raise OSError("clipboard is busy")

    def clipboard_get(self):
        self._open()
        try:
            handle = user32.GetClipboardData(13)        # CF_UNICODETEXT
            if not handle or kernel32.GlobalSize(handle) > 4_000_000:   # too big to send
                return ""
            ptr = kernel32.GlobalLock(handle)
            if not ptr:
                return ""
            try:
                return ctypes.wstring_at(ptr).replace("\r\n", "\n")
            finally:
                kernel32.GlobalUnlock(handle)
        finally:
            user32.CloseClipboard()

    def clipboard_stamp(self):
        return user32.GetClipboardSequenceNumber()

    def clipboard_files(self):
        """Files and folders copied in Explorer, or []."""
        if not user32.IsClipboardFormatAvailable(15):     # CF_HDROP
            return []
        self._open()
        try:
            drop = user32.GetClipboardData(15)
            if not drop:
                return []
            paths = []
            for i in range(shell32.DragQueryFileW(drop, 0xFFFFFFFF, None, 0)):
                n = shell32.DragQueryFileW(drop, i, None, 0)
                buf = ctypes.create_unicode_buffer(n + 1)
                shell32.DragQueryFileW(drop, i, buf, n + 1)
                paths.append(buf.value)
            return paths
        finally:
            user32.CloseClipboard()

    def clipboard_set_files(self, paths):
        """Puts files on the clipboard as Explorer does, so Ctrl+V pastes copies."""
        names = "".join(os.path.abspath(p) + "\0" for p in paths) + "\0"
        body = names.encode("utf-16-le")
        header = (20).to_bytes(4, "little") + bytes(12) + (1).to_bytes(4, "little")  # DROPFILES, wide
        handles = [(15, self._global(header + body)),
                   (user32.RegisterClipboardFormatW("Preferred DropEffect"),
                    self._global((1).to_bytes(4, "little")))]        # copy, not move
        try:
            self._open()
        except OSError:
            for _, h in handles:
                kernel32.GlobalFree(h)
            raise
        try:
            user32.EmptyClipboard()
            for fmt, h in handles:
                if not user32.SetClipboardData(fmt, h):
                    kernel32.GlobalFree(h)
        finally:
            user32.CloseClipboard()

    def _global(self, data):
        handle = kernel32.GlobalAlloc(0x42, len(data))       # moveable, zeroed
        if not handle:
            raise OSError("out of memory")
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            kernel32.GlobalFree(handle)
            raise OSError("out of memory")
        ctypes.memmove(ptr, data, len(data))
        kernel32.GlobalUnlock(handle)
        return handle

    def clipboard_set(self, text):
        data = ctypes.create_unicode_buffer(text.replace("\r\n", "\n").replace("\n", "\r\n"))
        handle = kernel32.GlobalAlloc(2, ctypes.sizeof(data))       # GMEM_MOVEABLE
        if not handle:
            raise OSError("out of memory")
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            kernel32.GlobalFree(handle)
            raise OSError("out of memory")
        ctypes.memmove(ptr, data, ctypes.sizeof(data))
        kernel32.GlobalUnlock(handle)
        try:
            self._open()
        except OSError:
            kernel32.GlobalFree(handle)
            raise
        try:
            user32.EmptyClipboard()
            if not user32.SetClipboardData(13, handle):
                kernel32.GlobalFree(handle)            # still ours if Windows refused it
                raise OSError("clipboard refused the text")
        finally:
            user32.CloseClipboard()
