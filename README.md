<img src="screenshots/logo.png" width="96" align="right" alt="CaffeinatedWin logo">

# CaffeinatedWin ☕ (Windows)

CaffeinatedWin is a lightweight Windows tray app that prevents your PC from sleeping — inspired by macOS caffeinate

## Features
- Runs in the system tray
- Prevents system sleep
- Optional “keep display on”
- Timer mode (30 / 60 / 120 minutes)
- "Turn off display" button
- Cat mode: locks the keyboard so a cat can walk on it, while the mouse keeps working
- Phone remote: turn the screens off or on, keep the PC awake, and use cat mode from your phone over your home network
- Hotkeys: global chord (default `Ctrl+/` then `Q` quit / `D` screens off / `C` toggle / `K` cat mode), plain keys when the window is focused; all rebindable
- Optional run at startup
- Clean exit restores normal sleep behavior

## Screenshots
![Main window](screenshots/app.png)
![Tray Menu](screenshots/tray.png)
![Wizard Setup](screenshots/wizardSetup.png)

## Installation
1. Download the latest installer from **Releases**
2. Run `CaffeinatedWin-Setup.exe`
3. Launch from Start Menu or Desktop

## Notes
- No admin rights required
- No background services
- Uses native Windows power APIs

## FAQ

**Does this install a background service?**  
No. It runs only as a tray app.

**Does it require admin privileges?**  
No.

**Is my data collected?**  
No. The app does not collect any data or contact the internet. The phone remote is off by default and only talks to your phone over your own network.

**How do I use the phone remote?**  
Click **Phone** in the app, switch it on, and scan the code with your phone on the same network. Allow the app if Windows Firewall asks. The PC has to be awake for your phone to reach it.

**Is the phone remote safe?**  
Only someone with the link in the code can use it, and all it can do is press the buttons on the page. The connection isn't encrypted, so use it on networks you trust. **Disconnect all phones** makes a new code and stops the old link.

**How do I get out of cat mode?**  
Click **Unlock** on the small bar at the top of the screen, use the tray menu, or type `unlock`. Quitting the app also unlocks the keyboard.

**What can't cat mode block?**  
Windows keeps `Ctrl+Alt+Del`, the lock screen and admin (UAC) prompts out of reach of normal apps, and power or sleep keys may bypass it too.

**One of my monitors goes black on its own. Is it this app?**  
No. It uses the Windows screen-off command, which covers all screens at once. Look at the cable, refresh rate and graphics driver.

**What happens when I quit or uninstall?**  
Normal sleep behavior is fully restored.


## What's new in 1.3.0
- Phone remote
- The app now follows the real state of the screens, and tells you if Windows didn't turn them off

## What's new in 1.2.0
- Cat mode
- Redesigned window, sharp on scaled displays and short enough for smaller screens
- "Turn off display" no longer asks every open window to do it, which could blank the screens again after waking them
- Turning screens off, "Keep screens on" and Stop now take effect at once instead of up to 20 seconds later
- Opening the app twice brings up the running copy instead of starting a second one
- "Open when Windows starts" now shows the real state, including when the installer set it
- A finished timer shows a notification instead of a dialog

## What's new in 1.1.0
- Settings are saved between sessions (auto-start, keep display on, launch at Windows startup) — fixes #1
- Fixed "Turn off display" (it silently did nothing on 64-bit builds)
- Hotkeys: global chord `Ctrl+/` then `Q` (quit) / `D` (display off) / `C` (toggle); plain keys when the window is focused; all rebindable from the new Hotkeys card
- New logo everywhere (tray, window, taskbar, installer)

## License
MIT
