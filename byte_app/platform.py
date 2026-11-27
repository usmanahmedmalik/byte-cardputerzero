"""Foreground-only display and keyboard adapters; no input is recorded."""
from __future__ import annotations

import ctypes
import glob
import mmap
import os
from pathlib import Path
import struct
import sys

from PIL import Image, ImageChops

WIDTH, HEIGHT = 320, 170
FBIOGET_VSCREENINFO = 0x4600
FBIOGET_FSCREENINFO = 0x4602
_RED_HIGH = tuple(value & 248 for value in range(256))
_GREEN_HIGH = tuple(value >> 5 for value in range(256))
_GREEN_LOW = tuple((value & 28) << 3 for value in range(256))
_BLUE_LOW = tuple(value >> 3 for value in range(256))


def _rgb565_bytes(image):
    """Pack little-endian RGB565 with Pillow's C loops rather than Python pixels."""
    if image.mode != "RGB":
        image = image.convert("RGB")
    red, green, blue = image.split()
    low = ImageChops.add(green.point(_GREEN_LOW), blue.point(_BLUE_LOW))
    high = ImageChops.add(red.point(_RED_HIGH), green.point(_GREEN_HIGH))
    # LA's raw memory layout is two interleaved bytes: low pixel byte, high byte.
    return Image.merge("LA", (low, high)).tobytes()


class Bitfield(ctypes.Structure):
    _fields_ = [(name, ctypes.c_uint32) for name in ("offset", "length", "msb_right")]


class VariableInfo(ctypes.Structure):
    _fields_ = (
        [(name, ctypes.c_uint32) for name in (
            "xres", "yres", "xres_virtual", "yres_virtual", "xoffset", "yoffset",
            "bits_per_pixel", "grayscale")]
        + [(name, Bitfield) for name in ("red", "green", "blue", "transp")]
        + [(name, ctypes.c_uint32) for name in (
            "nonstd", "activate", "height", "width", "accel_flags", "pixclock",
            "left_margin", "right_margin", "upper_margin", "lower_margin",
            "hsync_len", "vsync_len", "sync", "vmode", "rotate", "colorspace")]
        + [("reserved", ctypes.c_uint32 * 4)]
    )


class FixedInfo(ctypes.Structure):
    _fields_ = [
        ("id", ctypes.c_char * 16), ("smem_start", ctypes.c_ulong),
        ("smem_len", ctypes.c_uint32), ("type", ctypes.c_uint32),
        ("type_aux", ctypes.c_uint32), ("visual", ctypes.c_uint32),
        ("xpanstep", ctypes.c_uint16), ("ypanstep", ctypes.c_uint16),
        ("ywrapstep", ctypes.c_uint16), ("line_length", ctypes.c_uint32),
        ("mmio_start", ctypes.c_ulong), ("mmio_len", ctypes.c_uint32),
        ("accel", ctypes.c_uint32), ("capabilities", ctypes.c_uint16),
        ("reserved", ctypes.c_uint16 * 2),
    ]


def _screen_info(fd):
    import fcntl

    fixed = FixedInfo()
    variable = VariableInfo()
    fcntl.ioctl(fd, FBIOGET_FSCREENINFO, fixed, True)
    fcntl.ioctl(fd, FBIOGET_VSCREENINFO, variable, True)
    return fixed, variable


def _validate_screen(fixed, variable):
    channels = tuple((b.offset, b.length, b.msb_right)
                     for b in (variable.red, variable.green, variable.blue))
    if (variable.xres, variable.yres, variable.bits_per_pixel) != (WIDTH, HEIGHT, 16):
        raise ValueError("Byte requires a 320x170 16-bit framebuffer")
    if channels != ((11, 5, 0), (5, 6, 0), (0, 5, 0)) or variable.transp.length:
        raise ValueError("Byte requires an RGB565 framebuffer")
    if fixed.type != 0 or fixed.visual != 2 or variable.grayscale or variable.nonstd:
        raise ValueError("Byte requires standard packed-pixel true-color RGB565")
    if variable.vmode & 256:
        raise ValueError("Wrapped framebuffer offsets are unsupported")
    if (variable.xoffset + WIDTH > variable.xres_virtual
            or variable.yoffset + HEIGHT > variable.yres_virtual):
        raise ValueError("Visible framebuffer is outside virtual display bounds")
    if fixed.line_length < (variable.xoffset + WIDTH) * 2:
        raise ValueError("Framebuffer stride is too short")
    if not 0 < fixed.smem_len <= 64 * 1024 * 1024:
        raise ValueError("Unexpected framebuffer memory size")
    end = ((variable.yoffset + HEIGHT - 1) * fixed.line_length
           + (variable.xoffset + WIDTH) * 2)
    if end > fixed.smem_len:
        raise ValueError("Visible framebuffer exceeds mapped memory")


class FramebufferDisplay:
    """RGB565 display that restores only the visible pixels it owned on exit."""

    def __init__(self, device="/dev/fb0", sysfs="/sys/class/graphics/fb0"):
        # sysfs is retained for callers, but ioctl is the authoritative layout.
        self.device, self.sysfs = str(device), str(sysfs)
        self.fd = None
        self.memory = None
        self.original = None
        try:
            if not sys.platform.startswith("linux"):
                raise RuntimeError("Framebuffer mode requires Linux; use --backend desktop")
            self.fd = os.open(self.device, os.O_RDWR | os.O_CLOEXEC)
            fixed, variable = _screen_info(self.fd)
            _validate_screen(fixed, variable)
            self.stride = fixed.line_length
            self.offset = variable.yoffset * self.stride + variable.xoffset * 2
            self.memory = mmap.mmap(self.fd, fixed.smem_len, flags=mmap.MAP_SHARED,
                                    prot=mmap.PROT_READ | mmap.PROT_WRITE)
            self.original = [bytes(self.memory[self.offset + y * self.stride:
                                               self.offset + y * self.stride + WIDTH * 2])
                             for y in range(HEIGHT)]
        except BaseException:
            self.close()
            raise

    def present(self, image):
        if self.memory is None:
            raise RuntimeError("Display is closed")
        if image.size != (WIDTH, HEIGHT):
            raise ValueError("Rendered image must be 320x170")
        data = _rgb565_bytes(image)
        for y in range(HEIGHT):
            offset = self.offset + y * self.stride
            self.memory[offset:offset + WIDTH * 2] = data[y * WIDTH * 2:(y + 1) * WIDTH * 2]

    def close(self):
        try:
            if self.memory is not None:
                try:
                    if self.original is not None:
                        for y, row in enumerate(self.original):
                            offset = self.offset + y * self.stride
                            self.memory[offset:offset + WIDTH * 2] = row
                finally:
                    self.memory.close()
                    self.memory = None
                    self.original = None
        finally:
            if self.fd is not None:
                os.close(self.fd)
                self.fd = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


LINUX_KEYS = {
    1: "back", 5: "back", 6: "up", 7: "enter", 8: "down", 9: "right",
    12: "left", 13: "right", 14: "back", 16: "quit", 28: "enter", 31: "settings", 33: "focus",
    49: "new_chat", 20: "chat", 35: "history", 44: "left", 45: "down", 46: "right", 50: "menu", 57: "pause", 103: "up", 105: "left",
    106: "right", 108: "down", 96: "enter",
}
REPEAT_ACTIONS = frozenset(("up", "down", "left", "right"))
INPUT_EVENT = struct.Struct("@llHHI")
DEFAULT_KEYBOARD = "/dev/input/by-path/platform-3f804000.i2c-event"


def _has_keyboard_keys(path):
    try:
        words = Path(path).read_text(encoding="ascii").split()
        bits = sum(int(word, 16) << (index * ctypes.sizeof(ctypes.c_ulong) * 8)
                   for index, word in enumerate(reversed(words)))
        return all(bits & (1 << code) for code in (28, 30, 44, 57))
    except (OSError, ValueError):
        return False


def _keyboard_candidates(device=None):
    configured = device or os.environ.get("APPLAUNCH_LINUX_KEYBOARD_DEVICE")
    if configured:
        return [str(configured)]
    candidates = [DEFAULT_KEYBOARD] if Path(DEFAULT_KEYBOARD).exists() else []
    for path in sorted(glob.glob("/sys/class/input/event*/device/capabilities/key")):
        if _has_keyboard_keys(path):
            event = Path(path).parents[2].name
            candidate = "/dev/input/" + event
            if candidate not in candidates:
                candidates.append(candidate)
    return candidates


class EvdevKeyboard:
    """Read mapped app commands from one keyboard while Byte is foreground."""

    def __init__(self, device=None):
        self.fd = None
        self.pending = bytearray()
        from .text_input import TextInput
        self.text_input = TextInput()
        self.text_mode = False
        errors = []
        for candidate in _keyboard_candidates(device):
            try:
                self.fd = os.open(candidate, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
                self.device = candidate
                break
            except OSError as exc:
                errors.append(str(exc))
        if self.fd is None:
            raise OSError("Cannot open a keyboard. Set APPLAUNCH_LINUX_KEYBOARD_DEVICE "
                          "to its event device. " + "; ".join(errors))

    def poll(self):
        if self.fd is None:
            return []
        # Bound per-frame work so a noisy input device cannot starve rendering.
        for _ in range(8):
            try:
                data = os.read(self.fd, INPUT_EVENT.size * 64)
            except BlockingIOError:
                break
            if not data:
                raise OSError("The keyboard disconnected")
            self.pending.extend(data)
            if len(data) < INPUT_EVENT.size * 64:
                break
        result = []
        complete = len(self.pending) // INPUT_EVENT.size * INPUT_EVENT.size
        for _, _, kind, code, value in INPUT_EVENT.iter_unpack(self.pending[:complete]):
            if kind != 1:
                continue
            typed = self.text_input.feed(code, value)
            if self.text_mode:
                if typed:
                    result.append(typed)
            else:
                action = LINUX_KEYS.get(code)
                if action and (value == 1 or (value == 2 and action in REPEAT_ACTIONS)):
                    result.append(action)
        del self.pending[:complete]
        return result

    def set_text_mode(self, enabled):
        self.text_mode = enabled

    def close(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None
        self.pending.clear()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


class DesktopDisplay:
    """Pygame window for local development; never initializes audio."""

    def __init__(self, scale=3):
        if isinstance(scale, bool) or not isinstance(scale, int) or not 1 <= scale <= 6:
            raise ValueError("Preview scale must be an integer from 1 to 6")
        os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
        import pygame

        self.pygame = pygame
        self.closed = False
        self.scale = scale
        self.pressed = set()
        self.text_mode = False
        try:
            pygame.display.init()
            self.screen = pygame.display.set_mode((WIDTH * scale, HEIGHT * scale))
            pygame.display.set_caption("Byte · Cardputer Zero preview")
            self.key_map = {
                pygame.K_ESCAPE: "back", pygame.K_BACKSPACE: "back", pygame.K_4: "back",
                pygame.K_UP: "up", pygame.K_5: "up", pygame.K_DOWN: "down", pygame.K_7: "down",
                pygame.K_LEFT: "left", pygame.K_RIGHT: "right", pygame.K_8: "right",
                pygame.K_MINUS: "left", pygame.K_EQUALS: "right", pygame.K_PLUS: "right",
                pygame.K_RETURN: "enter", pygame.K_KP_ENTER: "enter", pygame.K_6: "enter",
                pygame.K_SPACE: "pause", pygame.K_q: "quit", pygame.K_m: "menu",
                pygame.K_n: "new_chat", pygame.K_t: "chat", pygame.K_x: "down", pygame.K_z: "left", pygame.K_c: "right",
                pygame.K_f: "focus", pygame.K_h: "history", pygame.K_s: "settings",
            }
            pygame.key.set_repeat(350, 100)
        except BaseException:
            self.close()
            raise

    def present(self, image):
        if self.closed:
            raise RuntimeError("Display is closed")
        if image.size != (WIDTH, HEIGHT):
            raise ValueError("Rendered image must be 320x170")
        surface = self.pygame.image.fromstring(image.convert("RGB").tobytes(), (WIDTH, HEIGHT), "RGB")
        if self.scale != 1:
            surface = self.pygame.transform.scale(surface, self.screen.get_size())
        self.screen.blit(surface, (0, 0))
        self.pygame.display.flip()

    def poll(self):
        result = []
        pygame = self.pygame
        for event in self.pygame.event.get():
            if event.type == self.pygame.QUIT:
                result.append("quit")
            elif event.type == self.pygame.KEYDOWN:
                if self.text_mode:
                    action = {pygame.K_ESCAPE:"back", pygame.K_BACKSPACE:"backspace", pygame.K_TAB:"tab",
                              pygame.K_RETURN:"enter", pygame.K_KP_ENTER:"enter", pygame.K_UP:"up", pygame.K_DOWN:"down",
                              pygame.K_LEFT:"edit_left", pygame.K_RIGHT:"edit_right", pygame.K_HOME:"edit_home",
                              pygame.K_END:"edit_end", pygame.K_DELETE:"delete"}.get(event.key)
                else:
                    action = self.key_map.get(event.key)
                repeated = event.key in self.pressed or getattr(event, "repeat", False)
                if action:
                    self.pressed.add(event.key)
                if action and (not repeated or action in REPEAT_ACTIONS or action in ("backspace", "delete", "edit_left", "edit_right")):
                    result.append(action)
            elif event.type == self.pygame.TEXTINPUT and self.text_mode:
                text = "".join(c for c in event.text if c.isprintable())
                if text:
                    result.append("text:" + text)
            elif event.type == self.pygame.KEYUP:
                self.pressed.discard(event.key)
            elif event.type == self.pygame.WINDOWFOCUSLOST:
                self.pressed.clear()
        return result

    def set_text_mode(self, enabled):
        if self.text_mode != enabled:
            self.text_mode = enabled
            self.pressed.clear()
            if enabled:
                self.pygame.key.start_text_input()
            else:
                self.pygame.key.stop_text_input()

    def close(self):
        if not self.closed:
            self.pygame.display.quit()
            self.pressed.clear()
            self.closed = True

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
