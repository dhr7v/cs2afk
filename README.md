# CS2AFK [WIP]

Mobile interface that lives in the Windows taskbar for accepting CS2 matches over a trusted local
network. It uses NO injection, game-memory access or screen sharing.
The app samples part of the screen **locally in memory**; it does
not save or transmit images. The operating system may page memory or create
crash dumps.

<img width="318" height="580" alt="Screenshot_20261211-204406_Firefox~2" src="https://github.com/user-attachments/assets/4fe38fea-0c84-4980-9338-73e03929321e" />
<img width="318" height="581" alt="Screenshot_20261211-204656_Firefox~2" src="https://github.com/user-attachments/assets/57394227-5d8d-4f78-b88e-341e35fffc7b" />

<!-- <img width="454" height="458" alt="image" src="https://github.com/user-attachments/assets/d71856d9-77c3-4290-8ae3-f049643df1be" /> -->

## Setup

1. Install Python 3.11 or newer on the Windows gaming PC.
2. Download the repository and run `run.bat`.
   It creates a `venv` virtual environment and installs the dependencies on first run.
   Approve the Windows UAC prompt: administrator permission may be needed to send clicks
   to CS2. For manual installation, see "Isolated Python Packages" below.
3. On your phone, connected to the same trusted Wi-Fi, scan the QR code shown
   on the PC, or open the **full URL** printed on the PC, including the part
   after `#`. Allow Python through the Windows firewall on private networks
   if prompted. The QR code is generated locally.
   The phone will warn that the HTTPS certificate is self-signed. Compare the
   certificate's SHA-256 fingerprint in the phone's certificate details with
   the one shown on the PC before accepting the warning. A new certificate and
   fingerprint are generated each time the app starts. If your phone does not
   let you inspect the fingerprint, you cannot verify the server this way. TL;DR accept risk and continue :3
4. Minimize or close the QR window to keep cs2afk running in the Windows
   system tray, then return focus to CS2. Click the tray icon to show the
   QR code again; right-click it for **Show** and **Quit**. The icon may be
   in the hidden-icons area. Keep CS2 visible and in the
   foreground. Windowed fullscreen / borderless mode is recommended:
   exclusive fullscreen or overlays may prevent capture.[works on my machine:3]
5. Tap **Enable alerts and keep screen on**, allow notifications if prompted,
   keep the phone page open, and queue. When the app detects a candidate
   button, it attempts a browser notification, repeating sound and vibration,
   and enables **ACCEPT MATCH**. Tap it to stop the sound and send one mouse
   click. A result notification reports whether a click was sent.

No Steam launch options or calibration are required. The button location is
estimated from the current CS2 window, not a fixed desktop resolution. Use
the tray icon's **Quit** option to stop it. A new access key is generated on
each start; scan the new code or use the newly printed URL after restarting.

### Isolated Python Packages

The launcher creates and uses `venv` automatically. To set it up manually:

```bat
python -m venv venv
.\venv\Scripts\activate
python -m pip install -r requirements.txt
python cs2afk.py
```

For manual startup, run the terminal as administrator if CS2 needs elevated
input. You can alternatively install the requirements globally and run
`python cs2afk.py` without a virtual environment. Manual terminal launches keep
the terminal visible and also support Ctrl+C. If the tray cannot start, the
console remains available and closing the QR window does not stop the server.

## How it works

While a phone is connected and polling, the server samples a central part of
the foreground CS2 window at most about once per second. It looks for a
centered green rectangle matching the approximate size and color of the
Accept button. The button must appear in two consecutive samples. On tap,
the server samples again, checks the same window is still in the foreground
and that the target belongs to that window, and sends at most one click per
detected appearance. Pixel buffers are temporary and stay on the PC.

**Detection is heuristic, not a guarantee.** Another green shape could be
mistaken for the button; a CS2 update, display setting, overlay or capture
failure could prevent detection. There remains a small race between checking
and clicking. Do not rely on this app when an incorrect click would matter.
A successful response means Windows received the click input, **not** that CS2
accepted the match. Do not assume this use is permitted by any particular
anti-cheat policy.

The page requests a screen wake lock while visible, but browser support,
permissions and power-saving settings vary. Notifications may also be
unavailable or blocked, especially on mobile browsers. The phone browser can
suspend the page, block audio/vibration, or lose Wi-Fi. Alerts are not reliable
when the phone is locked, the tab is backgrounded, or the page is closed.
Keep the page visible and CS2 in the foreground on the PC.

## Safety and development

The phone URL and QR code contain a per-run secret. Anyone with it can control
the button. HTTPS encrypts traffic, but the self-signed certificate is not
automatically trusted: dismissing its warning without verifying the
fingerprint leaves you vulnerable to impersonation. Some mobile browsers may
not allow a self-signed certificate exception or fingerprint inspection.
Use only a trusted LAN; do not expose the server to the internet or share the
URL or QR code. The certificate and secret change on restart. The private key
is briefly written to a temporary directory to configure TLS, then deleted; a
crash can leave temporary files behind. If the QR window cannot open, the
printed URL still works.

Run `python cs2afk.py --dry-run` to test detection without sending clicks.
`--host` and `--port` override the listen address and port (default 8777).
`python -m unittest -v` runs the matcher and API tests using synthetic images
and a fake mouse. The Windows capture and live CS2 behavior still require
testing on a gaming PC.

## Progress
- Authentication and Authorization [basic encrpytion added, local network only]
- Reduce resource use [WIP]
- Heuristic Revamp [Planned experiments]
- Two way updates for successful click [Planned, low stakes]
- Taskbar minimization [done]
- Clear quit flow [done]
- Alerts and notifications [done]
- Keep screen on [done]
