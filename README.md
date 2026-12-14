# EdgeHop

One keyboard and mouse for a Mac and a Windows PC. Push the cursor past a screen edge and
your input moves to the other computer. Each computer still shows its own screen.

Both computers must be on the same Wi-Fi or wired network. Nothing else needs installing.


On the Mac, EdgeHop shows an icon in the menu bar while it runs: status, Open EdgeHop, Switch computer, Arrange screens and Stop. The icon is greyed out until the other computer is connected.
On Windows there is an icon by the clock: hover for the status, click to open EdgeHop.

## Install on Windows
Unzip **EdgeHop-<version>-Windows.zip** and double-click **Install EdgeHop.bat**. Answer
**Yes** when Windows asks for permission. (If Windows shows "protected your PC", choose
**More info**, then **Run anyway**.) Nothing else needs installing.

## Install on a Mac
Drag **EdgeHop** into **Applications** and open it. macOS asks for two permissions: in
System Settings > Privacy & Security, switch **EdgeHop** on under **Accessibility** and
**Input Monitoring**, then press **Try again** in the EdgeHop window.

## Using the window
EdgeHop is an ordinary window plus a background program. **Closing the window keeps EdgeHop
running**; open it again to see the status. **Stop EdgeHop** ends it. Tick **Start EdgeHop
when I sign in** to have it start by itself.

## Pairing the two computers
On the computer with the keyboard and mouse choose **Into this computer**; its window shows a
pairing code (press **Show**). On the other computer choose **Into the other computer**, pick
the same side, and type the code. Change this later with **Settings**.

## Arranging the screens
Press **Arrange screens** in the EdgeHop window, or
press **Ctrl+Alt+Shift+L** on the main computer. It shows every screen of both computers.
Drag them to match your desk, then click **Save**. The pointer moves across wherever two
screens touch, so you can, for example, put the Mac between a laptop and its extended
display. Both computers use the saved layout; plugging a screen in or out shows up within a
couple of seconds.

## Using it
- Move the pointer onto a screen of the other computer to control it; move back to return.
- Ctrl+Alt+Shift+S switches without the mouse, Ctrl+Alt+Shift+L arranges the screens,
  Ctrl+Alt+Shift+Q stops EdgeHop (on the main computer).
  On a Mac keyboard, Alt is Option.
- Copied text follows you across, both ways.
- Copied files and folders too: copy them in Explorer or Finder, move across, and paste.
  A copy is also kept in your Downloads folder, in **EdgeHop** (up to 2 GB at a time).
- With a Mac keyboard, tick the swap box in Settings on the other computer, so Cmd works
  as Ctrl there.
- If a computer sleeps or the network drops, EdgeHop reconnects by itself.
- Closing EdgeHop's window keeps it running; use Stop EdgeHop to end it.

## Windows: administrator rights
Programs that run as administrator ignore keyboard and mouse input from programs that do
not, so EdgeHop runs as administrator. With start at sign-in on, this needs no question.
Otherwise Windows asks each time; if you answer No, EdgeHop still works, but not in those
programs, and it says so in its window when one of them is in front.

## Settings
`.edgehop.json` in your home folder holds `speed`, `swap_cmd_ctrl`, `clipboard`
(text and files on/off), `receive_folder` and the screen layout.

## Problems
EdgeHop keeps a log in `.edgehop.log` in your home folder. Send it along with any report.

## Known limits
- Mac password fields may block keyboard capture while the Mac is the main computer.
- The Windows lock screen and permission (UAC) prompts cannot be controlled from the
  other computer.
- Caps Lock does not toggle on a Mac being controlled. Media keys stay on the main computer.
- The parked cursor stays visible on the main computer while you control the other one.
- Keyboard mapping assumes a US layout.
