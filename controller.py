import argparse
import ctypes
import json
import logging
import random
import subprocess
import sys
import time
from collections import deque
from pathlib import Path

import numpy as np
import psutil
import win32gui
import win32process
from PIL import ImageGrab

from match_clock import MatchClock
from vision import available,matches,phase,select_slot

BASE=Path(__file__).resolve().parent
USER=ctypes.windll.user32
CLICK_SETTLE=.08  # seconds between moving the cursor and pressing
CLICK_HOLD=.08    # seconds the button stays down

def same_exe(proc,c):
    try:
        return Path(proc.exe())==Path(c["process_exe"])
    except (psutil.Error,OSError):
        return False

def client_processes(c):
    """Running processes of the configured client executable (window may not exist yet)."""
    return [p for p in psutil.process_iter() if same_exe(p,c)]

def window_titles(pids):
    titles=[]
    def visit(hwnd,_):
        if win32gui.IsWindowVisible(hwnd) and win32process.GetWindowThreadProcessId(hwnd)[1] in pids:
            titles.append(win32gui.GetWindowText(hwnd))
        return True
    win32gui.EnumWindows(visit,None)
    return titles

def find(c):
    hits=[]
    want=c["window_title"].strip()
    def visit(hwnd,_):
        # The game pads its title with spaces (e.g. "TFT  "), so compare trimmed.
        if win32gui.IsWindowVisible(hwnd) and win32gui.GetWindowText(hwnd).strip()==want:
            _,pid=win32process.GetWindowThreadProcessId(hwnd)
            try:
                proc=psutil.Process(pid)
                if Path(proc.exe())==Path(c["process_exe"]):
                    hits.append((hwnd,proc))
            except (psutil.Error,OSError):
                pass
        return True
    win32gui.EnumWindows(visit,None)
    if len(hits)>1:
        raise RuntimeError("Multiple matching windows; close the duplicate.")
    return hits[0] if hits else (None,None)

def bounds(h):
    if win32gui.GetForegroundWindow()!=h or win32gui.IsIconic(h):
        return None
    _,_,w,height=win32gui.GetClientRect(h)
    if w<=0 or height<=0: return None
    x,y=win32gui.ClientToScreen(h,(0,0))
    return x,y,x+w,y+height

def click(h,box,pt,right):
    # ctypes/win32 calls need plain Python ints, not numpy integers.
    x,y=int(box[0]+pt[0]),int(box[1]+pt[1])
    if not (box[0]<=x<box[2] and box[1]<=y<box[3]): return False
    def ready():
        owner=win32gui.WindowFromPoint((x,y))
        return bounds(h)==box and (owner==h or win32gui.IsChild(h,owner))
    if not ready(): return False
    USER.SetCursorPos(x,y)
    # The game polls input once per frame: let it see the move (hover) first,
    # then hold the button long enough that press and release land in different frames.
    time.sleep(CLICK_SETTLE)
    USER.mouse_event(1,0,0,0,0)  # MOUSEEVENTF_MOVE with no offset: raises a move event at the new spot
    time.sleep(CLICK_SETTLE)
    if not ready(): return False
    down,up=(8,16) if right else (2,4)
    USER.mouse_event(down,0,0,0,0)
    time.sleep(CLICK_HOLD)
    USER.mouse_event(up,0,0,0,0)
    return True

KEYS={"d":0x44,"f":0x46}  # D = reroll shop, F = buy XP

def pick_key(weights):
    """Weighted random choice, e.g. {"d":1,"f":5} -> D one time in six."""
    names=[k for k,w in weights.items() if w>0]
    return random.choices(names,[weights[k] for k in names])[0]

def press(vk):
    # Send the scan code too and hold briefly, so the game sees it within a frame.
    scan=USER.MapVirtualKeyW(vk,0)
    USER.keybd_event(vk,scan,0,0)
    time.sleep(CLICK_HOLD)
    USER.keybd_event(vk,scan,2,0)
    return True

def load_refs(folder):
    refs={}
    # surrender is needed once the match timer runs out; result is needed to trust leave.
    required=["normal","queue","accept","board","surrender"]
    if (folder/"leave.npz").exists(): required.append("result")
    for name in required + [r for r in ("home","mode","settings","leave","result","match_label","confirm","again") if r not in required and (folder/(r+".npz")).exists()]:
        path=folder/(name+".npz")
        if not path.exists():
            raise SystemExit(f"Missing {path}. See README.md for calibration.")
        with np.load(path,allow_pickle=False) as d:
            refs[name]=(d["patch"][:,:,::-1].astype("int16"),tuple(int(v) for v in d["xy"]),tuple(int(v) for v in d["size"]))
    return refs

def loop(c,refs,live):
    clock=MatchClock(c["surrender_after_minutes"])
    launches=deque()
    waiting_until=0
    hung_since=None
    prev=None
    blocked=set()
    clicked=None
    unknown_since=None
    next_buy=next_move=0
    next_key=None  # set after the first walk of a match
    status=None
    last_handle=None
    while not USER.GetAsyncKeyState(0x7B)&0x8000:
        now=time.monotonic()
        h,proc=find(c)
        if h!=last_handle:
            prev=clicked=unknown_since=hung_since=None
            blocked.clear()
            last_handle=h
        if not h:
            procs=client_processes(c)
            if procs:
                # Game is already starting (or its window title differs): never launch a second copy.
                if status!="starting":
                    logging.info("Client process running; waiting for window %r. Its windows: %s",
                                 c["window_title"],window_titles({p.pid for p in procs}) or "none yet")
                    status="starting"
                waiting_until=now+c["startup_seconds"]
                time.sleep(1)
                continue
            if not c["launch"]:
                if status!="missing": logging.info("Waiting for configured test window %s",c["window_title"])
                status="missing"
                time.sleep(.4)
                continue
            if not live:
                if status!="missing": logging.info("Preview: client not found; would launch it in run mode.")
                status="missing"
                time.sleep(.4)
                continue
            if now>=waiting_until:
                while launches and now-launches[0]>600: launches.popleft()
                if len(launches)>=c["restart_limit_per_10min"]+1:
                    raise SystemExit("Launch limit reached. Check client and configuration.")
                subprocess.Popen(c["launch"],cwd=c["launch_cwd"])
                launches.append(now)
                waiting_until=now+c["startup_seconds"]
                logging.info("Client launch requested.")
            time.sleep(.4)
            continue
        waiting_until=0
        if USER.IsHungAppWindow(h):
            hung_since=now if hung_since is None else hung_since
            if now-hung_since>=c["hang_seconds"]:
                if live and c["launch"]:
                    if not USER.IsHungAppWindow(h): continue
                    logging.warning("Restarting unresponsive client PID %s",proc.pid)
                    try:
                        proc.terminate()
                        proc.wait(timeout=10)
                    except psutil.TimeoutExpired:
                        logging.warning("Client ignored terminate; killing PID %s",proc.pid)
                        try:
                            proc.kill()
                            proc.wait(timeout=10)
                        except psutil.Error as e:
                            logging.warning("Could not kill client: %s",e)
                    except psutil.Error as e:
                        logging.warning("Could not terminate client: %s",e)
                else:
                    logging.warning("Preview: unresponsive client.")
                hung_since=None
            time.sleep(.4)
            continue
        hung_since=None
        box=bounds(h)
        if not box:
            prev=None
            if status!="focus":
                logging.info("Focus the test client to continue.")
                status="focus"
            time.sleep(.3)
            continue
        size=(box[2]-box[0],box[3]-box[1])
        if size!=refs["board"][2]:
            prev=None
            if status!="size":
                logging.warning("Client area is %dx%d; templates need %dx%d. Change the game resolution or windowed size.",*size,*refs["board"][2])
                status="size"
            time.sleep(1)
            continue
        rgb=np.asarray(ImageGrab.grab(bbox=box,all_screens=True).convert("RGB"))
        stage=phase(rgb,refs)
        if stage!=status:
            logging.info("Screen: %s",stage)
            status=stage
        if stage!=prev:
            prev=stage
            time.sleep(.25)
            continue
        command=clock.decide(stage,now)
        if command:
            prefix="Input" if live else "Preview"
            if command=="escape" and bounds(h)==box:
                if live:
                    USER.keybd_event(0x1B,0,0,0)
                    USER.keybd_event(0x1B,0,2,0)
                clock.sent(command,now)
                logging.info("%s Esc (%d/3)",prefix,clock.attempts)
            elif command in ("surrender","confirm") and matches(rgb,refs[command]):
                patch,(x,y),_=refs[command]
                target=(x+patch.shape[1]//2,y+patch.shape[0]//2)
                if not live or click(h,box,target,False):
                    clock.sent(command,now)
                    logging.info("%s %s; waiting for result",prefix,command)
            time.sleep(.25)
            continue
        if stage in ("waiting","settings","confirm"):
            unknown_since=unknown_since or now
            if now-unknown_since>4: clicked=None
            time.sleep(.3)
            continue
        unknown_since=None
        point=None
        slot=None
        right=False
        if stage!="board":
            next_key=None  # lobby/result: the next match starts a fresh key timer
        if stage=="board":
            clicked=None
            # Random D (reroll) / F (buy XP) presses, once walking has started and before surrender.
            if next_key is not None and now>=next_key and c["key_weights"]:
                key=pick_key(c["key_weights"])
                if not live or (bounds(h)==box and press(KEYS[key])):
                    logging.info("%s key %s","Input" if live else "Preview",key.upper())
                    if key=="d": blocked.clear()  # shop rerolled: old slots are gone
                    next_key=now+random.uniform(*c["key_interval"])
                time.sleep(.25)
                continue
            visible=available(rgb,c)
            blocked.intersection_update(visible)
            if now>=next_buy:
                slot=select_slot(visible,blocked)
                if slot is not None: point=c["slot_centers"][slot]
            if point is None and now>=next_move:
                x,y,r,b=c["walk_rect"]
                point=(random.randint(x,r),random.randint(y,b))
                right=True
        elif clicked!=stage:
            blocked.clear()
            patch,(x,y),_=refs[stage]
            point=(x+patch.shape[1]//2,y+patch.shape[0]//2)
        if point is not None and (not live or click(h,box,point,right)):
            verb="move" if right else f"buy slot {slot+1}" if slot is not None else stage
            logging.info("%s %s %s","Input" if live else "Preview",verb,point)
            if right:
                next_move=now+c["move_interval"]
                if next_key is None: next_key=now+random.uniform(*c["key_interval"])
            elif slot is not None:
                blocked.add(slot)
                next_buy=now+c["buy_interval"]
            else: clicked=stage
        time.sleep(.25)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("mode",choices=["preview","run"])
    p.add_argument("--config",type=Path,default=BASE/"screens.json")
    args=p.parse_args()
    cfg=args.config.resolve()
    c=json.loads(cfg.read_text(encoding="utf-8-sig"))
    env=dict(python=sys.executable,server=c.get("server_url",""))
    c["process_exe"]=c["process_exe"].format(**env)
    launch = c.get("launch", [])
    if isinstance(launch, str):
        # Windows Popen passes a string command line through to CreateProcess.
        c["launch"] = launch.strip()
    elif isinstance(launch, list) and all(isinstance(arg, str) for arg in launch):
        c["launch"] = [arg.format(**env) for arg in launch]
    else:
        p.error("launch must be a Windows command line or an array of arguments")
    c["launch_cwd"]=str((cfg.parent/c.get("launch_cwd",".")).resolve())
    folder=cfg.parent/c["templates"]
    c.setdefault("surrender_after_minutes",11)
    if not 10 <= c["surrender_after_minutes"]:
        p.error("surrender_after_minutes must be at least 10")
    refs=load_refs(folder)
    w,h=refs["board"][2]
    x,y,r,b=c["walk_rect"]
    if not (0<=x<=r<w and 0<=y<=b<h): p.error("walk_rect outside board")
    dx,dy=c["available_offset"]
    for a,k in c["slot_centers"]:
        if not (0<=a<w and 0<=k<h and 1<=a+dx<w-1 and 1<=k+dy<h-1):
            p.error("Slot or availability marker outside board")
    if min(c["buy_interval"],c["move_interval"],c["startup_seconds"],c["hang_seconds"])<=0:
        p.error("Intervals must be positive")
    c.setdefault("key_interval",[5,15])
    c.setdefault("key_weights",{"d":1,"f":5})
    ki=c["key_interval"]
    if not (isinstance(ki,list) and len(ki)==2 and 0<ki[0]<=ki[1]):
        p.error("key_interval must be [min_seconds, max_seconds] with 0 < min <= max")
    kw={k.lower():v for k,v in c["key_weights"].items()}
    if set(kw)-set(KEYS) or any(v<0 for v in kw.values()):
        p.error("key_weights only supports d and f with non-negative weights")
    c["key_weights"]={k:v for k,v in kw.items() if v>0}  # empty = no key presses
    logging.basicConfig(format="%(asctime)s %(message)s",level=logging.INFO)
    USER.SetProcessDPIAware()
    loop(c,refs,args.mode=="run")

if __name__=="__main__":
    main()
