# Byte for Cardputer Zero

An offline animated companion and focus timer for the factory Debian OS and
320 × 170 display. Current version: **0.4.0**.

## Current checkpoint — 27 November 2026

Version 0.4.0 is installed on the Cardputer. The user approved the full-body
character's appearance, and development is paused until the next session.
The direction is a cute offline desk companion with consistent habits and
reactions. Chat has been removed.

All 57 automated tests and the GitHub checks passed for the character release.
On-device synthetic rendering and RGB565 packing measured about 21–26 ms per
frame, with 23.6 MiB peak memory. The existing focus settings, history and XP
use the same save format.

![Byte breathing, blinking and reacting to a pet](docs/previews/byte-alive.gif)

This preview uses the same 320 × 170 renderer as the device.

Chat was tried, verified on-device, and removed at the user's request. This
version contains no AI client, network requests, typing screen, provider setup
or credentials. It works independently of the Mac and OmniRoute. The Mac's
OmniRoute service is not changed or stopped by removing Byte's chat feature.

## What works

- A full-body round creature with little ears, paws, feet and oversized eyes.
- Breathing/squashing, irregular blinks, curious glances, sleepy poses and pet reactions.
- A large home character and smaller focus/completion character, in three themes.
- A 1–180 minute focus timer, pause/resume, stop confirmation and optional break.
- Factory F/X/Z/C and physical keyboard navigation.
- Local settings, the latest 500 focus records and lifetime XP.
- 10 XP for each completed focus minute; 500 XP per level; sprout at level 3 and
  bloom at level 6. Breaks and unfinished sessions earn no XP.
- Atomic state, previous-good backup, restart recovery and one-instance locking.
- Official APPLaunch icon/entry, foreground lifecycle and clean launcher return.

The user verified launcher opening, animation, navigation, focus controls,
completed focus history/XP after reopening and clean return on version 0.1.1.
The same focus state schema and files remain in 0.4.0. A running timer is saved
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
| P on home | Pet Byte; wakes it and triggers a short happy reaction |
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
`dist/byte-cardputerzero_0.4.0_all.deb`, without dpkg, Docker or compilation on
the Mac. It contains only app files, the unique launcher entry/icon and docs.
No services, maintainer scripts, OS configuration or permission changes are
included. See [official integration notes](docs/OFFICIAL_INTEGRATION.md).

## Installation and data

```sh
scp dist/byte-cardputerzero_0.4.0_all.deb usman@192.168.1.62:~/
ssh -t usman@192.168.1.62 'sudo dpkg -i ~/byte-cardputerzero_0.4.0_all.deb'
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

## The first full-body version

Home gives Byte a roughly 110-pixel-tall body, with a small clock, level/XP and
minimal controls. It breathes, blinks at irregular intervals, glances around and
gets sleepy after 75 seconds without a mapped command. At 120 seconds on home,
it curls down into a sleeping pose. A command wakes it; P gives a brief happy
squash and wave. These are visual states only: no OS sleep, backlight change,
XP penalty, network request or microphone is involved.

The focus screen retains a large readable timer alongside the smaller body.
The companion stays awake during focus, rests when paused and celebrates a
completed session with a few hops before settling. Petting never changes timer
progress or awards XP. Existing sprout/bloom growth remains visible on the
character. Animations use monotonic time and Pillow drawing with no sprite or
additional runtime dependency.

Motion/pickup reactions, speaker chirps, charging moods, a tiny room and desk
accessories remain later ideas. Their interfaces exist on this unit, but this
version does not sample sensors or play audio. The user has approved the
character's appearance; longer-term comfort, animation timing and daily use
can guide the next refinements.

## Continue next session

Start from the installed 0.4.0 companion and preserve the working timer,
navigation, progress storage and launcher return. Confirm the current Git and
device state before changing anything.

Suggested next steps, to choose when work resumes:

1. Refine personality: natural pauses, idle curiosity, petting and waking up.
2. Add gentle pickup/tilt reactions using the available BMI270 motion sensor.
3. Add battery/charging moods using the existing battery gauge interface.
4. Consider optional quiet chirps, a small room and earned desk decorations.

The actual unit exposes `bmi270`, `bmm150`, `bq27220-0` and the ES8389 audio
interface. Sensor sampling and speaker playback still need implementation and
verification. Keep the core companion usable offline and retain the original
OS and launcher. No camera, screenshots, microphone monitoring or keystroke
logging is part of the plan.
