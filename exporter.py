"""Export decoded/graded images without re-reading or intermediate image files."""
from pathlib import Path
import math
import os
import subprocess
import tempfile
import numpy as np
from processing import Settings, prepare_p3, prepare_pq, encode_uhdr, HEVC_QUALITY_CRF
from tools.convert_p3_pq_tiff_to_hevc_mp4 import (
    MASTER_DISPLAY, P3_LUMA, pq_eotf_nits, tool_path, verify,
)


def hevc_quality_args(settings):
    if settings.hevc_rate_control == 'bitrate':
        rate = f'{settings.bitrate_kbps}k'
        return ['-b:v', rate, '-maxrate', rate, '-bufsize', f'{settings.bitrate_kbps*2}k']
    crf = settings.crf if settings.hevc_rate_control == 'crf' else HEVC_QUALITY_CRF[settings.hevc_quality]
    return ['-crf', str(crf)]


def encode_hevc(rgb, destination, settings):
    h, w = rgb.shape[:2]
    is_422 = settings.hevc_profile == 'main422-10'
    # 4:2:2 only needs even width; 4:2:0 needs both axes even.
    pad_h = 0 if is_422 else h % 2
    if pad_h or w % 2:
        rgb = np.pad(rgb, ((0, pad_h), (0, w % 2), (0, 0)), mode="edge")
    h, w = rgb.shape[:2]
    signal = np.clip(rgb, 0, 1)
    bt2020 = settings.hevc_output_space == 'bt2020'
    primaries = 'bt2020' if bt2020 else 'smpte432'
    full = settings.hevc_data_levels == 'full'
    data_range = 'full' if full else 'limited'
    pixel_format = 'yuv422p10le' if is_422 else 'yuv420p10le'
    luma = np.array([.26270021, .67799807, .05930172], np.float32) if bt2020 else P3_LUMA
    nits = pq_eotf_nits(signal)
    cll = max(1, min(10000, math.ceil(float(nits.max()))))
    fall = max(1, min(10000, math.ceil(float(np.mean(nits @ luma, dtype=np.float64)))))
    master = ("G(8500,39850)B(6550,2300)R(35400,14600)WP(15635,16450)L(10000000,1)"
              if bt2020 else MASTER_DISPLAY)
    master = master.replace("L(10000000,1)", f"L({max(1000, cll) * 10000},1)")
    filters = (f'zscale=matrixin=gbr:primariesin={primaries}:transferin=smpte2084:rangein=full:'
               f'matrix=bt2020nc:primaries={primaries}:transfer=smpte2084:range={data_range}:'
               f'dither=error_diffusion,format={pixel_format}')
    params = ":".join(["repeat-headers=1", "aud=1", "hdr10=1", f"hdr10-opt={int(bt2020 and not is_422)}",
                       f"colorprim={primaries}", "transfer=smpte2084", "colormatrix=bt2020nc",
                       f"range={data_range}", "pools=2", "frame-threads=1",
                       f"master-display={master}", f"max-cll={cll},{fall}"])
    command = [tool_path("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y",
               "-f", "rawvideo", "-pixel_format", "rgb48le", "-video_size", f"{w}x{h}",
               "-framerate", "1", "-i", "pipe:0", "-vf", filters,
               "-frames:v", "1", "-c:v", "libx265", "-preset", settings.preset,
               *hevc_quality_args(settings), "-profile:v", settings.hevc_profile, "-x265-params", params,
               "-tag:v", "hvc1", "-color_primaries", primaries, "-color_trc", "smpte2084",
               "-colorspace", "bt2020nc", "-color_range", "pc" if full else "tv", "-movflags", "+faststart+write_colr",
               "-video_track_timescale", "1000", "-metadata:s:v:0", "handler_name=Single-frame PQ HEVC",
               str(destination)]
    raw = np.ascontiguousarray(signal * 65535. + .5, dtype="<u2")
    result = subprocess.run(command, input=raw.tobytes(), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if result.returncode:
        raise RuntimeError(result.stderr.decode("utf-8", errors="replace")[-4000:])
    verify(destination, cll, fall, expected_stream={
        'profile': 'Rext' if is_422 else 'Main 10', 'pix_fmt': pixel_format,
        'color_range': 'pc' if full else 'tv', 'color_primaries': primaries})


def encode_gainmap_heic(p3, destination, settings, kind):
    from apple_gainmap import encode_apple_gainmap
    encode_apple_gainmap(p3, destination, settings, legacy=kind == 'apple_gainmap_legacy')


def export_image(image, destination: str | Path, settings: Settings, kind="uhdr", force=False):
    settings.validate()
    destination = Path(destination)
    if destination.exists() and not force:
        raise FileExistsError(f"Output exists: {destination.name}. Enable Overwrite or choose another location.")
    rgb = (prepare_pq(image, settings, settings.hevc_output_space) if kind == 'hevc'
           else prepare_p3(image, settings))
    fd, name = tempfile.mkstemp(prefix=".hdr-export-", suffix=destination.suffix, dir=destination.parent)
    os.close(fd)
    temp = Path(name)
    try:
        if kind == "hevc":
            encode_hevc(rgb, temp, settings)
        elif kind == "uhdr":
            temp.write_bytes(encode_uhdr(rgb, settings))
        elif kind in {"apple_gainmap", "apple_gainmap_legacy"}:
            encode_gainmap_heic(rgb, temp, settings, kind)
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
