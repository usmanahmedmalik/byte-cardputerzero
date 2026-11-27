# Byte for Cardputer Zero

A small offline companion that keeps you company while you focus. Designed for
the factory Debian OS and its 320 × 170 display. Version 0.1.1 is the first
installable milestone; actual installation and launcher return still need to be
verified on the physical device.

## What works in this milestone

- Animated eyes, blinking, expressions, a clock and three colour themes.
- A configurable 1–180 minute focus timer, pause/resume, and optional break.
- Physical keyboard navigation with the official starter's `4`–`8` convention.
- Local settings, up to 500 focus records, lifetime XP, and three growth stages.
- Completed focus minutes earn 10 XP each. Every 500 XP adds a level; Byte gains
  a sprout at level 3 and a bloom at level 6. Breaks and unfinished sessions earn
  no XP.
- Atomic saves, previous-good backup, and interrupted-session recovery. A
  running timer is checkpointed every 30 seconds. A hard power loss may lose
  the last 30 seconds; time with the app closed is never counted as focus.
- A regular APPLaunch entry and icon, a foreground process, and graceful exit.

There is no network client, camera, screen capture, microphone, Mac monitoring,
typed-text collection or background service. Only mapped navigation commands
are read while the app is open; they are never saved.

## Mac preview

```sh
cd /Users/usmanahmedmalik/Herd/byte-cardputerzero
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-preview.txt
.venv/bin/python main.py --backend desktop --state-file .byte-preview/state.json
```

The preview is a 3× view of the same 320 × 170 Pillow renderer used on the device.
Use `--scale 1` through `--scale 6` to change the window size. Preview state is
kept separate from device state. Pygame is only needed for the desktop window;
device mode imports Pillow and the Python standard library.

## Keyboard

| Key | Action |
| --- | --- |
| `F` / `X`, `5` / `7`, or Up / Down | Move through menus; adjust session duration |
| `6` or Enter | Select, start focus, pause/resume, or cycle a setting |
| `8` or Right | Select; increment a numeric setting |
| `Z` / `C`, `-` / `=` (or Left / Right) | Decrease / increase the selected numeric setting |
| `4`, Backspace or a short Escape | Back; stop confirmation during focus; exit from home |
| Space | Pause / resume |
| `M` | Open menu; timer continues while navigating |
| `F`, `H`, `S` | Focus from home; history and settings shortcuts outside the timer screen |
| `Q` | Return to launcher; confirms before ending an active session |

The physical launcher may reserve **held Escape** for terminating external apps.
Byte shares the keyboard without an exclusive grab so this remains available.
Use `4` for ordinary in-app navigation. On focus, `M` opens other screens while
the timer continues. Focus completion returns to the completion screen from any
page. Nothing is sent over the network.

## Build and check

From the project directory, with the preview dependencies available:

```sh
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python main.py --check --state-file .byte-preview/state.json
python3 tools/build_package.py
```

The build uses only the standard library and works on macOS without dpkg or
cross-compilation. It writes `dist/byte-cardputerzero_0.1.1_all.deb`. The archive
uses `Architecture: all` because it contains Python and image assets, rather
than an architecture-specific executable. Device code requires Python 3.11+
and Pillow 9.2+. The factory device was reported to have Python 3.13.5 and Pillow;
its actual dependency packages remain to be checked. `--check` does not open the
display or input device, and does not interrupt an active saved timer. It may
repair a damaged state file from its backup.

See [official integration notes](docs/OFFICIAL_INTEGRATION.md) for the inspected
template, packaging paths, pinned source commits and launcher lifecycle.

## Device installation, after access is available

SSH key access was authorized on 27 November 2026. Version 0.1.0 was installed
and the user confirmed Byte opens from the factory launcher. The 0.1.1 update
adds factory F/X/Z/C navigation. Passwords are entered only in the user terminal.
Framebuffer metadata and keyboard permissions passed on the device; a synthetic
render-and-pack benchmark measured 22.79 ms/frame and 22.3 MiB peak RSS.
Physical navigation and launcher return are still undergoing acceptance.

Once SSH authentication is configured and device compatibility is checked, the
standard manual installation is:

```sh
scp dist/byte-cardputerzero_0.1.1_all.deb usman@192.168.1.62:~/
ssh -t usman@192.168.1.62 'sudo apt install ./byte-cardputerzero_0.1.1_all.deb'
```

Then open **Byte** from the original launcher. Do not start the framebuffer app
over SSH while APPLaunch is drawing: the launcher must hand over the display.
The package adds only its own app files, desktop entry, icon and documentation.
It contains no service, maintainer script, permission changes or OS configuration.
It does not replace or restart the launcher. Apt may install declared runtime
dependencies if missing; inspect its proposal before accepting.

Framebuffer mode validates the actual Linux framebuffer geometry, RGB565 channel
layout, stride, offsets and memory bounds before writing. It restores its saved
visible pixels on normal cleanup. The current official launcher redraws home
when the foreground child exits; the factory image's exact version and this
end-to-end handoff are not yet hardware-tested.

Keyboard selection respects `--input-device`, then
`APPLAUNCH_LINUX_KEYBOARD_DEVICE`, then the official
`/dev/input/by-path/platform-3f804000.i2c-event` path, then keyboard-capability
detection. It does not change device permissions or use root.

## Saves and removal

The default save is `$XDG_STATE_HOME/byte-cardputerzero/state.json`, or
`~/.local/state/byte-cardputerzero/state.json` when that variable is unset.
`--state-file` overrides it. The same directory holds the backup, any preserved
damaged saves, and a lock preventing two instances from writing the same save.

Normal exit saves elapsed focus as unfinished. A restart after forced termination
recovers the last checkpoint once as unfinished. History timestamps use the
device's local clock; countdowns use monotonic time, so changing the clock does
not change the timer duration. The latest 500 records are retained, while
lifetime XP survives history pruning. Back up the save directory to keep it.

Uninstall the application with `sudo apt remove byte-cardputerzero`. User saves
remain in the home directory. Deleting those files separately resets progress.

## Next phases

Device acceptance comes next: launch/exit, physical keys, saved settings,
pause/resume, completed-session XP, restart recovery, CPU and RAM measurements.
Later work can add opt-in Mac activity summaries, an authorized ChatGPT
integration or OmniRoute alternative, voice and richer statistics. No AI
credentials, monitoring agent or speculative integration are part of 0.1.1.
