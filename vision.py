import random
import numpy as np

EXACT_DIFF=8    # mean per-channel difference that always counts as a match
SHAPE_NCC=.9    # correlation needed when the colours drift (animated glow, hover)
SHAPE_DIFF=60   # ...but colours may not drift further than this
                # (the "購買經驗值" board marker greys out below 4 gold; dialogs dim the screen)

def ncc(a,b):
    """Normalised cross-correlation of the grey images: ignores brightness shifts."""
    a=a.mean(axis=2); b=b.mean(axis=2)
    a=a-a.mean(); b=b-b.mean()
    den=np.sqrt((a*a).sum()*(b*b).sum())
    return float((a*b).sum()/den) if den else 0.0

def matches(rgb,ref):
    patch,(x,y),size=ref
    h,w=patch.shape[:2]
    if (rgb.shape[1],rgb.shape[0])!=tuple(size):
        return False
    area=rgb[y:y+h,x:x+w]
    if area.shape!=patch.shape:
        return False
    diff=np.abs(area.astype("int16")-patch).mean()
    if diff<EXACT_DIFF:
        return True
    # Buttons such as "開始" have an animated light sweep over the background;
    # the text keeps its shape, so accept a strong correlation with moderate colour drift.
    return diff<SHAPE_DIFF and ncc(area.astype("float32"),patch.astype("float32"))>=SHAPE_NCC

def phase(rgb,refs):
    # Surrender confirmation dialog sits on top of the settings menu: check it first.
    if "confirm" in refs and matches(rgb,refs["confirm"]): return "confirm"
    for overlay in ("leave", "settings", "mode"):
        if overlay in refs and matches(rgb,refs[overlay]):
            if overlay!="leave" or matches(rgb,refs["result"]):
                return overlay
    # Post-game standings screen with the "再來一場" (play again) button.
    if "again" in refs and matches(rgb,refs["again"]): return "again"
    if matches(rgb,refs["accept"]) and ("match_label" not in refs or matches(rgb,refs["match_label"])): return "accept"
    if matches(rgb,refs["normal"]) and matches(rgb,refs["queue"]): return "queue"
    if "home" in refs and matches(rgb,refs["home"]): return "home"
    if matches(rgb,refs["board"]): return "board"
    return "waiting"

def available(rgb,c):
    dx,dy=c["available_offset"]
    color=np.array(c["available_rgb"])
    result=set()
    for i,(x,y) in enumerate(c["slot_centers"]):
        px,py=x+dx,y+dy
        if not (1<=px<rgb.shape[1]-1 and 1<=py<rgb.shape[0]-1):
            continue
        if c.get("shop_detector")=="price_icon":
            area=rgb[py-6:py+7,px-8:px+9].astype("int16")
            red,green,blue=area.transpose(2,0,1)
            gold=(red>135)&(green>110)&(red-blue>37)&(green-blue>20)
            if gold.sum()>=12:
                result.add(i)
            continue
        sample=np.median(rgb[py-1:py+2,px-1:px+2],axis=(0,1))
        if np.max(np.abs(sample-color))<=c["color_tolerance"]:
            result.add(i)
    return result

def select_slot(visible,blocked):
    options=sorted(visible-blocked)
    return random.choice(options) if options else None
