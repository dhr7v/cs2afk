# CS2AFK [in dev]

An experimental phone button for accepting CS2 matches over a trusted local
network. It uses no injection, game-memory access, screen sharing or Python
packages. The app samples part of the screen **locally in memory**; it does
not save or transmit images. The operating system may page memory or create
crash dumps.

## Setup

1. Install Python 3 on the Windows gaming PC.
2. Download the repository and run `run.bat` or `python cs2afk.py`.
3. Keep CS2 visible and in the foreground. Windowed fullscreen / borderless
   mode is recommended: exclusive fullscreen or overlays may prevent capture.
4. On your phone, connected to the same trusted Wi-Fi, open the **full URL**
   printed on the PC, including the part after `#`. Allow Python through the
   Windows firewall on private networks if prompted.
5. Tap **Enable sound**, keep the phone page open and awake, and queue. When
   the app detects a candidate button, it attempts to sound/vibrate and
   enables **ACCEPT MATCH**. Tap it to send one mouse click.

No Steam launch options or calibration are required. The button location is
estimated from the current CS2 window, not a fixed desktop resolution. Close
the app window or press Ctrl+C to stop it. A new access key is generated on
each start; use the newly printed URL after restarting.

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

The phone browser can suspend the page, block audio/vibration, or lose Wi-Fi.
Alerts are not reliable when the phone is locked, the tab is backgrounded,
or the page is closed. Keep CS2 in the foreground and visible on the PC.

## Safety and development

The phone URL contains a per-run secret. Anyone with it can control the
button. The connection is plain HTTP, so only use a trusted LAN; do not
expose the server to the internet or share the URL. The secret changes when
the app restarts.

Run `python cs2afk.py --dry-run` to test detection without sending clicks.
`--host` and `--port` override the listen address and port (default 8777).
`python -m unittest -v` runs the matcher and API tests using synthetic images
and a fake mouse. The Windows capture and live CS2 behavior still require
testing on a gaming PC.

## Future Work
- Authentication and Authorization
- Reduce resource use and persistence
- Heruristic Revamp
- Two way updates for successful click
