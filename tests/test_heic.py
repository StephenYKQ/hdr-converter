"""Native SDR/HDR comparison: HDR_CONVERTER_NATIVE_TESTS=1 python -m unittest discover -s tests.

Requires macOS 15+, Xcode Command Line Tools and access to the native HEIC encoder.
"""
import json
import math
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET

import colour
import numpy as np
import tifffile

from apple_gainmap import apple_gainmap_available, validate_legacy_settings, _writer_path
from exporter import export_image
from grading import Primaries
from image_io import decode_image
from processing import Settings, encode_uhdr, prepare_p3

ROOT = Path(__file__).resolve().parent.parent
RUN_NATIVE = apple_gainmap_available() and os.environ.get('HDR_CONVERTER_NATIVE_TESTS') == '1'


def metadata_values(path):
    root = ET.parse(path).getroot()
    keys = {'Version', 'BaseHeadroom', 'AlternateHeadroom', 'GainMapMin', 'GainMapMax',
            'Gamma', 'BaseOffset', 'AlternateOffset', 'BaseColorIsWorkingColor',
            'HDRGainMapVersion', 'HDRGainMapHeadroom'}
    result = {}
    for item in root.iter():
        key = item.tag.rsplit('}', 1)[-1]
        if key in keys:
            result.setdefault(key, []).append((item.text or '').strip())
    return result


class LegacySettingTests(unittest.TestCase):
    def test_rejects_options_the_single_channel_format_cannot_preserve(self):
        for settings in (Settings(bw_sdr=True), Settings(force_rgb_gainmap=True),
                         Settings(gainmap_gamma=1.7)):
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                validate_legacy_settings(settings)
        validate_legacy_settings(Settings(gainmap_scale=4))


@unittest.skipUnless(RUN_NATIVE, 'set HDR_CONVERTER_NATIVE_TESTS=1 on macOS 15+ for native HEIC checks')
class NativeHEICTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory(prefix='hdr-heic-tests-')
        cls.root = Path(cls.directory.name)
        cls.inspector = cls.root / 'inspect_gainmap'
        cache = cls.root / 'module-cache'
        cache.mkdir()
        subprocess.run(['swiftc', '-module-cache-path', str(cache), '-O',
                        str(ROOT / 'tests/native/inspect_gainmap.swift'), '-o', str(cls.inspector)], check=True)
        cls.writer = _writer_path()
        cls.metrics = []
        # Neutral ramp plus saturated highlights, spatial changes on both axes.
        x = np.linspace(0, 1, 128, dtype=np.float32)[None, :, None]
        y = np.linspace(.1, 1, 96, dtype=np.float32)[:, None, None]
        nits = np.broadcast_to(x * y * 1000, (96, 128, 3)).copy()
        nits[..., 1] *= .75
        nits[..., 2] *= .35
        nits[48:80, 32:64] = [15, 1000, 40]
        nits[16:40, 80:112] = [1000, 20, 1000]
        codes = colour.models.eotf_inverse_ST2084(nits)
        cls.source = cls.root / 'source.tif'
        tifffile.imwrite(cls.source, np.rint(codes * 65535).astype(np.uint16), photometric='rgb')

    @classmethod
    def tearDownClass(cls):
        artifacts = ROOT / 'artifacts'
        artifacts.mkdir(exist_ok=True)
        (artifacts / 'heic-comparison.json').write_text(json.dumps(cls.metrics, indent=2) + '\n')
        cls.directory.cleanup()

    def inspect(self, image, prefix, kind='adaptive'):
        subprocess.run([str(self.inspector), kind, str(image), str(prefix)], check=True, capture_output=True)
        return json.loads(Path(str(prefix) + '.json').read_text())

    def test_preserves_metadata_and_both_renditions(self):
        image = decode_image(self.source)
        cases = {
            'default': (Settings(force_rgb_gainmap=True), 'apple_gainmap', 'adaptive'),
            'gamma_scaled': (Settings(force_rgb_gainmap=True, gainmap_scale=4,
                                      gainmap_gamma=1.7, peak_nits=2000, sdr_tm_white=203),
                             'apple_gainmap', 'adaptive'),
            'bw_sdr': (Settings(bw_sdr=True), 'apple_gainmap', 'adaptive'),
            'odd_resize': (Settings(width=65, height=41, keep_aspect=False), 'apple_gainmap', 'adaptive'),
            'bt2020_graded': (Settings(input_color_space='bt2020',
                                     grade=Primaries(.01, .01, 1.01, 26)), 'apple_gainmap', 'adaptive'),
            'legacy_monochrome': (Settings(), 'apple_gainmap_legacy', 'legacy'),
            'legacy_scaled': (Settings(gainmap_scale=4), 'apple_gainmap_legacy', 'legacy'),
            'legacy_odd': (Settings(width=65, height=41, keep_aspect=False), 'apple_gainmap_legacy', 'legacy'),
        }
        for name, (settings, kind, map_kind) in cases.items():
            with self.subTest(name=name):
                reference = self.root / (name + '.uhdr.jpg')
                output = self.root / (name + '.heic')
                reference.write_bytes(encode_uhdr(prepare_p3(image, settings), settings))
                export_image(image, output, settings, kind)
                a_prefix, b_prefix = self.root / (name + '-jpg'), self.root / (name + '-heic')
                a, b = self.inspect(reference, a_prefix), self.inspect(output, b_prefix, map_kind)
                self.assertEqual((a['width'], a['height']), (b['width'], b['height']))
                if map_kind == 'adaptive':
                    scale = 2 if a['gainmap_width'] >= a['width'] and a['gainmap_height'] >= a['height'] else 1
                    self.assertEqual((a['gainmap_width'] * scale, a['gainmap_height'] * scale),
                                     (b['gainmap_width'], b['gainmap_height']))
                else:
                    self.assertEqual((b['gainmap_width'], b['gainmap_height']),
                                     (max(1, b['width'] // settings.gainmap_scale),
                                      max(1, b['height'] // settings.gainmap_scale)))
                    maker = b.get('maker_apple', {})
                    self.assertIn('33', maker)
                    self.assertIn('48', maker)
                    legacy_metadata = metadata_values(Path(str(b_prefix) + '.xmp'))
                    self.assertIn('HDRGainMapVersion', legacy_metadata)
                    self.assertIn('HDRGainMapHeadroom', legacy_metadata)
                if map_kind == 'adaptive':
                    self.assertAlmostEqual(a['headroom'], b['headroom'], delta=1e-5)
                else:
                    self.assertGreater(b['headroom'], 1.)
                if map_kind == 'adaptive':
                    a_meta = metadata_values(Path(str(a_prefix) + '.xmp'))
                    b_meta = metadata_values(Path(str(b_prefix) + '.xmp'))
                    self.assertTrue({'Gamma', 'GainMapMax', 'AlternateHeadroom'} <= a_meta.keys())
                    self.assertEqual(a_meta.keys(), b_meta.keys())
                    for key in a_meta:
                        if key == 'BaseColorIsWorkingColor':
                            self.assertEqual(a_meta[key], b_meta[key])
                        else:
                            np.testing.assert_allclose(np.array(a_meta[key], float),
                                                       np.array(b_meta[key], float), rtol=1e-6, atol=1e-6)
                scores = {}
                for rendition in ('sdr', 'hdr', 'headroom2'):
                    shape = (a['height'], a['width'], 4)
                    px = np.fromfile(str(a_prefix) + '.' + rendition + '.rgbaf32', np.float32).reshape(shape)[..., :3]
                    py = np.fromfile(str(b_prefix) + '.' + rendition + '.rgbaf32', np.float32).reshape(shape)[..., :3]
                    self.assertTrue(np.isfinite(py).all())
                    self.assertGreater(float(px.max()), 0.)
                    if map_kind == 'legacy' and rendition == 'hdr':
                        sdr = np.fromfile(str(b_prefix) + '.sdr.rgbaf32', np.float32).reshape(shape)[..., :3]
                        self.assertGreater(float(py.max()), float(sdr.max()) * 1.1,
                                           'Legacy map must actually boost HDR highlights')
                    rmse = float(np.sqrt(np.mean((px.astype(np.float64) - py) ** 2)))
                    peak = max(1., float(px.max()))
                    psnr = 20 * math.log10(peak / max(rmse, 1e-20))
                    scores[rendition + '_linear_psnr_db'] = psnr
                    if map_kind == 'adaptive' or rendition == 'sdr':
                        self.assertGreater(psnr, 45., f'{name} {rendition} differs from its Ultra HDR reference')
                    else:
                        minimum = 30. if rendition == 'hdr' else 25.
                        self.assertGreater(psnr, minimum, f'{name} has misplaced or incorrect legacy gains')
                self.metrics.append({'case': name, **b, **scores})
                original = output.read_bytes()
                with self.assertRaises(FileExistsError):
                    export_image(image, output, settings, kind)
                self.assertEqual(original, output.read_bytes())
                self.assertFalse(list(self.root.glob('.hdr-export-*')))

    def test_legacy_black_image_is_finite(self):
        source = self.root / 'black.tif'
        tifffile.imwrite(source, np.zeros((16, 18, 3), np.uint16), photometric='rgb')
        output = self.root / 'black.legacy.heic'
        export_image(decode_image(source), output, Settings(), 'apple_gainmap_legacy')
        prefix = self.root / 'black-output'
        report = self.inspect(output, prefix, 'legacy')
        pixels = np.fromfile(str(prefix) + '.hdr.rgbaf32', np.float32)
        self.assertTrue(np.isfinite(pixels).all())
        self.assertEqual((report['width'], report['height']), (18, 16))
