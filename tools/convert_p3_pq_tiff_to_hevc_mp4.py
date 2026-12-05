#!/usr/bin/env python3
"""Convert 16-bit P3-D65 PQ TIFF stills to one-frame HDR10 HEVC MP4 files."""

from __future__ import annotations

import argparse
import json
import math
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import tifffile


PQ_M1 = np.float32(2610.0 / 16384.0)
PQ_M2 = np.float32(2523.0 / 4096.0 * 128.0)
PQ_C1 = np.float32(3424.0 / 4096.0)
PQ_C2 = np.float32(2413.0 / 4096.0 * 32.0)
PQ_C3 = np.float32(2392.0 / 4096.0 * 32.0)

# Display P3 / P3-D65 luminance coefficients.
P3_LUMA = np.array([0.22897456, 0.69173852, 0.07928691], dtype=np.float32)

# SMPTE ST 2086 values: P3-D65 mastering display, 1000 nit peak, 0.0001 nit black.
MASTER_DISPLAY = (
    "G(13250,34500)B(7500,3000)R(34000,16000)"
    "WP(15635,16450)L(10000000,1)"
)

ZSCALE_FILTER = (
    "zscale="
    "matrixin=gbr:primariesin=smpte432:transferin=smpte2084:rangein=full:"
    "matrix=bt2020nc:primaries=bt2020:transfer=smpte2084:range=limited:"
    "dither=error_diffusion,format=yuv420p10le"
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input_dir", nargs="?", type=Path, default=Path("TIFF"))
    parser.add_argument(
        "output_dir", nargs="?", type=Path, default=Path("MP4-HEVC-Main10-PQ")
    )
    parser.add_argument("--crf", type=float, default=8.0)
    parser.add_argument("--preset", default="slow")
    parser.add_argument("--force", action="store_true")
    return parser.parse_args()


def pq_eotf_nits(signal: np.ndarray) -> np.ndarray:
    value = np.power(np.clip(signal, 0.0, 1.0), np.float32(1.0) / PQ_M2)
    numerator = np.maximum(value - PQ_C1, np.float32(0.0))
    denominator = PQ_C2 - PQ_C3 * value
    return (
        np.power(
            np.maximum(numerator / denominator, np.float32(0.0)),
            np.float32(1.0) / PQ_M1,
        )
        * np.float32(10000.0)
    )


def analyze_tiff(path: Path) -> dict[str, float | int]:
    with tifffile.TiffFile(path) as tif:
        page = tif.pages[0]
        if int(page.photometric) != 2:
            raise ValueError(f"{path}: expected RGB TIFF, got photometric={page.photometric}")
        image = tif.asarray()

    if image.dtype != np.uint16:
        raise ValueError(f"{path}: expected uint16 samples, got {image.dtype}")
    if image.ndim != 3 or image.shape[2] != 3:
        raise ValueError(f"{path}: expected HxWx3 RGB, got {image.shape}")
    if image.shape[0] % 2 or image.shape[1] % 2:
        raise ValueError(f"{path}: 4:2:0 output requires even dimensions, got {image.shape[:2]}")

    signal = image.astype(np.float32) * np.float32(1.0 / 65535.0)
    linear_nits = pq_eotf_nits(signal)
    luma_nits = linear_nits @ P3_LUMA

    max_rgb_nits = float(np.max(linear_nits))
    max_luma_nits = float(np.max(luma_nits))
    avg_luma_nits = float(np.mean(luma_nits, dtype=np.float64))

    return {
        "width": int(image.shape[1]),
        "height": int(image.shape[0]),
        "max_rgb_nits": max_rgb_nits,
        "max_luma_nits": max_luma_nits,
        "avg_luma_nits": avg_luma_nits,
        "max_cll": max(1, min(1000, math.ceil(max_rgb_nits))),
        "max_fall": max(1, min(1000, math.ceil(avg_luma_nits))),
    }


def tool_path(name: str) -> str:
    """Also support tools bundled by the macOS application."""
    bundled = Path(getattr(sys, "_MEIPASS", Path(__file__).parent.parent)) / name
    if bundled.is_file():
        return str(bundled)
    found = shutil.which(name)
    if found:
        return found
    for folder in ("/opt/homebrew/bin", "/usr/local/bin"):
        candidate = Path(folder) / name
        if candidate.is_file():
            return str(candidate)
    raise FileNotFoundError(f"Executable not found: {name}")


def run(command: list[str], *, capture: bool = False) -> subprocess.CompletedProcess[str]:
    command = [tool_path(command[0]), *command[1:]]
    return subprocess.run(
        command,
        check=True,
        text=True,
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.PIPE if capture else None,
    )


def encode(
    source: Path,
    destination: Path,
    stats: dict[str, float | int],
    args: argparse.Namespace,
) -> None:
    max_cll = int(stats["max_cll"])
    max_fall = int(stats["max_fall"])
    x265_params = ":".join(
        [
            "repeat-headers=1",
            "aud=1",
            "hdr10=1",
            "hdr10-opt=1",
            "colorprim=bt2020",
            "transfer=smpte2084",
            "colormatrix=bt2020nc",
            "range=limited",
            f"master-display={MASTER_DISPLAY}",
            f"max-cll={max_cll},{max_fall}",
        ]
    )

    command = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-framerate",
        "1",
        "-i",
        str(source),
        "-vf",
        ZSCALE_FILTER,
        "-frames:v",
        "1",
        "-c:v",
        "libx265",
        "-preset",
        args.preset,
        "-crf",
        str(args.crf),
        "-profile:v",
        "main10",
        "-x265-params",
        x265_params,
        "-tag:v",
        "hvc1",
        "-color_primaries",
        "bt2020",
        "-color_trc",
        "smpte2084",
        "-colorspace",
        "bt2020nc",
        "-color_range",
        "tv",
        "-movflags",
        "+faststart+write_colr",
        "-video_track_timescale",
        "1000",
        "-metadata:s:v:0",
        "handler_name=HEVC Main10 PQ",
    ]
    command.append("-y" if args.force else "-n")
    command.append(str(destination))
    run(command)


def probe(path: Path) -> dict:
    result = run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_streams",
            "-show_frames",
            "-show_format",
            "-of",
            "json",
            str(path),
        ],
        capture=True,
    )
    return json.loads(result.stdout)


def verify(path: Path, expected_cll: int, expected_fall: int, *, expected_stream=None) -> dict[str, object]:
    data = probe(path)
    streams = data.get("streams", [])
    frames = data.get("frames", [])
    if len(streams) != 1 or len(frames) != 1:
        raise RuntimeError(f"{path}: expected one video stream and one frame")

    stream = streams[0]
    frame = frames[0]
    expected_values = {
        "codec_name": "hevc",
        "profile": "Main 10",
        "codec_tag_string": "hvc1",
        "pix_fmt": "yuv420p10le",
        "color_range": "tv",
        "color_space": "bt2020nc",
        "color_transfer": "smpte2084",
        "color_primaries": "bt2020",
        "nb_frames": "1",
    }
    expected_values.update(expected_stream or {})
    for key, expected in expected_values.items():
        if stream.get(key) != expected:
            raise RuntimeError(
                f"{path}: {key}={stream.get(key)!r}, expected {expected!r}"
            )
    if abs(float(stream.get("duration", 0.0)) - 1.0) > 0.001:
        raise RuntimeError(f"{path}: expected 1.0 second duration")
    if frame.get("key_frame") != 1 or frame.get("pict_type") != "I":
        raise RuntimeError(f"{path}: the only frame is not an I-frame/keyframe")

    side_data = frame.get("side_data_list", [])
    mastering = next(
        (item for item in side_data if item.get("side_data_type") == "Mastering display metadata"),
        None,
    )
    light = next(
        (item for item in side_data if item.get("side_data_type") == "Content light level metadata"),
        None,
    )
    if mastering is None:
        raise RuntimeError(f"{path}: missing mastering display SEI")
    if light is None:
        raise RuntimeError(f"{path}: missing content light level SEI")
    if light.get("max_content") != expected_cll or light.get("max_average") != expected_fall:
        raise RuntimeError(f"{path}: unexpected MaxCLL/MaxFALL metadata: {light}")

    return {
        "profile": stream["profile"],
        "level": stream.get("level"),
        "pixel_format": stream["pix_fmt"],
        "duration_seconds": float(stream["duration"]),
        "size_bytes": int(data["format"]["size"]),
    }


def main() -> int:
    args = parse_args()
    for executable in ("ffmpeg", "ffprobe"):
        if shutil.which(executable) is None:
            raise RuntimeError(f"required executable not found: {executable}")

    sources = sorted([*args.input_dir.glob("*.tif"), *args.input_dir.glob("*.tiff")])
    if not sources:
        raise RuntimeError(f"no TIFF files found in {args.input_dir}")
    args.output_dir.mkdir(parents=True, exist_ok=True)

    manifest: dict[str, object] = {
        "input_color": "Display P3 / P3-D65, SMPTE ST 2084 PQ, full-range RGB",
        "output_color": "BT.2020, SMPTE ST 2084 PQ, BT.2020 non-constant, limited-range YUV",
        "codec": "HEVC Main 10, 10-bit 4:2:0, hvc1, one I-frame at 1 fps",
        "mastering_display": "P3-D65, 1000 nit max, 0.0001 nit min",
        "encoder": f"libx265 preset={args.preset} crf={args.crf:g}",
        "files": [],
    }

    for index, source in enumerate(sources, start=1):
        destination = args.output_dir / f"{source.stem}.mp4"
        print(f"[{index:02d}/{len(sources):02d}] analyze {source.name}", flush=True)
        stats = analyze_tiff(source)
        print(
            f"         MaxCLL={stats['max_cll']} MaxFALL={stats['max_fall']} -> {destination.name}",
            flush=True,
        )
        encode(source, destination, stats, args)
        verification = verify(
            destination, int(stats["max_cll"]), int(stats["max_fall"])
        )
        manifest["files"].append(
            {
                "source": str(source),
                "output": str(destination),
                **stats,
                **verification,
            }
        )

    manifest_path = args.output_dir / "metadata.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    total_size = sum(item["size_bytes"] for item in manifest["files"])
    print(
        f"Completed {len(sources)} files, {total_size / (1024 * 1024):.1f} MiB total."
    )
    print(f"Manifest: {manifest_path}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f"error: {error}", file=sys.stderr)
        raise SystemExit(1)
