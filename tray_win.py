"""EdgeHop's icon by the Windows clock (the notification area), with no extra packages.

The background program shows it while it runs: hovering shows the status, clicking opens
EdgeHop's window, right-clicking gives a short menu. It runs on a thread of its own.

    import tray_win
    tray_win.start(status, [("Open EdgeHop", open_window), None, ("Stop EdgeHop", stop)],
                   icon_path, on_click=open_window)

`status()` returns the text for the tooltip and the menu's first line; None in the list is
a separator. Each action runs on its own thread, so a slow one never freezes the icon.
"""
import atexit, ctypes, os, threading
from ctypes import wintypes as W

user32 = ctypes.WinDLL("user32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM)


class WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", W.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", W.HINSTANCE), ("hIcon", W.HICON),
                ("hCursor", W.HANDLE), ("hbrBackground", W.HBRUSH),
                ("lpszMenuName", W.LPCWSTR), ("lpszClassName", W.LPCWSTR)]


class GUID(ctypes.Structure):
    _fields_ = [("a", W.DWORD), ("b", W.WORD), ("c", W.WORD), ("d", ctypes.c_ubyte * 8)]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [("cbSize", W.DWORD), ("hWnd", W.HWND), ("uID", W.UINT), ("uFlags", W.UINT),
                ("uCallbackMessage", W.UINT), ("hIcon", W.HICON), ("szTip", W.WCHAR * 128),
                ("dwState", W.DWORD), ("dwStateMask", W.DWORD), ("szInfo", W.WCHAR * 256),
                ("uVersion", W.UINT), ("szInfoTitle", W.WCHAR * 64), ("dwInfoFlags", W.DWORD),
                ("guidItem", GUID), ("hBalloonIcon", W.HICON)]


def _sig(fn, res, *args):
    fn.restype, fn.argtypes = res, list(args)


_sig(user32.DefWindowProcW, LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
_sig(user32.RegisterClassW, W.ATOM, ctypes.POINTER(WNDCLASSW))
_sig(user32.CreateWindowExW, W.HWND, W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD, ctypes.c_int,
     ctypes.c_int, ctypes.c_int, ctypes.c_int, W.HWND, W.HMENU, W.HINSTANCE, W.LPVOID)
_sig(user32.DestroyWindow, W.BOOL, W.HWND)
_sig(user32.GetMessageW, W.BOOL, ctypes.POINTER(W.MSG), W.HWND, W.UINT, W.UINT)
_sig(user32.TranslateMessage, W.BOOL, ctypes.POINTER(W.MSG))
_sig(user32.DispatchMessageW, LRESULT, ctypes.POINTER(W.MSG))
_sig(user32.PostMessageW, W.BOOL, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
_sig(user32.PostQuitMessage, None, ctypes.c_int)
_sig(user32.RegisterWindowMessageW, W.UINT, W.LPCWSTR)
_sig(user32.ChangeWindowMessageFilterEx, W.BOOL, W.HWND, W.UINT, W.DWORD, W.LPVOID)
_sig(user32.LoadImageW, W.HANDLE, W.HINSTANCE, W.LPCWSTR, W.UINT, ctypes.c_int, ctypes.c_int,
     W.UINT)
_sig(user32.LoadIconW, W.HICON, W.HINSTANCE, W.LPVOID)
_sig(user32.GetSystemMetrics, ctypes.c_int, ctypes.c_int)
_sig(user32.CreatePopupMenu, W.HMENU)
_sig(user32.AppendMenuW, W.BOOL, W.HMENU, W.UINT, ctypes.c_size_t, W.LPCWSTR)
_sig(user32.TrackPopupMenu, W.BOOL, W.HMENU, W.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int,
     W.HWND, W.LPVOID)
_sig(user32.DestroyMenu, W.BOOL, W.HMENU)
_sig(user32.GetCursorPos, W.BOOL, ctypes.POINTER(W.POINT))
_sig(user32.SetForegroundWindow, W.BOOL, W.HWND)
_sig(user32.SetTimer, ctypes.c_size_t, W.HWND, ctypes.c_size_t, W.UINT, W.LPVOID)
_sig(user32.AllowSetForegroundWindow, W.BOOL, W.DWORD)
_sig(shell32.Shell_NotifyIconW, W.BOOL, W.DWORD, ctypes.POINTER(NOTIFYICONDATAW))
_sig(kernel32.GetModuleHandleW, W.HMODULE, W.LPCWSTR)

WM_DESTROY, WM_CLOSE, WM_TIMER, WM_NULL = 0x0002, 0x0010, 0x0113, 0x0000
WM_LBUTTONUP, WM_RBUTTONUP, WM_CONTEXTMENU = 0x0202, 0x0205, 0x007B
CALLBACK = 0x8000 + 1                       # WM_APP + 1: news from the icon
NIM_ADD, NIM_MODIFY, NIM_DELETE = 0, 1, 2
NIF_MESSAGE, NIF_ICON, NIF_TIP = 1, 2, 4
MF_STRING, MF_GRAYED, MF_SEPARATOR = 0x0, 0x1, 0x800
TPM_RIGHTBUTTON, TPM_RETURNCMD, TPM_NONOTIFY = 0x2, 0x100, 0x80
MSGFLT_ALLOW = 1


class Tray:
    def __init__(self, status, actions, icon_path=None, on_click=None):
        self.status, self.actions, self.icon_path = status, actions, icon_path
        self.on_click = on_click
        self.hwnd = None
        self.tip = None
        self.ready = threading.Event()
        self.ok = False
        self._proc = WNDPROC(self._wndproc)        # kept alive: Windows calls it

    # ---------------------------------------------------------------- the icon
    def _data(self):
        d = NOTIFYICONDATAW()
        d.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        d.hWnd, d.uID = self.hwnd, 1
        return d

    def _load_icon(self):
        size = user32.GetSystemMetrics(49)          # SM_CXSMICON
        if self.icon_path and os.path.isfile(self.icon_path):
            h = user32.LoadImageW(None, self.icon_path, 1, size, size, 0x10)   # from file
            if h:
                return h
        return user32.LoadIconW(None, ctypes.c_void_p(32512))                # IDI_APPLICATION

    def _add(self):
        d = self._data()
        d.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        d.uCallbackMessage = CALLBACK
        d.hIcon = self._icon
        d.szTip = self._tip_text()[:127]
        return bool(shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(d)))

    def _tip_text(self):
        try:
            text = "EdgeHop - " + str(self.status())
        except Exception:
            text = "EdgeHop"
        self.tip = text
        return text

    def _refresh(self):
        old = self.tip
        text = self._tip_text()
        if text != old:
            d = self._data()
            d.uFlags = NIF_TIP
            d.szTip = text[:127]
            shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(d))

    def remove(self):
        if self.hwnd:
            shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self._data()))

    # ---------------------------------------------------------------- the menu
    def _menu(self):
        menu = user32.CreatePopupMenu()
        user32.AppendMenuW(menu, MF_STRING | MF_GRAYED, 1, self._tip_text())
        user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
        for i, item in enumerate(self.actions):
            if item is None:
                user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
            else:
                user32.AppendMenuW(menu, MF_STRING, 100 + i, item[0])
        here = W.POINT()
        user32.GetCursorPos(ctypes.byref(here))
        user32.SetForegroundWindow(self.hwnd)       # so the menu closes on a click elsewhere
        chosen = user32.TrackPopupMenu(menu, TPM_RIGHTBUTTON | TPM_RETURNCMD | TPM_NONOTIFY,
                                       here.x, here.y, 0, self.hwnd, None)
        user32.PostMessageW(self.hwnd, WM_NULL, 0, 0)
        user32.DestroyMenu(menu)
        if chosen >= 100 and self.actions[chosen - 100]:
            self._do(self.actions[chosen - 100][1])

    @staticmethod
    def _do(action):
        # A click on the icon lets this program bring a window to the front; pass that on
        # to the window it opens (a separate program), or Windows keeps it behind.
        user32.AllowSetForegroundWindow(0xFFFFFFFF)            # ASFW_ANY
        threading.Thread(target=action, daemon=True, name="tray-action").start()

    # ---------------------------------------------------------------- the window behind it
    def _wndproc(self, hwnd, msg, wparam, lparam):
        try:
            if msg == CALLBACK:
                event = lparam & 0xFFFF
                if event in (WM_RBUTTONUP, WM_CONTEXTMENU):
                    self._menu()
                elif event == WM_LBUTTONUP and self.on_click:
                    self._do(self.on_click)
                return 0
            if msg == self._taskbar_created:        # Explorer restarted: show it again
                self._add()
                return 0
            if msg == WM_TIMER:
                self._refresh()
                return 0
            if msg == WM_CLOSE:
                self.remove()
                user32.DestroyWindow(hwnd)
                return 0
            if msg == WM_DESTROY:
                user32.PostQuitMessage(0)
                return 0
        except Exception:
            pass                                    # the icon must never take EdgeHop down
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def run(self):
        try:
            inst = kernel32.GetModuleHandleW(None)
            wc = WNDCLASSW()
            wc.lpfnWndProc, wc.hInstance = self._proc, inst
            wc.lpszClassName = "EdgeHopTray"
            user32.RegisterClassW(ctypes.byref(wc))     # fails harmlessly if registered
            self.hwnd = user32.CreateWindowExW(0, "EdgeHopTray", "EdgeHop", 0, 0, 0, 0, 0,
                                               None, None, inst, None)
            if not self.hwnd:
                return
            self._taskbar_created = user32.RegisterWindowMessageW("TaskbarCreated")
            # EdgeHop runs as administrator; Explorer does not. Without this, Windows drops
            # Explorer's clicks on the icon before they reach an administrator program.
            for m in (CALLBACK, self._taskbar_created):
                user32.ChangeWindowMessageFilterEx(self.hwnd, m, MSGFLT_ALLOW, None)
            self._icon = self._load_icon()
            self.ok = self._add()
            atexit.register(self.remove)
            user32.SetTimer(self.hwnd, 1, 2000, None)  # the status in the tooltip
        finally:
            self.ready.set()
        msg = W.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    def close(self):
        if self.hwnd:
            user32.PostMessageW(self.hwnd, WM_CLOSE, 0, 0)


def start(status, actions, icon_path=None, on_click=None):
    """Shows the icon from a thread of its own. Returns the Tray (its .ok says if it shows)."""
    tray = Tray(status, actions, icon_path, on_click)
    threading.Thread(target=tray.run, daemon=True, name="tray").start()
    tray.ready.wait(5)
    return tray
