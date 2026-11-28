# Official Cardputer Zero integration

Inspected on 27 November 2026. These are upstream source findings, not evidence
that the same launcher version is installed on the user's factory Debian image.
Device access is now available. Factory APPLaunch 0.6.105, Debian 13.7, Pillow
11.1.0, framebuffer metadata and keyboard permissions were checked. Version
0.1.0 was installed and the user confirmed it opens from the launcher. A
synthetic render-and-pack check measured 22.79 ms/frame and 22.3 MiB peak RSS.
Version 0.1.1 corrected factory F/X/Z/C navigation. The user verified physical
navigation, timer pause/resume, completed focus history and XP after reopening,
and return to the launcher. The user also confirmed the 0.2.1 OmniRoute chat
worked, then asked to remove chat. Version 0.3.0 removed AI/networking, text
compose and provider configuration, restoring the offline companion/focus app.
Version 0.4.0 adds the full-body character and P-key pet interaction, with no
new hardware integrations. Version 0.5.0 adds a read-only BMI270 motion worker
during the foreground app lifetime; it changes no sensor/OS configuration.
See [motion integration](MOTION.md). Existing progress uses the same schema and paths. Retired app-owned chat/config
files are archived on the device, separately from focus history and XP.

## Sources inspected

| Official repository | Inspected commit | Relevant source |
| --- | --- | --- |
| [CardputerZero/Template](https://github.com/CardputerZero/Template) | `477fa6d217b683e3084c361a757f03dc8ca9f753` | `cmake/cm0-package.cmake`, `cmake/templates/app.desktop.in`, `src/app/app.cpp`, `src/platform/linux_input.cpp` |
| [CardputerZero/launcher](https://github.com/CardputerZero/launcher) | `d59f15918c473bc61de13b4960d69ce0e7514899` | `projects/APPLaunch/main/ui/launch.cpp`, `desktop_app_loader.cpp`, `ext_components/cp0_lvgl/src/cp0/cp0_external_app_runner.cpp`, `cp0_process_commands.cpp` |
| [CardputerZero/AppBuilder](https://github.com/CardputerZero/AppBuilder) | `042356c579d728d684eccb68ed9f8669a32822bc` | `docs/APP_BUILDER_JSON.md`, `scripts/pack-deb.sh`, `scripts/discover_projects.py` |

The upstream template uses C++17/LVGL and supports desktop SDL simulation and
device framebuffer rendering. Byte is a lightweight Python/Pillow app that
adopts its Debian install layout and external-process launcher contract. It
does not vendor the LVGL SDK or claim to be a compiled copy of the template.

## Installed layout

| Path | Purpose |
| --- | --- |
| `/usr/bin/byte-cardputerzero` | Foreground entry point; uses shell `exec` to run Python |
| `/usr/share/byte-cardputerzero/main.py` | Python entry point |
| `/usr/share/byte-cardputerzero/byte_app/` | Application modules |
| `/usr/share/byte-cardputerzero/assets/` | Byte runtime assets |
| `/usr/share/APPLaunch/applications/byte-cardputerzero.desktop` | Official launcher discovery directory |
| `/usr/share/APPLaunch/share/images/byte-cardputerzero.png` | Unique launcher icon; no template filename collision |
| `/usr/share/doc/byte-cardputerzero/` | Package documentation and license, when present |

The desktop file uses an absolute `Exec`, `Terminal=false`, and an icon path
relative to APPLaunch's asset root, matching the [official desktop template](https://github.com/CardputerZero/Template/blob/477fa6d217b683e3084c361a757f03dc8ca9f753/cmake/templates/app.desktop.in).
Byte installs no services, maintainer scripts, system configuration, permission
rules, autostart entries, or launcher replacement. The `.deb` declares only
`python3 (>= 3.11)` and `python3-pil (>= 9.2)` as runtime dependencies.

## Foreground handoff and return

The [official launcher handoff](https://github.com/CardputerZero/launcher/blob/d59f15918c473bc61de13b4960d69ce0e7514899/projects/APPLaunch/main/ui/launch.cpp)
pauses its lock-screen activity, clears its input group, and disables its LVGL
timers while `ExecBlocking` supervises an external application. Once the process
exits, APPLaunch restores its home input group, timers, screen refresh, and
lock-screen idle interval. Byte returns by closing its resources and exiting;
it must not restart or kill APPLaunch.

The [external runner](https://github.com/CardputerZero/launcher/blob/d59f15918c473bc61de13b4960d69ce0e7514899/ext_components/cp0_lvgl/src/cp0/cp0_external_app_runner.cpp)
shares the keyboard with the child without `EVIOCGRAB`, supervises the entire
child process group, and can send SIGTERM followed by SIGKILL after held ESC.
Byte therefore remains a foreground process, does not exclusively grab the
keyboard, and handles normal termination for persistence and cleanup.

The [execution policy](https://github.com/CardputerZero/launcher/blob/d59f15918c473bc61de13b4960d69ce0e7514899/ext_components/cp0_lvgl/src/cp0/cp0_process_commands.cpp)
selects the configured `run_as_user` or a regular login user, sets that user's
HOME, and changes to that home directory. Runtime assets use application-relative
absolute paths; writable state belongs in the user's XDG directory. Byte does
not rely on APPLaunch's working directory or root privileges.

## Physical keyboard contract

The [official input documentation](https://github.com/CardputerZero/launcher/blob/d59f15918c473bc61de13b4960d69ce0e7514899/docs/launcher-project-guide/07-input-system-and-key-mapping.md)
and external runner identify the stock keyboard path as
`/dev/input/by-path/platform-3f804000.i2c-event`, with an override through
`APPLAUNCH_LINUX_KEYBOARD_DEVICE`. Byte respects the explicit device selection
and uses Linux evdev events only while it is open in the foreground. No key
history or typed text is saved. Byte uses physical navigation keys and on-screen
shortcut hints; the official starter's `4`–`8` convention informs its compact
navigation. Refer to the project README for Byte's precise key bindings.

The user reports `/dev/fb0` at 320 × 170, 16-bit RGB565, plus video/input/audio
group permissions, Python 3.13.5, pygame 2.6.1, Pillow, and 137 MiB free RAM at
test time. Those facts guide this first milestone. They must be rechecked on the
device before treating hardware compatibility and memory use as verified.

## Building the package on macOS or Linux

```sh
python3 -m unittest discover -s tests -v
python3 tools/build_package.py
```

The standard-library builder writes
`dist/byte-cardputerzero_0.2.0_all.deb`. It creates a Debian `ar` container with
`debian-binary`, `control.tar.gz`, and `data.tar.gz`, without requiring dpkg,
Docker, a cross-compiler, root, or network access. Archive ownership is root,
entry-point mode is 0755, and ordinary files are 0644. Content ordering and
metadata are deterministic. Set `SOURCE_DATE_EPOCH` to an integer Unix timestamp
to select the archive timestamp; otherwise it uses zero. Building and staging
never install the app or modify device configuration.

Optional `packaging/build.sh`, `packaging/stage.sh`, `packaging/meta.env`, and
`packaging/app.desktop.in` implement the custom-example interface in the
inspected AppBuilder `scripts/pack-deb.sh`. The stage hook receives its temporary
`STAGE` and copies the same payload. Use Byte's own builder for this milestone:
the upstream example packager appends its own revision and original-maintainer
metadata. The manifest contains only packaging fields. It does not make this
local project an AppStore listing or authorize publishing. Store publication
requires separately supplied ownership/listing details and review; no fabricated
identity, public repository URL, share code, screenshot, or recording is included.

## Device verification still required

With actual SSH access, first inspect the installed APPLaunch version, desktop
entry format, framebuffer metadata, selected keyboard identity, and dependency
package status without changing system configuration. Install the reviewed
local package only when that access and installation scope are established.
Then launch from the physical launcher, exercise each navigation action, timer,
pause/resume, completion, settings and restart recovery, and verify ordinary
exit and launcher-requested termination both return cleanly to home. Measure RAM
and CPU on the device and check that no orphan process remains. No camera,
screen-capture, microphone, activity-monitoring, network client or keystroke
logging is included in this offline milestone.
