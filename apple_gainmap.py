"""Apple-compatible ISO Adaptive HDR HEIC from the current Ultra HDR rendition."""
from __future__ import annotations

from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import threading

import numpy as np

_WRITER_LOCK = threading.Lock()
_WRITER: Path | None = None
_RUNTIME_DIRECTORY: tempfile.TemporaryDirectory | None = None


def apple_gainmap_available() -> bool:
    """The ISO auxiliary-data APIs used by the writer require macOS 15."""
    if sys.platform != "darwin":
        return False
    try:
        return int(platform.mac_ver()[0].split(".")[0]) >= 15
    except ValueError:
        return False


def _writer_path() -> Path:
    global _WRITER, _RUNTIME_DIRECTORY
    with _WRITER_LOCK:
        if _WRITER is not None and _WRITER.is_file():
            return _WRITER
        source_root = Path(__file__).resolve().parent
        bundle_root = Path(getattr(sys, "_MEIPASS", source_root))
        source = source_root / "scripts" / "apple_gainmap_writer.swift"
        for binary in (bundle_root / "apple_gainmap_writer", source_root / "bin" / "apple_gainmap_writer"):
            if binary.is_file() and (getattr(sys, "frozen", False) or not source.is_file()
                                     or binary.stat().st_mtime >= source.stat().st_mtime):
                _WRITER = binary
                return binary
        if getattr(sys, "frozen", False):
            raise RuntimeError("Apple Gain Map encoder is missing from this app. Rebuild the app with the native writer.")
        compiler = shutil.which("swiftc")
        if not compiler or not source.is_file():
            raise RuntimeError(
                "Apple Gain Map HEIC needs Xcode Command Line Tools when running from source. "
                "Install them and run scripts/build_apple_gainmap_writer.sh."
            )
        # Keep compilation and execution in a private directory owned by this
        # process, avoiding a shared, predictable executable in /tmp.
        _RUNTIME_DIRECTORY = tempfile.TemporaryDirectory(prefix="hdr-converter-swift-")
        runtime = Path(_RUNTIME_DIRECTORY.name)
        target = runtime / "apple_gainmap_writer"
        cache = runtime / "module-cache"
        cache.mkdir()
        result = subprocess.run(
            [compiler, "-module-cache-path", str(cache), "-target",
             f"{platform.machine()}-apple-macosx15.0", "-O", str(source), "-o", str(target)],
            capture_output=True, text=True,
        )
        if result.returncode:
            raise RuntimeError(f"Could not build the Apple Gain Map encoder: {result.stderr.strip()}")
        _WRITER = target
        return target


def validate_legacy_settings(settings) -> None:
    if settings.bw_sdr or settings.force_rgb_gainmap:
        raise ValueError("Apple Legacy uses a monochrome gain map. Select Adaptive HDR HEIC for B&W SDR or RGB gain-map options.")
    if settings.gainmap_gamma != 1.0:
        raise ValueError("Apple Legacy uses a fixed gain-map curve. Select Adaptive HDR HEIC for Gainmap Gamma.")


def encode_apple_gainmap(p3: np.ndarray, destination: str | Path, settings, *, legacy=False) -> Path:
    """Export the current Ultra HDR reference in either Apple HEIC format.

    Adaptive mode preserves the existing RGB gain-map metadata. Legacy mode
    derives a single luminance map from the same decoded HDR/SDR renditions.
    """
    if not apple_gainmap_available():
        raise RuntimeError("Apple HEIC export requires macOS 15 or newer.")
    if legacy:
        validate_legacy_settings(settings)
    from processing import encode_uhdr

    writer = _writer_path()
    destination = Path(destination)
    with tempfile.TemporaryDirectory(prefix="hdr-apple-gainmap-") as directory:
        reference = Path(directory) / "reference.uhdr.jpg"
        reference.write_bytes(encode_uhdr(p3, settings))
        arguments = [str(writer), "legacy" if legacy else "adaptive", str(reference),
                     str(destination), f"{settings.quality / 100.:.4f}"]
        if legacy:
            arguments.append(str(settings.gainmap_scale))
        result = subprocess.run(arguments, capture_output=True, text=True)
        if result.returncode:
            raise RuntimeError(result.stderr.strip() or f"Apple HEIC encoder exited with status {result.returncode}.")
        if not destination.is_file() or destination.stat().st_size == 0:
            raise RuntimeError("Apple HEIC encoder did not produce a file.")
    return destination
