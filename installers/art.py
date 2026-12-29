"""Generate the shared desktop and phone illustration and application icons."""
from PIL import Image,ImageDraw,ImageColor
import math
from pathlib import Path
S=4
def color(a,b,t):
    return tuple(round(x+(y-x)*t) for x,y in zip(ImageColor.getrgb(a),ImageColor.getrgb(b)))
def xy(p):return tuple(round(i*S) for i in p)
def rect(box,r,c,edge=None,w=1):d.rounded_rectangle(xy(box),r*S,c,edge,round(w*S))
def line(p,c,w):d.line(xy(p),c,round(w*S),joint='curve')
def dot(x,y,r,c):d.ellipse(xy((x-r,y-r,x+r,y+r)),c)
def poly(p,c):d.polygon(xy(p),c)
def wallpaper(x,y,w,h):
    global d
    pic=Image.new('RGB',xy((w,h)))
    d=ImageDraw.Draw(pic)
    for i in range(h*S):
        d.line((0,i,w*S,i),color('#4c74fe','#8df5ed',min(1,i/(h*S)*1.5)))
    dot(.72*w,.35*h,.135*h,'#fff3cc')
    for layer,c in enumerate(('#70b2de','#337ecd','#2154a8','#123478')):
        p=[0,h]
        for i in range(w+1):
            t=i/w
            a=.48+layer*.145+.12*math.sin(t*5+layer*2)+.025*math.cos(15*t+layer*3)
            p.extend([i,h*a])
        poly(p+[w,h],c)
    mask=Image.new('L',pic.size)
    ImageDraw.Draw(mask).rounded_rectangle((0,0,pic.width-1,pic.height-1),5*S,255)
    img.paste(pic,xy((x,y)),mask)
    d=ImageDraw.Draw(img)
img=Image.new('RGBA',xy((320,220)))
d=ImageDraw.Draw(img)
for r in (104,82):
    d.ellipse(xy((160-r,110-r,160+r,110+r)),outline='#5992c3',width=2)
for x,y in [(37,100),(275,64),(74,36),(253,180),(283,145)]:
    line((x-4,y,x+4,y),'#86f8e4',1.5);line((x,y-4,x,y+4),'#86f8e4',1.5)
dot(98,26,3,'#82bbff');dot(267,102,2,'#82bbff')
poly((130,153,163,153,168,176,125,176),'#9cb7f0')
rect((103,175,190,180),2,'#e7f3ff')
rect((46,46,248,159),10,'#b7d3ff','#eaf8ff',2)
wallpaper(52,52,190,96)
dot(147,154,1.7,'#4667a9')
rect((208,85,266,187),10,'#101d42','#d5eaff',2.5)
wallpaper(213,91,48,90)
rect((229,93,245,96),2,'#132348')
line((229,178,245,178),'#ebffff',1.5)
for x,y in [(134,107),(141,112),(149,115),(158,116),(167,115),(176,111)]:dot(x,y,1.6,'#f2ffff')
dot(188,103,16,'#68f6d4')
line((181,103,195,103,190,98),'#0b2951',2)
line((195,103,190,108),'#0b2951',2)
img=img.resize((960,660),Image.Resampling.LANCZOS)
img.save('assets/devices.png')
img.save('android/res/drawable-nodpi/devices.png')
S=16
img=Image.new('RGBA',(1024,1024));d=ImageDraw.Draw(img)
rect((3,3,61,61),14,'#1060d9')
rect((12,16,50,42),5,'#1060d9','#ffffff',3)
line((31,42,31,48,23,48,38,48),'white',3)
poly((33,29,55,38,46,41,42,51),'#63ffdb')
img.save('assets/linkdesk.icns')
img.save('assets/linkdesk.ico',sizes=[(i,i) for i in [16,32,48,64,128,256]])
img.resize((144,144),Image.Resampling.LANCZOS).save('assets/logo.png')
