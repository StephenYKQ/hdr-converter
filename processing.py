"""Decode -> LGGO on source codes -> PQ resize/color pipeline -> export."""
from dataclasses import dataclass, field
import math
import threading
import numpy as np
from PIL import Image
import colour
import color
from grading import Primaries, apply_primaries, map_primaries
from image_io import DecodedImage

COLOR_LOCK = threading.RLock()
HEVC_QUALITY_CRF = {'best': 8., 'high': 16., 'medium': 23., 'low': 28.}


@dataclass(frozen=True)
class Settings:
    grade: Primaries = field(default_factory=Primaries)
    input_color_space: str = 'p3'
    transfer: str = 'pq'
    width: int = 0
    height: int = 0
    keep_aspect: bool = True
    pipeline: str = 'lut'
    gamut: str = 'compress'
    quality: int = 95
    gainmap_scale: int = 1
    gainmap_gamma: float = 1.0
    peak_nits: float = 1000.
    sdr_tm_white: float = 120.
    force_rgb_gainmap: bool = False
    bw_sdr: bool = False
    use_api3: bool = False
    crf: float = 8.
    preset: str = 'slow'
    hevc_rate_control: str = 'automatic'
    hevc_quality: str = 'best'
    bitrate_kbps: int = 20000

    def validate(self):
        map_primaries(self.grade)
        for name in ('width', 'height'):
            value = getattr(self, name)
            if not isinstance(value, int) or not 0 <= value <= 32768:
                raise ValueError('Dimensions must be integers between 0 and 32768.')
        ranges = {'quality': (0, 100), 'gainmap_scale': (1, 128),
                  'gainmap_gamma': (.001, 100), 'peak_nits': (203, 10000),
                  'sdr_tm_white': (1, 10000), 'crf': (0, 51), 'bitrate_kbps': (100, 1000000)}
        for name, (lo, hi) in ranges.items():
            value = getattr(self, name)
            if not math.isfinite(value) or not lo <= value <= hi:
                raise ValueError(f'{name} must be between {lo:g} and {hi:g}.')
        if self.input_color_space not in {'p3', 'bt2020'}:
            raise ValueError('Input color space must be P3-D65 or BT.2020.')
        if self.transfer != 'pq':
            raise ValueError('Input transfer function must be PQ (ST 2084).')
        if self.pipeline not in {'lut', 'parametric'} or self.gamut not in {'compress', 'clip'}:
            raise ValueError('Invalid processing mode.')
        if self.preset not in {'ultrafast', 'fast', 'medium', 'slow'}:
            raise ValueError('Invalid HEVC encoding preset.')
        if self.hevc_rate_control not in {'automatic', 'bitrate', 'crf'}:
            raise ValueError('Invalid HEVC rate control.')
        if self.hevc_quality not in HEVC_QUALITY_CRF:
            raise ValueError('Invalid HEVC quality.')
        if self.bw_sdr and self.use_api3:
            raise ValueError('B&W SDR is incompatible with API-3.')


def output_size(size, settings):
    w, h = size
    tw, th = settings.width, settings.height
    if not tw and not th:
        return w, h
    if settings.keep_aspect:
        ratio = min(tw / w if tw else float('inf'), th / h if th else float('inf'))
        return max(1, round(w * ratio)), max(1, round(h * ratio))
    return tw or w, th or h


def resize_float(arr, size):
    if (arr.shape[1], arr.shape[0]) == size:
        return arr
    return np.stack([np.asarray(Image.fromarray(arr[..., c]).resize(size, Image.Resampling.LANCZOS))
                     for c in range(arr.shape[2])], axis=-1).astype(np.float32)


def source_codes(image, settings):
    settings.validate()
    # First pixel operation after normalizing the storage range; no EOTF,
    # gamut transform, resampling, clipping or metadata-dependent conversion.
    rgb = apply_primaries(image.normalized(), settings.grade)
    alpha = image.normalized_alpha()
    if image.associated_alpha and alpha is not None:
        rgb = np.divide(rgb, alpha, out=np.zeros_like(rgb), where=alpha > 0)
    return rgb, alpha


def prepare_p3(image: DecodedImage, settings: Settings):
    rgb, alpha = source_codes(image, settings)
    target_size = output_size(image.size, settings)
    # Exact original RGB16 TIFF normalization and P3/PQ path at native size.
    with COLOR_LOCK:
        if alpha is None and target_size == image.size:
            rgb = np.ascontiguousarray(rgb, dtype=np.float32)
            if settings.input_color_space == 'p3':
                return color.p3_pq_to_p3_pq(rgb)[0]
            return color.bt2020_pq_to_p3_pq(rgb, settings.pipeline == 'lut', settings.gamut == 'compress')[0]
        # Resampling and black-background compositing happen in linear light,
        # strictly after grading decoded source RGB codes.
        linear = color._pq_inv_oetf(rgb)
        if alpha is not None:
            linear *= alpha
        linear = resize_float(linear, target_size)
        if settings.input_color_space == 'bt2020':
            pq = np.asarray(colour.models.eotf_inverse_ST2084(np.maximum(linear, 0.) * 10000.), dtype=np.float32)
            return color.bt2020_pq_to_p3_pq(pq, settings.pipeline == 'lut', settings.gamut == 'compress')[0]
        pq = np.asarray(colour.models.eotf_inverse_ST2084(np.maximum(linear, 0.) * 10000.), dtype=np.float32)
        return np.ascontiguousarray(np.clip(pq, 0, 1))


def encode_uhdr(p3, settings):
    from convert import pack_rgba1010102, _encode_api1, _encode_api3, _encode_app0, extract_primary_jpeg
    from argparse import Namespace
    args = Namespace(**settings.__dict__)
    args.force_rgb_gainmap = settings.force_rgb_gainmap or settings.bw_sdr
    packed = pack_rgba1010102(np.clip(p3, 0, 1))
    if settings.use_api3:
        return _encode_api3(packed, extract_primary_jpeg(_encode_app0(packed, settings.quality)), args)
    with COLOR_LOCK:
        color.configure_sdr_tm_white(settings.sdr_tm_white)
        sdr, _ = color.p3_pq_to_sdr_rgba8888(p3.copy(), settings.pipeline == 'lut', settings.bw_sdr)
    return _encode_api1(packed, sdr, args)
