"""Deterministic project-native app mark, rendered at macOS icon sizes."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter
import math
root=Path(__file__).resolve().parent.parent
size=1024
im=Image.new('RGBA',(size,size))
d=ImageDraw.Draw(im)
d.rounded_rectangle((44,44,980,980),radius=210,fill='#1c2331')
d.rounded_rectangle((47,47,977,977),radius=207,outline='#44546e',width=3)
# Exposure aperture: a luminous diamond and three increasing signal bars.
for k in range(100):
 t=k/100
 color=(round(80+110*t),round(155+75*t),255,255)
 y=260+k*4
 half=200*(1-abs(y-460)/200)
 if half>0:
  d.line((512-half,y,512+half,y),fill=color,width=5)
d.line((362,460,512,310,662,460,512,610,362,460),fill='#e6f5ff',width=18,joint='curve')
for x,height,color in [(327,70,'#7299ce'),(475,110,'#8cc6ff'),(623,157,'#d8eeff')]:
 d.rounded_rectangle((x,777-height,x+75,777),radius=18,fill=color)
im.save(root/'assets/icon.png')
im.save(root/'assets/HDRConverter.icns',sizes=[(16,16),(32,32),(64,64),(128,128),(256,256),(512,512),(1024,1024)])
