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


def parse_dimension(value):
    """Accept blank/original, integer pixels, or a percentage of the source axis."""
    text = str(value).strip()
    if not text:
        return 0
    if text.endswith('%'):
        try:
            percent = float(text[:-1])
        except ValueError:
            percent = float('nan')
        if not math.isfinite(percent) or percent <= 0:
            raise ValueError('Resize percentages must be positive, for example 50%.')
        return f'{percent:g}%'
    try:
        pixels = int(text)
    except ValueError as exc:
        raise ValueError('Enter whole pixels (1920) or a percentage (50%).') from exc
    if not 0 <= pixels <= 32768:
        raise ValueError('Pixel dimensions must be between 0 and 32768.')
    return pixels


@dataclass(frozen=True)
class Settings:
    grade: Primaries = field(default_factory=Primaries)
    input_color_space: str = 'p3'
    transfer: str = 'pq'
    width: int | str = 0
    height: int | str = 0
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
    hevc_color_space: str = 'match'
    hevc_profile: str = 'main10'
    hevc_data_levels: str = 'full'

    @property
    def hevc_output_space(self):
        return self.input_color_space if self.hevc_color_space == 'match' else self.hevc_color_space

    def validate(self):
        map_primaries(self.grade)
        for name in ('width', 'height'):
            parse_dimension(getattr(self, name))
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
        if self.hevc_color_space not in {'match', 'p3', 'bt2020'}:
            raise ValueError('HEVC color space must match input, P3-D65, or BT.2020.')
        if self.hevc_profile not in {'main10', 'main422-10'}:
            raise ValueError('Invalid HEVC encoding profile.')
        if self.hevc_data_levels not in {'full', 'video'}:
            raise ValueError('Data Levels must be Full or Video.')
        if self.bw_sdr and self.use_api3:
            raise ValueError('B&W SDR is incompatible with API-3.')


def output_size(size, settings):
    w, h = size
    def resolve(value, source):
        parsed = parse_dimension(value)
        if not isinstance(parsed, str):
            return parsed
        percent = float(parsed[:-1])
        if percent > 32768 * 100 / source:
            raise ValueError('Resized dimensions must not exceed 32768 pixels.')
        return max(1, round(source * percent / 100))
    tw, th = resolve(settings.width, w), resolve(settings.height, h)
    if not tw and not th:
        return w, h
    if settings.keep_aspect:
        ratio = min(tw / w if tw else float('inf'), th / h if th else float('inf'))
        result = max(1, round(w * ratio)), max(1, round(h * ratio))
    else:
        result = tw or w, th or h
    if max(result) > 32768:
        raise ValueError('Resized dimensions must not exceed 32768 pixels.')
    return result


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


def prepare_pq(image: DecodedImage, settings: Settings, output_space: str):
    rgb, alpha = source_codes(image, settings)
    target_size = output_size(image.size, settings)
    # Keep source primaries until the chosen output conversion. BT.2020 HEVC
    # must never pass through the narrower P3 gamut on its way to the encoder.
    with COLOR_LOCK:
        if alpha is None and target_size == image.size:
            rgb = np.ascontiguousarray(rgb, dtype=np.float32)
            if settings.input_color_space == output_space:
                return color.p3_pq_to_p3_pq(rgb)[0] if output_space == 'p3' else np.clip(rgb, 0, 1)
            if output_space == 'p3':
                return color.bt2020_pq_to_p3_pq(rgb, settings.pipeline == 'lut', settings.gamut == 'compress')[0]
        # Resampling and black-background compositing happen in linear light,
        # strictly after grading decoded source RGB codes.
        linear = color._pq_inv_oetf(rgb)
        if alpha is not None:
            linear *= alpha
        linear = resize_float(linear, target_size)
        if settings.input_color_space != output_space and output_space == 'p3':
            pq = np.asarray(colour.models.eotf_inverse_ST2084(np.maximum(linear, 0.) * 10000.), dtype=np.float32)
            return color.bt2020_pq_to_p3_pq(pq, settings.pipeline == 'lut', settings.gamut == 'compress')[0]
        if settings.input_color_space != output_space:
            matrix = colour.matrix_RGB_to_RGB(colour.RGB_COLOURSPACES['Display P3'],
                                              colour.RGB_COLOURSPACES['ITU-R BT.2020'], 'Bradford')
            linear = np.asarray(linear @ matrix.T, dtype=np.float32)
        pq = np.asarray(colour.models.eotf_inverse_ST2084(np.maximum(linear, 0.) * 10000.), dtype=np.float32)
        return np.ascontiguousarray(np.clip(pq, 0, 1))


def prepare_p3(image: DecodedImage, settings: Settings):
    return prepare_pq(image, settings, 'p3')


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
