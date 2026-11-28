"""Read-only BMI270 input and bounded, foreground-lifetime motion detection."""
from dataclasses import dataclass
import math
from pathlib import Path
import threading
import time

G = 9.80665


def length(vector):
    return math.sqrt(sum(value*value for value in vector))


@dataclass(frozen=True)
class MotionFrame:
    timestamp: float
    available: bool = False
    tilt: float = 0
    lifted: bool = False
    event: str = ""
    tilt_y: float = 0


class Accelerometer:
    """Uses existing sysfs attributes; never enables buffers or changes settings."""
    def __init__(self, root="/sys/bus/iio/devices"):
        self.root = Path(root)
        self.device = None
        self.scales = None
        self.offsets = None

    def discover(self):
        self.device = None
        for path in sorted(self.root.glob("iio:device*")):
            try:
                if (path/"name").read_text().strip() != "bmi270":
                    continue
                scales, offsets = [], []
                for axis in "xyz":
                    raw = path/f"in_accel_{axis}_raw"
                    if not raw.is_file():
                        raise ValueError("Missing accelerometer axis")
                    scale_path = path/f"in_accel_{axis}_scale"
                    scale = float((scale_path if scale_path.exists() else path/"in_accel_scale").read_text())
                    offset_path = path/f"in_accel_{axis}_offset"
                    if not offset_path.exists():
                        offset_path = path/"in_accel_offset"
                    offset = float(offset_path.read_text()) if offset_path.exists() else 0
                    if not math.isfinite(scale) or not 0 < scale < 1 or not math.isfinite(offset):
                        raise ValueError("Invalid accelerometer scaling")
                    scales.append(scale)
                    offsets.append(offset)
                self.device, self.scales, self.offsets = path, scales, offsets
                return True
            except (OSError, ValueError):
                continue
        return False

    def read(self):
        if self.device is None:
            raise OSError("Motion sensor unavailable")
        values = tuple((float((self.device/f"in_accel_{axis}_raw").read_text())+offset)*scale
                       for axis,offset,scale in zip("xyz",self.offsets,self.scales))
        if not all(math.isfinite(value) and abs(value) < G*32 for value in values):
            raise ValueError("Invalid acceleration")
        return values


class MotionTracker:
    """Estimates pickup/set-down from movement and a calibrated resting pose.

    A stationary hand and stationary desk are physically indistinguishable to an
    accelerometer. Returning still near the starting pose is treated as set-down.
    """
    def __init__(self, axis=0, inverted=False, inverted_y=False):
        self.axis = axis
        self.sign = -1 if inverted else 1
        self.sign_y = -1 if inverted_y else 1
        self.previous = None
        self.filtered = None
        self.rest = None
        self.calibration = []
        self.last_time = None
        self.moving_since = None
        self.still_since = None
        self.lifted_since = None
        self.cooldown_until = 0
        self.lifted = False

    def update(self, now, acceleration):
        if not math.isfinite(now):
            raise ValueError("Invalid sample time")
        if len(acceleration) != 3 or not all(math.isfinite(v) for v in acceleration):
            raise ValueError("Invalid acceleration")
        if self.last_time is not None and (now <= self.last_time or now-self.last_time > .7):
            self.__init__(self.axis,self.sign < 0,self.sign_y < 0)
        dt = .1 if self.last_time is None else now-self.last_time
        jerk = 0 if self.previous is None else length(tuple(a-b for a,b in zip(acceleration,self.previous)))/G
        self.previous, self.last_time = acceleration, now
        alpha = 1-math.exp(-dt/.10)
        self.filtered = acceleration if self.filtered is None else tuple(a+(b-a)*alpha for a,b in zip(self.filtered,acceleration))
        if self.rest is None:
            if .8*G < length(acceleration) < 1.2*G and jerk < .045:
                if self.calibration and length(tuple(a-b for a,b in zip(acceleration,self.calibration[0]))) > .06*G:
                    self.calibration.clear()
                self.calibration.append(acceleration)
            else:
                self.calibration.clear()
            if len(self.calibration) >= 10:
                self.rest = tuple(sum(row[i] for row in self.calibration)/len(self.calibration) for i in range(3))
                self.calibration.clear()
            return MotionFrame(now)
        difference = length(tuple(a-b for a,b in zip(self.filtered,self.rest)))/G
        dynamic = length(tuple(a-b for a,b in zip(acceleration,self.filtered)))/G
        vertical, depth = [i for i in range(3) if i != self.axis]
        def angles(vector):
            return (math.atan2(vector[self.axis],math.hypot(vector[vertical],vector[depth])),
                    math.atan2(vector[vertical],vector[depth]))
        current, resting = angles(self.filtered), angles(self.rest)
        def normalized(delta, sign):
            delta = math.atan2(math.sin(delta),math.cos(delta))
            value = delta/math.radians(25)*sign
            return 0 if abs(value) < .045 else max(-1,min(1,value))
        tilt = normalized(current[0]-resting[0],self.sign)
        tilt_y = normalized(current[1]-resting[1],self.sign_y)
        moving = jerk > .075 or dynamic > .10 or difference > .18
        event = ""
        if not self.lifted:
            self.moving_since = (self.moving_since if self.moving_since is not None else now) if moving else None
            if self.moving_since is not None and now-self.moving_since >= .18 and now >= self.cooldown_until:
                self.lifted = True
                self.lifted_since = now
                self.still_since = None
                event = "pickup"
        else:
            still = jerk < .04 and dynamic < .05 and difference < .10
            self.still_since = (self.still_since if self.still_since is not None else now) if still else None
            if self.still_since is not None and now-self.still_since >= .8 and now-self.lifted_since >= 1:
                self.lifted = False
                self.cooldown_until = now+1.5
                self.moving_since = self.still_since = None
                event = "setdown"
        return MotionFrame(now,True,tilt,self.lifted,event,tilt_y)


class MotionMonitor:
    """One daemon worker only while the app is open; no sample logging."""
    def __init__(self, root="/sys/bus/iio/devices", axis=0, inverted=False, inverted_y=False):
        self.reader = Accelerometer(root)
        self.axis, self.inverted = axis, inverted
        self.inverted_y = inverted_y
        self.stop = threading.Event()
        self.reset = threading.Event()
        self.lock = threading.Lock()
        self.latest = MotionFrame(0)
        self.pending = []
        self.worker = None

    def __enter__(self):
        self.worker = threading.Thread(target=self._run,daemon=True,name="byte-motion")
        self.worker.start()
        return self

    def _run(self):
        tracker = MotionTracker(self.axis,self.inverted,self.inverted_y)
        while not self.stop.is_set():
            try:
                if self.reset.is_set():
                    tracker = MotionTracker(self.axis,self.inverted,self.inverted_y)
                    with self.lock:
                        self.latest = MotionFrame(time.monotonic())
                        self.pending.clear()
                    self.reset.clear()
                if self.reader.device is None and not self.reader.discover():
                    self.stop.wait(3)
                    continue
                frame = tracker.update(time.monotonic(),self.reader.read())
                with self.lock:
                    self.latest = frame
                    if frame.event:
                        self.pending = (self.pending+[frame])[-2:]
                self.stop.wait(.1)
            except (OSError,ValueError):
                self.reader.device = None
                tracker = MotionTracker(self.axis,self.inverted,self.inverted_y)
                with self.lock:
                    self.latest = MotionFrame(time.monotonic())
                    self.pending.clear()
                self.stop.wait(3)

    def poll(self, now):
        with self.lock:
            if now-self.latest.timestamp > .7:
                self.pending.clear()
                return MotionFrame(now)
            if self.pending:
                frame = self.pending.pop(0)
                return frame if now-frame.timestamp <= .7 else MotionFrame(now)
            frame = self.latest
            return MotionFrame(frame.timestamp,frame.available,frame.tilt,frame.lifted,tilt_y=frame.tilt_y)

    def close(self):
        self.stop.set()
        if self.worker:
            self.worker.join(timeout=.25)

    def recenter(self):
        self.reset.set()

    def __exit__(self,*_):
        self.close()
