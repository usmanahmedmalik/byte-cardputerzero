# Byte for Cardputer Zero

An offline animated companion and focus timer for the factory Debian OS and
320 × 170 display. Current version: **0.3.0**.

Chat was tried, verified on-device, and removed at the user's request. This
version contains no AI client, network requests, typing screen, provider setup
or credentials. It works independently of the Mac and OmniRoute. The Mac's
OmniRoute service is not changed or stopped by removing Byte's chat feature.

## What works

- Blinking eyes, changing expressions, three themes, clock and companion growth.
- A 1–180 minute focus timer, pause/resume, stop confirmation and optional break.
- Factory F/X/Z/C and physical keyboard navigation.
- Local settings, the latest 500 focus records and lifetime XP.
- 10 XP for each completed focus minute; 500 XP per level; sprout at level 3 and
  bloom at level 6. Breaks and unfinished sessions earn no XP.
- Atomic state, previous-good backup, restart recovery and one-instance locking.
- Official APPLaunch icon/entry, foreground lifecycle and clean launcher return.

The user verified launcher opening, animation, navigation, focus controls,
completed focus history/XP after reopening and clean return on version 0.1.1.
The same focus state schema and files remain in 0.3.0. A running timer is saved
every 30 seconds; abrupt power loss can lose the last interval. Time with Byte
closed is never counted as focus.

## Controls

| Key | Action |
| --- | --- |
| F / X, 5 / 7, Up / Down | Navigate lists; adjust session duration |
| Enter / 6 | Select, start, pause/resume, or cycle a setting |
| Z / C, - / =, Left / Right | Fine numeric setting adjustment |
| 4, Backspace, short Escape | Back; stop confirmation in focus; exit from home |
| Space | Pause / resume |
| M | Menu; an active timer continues |
| F on home | Open focus setup or return to the active timer |
| H / S | History / settings |
| Q | Quit, confirming an active focus session |

Held Escape may be reserved by APPLaunch for terminating external apps. Byte
never grabs the keyboard exclusively or logs keys. It uses no camera,
screenshots, microphone or background monitoring.

## Preview and check

```sh
cd /Users/usmanahmedmalik/Herd/byte-cardputerzero
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-preview.txt
.venv/bin/python main.py --state-file .byte-preview/state.json
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python main.py --check --state-file .byte-preview/state.json
python3 tools/build_package.py
```

The preview shares the 320 × 170 renderer at 3× scale (`--scale 1` to `--scale 6`).
Device runtime uses Python 3.11+, Pillow 9.2+ and the standard library; pygame
2.6.1 is needed only for the Mac preview. `--check` opens no hardware and does
not recover another active timer's checkpoint.

The standard-library package builder creates
`dist/byte-cardputerzero_0.3.0_all.deb`, without dpkg, Docker or compilation on
the Mac. It contains only app files, the unique launcher entry/icon and docs.
No services, maintainer scripts, OS configuration or permission changes are
included. See [official integration notes](docs/OFFICIAL_INTEGRATION.md).

## Installation and data

```sh
scp dist/byte-cardputerzero_0.3.0_all.deb usman@192.168.1.62:~/
ssh -t usman@192.168.1.62 'sudo dpkg -i ~/byte-cardputerzero_0.3.0_all.deb'
```

Open Byte through APPLaunch. Starting framebuffer drawing directly over the
launcher from SSH bypasses its display handoff. Byte validates geometry,
RGB565 channels, stride, offsets and memory bounds before writing, restores
visible pixels during cleanup, and handles SIGTERM/INT for saves and exit.

Progress defaults to `$XDG_STATE_HOME/byte-cardputerzero/state.json`, otherwise
`~/.local/state/byte-cardputerzero/state.json`. `--state-file` overrides it.
This directory also holds the prior-good backup, preserved damaged files and
lock. Removing chat does not reset focus settings, history or XP.

During the device update, old Byte AI configuration and optional conversation
files are moved to a private timestamped `retired-chat` folder under its state
directory. They are no longer read by the application. The Debian package has
no cleanup script that touches user data. Uninstalling with `sudo apt remove
byte-cardputerzero` leaves user progress and any archive in the home directory.

## Next direction

The next design goal is a cute creature with coherent daily habits and reactions:
idle, curious, focusing, celebrating, tired and asleep. Ideas include pickup/tilt
reactions, quiet chirps, battery/charging moods and an evolving little home.
These are proposed additions, not implemented sensor/audio features in 0.3.0.
The device exposes BMI270 motion, battery gauge and speaker interfaces, making
those ideas plausible without adding AI or changing the OS. Actual sensor
sampling and audio playback still need implementation and acceptance tests.
