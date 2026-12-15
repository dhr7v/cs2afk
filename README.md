<div align="center">

# 🎮 CS2AFK

**Accept your CS2 match from your phone, over your own Wi-Fi.**

![Status](https://img.shields.io/badge/status-WIP-orange)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![Platform](https://img.shields.io/badge/platform-Windows-0078D6)
![Network](https://img.shields.io/badge/network-local%20only-success)

[Quick start](#-quick-start) · [Troubleshooting](#-troubleshooting) · [How it works](#-how-it-works) · [Security](#-security-and-privacy) · [Progress](#-progress)

<img width="300" alt="CS2AFK phone interface, first screen" src="https://github.com/user-attachments/assets/4fe38fea-0c84-4980-9338-73e03929321e" />
<img width="300" alt="CS2AFK phone interface, second screen" src="https://github.com/user-attachments/assets/57394227-5d8d-4f78-b88e-341e35fffc7b" />

<!-- <img width="454" height="458" alt="image" src="https://github.com/user-attachments/assets/d71856d9-77c3-4290-8ae3-f049643df1be" /> -->

</div>

CS2AFK is a mobile interface for a small app that lives in your Windows taskbar.

- ✅ No injection
- ✅ No game-memory access
- ✅ No screen sharing
- ✅ No Steam launch options or calibration

---

## 🚀 Quick start

**You need:** a 64-bit Windows gaming PC and a phone on the same trusted Wi-Fi. The release includes Python and all dependencies; you do not need to install Python or pip.

1. **Download** `cs2afk-setup-x64.exe` from [Releases](../../releases) and install it. Alternatively, extract the portable `cs2afk-windows-x64.zip`.
2. **Run** CS2AFK from the Start menu, or run `run.bat` from the extracted folder, and approve the Windows UAC prompt.
3. **Scan** the QR code with your phone. Your phone will warn you about the certificate ([check the fingerprint](#-security-and-privacy), or accept the risk and continue :3).
4. **Tap** **Enable alerts and keep screen on**, then allow notifications.
5. **Minimize** the QR window, switch back to CS2 and queue.

When a match is found, your phone alerts you. Tap **ACCEPT MATCH** and you're in.

> [!IMPORTANT]
> Keep **CS2 visible and in the foreground** on the PC, and keep the **phone page open and visible**. Windowed fullscreen / borderless is recommended [works on my machine :3]

### System tray controls

| Action | Result |
| --- | --- |
| Minimize or close the QR window | CS2AFK keeps running in the tray |
| Click the tray icon | Shows the QR code again |
| Right-click → **Show** / **Quit** | Reopens the window or stops the app |

The icon may be in the hidden-icons area.

---

## 🩹 Troubleshooting

| Problem | Try this |
| --- | --- |
| Phone can't connect | Use the same Wi-Fi, and allow CS2AFK through the Windows firewall on **private** networks |
| URL doesn't work | Open the **full** URL, including the part after `#` |
| Old link stopped working | A new key is generated on every start, so scan the new code |
| Button isn't detected | Keep CS2 in the foreground, use borderless mode and close overlays |
| Click doesn't reach CS2 | Run as administrator (approve the UAC prompt) |
| No alerts on the phone | Tap **Enable alerts**, keep the page visible and the phone unlocked |
| QR window won't open | Use the URL printed on the PC |

---

## 🔍 How it works

```mermaid
flowchart LR
    A[📱 Phone connected] --> B[🖥️ PC samples the CS2 window]
    B --> C{Green button seen<br/>twice in a row?}
    C -- No --> B
    C -- Yes --> D[🔔 Phone alerts you]
    D --> E[👆 Tap ACCEPT MATCH]
    E --> F[✔️ PC re-checks, then clicks once]
```

- While a phone is connected, the server samples a central part of the foreground CS2 window, at most about once per second.
- It looks for a centered green rectangle that roughly matches the size and color of the Accept button. The location is estimated from the current window, not a fixed resolution.
- The alert includes a browser notification, repeating sound and vibration. Tapping **ACCEPT MATCH** stops the sound.
- Before clicking, it samples again and checks that the same window is still in the foreground and owns the target.
- It sends at most **one click** per detected appearance, then tells your phone whether the click was sent.

### ⚠️ Limitations

> [!WARNING]
> **Detection is a best guess, not a guarantee.** Don't rely on this app when a wrong click would matter. Don't assume any anti-cheat policy permits it.

- Another green shape could be mistaken for the button.
- A CS2 update, display setting, overlay or capture failure could stop detection.
- There is a small race between the final check and the click.
- "Success" means Windows received the click, **not** that CS2 accepted the match.
- Phone browsers can suspend the page, block sound or vibration, block notifications or lose Wi-Fi. Screen wake lock support also varies.
- Alerts are unreliable if the phone is locked, the tab is in the background or the page is closed.

---

## 🔒 Security and privacy

| | |
| --- | --- |
| 🖼️ **Screen data** | Sampled in memory on the PC. Images are not saved or sent. The OS may still page memory or create crash dumps. |
| 🔑 **Access key** | The URL and QR code contain a secret. **Anyone who has it can press the button.** It changes on every start. |
| 🔐 **Encryption** | HTTPS with a self-signed certificate that changes on every start. |
| 🏠 **Network** | Trusted LAN only. Never expose it to the internet or share the URL or QR code. |

<details>
<summary><b>Verifying the certificate fingerprint</b></summary>

<br/>

1. On your phone, open the certificate details from the browser warning.
2. Compare its **SHA-256 fingerprint** with the one shown on the PC.
3. Accept the warning only if they match.

If you skip this check, someone on the network could impersonate the server. Some mobile browsers don't let you inspect the fingerprint or add an exception. If yours can't show it, you can't verify the server this way.

</details>

<details>
<summary><b>Temporary files</b></summary>

<br/>

The private key is briefly written to a temporary directory to configure TLS, then deleted. A crash can leave temporary files behind.

</details>

---

## 🧰 Advanced usage and development

<details>
<summary><b>Manual installation</b></summary>

<br/>

For running from a source checkout, install Python 3.11 or newer. `run.bat` creates a virtual environment and installs the requirements, or you can run:

```bat
python -m venv venv
.\venv\Scripts\activate
python -m pip install -r requirements.txt
python cs2afk.py
```

- Run the terminal as administrator if CS2 needs elevated input.
- You can skip the virtual environment and install the requirements globally.
- Manual launches keep the terminal visible and support `Ctrl+C`.
- If the tray can't start, the console stays available, and closing the QR window doesn't stop the server.
- If an old virtual environment uses an unsupported Python version, delete `venv` and run `run.bat` again with Python 3.11 or newer.

</details>

<details>
<summary><b>Building a Windows release</b></summary>

<br/>

The **Windows release** workflow builds an x64 executable with PyInstaller, then packages it with Inno Setup. PyInstaller was chosen over py2exe and cx_Freeze for its single-file bundle and dependency hooks; it includes Python, Tk, and the required libraries. The installer and portable ZIP contain the executable and launcher, not tests or source dependencies. The standalone `cs2afk.exe` is also available directly.

The workflow checks the portable and installed executables from outside the checkout with Python removed from `PATH`, exercising the bundled Tcl, QR, tray, image and TLS components. Tests have a watchdog that prints Python thread stacks and fails the step if the process does not exit.

Run the workflow manually to download the build artifacts without publishing a release. After merging, push a `v`-prefixed tag to build and publish a GitHub pre-release with the executable and both packages. The build uses a Windows runner; Windows executables cannot be built on a non-Windows host with PyInstaller.

</details>

<details>
<summary><b>Command-line options</b></summary>

<br/>

| Option | Purpose |
| --- | --- |
| `--dry-run` | Test detection without sending clicks |
| `--host` | Override the listen address |
| `--port` | Override the port (default `8777`) |

</details>

<details>
<summary><b>Running tests</b></summary>

<br/>

```bat
python -m unittest -v
```

This runs the matcher and API tests with synthetic images and a fake mouse. Windows capture and live CS2 behavior still need testing on a gaming PC.

</details>

---

## 📈 Progress

| Status | Feature | Notes |
| :---: | --- | --- |
| ✅ | Alerts and notifications | Done |
| ✅ | Keep screen on | Done |
| ✅ | Taskbar minimization | Done |
| ✅ | Clear quit flow | Done |
| 🟡 | Authentication and authorization | Basic encryption added, local network only |
| 🚧 | Reduce resource use | Work in progress |
| 🧪 | Heuristic revamp | Experiments planned |
| 📋 | Two-way updates for successful click | Planned, low stakes |

**Key:** ✅ done · 🟡 basic version · 🚧 in progress · 🧪 to experiment · 📋 planned

AI use Disclaimer : Parts of this experiment were developed in conjunction with Github Copilot, used for integrating boilerplate derived from past projects, implementation, and cleanup.
