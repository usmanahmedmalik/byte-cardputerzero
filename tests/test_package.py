"""Validate the actual Debian archive, not a host-dependent build command."""
from __future__ import annotations

import importlib.util
import io
import json
import os
from pathlib import Path
import struct
import tarfile
import tempfile
import unittest
from unittest.mock import patch

_BUILDER = Path(__file__).resolve().parents[1] / "tools/build_package.py"
_SPEC = importlib.util.spec_from_file_location("byte_package_builder", _BUILDER)
builder = importlib.util.module_from_spec(_SPEC)
assert _SPEC and _SPEC.loader
_SPEC.loader.exec_module(builder)


def read_ar(data: bytes) -> dict[str, bytes]:
    if not data.startswith(b"!<arch>\n"):
        raise AssertionError("Invalid Debian ar magic")
    offset = 8
    result = {}
    while offset < len(data):
        header = data[offset:offset + 60]
        if len(header) != 60 or header[58:60] != b"`\n":
            raise AssertionError("Invalid ar member header")
        name = header[:16].decode("ascii").strip().rstrip("/")
        size = int(header[48:58])
        if name in result:
            raise AssertionError("Duplicate ar member")
        result[name] = data[offset + 60:offset + 60 + size]
        if len(result[name]) != size:
            raise AssertionError("Truncated ar member")
        offset += 60 + size + size % 2
    if offset != len(data):
        raise AssertionError("Invalid ar padding")
    return result


def read_tar(data: bytes):
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        infos = archive.getmembers()
        files = {info.name.removeprefix("./"): archive.extractfile(info).read()
                 for info in infos if info.isfile()}
        return infos, files


class PackageTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / "app"
        self.root.mkdir()
        fixture = {
            "main.py": b"from byte_app.app import main\nmain()\n",
            "byte_app/__init__.py": b"",
            "byte_app/app.py": b"def main():\n    return 0\n",
            "assets/icon.png": b"\x89PNG\r\n\x1a\nfixture",
            "assets/nested/font.txt": b"asset fixture",
            "README.md": b"Byte fixture\n",
            "LICENSE": b"fixture license\n",
        }
        for path, data in fixture.items():
            target = self.root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        (self.root / "packaging").mkdir()
        for name in ("byte-cardputerzero", "byte-cardputerzero.desktop"):
            (self.root / "packaging" / name).write_bytes((_BUILDER.parents[1] / "packaging" / name).read_bytes())
        (self.root / "app-builder.json").write_text(json.dumps({
            "package_name": "byte-cardputerzero", "version": "0.2.0"}), encoding="utf-8")

    def build(self, epoch=1234567890):
        return builder.build_package(self.root, epoch=epoch).read_bytes()

    def test_debian_container_and_control(self):
        members = read_ar(self.build())
        self.assertEqual(list(members), ["debian-binary", "control.tar.gz", "data.tar.gz"])
        self.assertEqual(members["debian-binary"], b"2.0\n")
        _, files = read_tar(members["control.tar.gz"])
        self.assertEqual(set(files), {"control"})  # No scripts or service installation hooks.
        control = files["control"].decode()
        for field in ("Package: byte-cardputerzero\n", "Version: 0.2.0\n",
                      "Architecture: all\n", "Maintainer: Usman Ahmed Malik <usmanmalik.me@gmail.com>\n",
                      "Depends: python3 (>= 3.11), python3-pil (>= 9.2)\n"):
            self.assertIn(field, control)

    def test_payload_paths_modes_and_launcher_contract(self):
        members = read_ar(self.build())
        infos, files = read_tar(members["data.tar.gz"])
        self.assertEqual(set(files), {
            "usr/bin/byte-cardputerzero",
            "usr/share/byte-cardputerzero/main.py",
            "usr/share/byte-cardputerzero/byte_app/__init__.py",
            "usr/share/byte-cardputerzero/byte_app/app.py",
            "usr/share/byte-cardputerzero/assets/icon.png",
            "usr/share/byte-cardputerzero/assets/nested/font.txt",
            "usr/share/APPLaunch/applications/byte-cardputerzero.desktop",
            "usr/share/APPLaunch/share/images/byte-cardputerzero.png",
            "usr/share/doc/byte-cardputerzero/README.md",
            "usr/share/doc/byte-cardputerzero/LICENSE",
        })
        self.assertEqual(len(infos), len({item.name for item in infos}))
        for info in infos:
            self.assertFalse(info.name.startswith("/"))
            self.assertNotIn("..", Path(info.name).parts)
            self.assertEqual((info.uid, info.gid), (0, 0))
            self.assertEqual((info.uname, info.gname), ("root", "root"))
            expected = 0o755 if info.isdir() or info.name == "./usr/bin/byte-cardputerzero" else 0o644
            self.assertEqual(info.mode, expected)
            self.assertTrue(info.isdir() or info.isfile())
        wrapper = files["usr/bin/byte-cardputerzero"].decode()
        self.assertIn('exec /usr/bin/python3 /usr/share/byte-cardputerzero/main.py --backend framebuffer "$@"', wrapper)
        desktop = files["usr/share/APPLaunch/applications/byte-cardputerzero.desktop"].decode()
        self.assertIn("Exec=/usr/bin/byte-cardputerzero\n", desktop)
        self.assertIn("Icon=share/images/byte-cardputerzero.png\n", desktop)
        self.assertIn("Terminal=false\n", desktop)
        self.assertFalse(any("systemd" in name or name.startswith("etc/") for name in files))

    def test_reproducible_despite_host_timestamps_and_modes(self):
        first = self.build()
        for path in self.root.rglob("*"):
            if path.is_file():
                os.utime(path, (10, 20))
                path.chmod(0o600)
        self.assertEqual(first, self.build())
        self.assertNotEqual(first, self.build(epoch=1234567891))
        members = read_ar(first)
        for name in ("control.tar.gz", "data.tar.gz"):
            self.assertEqual(struct.unpack("<I", members[name][4:8])[0], 1234567890)
            infos, _ = read_tar(members[name])
            self.assertTrue(all(info.mtime == 1234567890 for info in infos))

    def test_epoch_environment_validation(self):
        with patch.dict(os.environ, {"SOURCE_DATE_EPOCH": "42"}):
            self.assertEqual(builder.source_epoch(), 42)
        for value in ("yesterday", -1, 0x100000000):
            with self.subTest(value=value), self.assertRaises(ValueError):
                builder.source_epoch(value)

    def test_staging_only_writes_inside_temporary_root(self):
        stage = Path(self.temporary.name) / "stage"
        builder.stage_payload(stage, self.root)
        self.assertTrue((stage / "usr/bin/byte-cardputerzero").is_file())
        self.assertFalse((stage / "DEBIAN").exists())
        for relative, (content, mode) in builder.payload(self.root).items():
            self.assertEqual((stage / relative).read_bytes(), content)
            self.assertEqual((stage / relative).stat().st_mode & 0o777, mode)
        with self.assertRaises(ValueError):
            builder.stage_payload(Path("/"), self.root)
        with self.assertRaises(ValueError):
            builder.stage_payload(self.root, self.root)

    def test_staging_rejects_symlink_escape_before_writing(self):
        stage = Path(self.temporary.name) / "stage"
        outside = Path(self.temporary.name) / "outside"
        stage.mkdir()
        outside.mkdir()
        (stage / "usr").symlink_to(outside, target_is_directory=True)
        with self.assertRaises(ValueError):
            builder.stage_payload(stage, self.root)
        self.assertEqual(list(outside.iterdir()), [])

    def test_invalid_inputs_fail_before_package_is_written(self):
        (self.root / "byte_app/app.py").write_text("broken python :\n", encoding="utf-8")
        with self.assertRaises(SyntaxError):
            self.build()
        self.assertFalse((self.root / "dist").exists())

    def test_asset_symlinks_are_rejected(self):
        (self.root / "assets/unsafe").symlink_to(self.root / "README.md")
        with self.assertRaises(ValueError):
            self.build()

    def test_manifest_version_must_match(self):
        (self.root / "app-builder.json").write_text(json.dumps({
            "package_name": "byte-cardputerzero", "version": "9.0.0"}), encoding="utf-8")
        with self.assertRaises(ValueError):
            self.build()


if __name__ == "__main__":
    unittest.main()
