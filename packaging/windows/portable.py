"""Makes EdgeHop-<version>-Windows.zip: unzip on the PC, double-click "Install EdgeHop.bat".

    python portable.py <python-build-standalone windows .tar.gz> <folder with win_amd64 wheels> <out folder>
"""
import re, shutil, sys, tarfile, tempfile, zipfile
from pathlib import Path

root = Path(__file__).resolve().parents[2]
archive, wheels, out = map(Path, sys.argv[1:4])
version = re.search(r'__version__ = "([^"]+)"', (root / "edgehop.py").read_text()).group(1)
with tempfile.TemporaryDirectory() as tmp:
    top = Path(tmp) / "EdgeHop"
    top.mkdir()
    with tarfile.open(archive) as t:
        t.extractall(top, filter="data")            # makes top/python
    site = top / "python" / "Lib" / "site-packages"
    for wheel in wheels.glob("*.whl"):
        with zipfile.ZipFile(wheel) as z:
            z.extractall(site)
    for extra in ("include", "libs", "Lib/test", "Lib/idlelib", "Lib/ensurepip",
                  "Lib/site-packages/pip"):
        shutil.rmtree(top / "python" / extra, ignore_errors=True)
    app = top / "app"
    (app / "packaging").mkdir(parents=True)
    for name in ("edgehop", "app", "core", "control", "files", "keys", "layout", "layout_ui", "win", "tray_win"):
        shutil.copy(root / f"{name}.py", app)
    for name in ("icon.ico", "icon.png"):
        shutil.copy(root / "packaging" / name, app / "packaging")
    shutil.copy(root / "docs" / "user-guide.md", app / "README.txt")
    for name in ("install.ps1", "uninstall.ps1"):
        text = (root / "packaging" / "windows" / name).read_text()
        (top / name).write_bytes(text.replace("\n", "\r\n").encode("ascii"))
    (top / "Install EdgeHop.bat").write_bytes(
        b'@echo off\r\npowershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1"\r\n')
    out.mkdir(parents=True, exist_ok=True)
    print(shutil.make_archive(str(out / f"EdgeHop-{version}-Windows"), "zip", tmp, "EdgeHop"))
