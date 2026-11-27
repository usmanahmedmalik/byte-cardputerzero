import ctypes
import mmap
import os
from pathlib import Path
import tempfile
import struct
import unittest
from unittest.mock import patch

from PIL import Image

from byte_app.platform import (
    DesktopDisplay, EvdevKeyboard, FixedInfo, FramebufferDisplay, INPUT_EVENT,
    VariableInfo, _has_keyboard_keys, _rgb565_bytes, _validate_screen,
)


def screen_info(stride=656, xoffset=2, yoffset=1):
    fixed, variable = FixedInfo(), VariableInfo()
    variable.xres, variable.yres, variable.bits_per_pixel = 320, 170, 16
    variable.xres_virtual, variable.yres_virtual = 328, 172
    variable.xoffset, variable.yoffset = xoffset, yoffset
    for channel, offset, length in ((variable.red, 11, 5), (variable.green, 5, 6), (variable.blue, 0, 5)):
        channel.offset, channel.length = offset, length
    fixed.line_length, fixed.smem_len, fixed.visual = stride, stride * 172, 2
    return fixed, variable


class FramebufferTests(unittest.TestCase):
    def test_rgb565_conversion_matches_reference_across_channel_values(self):
        pixels = [(value, value * 37 % 256, value * 53 % 256) for value in range(256)]
        image = Image.new("RGB", (256, 1))
        image.putdata(pixels)
        expected = b"".join(struct.pack("<H", ((r & 248) << 8) | ((g & 252) << 3) | (b >> 3))
                            for r, g, b in pixels)
        self.assertEqual(_rgb565_bytes(image), expected)

    def test_stride_offsets_rgb565_and_restore_on_exception(self):
        fixed, variable = screen_info()
        original = bytes([83]) * fixed.smem_len
        with tempfile.TemporaryDirectory() as directory:
            device = Path(directory) / "fb0"
            device.write_bytes(original)
            with patch("byte_app.platform.sys.platform", "linux"), patch(
                "byte_app.platform._screen_info", return_value=(fixed, variable)
            ):
                with self.assertRaisesRegex(RuntimeError, "leave"):
                    with FramebufferDisplay(device) as display:
                        display.present(Image.new("RGB", (320, 170), "red"))
                        data = device.read_bytes()
                        start = fixed.line_length + 4
                        self.assertEqual(data[start:start + 4], b"\x00\xf8\x00\xf8")
                        self.assertEqual(data[:start], original[:start])
                        self.assertEqual(data[start + 640:start + 656], original[start + 640:start + 656])
                        raise RuntimeError("leave")
                self.assertEqual(device.read_bytes(), original)
                display.close()
                self.assertIsNone(display.fd)

    def test_unsupported_layout_never_maps_or_writes(self):
        fixed, variable = screen_info()
        variable.red.offset = 0
        with tempfile.TemporaryFile() as device, patch("byte_app.platform.sys.platform", "linux"), patch(
            "byte_app.platform._screen_info", return_value=(fixed, variable)
        ), patch("byte_app.platform.mmap.mmap") as mapping:
            with self.assertRaisesRegex(ValueError, "RGB565"):
                FramebufferDisplay("/dev/null")
            mapping.assert_not_called()

    def test_bounds_and_format_validation(self):
        for field, value in (("line_length", 200), ("smem_len", 10), ("visual", 4)):
            fixed, variable = screen_info()
            setattr(fixed, field, value)
            with self.assertRaises(ValueError):
                _validate_screen(fixed, variable)


class KeyboardTests(unittest.TestCase):
    def test_only_commands_are_emitted_and_select_repeat_is_ignored(self):
        events = b"".join(INPUT_EVENT.pack(0, 0, kind, code, value) for kind, code, value in (
            (1, 30, 1), (1, 6, 1), (1, 6, 2), (1, 7, 1), (1, 7, 2),
            (1, 1, 0), (1, 1, 1), (1, 25, 1), (1, 25, 2), (1, 12, 1), (1, 13, 1), (0, 0, 0),
        ))
        read_fd, write_fd = os.pipe()
        os.set_blocking(read_fd, False)
        with patch("byte_app.platform._keyboard_candidates", return_value=["fake"]), patch(
            "byte_app.platform.os.open", return_value=read_fd
        ):
            keyboard = EvdevKeyboard()
            os.write(write_fd, events)
            self.assertEqual(keyboard.poll(), ["up", "up", "enter", "back", "pet", "left", "right"])
            self.assertEqual(keyboard.poll(), [])
            keyboard.close()
            keyboard.close()
        os.close(write_fd)

    def test_partial_events_are_buffered(self):
        event = INPUT_EVENT.pack(0, 0, 1, 33, 1)
        read_fd, write_fd = os.pipe()
        os.set_blocking(read_fd, False)
        with patch("byte_app.platform._keyboard_candidates", return_value=["fake"]), patch(
            "byte_app.platform.os.open", return_value=read_fd
        ):
            with EvdevKeyboard() as keyboard:
                os.write(write_fd, event[:5])
                self.assertEqual(keyboard.poll(), [])
                os.write(write_fd, event[5:])
                self.assertEqual(keyboard.poll(), ["focus"])
        os.close(write_fd)

    def test_capability_scan_excludes_non_keyboards(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "key"
            path.write_text("1f0000 0 0 0")
            self.assertFalse(_has_keyboard_keys(path))
            bits = sum(1 << code for code in (28, 30, 44, 57))
            path.write_text(hex(bits)[2:])
            self.assertTrue(_has_keyboard_keys(path))

    def test_explicit_keyboard_wins_over_scan(self):
        from byte_app.platform import _keyboard_candidates
        with patch.dict(os.environ, {"APPLAUNCH_LINUX_KEYBOARD_DEVICE": "/dev/selected"}):
            self.assertEqual(_keyboard_candidates(), ["/dev/selected"])
            self.assertEqual(_keyboard_candidates("/dev/explicit"), ["/dev/explicit"])


class DesktopTests(unittest.TestCase):
    def test_headless_window_input_render_and_cleanup_without_audio(self):
        with patch.dict(os.environ, {"SDL_VIDEODRIVER": "dummy"}):
            import pygame
            with DesktopDisplay(scale=1) as display:
                display.present(Image.new("RGB", (320, 170), "#88efb1"))
                pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_f))
                pygame.event.post(pygame.event.Event(pygame.QUIT))
                self.assertEqual(display.poll(), ["focus", "quit"])
                for key in (pygame.K_RETURN, pygame.K_RETURN, pygame.K_UP, pygame.K_UP):
                    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=key))
                self.assertEqual(display.poll(), ["enter", "up", "up"])
                pygame.event.post(pygame.event.Event(pygame.KEYUP, key=pygame.K_RETURN))
                pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
                self.assertEqual(display.poll(), ["enter"])
                for key in (pygame.K_MINUS, pygame.K_EQUALS, pygame.K_PLUS):
                    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=key))
                self.assertEqual(display.poll(), ["left", "right", "right"])
                self.assertIsNone(pygame.mixer.get_init())
            self.assertFalse(pygame.display.get_init())
            display.close()


if __name__ == "__main__":
    unittest.main()
