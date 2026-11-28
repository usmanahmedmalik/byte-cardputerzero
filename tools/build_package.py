#!/usr/bin/env python3
"""Build an APPLaunch .deb using Python's standard library, including on macOS."""
from __future__ import annotations

import argparse
import gzip
import io
import json
import os
from pathlib import Path, PurePosixPath
import tarfile
import tempfile

PACKAGE_NAME = "byte-cardputerzero"
VERSION = "0.5.1"
ARCHITECTURE = "all"
DEPENDS = "python3 (>= 3.11), python3-pil (>= 9.2)"
MAINTAINER = "Usman Ahmed Malik <usmanmalik.me@gmail.com>"
APP_ROOT = f"usr/share/{PACKAGE_NAME}"
LAUNCHER_ROOT = "usr/share/APPLaunch"
PROJECT_ROOT = Path(__file__).resolve().parents[1]


def source_epoch(value: str | int | None = None) -> int:
    """Use an explicit epoch, SOURCE_DATE_EPOCH, or zero for reproducible builds."""
    raw = value if value is not None else os.environ.get("SOURCE_DATE_EPOCH", "0")
    try:
        epoch = int(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError("SOURCE_DATE_EPOCH must be an integer") from exc
    if not 0 <= epoch <= 0xFFFFFFFF:
        raise ValueError("SOURCE_DATE_EPOCH must be between 0 and 4294967295")
    return epoch


def payload(project: Path = PROJECT_ROOT) -> dict[str, tuple[bytes, int]]:
    """Select only app source/assets and the explicitly named launcher files."""
    project = Path(project)
    manifest = json.loads((project / "app-builder.json").read_text(encoding="utf-8"))
    if manifest.get("package_name") != PACKAGE_NAME or manifest.get("version") != VERSION:
        raise ValueError("app-builder.json package/version disagree with the package builder")
    required = (project / "main.py", project / "assets/icon.png",
                project / "packaging/byte-cardputerzero",
                project / "packaging/byte-cardputerzero.desktop")
    for path in required:
        if not path.is_file() or path.is_symlink():
            raise ValueError(f"Missing regular package input: {path.relative_to(project)}")
    sources = [project / "main.py", *sorted((project / "byte_app").rglob("*.py"))]
    if len(sources) == 1:
        raise ValueError("byte_app must contain Python source files")
    files: dict[str, tuple[bytes, int]] = {}
    for path in sources:
        if path.is_symlink() or any(part.startswith(".") for part in path.relative_to(project).parts):
            raise ValueError(f"Unsafe package source: {path.relative_to(project)}")
        content = path.read_bytes()
        compile(content, str(path), "exec")
        files[f"{APP_ROOT}/{path.relative_to(project).as_posix()}"] = (content, 0o644)
    for path in sorted((project / "assets").rglob("*")):
        relative = path.relative_to(project)
        if path.is_symlink():
            raise ValueError(f"Asset symlinks are not packaged: {relative}")
        if path.is_file() and not any(part.startswith(".") for part in relative.parts):
            files[f"{APP_ROOT}/{relative.as_posix()}"] = (path.read_bytes(), 0o644)
    files[f"usr/bin/{PACKAGE_NAME}"] = (required[2].read_bytes(), 0o755)
    files[f"{LAUNCHER_ROOT}/applications/{PACKAGE_NAME}.desktop"] = (required[3].read_bytes(), 0o644)
    files[f"{LAUNCHER_ROOT}/share/images/{PACKAGE_NAME}.png"] = (required[1].read_bytes(), 0o644)
    for name in ("README.md", "LICENSE"):
        path = project / name
        if path.is_file() and not path.is_symlink():
            files[f"usr/share/doc/{PACKAGE_NAME}/{name}"] = (path.read_bytes(), 0o644)
    return files


def tar_gz(files: dict[str, tuple[bytes, int]], epoch: int) -> bytes:
    """Create root-owned deterministic tar/gzip bytes without host metadata."""
    directories: set[str] = set()
    for name in files:
        path = PurePosixPath(name)
        if path.is_absolute() or ".." in path.parts:
            raise ValueError(f"Unsafe archive path: {name}")
        directories.update(str(parent) for parent in path.parents if str(parent) != ".")
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w", format=tarfile.USTAR_FORMAT) as archive:
        for name in sorted(directories | set(files)):
            info = tarfile.TarInfo("./" + name)
            info.uid = info.gid = 0
            info.uname = info.gname = "root"
            info.mtime = epoch
            if name in directories:
                info.type = tarfile.DIRTYPE
                info.mode = 0o755
                archive.addfile(info)
            else:
                content, mode = files[name]
                info.mode, info.size = mode, len(content)
                archive.addfile(info, io.BytesIO(content))
    compressed = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=compressed, mtime=epoch, compresslevel=9) as output:
        output.write(raw.getvalue())
    return compressed.getvalue()


def ar_member(name: str, content: bytes, epoch: int) -> bytes:
    header = (f"{name + '/':<16}{epoch:<12}{0:<6}{0:<6}"
              f"{0o100644:<8o}{len(content):<10}`\n").encode("ascii")
    if len(header) != 60:
        raise ValueError("Invalid ar header")
    return header + content + (b"\n" if len(content) % 2 else b"")


def control(files: dict[str, tuple[bytes, int]]) -> bytes:
    size_kib = (sum(len(content) for content, _ in files.values()) + 1023) // 1024
    return (f"Package: {PACKAGE_NAME}\nVersion: {VERSION}\nArchitecture: {ARCHITECTURE}\n"
            f"Maintainer: {MAINTAINER}\nSection: utils\nPriority: optional\n"
            f"Depends: {DEPENDS}\nInstalled-Size: {size_kib}\n"
            "Description: Byte companion and focus timer for Cardputer Zero\n"
            " A lightweight keyboard-controlled companion with local settings,\n"
            " focus session history and experience points.\n").encode("utf-8")


def build_package(project: Path = PROJECT_ROOT, output: Path | None = None,
                  epoch: int | None = None) -> Path:
    epoch = source_epoch(epoch)
    files = payload(project)
    members = (("debian-binary", b"2.0\n"),
               ("control.tar.gz", tar_gz({"control": (control(files), 0o644)}, epoch)),
               ("data.tar.gz", tar_gz(files, epoch)))
    package = b"!<arch>\n" + b"".join(ar_member(name, data, epoch) for name, data in members)
    output = output or Path(project) / "dist" / f"{PACKAGE_NAME}_{VERSION}_{ARCHITECTURE}.deb"
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(prefix=".byte-package-", dir=output.parent, delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(package)
        temporary.chmod(0o644)
        os.replace(temporary, output)
    finally:
        if temporary and temporary.exists():
            temporary.unlink()
    return output


def stage_payload(destination: Path, project: Path = PROJECT_ROOT) -> None:
    """Stage files for the official AppBuilder example packaging interface."""
    destination = Path(destination).resolve()
    if destination == Path("/") or destination == Path(project).resolve():
        raise ValueError("Staging requires a separate temporary directory")
    for relative, (content, mode) in payload(project).items():
        target = destination / relative
        if not target.resolve().is_relative_to(destination) or target.is_symlink():
            raise ValueError("Staging path escapes the temporary directory")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        target.chmod(mode)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Output .deb path (default: dist/)")
    parser.add_argument("--stage", type=Path, help="Stage payload in a temporary root, without installing")
    parser.add_argument("--check", action="store_true", help="Validate package inputs without writing files")
    args = parser.parse_args()
    if sum((args.output is not None, args.stage is not None, args.check)) > 1:
        parser.error("Choose only one of --output, --stage, or --check")
    try:
        if args.check:
            source_epoch()
            print(f"Validated {len(payload())} package files")
        elif args.stage is not None:
            stage_payload(args.stage)
            print(f"Staged Byte payload in {args.stage}")
        else:
            print(build_package(output=args.output))
    except (OSError, ValueError, SyntaxError, json.JSONDecodeError) as exc:
        parser.exit(1, f"Package build failed: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
