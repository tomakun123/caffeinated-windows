<div align="center">

<img src="screenshots/logo.png" width="112" alt="CaffeinatedWin logo">

# CaffeinatedWin

**Keep your Windows PC awake, turn its screens off from your phone, and let the cat walk on the keyboard.**

A small, free, open-source tray app inspired by macOS `caffeinate`.

[![Windows 10 and 11](https://img.shields.io/badge/Windows-10%20%7C%2011-f2a65a)](#install)
[![MIT license](https://img.shields.io/badge/license-MIT-f2a65a)](LICENSE)
[![Built with Python](https://img.shields.io/badge/built%20with-Python-f2a65a)](#run-from-source)

### [Download for Windows](https://github.com/tomakun123/caffeinated-windows/releases/latest)

No admin rights · No account · No telemetry

<img src="screenshots/app.png" height="480" alt="Main window keeping the PC awake with a one-hour timer">
&nbsp;&nbsp;
<img src="screenshots/remote.png" height="480" alt="Phone remote with buttons for the screens, keep awake and cat mode">

<sub>The app on your PC, and the remote on your phone</sub>

</div>

## Why use it?

- **A download, render or backup is running overnight.** Keep the PC awake and turn the screens off.
- **You're already in bed and the monitors are still glowing.** Turn them off from your phone.
- **You only need another hour.** Set a timer, and normal sleep comes back when it ends.
- **The cat has opinions about your spreadsheet.** Lock the keyboard and keep using the mouse.

## Features

### ☕ Keep awake
Stay awake until you say stop, or for a set time. Use the 30 minute, 1 hour and 2 hour buttons, change them to your own, or type any number of minutes up to 24 hours. You can also keep the screens on.

### 📱 Phone remote
Scan a QR code and control your PC from your phone's browser, with **no phone app to install**. Turn the screens off or back on, start a timer, lock the keyboard, or shut the PC down. It works over your own network and is off until you switch it on.

### 🌙 Screens off, PC on
Turn off every screen with one click while your PC keeps working. Move the mouse or press a key to wake them.

### 🐱 Cat mode
Locks the keyboard while the mouse keeps working. It's handy for cats, toddlers and cleaning the keys. Click **Unlock** or type `unlock` to get out.

<img src="screenshots/cat-mode.png" alt="Cat mode bar reading Keyboard locked, with an Unlock button">

### ⌨️ Shortcuts from any app
Press `Ctrl` + `/`, let go, then press one of these keys:

| Key | Action |
|:---:|---|
| `S` | Start or stop keeping awake |
| `A` | Turn all screens off |
| `C` | Cat mode |
| `Q` | Quit |

You can change all of them, including the prefix.

<details>
<summary><b>See the settings page</b></summary>
<br>
<img src="screenshots/settings.png" height="480" alt="Settings page with startup options, timer buttons and shortcuts">
</details>

## Install

1. Download `CaffeinatedWin-Setup.exe` from the [latest release](https://github.com/tomakun123/caffeinated-windows/releases/latest).
2. Run it, and untick **Run CaffeinatedWin when I log in** if you don't want it to open with Windows.
3. Open CaffeinatedWin and press **Keep awake**.

Closing the window leaves the app in the system tray. To exit fully, choose **Quit** from the tray menu.

> [!NOTE]
> The installer isn't code signed, so Windows SmartScreen may warn you about an unknown publisher. If you'd rather not run it, you can read the code and [run it from source](#run-from-source).

Needs 64-bit Windows 10 or 11.

### Set up the phone remote

1. Click **Phone** in the app and switch it on.
2. Scan the code with your phone while it's on the same network as your PC.
3. Allow the app if Windows Firewall asks.

The PC has to be awake for your phone to reach it.

### Add it to your home screen

The remote is a web page, so it isn't in the App Store or Google Play. Add it to your home screen once and it opens full screen from its own icon, just like an app.

<div align="center">
<img src="screenshots/iphone-home-screen.png" width="820" alt="Three iPhone steps: tap the three dots then Share, tap Add to Home Screen, then open Caffeinated from its icon">
<br>
<sub>Illustration based on the iPhone 18 Pro. Your menus may look a little different.</sub>
</div>

**On iPhone (iOS 26 or later)**

1. Scan the QR code with the Camera app and open the link in Safari.
2. Tap **•••** next to the address bar, then tap **Share**.
3. Scroll down and tap **Add to Home Screen**.
4. Leave **Open as Web App** on, then tap **Add**.

<details>
<summary><b>Can't find those buttons?</b></summary>

- **No ••• button:** tap the Share button (a square with an arrow pointing up) in Safari's toolbar instead. That's where it is on older versions of iOS and in some Safari layouts.
- **No "Add to Home Screen":** scroll to the bottom of the list, tap **Edit Actions**, and add it.
</details>

**On Android (Chrome)**

1. Scan the QR code and open the link in Chrome.
2. Tap **⋮**, then **Add to Home screen**.
3. Follow the prompt to add it. If Chrome offers a choice, pick **Create shortcut**. A shortcut may open in a browser tab instead of full screen.

> [!TIP]
> If the icon stops working later, your PC's address may have changed. Scan the code again and add the new page. **Disconnect all phones** also makes old icons stop working.

## FAQ

<details>
<summary><b>How does shutting down work?</b></summary>

Use **Shut down** in the app or the phone remote. You get 30 seconds to cancel, from your phone or the PC. Apps aren't forced to close, so one with unsaved work can hold up the shutdown. You can't turn the PC back on from the remote.
</details>

<details>
<summary><b>Why not PowerToys Awake?</b></summary>

If you already use PowerToys and only need to keep your PC awake, Awake does that well. CaffeinatedWin is a small standalone app that adds a phone remote, a screens-off button and cat mode.
</details>

<details>
<summary><b>Is this a mouse jiggler? Will it keep me "active" in Teams or Slack?</b></summary>

No. It asks Windows to stay awake through the official power API and doesn't fake activity, so chat apps can still show you as away.
</details>

<details>
<summary><b>Does it collect data or use the internet?</b></summary>

No. There's no telemetry, and the app never contacts the internet. The phone remote only accepts devices on your local network.
</details>

<details>
<summary><b>Is the phone remote safe?</b></summary>

It's off by default. Only someone with the secret link in the QR code can use it, and all they can do is press the buttons on the page. The connection isn't encrypted, so use it on networks you trust. **Disconnect all phones** makes a new code and stops the old link working.
</details>

<details>
<summary><b>Will it stay awake if I close my laptop lid?</b></summary>

Not by itself. Closing the lid or pressing the power button still does whatever Windows is set to do. You can change that in the Windows power settings.
</details>

<details>
<summary><b>What can't cat mode block?</b></summary>

Windows keeps `Ctrl` + `Alt` + `Del`, the lock screen and admin (UAC) prompts out of reach of normal apps. Power and sleep keys may get through too.
</details>

<details>
<summary><b>One of my monitors goes black on its own. Is it this app?</b></summary>

No. The app uses the Windows screen-off command, which covers all screens at once. Check the cable, refresh rate and graphics driver.
</details>

<details>
<summary><b>What happens when I quit?</b></summary>

Your PC goes back to its normal sleep settings and the keyboard unlocks. The app doesn't install a background service or change your power plan.
</details>

## Run from source

You need Python 3 on Windows.

```powershell
git clone https://github.com/tomakun123/caffeinated-windows.git
cd caffeinated-windows
pip install -r requirements.txt
python app.py
```

To build the `.exe` yourself:

```powershell
pyinstaller --onefile --noconsole --name CaffeinatedWin --icon icon.ico app.py
```

## What's new

**1.4.0** adds a shut down button to the app and the phone remote, with a 30-second countdown you can cancel.

**1.3.1** has new default shortcuts: `S` to start or stop, `A` for screens off and `C` for cat mode. If you're updating, your saved shortcuts stay as they are.

**1.3.0** adds the phone remote. The app also follows the real state of your screens now, and tells you if Windows didn't turn them off.

<details>
<summary><b>Earlier versions</b></summary>

**1.2.0**
- Cat mode
- Redesigned window that stays sharp on scaled displays and fits smaller screens
- Screens no longer go dark again after you wake them
- Changes take effect at once instead of up to 20 seconds later
- Opening the app twice brings up the running copy
- "Open when Windows starts" shows the real state, including when the installer set it
- A finished timer shows a notification instead of a dialog

**1.1.0**
- Settings are saved between sessions
- Fixed "Turn off display" on 64-bit builds
- Global shortcuts you can change
- New logo
</details>

## Feedback

Found a bug or have an idea? [Open an issue](https://github.com/tomakun123/caffeinated-windows/issues). Saved settings came from a user's request there.

If CaffeinatedWin is useful to you, a ⭐ helps other people find it.

## License

[MIT](LICENSE)
