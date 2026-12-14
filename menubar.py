"""The EdgeHop icon in the macOS menu bar, shown by the background program while it runs.

macOS only delivers menu clicks to a program that handles application events, so the
background program waits for input through NSApplication instead of the bare run loop.
The keyboard and mouse tap is served by the same wait, also while the menu is open.
"""
import threading, time

import objc
from AppKit import (NSApplication, NSEventMaskAny, NSImage, NSMenu, NSMenuItem,
                    NSStatusBar, NSVariableStatusItemLength)
from Foundation import NSDate, NSDefaultRunLoopMode, NSObject

import core

ACCESSORY = 1       # no Dock icon, no menu of its own at the top left


class EdgeHopMenuTarget(NSObject):
    """Receives the menu clicks, and "open EdgeHop" while only this program is running."""

    def openApp_(self, sender):
        self.actions["open"]()

    def switchComputer_(self, sender):
        self.actions["switch"]()

    def arrangeScreens_(self, sender):
        self.actions["arrange"]()

    def stopEdgeHop_(self, sender):
        self.actions["stop"]()

    def applicationShouldHandleReopen_hasVisibleWindows_(self, app, visible):
        self.actions["open"]()      # macOS asks this program instead of starting a new one
        return False


class MenuBar:
    def __init__(self, engine, open_app, stop):
        self.engine, self.open_app = engine, open_app
        self.app = NSApplication.sharedApplication()
        self.app.setActivationPolicy_(ACCESSORY)
        self.target = EdgeHopMenuTarget.alloc().init()
        self.target.actions = {"open": self._safely(open_app), "stop": self._safely(stop),
                               "switch": self._safely(lambda: engine.toggle()),
                               "arrange": self._safely(lambda: engine.open_layout())}
        self.app.setDelegate_(self.target)
        self.app.finishLaunching()

        self.item = NSStatusBar.systemStatusBar().statusItemWithLength_(NSVariableStatusItemLength)
        menu = NSMenu.alloc().init()
        menu.setAutoenablesItems_(False)
        self.status = self._add(menu, "Starting…", None)
        self.status.setEnabled_(False)
        menu.addItem_(NSMenuItem.separatorItem())
        self._add(menu, "Open EdgeHop", "openApp:")
        self.switch = None
        if hasattr(engine, "toggle"):       # only the computer with the keyboard can switch
            self.switch = self._add(menu, "Switch computer", "switchComputer:")
        self._add(menu, "Arrange screens…", "arrangeScreens:")
        menu.addItem_(NSMenuItem.separatorItem())
        self._add(menu, "Stop EdgeHop", "stopEdgeHop:")
        self.item.setMenu_(menu)

        image = None
        try:
            image = NSImage.imageWithSystemSymbolName_accessibilityDescription_(
                "rectangle.on.rectangle", "EdgeHop")
        except AttributeError:              # macOS 10 has no system symbols
            pass
        if image is not None:
            image.setTemplate_(True)        # black or white to match the menu bar
            self.item.button().setImage_(image)
        else:
            self.item.button().setTitle_("EdgeHop")
        self._shown_at, self._shown = 0.0, None
        self.refresh()

    def _add(self, menu, title, action):
        item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, action, "")
        if action:
            item.setTarget_(self.target)
        menu.addItem_(item)
        return item

    def _safely(self, work):
        def run():
            try:
                work()
            except Exception as e:          # a menu click must never end the program
                core.log("menu:", e)
        return run

    def refresh(self):
        sender = self.engine._current_sender()
        connected = bool(sender and sender.alive)
        desk = self.engine.desk
        name = desk.state().get("names", {}).get(desk.peer_role, "") if connected else ""
        state = (connected, name)
        if state == self._shown:
            return
        self._shown = state
        self.status.setTitle_(f"Connected to {name or 'the other computer'}" if connected
                              else "Waiting for the other computer")
        if self.switch is not None:
            self.switch.setEnabled_(connected)
        self.item.button().setAppearsDisabled_(not connected)    # greyed out until linked

    def wait(self, seconds):
        """Handles menu clicks and input for up to `seconds`."""
        with objc.autorelease_pool():
            event = self.app.nextEventMatchingMask_untilDate_inMode_dequeue_(
                NSEventMaskAny, NSDate.dateWithTimeIntervalSinceNow_(seconds),
                NSDefaultRunLoopMode, True)
            if event is not None:
                self.app.sendEvent_(event)
            if time.monotonic() - self._shown_at >= 0.5:
                self._shown_at = time.monotonic()
                try:
                    self.refresh()
                except Exception as e:
                    core.log("menu:", e)


def run(engine, backend, open_app, stop):
    """Runs the engine with the menu bar icon. Without the icon if it cannot be made."""
    try:
        bar = MenuBar(engine, open_app, stop)
    except Exception as e:
        core.log("no menu bar icon:", e)
        engine.run()
        return
    if hasattr(engine, "toggle"):           # keyboard computer: the input loop does the waiting
        backend.wait = bar.wait
        engine.run()
        return
    worker = threading.Thread(target=engine.run, daemon=True, name="engine")
    worker.start()
    while worker.is_alive():
        bar.wait(0.25)
