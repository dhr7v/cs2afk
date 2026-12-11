# cs2afk

An experimental, local-network CS2 match-found **alert** for a phone browser.

**Remote acceptance is disabled.** A console log entry can indicate that a
match was found, but it does not prove that the Accept dialog is currently
visible. The server rejects every `/api/accept` request rather than risk
clicking something else. Return to the PC to accept. This version cannot
confirm that a match was accepted.

## Setup on the gaming PC

1. Install Python 3 for Windows.
2. In Steam, open CS2 **Properties > General > Launch Options** and append
   `-condebug`, keeping any existing options. Restart CS2. This enables CS2's
   console log; it can increase disk writes and grow the log file.
3. Run `run.bat` or `python cs2afk.py`. The program shows the log path and
   phone URL. It attempts to find CS2 in your Steam libraries. If the printed
   path is wrong, run:
   ```
   python cs2afk.py --log "C:\path\to\Counter-Strike Global Offensive\game\csgo\console.log"
   ```
4. On the same trusted Wi-Fi, open the printed URL on your phone. Allow the
   server through the Windows firewall for private networks if necessary.
   Tap **Enable sound** and check that you hear the test beep.
5. Keep the page in the foreground and the phone awake and audible. Queue in
   CS2. If a matching new log entry arrives, the page displays **Possible
   match found** and attempts to play a sound and vibrate. Go to the PC and
   check the actual dialog immediately.

The listener only runs while the app is open. Close its window or press
Ctrl+C to stop it. Existing log lines are ignored at startup and when a log
is replaced, so start the app **before** queuing. If the game has already
found a match when monitoring starts, that event will not be detected.

## Limitations

- The signal is based on the `CheckServerReservation: 1` entry used by
  [another CS2 project](https://github.com/zampierilucas/QOL-Scripts/blob/main/src/cs2/console_watcher.py).
  It is not a documented dialog-visibility API and has **not been verified
  against a live Premier queue in this app**. CS2 updates, logging changes,
  buffering, or other reservation events can cause missed or false alerts.
  The alert disappears after 20 seconds; this is a display timeout, **not**
  evidence of how long the dialog stays open.
- Valve's [match-accept UI script](https://github.com/SteamDatabase/GameTracking-CS2/blob/master/game/csgo/pak01_dir/panorama/scripts/popups/popup_accept_match.js)
  checks readiness and submits acceptance through CS2's internal `LobbyAPI`.
  That does not establish an external, supported API for this app to query
  dialog visibility or submit an acceptance.
- **Monitoring log** means the file is readable, not that `-condebug` is
  active or that CS2 is currently writing to it. An old log can exist even
  with logging disabled. If the path is missing or unreadable, the phone
  reports a monitor error. Do not rely on this as the only match alert.
- Phone browsers can suspend pages, block audio or vibration, or lose Wi-Fi.
  The app cannot guarantee alerts when the screen is locked, the tab is
  backgrounded, or the page is closed. No push service or screen sharing is
  used.
- The app does not read CS2 process memory, inject code, capture the screen,
  or modify game files or Steam launch settings. You set the launch option
  manually. It reads new console log entries locally and sends
  only an event counter and monitor state to the phone.
- It binds to all network interfaces by default and has no authentication or
  TLS. Use it only on a trusted LAN; do not expose its port to the internet.

## Development

`python -m unittest -v` tests the monitor using temporary synthetic logs and
exercises the HTTP API. `python cs2afk.py --log path/to/console.log` can be
used to test a log file without CS2. Tests do not verify real CS2 behavior.
