# Security policy

## Reporting a vulnerability

Please do not put the details of a security problem in a public issue. If the repository's
**Security** tab offers **Report a vulnerability**, use it. If it does not, open an issue
that only asks for a private way to reach the maintainer.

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
