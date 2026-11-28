# Motion reactions — Byte 0.5.1

Byte reads the factory BMI270 accelerometer through existing Linux IIO sysfs
attributes. It discovers the device by `name`, reads `in_accel_{x,y,z}_raw`,
and applies an axis/common offset and scale: `(raw + offset) * scale` in m/s².
It never changes sampling frequency, range, buffers, permissions or OS settings.

Primary interface references:

- [Linux IIO sysfs ABI](https://github.com/torvalds/linux/blob/master/Documentation/ABI/testing/sysfs-bus-iio)
- [Linux BMI270 driver](https://github.com/torvalds/linux/blob/master/drivers/iio/imu/bmi270/bmi270_core.c)

## User experience

Launch Byte with the device still in its normal resting position for about a
second. It learns that pose without saving any samples. A sustained movement
or substantial orientation change produces a short surprised expression,
wakes a sleeping character and makes the feet dangle. Filtered two-axis tilt
moves the whole character in the tilt direction, with rotation, kicking feet
and a damped return to centre. Roughly 25 degrees gives full travel. Home can
travel about 65 pixels horizontally; vertical travel is bounded by the screen.
The character scales down by up to 20% while moving to make room. Exact sprite
bounds keep it outside the clock, footer and focus timer. Returning still near the resting pose
produces a short squash/bounce, then the character settles.

An accelerometer measures acceleration and orientation relative to gravity;
it cannot distinguish a stationary hand from a stationary desk. "Pickup" and
"set-down" are movement estimates. Very slow level lifts can be missed, and
resting at a substantially different angle can remain classified as held.
On home, press **R** while still to learn a new resting pose. Recentring does
not change focus progress, XP or other persistent settings.

The focus screen retains its normal expression and receives only one quarter
of the movement. Home also uses gentle motion and stays awake while a focus
timer runs in the background. Motion never changes screens, pauses/starts
timers or awards XP. Explicit keyboard petting remains a separate reaction.

![Simulated motion on home and during focus](previews/byte-motion.gif)

The preview uses synthetic accelerometer values through the real tracker and
the same renderer as the device; it is not a device screen capture.

## Bounds and lifecycle

The worker runs only for framebuffer mode while Byte is open, reading at most
about 10 samples per second. It smooths motion over time, uses a dead zone and
requires sustained movement so a brief desk bump does not count as pickup.
Set-down requires quiet readings near the starting pose for roughly a second,
with a cooldown to avoid repeated bouncing. Startup calibration requires ten
stable readings, and is restarted if those readings drift.

Snapshots and event delivery are bounded. Events are consumed once; samples
older than 0.7 seconds are discarded. Missing/unreadable sensors and invalid
samples disable movement quietly, retry discovery later, and leave the timer
and keyboard usable. Reads take place in a daemon worker so a slow sensor does
not stall the UI. Closing Byte signals the worker and waits at most 0.25 seconds;
there is no service or process left polling after app exit. No motion history
is logged, saved, uploaded or included in progress backups.

Desktop preview stays sensor-free. `--check` opens neither display, keyboard
nor motion hardware. Advanced device options are `--no-motion`,
`--motion-axis x|y|z` (default x) and `--invert-motion`. The options allow
direction tuning without changing the kernel or sensor configuration.
`--invert-vertical-motion` reverses up/down. Vertical tilt uses relative gravity
angles, so it works from both flat and upright resting orientations.

## Verification on 28 November 2026

The actual device exposes BMI270 at `/sys/bus/iio/devices/iio:device1`.
The existing accelerometer scale was 0.002394 m/s² per raw unit, with a 100 Hz
hardware sampling frequency. A brief read-only resting check measured gravity
near 9.8 m/s² and a maximum adjacent-sample change near 0.039 m/s². A five-second
worker check calibrated successfully, delivered 39 ready frames, produced no
resting pickup events or tilt, and joined cleanly. The standalone worker check
used 12.2 MiB peak RSS; this is not the full rendered app's memory measurement.

Automated checks cover SI conversion, read-only files, sensor absence, worker
cleanup, stale snapshots, event delivery, startup calibration, noise, brief
bumps, simulated pickup/set-down, smoothing/direction, focus/XP continuity and
screen bounds. Physical pickup feel and left/right direction still need the
user's acceptance on the installed update.

## 0.5.1 feedback change

The user found 0.5.0 too subtle. This update replaces the small opposing lean
with whole-body travel in the tilt direction, adds a second movement axis and
reduces filtering delay. Rendering uses a small transparent sprite for rotation
and clamped positioning. Synthetic checks verify visible left/right/up/down
travel, a smooth return, upright calibration and safe bounds at growth stages.
Physical direction and feel still need acceptance on the updated app.
