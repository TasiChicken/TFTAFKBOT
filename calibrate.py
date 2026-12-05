"""Create a screen reference (template) from an unscaled 1920x1080 client-area screenshot."""
import argparse
from pathlib import Path
import numpy as np
from PIL import Image

p=argparse.ArgumentParser(description=__doc__)
p.add_argument("image",type=Path)
p.add_argument("folder",type=Path)
p.add_argument("box",nargs=4,type=int,metavar="PIXEL")
p.add_argument("--name", default="board", help="template name, e.g. board, confirm, again")
a=p.parse_args()
img=Image.open(a.image).convert("RGB")
x,y,r,b=a.box
if not (0<=x<r<=img.width and 0<=y<b<=img.height):
    p.error("Invalid crop")
patch=np.asarray(img.crop((x,y,r,b)))
if patch.std(axis=(0,1)).max()<10: p.error("Select a distinctive label")
a.folder.mkdir(parents=True,exist_ok=True)
np.savez(a.folder/(a.name+".npz"),patch=patch[:,:,::-1],xy=[x,y],size=img.size)
print("Saved",a.folder/(a.name+".npz"))
