# cs2afk

Remote **ACCEPT MATCH** button for Counter-Strike 2 — tap your phone, your PC clicks accept.

A tiny, zero-dependency Python web server runs on your gaming PC and serves a
mobile-friendly page to any device on your local network. Tapping the big
button on your phone makes the PC perform **one OS-level mouse click** on
CS2's ACCEPT button — at a preselected position that is **scaled to your
current screen resolution automatically**.

- **No injection** — never touches `cs2.exe`, its memory, or its files
- **No screen share / screen capture** — nothing is read back, no background load
- **Simple** — one file, one button, runs on the Python you already have

## Why accept-only?

As of Premier Season 5, map selection is a **nomination draw** (Team 1
nominates 1 map, Team 2 nominates 2, Team 1 nominates 1, then CS2 randomly
draws one of the four) — the old ban-down-to-one veto is gone, and the window
is short and turn-based, so remote map clicking is no longer practical. The
match-accept dialog is the one step that punishes being AFK, so that's what
this solves. (Current Active Duty pool, verified from recent game-data
tracks: Ancient, Anubis, Cache, Dust II, Inferno, Mirage, Nuke.)

## How it works

```
phone browser ──HTTP (LAN)──► cs2afk.py on your PC ──Win32 mouse_event──► CS2
```

1. `cs2afk.py` serves a webpage on your LAN (default port **8777**).
2. The page has a big **ACCEPT MATCH** button (plus Arm/Disarm and Calibrate).
3. Tapping it calls `POST /api/accept`; the server converts the stored
   *normalized* coordinate (fraction of screen width/height) into pixels using
   the **resolution at that moment**, moves the cursor there, and clicks once.

Because coordinates are stored as fractions and multiplied by the live
resolution on every tap, changing resolution (or GPU/driver updates shifting
things) never breaks it.

## Setup (gaming PC, Windows)

1. Install **Python 3** from python.org (tick *"Add python.exe to PATH"*).
2. Download `cs2afk.py` (that's the whole app).
3. Run it — double-click `run.bat`, or:
   ```
   python cs2afk.py
   ```
4. Allow it through the Windows firewall if prompted (private network).
5. On your phone (same Wi-Fi), open the printed URL, e.g. `http://192.168.1.50:8777`.

Running = on. `Ctrl+C` (or closing the window) = off. There's also an
**Arm/Disarm** toggle in the page as a safety.

## One-time calibration (~10 seconds)

The default target `(0.500, 0.610)` is a sensible 16:9 guess for the ACCEPT
button, but make it exact:

1. In CS2, get a match-ready dialog (or just hover where the ACCEPT button
   appears — center of the screen modal).
2. On the PC, **hover the mouse exactly over the ACCEPT button** (don't click).
3. On the phone, tap **Calibrate**.

The cursor position is saved to `config.json` as a normalized coordinate and
used from then on at any resolution.

## Files

| file | purpose |
|---|---|
| `cs2afk.py` | the entire app (server + web UI + mouse control) |
| `run.bat` | double-click launcher for Windows |
| `config.json` | auto-created on first run; your calibrated position, port, armed state |
| `test_cs2afk.py` | test suite (uses a fake mouse — no real clicks) |

## config.json

```json
{
  "accept": { "x": 0.5, "y": 0.6102 },
  "port": 8777,
  "enabled": true
}
```

- `accept.x / accept.y` — normalized target (0–1 fraction of width/height). Edit by hand or via Calibrate.
- `port` — server port (CLI `--port` overrides).
- `enabled` — armed state; when `false`, `/api/accept` is refused with 409.

## HTTP API

| route | method | effect |
|---|---|---|
| `/` | GET | the mobile web UI |
| `/api/status` | GET | enabled flag, resolution, normalized + pixel target |
| `/api/accept` | POST | click the accept position (409 if disarmed) |
| `/api/toggle` | POST | flip armed/disarmed (persisted) |
| `/api/calibrate` | POST | save the current cursor position as the target |
| `/api/pos` | GET | live cursor position + resolution (debugging) |

## Safety / anti-cheat notes

- The only thing sent to the OS is a `SetCursorPos` + `mouse_event` left-click —
  the same class of input as AutoHotkey or an Elgato Stream Deck macro. The
  CS2 process is never opened, read, or written.
- The server binds to all interfaces so your phone can reach it. Anyone on
  your network can tap the button — fine at home; don't run it on networks
  you don't trust.

## Development

```bash
python test_cs2afk.py     # run the test suite (no real mouse needed)
python cs2afk.py --dry-run  # log clicks instead of performing them
```

On non-Windows hosts it automatically runs in dry-run mode (CS2 is a Windows
game; the real click path uses `ctypes.windll.user32` and is DPI-aware so
display scaling can't shift the target).
