# Building EdgeHop

The built app needs no Python on the computer that runs it. Python is needed only on the
computer that builds it. The version number lives in one place: `__version__` in
[`edgehop.py`](../edgehop.py).

## Mac disk image (build on a Mac)

Once: install Python 3.10 or newer from python.org (it includes a working Tk).

```bash
bash packaging/mac/build-mac.sh
```

Result: `dist/EdgeHop-<version>-mac-<arm64|x86_64>.dmg`. It runs on Macs with the same
processor type as the one that built it.

The build is signed ad hoc, so macOS treats every new build as a new app: after installing
one, grant Accessibility and Input Monitoring again. If it still says permission is needed,
remove the old entries and reopen EdgeHop:

```bash
tccutil reset PostEvent in.edgehop.app
tccutil reset Accessibility in.edgehop.app
tccutil reset ListenEvent in.edgehop.app
```

## Windows folder with its own Python (any computer)

[`packaging/windows/portable.py`](../packaging/windows/portable.py) makes
`EdgeHop-<version>-Windows.zip`. Unzip it on the PC and double-click **Install EdgeHop.bat**.
It needs two downloads:

- a Windows x86-64 archive from
  [python-build-standalone](https://github.com/astral-sh/python-build-standalone/releases)
- the `win_amd64` wheels of `cryptography` and its dependencies

```bash
pip download cryptography --only-binary=:all: --platform win_amd64 --python-version 3.13 -d wheels
python packaging/windows/portable.py <python-archive.tar.gz> wheels dist
```

## Windows installer (build on Windows)

Once: install Python 3.10 or newer and Inno Setup 6
(`winget install --id JRSoftware.InnoSetup -e --scope user`).

```powershell
powershell -ExecutionPolicy Bypass -File packaging\windows\build.ps1
```

Result: `dist\EdgeHop-Setup-<version>.exe`.

## Signing

The builds are not signed with a paid certificate. Windows SmartScreen may warn about them,
and antivirus software may flag a program that reads the keyboard.
