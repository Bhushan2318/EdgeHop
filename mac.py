"""macOS input capture and injection (Quartz)."""
import os, subprocess, time

import Quartz as Q

from keys import KEYS, FROM_MAC

# Device-specific modifier bits, and the generic flag each one implies.
MODS = {"ctrl_l": (0x1, Q.kCGEventFlagMaskControl), "ctrl_r": (0x2000, Q.kCGEventFlagMaskControl),
        "shift_l": (0x2, Q.kCGEventFlagMaskShift), "shift_r": (0x4, Q.kCGEventFlagMaskShift),
        "alt_l": (0x20, Q.kCGEventFlagMaskAlternate), "alt_r": (0x40, Q.kCGEventFlagMaskAlternate),
        "cmd_l": (0x8, Q.kCGEventFlagMaskCommand), "cmd_r": (0x10, Q.kCGEventFlagMaskCommand)}
BUTTONS = {"left": 0, "right": 1, "middle": 2, "x1": 3, "x2": 4}
BUTTON_NAMES = {v: k for k, v in BUTTONS.items()}
UTF8 = dict(os.environ, LC_CTYPE="UTF-8")


class Backend:
    def __init__(self):
        self._down_buttons, self._mods = set(), set()
        self._pos = (0, 0)
        self._scroll = [0.0, 0.0]
        self._click = (None, 0.0, (0, 0), 0)        # button, time, position, count
        self._running = True
        self._tap = None
        self._skip_move = False
        self._bounds, self._bounds_at = None, 0.0
        self._activity = None
        self.wait = None          # set by the menu bar icon: how to wait for events

    def prepare(self, role):
        """Keep macOS from throttling EdgeHop (App Nap) while it runs in the background."""
        try:
            from Foundation import NSProcessInfo
            # user initiated, still allowing idle sleep (0x00EFFFFF) + latency critical
            options = 0x00EFFFFF | 0xFF00000000
            self._activity = NSProcessInfo.processInfo().beginActivityWithOptions_reason_(
                options, "EdgeHop forwards keyboard and mouse input")
        except Exception:
            self._activity = None

    def screens(self):
        """Every display, in points: id, position, size, and which one is the main one."""
        _, ids, count = Q.CGGetActiveDisplayList(16, None, None)
        main_id, found, seen = Q.CGMainDisplayID(), [], {}
        for d in ids[:count]:
            r = Q.CGDisplayBounds(d)
            builtin = bool(Q.CGDisplayIsBuiltin(d))
            sid = "builtin" if builtin else "{}-{}-{}".format(
                Q.CGDisplayVendorNumber(d), Q.CGDisplayModelNumber(d), Q.CGDisplaySerialNumber(d))
            seen[sid] = seen.get(sid, 0) + 1
            if seen[sid] > 1:                       # two identical monitors
                sid = f"{sid}-{seen[sid]}"
            found.append({"id": sid, "x": int(r.origin.x), "y": int(r.origin.y),
                          "w": int(r.size.width), "h": int(r.size.height),
                          "primary": d == main_id,
                          "name": "Built-in display" if builtin else "Display"})
        return found

    def cursor_pos(self):
        p = Q.CGEventGetLocation(Q.CGEventCreate(None))
        self._pos = (p.x, p.y)          # clicks and drag deltas start from here
        return p.x, p.y

    def any_button_down(self):
        state = Q.kCGEventSourceStateCombinedSessionState
        return any(Q.CGEventSourceButtonState(state, b) for b in BUTTONS.values())

    def ensure_permissions(self):
        ok = Q.CGPreflightPostEventAccess() and Q.CGPreflightListenEventAccess()
        if not ok:
            Q.CGRequestPostEventAccess()
            Q.CGRequestListenEventAccess()
            raise PermissionError(
                "macOS needs permission. In System Settings > Privacy & Security, switch "
                "EdgeHop ON under both Accessibility and Input Monitoring, then press Try again. "
                "If it is already on, switch it off and on again.")

    def bounds(self):
        """All displays together. Asked on every mouse move, so kept for half a second."""
        now = time.monotonic()
        if self._bounds and now - self._bounds_at < 0.5:
            return self._bounds
        _, ids, count = Q.CGGetActiveDisplayList(16, None, None)
        rects = [Q.CGDisplayBounds(d) for d in ids[:count]]
        if not rects:
            return self._bounds or (0, 0, 1440, 900)
        self._bounds = (min(r.origin.x for r in rects), min(r.origin.y for r in rects),
                        max(r.origin.x + r.size.width for r in rects),
                        max(r.origin.y + r.size.height for r in rects))
        self._bounds_at = now
        return self._bounds

    # ---- main role
    def grab(self):
        """Freeze the local cursor; mouse deltas keep arriving."""
        main = Q.CGDisplayBounds(Q.CGMainDisplayID())
        Q.CGWarpMouseCursorPosition((main.size.width / 2, main.size.height / 2))
        Q.CGAssociateMouseAndMouseCursorPosition(False)
        self._skip_move = True      # first delta can include the jump we just made

    def release(self, x, y):
        Q.CGWarpMouseCursorPosition((x, y))
        Q.CGAssociateMouseAndMouseCursorPosition(True)

    def stop(self):
        self._running = False

    def capture(self, main):
        moves = (Q.kCGEventMouseMoved, Q.kCGEventLeftMouseDragged,
                 Q.kCGEventRightMouseDragged, Q.kCGEventOtherMouseDragged)
        downs = (Q.kCGEventLeftMouseDown, Q.kCGEventRightMouseDown, Q.kCGEventOtherMouseDown)
        ups = (Q.kCGEventLeftMouseUp, Q.kCGEventRightMouseUp, Q.kCGEventOtherMouseUp)
        wanted = moves + downs + ups + (Q.kCGEventScrollWheel, Q.kCGEventKeyDown,
                                        Q.kCGEventKeyUp, Q.kCGEventFlagsChanged)

        def handle(etype, ev):
            field = Q.CGEventGetIntegerValueField
            if etype in moves:
                if self._skip_move:
                    self._skip_move = False
                    return True
                p = Q.CGEventGetLocation(ev)
                return main.on_move(p.x, p.y, field(ev, Q.kCGMouseEventDeltaX),
                                    field(ev, Q.kCGMouseEventDeltaY))
            if etype in downs or etype in ups:
                name = BUTTON_NAMES.get(field(ev, Q.kCGMouseEventButtonNumber))
                return bool(name) and main.on_button(name, etype in downs)
            if etype == Q.kCGEventScrollWheel:
                line = Q.CGEventGetDoubleValueField
                return main.on_scroll(-line(ev, Q.kCGScrollWheelEventFixedPtDeltaAxis2),
                                      line(ev, Q.kCGScrollWheelEventFixedPtDeltaAxis1))
            name = FROM_MAC.get(field(ev, Q.kCGKeyboardEventKeycode))
            if not name:
                return False
            if etype == Q.kCGEventFlagsChanged:
                if name == "capslock":
                    swallow = main.on_key(name, True)
                    main.on_key(name, False)
                    return swallow
                if name not in MODS:
                    return False
                return main.on_key(name, bool(Q.CGEventGetFlags(ev) & MODS[name][0]))
            return main.on_key(name, etype == Q.kCGEventKeyDown)

        def callback(proxy, etype, ev, refcon):
            if etype in (Q.kCGEventTapDisabledByTimeout, Q.kCGEventTapDisabledByUserInput):
                Q.CGEventTapEnable(self._tap, True)
                return ev
            try:
                return None if handle(etype, ev) else ev
            except Exception as e:          # never leave the user locked out
                import core
                core.log("input error:", e)
                Q.CGAssociateMouseAndMouseCursorPosition(True)
                return ev

        mask = 0
        for t in wanted:
            mask |= Q.CGEventMaskBit(t)
        self._tap = Q.CGEventTapCreate(Q.kCGSessionEventTap, Q.kCGHeadInsertEventTap,
                                       Q.kCGEventTapOptionDefault, mask, callback, None)
        if not self._tap:
            raise PermissionError("Could not capture input. In System Settings > Privacy & Security, "
                                  "switch EdgeHop off and on again under Accessibility and Input "
                                  "Monitoring, then press Try again.")
        source = Q.CFMachPortCreateRunLoopSource(None, self._tap, 0)
        Q.CFRunLoopAddSource(Q.CFRunLoopGetCurrent(), source, Q.kCFRunLoopCommonModes)
        Q.CGEventTapEnable(self._tap, True)
        try:
            while self._running:
                if self.wait:
                    self.wait(0.25)
                else:
                    Q.CFRunLoopRunInMode(Q.kCFRunLoopDefaultMode, 0.25, False)
        finally:
            Q.CGAssociateMouseAndMouseCursorPosition(True)

    # ---- other role
    def _post(self, ev):
        # keep the flags macOS itself puts on arrow and function keys
        flags = Q.CGEventGetFlags(ev) & (Q.kCGEventFlagMaskNumericPad | Q.kCGEventFlagMaskSecondaryFn)
        for m in self._mods:
            flags |= MODS[m][0] | MODS[m][1]
        Q.CGEventSetFlags(ev, flags)
        Q.CGEventPost(Q.kCGHIDEventTap, ev)

    def move_to(self, x, y):
        dx, dy = x - self._pos[0], y - self._pos[1]
        self._pos = (x, y)
        if "left" in self._down_buttons:
            etype, button = Q.kCGEventLeftMouseDragged, 0
        elif "right" in self._down_buttons:
            etype, button = Q.kCGEventRightMouseDragged, 1
        elif self._down_buttons:
            etype, button = Q.kCGEventOtherMouseDragged, 2
        else:
            etype, button = Q.kCGEventMouseMoved, 0
        ev = Q.CGEventCreateMouseEvent(None, etype, (x, y), button)
        Q.CGEventSetIntegerValueField(ev, Q.kCGMouseEventDeltaX, int(dx))
        Q.CGEventSetIntegerValueField(ev, Q.kCGMouseEventDeltaY, int(dy))
        self._post(ev)

    def button(self, name, down):
        number = BUTTONS.get(name)
        if number is None:
            return
        if number == 0:
            etype = Q.kCGEventLeftMouseDown if down else Q.kCGEventLeftMouseUp
        elif number == 1:
            etype = Q.kCGEventRightMouseDown if down else Q.kCGEventRightMouseUp
        else:
            etype = Q.kCGEventOtherMouseDown if down else Q.kCGEventOtherMouseUp
        last, when, pos, count = self._click
        if down:                                  # so double and triple clicks work
            near = abs(pos[0] - self._pos[0]) < 5 and abs(pos[1] - self._pos[1]) < 5
            count = count + 1 if last == name and near and time.time() - when < 0.5 else 1
            self._click = (name, time.time(), self._pos, count)
            self._down_buttons.add(name)
        else:
            self._down_buttons.discard(name)
        ev = Q.CGEventCreateMouseEvent(None, etype, self._pos, number)
        Q.CGEventSetIntegerValueField(ev, Q.kCGMouseEventClickState, max(1, count))
        self._post(ev)

    def scroll(self, dx, dy):
        self._scroll[0] += -dx * 40
        self._scroll[1] += dy * 40
        h, v = int(self._scroll[0]), int(self._scroll[1])
        self._scroll[0] -= h
        self._scroll[1] -= v
        if h or v:
            self._post(Q.CGEventCreateScrollWheelEvent(None, Q.kCGScrollEventUnitPixel, 2, v, h))

    def key(self, name, down):
        code = KEYS.get(name, (None,))[0]
        if code is None:
            return
        if name in MODS:
            (self._mods.add if down else self._mods.discard)(name)
        self._post(Q.CGEventCreateKeyboardEvent(None, code, down))

    # ---- clipboard
    def clipboard_get(self):
        return subprocess.run(["pbpaste"], capture_output=True, env=UTF8,
                              timeout=2).stdout.decode("utf-8", "replace")

    def clipboard_stamp(self):
        from AppKit import NSPasteboard
        return int(NSPasteboard.generalPasteboard().changeCount())

    def clipboard_files(self):
        """Files and folders copied in Finder, or []."""
        from AppKit import NSPasteboard, NSURL, NSPasteboardURLReadingFileURLsOnlyKey
        urls = NSPasteboard.generalPasteboard().readObjectsForClasses_options_(
            [NSURL], {NSPasteboardURLReadingFileURLsOnlyKey: True}) or []
        return [str(u.path()) for u in urls]

    def clipboard_set_files(self, paths):
        """Puts files on the clipboard as Finder does, so Cmd+V pastes copies."""
        from AppKit import NSPasteboard, NSURL
        pb = NSPasteboard.generalPasteboard()
        pb.clearContents()
        if not pb.writeObjects_([NSURL.fileURLWithPath_(p) for p in paths]):
            raise OSError("the clipboard refused the files")

    def clipboard_set(self, text):
        subprocess.run(["pbcopy"], input=text.encode(), env=UTF8, timeout=2)
