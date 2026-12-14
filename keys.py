"""One neutral name per physical key, mapped to macOS key codes and Windows VK codes."""

# name: (mac keycode or None, windows virtual-key or None, windows "extended" flag)
KEYS = {}


def _add(name, mac, win, ext=False):
    KEYS[name] = (mac, win, ext)


for _ch, _mac in zip("abcdefghijklmnopqrstuvwxyz",
                     [0, 11, 8, 2, 14, 3, 5, 4, 34, 38, 40, 37, 46, 45, 31, 35, 12, 15, 1, 17,
                      32, 9, 13, 7, 16, 6]):
    _add(_ch, _mac, ord(_ch.upper()))
for _ch, _mac in zip("0123456789", [29, 18, 19, 20, 21, 23, 22, 26, 28, 25]):
    _add(_ch, _mac, ord(_ch))
for _i, _mac in enumerate([122, 120, 99, 118, 96, 97, 98, 100, 101, 109, 103, 111,
                           105, 107, 113, 106, 64, 79, 80], 1):
    _add(f"f{_i}", _mac, 0x6F + _i)
for _i, _mac in enumerate([82, 83, 84, 85, 86, 87, 88, 89, 91, 92]):
    _add(f"num{_i}", _mac, 0x60 + _i)

for _row in [
    ("enter", 36, 0x0D), ("tab", 48, 0x09), ("space", 49, 0x20), ("backspace", 51, 0x08),
    ("esc", 53, 0x1B), ("capslock", 57, 0x14),
    ("minus", 27, 0xBD), ("equal", 24, 0xBB), ("lbracket", 33, 0xDB), ("rbracket", 30, 0xDD),
    ("backslash", 42, 0xDC), ("semicolon", 41, 0xBA), ("quote", 39, 0xDE), ("grave", 50, 0xC0),
    ("comma", 43, 0xBC), ("period", 47, 0xBE), ("slash", 44, 0xBF), ("iso", 10, 0xE2),
    ("shift_l", 56, 0xA0), ("shift_r", 60, 0xA1), ("ctrl_l", 59, 0xA2), ("alt_l", 58, 0xA4),
    ("num_multiply", 67, 0x6A), ("num_add", 69, 0x6B), ("num_subtract", 78, 0x6D),
    ("num_decimal", 65, 0x6E), ("num_equal", 81, None), ("pause", None, 0x13),
    ("scrolllock", None, 0x91),
]:
    _add(*_row)

for _row in [
    ("ctrl_r", 62, 0xA3), ("alt_r", 61, 0xA5), ("cmd_l", 55, 0x5B), ("cmd_r", 54, 0x5C),
    ("left", 123, 0x25), ("up", 126, 0x26), ("right", 124, 0x27), ("down", 125, 0x28),
    ("home", 115, 0x24), ("end", 119, 0x23), ("pageup", 116, 0x21), ("pagedown", 121, 0x22),
    ("insert", 114, 0x2D), ("delete", 117, 0x2E), ("num_divide", 75, 0x6F),
    ("num_enter", 76, 0x0D), ("menu", 110, 0x5D), ("printscreen", None, 0x2C),
    ("numlock", 71, 0x90),
]:
    _add(*_row, ext=True)

FROM_MAC = {m: n for n, (m, _, _) in KEYS.items() if m is not None}
FROM_WIN = {(v, e): n for n, (_, v, e) in KEYS.items() if v is not None}


def from_windows(vk, extended):
    return FROM_WIN.get((vk, extended)) or FROM_WIN.get((vk, not extended))


SWAP = {"cmd_l": "ctrl_l", "cmd_r": "ctrl_r", "ctrl_l": "cmd_l", "ctrl_r": "cmd_r"}
