# How EdgeHop works

## Two roles

- **Main:** the computer with the keyboard and mouse plugged in. It watches input and
  decides which computer the pointer is on.
- **Other:** the computer being controlled. It plays the input it receives.

Either a Mac or a Windows PC can take either role.

## Programs

| Part | Runs as | Job |
|---|---|---|
| Window (`app.py`) | the app you open | setup, status, settings |
| Engine (`edgehop.py --engine`) | background program | input, network, clipboard, files |
| Layout window (`layout_ui.py`) | started on demand | arrange the screens |
| Menu bar or tray icon (`menubar.py`, `tray_win.py`) | inside the engine | status and quick actions |

The window and the layout window talk to the engine over a socket on `127.0.0.1`. A random
key in a file in your home folder shows that they were started by the same user
([`control.py`](../control.py)).

## Capturing and playing input

| | Capture (main) | Playback (other) |
|---|---|---|
| macOS ([`mac.py`](../mac.py)) | Quartz event tap | Quartz events |
| Windows ([`win.py`](../win.py)) | low-level keyboard and mouse hooks | `SendInput` |

Keys travel as names, not as platform key codes ([`keys.py`](../keys.py)), so each side
maps them to its own keyboard.

## Screens

Every display of both computers is placed on one shared "desk" ([`layout.py`](../layout.py)).
The pointer crosses wherever two screens touch. The saved arrangement is sent to both
computers.

## The network link

- TCP port **24817**, on your local network only. EdgeHop has no server and no account.
- **Finding each other:** the other computer asks by UDP broadcast on the same port. Only a
  computer that knows the pairing code can answer correctly.
- **Keys:** the pairing code is stretched with scrypt, then each connection derives fresh
  keys with HKDF from random values sent by both sides, one key for each direction.
- **Encryption:** every message is AES-256-GCM, numbered so that a repeated or reordered
  message is rejected.
- A silent link is dropped after 5 seconds and retried.

## Clipboard and files

Text (up to 1 MB) and copied files or folders (up to 2 GB) travel when control moves to the
other computer. Files go in 32 KB pieces between keyboard and mouse messages, so the
pointer stays responsive. They arrive in `Downloads/EdgeHop` and are placed on the
clipboard, ready to paste ([`files.py`](../files.py)).
