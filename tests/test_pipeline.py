"""Run with: .venv-mac/bin/python -m unittest discover -s tests -v"""
import dataclasses
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
import imagecodecs
import tifffile
from PIL import Image
import color
from grading import Primaries, apply_primaries, map_primaries
from image_io import DecodeCache, decode_image
from processing import Settings, prepare_p3, prepare_pq, source_codes, output_size, encode_uhdr
from exporter import export_image
from tools.convert_p3_pq_tiff_to_hevc_mp4 import probe

ROOT = Path(__file__).resolve().parent.parent


class GradeTests(unittest.TestCase):
    def test_neutral_is_bit_exact_and_no_clip(self):
        x = np.array([-.2, 0, .01, .5, 1, 2], np.float32)
        y = apply_primaries(x, Primaries())
        self.assertIs(x, y)
        np.testing.assert_array_equal(x, y)

    def test_measured_mapping_samples(self):
        x = np.array([0, .5, 1.], np.float32)
        np.testing.assert_allclose(apply_primaries(x, Primaries(lift=.01)), [.02, .51, 1.], atol=1e-7)
        np.testing.assert_allclose(apply_primaries(x, Primaries(gamma=.01)), [0, .513509, 1], atol=1e-6)
        np.testing.assert_allclose(apply_primaries(x, Primaries(gain=1.01)), [0, .505, 1.01], atol=1e-7)
        np.testing.assert_allclose(apply_primaries(x, Primaries(offset=26)), x+.00733137392, atol=1e-7)

    def test_against_independent_black_white_point_equation(self):
        x = np.linspace(-.2, 1.4, 1001, dtype=np.float64)
        for ui in [Primaries(.12, .1, 1.2, 27), Primaries(-.11, -.17, .8, 20)]:
            lift=2*ui.lift
            black=1-1/(1-lift)
            slope=1/(1/ui.gain-black)
            exponent=1-4*ui.gamma if ui.gamma<=0 else 1/(1+4*ui.gamma)
            z=slope*(x-black)+(ui.offset-25)*.00733137392
            expected=np.copysign(np.abs(z)**exponent,z)
            np.testing.assert_allclose(apply_primaries(x,ui),expected,atol=4e-7)

    def test_negative_signed_gamma_and_limits(self):
        self.assertLess(apply_primaries(np.array([-.2],np.float32), Primaries(gamma=.2))[0],0)
        for ui in [Primaries(gamma=float('nan')), Primaries(gain=-1), Primaries(lift=.5,gain=0)]:
            with self.assertRaises(ValueError): map_primaries(ui)
        self.assertEqual(map_primaries(Primaries(gain=0)).slope,0)
        self.assertTrue(np.isfinite(apply_primaries(np.array([0,.5,1]),Primaries(lift=.5))).all())


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.p=Path(self.temp.name)
        xx=np.linspace(0,.75,128,dtype=np.float32)[None,:,None]
        yy=np.linspace(.1,1,80,dtype=np.float32)[:,None,None]
        self.rgb=np.broadcast_to(xx*yy,(80,128,3)).copy()
        self.rgb[...,1]*=.8
        self.rgb[...,2]*=.55
        self.u16=(self.rgb*65535+.5).astype(np.uint16)
        tifffile.imwrite(self.p/'source.tif',self.u16,photometric='rgb')

    def tearDown(self): self.temp.cleanup()

    def test_tiff_and_png16_no_quantization(self):
        (self.p/'source.png').write_bytes(imagecodecs.png_encode(self.u16))
        for file in ['source.tif','source.png']:
            image=decode_image(self.p/file)
            self.assertEqual(image.pixels.dtype,np.uint16)
            np.testing.assert_array_equal(image.pixels,self.u16)

    def test_rgb8_jpeg_bmp_webp_and_grayscale(self):
        for ext in ['png','jpg','bmp','webp']:
            Image.fromarray((self.rgb*255).astype(np.uint8)).save(self.p/f'8.{ext}')
            image=decode_image(self.p/f'8.{ext}')
            self.assertEqual(image.pixels.shape,self.rgb.shape)
            self.assertEqual(image.pixels.dtype,np.uint8)
        Image.fromarray(self.u16[...,0]).save(self.p/'gray.png')
        image=decode_image(self.p/'gray.png')
        np.testing.assert_array_equal(image.pixels[...,0],self.u16[...,0])
        np.testing.assert_array_equal(image.pixels[...,0],image.pixels[...,1])

    def test_rgba16_and_alpha_not_graded(self):
        alpha=np.full(self.u16.shape[:2],32768,np.uint16)
        rgba=np.dstack([self.u16,alpha])
        (self.p/'alpha.png').write_bytes(imagecodecs.png_encode(rgba))
        image=decode_image(self.p/'alpha.png')
        _,a=source_codes(image,Settings(grade=Primaries(offset=26)))
        np.testing.assert_array_equal(image.alpha,alpha)
        np.testing.assert_allclose(a[...,0],alpha/65535.,atol=1e-7)
        self.assertEqual(image.pixels.dtype,np.uint16)

    def test_cache_and_invalidation(self):
        cache=DecodeCache()
        a=cache.get(self.p/'source.tif')
        self.assertIs(a,cache.get(self.p/'source.tif'))
        tifffile.imwrite(self.p/'source.tif',self.u16+1,photometric='rgb')
        self.assertIsNot(a,cache.get(self.p/'source.tif'))

    def test_grade_before_any_color_and_native_resize(self):
        image=decode_image(self.p/'source.tif')
        settings=Settings(grade=Primaries(.01,.1,1.1,26),input_color_space='p3',transfer='pq')
        expected=apply_primaries(image.normalized(),settings.grade)
        with patch.object(color,'p3_pq_to_p3_pq',wraps=color.p3_pq_to_p3_pq) as transform:
            prepare_p3(image,settings)
            np.testing.assert_array_equal(transform.call_args[0][0],expected)
        # Grading precedes resampling: native pixels, not thumbnail samples.
        with patch('processing.apply_primaries',wraps=apply_primaries) as grade:
            prepare_p3(image,dataclasses.replace(settings,width=64))
            self.assertEqual(grade.call_args[0][0].shape,image.pixels.shape)

    def test_legacy_tiff_neutral_p3_bt2020(self):
        image=decode_image(self.p/'source.tif')
        for primaries in ['p3','bt2020']:
            for pipeline in ['lut','parametric']:
                settings=Settings(input_color_space=primaries,transfer='pq',pipeline=pipeline)
                actual=prepare_p3(image,settings)
                expected=(color.p3_pq_to_p3_pq(self.u16)[0] if primaries=='p3' else
                          color.bt2020_pq_to_p3_pq(self.u16,use_lut=pipeline=='lut')[0])
                np.testing.assert_array_equal(actual,expected)
                # Identical final JPEG bytes to the previous native encoding path.
                self.assertEqual(encode_uhdr(actual,settings),encode_uhdr(expected,settings))

    def test_float_tiff_remains_float(self):
        tifffile.imwrite(self.p/'float.tif',self.rgb,photometric='rgb')
        image=decode_image(self.p/'float.tif')
        np.testing.assert_array_equal(image.pixels,self.rgb)
        result=prepare_p3(image,Settings(input_color_space='p3',transfer='pq'))
        self.assertTrue(np.isfinite(result).all())

    def test_planar_tiff(self):
        tifffile.imwrite(self.p/'planar.tif',self.u16.transpose(2,0,1),photometric='rgb',planarconfig='separate')
        np.testing.assert_array_equal(decode_image(self.p/'planar.tif').pixels,self.u16)

    def test_icc_is_preserved_without_changing_explicit_pq_interpretation(self):
        Image.fromarray((self.rgb*255).astype(np.uint8)).save(self.p/'icc.png',icc_profile=b'test-profile')
        image=decode_image(self.p/'icc.png')
        self.assertEqual(image.metadata['icc_profile'],b'test-profile')
        result=prepare_p3(image,Settings())
        expected=image.normalized()
        np.testing.assert_array_equal(result,expected)

    def test_resolution_aspect_and_stretch(self):
        self.assertEqual(output_size((400,200),Settings(width=100)),(100,50))
        self.assertEqual(output_size((400,200),Settings(width=100,height=100)),(100,50))
        self.assertEqual(output_size((400,200),Settings(width=100,height=100,keep_aspect=False)),(100,100))
        self.assertEqual(output_size((400,200),Settings()),(400,200))
        self.assertEqual(output_size((400,200),Settings(width='50%')),(200,100))
        self.assertEqual(output_size((400,200),Settings(height='25%')),(100,50))
        self.assertEqual(output_size((400,200),Settings(width='50%',height='25%',keep_aspect=False)),(200,50))
        with self.assertRaises(ValueError): Settings(width='0%').validate()
        with self.assertRaises(ValueError): Settings(width='1920.5').validate()

    def test_hevc_color_profile_levels_roundtrip_and_options(self):
        image=decode_image(self.p/'source.tif')
        # Matching BT.2020 input retains its original gamut for Main10 export.
        bt2020=dataclasses.replace(Settings(),input_color_space='bt2020')
        np.testing.assert_array_equal(prepare_pq(image,bt2020,'bt2020'),image.normalized())
        with self.assertRaises(ValueError): Settings(hevc_profile='main444-10').validate()
        with self.assertRaises(ValueError): Settings(hevc_data_levels='auto').validate()

        out=self.p/'full422.mp4'
        options=Settings(input_color_space='p3',hevc_color_space='p3',hevc_profile='main422-10',
                         hevc_data_levels='full',preset='ultrafast')
        export_image(image,out,options,'hevc')
        stream=probe(out)['streams'][0]
        self.assertEqual(stream['profile'],'Rext')
        self.assertEqual(stream['pix_fmt'],'yuv422p10le')
        self.assertEqual(stream['color_primaries'],'smpte432')
        self.assertEqual(stream['color_range'],'pc')
        self.assertEqual(stream['nb_frames'],'1')

        converted=self.p/'video-range-bt2020.mp4'
        settings=Settings(input_color_space='p3',hevc_color_space='bt2020',
                          hevc_data_levels='video',preset='ultrafast')
        export_image(image,converted,settings,'hevc')
        stream=probe(converted)['streams'][0]
        self.assertEqual(stream['profile'],'Main 10')
        self.assertEqual(stream['pix_fmt'],'yuv420p10le')
        self.assertEqual(stream['color_primaries'],'bt2020')
        self.assertEqual(stream['color_range'],'tv')

    def test_pq_alpha_composite_is_linear(self):
        rgba=np.full((32,32,4),128,np.uint8); rgba[...,3]=128
        Image.fromarray(rgba).save(self.p/'alpha8.png')
        a=prepare_p3(decode_image(self.p/'alpha8.png'),Settings())
        expected=float(color._pq_inv_oetf(np.array(128/255,dtype=np.float32)))*128/255
        self.assertAlmostEqual(float(color._pq_inv_oetf(a)[16,16,0]),expected,delta=1e-6)

    def test_pq_only_and_two_input_spaces(self):
        for transfer in ['srgb','linear','auto']:
            with self.assertRaises(ValueError): Settings(transfer=transfer).validate()
        for space in ['srgb','auto']:
            with self.assertRaises(ValueError): Settings(input_color_space=space).validate()

    def test_hevc_quality_and_restricted_bitrate(self):
        from exporter import hevc_quality_args
        self.assertEqual(hevc_quality_args(Settings()),['-crf','8.0'])
        self.assertEqual(hevc_quality_args(Settings(hevc_quality='medium')),['-crf','23.0'])
        args=hevc_quality_args(Settings(hevc_rate_control='bitrate',bitrate_kbps=25000))
        self.assertEqual(args,['-b:v','25000k','-maxrate','25000k','-bufsize','50000k'])
        image=decode_image(self.p/'source.tif')
        mp4=self.p/'restricted.mp4'
        export_image(image,mp4,Settings(hevc_rate_control='bitrate',bitrate_kbps=20000,preset='ultrafast'),'hevc')
        self.assertEqual(probe(mp4)['streams'][0]['nb_frames'],'1')

    def test_uhdr_and_hevc_export_and_no_overwrite(self):
        image=decode_image(self.p/'source.tif')
        settings=Settings(grade=Primaries(.01,.01,1.01,26),width=65,height=41,keep_aspect=False,preset='ultrafast')
        out=self.p/'result.uhdr.jpg'; export_image(image,out,settings)
        self.assertIn(b'hdrgm',out.read_bytes())
        with Image.open(out) as im: self.assertEqual(im.size,(65,41))
        with self.assertRaises(FileExistsError): export_image(image,out,settings)
        mp4=self.p/'result.mp4'; export_image(image,mp4,settings,'hevc')
        data=probe(mp4); stream=data['streams'][0]
        self.assertEqual((stream['width'],stream['height']),(66,42))
        self.assertEqual(stream['nb_frames'],'1')
        self.assertEqual(stream['color_transfer'],'smpte2084')
        self.assertEqual(stream['profile'],'Main 10')
        self.assertEqual(stream['codec_tag_string'],'hvc1')
        self.assertFalse(list(self.p.glob('.hdr-export-*')))


if __name__=='__main__': unittest.main()
