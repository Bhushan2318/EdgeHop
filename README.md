<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/logo-dark.svg">
  <img src="docs/images/logo.svg" alt="EdgeHop" width="420">
</picture>

### One keyboard and mouse for a Mac and a Windows PC.

Push the pointer past the edge of one screen and carry on typing on the other computer.

[![Tests](https://github.com/Bhushan2318/EdgeHop/actions/workflows/tests.yml/badge.svg)](https://github.com/Bhushan2318/EdgeHop/actions/workflows/tests.yml)
[![Licence: MIT](https://img.shields.io/badge/licence-MIT-2b4eff)](LICENSE)
![Version 1.2.0](https://img.shields.io/badge/version-1.2.0-2e7d6b)
![macOS and Windows](https://img.shields.io/badge/platform-macOS_%7C_Windows-45617a)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776ab?logo=python&logoColor=white)
![Encryption: AES-256-GCM](https://img.shields.io/badge/encryption-AES--256--GCM-00a882)

[User guide](docs/user-guide.md) · [How it works](docs/how-it-works.md) · [Known issues](docs/known-issues.md) · [All docs](docs/README.md)

</div>

![The pointer hops from a Mac's screen to a Windows PC's screen](docs/images/hero.svg)

## Contents

- [Why it exists](#why-it-exists)
- [What it does](#what-it-does)
- [See it](#see-it)
- [How it works](#how-it-works)
- [Security](#security)
- [Quick start](#quick-start)
- [Using it](#using-it)
- [Repository layout](#repository-layout)
- [Technology](#technology)
- [Limitations](#limitations)
- [Contributing](#contributing) · [Licence](#licence)

## Why it exists

Two computers on one desk usually means two keyboards and two mice. Products that fix this
exist, but the ones I wanted were paid. So I built my own.

Each computer keeps showing its own screen. Only the keyboard, mouse and clipboard move.

## What it does

- **Cross by moving the mouse.** Arrange the screens of both computers to match your desk,
  including extra monitors.
- **Copy here, paste there.** Text, files and folders.
- **Stays out of the way.** Closing the window leaves it running, with an icon in the Mac
  menu bar or by the Windows clock.
- **Feels native.** Optional Cmd and Ctrl swap, so Mac habits work on Windows.
- **Finds the other computer** on your network, and reconnects after sleep or a dropped link.
- **Private.** Encrypted, on your own network, with no account and no server.

## See it

![The layout window: a PC screen and a MacBook screen placed side by side](docs/images/arrange-screens.png)

**Arrange screens.** Drag the screens to where they sit on your desk. <sub>Screenshot made
with example computer names and stand-in screens, rendered on Linux; fonts differ on a Mac
or PC.</sub>

## How it works

```
  MAIN computer                                      OTHER computer
  (has the keyboard and mouse)                       (being controlled)
┌──────────────────────────────┐               ┌──────────────────────────────┐
│  window                      │               │  window                      │
│    │ local socket            │  AES-256-GCM  │    │ local socket            │
│  engine                      ├──── TCP ─────►┤  engine                      │
│    │                         │               │    │                         │
│  capture input               │               │  play input                  │
│  (event tap / hooks)         │               │  (Quartz / SendInput)        │
│    │                         │               │                              │
│  which screen is             │               │                              │
│  the pointer on?             │               │                              │
└──────────────────────────────┘               └──────────────────────────────┘
          keys · mouse · clipboard · files · screen layout
```

1. The **main** computer watches the keyboard and mouse.
2. When the pointer reaches an edge that touches the other computer's screen, input stops
   acting locally and is sent across.
3. The **other** computer plays it as if it were typed there.
4. Moving back returns control. Copied text and files follow the pointer.

More in [How it works](docs/how-it-works.md).

## Security

EdgeHop can type on your computer, so treat the pairing code like a password.

- The two computers pair with a random code. Nothing is accepted until both prove they
  hold it.
- Every message is encrypted and numbered, so it cannot be read, changed or replayed
  unnoticed.
- Traffic stays on your local network.
- On Windows it runs as administrator, so that it also works in programs that do.
- It has **not** had an independent security audit. See [SECURITY.md](SECURITY.md).

## Quick start

You need **Python 3.10 or newer with Tk 8.6** (the python.org installers include it), on
both computers, on the same network.

```bash
git clone https://github.com/Bhushan2318/EdgeHop.git
cd EdgeHop
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python edgehop.py
```

<details>
<summary><b>Windows (PowerShell)</b></summary>

```powershell
git clone https://github.com/Bhushan2318/EdgeHop.git
cd EdgeHop
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python edgehop.py
```

</details>

Then pair them:

1. On the computer with the keyboard and mouse, choose **Into this computer**. Note which
   side the other screen is on, and press **Show** to see the pairing code.
2. On the other computer, choose **Into the other computer**, pick the same side and type
   the code.
3. Move the pointer off that edge.

On a Mac, allow **Accessibility** and **Input Monitoring** when asked. Run from source, the
permission belongs to your terminal or Python; the [built app](docs/building.md) gets its
own.

## Using it

| Shortcut | Does |
|---|---|
| Ctrl+Alt+Shift+S | switch computer |
| Ctrl+Alt+Shift+L | arrange screens |
| Ctrl+Alt+Shift+Q | stop EdgeHop (on the main computer) |

On a Mac keyboard, Alt is Option. The [user guide](docs/user-guide.md) covers the rest.

## Development

| Task | Command |
|---|---|
| Two-computer test | `python test_link.py` |
| Run only the engine | `python edgehop.py --engine` |
| Mac disk image | `bash packaging/mac/build-mac.sh` |
| Windows builds | see [Building](docs/building.md) |

## Repository layout

```
EdgeHop/
├── edgehop.py         entry point: settings, start at sign-in, background engine
├── app.py             the window: setup and status
├── core.py            encrypted link, switching, main and other roles
├── layout.py          the shared "desk" of screens
├── layout_ui.py       the arrange-screens window
├── files.py           copy files on one computer, paste on the other
├── control.py         how the windows talk to the engine
├── keys.py            key names shared by both platforms
├── mac.py  menubar.py     macOS input and menu bar icon
├── win.py  tray_win.py    Windows input and tray icon
├── test_link.py       two-computer test with stand-in input
├── packaging/         Mac and Windows build scripts and icons
├── docs/              guide, design notes, known issues
└── .github/           tests and templates
```

## Technology

| Part | Choice | Why |
|---|---|---|
| Language | **Python** | one code base for both computers |
| App windows | **Tkinter** | comes with Python, small to ship |
| macOS input | **PyObjC** (Quartz, Cocoa) | direct use of the system's event tap |
| Windows input | **ctypes** | the Win32 calls with no extra packages |
| Encryption | **cryptography** (AES-GCM, HKDF, scrypt) | a well-used library, nothing home-made |
| Builds | **PyInstaller**, **Inno Setup** | no Python needed to run the built app |

## Limitations

- The Windows lock screen and permission prompts cannot be controlled remotely.
- Keyboard mapping assumes a US layout.
- Two computers only, on the same network.
- Builds are unsigned, and each new Mac build needs its permissions granted again.

The full list, including what has not been tested, is in
[Known issues](docs/known-issues.md).

## Contributing

Bug reports and pull requests are welcome. Start with [CONTRIBUTING.md](CONTRIBUTING.md),
and follow the [Code of Conduct](CODE_OF_CONDUCT.md).

## Licence

Released under the [MIT Licence](LICENSE). Packages it depends on keep their own licences.
