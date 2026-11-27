# Byte for Cardputer Zero

An animated pocket companion, focus timer and text-only AI chat app for the
factory Debian OS and its 320 × 170 display. Current version: **0.2.0**.

## Companion and focus

Byte blinks, changes expression and grows with completed focus sessions. Choose
a 1–180 minute timer, pause/resume, and take an optional break. Each completed
focus minute earns 10 XP; every 500 XP adds a level. Breaks and unfinished
sessions earn no XP. Settings, the latest 500 focus records and lifetime XP are
saved locally. Running sessions are checkpointed every 30 seconds; abrupt power
loss can lose that final interval. Closed-app time is never counted as focus.

The user verified version 0.1.1 on the device: opening from the original launcher,
animation, F/X menu navigation, focus controls, saved completed history/XP after
reopening, and clean return to the original launcher. Chat in 0.2.0 has local
automated coverage; live API and physical typing acceptance require setup below.

## AI chat setup

The user selected their own OpenAI API key. Enter it **privately in an interactive
SSH terminal**, never in a message, shell command argument, source file or Git:

```sh
byte-cardputerzero --configure-ai
```

The hidden prompt asks for the key, then a model (Enter accepts `gpt-4.1-mini`).
It stores a mode-0600 file at
`$XDG_CONFIG_HOME/byte-cardputerzero/ai.json`, or
`~/.config/byte-cardputerzero/ai.json`. Setup sends no request. Reopen Byte after
changing it. This is an OpenAI API connection using your own key, independent
of this Codex conversation. Requests use the API account's quota and billing.

Open **Talk to Byte** in the menu, or press **T** on home. Type normally, including
F, X, Q and numbers; these are characters in the compose box. Enter submits the
message. The app sends only submitted chat and bounded conversation context to
OpenAI over verified HTTPS. It does not send focus history, XP, device files,
screenshots or activity data. It never sends anything automatically on launch,
configuration or reconnect, and it performs no automatic request retries.

| Chat control | Action |
| --- | --- |
| Enter | Send from compose; return to compose from reader |
| Backspace / Delete | Edit the message |
| Left / Right, Home / End | Move the draft cursor |
| Tab | Switch compose and conversation reader |
| Escape | Leave compose for reader; leave reader for home |
| F / X in reader | Scroll up / down |
| S in reader | Toggle saving submitted conversations on this device |
| N in reader, then Enter | Clear current conversation, with confirmation |

Native typing uses the factory keyboard's standard US evdev layout, including
Shift, Caps Lock and punctuation. Fn-generated arrow keys work when exposed as
Linux arrow events. Desktop preview uses pygame text input. While composing,
use Tab before F/X scrolling; physical `4` is a digit, so Escape is Back.

History is **off by default**. When enabled, the latest 24 messages within a
16,000-character budget are stored in `chat.json` alongside the normal save,
with mode 0600. Turning it off removes that saved conversation file; the current
conversation stays in memory until you clear it or close Byte. Unsent drafts
remain only in memory and are never saved. This switch controls local saves,
not OpenAI's service-side data policies. Requests set `store: false`.

The screen shows setup needed, ready, thinking or connection problems. A single
background request keeps navigation and the focus timer responsive. Replies,
drafts, input context and HTTP response size are bounded. Connection errors,
invalid keys, model access failures and quota limits produce short safe messages
without printing keys or provider response bodies. Leaving chat does not retry
or cancel a submitted provider request. Exiting Byte discards late responses;
it cannot guarantee cancellation or reverse provider charges.

No camera, screen capture, microphone, Mac monitoring, background service or
keystroke log is included. Chat text is collected only in the active compose
box and submitted explicitly. AI replies are plain text; they cannot execute
commands, change timers or access hardware. See [AI integration](docs/AI.md).

## Other keyboard controls

| Key outside chat compose | Action |
| --- | --- |
| F / X, 5 / 7, Up / Down | Navigate lists; adjust focus duration |
| Enter / 6 | Select or start; cycle a setting |
| Z / C, - / =, Left / Right | Fine numeric settings adjustment |
| 4, Backspace, short Escape | Back; stop confirmation during focus; exit from home |
| Space | Pause / resume |
| M | Menu; the timer continues |
| F on home | Open focus setup, or return to the active timer |
| T, H, S | Chat, history, settings shortcuts |
| Q | Quit, confirming an active focus session |

Held Escape may be reserved by APPLaunch to terminate external apps. Byte never
exclusively grabs the keyboard. Focus completion shows its completion screen
from any page; your chat draft stays in memory if this happens while composing.

## Mac preview and checks

```sh
cd /Users/usmanahmedmalik/Herd/byte-cardputerzero
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-preview.txt
.venv/bin/python main.py --state-file .byte-preview/state.json
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python main.py --check --state-file .byte-preview/state.json
python3 tools/build_package.py
```

The preview shares the device renderer at 3× scale (`--scale 1` to `--scale 6`).
`--check` opens no hardware, sends no API call and does not recover active focus
checkpoints. Device runtime needs only Python 3.11+, Pillow 9.2+ and the standard
library; pygame 2.6.1 is used only for preview. No new dependency is added by chat.

The standard-library builder works on macOS without dpkg, Docker or compilation.
It creates `dist/byte-cardputerzero_0.2.0_all.deb`, a reproducible Debian archive
with root-owned app files and the official APPLaunch desktop entry/icon. The
package has no service, maintainer scripts, OS configuration or permission edits.
See [official integration notes](docs/OFFICIAL_INTEGRATION.md) for pinned sources.

## Installation and device status

SSH is `usman@192.168.1.62`. The user authorized a development key; passwords are
entered privately in their terminal. Device checks found Debian 13.7, aarch64,
Python 3.13.5, Pillow 11.1.0 and APPLaunch 0.6.105. RGB565 framebuffer metadata
and keyboard permissions passed. Version 0.1.0's synthetic render-and-pack check
measured 22.79 ms/frame and 22.3 MiB peak RSS. Chat's live HTTP memory and latency
still require an authorized real request.

```sh
scp dist/byte-cardputerzero_0.2.0_all.deb usman@192.168.1.62:~/
ssh -t usman@192.168.1.62 'sudo dpkg -i ~/byte-cardputerzero_0.2.0_all.deb'
```

Launch Byte from APPLaunch; do not draw over the launcher from an SSH shell.
The app remains in the foreground, closes input/display resources and exits so
the launcher can redraw home. SIGTERM/INT saves active focus as unfinished.
Framebuffer geometry, colour channels, stride, offsets and bounds are validated
before writing. Visible pixels are restored during normal cleanup.

Default progress save: `$XDG_STATE_HOME/byte-cardputerzero/state.json`, otherwise
`~/.local/state/byte-cardputerzero/state.json`. `--state-file` overrides it.
That directory also holds the prior-good backup, preserved damaged files, lock
and optional `chat.json`. AI credentials are in the separate config directory,
never in a progress backup. Back up these private directories intentionally.

Uninstall with `sudo apt remove byte-cardputerzero`. User progress, optional chat
and AI configuration remain in the home directory; remove them separately if
you want to erase them. Later phases are voice, richer statistics and opt-in Mac
activity awareness.
