"""Export decoded/graded images without re-reading or intermediate image files."""
from pathlib import Path
import math
import os
import subprocess
import tempfile
import numpy as np
from processing import Settings, prepare_p3, encode_uhdr, HEVC_QUALITY_CRF
from tools.convert_p3_pq_tiff_to_hevc_mp4 import (
    MASTER_DISPLAY, ZSCALE_FILTER, P3_LUMA, pq_eotf_nits, tool_path, verify,
)


def hevc_quality_args(settings):
    if settings.hevc_rate_control == 'bitrate':
        rate = f'{settings.bitrate_kbps}k'
        return ['-b:v', rate, '-maxrate', rate, '-bufsize', f'{settings.bitrate_kbps*2}k']
    crf = settings.crf if settings.hevc_rate_control == 'crf' else HEVC_QUALITY_CRF[settings.hevc_quality]
    return ['-crf', str(crf)]


def encode_hevc(p3, destination, settings):
    h, w = p3.shape[:2]
    # 4:2:0 requires even dimensions: extend edge by one pixel, never stretch.
    if h % 2 or w % 2:
        p3 = np.pad(p3, ((0, h % 2), (0, w % 2), (0, 0)), mode="edge")
    h, w = p3.shape[:2]
    signal = np.clip(p3, 0, 1)
    nits = pq_eotf_nits(signal)
    cll = max(1, min(10000, math.ceil(float(nits.max()))))
    fall = max(1, min(10000, math.ceil(float(np.mean(nits @ P3_LUMA, dtype=np.float64)))))
    master = MASTER_DISPLAY.replace("L(10000000,1)", f"L({max(1000, cll) * 10000},1)")
    params = ":".join(["repeat-headers=1", "aud=1", "hdr10=1", "hdr10-opt=1",
                       "colorprim=bt2020", "transfer=smpte2084", "colormatrix=bt2020nc",
                       "range=limited", "pools=2", "frame-threads=1",
                       f"master-display={master}", f"max-cll={cll},{fall}"])
    command = [tool_path("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y",
               "-f", "rawvideo", "-pixel_format", "rgb48le", "-video_size", f"{w}x{h}",
               "-framerate", "1", "-i", "pipe:0", "-vf", ZSCALE_FILTER,
               "-frames:v", "1", "-c:v", "libx265", "-preset", settings.preset,
               *hevc_quality_args(settings), "-profile:v", "main10", "-x265-params", params,
               "-tag:v", "hvc1", "-color_primaries", "bt2020", "-color_trc", "smpte2084",
               "-colorspace", "bt2020nc", "-color_range", "tv", "-movflags", "+faststart+write_colr",
               "-video_track_timescale", "1000", "-metadata:s:v:0", "handler_name=HEVC Main10 PQ",
               str(destination)]
    raw = np.ascontiguousarray(signal * 65535. + .5, dtype="<u2")
    result = subprocess.run(command, input=raw.tobytes(), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if result.returncode:
        raise RuntimeError(result.stderr.decode("utf-8", errors="replace")[-4000:])
    verify(destination, cll, fall)


def export_image(image, destination: str | Path, settings: Settings, kind="uhdr", force=False):
    settings.validate()
    destination = Path(destination)
    if destination.exists() and not force:
        raise FileExistsError(f"Output exists: {destination.name}. Enable Overwrite or choose another location.")
    p3 = prepare_p3(image, settings)
    fd, name = tempfile.mkstemp(prefix=".hdr-export-", suffix=destination.suffix, dir=destination.parent)
    os.close(fd)
    temp = Path(name)
    try:
        if kind == "hevc":
            encode_hevc(p3, temp, settings)
        elif kind == "uhdr":
            temp.write_bytes(encode_uhdr(p3, settings))
        else:
            raise ValueError(f"Unknown output format: {kind}")
        if force:
            os.replace(temp, destination)
        else:
            # Atomic no-overwrite publication, even if another job creates it.
            os.link(temp, destination)
    finally:
        temp.unlink(missing_ok=True)
    return destination
