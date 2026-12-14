# Security policy

## Reporting a vulnerability

Please report security problems privately, not in a public issue: on this repository open
the **Security** tab and choose **Report a vulnerability**. Say what you found, how to
reproduce it and what an attacker could do with it.

This is a one-person project, so allow some days for a reply.

## What matters most

- Anything that lets a computer without the pairing code send input, read the clipboard or
  write files.
- Anything that lets a received file land outside the receiving folder.
- Anything that lets another user on the same computer control the running engine.
- Anything that misuses the administrator rights EdgeHop has on Windows.

## Keeping yourself safe

- Treat the pairing code like a password. It is stored in `.edgehop.json` in your home
  folder.
- Use EdgeHop only on networks you trust.
- Logs can contain computer names and network addresses. Remove them before sharing.
