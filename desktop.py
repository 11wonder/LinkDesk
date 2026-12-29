import io
import sys
import time
from contextlib import ExitStack

import mss
from PIL import Image, ImageDraw

MAC = sys.platform == "darwin"
if MAC:
    import Quartz as Q
else:
    import ctypes
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(-4)
    except OSError:
        pass
    from pynput import mouse, keyboard

CODES = dict(zip("asdfhgzxcv_bqweryt123465=97-80]ou[ip", range(36)))
CODES.update(dict(zip("lj'k;\\,/nm.", range(37, 48))))
CODES.update(enter=36, tab=48, space=49, backspace=51, esc=53, delete=117,
             left=123, right=124, down=125, up=126, home=115, end=119,
             page_up=116, page_down=121)
CODES.pop("_")


class Desktop:
    def __init__(self):
        self.capture = None
        self.monitor = None
        self.held = None
        self.last = (0, 0, 0)
        self.count = 1
        if not MAC:
            self.mouse = mouse.Controller()
            self.keyboard = keyboard.Controller()

    def frame(self, width):
        if self.capture is None:
            self.capture = mss.mss()
            self.monitor = next((m for m in self.capture.monitors[1:]
                                 if m["left"] == m["top"] == 0), self.capture.monitors[1])
        m = self.monitor
        shot = self.capture.grab(m)
        img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        img.thumbnail((width, width), Image.Resampling.BILINEAR)
        x, y = Q.CGEventGetLocation(Q.CGEventCreate(None)) if MAC else self.mouse.position
        x = round((x - m["left"]) * img.width / m["width"])
        y = round((y - m["top"]) * img.height / m["height"])
        ImageDraw.Draw(img).polygon([(x,y),(x+5,y+19),(x+9,y+11),(x+17,y+9)],
                                    fill="#111827", outline="white", width=2)
        out = io.BytesIO()
        img.save(out, "JPEG", quality=66)
        return out.getvalue()

    def pointer(self, msg):
        m = self.monitor
        if not m:
            return
        x, y = [m[start]+round(max(0,min(1,float(msg[k])))*(m[size]-1))
                for k,start,size in [('x','left','width'),('y','top','height')]]
        op = msg['op']
        button = self.held or int(msg.get("button")==2)
        if op == "down":
            if self.held is not None:
                return
            t, a, b = self.last
            now = time.monotonic()
            self.count = 2 if now-t < .42 and abs(x-a)+abs(y-b)<6 else 1
            self.last = now,x,y
            self.held = button
        elif op == "up" and self.held is None:
            return
        if MAC:
            kind = {"down":(1,3),"up":(2,4),"move":(6,7) if self.held is not None else (5,5)}
            event = Q.CGEventCreateMouseEvent(None,kind[op][button],(x,y),button)
            Q.CGEventSetIntegerValueField(event,Q.kCGMouseEventClickState,self.count)
            Q.CGEventPost(Q.kCGHIDEventTap,event)
        else:
            self.mouse.position = (x,y)
            btn = mouse.Button.right if button else mouse.Button.left
            if op == "down":
                self.mouse.press(btn)
            elif op == "up":
                self.mouse.release(btn)
        if op == "up":
            self.held = None

    def key(self, key, mods):
        if key not in CODES:
            return
        if MAC:
            flags = sum(flag for k,flag in [('ctrl',Q.kCGEventFlagMaskControl),
                        ('cmd',Q.kCGEventFlagMaskCommand),('alt',Q.kCGEventFlagMaskAlternate),
                        ('shift',Q.kCGEventFlagMaskShift)] if k in mods)
            for down in (True,False):
                event = Q.CGEventCreateKeyboardEvent(None,CODES[key],down)
                Q.CGEventSetFlags(event,flags)
                Q.CGEventPost(Q.kCGHIDEventTap,event)
        else:
            with ExitStack() as stack:
                for name in ('ctrl','alt','shift','cmd'):
                    if name in mods:
                        stack.enter_context(self.keyboard.pressed(getattr(keyboard.Key,name)))
                self.keyboard.tap(key if len(key)==1 else getattr(keyboard.Key,key))

    def handle(self, msg):
        op = msg['op']
        if op in ('move','down','up'):
            self.pointer(msg)
        elif op == 'wheel':
            n = min(8,max(-8,int(msg['n'])))
            if MAC:
                Q.CGEventPost(Q.kCGHIDEventTap,Q.CGEventCreateScrollWheelEvent(None,1,1,n))
            else:
                self.mouse.scroll(0,n)
        elif op == 'key':
            self.key(msg['key'],msg.get('mods',[]))
        elif op == 'text':
            for ch in msg['text'][:500]:
                if ch in '\n\t':
                    self.key('enter' if ch=='\n' else 'tab',[])
                elif MAC:
                    for down in (True,False):
                        event = Q.CGEventCreateKeyboardEvent(None,0,down)
                        Q.CGEventKeyboardSetUnicodeString(event,len(ch.encode("utf-16-le"))//2,ch)
                        Q.CGEventPost(Q.kCGHIDEventTap,event)
                else:
                    self.keyboard.type(ch)

    def close(self):
        if self.held is not None:
            if MAC:
                pos = Q.CGEventGetLocation(Q.CGEventCreate(None))
                Q.CGEventPost(Q.kCGHIDEventTap,Q.CGEventCreateMouseEvent(None,(2,4)[self.held],pos,self.held))
            else:
                self.mouse.release(mouse.Button.right if self.held else mouse.Button.left)
            self.held = None
        if self.capture:
            self.capture.close()
            self.capture = None
