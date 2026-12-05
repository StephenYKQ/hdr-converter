"""Offline verification for the frozen macOS runtime."""
import json
from pathlib import Path
import sys
import numpy as np
import imagecodecs
from grading import Primaries
from image_io import DecodeCache
from processing import Settings
from exporter import export_image
from tools.convert_p3_pq_tiff_to_hevc_mp4 import probe, tool_path


def verify_runtime(destination):
    folder=Path(destination)
    folder.mkdir(parents=True,exist_ok=True)
    ramp=np.linspace(0,.75,128,dtype=np.float32)[None,:,None]
    rgb=np.broadcast_to(ramp,(80,128,3)).copy()
    rgb[...,1]*=.8
    rgb[...,2]*=.6
    source=folder/'runtime-source.png'
    source.write_bytes(imagecodecs.png_encode((rgb*65535+.5).astype(np.uint16)))
    cache=DecodeCache()
    image=cache.get(source)
    settings=Settings(grade=Primaries(.01,.01,1.01,26),width=65,height=41,keep_aspect=False,preset='ultrafast')
    jpg=export_image(image,folder/'runtime.uhdr.jpg',settings,force=True)
    mp4=export_image(image,folder/'runtime.mp4',settings,'hevc',force=True)
    stream=probe(mp4)['streams'][0]
    assert image.pixels.dtype==np.uint16
    assert cache.get(source) is image
    assert b'hdrgm' in jpg.read_bytes()
    assert (stream['width'],stream['height'])==(66,42)
    assert stream['nb_frames']=='1'
    assert stream['codec_name']=='hevc' and stream['profile']=='Main 10'
    outputs=[str(jpg),str(mp4)]
    from apple_gainmap import apple_gainmap_available
    if apple_gainmap_available():
        apple=export_image(image,folder/'runtime.apple-gainmap.heic',settings,'apple_gainmap',force=True)
        outputs.append(str(apple))
        legacy=export_image(image,folder/'runtime.legacy.heic',settings,'apple_gainmap_legacy',force=True)
        outputs.append(str(legacy))
    report={'status':'PASS','frozen':bool(getattr(sys,'frozen',False)),
            'python':sys.version,'ffmpeg':tool_path('ffmpeg'), 'ffprobe':tool_path('ffprobe'),
            'decode':'16-bit PNG','outputs':outputs,
            'hevc':{k:stream[k] for k in ['codec_name','profile','width','height','nb_frames','pix_fmt','color_space','color_transfer','color_primaries','codec_tag_string']}}
    (folder/'runtime-check.json').write_text(json.dumps(report,indent=2)+'\n')
    return report
