#!/bin/bash
# Builds dist/EdgeHop-<version>-mac-<arm64|x86_64>.dmg: EdgeHop for Macs without Python.
# Run on a Mac (Apple builds can only be made on a Mac):   bash packaging/mac/build-mac.sh
# Needs, on the building Mac only: Python 3.10+ from python.org, and internet the first time.
# The result runs on Macs with the same kind of processor as the one that built it
# (Apple silicon = arm64, Intel = x86_64); build on each kind to support both.
set -euo pipefail
cd "$(dirname "$0")/../.."
ROOT="$PWD"
VERSION=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' edgehop.py)
ARCH=$(uname -m)
[ -n "$VERSION" ] || { echo "No __version__ in edgehop.py"; exit 1; }
echo "Building EdgeHop $VERSION for $ARCH"

# 1. A separate Python environment just for building, from a Python whose Tk works
#    (the screen layout window is built from it; Homebrew's Python has no Tk unless
#    python-tk is installed, and Apple's old Tk 8.5 crashes on recent macOS).
has_tk() { "$1" -c "import sys, tkinter; sys.exit(0 if tkinter.TkVersion >= 8.6 else 1)" 2>/dev/null; }
PY=""
for p in "${EDGEHOP_PYTHON:-}" /Library/Frameworks/Python.framework/Versions/Current/bin/python3 \
         python3.13 python3.12 python3.11 python3.10 python3 /opt/homebrew/bin/python3 /usr/local/bin/python3; do
    if [ -n "$p" ] && command -v "$p" >/dev/null 2>&1 && has_tk "$p"; then PY="$p"; break; fi
done
[ -n "$PY" ] || { echo "No Python with Tk 8.6+ found. Install Python 3.10+ from python.org (or: brew install python-tk), then run this again."; exit 1; }
echo "Building with $PY ($("$PY" --version))"
VENV="$ROOT/build/venv-mac"
if [ -x "$VENV/bin/python" ] && ! has_tk "$VENV/bin/python"; then rm -rf "$VENV"; fi
[ -x "$VENV/bin/python" ] || "$PY" -m venv "$VENV"
"$VENV/bin/python" -m pip install -q --disable-pip-version-check -r requirements.txt "pyinstaller>=6.10" pillow

# 2. EdgeHop.app, with everything it needs, Python included. No Terminal window.
rm -rf "$ROOT/build/dist-mac" "$ROOT/build/dmg"
"$VENV/bin/python" -m PyInstaller --noconfirm --clean --windowed --name EdgeHop \
    --osx-bundle-identifier in.edgehop.app --icon "$ROOT/packaging/icon.png" \
    --add-data "$ROOT/packaging/icon.png:packaging" --exclude-module win --exclude-module tray_win \
    --distpath "$ROOT/build/dist-mac" --workpath "$ROOT/build/work-mac" \
    --specpath "$ROOT/build" edgehop.py
BUNDLE="$ROOT/build/dist-mac/EdgeHop.app"
plutil -replace CFBundleShortVersionString -string "$VERSION" "$BUNDLE/Contents/Info.plist"
plutil -replace CFBundleVersion -string "$VERSION" "$BUNDLE/Contents/Info.plist"
codesign --force --deep --sign - "$BUNDLE"

# 3. Quick check that it starts without Python
OUT=$("$BUNDLE/Contents/MacOS/EdgeHop" --version)
[ "$OUT" = "EdgeHop $VERSION" ] || { echo "The built program did not start: $OUT"; exit 1; }
echo "Program starts: $OUT"
find "$BUNDLE" -name "_tkinter*" | grep -q . \
    || { echo "Tk was not included: the window would not open."; exit 1; }
echo "Window support included"

# 4. The disk image: drag EdgeHop into Applications
mkdir -p "$ROOT/build/dmg" "$ROOT/dist"
cp -R "$BUNDLE" "$ROOT/build/dmg/EdgeHop.app"
ln -s /Applications "$ROOT/build/dmg/Applications"
DMG="$ROOT/dist/EdgeHop-$VERSION-mac-$ARCH.dmg"
rm -f "$DMG"
hdiutil create -quiet -volname "EdgeHop $VERSION" -srcfolder "$ROOT/build/dmg" -ov -format UDZO "$DMG"
echo "Done: $DMG"
