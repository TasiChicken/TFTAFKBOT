"""Offline screenshot verification. No window access or mouse input."""
import argparse
import json
from pathlib import Path
import numpy as np
from PIL import Image
from vision import phase,available

def inspect(files):
    root=Path(__file__).resolve().parent
    c=json.loads((root/"screens.json").read_text(encoding="utf-8-sig"))
    refs={}
    for f in (root/c["templates"]).glob("*.npz"):
        with np.load(f,allow_pickle=False) as d:
            refs[f.stem]=(d["patch"][:,:,::-1].astype("int16"),d["xy"],d["size"])
    for file in files:
        rgb=np.array(Image.open(file).convert("RGB"))
        state=phase(rgb,refs)
        slots=sorted(i+1 for i in available(rgb,c)) if state=="board" else []
        print(Path(file).name,state,slots)
if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("images",nargs="+")
    inspect(parser.parse_args().images)
