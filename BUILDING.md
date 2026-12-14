# Building and releasing EdgeHop

Customers get installers that need no Python. Python is needed only on the computer that
builds them. Change the version in one place: `__version__` in `edgehop.py`.

## Windows installer (build on Windows)
Once: install Python 3.10+ and Inno Setup 6 (`winget install --id JRSoftware.InnoSetup -e --scope user`).

    powershell -ExecutionPolicy Bypass -File packaging\windows\build.ps1

Result: `dist\EdgeHop-Setup-<version>.exe`. The installer adds a firewall rule for home and
office networks, an optional start-at-sign-in task (runs as administrator without a prompt),
Start menu entries and an uninstaller that removes all of it.

## Mac disk image (build on a Mac)
Once: install Python 3.10+ from python.org.

    bash packaging/mac/build-mac.sh

Result: `dist/EdgeHop-<version>-mac-<arm64|x86_64>.dmg`. It runs only on Macs with the same
processor type as the Mac that built it; build on an Apple-silicon Mac and an Intel Mac to
cover both.

## Running from source (development)
- Windows: double-click `start-windows.bat`.
- Mac: in Terminal type `bash ` (with a space), drag `start-mac.command` in, press Enter.

Tests: `python test_link.py` (two-computer simulation, safe to run anywhere).

## Before selling
- **Code signing.** Unsigned, Windows SmartScreen warns "Windows protected your PC" and
  macOS refuses a double-click (customers must right-click > Open). Buy a Windows code
  signing certificate and join the Apple Developer Program, then sign (and on the Mac,
  notarise) the builds. Programs that read the keyboard are also more likely to be flagged
  by antivirus software when unsigned.
- **Licence check / payment**, and a tray icon instead of the console window.

## 1.2.0
EdgeHop is a window plus a background program (`--engine`); neither needs a console.
`packaging/windows/portable.py` makes a ready-to-run Windows folder (own Python, nothing to
build on the PC) from a python-build-standalone archive and the Windows wheels of `cryptography`.
