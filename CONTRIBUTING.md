# Contributing to EdgeHop

## Getting set up

Follow [Quick start](README.md#quick-start), then run the test:

```bash
python test_link.py
```

It runs two copies of EdgeHop against each other with a stand-in keyboard and mouse, so it
is safe to run anywhere.

## The rules

1. **Never leave someone locked out.** An error must hand the keyboard and mouse back.
2. **Never block the input hooks.** Network, printing and disk work happen on other threads.
3. **Nothing leaves the local network.**
4. **Say what you tried.** The test cannot check real input or permissions, so name the
   computers and versions you tried your change on.
5. **Keep files with LF line endings**, or the Mac scripts break.

## Sending a change

Open a pull request and fill in the short checklist. For a larger idea, open an issue
first.
