#!/bin/bash
# Double-click to run EdgeHop from this folder (needs Python 3; the screen layout window
# needs a Python with Tk 8.6+, such as the one from python.org).
cd "$(dirname "$0")" || exit 1

has_tk() { "$1" -c "import sys, tkinter; sys.exit(0 if tkinter.TkVersion >= 8.6 else 1)" 2>/dev/null; }
pick_python() {     # a Python with a working Tk first, then any Python 3
    for p in "${EDGEHOP_PYTHON:-}" /Library/Frameworks/Python.framework/Versions/Current/bin/python3 \
             python3.13 python3.12 python3.11 python3.10 python3 /opt/homebrew/bin/python3 /usr/local/bin/python3; do
        [ -n "$p" ] && command -v "$p" >/dev/null 2>&1 && has_tk "$p" && { echo "$p"; return; }
    done
    command -v python3
}

PY=$(pick_python)
if [ -z "$PY" ]; then echo "Install Python 3 from python.org first."; read -r; exit 1; fi
if [ -x .venv/bin/python ] && ! has_tk .venv/bin/python && has_tk "$PY"; then
    echo "Setting EdgeHop up again with a Python that can show the screen layout window..."
    rm -rf .venv
fi
[ -x .venv/bin/python ] || "$PY" -m venv .venv || exit 1
.venv/bin/python -c "import cryptography, Quartz, AppKit" 2>/dev/null || .venv/bin/python -m pip install -r requirements.txt || exit 1
has_tk .venv/bin/python || echo "Note: the screen layout window needs Python from python.org (this Python has no Tk). Everything else works."
nohup .venv/bin/python edgehop.py "$@" >/dev/null 2>&1 &
echo "EdgeHop is open. You can close this window."
