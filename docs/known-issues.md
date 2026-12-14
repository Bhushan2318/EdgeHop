# Known issues and limits

## Input

- Mac password fields may block keyboard capture while the Mac is the main computer.
- The Windows lock screen and permission (UAC) prompts cannot be controlled from the other
  computer.
- Caps Lock does not toggle on a Mac being controlled. Media keys stay on the main computer.
- The parked cursor stays visible on the main computer while you control the other one.
- Keyboard mapping assumes a US layout.

## Installing

- Each new Mac build needs its permissions granted again (see [building](building.md)).
- Builds are not signed with a paid certificate, so Windows and macOS may warn about them.
- There are no ready-made downloads yet; build from the source.

## What has and has not been checked

- The automated test ([`test_link.py`](../test_link.py)) runs a real encrypted connection
  with a stand-in keyboard, mouse and screen. It does not test the operating system's
  input, permissions or windows.
- Used by hand on an Intel Mac and a Windows PC. Apple silicon Macs have not been tried.
- The fixes to saving settings, restarting on Windows and the Mac sign-in item were added
  after the last install and have not been tried on real computers.
- The Windows installer script (`build.ps1` with `EdgeHop.iss`) has not been rebuilt and
  tried since the 1.2.0 changes.
