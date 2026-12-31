"""Koopa Engine 0.1.1 [c] AC Kondo Solutions 1999-2027 - sine-wave platform engine and course maker.

Gameplay inspired by Super Mario Bros. [c] Nintendo 1985-2026. Not affiliated
with or endorsed by Nintendo. Classic SMB1-inspired pixel art is reconstructed in code; no ROM or external
asset files are included. Existing original procedural sounds are unchanged.

Run:
    python -m pip install pygame-ce
    python "koopaengine0.1.1_classic.py"
    python "koopaengine0.1.1_classic.py" --selftest

FILES = OFF: graphics are drawn in RAM from pixel masks and sine geometry.
No external art/audio files are required. Synthesis and 3D terrain retain the
original sine core, with cosine written as sine plus a quarter turn.

Speed: the simulation is locked to the Famicom's own frame rate (60.0988 Hz).

2D    arrows move, Z/Space jump, X run/fire, Down on a pipe mouth warps.
      Player 2: WASD + F (jump) + G (run/fire). F2 swaps the HUD, M mutes.
3D    arrows move (camera relative), Z/Space jump, X run, C ground pound,
      Q/E turn the camera, Tab next world. Worlds are sums of sines; any
      course from the maker can also be played in 3D (F6).
MAKER 4 part pages, 13 themes x day/night x 4 art styles. Left click places,
      or drags a part that is already there; right click erases. Drop items or
      enemies on blocks and pipes to hide them inside; drop Wings/Big/Berry on
      enemies. F5 plays from where you are looking and F5/Esc returns with your
      trail. Ctrl+Z/Y, Ctrl+C/X/V, Delete, Ctrl+S/O.
      Courses are .kengine files (validated JSON, v2; v1 files still open).

2D runtime structure (Engine, Module, Actor/Component, Transform, Camera,
Scene, ResourceSystem, RenderSystem, AudioSystem, PhysicsSystem) follows the
concepts of Thunder Engine: https://github.com/thunder-engine/thunder
(Apache-2.0). Independent reimplementation; no Thunder code is included.
"""
import math, array, sys, json, os, tempfile, time
from pathlib import Path
import pygame as pg

W, H, T, FPS = 256, 240, 16, 60
FAMICOM_HZ = 1789772.727/29780.5  # NTSC CPU clock / cycles per frame = 60.0988

FILES = False
ENGINE = "Koopa Engine 0.1.1"
STUDIO = "AC Kondo Solutions"
TITLE = f"{ENGINE} [c] {STUDIO} 1999-2027"
CREDIT = "(C) AC KONDO SOLUTIONS 1999-2027"

# ---- SMB1 base physics -------------------------------------------------
WALK_ACCEL, RUN_ACCEL, SKID_DECEL = 0.09, 0.14, 0.34
WALK_MAX, RUN_MAX = 1.55, 2.65
GRAVITY, GRAVITY_WATER = 0.28, 0.08
JUMP_V, JUMP_CUT, MAX_FALL, SWIM_V = -6.2, -1.8, 7.0, -2.3
ENEMY_SPEED, SHELL_SPEED, STOMP_BOUNCE = 0.55, 4.0, -3.6
INV_FRAMES, TIME_TICK, START_TIME, LEVEL_W = 120, 24, 400, 212

pg.mixer.pre_init(22050, -16, 1, 512, allowedchanges=0)
pg.init()
screen = pg.display.set_mode((768, 720), pg.RESIZABLE)
pg.display.set_caption(TITLE)
s = pg.Surface((W, H))
clock = pg.time.Clock()

# ===== SINE CORE: every picture and every sound below comes out of sin() =====
TAU=math.tau
S1=math.sin
def C1(a):
    """Cosine is only a sine that started a quarter turn early."""
    return S1(a+TAU/4)
def ease(u):
    """Sine ease from 0 to 1."""
    return (1+S1(math.pi*(max(0.,min(1.,u))-.5)))/2
def hash_sine(*n):
    """Repeatable pseudo-random value in 0..1 from one large sine."""
    v=S1(sum(k*q for k,q in zip(n,(12.9898,78.233,37.719,4.581))))*43758.5453
    return v-math.floor(v)
def mix(a,b,u):return tuple(int(p+(q-p)*u) for p,q in zip(a,b))
def lit(c,v):
    """Lighten (v>0) or darken (v<0) toward warm white / cool black."""
    return mix(c,(255,250,232),v) if v>=0 else mix(c,(24,14,40),-v)

# Four art styles x day/night. Each is a colour curve applied to the same sines.
ART_STYLES=('SUPER','FAMI','NEON','PASTEL')
LOOK={'style':'SUPER','night':False}
def set_look(style='SUPER',night=False):LOOK['style']=style;LOOK['night']=bool(night)
def look_key():return LOOK['style'],LOOK['night']
def grade(c,night=True):
    r,g,b=c[:3];style=LOOK['style']
    if style=='FAMI':r,g,b=(min(255,int(v/51+.5)*51) for v in (r,g,b))
    elif style=='NEON':
        # A sine contrast curve: darks sink, brights glow.
        r,g,b=(int(255*ease((v/255-.5)*1.7+.5)) for v in (r,g,b))
        r,g,b=min(255,int(r*.85+b*.2)),int(g*.8),min(255,int(b*.9+45))
    elif style=='PASTEL':r,g,b=mix((r,g,b),(255,244,238),.38)
    if LOOK['night'] and night:r,g,b=int(r*.42),int(g*.47),min(255,int(b*.62+26))
    return r,g,b

# ---- curve painter: harmonic outlines, filled, banded by a sine light ----
def lobe(cx,cy,rx,ry,*harmonics,steps=64):
    """Closed curve r(a)=1+sum(amp*sin(k*a+phase)) traced with two sines."""
    pts=[]
    for i in range(steps):
        a=TAU*i/steps;r=1+sum(m*S1(k*a+p) for k,m,p in harmonics)
        pts.append((cx+rx*r*C1(a),cy+ry*r*S1(a)))
    return pts
def sweep(x0,y0,x1,y1,wave=0.,cycles=1.,phase=0.,steps=24):
    """Open curve from one point to another, pushed sideways by a sine."""
    dx,dy=x1-x0,y1-y0;n=math.hypot(dx,dy) or 1
    out=[]
    for i in range(steps+1):
        u=ease(i/steps);w=wave*S1(TAU*cycles*u+phase)
        out.append((x0+dx*u-dy/n*w,y0+dy*u+dx/n*w))
    return out
def blob(color,cx,cy,rx,ry,*harmonics,flat=False):
    return ('fill',color,lobe(cx,cy,rx,ry,*harmonics),(cx,cy,rx,ry),flat)
def shape(color,pts,flat=True):
    xs=[p[0] for p in pts];ys=[p[1] for p in pts]
    return ('fill',color,pts,((min(xs)+max(xs))/2,(min(ys)+max(ys))/2,(max(xs)-min(xs))/2+.1,(max(ys)-min(ys))/2+.1),flat)
def line(color,pts,width=1.,flat=True):
    return ('line',color,pts,width,flat)
def paint(w,h,layers,outline=(34,22,44)):
    """Rasterise curves at 8x, sample pixel centres, light each with a sine."""
    Q=8;im=pg.Surface((w,h),pg.SRCALPHA)
    for kind,color,pts,info,flat in layers:
        big=pg.Surface((w*Q,h*Q))
        pp=[(x*Q,y*Q) for x,y in pts]
        if kind=='fill':
            if len(pp)>2:pg.draw.polygon(big,(255,255,255),pp)
            cx,cy,rx,ry=info
        else:
            for x,y in pp:pg.draw.circle(big,(255,255,255),(x,y),info*Q/2)
            cx,cy,rx,ry=w/2,h/2,w/2,h/2
        for y in range(h):
            for x in range(w):
                if big.get_at((x*Q+Q//2,y*Q+Q//2))[0]:
                    c=color
                    if not flat:
                        u,v=(x+.5-cx)/rx,(y+.5-cy)/ry
                        l=S1(-(u*.55+v*.95)*math.pi/2)
                        c=lit(color,.38) if l>.62 else lit(color,-.3) if l<-.55 else color
                    im.set_at((x,y),c)
    if outline:
        solid={(x,y) for x in range(w) for y in range(h) if im.get_at((x,y))[3]}
        for x,y in solid:
            for q in ((x-1,y),(x+1,y),(x,y-1),(x,y+1)):
                if q not in solid and 0<=q[0]<w and 0<=q[1]<h:im.set_at(q,outline)
    return im
def flipped(im):return pg.transform.flip(im,True,False)

_look_cache={}
def styled(im):
    """Current style/night version of a permanent sprite (cached)."""
    if LOOK['style']=='SUPER' and not LOOK['night']:return im
    key=id(im),look_key()
    if key not in _look_cache:
        out=im.copy()
        for y in range(im.get_height()):
            for x in range(im.get_width()):
                c=im.get_at((x,y))
                if c[3]:out.set_at((x,y),(*mix(grade(c,False),grade(c),.45),c[3]))
        _look_cache[key]=out,im
    return _look_cache[key][0]

# ---- sine lettering: straight strokes are eased sweeps, bowls are arcs ----
def _arc(cx,cy,rx,ry,a,b):return ('E',cx,cy,rx,ry,a,b)
_top,_bot=(2,1.5,2,1.5),(2,4.5,2,1.5)
GLYPHS={
 'A':('0206','4246','0444',_arc(2,2,2,2,2,4)),'B':('0006','0030','0333','0636',_arc(3,1.5,1,1.5,3,5),_arc(3,4.5,1,1.5,3,5)),
 'C':(_arc(2,3,2,3,.6,3.4),),'D':('0006','0010','0616',_arc(1,3,3,3,3,5)),'E':('0006','0040','0333','0646'),'F':('0006','0040','0333'),
 'G':(_arc(2,3,2,3,.4,3.4),'2343','4345'),'H':('0006','4046','0343'),'I':('1030','2026','1636'),'J':('4044',_arc(2,4,2,2,0,2)),
 'K':('0006','4003','0346'),'L':('0006','0646'),'M':('0006','0022','2240','4046'),'N':('0006','0145','4046'),'O':(_arc(2,3,2,3,0,4),),
 'P':('0006','0030','0333',_arc(3,1.5,1,1.5,3,5)),'Q':(_arc(2,3,2,3,0,4),'2446'),'R':('0006','0030','0333',_arc(3,1.5,1,1.5,3,5),'2346'),
 'S':(_arc(*_top,1,3.7),_arc(*_bot,3,5.7)),'T':('0040','2026'),'U':('0004','4044',_arc(2,4,2,2,0,2)),'V':('0003','0326','4043','4326'),
 'W':('0006','4046','0624','2446'),'X':('0046','4006'),'Y':('0023','4023','2326'),'Z':('0040','4006','0646'),
 '0':(_arc(2,3,2,3,0,4),'3214'),'1':('1120','2026','1636'),'2':(_arc(2,2,2,2,2.1,4.4),'3306','0646'),'3':(_arc(*_top,2.3,5),_arc(*_bot,3,5.7)),
 '4':('3036','3004','0444'),'5':('0040','0003','0323',_arc(*_bot,3,5.7)),'6':(_arc(*_bot,0,4),'0204',_arc(2,2,2,2,2,3.6)),
 '7':('0040','4016'),'8':(_arc(*_top,0,4),_arc(*_bot,0,4)),'9':(_arc(*_top,0,4),'4244',_arc(2,4,2,2,0,1.6)),
 '.':('2626',),',':('2516',),':':('2222','2525'),';':('2222','2516'),'-':('1333',),'+':('0343','2125'),'/':('4006',),'\\':('0046',),
 '(':(_arc(4,3,2,3,1.2,2.8),),')':(_arc(0,3,2,3,-.8,.8),),'<':('3113','1335'),'>':('1133','3315'),'=':('0242','0444'),
 '!':('2023','2626'),'?':(_arc(2,1.5,2,1.5,2.2,4.8),'2324','2626'),"'":('2021',),'"':('1011','3031'),'|':('2026',),'_':('0646',),
 '[':('1030','1016','1636'),']':('1030','3036','1636'),'*':('0145','4105','2125'),'%':('4006','0000','4646'),'&':(_arc(2,1.5,1,1.5,0,4),_arc(2,4.5,2,1.5,0,4),'2346'),
 '#':('1016','3036','0242','0444'),'$':(_arc(*_top,1,3.7),_arc(*_bot,3,5.7),'2026'),'@':(_arc(2,3,2,3,.4,4),'2343'),'~':('~',),'^':('2002','2042')}
def glyph_curve(ch,steps=40):
    """All stroke points of a character in a 5x7 box."""
    out=[]
    for g in GLYPHS.get(ch.upper(),('0040','0006','4046','0646')):
        for i in range(steps+1):
            u=i/steps
            if g=='~':out.append((4*u,3-1.4*S1(TAU*u)))
            elif g[0]=='E':
                _,cx,cy,rx,ry,a,b=g;t=(a+(b-a)*u)*TAU/4
                out.append((cx+rx*C1(t),cy+ry*S1(t)))
            else:
                x0,y0,x1,y1=map(int,g);v=ease(u)
                out.append((x0+(x1-x0)*v,y0+(y1-y0)*v))
    return out
class SineFont:
    """Drop-in for pg.font.Font whose letters are sampled sine strokes."""
    cells={}
    def __init__(self,_=None,size=13):
        self.scale=2 if size>=20 else 1;self.cache={}
    def size(self,text):return max(1,len(text)*6*self.scale),8*self.scale
    def render(self,text,_aa=False,color=(255,255,255)):
        key=text,tuple(color[:3])
        if key in self.cache:return self.cache[key]
        if len(self.cache)>600:self.cache.clear()
        q=self.scale;im=pg.Surface(self.size(text),pg.SRCALPHA)
        for i,ch in enumerate(text):
            if ch==' ':continue
            if ch not in self.cells:
                self.cells[ch]={(int(x+.5),int(y+.5)) for x,y in glyph_curve(ch)}
            for x,y in self.cells[ch]:im.fill(key[1],((i*6+x)*q,y*q,q,q))
        self.cache[key]=im;return im
font=SineFont(None,13)

# ---- original cast. SINO (sine) and COSI (cosine) are cats with wave tails ----
CAT_COATS=(
 {'coat':(244,138,48),'pale':(255,226,176),'scarf':(44,120,226)},
 {'coat':(120,132,196),'pale':(226,232,255),'scarf':(236,84,128)},
 {'coat':(255,240,206),'pale':(255,255,248),'scarf':(230,64,40)},
 {'coat':(206,240,255),'pale':(255,255,255),'scarf':(120,64,214)})
INK=(34,22,44)
def ear(color,x,y,w,h):return shape(color,[(x-w,y+h),(x+w*.1,y),(x+w,y+h)])
def cat_art(power,twin,pose):
    p=CAT_COATS[(2 if power==2 else 0)+int(twin)];coat,pale,scarf=p['coat'],p['pale'],p['scarf']
    walk={0:0,1:1,2:-1,3:0}[pose];air=pose==3
    wag=pose*TAU/3
    if not power:
        f=1.8*walk
        L=[line(lit(coat,-.18),sweep(4.5,12,1.6,5.5,1.2,1,wag),1.9),
           blob(lit(coat,-.3),6-f,13.7-(1.2 if air else 0),1.7,1.4),blob(coat,7.6,11.4,3.7,2.9),
           blob(pale,9,12,1.9,1.8,flat=True),blob(coat,10+f,13.8-(2.4 if air else 0),1.8,1.4),
           ear(coat,6.7,1,2.1,4),ear(coat,12,1,2.1,4),blob(coat,9.4,6.2,4.8,3.9),
           blob(pale,11,7.8,2.6,1.7,flat=True),blob(scarf,8.6,10.1,3.3,.9),
           line(scarf,sweep(5.4,10.2,3,9+walk*.6,.6,1,wag),1.3),
           shape(INK,lobe(9.6,5.8,.75,1.3)),shape(INK,lobe(12.6,5.8,.75,1.3)),shape((226,92,96),lobe(11.5,7.5,.6,.5))]
        return paint(16,16,L)
    f=2.2*walk
    L=[line(lit(coat,-.18),sweep(4.6,22,1.8,11,1.3,1.2,wag),2.1),
       blob(lit(coat,-.3),5.8-f,26.4-(2 if air else 0),1.9,2.7),blob(lit(coat,-.12),10+f,26.6-(4 if air else 0),1.9,2.6),
       blob(coat,8,19.3,4.2,6.4),blob(pale,9.4,20,2.3,4.5,flat=True),
       ear(coat,6.4,1,2.3,5),ear(coat,12.2,1,2.3,5),blob(coat,9.3,7.6,5,4.6),
       blob(pale,11,9.5,2.8,2,flat=True),blob(scarf,8.6,12.7,4.1,1.3),
       line(scarf,sweep(5,13,1.8,14+walk,.9,1,wag),1.7),
       blob(coat,7.6+f*.9,17.6-(3 if air else 0),1.6,2.4),
       shape(INK,lobe(9.7,7,.8,1.6)),shape(INK,lobe(12.8,7,.8,1.6)),shape((226,92,96),lobe(11.6,9.1,.7,.6))]
    if power==2:L.append(line((255,170,40),sweep(6.5,3.4,12.5,3.4,.8,1.5),1.2))
    return paint(16,30,L)
PLAYER_ART={}
NES_FRAMES={}
for power in range(3):
    for is_luigi in (False,True):
        poses=tuple(cat_art(power,is_luigi,q) for q in range(4))
        NES_FRAMES[power,is_luigi]=(poses,tuple(flipped(q) for q in poses))
        PLAYER_ART[power,is_luigi]=poses[0]
mario,luigi=PLAYER_ART[0,False],PLAYER_ART[0,True]
def player_art(p):
    phase=math.floor(p.frame*max(0.15,min(abs(p.vx),3.0))/6) % 3
    pose=3 if not p.ground else phase if abs(p.vx)>.1 else 0
    return NES_FRAMES[(p.power,bool(p.luigi))][int(p.face<0)][pose]

def spiral(cx,cy,r,turns,steps=60):
    return [(cx+r*(i/steps)*C1(TAU*turns*i/steps),cy+r*(i/steps)*S1(TAU*turns*i/steps)) for i in range(steps+1)]
def blip_art(q,color=(206,84,150)):
    """Walker: a one-eyed jelly whose skirt is a travelling wave."""
    skirt=[(1.5+13*i/20,10.6+1.1*S1(TAU*(i/20*2+q/2))) for i in range(21)]
    dome=[(8+6.5*C1(math.pi+math.pi*i/20),8.4+6.8*S1(math.pi+math.pi*i/20)) for i in range(21)]
    return paint(16,13,[shape(color,dome+skirt[::-1],False),blob((255,255,250),6.2,6.2,3,2.8,flat=True),
        shape(INK,lobe(5.3,6.4,1.2,1.6)),line(lit(color,-.5),sweep(9.6,9.2,12.4,9,.4,1),.9)])
def snail_art(q,color=(66,170,116)):
    foot=[(1.4+13*i/20,11.5+.5*S1(TAU*(i/20*2+q/2))) for i in range(21)]
    skin=(255,212,132)
    return paint(16,13,[shape(skin,[(1.4,9.6),(5,8.6),(13.8,10)]+foot[::-1]),blob(skin,3.2,7.8,2.1,2.4),
        line(skin,sweep(2.6,6,1.8,2,.3,1,q*3),1),line(skin,sweep(4,6,4.6,2,.3,1,q*3),1),
        blob(color,9.6,6.2,4.9,4.7),line(lit(color,-.55),spiral(9.4,6.2,3.7,1.9),.9),
        shape(INK,lobe(2.5,7.4,.6,.9))])
def shell_art(q,color=(66,170,116)):
    return paint(16,13,[blob(color,8,7,6,4.9),blob((255,212,132),8,10.8,5.6,1.2),
        line(lit(color,-.55),[(x,y+.7) for x,y in ((8+(px-8)*1.15,py) for px,py in spiral(8,5.8,4,2))],.9)])
def fish_art(q,color=(250,120,62)):
    w=1.2*S1(math.pi*q)+(.8 if q else -.8)
    return paint(16,13,[shape(lit(color,-.2),[(10,6.5),(14.6,2.4+w),(13.2,6.5),(14.6,10.6+w)]),
        shape(lit(color,.25),[(6,3),(9,.8),(10.5,4)]),blob(color,6.8,6.6,5.4,4),blob((255,236,190),5.6,8.6,3.4,1.5,flat=True),
        blob((255,255,250),4.4,5.6,1.6,1.6,flat=True),shape(INK,lobe(4,5.7,.8,1))])
def hopper_art(q,color=(96,196,64)):
    k=q*1.6
    return paint(16,13,[line(lit(color,-.4),sweep(5,8-k,4,12,1.5,1.5),1.2),line(lit(color,-.4),sweep(11,8-k,12,12,1.5,1.5),1.2),
        blob(color,8,6.6-k*.6,5.4,3.6),blob(color,5,3.4-k*.6,1.9,1.8),blob(color,10.6,3.4-k*.6,1.9,1.8),
        shape((255,255,250),lobe(4.6,3.6-k*.6,1.2,1.2)),shape((255,255,250),lobe(10.2,3.6-k*.6,1.2,1.2)),
        shape(INK,lobe(4.3,3.7-k*.6,.6,.8)),shape(INK,lobe(9.9,3.7-k*.6,.6,.8)),line(lit(color,-.5),sweep(5,7.6-k*.6,11,7.6-k*.6,.7,.5),.9)])
def urchin_art(q,color=(196,44,72)):
    return paint(16,13,[blob(color,8,7,4.7,4.2,(9,.34,q*1.6)),blob(lit(color,.2),7.6,6.8,2.9,2.6),
        shape((255,255,250),lobe(6.4,6.8,1,1.2)),shape((255,255,250),lobe(9.2,6.8,1,1.2)),shape(INK,lobe(6.1,7,.5,.7)),shape(INK,lobe(8.9,7,.5,.7))])
def boss_art(q,color=(108,74,186)):
    """KING HERTZ: a storm-cloud tyrant with a sawtooth crown."""
    t=.6 if q else 0;gold=(255,204,64)
    return paint(25,24,[blob(lit(color,-.3),7-t,21.5,3.2,1.9),blob(lit(color,-.3),17+t,21.5,3.2,1.9),
        blob(color,12.6,13.6,8.6,7.6,(6,.09,q*2)),blob(lit(color,.45),11,16.6,5,4,flat=True),
        shape(gold,[(6,7.4),(5.4,1.6),(9.2,4.4),(12.4,.9),(15.4,4.4),(19.2,1.6),(18.8,7.4)]),line(lit(gold,-.3),sweep(6.4,6.6,18.6,6.6,.5,3),1),
        blob((255,255,250),8.2,11,2.3,2.2,flat=True),blob((255,255,250),14.4,11,2.3,2.2,flat=True),
        shape(INK,lobe(7.4,11.4,1,1.2)),shape(INK,lobe(13.6,11.4,1,1.2)),line(INK,sweep(5.6,8,9.6,9.6,0),1),line(INK,sweep(17,8,13,9.6,0),1),
        line(INK,sweep(6.6,16.4,15,16.4,1,2.5),1.1),blob(color,3.4,15+t,2,2.8),blob(color,21.6,15-t,2,2.8)])
def stomper_art(q,color=(122,130,156)):
    return paint(16,13,[blob(color,8,6.4,6.6,5.2,(4,.08,0)),blob(lit(color,.3),8,5.6,4.6,3.4,flat=True),
        line(INK,sweep(4,3.6,7,5,0),1.1),line(INK,sweep(12,3.6,9,5,0),1.1),shape((255,120,70),lobe(5.6,6,1,1)),shape((255,120,70),lobe(10.4,6,1,1)),
        line(INK,sweep(4.6,9.2,11.4,9.2,.8,2.5),1)])
def saw_art(q,color=(206,212,228)):
    return paint(16,13,[blob(color,8,6.5,5.2,4.7,(8,.18,q*2)),blob((92,96,120),8,6.5,2.2,2),shape((255,206,60),lobe(8,6.5,.8,.8))])
def dart_art(q,color=(64,70,104)):
    return paint(16,13,[shape((255,150,50) if q else (255,214,90),[(12,4.6),(15,6.5+q),(12,8.6)]),shape(color,[(13,2.8),(13,10.4)]+[(6+4.6*C1(TAU/4+math.pi*i/12),6.6+3.8*S1(TAU/4+math.pi*i/12)) for i in range(13)],False),
        shape((255,255,250),lobe(5.2,5.8,1.3,1.4)),shape(INK,lobe(4.8,6,.6,.8))])
ENEMY_ART={'goomba':blip_art,'koopa':snail_art,'shell':shell_art,'fish':fish_art,'hopper':hopper_art,'urchin':urchin_art,'stomper':stomper_art,'saw':saw_art,'dart':dart_art,'bowser':boss_art}
ENEMY_ART={k:tuple((im,flipped(im)) for im in (f(0),f(1))) for k,f in ENEMY_ART.items()}
UNDER_BLIP=tuple((im,flipped(im)) for im in (blip_art(0,(62,130,214)),blip_art(1,(62,130,214))))
WING=paint(12,12,[blob((255,255,255),6,5,5,2.6,(3,.18,0)),blob((230,238,255),7,8,3.4,1.9)],(110,130,170))
WINGS=(WING,pg.transform.flip(WING,False,True))
_big_cache={}
# ===== Classic 8-bit art bank (no ROM data or asset reads) =====
# The masks are authored silhouettes, not extracted graphics.
NES_RED={'R':(181,49,32),'B':(181,49,32),'H':(235,167,83),'K':(111,61,13),
         'W':(235,167,83),'S':(235,167,83),'D':(111,61,13),'Y':(235,167,83)}
NES_GREEN={**NES_RED,'R':(44,151,40),'B':(44,151,40)}
NES_FIRE={**NES_RED,'R':(252,249,220),'B':(181,49,32),'K':(181,49,32),'D':(181,49,32)}
NES_FIRE_L={**NES_FIRE,'B':(44,151,40),'K':(44,151,40),'D':(44,151,40)}
def nes_sprite(rows,pal,size=None):
    im=pg.Surface(size or (max(map(len,rows)),len(rows)),pg.SRCALPHA)
    for y,row in enumerate(rows):
        for x,k in enumerate(row):
            if k in pal and x<im.get_width() and y<im.get_height():im.set_at((x,y),pal[k])
    return im
NES_SMALL=(
 '    RRRRR       ',
 '   RRRRRRRRR    ',
 '   KKKHHKH      ',
 '  KHKHHHKHHH    ',
 '  KHKHHHHKHHH   ',
 '  KKHHHHKKKK    ',
 '    HHHHHHH     ',
 '   KKRKKKK      ',
 '  KKKRKKRKKK    ',
 ' KKKKRRRRKKKK   ',
 ' HHKRHRRHRKHH   ',
 ' HHHRRRRRRHHH   ',
 '   RRR  RRR     ',
 '  DDD    DDD    ',
 ' DDDD    DDDD   ',
 '                ')
NES_BIG=(
 '    RRRRR       ','   RRRRRRRRR    ','  RRRRRRRRRRR   ','   KKKHHKH      ',
 '  KHKHHHKHHH    ','  KHKHHHHKHHH   ','  KKHHHHKKKK    ','   KHHHHHHH     ',
 '    HHHHHHH     ','    HHHHHH      ','    KKRKKK      ','   KKKRKKRK     ',
 '   KKKRKKRKK    ','  KKKKRRRRKKK   ',' KKKKKRRRRKKKK  ',' KKKKKRRRRKKKK  ',
 ' HHHKRHRRHRKHH  ',' HHHKRRRRRRKHH  ',' HHHHRRRRRRHHH  ','    RRRRRRR     ',
 '    RRRRRRR     ','    RRRRRRR     ','   RRRR RRRR    ','   RRR   RRR    ',
 '   RRR   RRR    ','   DDD   DDD    ','  DDDD   DDDD   ',' DDDDD   DDDDD  ',
 ' DDDDD   DDDDD  ','                ')
for power in range(3):
    for twin in (False,True):
        pal=(NES_FIRE_L if twin else NES_FIRE) if power==2 else NES_GREEN if twin else NES_RED
        base=nes_sprite(NES_BIG if power else NES_SMALL,pal,(16,30 if power else 16))
        frames=[base]
        # Walk and airborne poses use offset feet and a raised hand.
        foot_h=7 if power else 4
        top=base.get_height()-foot_h
        for phase in (1,-1,2):
            im=base.copy();im.fill((0,0,0,0),(0,top,16,foot_h))
            left=base.subsurface((0,top,8,foot_h));right=base.subsurface((8,top,8,foot_h))
            im.blit(left,(phase if phase!=2 else -1,top-(2 if phase==2 else 0)))
            im.blit(right,(8-phase,top-(1 if phase==1 else 0)))
            frames.append(im)
        poses=tuple(frames)
        NES_FRAMES[power,twin]=(poses,tuple(flipped(f) for f in poses))
        PLAYER_ART[power,twin]=base
mario,luigi=PLAYER_ART[0,False],PLAYER_ART[0,True]
GOOMBA_PIX=(
 '     BBBBBB     ','   BBBBBBBBBB   ','  BBBBBBBBBBBB  ',' BBBKBBBBKBBBBB ',
 'BBBKKB  BK KBBBB','BBBHKKBBKKHBBBBB',' BBBHBBBBHBBBBB ','  BBBBBBBBBBBB  ',
 '    HHHHHHHH    ','    HHHHHHHH    ','  KKKKHHHHKKKK  ',' KKKKK    KKKKK ',' KKKK      KKKK ')
BROWN={'B':(176,74,28),'H':(242,196,136),'K':(40,25,19)}
BLUE={'B':(39,105,177),'H':(172,219,243),'K':(20,34,69)}
KOOPA_PIX=(
 '         KKKK   ','        KHHHHK  ','        KHEHHK  ','        KHHHHHK ',
 '  KKKKKKKHHHHK  ',' KGGGGGGKHHHK   ','KGLLGGGGKHHK    ','KGLGGLGKKHHK    ',
 'KGGGGGGKHHHK    ',' KGGGGKHHHK     ','  KKKKKHHK      ','   KHHK KHK     ','  KKKK  KKKK    ')
SHELL_PIX=(
 '                ','                ','                ','     KKKKKK     ','   KKGGGGGGKK   ',
 '  KGLGGGLGGGGK  ',' KGLGGGLGGGGGGK ',' KGGGGGGGGGGGGK ',' KGGKGGKGGKGGGK ',
 ' KKKKKKKKKKKKKK ',' KHHHHHHHHHHHHK ','  KKKKKKKKKKKK  ','                ')
TURTLE={'K':(23,36,12),'G':(34,155,32),'L':(142,210,65),'H':(244,205,112),'E':(18,18,18)}
FISH_PIX=(
 '                ','       KKK      ','     KKRRRKK    ','  KKKRRRRRRKK   ',' KRRRRRRRRWHHK  ',
 'KRRRRRRRRRHKEHK ',' KRRRHHHRRHHHK  ',' KRRHHHHHHHHHK  ','  KHHHHHHHHHK   ',
 '   KKKHHHKKK    ','      KKK       ','      KRRK      ','       KK       ')
SPINY_PIX=(
 '                ','    K  K  K     ','   KHK KHKHK    ','  KRHKRHKRHKK   ',' KRRRRRRRRRRK   ',
 'KRRRRRRRRRRRRK  ','KRRRRRRRRRRRRK  ',' KKKKKKKKKKKK   ','  HHHHHHHHHHK   ',
 '  HKHHHHKHHRK   ','  KHHHHHHHHK    ',' KKKK    KKKK   ','                ')
BOSS_PIX=(
 '         K       K       ','        KHK     KHK      ','      KKGKKKKKKKGKK      ','     KGGGGGGGGGGGGGK     ',
 '    KGGGGGGGGGGGGGGGK    ','    KHHEKGGGGGKEHHGK     ','    KHHKKGGGGGKKHHK      ','   KHHHHHHHHHHHHHHK      ',
 '  KHHHHHHHHHHHHHHHK      ',' KHHHHHHKKKKHHHHHHK      ',' KHHHHHHHHHHHHHHHHK      ','  KKKKKKKKKKKKKKKK       ',
 '    KHHHHHHKGGGGGGK      ','    KHHHHHKGGGGGGGGK     ','    KHHHHKGGGLGGGGGK     ','   KHHHHHKGGGLLGGGGK     ',
 '   KHHHHHKGGGGGGGGK      ','   KHHHHHKKGGGGGGK       ','  KHHHHHHKKKKKKKK        ','  KHHHHKK  KHHHHK        ',
 ' KHHHK     KHHHK         ',' KKKK      KKKKK         ','                         ','                         ')
FOE_PAL={**TURTLE,'R':(192,44,27),'W':(252,250,222),'H':(244,207,136)}
def bank(rows,pal,size):
    first=nes_sprite(rows,pal,size);second=first.copy()
    cut=max(2,size[1]//5);y=size[1]-cut
    second.fill((0,0,0,0),(0,y,size[0],cut))
    second.blit(flipped(first.subsurface((0,y,size[0],cut))),(0,y))
    return tuple((im,flipped(im)) for im in (first,second))
ENEMY_ART.update({
 'goomba':bank(GOOMBA_PIX,BROWN,(16,13)), 'koopa':bank(KOOPA_PIX,TURTLE,(16,13)),
 'shell':bank(SHELL_PIX,TURTLE,(16,13)), 'fish':bank(FISH_PIX,FOE_PAL,(16,13)),
 'hopper':bank(KOOPA_PIX,{**TURTLE,'G':(196,44,22),'L':(248,133,90)},(16,13)),
 'urchin':bank(SPINY_PIX,FOE_PAL,(16,13)), 'bowser':bank(BOSS_PIX,FOE_PAL,(25,24))})
UNDER_BLIP=bank(GOOMBA_PIX,BLUE,(16,13))
# Existing extended enemies (crusher, saw, dart) keep original behavior and their geometry.

def enemy_art(kind,tick,right,theme='',big=False):
    bank=UNDER_BLIP if kind=='goomba' and theme=='underground' else ENEMY_ART[kind]
    im=styled(bank[(tick//8)%2][int(right)])
    if big:
        if id(im) not in _big_cache:_big_cache[id(im)]=pg.transform.scale(im,(im.get_width()*2,im.get_height()*2)),im
        im=_big_cache[id(im)][0]
    return im

def heart_curve(cx,cy,r):
    return [(cx+r*S1(TAU*i/48)**3,cy-r*(13*C1(TAU*i/48)-5*C1(2*TAU*i/48)-2*C1(3*TAU*i/48)-C1(4*TAU*i/48))/16) for i in range(48)]
ITEM_ART={
 'mushroom':paint(16,16,[line((74,120,44),sweep(8,5,10.4,1.8,.6,.5),1.3),blob((92,190,74),11.6,2.9,2.6,1.3),
    blob((224,54,92),5.4,9.8,3.9,4.2),blob((224,54,92),10.6,9.8,3.9,4.2),shape((255,220,228),lobe(4.4,8,1,1.3))]),
 'flower':paint(16,16,[shape((240,84,34),[(8+5.6*C1(TAU*i/40)*(1-.22*S1(TAU*i/40)),9.4+5.4*S1(TAU*i/40)-(4.4*max(0,-S1(TAU*i/40))**6)) for i in range(40)],False),
    blob((255,190,50),8,10.6,3.5,3.4,(3,.12,1)),shape((255,250,214),lobe(8,12,1.7,1.9))]),
 'star':paint(16,16,[blob((255,214,58),8,8.3,5.2,5.2,(5,.36,TAU/4)),shape((255,250,214),lobe(7,7.2,1.2,1.2))]),
 'life':paint(16,16,[shape((56,200,116),heart_curve(8,7.6,6.4),False),shape((226,255,236),lobe(5,5.6,1.1,1.4))]),
 'coin':paint(16,16,[blob((250,196,46),8,8,4.6,6),line((255,246,196),[(8+1.7*S1(TAU*i/24),4.4+7.2*i/24) for i in range(25)],1.1)]),
}

NES_MUSH=(
 '     RRRRRR     ','   RRRRRRRRRR   ','  RRWWRRRRRRRR  ',' RRWWWWRRRRRRRR ',
 ' RRRWWWRRWWRRRR ','RRRRRRRRWWWWRRRR','RRWWRRRRWWWWRRRR','RRWWRRRRRWWRRRRR',
 ' RRRRRRRRRRRRRR ','  RRRRRRRRRRRR  ','    HHHHHHHH    ','    HKEHEKHH    ',
 '    HHHHHHHH    ','    HHHHHHHH    ','     HHHHHH     ','                ')
NES_FLOWER=(
 '     RRRRRR     ','   RRRRRRRRRR   ','  RRYYYYYYYYRR  ',' RRYYWWWWYYRRR  ',
 ' RRYYWKKWYYRRR  ','  RYYWWWWYYRR   ','   RRRRRRRRR    ','     RRRRRR     ',
 '       GG       ','       GG       ','   GGG GG GGG   ','  GGGGGGGGGGGG  ',
 '    GGGGGGGG    ','      GGGG      ','       GG       ','                ')
NES_STAR=(
 '       YY       ','       YY       ','      YYYY      ','      YYYY      ',
 'YYYYYYYYYYYYYYYY',' YYYYYYYYYYYYYY ','  YYYYYYYYYYYY  ','   YYKYYYYKYY   ',
 '    YKYYYYKY    ','    YYYYYYYY    ','   YYYYYYYYYY   ','   YYYY  YYYY   ',
 '  YYYY    YYYY  ','  YY        YY  ','                ','                ')
IP={'R':(191,55,25),'W':(248,239,183),'H':(236,183,103),'E':(40,25,19),'K':(40,25,19),'Y':(250,203,36),'G':(34,166,43)}
ITEM_ART.update({
 'mushroom':nes_sprite(NES_MUSH,IP,(16,16)), 'life':nes_sprite(NES_MUSH,{**IP,'R':(43,153,41)},(16,16)),
 'flower':nes_sprite(NES_FLOWER,IP,(16,16)),'star':nes_sprite(NES_STAR,IP,(16,16)),
 'coin':nes_sprite(('                ','      YYYY      ','     YYYYYY     ','    YY Y  YY    ',
 '    YY Y  YY    ','    YY Y  YY    ','    YY Y  YY    ','    YY Y  YY    ',
 '    YY Y  YY    ','    YY Y  YY    ','    YY Y  YY    ','    YY Y  YY    ',
 '    YY Y  YY    ','     YYYYYY     ','      YYYY      ','                '),IP,(16,16))})
FLASH_OBJECTS=ITEM_ART
mini_coin=pg.transform.scale(ITEM_ART['coin'].subsurface((2,1,12,14)),(8,8))
EMBER=paint(9,9,[blob((255,112,30),4.5,4.5,3.4,3.4,(5,.14,0)),shape((255,238,150),lobe(4.2,4.4,1.4,1.4))],(150,30,20))
GHOST=paint(24,24,[shape((236,240,255),[(12+9*C1(math.pi+math.pi*i/20),11+9*S1(math.pi+math.pi*i/20)) for i in range(21)]+
    [(21-18*i/24,18+2.2*S1(TAU*3*i/24)) for i in range(25)],False),shape(INK,lobe(13,10,1.3,2.2)),shape(INK,lobe(18,10,1.3,2.2)),
    line((120,130,190),sweep(12,14.6,19,14.6,.9,1.5),1.1)],(120,130,190))

# ---- themes: the ten maker themes, then three extra ones -------------------
# label, sky top, sky bottom, far ridge, near ridge, turf, soil, pipe, motif
THEMES={
 'overworld':('GROUND',(58,132,226),(190,230,250),(120,184,204),(84,170,120),(84,196,70),(176,108,58),(150,92,214),'hills'),
 'underground':('CAVERN',(12,16,40),(40,58,96),(32,44,84),(24,34,66),(74,150,190),(60,78,122),(214,120,60),'cave'),
 'water':('WATER',(10,52,128),(46,150,200),(26,98,164),(20,78,132),(240,214,130),(56,128,150),(236,122,84),'sea'),
 'ghost':('HAUNT',(22,16,40),(66,52,86),(46,36,70),(34,26,54),(150,140,120),(92,74,84),(120,170,110),'haunt'),
 'airship':('AIRSHIP',(38,34,74),(206,120,96),(120,78,104),(78,54,86),(206,150,78),(142,88,46),(110,124,150),'air'),
 'castle':('CASTLE',(26,14,24),(104,36,34),(66,32,44),(44,22,34),(176,176,190),(104,100,120),(206,170,60),'keep'),
 'desert':('DESERT',(240,170,84),(255,236,184),(232,186,112),(214,154,82),(250,218,128),(212,150,80),(72,160,140),'dune'),
 'snow':('SNOW',(126,170,222),(236,246,255),(190,214,240),(162,194,226),(248,252,255),(140,170,206),(226,84,100),'snow'),
 'forest':('FOREST',(26,74,62),(150,200,130),(50,112,84),(34,82,62),(110,176,56),(110,78,50),(222,150,60),'trees'),
 'sky':('SKY',(80,150,240),(236,246,255),(206,230,255),(182,214,250),(255,255,255),(170,204,240),(250,150,186),'clouds'),
 'synth':('SYNTH',(26,8,58),(246,72,150),(96,28,120),(54,16,86),(64,240,230),(74,30,128),(255,214,70),'grid'),
 'moon':('MOON',(6,8,22),(34,38,70),(86,90,112),(62,66,88),(204,206,216),(120,122,140),(90,200,240),'stars'),
 'candy':('CANDY',(255,176,206),(255,242,222),(255,206,176),(250,158,190),(255,120,160),(196,122,84),(96,204,190),'swirl')}
# Classic solid sky and contrasting terrain for the original world themes.
THEMES.update({
 'overworld':('GROUND',(92,148,252),(92,148,252),(92,148,252),(92,148,252),(29,150,48),(177,76,30),(35,165,37),'hills'),
 'underground':('CAVERN',(0,0,0),(0,0,0),(0,0,0),(0,0,0),(35,105,188),(37,93,162),(35,155,43),'cave'),
 'castle':('CASTLE',(0,0,0),(0,0,0),(0,0,0),(0,0,0),(161,164,173),(104,111,130),(37,159,39),'keep'),
 'water':('WATER',(30,100,215),(30,100,215),(30,100,215),(30,100,215),(237,190,116),(156,115,66),(37,159,39),'sea'),
 'sky':('SKY',(92,148,252),(92,148,252),(92,148,252),(92,148,252),(255,255,255),(187,117,59),(37,159,39),'clouds')})
OWN_THEMES=('synth','moon','candy')
def ridge(x,base,amp,seed):
    """Horizontally looping skyline: whole harmonics of the screen width."""
    a=TAU*x/W
    return base+amp*(.6*S1(2*a+seed)+.3*S1(5*a+seed*2.3)+.15*S1(11*a+seed*4.1))
_backdrops={}
def backdrop(theme):
    key=theme,look_key()
    if key in _backdrops:return _backdrops[key]
    _,top,low,far,near,turf,soil,pipe,motif=THEMES[theme]
    im=pg.Surface((W,H));G=grade
    for y in range(H):pg.draw.line(im,G(mix(top,low,ease(y/(H-1)))),(0,y),(W,y))
    if theme in ('overworld','underground','castle','water','sky'):
        if theme=='overworld':
            for x,cx,h in ((22,53,42),(152,185,28)):
                pts=[(x,208)]+[(x+j,208-int(h*max(0,S1(math.pi*j/94)))) for j in range(95)]+[(x+94,208)]
                pg.draw.polygon(im,G((42,159,43)),pts)
                pg.draw.lines(im,G((18,80,30)),False,pts,1)
        elif theme=='water':
            for x in range(10,W,40):
                for j in range(5):pg.draw.rect(im,G((38,148,65)),(x+int(4*S1(j*.9)),208-j*5,3,7))
        _backdrops[key]=im;return im
    if LOOK['night'] or motif in ('stars','grid'):
        for i in range(70):
            x,y=int(hash_sine(i,3)*W),int(hash_sine(i,9)*130)
            im.set_at((x,y),mix(im.get_at((x,y))[:3],(255,255,235),.35+.6*hash_sine(i,5)))
    if LOOK['night'] and motif not in ('cave','sea','haunt','keep','trees','stars'):
        pg.draw.polygon(im,(250,246,214),lobe(204,44,15,15));pg.draw.polygon(im,G(mix(top,low,.1)),lobe(197,40,13,13))
    def skyline(color,base,amp,seed,fn=ridge):
        for x in range(W):
            y=fn(x,base,amp,seed);pg.draw.line(im,G(color),(x,int(y)),(x,H))
            im.set_at((x,int(max(0,min(H-1,y)))),G(lit(color,.25)))
    fold=lambda x,base,amp,seed:base-amp*abs(S1(TAU*x/W*2+seed))*1.4
    peak=lambda x,base,amp,seed:base-amp*2/math.pi*math.asin(S1(TAU*x/W*3+seed)*.999)
    if motif=='grid':
        for y in range(70,132):
            w=math.sqrt(max(0,31**2-(y-101)**2))
            if S1(y*.9)+(y-76)*.012<.9:pg.draw.line(im,G(mix((255,232,90),(255,70,140),(y-70)/62)),(128-w,y),(128+w,y))
        skyline(far,150,14,1.2,peak);skyline(near,172,0,0)
        for i in range(12):
            y=172+68*(i/12)**2;pg.draw.line(im,G(pipe if i%4==0 else turf),(0,y),(W,y))
        for i in range(-14,15):pg.draw.line(im,G(turf),(128+i*9,172),(128+i*46,H))
    elif motif=='dune':
        pg.draw.polygon(im,G((255,250,214)),lobe(58,52,17,17));skyline(far,160,34,.4,peak);skyline(near,186,14,2)
    elif motif in ('snow','air'):
        skyline(far,150,30,1,peak);skyline(near,186,16,2.6,peak if motif=='snow' else ridge)
        for i in range(90 if motif=='snow' else 0):pg.draw.circle(im,G((255,255,255)),(hash_sine(i,1)*W,hash_sine(i,2)*H),.6+hash_sine(i,7))
        if motif=='air':
            for i in range(5):
                x=i*54-10;y=150+10*S1(i*2.1);pg.draw.polygon(im,G(lit(near,.18)),lobe(x+20,y,30,7,(5,.12,i)))
    elif motif=='trees':
        skyline(far,120,16,1);
        for i in range(9):
            x=i*W/9+6*S1(i*2.7);w=5+3*S1(i*1.9)
            for y in range(20,H):pg.draw.line(im,G(mix(near,far,.25+.2*S1(y*.21+i))),(x-w-1.5*S1(y*.05+i),y),(x+w+1.5*S1(y*.07+i),y))
        for x in range(W):
            y=46+9*S1(TAU*x/W*6)+7*S1(TAU*x/W*11+1);pg.draw.line(im,G(lit(near,.1)),(x,0),(x,y))
        skyline(near,196,10,3)
    elif motif=='cave':
        for x in range(W):
            y=22+26*abs(S1(TAU*x/W*3.5))**3+16*abs(S1(TAU*x/W*8))**2;pg.draw.line(im,G(far),(x,0),(x,y))
        skyline(far,186,22,.9);skyline(near,206,12,2)
        for i in range(16):pg.draw.polygon(im,G(mix(far,turf,.55)),lobe(hash_sine(i,4)*W,60+hash_sine(i,8)*110,2.4,3.6,(4,.3,0),steps=20))
    elif motif=='sea':
        for i in range(9):
            pts=[(x,14+i*17+4*S1(TAU*x/W*3+i*1.7)) for x in range(0,W+1,4)]
            pg.draw.lines(im,G(mix(top,low,.35+i*.07)),False,pts)
        skyline(far,176,20,1.4);skyline(near,204,12,3)
        for i in range(10):
            x=hash_sine(i,6)*W
            pg.draw.lines(im,G(lit(near,.2)),False,[(x+4*S1(j*.7+i),H-j*5) for j in range(5+int(9*hash_sine(i,2)))],2)
    elif motif in ('haunt','keep'):
        for y in range(0,H,16):
            for x in range(W):
                if abs(S1(math.pi*(x+(y//16%2)*16)/32))<.05:pg.draw.line(im,G(far),(x,y),(x,y+15))
            pg.draw.line(im,G(far),(0,y),(W,y))
        for i in range(4):
            x=32+i*64;arch=[(x+15*C1(math.pi+math.pi*j/16),92+26*S1(math.pi+math.pi*j/16)) for j in range(17)]+[(x+15,146),(x-15,146)]
            pg.draw.polygon(im,G(near),arch);glow=(255,120,50) if motif=='keep' else (170,220,140)
            pg.draw.polygon(im,G(mix(near,glow,.55)),[(x+(a-x)*.72,96+(b-92)*.72) for a,b in arch])
            pg.draw.line(im,G(near),(x,66),(x,146),2);pg.draw.line(im,G(near),(x-15,108),(x+15,108),2)
    elif motif=='stars':
        pg.draw.polygon(im,G((70,130,210)),lobe(64,56,20,20));pg.draw.polygon(im,G((110,190,130)),lobe(59,53,10,7,(3,.3,1)))
        skyline(far,176,12,1);skyline(near,200,8,2.4)
        for i in range(9):pg.draw.ellipse(im,G(lit(near,-.25)),(i*31,206+8*S1(i*2.2),18,6))
    elif motif=='swirl':
        for x in range(W):
            y=int(ridge(x,150,18,.6))
            for q in range(y,H,2):
                im.fill(G(lit(far,.3) if S1((x+q)*TAU/32)>.2 else far),(x,q,1,2))
        skyline(near,196,12,2.2)
        for i in range(4):
            x=30+i*64;y=132+8*S1(i*2);pg.draw.line(im,G((255,255,255)),(x,y),(x,y+70),3)
            pg.draw.polygon(im,G(pipe if i%2 else turf),lobe(x,y,14,14))
            pg.draw.lines(im,G((255,255,255)),False,spiral(x,y,12,2.2),2)
    elif motif=='clouds':
        for r in range(3):
            for i in range(6):pg.draw.polygon(im,G(mix(far,(255,255,255),r/2)),lobe(i*52-10+r*21,168+r*24,38,18,(6,.08,i)))
    else:
        skyline(far,158,26,1,fold);skyline(near,190,16,2.2)
    _backdrops[key]=im;return im

class ResourceSystem:
    """Named memory resources only; no filesystem resource loaders."""
    def __init__(self):
        self.cache={}
    def get(self,key,factory):
        if key not in self.cache:self.cache[key]=factory()
        return self.cache[key]
    def clear(self):self.cache.clear()
RESOURCES=ResourceSystem()
TILE_CACHE=RESOURCES.get('tiles',dict)

# ---- tiles: each one is a formula of (x,y) ----------------------------------
ANIMATED_TILES={'lava','beltL','beltR','coin','check','checkon','?','M','star','life'}
def dome(x,y):return S1(math.pi*(x+.5)/16)*S1(math.pi*(y+.5)/16)
def bevel(c,x,y):
    if x in (0,15) or y in (0,15):return lit(c,-.62)
    if y==1 or x==1:return lit(c,.45)
    if y==14 or x==14:return lit(c,-.32)
    return c
def tile_pixel(k,x,y,theme,q):
    _,top,low,far,near,turf,soil,pipe,motif=THEMES[theme]
    if k in ('ground','soil','brick','step'):
        if theme in ('overworld','underground','castle','water','sky'):
            base=soil;light=lit(base,.35);dark=(20,15,20)
            if k=='step':return dark if x in (0,15) or y in (0,15) else light if x==1 or y==1 else base
            if k=='brick':
                if y in (0,7,8,15) or (x+(4 if y>=8 else 0))%8==0:return dark
                return light if y in (1,9) else base
            # broken-stone ground outlined in dark mortar, with cream highlights
            seam=7+(1 if x in (2,3,12,13) else 0)
            if y in (0,15,seam) or x in (0,15) or (y<seam and x==6) or (y>seam and x==11):return dark
            return light if y in (1,seam+1) or x in (1,7) else base
    if k in ('?','M','star','life','used'):
        border=(69,35,20);gold=(232,157,34) if k!='used' else (142,89,51)
        if x in (0,15) or y in (0,15):return border
        if (x,y) in ((2,2),(13,2),(2,13),(13,13)):return border
        if k!='used' and ((4<=x<=10 and y in (4,5)) or (10<=x<=11 and 5<=y<=7) or (7<=x<=10 and 8<=y<=9) or (7<=x<=8 and 11<=y<=12)):return border
        if y==1 or x==1:return (255,213,100) if k!='used' else lit(gold,.35)
        return gold if k=='used' else lit(gold,.10*S1(TAU*q/4))
    grain=S1(x*1.9+y*2.7)*S1(x*.7-y*1.3)
    if k in ('ground','soil'):
        c=lit(soil,.16*grain) if grain>0 else lit(soil,.22*grain)
        if S1(TAU*(x+y*.5)/16)*S1(TAU*(y-x*.25)/16)>.86:c=lit(soil,-.28)
        edge=4+1.5*S1(TAU*x/8)+.8*S1(TAU*x/16)
        if k=='ground':
            if y<1:return lit(turf,.4)
            if y<edge:return lit(turf,.12*S1(TAU*x/8+1))
            if y<edge+1:return lit(turf,-.45)
        return c
    if k=='brick':
        row=y//8;a=abs(S1(math.pi*y/8));b=abs(S1(math.pi*(x+4*row)/8))
        if a<.1 or b<.1:return lit(soil,-.55)
        return lit(mix(soil,(214,96,60),.45),.3 if y%8==1 else -.18 if y%8==7 else .06*grain)
    if k in ('?','M','star','life'):
        c=bevel(lit((248,178,44),.18*S1(TAU*q/4)),x,y)
        if 2<x<13 and abs(y-(7.5-3.2*S1(TAU*(x-3)/9.5)))<1.25:return (124,58,20)
        return c
    if k=='used':return bevel(lit((150,116,92),-.1+.12*dome(x,y)),x,y)
    if k=='step':
        c=bevel(lit(mix(soil,(200,200,205),.35),.3*dome(x,y)),x,y)
        return c
    if k.startswith('pipe'):
        X=x+(16 if k.startswith('pipeR') else 0);lip=not k.endswith('b') and y<6
        a,b=(0,31) if lip else (2,29)
        if X<a or X>b:return None
        if X in (a,b) or (lip and y in (0,5)):return lit(pipe,-.6)
        u=(X-a)/(b-a);v=S1(math.pi*u*1.15+.35)
        return lit(pipe,.55 if .16<u<.26 else .18*v if v>.25 else -.38)
    if k=='cloud':
        t=3.2+1.5*S1(TAU*x/8+1);b=8.5+1.8*S1(TAU*x/16)
        if y<t-1 or y>b+1:return None
        return (150,176,216) if y<t or y>b else (255,255,255) if y<b-2 else (214,228,250)
    if k=='ice':
        c=bevel((150,214,246),x,y);return lit(c,.5) if S1((x+y)*TAU/11)>.86 else c
    if k=='note':
        c=bevel((250,250,255),x,y);d=min(abs(y-(8-2.5*S1(TAU*x/16+p))) for p in (0,math.pi))
        return (226,74,150) if 1<x<14 and d<.8 else c
    if k=='spike':
        h=15*abs(S1(math.pi*(x+.5)/8))
        if 15-y>h:return None
        return (70,76,96) if 15-y>h-1.7 else (232,236,246) if x%8<4 else (164,172,192)
    if k=='lava':
        t=3+1.4*S1(TAU*x/16+TAU*q/4)
        if y<t:return None
        hot=S1(TAU*(x+y*2)/16+TAU*q/4)*S1(TAU*(x-y)/16)
        return (255,240,150) if y<t+1.3 else (255,150,40) if hot>.3 else (222,60,28)
    if k in ('onoffR','onoffB'):
        c=(226,60,64) if k=='onoffR' else (58,116,232);p=bevel(c,x,y)
        if 2<x<13 and abs(y-7.5-(1 if k=='onoffB' else -1)*3*S1(math.pi*(x-2.5)/10.5))<1.2:return (255,255,255)
        return p
    if k in ('red','blue'):return bevel(lit((226,60,64) if k=='red' else (58,116,232),.3*dome(x,y)),x,y)
    if k in ('redoff','blueoff'):
        edge=x in (0,15) or y in (0,15)
        return ((226,60,64) if k=='redoff' else (58,116,232)) if edge and S1((x+y)*TAU/6+.6)>0 else None
    if k in ('beltL','beltR'):
        if y>9:return None
        d=1 if k=='beltR' else -1
        if y in (0,9):return (40,42,58)
        if y in (3,4,5,6):return (255,208,70) if S1(TAU*(x-d*q*2-d*abs(y-4.5))/8)>.35 else (74,78,100)
        return (140,146,170)
    if k=='firebar':
        c=bevel((92,86,110),x,y);r=math.hypot(x-7.5,y-7.5);return (255,150,50) if r<3.4 else (40,32,50) if r<4.6 else c
    if k in ('check','checkon'):
        if x in (3,4):return (236,232,216)
        t=1+S1(TAU*(x-4)/11+TAU*q/4)
        if 4<x<14 and t<=y<t+7:return lit((60,200,240) if k=='check' else (255,196,50),.35*S1(TAU*(x-4)/11+TAU*q/4))
        return None
    if k in ('hidden','crumble'):
        if k=='hidden':return (255,214,90) if (x in (0,15) or y in (0,15)) and S1((x+y)*TAU/6+.6)>0 else (255,240,180) if 2<x<13 and abs(y-(7.5-3.2*S1(TAU*(x-3)/9.5)))<.9 else None
        c=bevel((224,170,110),x,y);return lit(c,-.4) if abs(y-(7.5+2.5*S1(TAU*x/7)))<.8 else c
    if k in ('door','doorb'):
        if x in (0,15) or (k=='door' and y==0):return lit(pipe,-.6)
        if x in (1,14) or (k=='door' and y==1):return lit(pipe,.3)
        if k=='doorb' and 10<x<13 and 1<y<5:return (255,214,80)
        return lit(mix(pipe,(120,70,40),.5),.2*S1(TAU*x/5))
    if k=='pswitch':
        if y<3+2*(1-S1(math.pi*(x+.5)/16)):return None
        if y>12:return (70,60,90) if y==15 else (150,140,170)
        c=lit((70,110,236),.5*S1(math.pi*(x+.5)/16)-.2)
        return (255,255,255) if 3<x<12 and abs(y-8+1.8*S1(TAU*(x-3)/9))<1 else c
    if k=='cannon':
        c=bevel((66,72,96),x,y);r=math.hypot(x-7.5,y-7.5);return (24,20,34) if r<4 else (140,146,176) if r<5.4 else c
    return bevel(soil,x,y)
def tile_art(k,theme,phase=0):
    q=phase%4 if k in ANIMATED_TILES else 0
    if k=='coin':
        w=max(3,int(16*abs(C1(math.pi*q/4))));key=(k,q,look_key())
        if key not in TILE_CACHE:
            im=pg.Surface((16,16),pg.SRCALPHA);im.blit(pg.transform.scale(styled(ITEM_ART['coin']),(w,16)),((16-w)//2,0));TILE_CACHE[key]=im
        return TILE_CACHE[key]
    if k=='onoff':k='onoffR'
    key=(k,theme,q,look_key())
    if key in TILE_CACHE:return TILE_CACHE[key]
    im=pg.Surface((16,16),pg.SRCALPHA)
    for y in range(16):
        for x in range(16):
            c=tile_pixel(k,x,y,theme,q)
            if c is not None:im.set_at((x,y),grade(c))
    TILE_CACHE[key]=im;return im
BURIES={'ground','brick','step','ice','note','lava','firebar','beltL','beltR','crumble','cannon','red','blue','onoff','?','M','used'}
def tile_face(tiles,x,y):
    """Pick turf/soil and pipe mouth/body from the tile above."""
    k=tiles.get((x,y))
    if k=='door':return 'door' if tiles.get((x,y-1))!='door' else 'doorb'
    if k=='ground' and tiles.get((x,y-1)) in BURIES:return 'soil'
    if k in ('pipeL','pipeR') and tiles.get((x,y-1))==k:return k+'b'
    return k

CLOUD_PUFF=paint(32,20,[blob((255,255,255),16,12,13,5.6,(5,.1,1)),blob((255,255,255),12,8,6,5),blob((255,255,255),20,9,6,4.6)],(150,184,226))
# Blocky cloud silhouette built from three-tone, code-native geometry.
CLOUD_PUFF=pg.Surface((32,20),pg.SRCALPHA)
for x,y,w,h in ((2,9,28,8),(6,5,10,10),(13,2,10,13),(21,6,8,10)):
    pg.draw.rect(CLOUD_PUFF,(50,62,96),(x-1,y-1,w+2,h+2))
    pg.draw.rect(CLOUD_PUFF,(255,255,255),(x,y,w,h))
pg.draw.rect(CLOUD_PUFF,(174,207,244),(4,15,24,2))
def scenery(theme):
    """Foreground plant for each theme, 64x16, grown from |sin|."""
    key='scenery',theme,look_key()
    if theme=='overworld':
        if key not in TILE_CACHE:
            im=pg.Surface((64,16),pg.SRCALPHA)
            for x in range(2,62):
                h=4+int(10*abs(S1(math.pi*(x-2)/20)))
                for y in range(16-h,16):
                    im.set_at((x,y),grade((17,83,30) if y==16-h else (38,157,41) if y<14 else (26,120,36)))
            TILE_CACHE[key]=im
        return TILE_CACHE[key]
    if key not in TILE_CACHE:
        _,top,low,far,near,turf,soil,pipe,motif=THEMES[theme];im=pg.Surface((64,16),pg.SRCALPHA)
        spiky=motif in ('dune','snow','keep','grid','stars','cave')
        c=mix(turf,near,.35)
        for x in range(2,62):
            u=(x-2)/59;h=(4+9*S1(math.pi*u))*(abs(S1(TAU*u*2.5)) if spiky else .55+.45*abs(S1(TAU*u*2)))
            for y in range(int(16-h),16):im.set_at((x,y),grade(lit(c,-.5) if y<17-h else lit(c,.22) if y<18.5-h else lit(c,.12*S1(x*.9+y))))
        TILE_CACHE[key]=im
    return TILE_CACHE[key]
def draw_goal(target,a,tick,theme):
    """Beacon pole with a live sine flag, plus the finish arch."""
    pg.draw.rect(target,grade((240,240,226)),(a+6,48,2,160));pg.draw.rect(target,grade((120,120,140)),(a+8,48,1,160))
    pg.draw.circle(target,grade((255,206,60)),(a+7,46),4)
    accent=THEMES[theme][7]
    for i in range(20):
        w=2*S1(i*.45-tick*.12)*(i/20);x=a+5-i
        pg.draw.line(target,grade(lit(accent,.35*S1(i*.45-tick*.12))),(x,54+w),(x,68+w-i*.2))
    if theme in ('overworld','sky','castle','underground','water'):
        a+=50
        base=grade((174,74,36) if theme in ('overworld','sky','water') else (111,121,145))
        mortar=grade((40,24,22));highlight=grade(lit(base,.35))
        # Classic finish castle, crenellated towers, masonry and black door.
        for x,y,w,h in ((a,168,48,40),(a+12,144,24,32)):
            pg.draw.rect(target,mortar,(x,y,w,h))
            pg.draw.rect(target,base,(x+1,y+1,w-2,h-1))
            for yy in range(y+4,y+h,8):
                pg.draw.line(target,mortar,(x,yy),(x+w-1,yy))
                for xx in range(x+((yy//8)%2)*4,x+w,8):
                    pg.draw.line(target,mortar,(xx,yy),(xx,yy+7))
                pg.draw.line(target,highlight,(x+1,yy+1),(x+w-2,yy+1))
            for xx in range(x,x+w,8):
                pg.draw.rect(target,base,(xx,y-5,5,5))
                pg.draw.line(target,mortar,(xx,y-5),(xx+4,y-5))
        pg.draw.rect(target,(0,0,0),(a+18,187,12,21))
        pg.draw.polygon(target,(0,0,0),[(a+18,187),(a+24,180),(a+29,187)])
        return
    a+=50;c=grade(lit(THEMES[theme][6],.1))
    arch=[(a+24+24*C1(math.pi+math.pi*i/20),184+40*S1(math.pi+math.pi*i/20)) for i in range(21)]+[(a+48,208),(a,208)]
    pg.draw.polygon(target,c,arch);pg.draw.polygon(target,grade((24,16,34)),[(a+24+(x-a-24)*.45,208+(y-208)*.55) for x,y in arch])
    pg.draw.lines(target,grade(lit(accent,.3)),False,arch[:21],3)

# ---- sound: one-cycle waves summed from odd sines, played from a table -------
WAVE_N=512
def fourier(duty=.5,harmonics=9):
    t=[sum(2/(n*math.pi)*S1(math.pi*n*duty)*C1(TAU*n*i/WAVE_N) for n in range(1,harmonics+1)) for i in range(WAVE_N)]
    top=max(map(abs,t));return [v/top for v in t]
SQUARE=fourier(.5);PULSE=fourier(.25)
TRIANGLE=[8/math.pi**2*sum((-1)**j*S1(TAU*(2*j+1)*i/WAVE_N)/(2*j+1)**2 for j in range(5)) for i in range(WAVE_N)]
NOISE=[2*hash_sine(i,1)-1 for i in range(WAVE_N)]
def tone(notes):
    if not pg.mixer.get_init():
        return None
    a = array.array('h')
    for hz, d in notes:
        n = int(22050 * d);k=hz*WAVE_N/22050
        for i in range(n):
            a.append(int(2800 * (1 - i / n) * SQUARE[int(i*k)%WAVE_N]))
    return pg.mixer.Sound(buffer=a)

sounds = {k: tone(v) for k, v in {
    'jump': [(330, .05), (660, .09)], 'coin': [(988, .06), (1319, .12)],
    'stomp': [(150, .09)], 'grow': [(330, .05), (440, .05), (660, .1)],
    'die': [(440, .12), (330, .12), (165, .25)], 'fire': [(700, .05), (250, .06)],
    'win': [(523, .12), (659, .12), (784, .12), (1047, .3)]}.items()}

def sound(k):
    snd = sounds.get(k)
    if snd:
        snd.play()

# Original GBC-flavoured score, synthesized in RAM.
SCORE = {
 'menu': ([60,64,67,72,69,67,64,62,65,69,74,72,67,64,62,55], [48,48,45,45,50,50,43,43], .19),
 'overworld': ([72,76,79,76,74,77,81,77,76,74,72,67,69,71,74,67], [48,48,53,53,45,45,55,55], .145),
 'underground': ([48,55,51,58,50,57,53,60,48,55,51,58,46,53,50,55], [36,36,38,38,36,36,34,34], .17),
 'water': ([72,76,79,76,74,71,69,72,77,81,84,81,79,74,71,67], [48,48,45,45,53,53,55,55], .24),
 'sky': ([79,81,84,88,86,84,81,79,77,79,81,84,83,81,79,74], [48,48,45,45,53,53,55,55], .14),
 'castle': ([48,49,55,54,48,51,57,56,46,47,53,52,43,46,49,47], [36,36,36,36,34,34,31,31], .13),
 'star': ([72,79,76,81,74,81,77,83,76,83,79,84,77,84,81,86], [48,48,50,50,52,52,53,53], .10),
}

def sine_song(seed,root,scale,beat):
    # Two sines of different speed wander over a scale; the bass follows slower.
    step=lambda v:root+scale[int(v)%len(scale)]+12*(int(v)//len(scale))
    lead=[step(5+3*S1(i*.9+seed)+2.4*S1(i*TAU/16*3+seed*2)) for i in range(16)]
    bass=[step(2+2*S1(i*TAU/8+seed))-24 for i in range(8)]
    return lead,bass,beat
MINOR,MAJOR,EAST=(0,3,5,7,10),(0,2,4,7,9),(0,1,4,5,7,8)
SCORE.update({'ghost':sine_song(1.,60,EAST,.22),'airship':sine_song(2.2,60,MINOR,.13),'desert':sine_song(3.1,62,EAST,.16),
 'snow':sine_song(4.4,69,MAJOR,.17),'forest':sine_song(5.2,64,MAJOR,.18),'synth':sine_song(6.1,60,MINOR,.12),
 'moon':sine_song(7.7,67,MINOR,.26),'candy':sine_song(8.3,72,MAJOR,.12),'maker':sine_song(9.4,67,MAJOR,.2)})

def build_music(name, fast=False):
    if not pg.mixer.get_init():
        return None
    rate = pg.mixer.get_init()[0]
    lead, bass, beat = SCORE[name]
    beat *= .76 if fast else 1
    n = int(rate * beat)
    samples = array.array('h')
    for j, note in enumerate(lead):
        f = 440 * 2 ** ((note - 69) / 12)
        b = 440 * 2 ** ((bass[j // 2] - 69) / 12)
        fk=f*WAVE_N/rate;bk=b*WAVE_N/rate;hit=rate*.035
        for i in range(n):
            env = min(1, i / 90, (n - i) / 180)
            pulse = PULSE[int(i*fk)%WAVE_N]
            tri = TRIANGLE[int(i*bk)%WAVE_N]
            drum = NOISE[i%WAVE_N] * (1 - i / hit) if j % 2 == 0 and i < hit else 0
            samples.append(int(env * (1100 * pulse + 900 * tri + 350 * drum)))
    return pg.mixer.Sound(buffer=samples)

music_cache = RESOURCES.get('music',dict)
music_key = None
music_enabled = True
music_channel = pg.mixer.Channel(0) if pg.mixer.get_init() else None
if music_channel:
    pg.mixer.set_reserved(1)

def music(name, fast=False):
    global music_key
    key = (name, fast) if music_enabled and name else None
    if key == music_key:
        return
    music_key = key
    if not music_channel:
        return
    music_channel.stop()
    if key:
        if key not in music_cache:
            music_cache[key] = build_music(*key)
        music_channel.play(music_cache[key], loops=-1)

def rect(c, r):
    pg.draw.rect(s, c, r)

def txt(t, x, y):
    s.blit(font.render(str(t), False, (255, 255, 255)), (x, y))

# HUD: lettering, digits and badges are all sampled sine curves.
HUD_FONT=SineFont(None,13);HUD_BIG=SineFont(None,22)
MINI_STAR=paint(8,8,[blob((255,214,58),4,4.2,2.6,2.6,(5,.36,TAU/4))])
def outlined(target,value,x,y,color=(255,255,255),face=None):
    face=face or HUD_FONT;value=str(value)
    for dx,dy in ((-1,0),(1,0),(0,-1),(0,1)):target.blit(face.render(value,False,(0,0,0)),(x+dx,y+dy))
    target.blit(face.render(value,False,color),(x,y))
def draw_beta_hud(target,p):
    # NES-style top-left score and world/time counters.
    for value,x,y in [('LUIGI' if p.luigi else 'MARIO',12,9),(f'{p.score:06d}'[-6:],12,18),
                      (f'X{p.coins:02d}',88,18),('WORLD',144,9),(f'{p.world}-{p.stage}',150,18),
                      ('TIME',210,9),(f'{max(0,p.time):03d}',214,18)]:
        outlined(target,value,x,y)
    target.blit(mini_coin,(77,17))
HUD_ART={'COIN':mini_coin,'STAR':MINI_STAR}

HUD_STYLE='beta'
MAKER_FONT=SineFont(None,13)
def maker_panel(target,x,y,w,h):
    panel=pg.Surface((w,h),pg.SRCALPHA)
    pg.draw.rect(panel,(15,22,38,200),(0,0,w,h),border_radius=5)
    pg.draw.rect(panel,(255,220,98,225),(0,0,w,h),1,border_radius=5)
    target.blit(panel,(x,y))
def maker_text(target,value,x,y,color=(255,255,243)):
    target.blit(MAKER_FONT.render(str(value),True,color),(x,y+3))
def draw_maker_hud(target,p):
    # Compact unobtrusive maker-style counters and clock with no asset files.
    maker_panel(target,4,4,69,18)
    head=luigi if p.luigi else mario
    target.blit(pg.transform.scale(head,(14,14)),(6,6))
    maker_text(target,'x'+str(max(0,p.lives)),21,7)
    target.blit(HUD_ART['COIN'],(37,9))
    maker_text(target,f'x{p.coins:02d}',46,7,(255,232,110))
    maker_panel(target,79,4,98,18)
    maker_text(target,f'{p.world}-{p.stage}',84,7,(255,225,100))
    maker_text(target,f'{p.score:06d}'[-6:],112,7)
    maker_panel(target,183,4,69,18)
    pg.draw.circle(target,(250,237,177),(194,13),6,2)
    pg.draw.line(target,(250,237,177),(194,13),(194,9),1)
    pg.draw.line(target,(250,237,177),(194,13),(198,13),1)
    maker_text(target,f'{max(0,p.time):03d}',206,7,(255,237,112) if p.time>=100 else (255,112,91))
    if p.power or p.star:
        maker_panel(target,4,25,64,16)
        if p.star:
            target.blit(HUD_ART['STAR'],(8,28));maker_text(target,str(math.ceil(p.star/60)),19,27)
        if p.power:maker_text(target,'FIRE' if p.power==2 else 'SUPER',29 if p.star else 9,27)
def draw_game_hud(target,p):
    if HUD_STYLE=='beta':draw_beta_hud(target,p)
    else:draw_maker_hud(target,p)


WORLD_THEMES=(
 ('overworld','underground','sky','castle'),
 ('overworld','water','sky','castle'),
 ('overworld','overworld','sky','castle'),
 ('overworld','underground','sky','castle'),
 ('overworld','overworld','sky','castle'),
 ('overworld','overworld','sky','castle'),
 ('overworld','water','sky','castle'),
 ('overworld','overworld','underground','castle'))
WORLD_PATTERNS=(
 (((69,2),(86,3),(153,2)),(16,40,78,96,112,130,168),(28,57,163)),
 (((36,2),(90,3),(145,3)),(14,48,68,103,125,160),(25,78,174)),
 (((42,3),(83,2),(138,3)),(18,53,72,98,119,155),(32,110,172)),
 (((55,3),(105,3),(151,2)),(12,33,68,88,126,164),(24,80,140)),
 (((39,3),(78,3),(132,3)),(17,50,64,96,115,157),(29,88,171)),
 (((46,3),(98,3),(148,3)),(13,32,62,81,120,165),(25,72,137)),
 (((38,3),(85,3),(143,3)),(15,52,69,104,122,162),(27,77,174)),
 (((49,3),(91,3),(155,3)),(19,34,65,110,128,170),(27,78,142)))

class Game:
    night = False
    art_style = 'SUPER'
    def __init__(self):
        self.score = 0
        self.coins = 0
        self.lives = 3
        self.hud_stars = self.hud_powerups = self.hud_deaths = 0
        self.world = 1
        self.stage = 1
        self.coop = False
        self.luigi = False
        self.partner = None
        self.reset()

    def reset(self):
        self.tiles = {}
        self.enemies = []
        self.items = []
        self.shots = []
        self.hazards = []
        self.x, self.y = 40.0, 192.0
        self.vx = self.vy = 0.0
        self.power = self.pending = 0
        self.face = 1
        self.ground = False
        self.jump_chain = 0
        self.last_land = -100
        self.cam = 0.0
        self.time = START_TIME
        self.frame = 0
        self.inv = 0
        self.star = 0
        self.delay = 0
        self.state = 'play'
        self.goal = 198 * T
        self.level_w = LEVEL_W
        self.boss_hp = 5
        self.active_cams = [0.0]
        self.world_tick = True
        self.pipe_down = False

        self.theme = WORLD_THEMES[self.world-1][self.stage-1]
        # Authored SMB1-inspired course patterns, not original ROM maps.
        pits, groups, pipes = WORLD_PATTERNS[self.world-1]
        shift = (self.stage-1)*3
        for x in range(LEVEL_W):
            if self.theme in ('castle','water') or not any(start+shift <= x < start+shift+width for start,width in pits):
                for y in (13,14): self.tiles[x,y]='ground'
        for i,start in enumerate(groups):
            x=start+shift
            y=10 if i%3 else 9
            for j in range(3+(i+self.stage)%3):
                self.tiles[x+j,y]='M' if j==1 and i%3==0 else '?' if j==2 else 'brick'
            if self.theme=='water':
                self.enemies.append([x*16.,float(y*16-20),-.8,0.,True,'fish'])
            else:
                self.enemies.append([(x+6)*16.,208.,-ENEMY_SPEED,0.,True,'koopa' if (i+self.world)%3==0 else 'goomba'])
        if self.theme not in ('water','castle','sky'):
            for x in pipes:
                for j in range(2): self.tiles[x+j,12]='pipeL' if j==0 else 'pipeR'
        if self.theme=='sky':
            for x in range(30,175,24):
                for j in range(5): self.tiles[x+j,10]='step'
        if self.theme=='castle':
            self.hazards.extend((x*16,195) for x in range(25,180,max(15,32-self.world)))
            self.enemies.append([190*16.,208.,-.4,0.,True,'bowser'])
        elif self.theme!='water':
            for i in range(8):
                for j in range(i+1): self.tiles[181+i,12-j]='step'
        # An enemy may not start inside a block: use the nearest open column.
        for e in self.enemies:
            home=e[0]
            for n in (0,-1,1,-2,2,-3,3,-4,4):
                e[0]=home+n*16.
                if self.clear_at(self.ebox(e)):break

    def restart(self):
        self.score = 0
        self.coins = 0
        self.lives = 3
        self.hud_stars = self.hud_powerups = self.hud_deaths = 0
        self.world = 1
        self.stage = 1
        self.reset()

    def advance(self):
        if self.stage == 4:
            if self.world == 8:
                self.restart()
                return
            self.world += 1
            self.stage = 1
        else:
            self.stage += 1
        power = self.power
        self.lives = max(1, self.lives)
        self.reset()
        self.power = power
        if power:
            self.y -= 15

    def respawn(self):
        p = self.partner if self.coop else None
        if p and p.state not in ('play', 'win'):
            p = None
        self.state = 'play'
        if self.time <= 1:
            self.time = START_TIME
        self.x = (p.x - 24) if p else 40.0
        self.y = (p.y - 40) if p else 192.0
        self.vx = self.vy = 0.0
        self.power = self.pending = 0
        self.inv = INV_FRAMES
        self.ground = False
        if p:
            self.cam = p.cam
            # Never drop in over a pit or inside a block.
            while self.x > 40.0:
                b = self.box()
                cols = (b.left // T, (b.right - 1) // T)
                if (all((c, 13) in self.tiles for c in cols)
                        and not any(b.colliderect(q) for _, _, q in self.solids(b))):
                    break
                self.x -= 4
            else:
                self.x, self.y = 40.0, 192.0

    def box(self):
        return pg.Rect(round(self.x), round(self.y), 12, 30 if self.power else 15)

    def solids(self, r):
        return [(x, y, pg.Rect(x * T, y * T, T, T))
                for x in range(r.left // T, r.right // T + 1)
                for y in range(r.top // T, r.bottom // T + 1) if (x, y) in self.tiles]

    def ebox(self, e):
        return pg.Rect(e[0], e[1] - 13, 16, 13)

    def stompable(self, e):
        return e[5] != 'bowser'

    def goal_open(self):
        return True

    def tile_name(self, x, y):
        return tile_face(self.tiles, x, y)

    def clear_at(self, r):
        return not any(r.colliderect(b) for _, _, b in self.solids(r))

    def grow(self, power):
        # Growing needs 15 free pixels overhead; under a low ceiling the
        # power waits until there is room instead of pushing through the roof.
        if self.power or self.clear_at(pg.Rect(round(self.x), round(self.y) - 15, 12, 30)):
            if not self.power:
                self.y -= 15
            self.power = max(self.power, power)
            self.pending = 0
        else:
            self.pending = max(self.pending, power)

    def coin(self):
        self.coins += 1
        self.score += 200
        sound('coin')
        if self.coins >= 100:
            self.coins -= 100
            self.lives += 1

    def bump(self, x, y):
        k = self.tiles.get((x, y))
        if k == '?':
            self.coin()
            self.tiles[x, y] = 'used'
        elif k == 'M':
            self.items.append([x * 16.0, y * 16.0 - 16, 1.0, 0.0,
                               'flower' if self.power else 'mushroom'])
            self.tiles[x, y] = 'used'
        elif k in ('star', 'life'):
            self.items.append([x * 16.0, y * 16.0 - 16, 1.0, 0.0, k])
            self.tiles[x, y] = 'used'
        elif k == 'brick' and self.power:
            del self.tiles[x, y]
            self.score += 50

    def die(self):
        self.hud_deaths += 1
        self.lives -= 1
        sound('die')
        self.state = 'dead'
        self.delay = 90
        self.vx = self.vy = 0.0

    def pipe_mouths(self):
        return sorted((x,y) for (x,y),k in self.tiles.items()
                      if k=='pipeL' and self.tiles.get((x+1,y))=='pipeR'
                      and (x,y-1) not in self.tiles and (x+1,y-1) not in self.tiles)

    def try_pipe_warp(self):
        # Forward-only paired mouths keep the side-scrolling camera consistent.
        if not self.ground or self.theme=='water':return False
        r=self.box(); mouths=self.pipe_mouths()
        for x,y in mouths:
            if abs(r.centerx-(x+1)*T)>6 or abs(r.bottom-y*T)>1:continue
            for dx,dy in mouths:
                if dx<=x+1:continue
                dest=pg.Rect((dx+1)*T-r.width//2,dy*T-r.height,r.width,r.height)
                if any(dest.colliderect(b) for _,_,b in self.solids(dest)):continue
                self.x,self.y=float(dest.x),float(dest.y)
                self.vx=self.vy=0.0
                self.cam=max(0.,min(self.level_w*T-W,self.x-110))
                self.inv=max(self.inv,30)
                sound('grow')
                return True
        return False

    def update(self, keys, jump, fire):
        if self.state != 'play':
            if self.state == 'dead':
                self.delay -= 1
                if self.delay <= 0:
                    if self.coop:
                        if self.lives <= 0:
                            self.state = 'out'
                        else:
                            self.respawn()
                    elif self.lives <= 0:
                        self.restart()
                    else:
                        self.reset()
            return

        self.frame += 1
        self.star = max(0, self.star - 1)
        self.inv = max(0, self.inv - 1)
        if self.frame % TIME_TICK == 0:
            self.time -= 1
        if self.time <= 0:
            self.die()
            return

        if self.pending:self.grow(self.pending)
        down=bool(keys[pg.K_DOWN])
        pressed=down and not self.pipe_down
        self.pipe_down=down
        if pressed and self.try_pipe_warp():return

        d = int(keys[pg.K_RIGHT]) - int(keys[pg.K_LEFT])
        run = keys[pg.K_x] or keys[pg.K_LSHIFT]
        limit = RUN_MAX if run else WALK_MAX
        if d:
            self.face = d
            if self.vx * d < 0:
                self.vx += d * SKID_DECEL
            else:
                self.vx += d * (RUN_ACCEL if run else WALK_ACCEL)
            self.vx = max(-limit, min(limit, self.vx))
        else:
            self.vx *= 0.86 if self.ground else 0.98
            if abs(self.vx) < 0.05:
                self.vx = 0.0

        if jump:
            if self.ground:
                self.jump_chain = (self.jump_chain % 3 + 1) if self.frame - self.last_land < 20 and abs(self.vx) > 1.2 else 1
                self.vy = JUMP_V - (self.jump_chain - 1) * 0.65
                self.ground = False
                sound('jump')
            elif self.theme == 'water':
                self.vy = SWIM_V
                sound('jump')
        if not (keys[pg.K_z] or keys[pg.K_SPACE] or keys[pg.K_UP]) and self.vy < JUMP_CUT:
            self.vy = JUMP_CUT
        if self.theme == 'water' and self.vy < SWIM_V - 0.4:
            self.vy = SWIM_V - 0.4

        if fire and self.power == 2 and len(self.shots) < 2:
            self.shots.append([self.x + (12 if self.face > 0 else -5), self.y + 12, self.face * 4.0, 0.0])
            sound('fire')

        if not self.ground and keys[pg.K_DOWN] and self.theme != "water":
            self.vy = MAX_FALL
        was_ground = self.ground
        self.x += self.vx
        r = self.box()
        for x, y, b in self.solids(r):
            if r.colliderect(b):
                if self.vx > 0:
                    self.x = b.left - r.width
                elif self.vx < 0:
                    self.x = b.right
                self.vx = 0.0
                r = self.box()

        self.x = max(0 if self.coop else self.cam, self.x)
        self.x = min(self.level_w * T - 12, self.x)
        self.vy = min(MAX_FALL, self.vy + (GRAVITY_WATER if self.theme == 'water' else GRAVITY))
        self.y += self.vy
        r = self.box()
        self.ground = False
        for x, y, b in self.solids(r):
            if r.colliderect(b):
                if self.vy > 0:
                    self.y = b.top - r.height
                    self.ground = True
                elif self.vy < 0:
                    self.y = b.bottom
                    self.bump(x, y)
                self.vy = 0.0
                r = self.box()
        if not self.ground and self.vy >= 0:
            # Sub-pixel gravity rounds away for a frame; feet are still touching.
            feet = r.move(0, 1)
            if any(feet.colliderect(b) for _, _, b in self.solids(feet)):
                self.y = float(r.y)
                self.vy = 0.0
                self.ground = True
        if self.ground and not was_ground:
            self.last_land = self.frame
        if self.theme == 'water' and self.y < 0:
            self.y = 0.0
            self.vy = max(0.0, self.vy)
        if self.y > H + 20:
            self.die()
            return

        self.cam = max(0 if self.coop else self.cam,
                       min(self.level_w * T - W, self.x - 110))
        if not self.coop:
            self.active_cams = [self.cam]
        cams = self.active_cams

        for e in self.enemies:
            if not e[4] or not any(c - 32 < e[0] < c + W + 32 for c in cams):
                continue
            if self.world_tick:
                e[0] += e[2]
                er = self.ebox(e)
                if any(er.colliderect(b) for _, _, b in self.solids(er)):
                    e[0] -= e[2]
                    e[2] *= -1
                e[3] = 0 if e[5] == 'fish' else min(6, e[3] + 0.25)
                e[1] += e[3]
                er = self.ebox(e)
                for _, _, b in self.solids(er):
                    if er.colliderect(b) and e[3] > 0:
                        e[1] = b.top
                        e[3] = 0
                if e[1] > H + 24:
                    e[4] = False
            else:
                er = self.ebox(e)

            if e[5] == 'shell' and e[2] != 0:
                for o in self.enemies:
                    if o is e or not o[4] or o[5] == 'bowser':
                        continue
                    if er.colliderect(self.ebox(o)):
                        o[4] = False
                        self.score += 100
                        sound('stomp')

            if not e[4]:
                continue
            if self.box().colliderect(er):
                if self.star:
                    e[4] = False
                    self.score += 100
                    sound('stomp')
                elif e[5] == 'koopa' and self.vy > 0 and self.box().bottom < er.top + 10:
                    e[5] = 'shell'
                    e[2] = 0.0
                    self.y = float(er.top - self.box().height)
                    self.vy = STOMP_BOUNCE
                    self.score += 100
                    sound('stomp')
                elif e[5] == 'shell' and e[2] == 0:
                    if self.vy > 0 and self.box().bottom < er.top + 10:
                        self.y = float(er.top - self.box().height)
                        self.vy = STOMP_BOUNCE
                    else:
                        e[2] = SHELL_SPEED if er.centerx >= self.box().centerx else -SHELL_SPEED
                    sound('stomp')
                elif e[5] == 'shell' and e[2] != 0 and self.vy > 0 and self.box().bottom < er.top + 10:
                    # A stomp stops a sliding shell; keep it alive for later kicks.
                    e[2] = 0.0
                    self.y = float(er.top - self.box().height)
                    self.vy = STOMP_BOUNCE
                    self.score += 100
                    sound('stomp')
                elif self.stompable(e) and self.vy > 0 and self.box().bottom < er.top + 10:
                    e[4] = False
                    self.vy = STOMP_BOUNCE
                    self.score += 100
                    sound('stomp')
                elif e[5] == 'shell' and (er.centerx - self.box().centerx) * e[2] >= 0:
                    pass  # sliding away from the player who kicked it
                elif not self.inv:
                    if self.power:
                        self.power = 0
                        self.y += 15
                        self.inv = INV_FRAMES
                    else:
                        self.die()
                        return

        for i in self.items[:]:
            if i[4] in ('mushroom', 'star') and self.world_tick:
                i[0] += i[2]
                ir = pg.Rect(i[0], i[1], 16, 16)
                if any(ir.colliderect(b) for _, _, b in self.solids(ir)):
                    i[0] -= i[2]
                    i[2] *= -1
                i[3] = min(6, i[3] + 0.25)
                i[1] += i[3]
                ir = pg.Rect(i[0], i[1], 16, 16)
                for _, _, b in self.solids(ir):
                    if ir.colliderect(b) and i[3] > 0:
                        i[1] = b.top - 16
                        i[3] = -3.0 if i[4] == 'star' else 0.0
            if self.box().colliderect(pg.Rect(i[0], i[1], 16, 16)):
                if i[4] == 'star':
                    self.hud_stars += 1
                    self.star = 600
                elif i[4] == 'life':
                    self.lives += 1
                else:
                    self.hud_powerups += 1
                    self.grow(2 if i[4] == 'flower' else 1)
                    self.score += 1000
                self.items.remove(i)
                sound('grow')
                continue
            if i[1] > H + 24:
                self.items.remove(i)

        for b in self.shots[:]:
            b[0] += b[2]
            br = pg.Rect(b[0], b[1], 5, 5)
            if any(br.colliderect(q) for _, _, q in self.solids(br)):
                self.shots.remove(b)
                continue
            b[3] += 0.25
            b[1] += b[3]
            br = pg.Rect(b[0], b[1], 5, 5)
            if any(br.colliderect(q) for _, _, q in self.solids(br)):
                b[1] -= b[3]
                b[3] = -3.0
            hit = False
            for e in self.enemies:
                if e[4] and br.colliderect(self.ebox(e)):
                    if e[5] == 'bowser':
                        self.boss_hp -= 1
                        e[4] = self.boss_hp > 0
                    else:
                        e[4] = False
                    self.score += 100
                    hit = True
                    break
            if hit or not any(c - 16 < b[0] < c + W + 16 for c in cams) or b[1] > H:
                self.shots.remove(b)

        for hx, hy in self.hazards:
            for j in range(1, 5):
                ang = self.frame * 0.035
                px = hx + C1(ang) * j * 8
                py = hy + S1(ang) * j * 8
                if not self.star and not self.inv and self.box().colliderect(pg.Rect(px - 4, py - 4, 8, 8)):
                    if self.power:
                        self.power = 0
                        self.y += 15
                        self.inv = INV_FRAMES
                    else:
                        self.die()
                        return

        if self.x >= self.goal and self.goal_open():
            self.state = 'win'
            self.score += self.time * 50
            sound('win')

    def draw(self, camera=None):
        set_look(self.art_style,self.night)
        c=int(self.cam) if camera is None else camera.pixel_origin()
        sky=backdrop(self.theme);far=(c//4)%W
        s.blit(sky,(-far,0))
        if far:s.blit(sky,(W-far,0))
        if self.theme in ('overworld','sky','snow','candy','airship'):
            for x in range(-96,W+96,144):s.blit(styled(CLOUD_PUFF),((x-c//2)%(W+144)-72,54+int(4*S1(self.frame*.02+x))))
        bush=scenery(self.theme)
        for x in range(-144,W+144,144):
            if self.theme not in ('water','sky','airship'):s.blit(bush,(x-c%144,192))
        phase=self.frame//8
        for x in range(max(0,c//T),min(self.level_w,(c+W)//T+2)):
            for y in range(15):
                k=self.tile_name(x,y)
                if k:s.blit(tile_art(k,self.theme,phase),(x*T-c,y*T))

        draw_goal(s,self.goal-c,self.frame,self.theme)
        for e in self.enemies:
            if not e[4] or not -40<e[0]-c<W+40:
                continue
            mods=e[6] if len(e)>6 else ''
            im=enemy_art(e[5],self.frame if e[2] or e[5]!='shell' else 0,e[2]>0,self.theme,'B' in mods)
            r=self.ebox(e)
            a=r.centerx-im.get_width()//2-c
            b=r.bottom-im.get_height()
            if 'W' in mods:s.blit(styled(WINGS[(self.frame//6)%2]),(a+im.get_width()//2,b-6))
            s.blit(im,(a,b))

        for hx, hy in self.hazards:
            for j in range(1, 5):
                ang = self.frame * 0.035
                px = hx + C1(ang) * j * 8
                py = hy + S1(ang) * j * 8
                s.blit(EMBER,(int(px)-c-4,int(py)-4))

        for x, y, _, __, k in self.items:
            s.blit(styled(FLASH_OBJECTS.get(k,FLASH_OBJECTS['life'])),(int(x)-c,int(y)))

        for x, y, _, __ in self.shots:
            s.blit(EMBER,(int(x)-c-2,int(y)-2))

        for q in (self.partner,self):
            if q is None or (q is self.partner and q.state in ('dead','out')):continue
            if q.inv and q.inv//4%2:continue
            im=styled(player_art(q));at=(int(q.x)-c-2,int(q.y))
            if q.star:
                # Star power: a rainbow of three sines a third of a turn apart.
                im=im.copy();im.fill([int(70+70*S1(q.frame*.3+i*TAU/3)) for i in range(3)]+[0],special_flags=pg.BLEND_RGBA_ADD)
            s.blit(im,at)

        draw_game_hud(s,self)
        if self.state == 'win':
            txt('GAME CLEAR!  ENTER TO RESTART' if (self.world, self.stage) == (8, 4)
                else 'COURSE CLEAR!  ENTER TO CONTINUE', 30, 105)
        elif self.state == 'dead':
            txt(f'LIVES x {self.lives}', 100, 105)
        elif self.state == 'out':
            txt('OUT - PARTNER CAN CONTINUE', 35, 105)

menu_index = 0
menu_options = ("START GAME", "MARIO & LUIGI", "YOU VS. BOO", "3D WORLD", "COURSE MAKER", "WORLD SELECT", "HOW TO PLAY", "EXIT")
menu_page = "home"
selected_world = 1
selected_stage = 1


# The logo is drawn, not stored: thick sine strokes riding a longer sine.
def koopa_logo():
    im=pg.Surface((218,98),pg.SRCALPHA)
    def word(text,x0,y0,cell,width,ramp,bounce):
        curves=[[(x0+i*cell*6.4+x*cell,y0+y*cell+bounce*S1(TAU*i/len(text)+.6)) for x,y in glyph_curve(ch,60)] for i,ch in enumerate(text)]
        for grow,drop,color in ((width/2+3,4,(20,12,40,255)),(width/2+3,0,(20,12,40,255)),(width/2+1.4,0,(255,250,232,255))):
            for q in curves:
                for x,y in q:pg.draw.circle(im,color,(x,y+drop),grow)
        for q in curves:
            for x,y in q:pg.draw.circle(im,mix(*ramp,ease((y-y0+bounce)/(6*cell+2*bounce))),(x,y),width/2)
            for x,y in q:
                if S1(x*.12+y*.08)>.93:im.set_at((int(x),int(y-width/4)),(255,255,255,255))
    for i in range(3):
        for x in range(8,210):
            y=76+9*S1(TAU*x/101+i*.55)
            pg.draw.circle(im,((44,120,226),(94,196,240),(255,170,60))[i]+(255,),(x,y+i*3),2)
    word('KOOPA',26,14,5.6,6,((255,214,70),(240,84,40)),4)
    word('ENGINE',58,68,2.9,3.4,((190,240,255),(58,132,236)),2)
    return im
MENU_LOGO=koopa_logo()

# Stage curtains, generated once in RAM.
def make_curtain(width, height):
    im = pg.Surface((width, height), pg.SRCALPHA)
    for x in range(width):
        fold = (1 + C1(x * math.tau / 13)) / 2
        color = (int(95 + 130 * fold), int(9 + 37 * fold), int(18 + 29 * fold))
        pg.draw.line(im, color, (x, 0), (x, height - 1))
    pg.draw.rect(im, (82, 13, 20), (0, 0, width, height), 2)
    return im

CURTAIN = make_curtain(W // 2, H)
CURTAIN_RIGHT = pg.transform.flip(CURTAIN, True, False)

def draw_stage_curtains(target, elapsed):
    # Open from the center with a cosine ease, leaving side drapes.
    u = max(0.0, min(1.0, (elapsed - 250) / 950))
    opened = math.floor((W // 2 - 9) * (1 - C1(math.pi * u)) / 2)
    target.blit(CURTAIN, (-opened, 0))
    target.blit(CURTAIN_RIGHT, (W // 2 + opened, 0))
    for x in range(0, W, 16):
        pg.draw.ellipse(target, (104, 15, 24), (x-2, -9, 20, 23))
        pg.draw.ellipse(target, (191, 30, 38), (x, -10, 16, 21))
        pg.draw.arc(target, (245, 180, 65), (x, -10, 16, 21), math.pi, math.tau, 1)
    for x in (0, W-9):
        pg.draw.rect(target, (219, 155, 48), (x, 112, 9, 3))


MENU_FONTS={}
def draw_menu():
    set_look()
    s.blit(backdrop('synth'),(0,0))
    def center(label, y, size=16, color=(255, 245, 210)):
        face=MENU_FONTS.setdefault(size>=20,SineFont(None,size))
        im = face.render(label, False, color)
        s.blit(im, ((W - im.get_width()) // 2, y))
    tick=pg.time.get_ticks()
    s.blit(MENU_LOGO, ((W - MENU_LOGO.get_width())//2, 8+int(2.5*S1(tick*.002))))
    if menu_page == "home":
        for i, label in enumerate(menu_options):
            y = 109 + i * 12
            on=i==menu_index
            rect((255, 205, 65) if on else (77, 166, 255), (45, y, 166, 11))
            rect((58, 26, 8) if on else (4, 8, 20), (46, y + 1, 164, 9))
            center(label, y + 2, 14, (255,226,120) if on else (77,166,255))
            if on:
                s.blit(player_pose(tick), (28+int(1.5*S1(tick*.008)), y-3))
    elif menu_page == "world":
        rect((4,8,20),(28,109,200,94))
        center("WORLD SELECT", 115, 22)
        center(f"< WORLD {selected_world}-{selected_stage} >", 145, 22)
        center("LEFT / RIGHT: WORLD", 172, 13)
        center("UP / DOWN: STAGE", 186, 13)
    else:
        rect((4,8,20),(28,109,200,96))
        center("HOW TO PLAY", 113, 22)
        for i,t in enumerate(("ARROWS: MOVE  X: RUN / FIRE","Z / SPACE: JUMP","DOWN ON A PIPE: WARP","P2: WASD, F JUMP, G FIRE","3D: Q / E TURN THE CAMERA","ESC: HOME  M: MUSIC  F2: HUD")):
            center(t,133+i*11,13)
    rect((4,8,20),(28,207,200,24))
    center("ALL ART + SOUND = SIN(X)", 210, 12, (255,226,120))
    center(CREDIT, 222, 12)
def player_pose(tick):return NES_FRAMES[0,False][0][(tick//140)%3]

class MappedKeys:
    MAP = {pg.K_RIGHT: pg.K_d, pg.K_LEFT: pg.K_a, pg.K_x: pg.K_g,
           pg.K_z: pg.K_f, pg.K_SPACE: pg.K_w, pg.K_UP: pg.K_w,
           pg.K_LSHIFT: pg.K_LSHIFT, pg.K_DOWN: pg.K_s}
    def __init__(self, keys):
        self.keys = keys
    def __getitem__(self, k):
        if k in self.MAP:
            return self.keys[self.MAP[k]]
        return False

def link_players(a, b):
    a.coop = b.coop = True
    a.luigi = False
    b.luigi = True
    a.partner = b
    b.partner = a
    b.x = a.x + 18
    b.cam = a.cam

def coop_step(a, b, keys, jump, fire, j2, f2):
    # Re-link every frame: reset() rebinds these containers.
    for name in ('tiles', 'enemies', 'items', 'hazards'):
        setattr(b, name, getattr(a, name))
    a.active_cams = b.active_cams = [a.cam, b.cam]
    a.world_tick = a.state == 'play'
    b.world_tick = not a.world_tick
    a.update(keys, jump, fire)
    b.boss_hp = a.boss_hp
    b.update(MappedKeys(keys), j2, f2)
    a.boss_hp = b.boss_hp
    if a.state == 'play' and b.state == 'play':
        b.time = a.time
    elif b.state == 'play':
        a.time = b.time

def race_setup(level):
    a = Game()
    a.tiles.clear()
    a.enemies.clear()
    a.goal = 110 * 16
    a.level_w = 124
    for x in range(124):
        if x not in (32, 33, 65, 66, 92, 93):
            for y in (13, 14):
                a.tiles[x, y] = 'ground'
    for x in range(16, 108, 11):
        for j in range(1 + level % 2):
            a.tiles[x, 12 - j] = 'step'
    return a

# ===== Thunder-inspired 2D framework =====
class Component:
    def __init__(self):
        self.actor=None
        self.enabled=True
    def start(self):pass
    def fixed_update(self):pass

class Transform(Component):
    def __init__(self,x=0.,y=0.):
        super().__init__()
        self.x,self.y=float(x),float(y)
        self.rotation=0.
        self.sx=self.sy=1.
    def point(self,x,y):
        c=C1(self.rotation);sn=S1(self.rotation)
        return self.x+x*self.sx*c-y*self.sy*sn,self.y+x*self.sx*sn+y*self.sy*c

class Actor:
    def __init__(self,name):
        self.name=name
        self.enabled=True
        self.components=[]
        self.transform=self.add_component(Transform())
    def add_component(self,component):
        if component.actor is not None:raise ValueError('Component already attached')
        component.actor=self
        self.components.append(component)
        component.start()
        return component
    def component(self,kind):
        return next((c for c in self.components if isinstance(c,kind)),None)
    def fixed_update(self):
        if self.enabled:
            for c in self.components:
                if c.enabled:c.fixed_update()

class Camera(Component):
    """Native pixel-space orthographic camera."""
    def __init__(self,width=W,height=H):
        super().__init__()
        self.width,self.height=width,height
    def pixel_origin(self):return math.floor(self.actor.transform.x)
    def world_to_screen(self,x,y):
        return x-self.actor.transform.x,y-self.actor.transform.y
    @staticmethod
    def viewport(window_w,window_h,source_w,source_h):
        scale=min(window_w/source_w,window_h/source_h)
        w=max(1,math.floor(source_w*scale));h=max(1,math.floor(source_h*scale))
        return ((window_w-w)//2,(window_h-h)//2,w,h)

class NativeBehaviour(Component):
    """Binds an existing Koopa Engine world to a scene actor."""
    def __init__(self,game):
        super().__init__();self.game=game
    def fixed_update(self):
        self.actor.transform.x=self.game.x
        self.actor.transform.y=self.game.y
        self.actor.enabled=self.game.state!='out'

class SpriteRender(Component):
    def __init__(self,game,camera):
        super().__init__();self.game=game;self.camera=camera
    def draw(self,target):
        global s
        saved=s;s=target
        try:
            self.camera.actor.transform.x=self.game.cam
            self.game.draw(self.camera)
        finally:s=saved

class Scene:
    def __init__(self,name):
        self.name=name;self.actors=[]
    def compose_actor(self,name,*components):
        actor=Actor(name)
        for c in components:actor.add_component(c)
        self.actors.append(actor)
        return actor
    def fixed_update(self):
        for actor in self.actors:actor.fixed_update()

class TitleScene(Scene):
    def __init__(self):
        super().__init__('Title')
        self.curtain_start = pg.time.get_ticks()
    def draw(self,target):
        global s
        old=s;s=target
        try:
            draw_menu()
            draw_stage_curtains(target, pg.time.get_ticks() - self.curtain_start)
        finally:s=old
    def soundtrack(self):return 'menu',False

class PlayScene(Scene):
    def __init__(self,mode='solo',world=1,stage=1,race_level=0):
        super().__init__('Course')
        self.mode=mode
        self.race_level=race_level
        self.boo=40.
        self.race_frames=0
        self.result=''
        self.g=None;self.g2=None
        self.reset(world,stage)
    def bind_actors(self):
        self.actors.clear();self.renderers=[]
        games=[self.g] if self.g2 is None else [self.g,self.g2]
        for i,game in enumerate(games):
            camera=self.compose_actor('Camera%d'%i,Camera()).component(Camera)
            actor=self.compose_actor('Mario' if i==0 else 'Luigi',NativeBehaviour(game),SpriteRender(game,camera))
            self.renderers.append(actor.component(SpriteRender))
        if self.mode=='boo':
            self.ghost=self.compose_actor('Boo')
            self.ghost.transform.x=self.boo;self.ghost.transform.y=155
    def reset(self,world=1,stage=1):
        self.g=race_setup(self.race_level) if self.mode=='boo' else Game()
        if self.mode!='boo':
            self.g.world=world;self.g.stage=stage;self.g.reset()
        self.g2=Game() if self.mode=='multi' else None
        if self.g2 is not None:
            self.g2.world=world;self.g2.stage=stage;self.g2.reset()
            link_players(self.g,self.g2)
        self.boo=40.;self.race_frames=0;self.result=''
        self.bind_actors()
    def step(self,keys,actions):
        jump,fire,j2,f2=actions
        if self.mode=='multi':
            coop_step(self.g,self.g2,keys,jump,fire,j2,f2)
        elif self.mode=='boo':
            if not self.result:
                self.g.update(keys,jump,fire)
                self.race_frames+=1
                self.boo+=1.65+self.race_level*.22
                self.ghost.transform.x=self.boo
                self.ghost.transform.y=155+8*S1(self.race_frames*.07)
                if self.g.state=='win':
                    self.result='MARIO WINS!'
                elif self.g.state in ('dead','out') or self.boo>=self.g.goal:
                    self.result='BOO WINS!'
        else:
            self.g.update(keys,jump,fire)
        self.fixed_update()
    def advance(self):
        if self.mode=='boo' and self.result:
            if self.result=='MARIO WINS!':self.race_level=min(3,self.race_level+1)
            self.reset()
        elif self.mode=='multi':
            if self.g.state in ('win','out') and self.g2.state in ('win','out'):
                if self.g.state==self.g2.state=='out':self.reset()
                else:
                    self.g.advance();self.g2.advance()
                    link_players(self.g,self.g2)
        elif self.g.state=='win':self.g.advance()
    def soundtrack(self):
        mg=self.g2 if self.mode=='multi' and self.g.state!='play' else self.g
        if mg.state=='play':return ('star' if mg.star else mg.theme),mg.time<100
        return None,False
    def draw_ghost(self,target):
        global s
        old=s;s=target
        try:
            bx=int(self.ghost.transform.x-self.g.cam)
            by=int(self.ghost.transform.y)
            s.blit(GHOST,(bx-12,by-12))
            txt(f'BOO {self.race_level+1}  {self.race_frames/FPS:.1f}s',65,66)
            if self.result:
                rect((0,0,0),(30,88,196,44))
                txt(self.result,98,96)
                txt('ENTER: NEXT RACE / RETRY',57,113)
        finally:s=old


# ===== Koopa Engine 3D: the same engine rules turned into a voxel world =====
# World algorithm : height(x,z) = sum of three sines, quantised to blocks.
# Course algorithm: a 2D course cell (x,y) is swept through seven depth lanes.
# Render algorithm: exposed faces -> sine rotation -> divide by depth -> far-to-near paint.
V3_W,V3_H=384,360
V3_FOCAL,V3_FAR,V3_NEAR=330.,23.,1.1
LANES=7
FACES3D=((1,1,((0,1,0),(1,1,0),(1,1,1),(0,1,1)),0.),(0,1,((1,1,0),(1,1,1),(1,0,1),(1,0,0)),-.16),
 (0,-1,((0,1,1),(0,1,0),(0,0,0),(0,0,1)),-.16),(2,1,((1,1,1),(0,1,1),(0,0,1),(1,0,1)),-.3),
 (2,-1,((0,1,0),(1,1,0),(1,0,0),(0,0,0)),-.3),(1,-1,((0,0,0),(1,0,0),(1,0,1),(0,0,1)),-.5))
KIND3D={'?':(248,178,44),'M':(248,178,44),'star':(248,178,44),'life':(248,178,44),'used':(150,116,92),'cloud':(244,248,255),
 'ice':(150,214,246),'note':(250,220,240),'spike':(206,212,228),'lava':(236,90,30),'onoff':(226,60,64),'red':(226,60,64),
 'blue':(58,116,232),'beltL':(140,146,170),'beltR':(140,146,170),'firebar':(92,86,110),'crumble':(224,170,110),'cannon':(66,72,96),'pswitch':(70,110,236)}
FOE3D={'goomba':(176,74,28),'koopa':(34,155,32),'shell':(34,155,32),'fish':(192,44,27),'hopper':(196,44,22),'urchin':(196,44,27),'bowser':(34,155,32),'stomper':(122,130,156),'saw':(206,212,228)}
class World3D:
    def __init__(self,theme):
        self.theme=theme;self.blocks={};self.coins=[];self.stars=[];self.foes=[];self.items=[]
        self.contents={};self.chunks={};self.goal=None;self.sea=False;self.spawn=(3.5,4.,3.5);self.size=(40,40);self.yaw=.6
    @classmethod
    def from_waves(cls,theme,seed):
        w=cls(theme);n=w.size[0];w.sea=True
        def height(x,z):
            rim=S1(math.pi*(x+.5)/n)*S1(math.pi*(z+.5)/n)
            h=1.7+1.8*S1(x*.33+seed)+1.6*S1(z*.29+seed*1.7)+1.3*S1((x+z)*.21+seed*2.3)
            return max(0,int(h*ease(rim*2.2)+rim*1.4))
        top={(x,z):height(x,z) for x in range(n) for z in range(n)}
        for x in range(2,7):
            for z in range(2,7):top[x,z]=2
        for (x,z),h in top.items():
            for y in range(h):w.blocks[x,y,z]='ground'
        w.spawn=(4.5,2.,4.5)
        # Peaks (local maxima, spaced apart) carry the five wave stars.
        for (x,z),h in sorted(top.items(),key=lambda q:(-q[1],hash_sine(*q[0],seed))):
            if h and len(w.stars)<5 and all((x-a)**2+(z-b)**2>70 for a,_,b in w.stars+[(4,0,4)]):w.stars.append((x+.5,h+1.1,z+.5))
        for i in range(9):
            cx,cz=4+hash_sine(i,seed,1)*(n-8),4+hash_sine(i,seed,2)*(n-8)
            for j in range(6):
                x,z=cx+1.8*C1(TAU*j/6),cz+1.8*S1(TAU*j/6);h=top.get((int(x),int(z)),0)
                w.coins.append([x,h+.6,z])
        for i in range(10):
            x,z=int(6+hash_sine(i,seed,5)*(n-8)),int(6+hash_sine(i,seed,6)*(n-8));h=top.get((x,z),0)
            if h and (x-4)**2+(z-4)**2>40:
                w.foes.append([x+.5,float(h),z+.5,hash_sine(i,seed,7)*TAU,True,('goomba','koopa','hopper','urchin')[i%4],0.,1])
        for i in range(8):
            x,z=int(3+hash_sine(i,seed,8)*(n-6)),int(3+hash_sine(i,seed,9)*(n-6));h=top.get((x,z),0)
            for j in range(3):
                if (x+j,z) in top and top[x+j,z]<h+3:w.blocks[x+j,h+3,z]='M' if j==1 and i%3==0 else '?' if j==1 else 'brick'
        w.build();return w
    @classmethod
    def from_course(cls,course):
        w=cls(course.theme);w.size=(course.width,LANES);w.yaw=TAU/4;w.sea=course.theme=='water'
        rows=lambda y:14-y
        for (x,y),k in course.tiles.items():
            if k=='coin':w.coins.append([x+.5,rows(y)+.5,LANES/2+1.6*S1(x*.7)]);continue
            if k in ('check','door','hidden'):continue
            full=k in ('ground','step','lava','spike','cloud','ice','beltL','beltR')
            for z in range(LANES) if full else (2,3) if k.startswith('pipe') else (2,3,4):w.blocks[x,rows(y),z]=k
            if (x,y) in course.contents:
                for z in (2,3,4):w.contents[x,rows(y),z]=course.contents[x,y]
        for (x,y),k in course.enemies.items():
            hp=3 if k=='bowser' else 1
            w.foes.append([x+.5,float(rows(y)),LANES/2+2*S1(x*1.3),0.,True,k,0.,hp])
        for (x,y),k in course.items.items():w.items.append([x+.5,rows(y)+.1,LANES/2,k])
        w.spawn=(course.spawn[0]+.5,float(rows(course.spawn[1])),LANES/2);w.goal=course.goal+.5
        w.build();return w
    def tint(self,k,axis,sign):
        t=THEMES[self.theme]
        if k in KIND3D:return KIND3D[k]
        if k=='ground':return t[5] if (axis,sign)==(1,1) else t[6]
        if k.startswith('pipe'):return t[7]
        if k=='brick':return mix(t[6],(214,96,60),.45)
        return mix(t[6],(200,200,205),.35)
    def build(self,only=None):
        """Keep only faces that touch air, grouped in 8x8 columns."""
        for key in ([only] if only else {(x>>3,z>>3) for x,_,z in self.blocks}):self.chunks[key]=[]
        for (x,y,z),k in self.blocks.items():
            key=(x>>3,z>>3)
            if only and key!=only:continue
            for axis,sign,corners,shade in FACES3D:
                step=[0,0,0];step[axis]=sign
                if (x+step[0],y+step[1],z+step[2]) in self.blocks or (axis==1 and sign<0 and y<1):continue
                c=self.tint(k,axis,sign);c=grade(lit(c,shade+.07*S1(x*1.7+y*2.1+z*2.9)+(.05 if (x+z)%2 else 0)))
                pts=tuple((x+a,y+b,z+q) for a,b,q in corners)
                self.chunks[key].append((axis,sign,(x,y,z)[axis]+(sign>0),pts,c,k in ('?','M','star','life') and axis!=1))
    def replace(self,cell,k):
        if k is None:self.blocks.pop(cell,None)
        else:self.blocks[cell]=k
        x,_,z=cell
        for key in {((x+a)>>3,(z+b)>>3) for a,b in ((0,0),(1,0),(-1,0),(0,1),(0,-1))}:
            if key in self.chunks or key==(x>>3,z>>3):self.build(key)
    def floor(self,x,y,z):
        x,z=math.floor(x),math.floor(z)
        for h in range(math.floor(y+.01)-1,-1,-1):
            if (x,h,z) in self.blocks:return h+1
        return 0 if self.sea else -99

class Game3D:
    """Player, foes and rules. Speeds come from the 2D constants / 16."""
    R=.3
    def __init__(self,world):
        self.lives=3;self.coins=0;self.score=0;self.load(world)
    def load(self,world):
        self.w=world;self.x,self.y,self.z=world.spawn;self.vx=self.vy=self.vz=0.
        self.fx,self.fz=S1(world.yaw),C1(world.yaw);self.yaw=world.yaw
        self.ground=False;self.power=0;self.inv=0;self.frame=0;self.state='play';self.delay=0;self.got=0;self.need=len(world.stars)
        self.time=START_TIME;self.chain=0;self.landed=-100;self.walk=0.;self.cam=[self.x,self.y,self.z]
    def tall(self):return 1.5 if self.power else 1.1
    def touching(self,x,y,z,h):
        r=self.R;b=self.w.blocks
        return [(i,j,k) for i in range(math.floor(x-r),math.floor(x+r)+1) for j in range(math.floor(y+1e-6),math.floor(y+h-1e-6)+1)
                for k in range(math.floor(z-r),math.floor(z+r)+1) if (i,j,k) in b]
    def hurt(self):
        if self.inv:return
        if self.power:self.power=0;self.inv=INV_FRAMES;sound('die')
        else:self.die()
    def die(self):
        self.lives-=1;self.state='dead';self.delay=80;sound('die')
    def coin(self):
        self.coins+=1;self.score+=200;sound('coin')
        if self.coins>=100:self.coins-=100;self.lives+=1
    def bump(self,cell):
        k=self.w.blocks[cell];prize=self.w.contents.pop(cell,None) or {'M':'mushroom','star':'star','life':'life','?':'coin'}.get(k)
        if prize and k!='used':
            if prize in ITEM_ART and prize!='coin':self.w.items.append([cell[0]+.5,cell[1]+1.1,cell[2]+.5,prize])
            elif prize in FOE3D:self.w.foes.append([cell[0]+.5,cell[1]+1.,cell[2]+.5,0.,True,prize,0.,1])
            else:self.coin()
            self.w.replace(cell,'used')
        elif k=='brick' and self.power:self.w.replace(cell,None);self.score+=50;sound('stomp')
    def update(self,keys,jump):
        if self.state=='dead':
            self.delay-=1
            if self.delay<=0:
                self.x,self.y,self.z=self.w.spawn;self.vx=self.vy=self.vz=0.;self.inv=INV_FRAMES;self.power=0
                self.state='play' if self.lives>0 else 'over'
                if self.time<=0:self.time=START_TIME
            return
        self.frame+=1
        if self.state!='play':return
        self.inv=max(0,self.inv-1)
        if self.frame%TIME_TICK==0:
            self.time-=1
            if self.time<=0:self.die();return
        turn=int(keys[pg.K_e])-int(keys[pg.K_q]);self.yaw=(self.yaw+turn*.035)%TAU
        a=int(keys[pg.K_RIGHT])-int(keys[pg.K_LEFT]);b=int(keys[pg.K_UP])-int(keys[pg.K_DOWN])
        run=keys[pg.K_x] or keys[pg.K_LSHIFT];limit=(RUN_MAX if run else WALK_MAX)/16
        sy,cy=S1(self.yaw),C1(self.yaw);n=math.hypot(a,b) or 1
        wx,wz=(sy*b+cy*a)/n*limit,(cy*b-sy*a)/n*limit
        wet=self.w.sea and self.y<=.05
        if wet:wx*=.6;wz*=.6
        dx,dz=wx-self.vx,wz-self.vz;d=math.hypot(dx,dz);step=(SKID_DECEL if self.ground else RUN_ACCEL)/16*.6
        if d>step:dx*=step/d;dz*=step/d
        self.vx+=dx;self.vz+=dz
        if a or b:self.fx,self.fz=wx/math.hypot(wx,wz),wz/math.hypot(wx,wz)
        speed=math.hypot(self.vx,self.vz);self.walk+=speed*3.2
        if jump and (self.ground or wet):
            self.chain=self.chain%3+1 if self.frame-self.landed<16 and speed>.075 else 1
            self.vy=-(JUMP_V-(self.chain-1)*.65)/16;self.ground=False;sound('jump')
        if not (keys[pg.K_z] or keys[pg.K_SPACE]) and self.vy>-JUMP_CUT/16:self.vy=-JUMP_CUT/16
        if keys[pg.K_c] and not self.ground:self.vy=-MAX_FALL/16
        self.vy=max(-MAX_FALL/16,self.vy-GRAVITY*(.55 if self.w.theme=='moon' else 1)/16)
        h=self.tall();sx,sz=self.w.size;belt=0.
        nx=max(self.R,min(sx-self.R,self.x+self.vx))
        if self.touching(nx,self.y,self.z,h):self.vx=0.
        else:self.x=nx
        nz=max(self.R,min(sz-self.R,self.z+self.vz))
        if self.touching(self.x,self.y,nz,h):self.vz=0.
        else:self.z=nz
        ny=self.y+self.vy;hit=self.touching(self.x,ny,self.z,h);was=self.ground;self.ground=False
        if hit and self.vy<=0:
            self.y=max(c[1] for c in hit)+1.;kinds={self.w.blocks[c] for c in hit};self.vy=0.;self.ground=True
            if 'note' in kinds:self.vy=.52;self.ground=False;sound('jump')
            if kinds&{'spike','lava'}:self.vy=.3;self.ground=False;self.hurt()
            belt=.05*(('beltR' in kinds)-('beltL' in kinds))
        elif hit:
            self.y=min(c[1] for c in hit)-h;self.vy=0.
            self.bump(min(hit,key=lambda c:(c[0]+.5-self.x)**2+(c[2]+.5-self.z)**2))
        else:self.y=ny
        if belt and not self.touching(self.x+belt,self.y,self.z,h):self.x+=belt
        if self.ground and not was:self.landed=self.frame
        if self.state!='play':return
        if self.w.sea and self.y<0:
            self.y=0.;self.vy=0.
            if self.w.theme=='castle':self.vy=.42;self.y=.1;self.hurt()
        elif self.y<-6:self.die();return
        self.foes()
        if self.state!='play':return
        for c in self.w.coins[:]:
            if (c[0]-self.x)**2+(c[2]-self.z)**2<.5 and -.5<c[1]-self.y<h+.4:self.w.coins.remove(c);self.coin()
        for q in self.w.stars[:]:
            if (q[0]-self.x)**2+(q[2]-self.z)**2<.7 and -.7<q[1]-self.y<h+.6:self.w.stars.remove(q);self.got+=1;self.score+=1000;sound('grow')
        for i in self.w.items[:]:
            if (i[0]-self.x)**2+(i[2]-self.z)**2<.6 and -.8<i[1]-self.y<h+.4:
                self.w.items.remove(i);sound('grow');self.score+=1000
                if i[3]=='life':self.lives+=1
                elif i[3]=='star':self.inv=600
                elif not self.touching(self.x,self.y,self.z,1.5):self.power=1
        if (self.need and self.got==self.need) or (self.w.goal is not None and self.x>=self.w.goal):
            self.state='win';self.score+=self.time*50;sound('win')
        for i,v in enumerate((self.x,self.y,self.z)):self.cam[i]+=(v-self.cam[i])*(.18 if i!=1 else .09)
    def foes(self):
        w=self.w
        for e in w.foes:
            if not e[4] or abs(e[0]-self.x)>16 or abs(e[2]-self.z)>16:continue
            kind=e[5];big=2.1 if kind=='bowser' else 1
            if kind!='shell' or e[6]:
                # Wander on a slow sine; turn away from walls, drops and rims.
                a=e[3]+.7*S1(self.frame*.02+e[0]*.1);v=(SHELL_SPEED if kind=='shell' else ENEMY_SPEED)/16
                dx,dz=self.x-e[0],self.z-e[2];d=math.hypot(dx,dz)
                if kind!='shell' and .3<d<5:vx,vz=dx/d*v,dz/d*v
                else:vx,vz=S1(a)*v,C1(a)*v
                nx,nz=e[0]+vx,e[2]+vz
                ok=.4<nx<w.size[0]-.4 and .4<nz<w.size[1]-.4 and (kind=='fish' or (w.floor(nx,e[1]+.1,nz)==e[1] and (math.floor(nx),math.floor(e[1]+.1),math.floor(nz)) not in w.blocks))
                if ok:e[0],e[2]=nx,nz
                else:e[3]+=2.1
            lift=abs(S1(self.frame*.07+e[0]))*1.1 if kind=='hopper' else 0
            if kind=='shell' and e[6]:
                for o in w.foes:
                    if o is not e and o[4] and o[5]!='bowser' and abs(o[0]-e[0])<.7 and abs(o[2]-e[2])<.7 and abs(o[1]-e[1])<1:o[4]=False;self.score+=100;sound('stomp')
            if math.hypot(e[0]-self.x,e[2]-self.z)<.62*big and -self.tall()<self.y-e[1]-lift<.95*big:
                above=self.vy<0 and self.y-e[1]-lift>.35*big
                if above and kind not in UNSTOMPABLE:
                    self.vy=-STOMP_BOUNCE/16*1.25;self.score+=100;sound('stomp')
                    if kind=='koopa':e[5]='shell';e[6]=0.
                    elif kind=='shell':e[6]=0. if e[6] else 1.;e[3]=math.asin(max(-1,min(1,self.fx))) if self.fz>=0 else math.pi-math.asin(max(-1,min(1,self.fx)))
                    else:
                        e[7]-=1;e[4]=e[7]>0
                elif kind=='shell' and not e[6]:
                    e[6]=1.;e[3]=math.asin(max(-1,min(1,self.fx))) if self.fz>=0 else math.pi-math.asin(max(-1,min(1,self.fx)))
                    self.inv=max(self.inv,20);sound('stomp')
                elif self.inv>INV_FRAMES:e[4]=False;self.score+=100;sound('stomp')
                else:
                    self.hurt()
                    if self.state!='play':return

class Play3DScene(Scene):
    def __init__(self,world=0,editor=None):
        super().__init__('3D course');self.index=world;self.editor=editor
        self.canvas=pg.Surface((V3_W,V3_H));self.fog={}
        self.g=Game3D(self.make())
    def make(self):
        names=tuple(THEMES);course=self.editor.course if self.editor else None
        self.style,self.night=(course.settings['style'],course.settings['night']) if course else ('SUPER',bool(self.index//len(names)%2))
        set_look(self.style,self.night);self.fog.clear()
        return World3D.from_course(course) if course else World3D.from_waves(names[self.index%len(names)],1.3+self.index*2.17)
    def restart(self):self.g=Game3D(self.make())
    def switch(self,n):
        if self.editor is None:
            old=self.g;self.index=(self.index+n)%(2*len(THEMES));self.g=Game3D(self.make())
            self.g.lives,self.g.coins,self.g.score=max(1,old.lives),old.coins,old.score
    def advance(self):
        if self.g.state=='win':self.restart() if self.editor else self.switch(1)
        elif self.g.state=='over':self.restart()
    def step(self,keys,actions):self.g.update(keys,actions[0])
    def soundtrack(self):return (self.g.w.theme if self.g.state=='play' else None),self.g.time<100
    def draw(self):
        g=self.g;w=g.w;t=self.canvas;set_look(self.style,self.night)
        yaw=g.yaw;pitch=.3;sy,cy=S1(yaw),C1(yaw);sp,cp=S1(pitch),C1(pitch);dist=7.4
        ex=g.cam[0]-sy*cp*dist;ey=g.cam[1]+1.1+sp*dist;ez=g.cam[2]-cy*cp*dist
        cx,cyy=V3_W/2,V3_H/2
        key='sky3d',w.theme,look_key()
        if key not in TILE_CACHE:TILE_CACHE[key]=pg.transform.scale(backdrop(w.theme),(V3_W,V3_H))
        sky=TILE_CACHE[key];horizon=int(cyy-V3_FOCAL*sp/cp)
        shift=int(-yaw/TAU*V3_W*2)%V3_W;top=horizon-int(V3_H*.73) if w.sea else 0
        t.fill(grade(THEMES[w.theme][2]))
        t.blit(sky,(shift,top));t.blit(sky,(shift-V3_W,top))
        haze=grade(THEMES[w.theme][2])
        if w.sea:
            deep=(214,64,26) if w.theme=='castle' else mix(THEMES[w.theme][1],(24,110,190),.55)
            for y in range(max(0,horizon),V3_H,4):t.fill(grade(mix(THEMES[w.theme][2],deep,ease((y-horizon)/120))),(0,y,V3_W,4))
        def project(x,y,z):
            dx,dy,dz=x-ex,y-ey,z-ez;f=dx*sy+dz*cy;d=f*cp-dy*sp
            if d<V3_NEAR:return None
            q=V3_FOCAL/d;return cx+(dx*cy-dz*sy)*q,cyy-(dy*cp+f*sp)*q,d
        if w.sea:
            bx,bz=math.floor(g.cam[0]/3)*3,math.floor(g.cam[2]/3)*3
            for i in range(-6,7):
                for j in range(-6,7):
                    x,z=bx+i*3+S1(j*2.1+g.frame*.02),bz+j*3+C1(i*1.7+g.frame*.017);q=project(x,0,z)
                    if q:pg.draw.line(t,mix(haze,(255,255,255),.35),(q[0]-60/q[2]*(1+.5*S1(g.frame*.05+i+j)),q[1]),(q[0]+60/q[2],q[1]))
        jobs=[];seen={};fog=self.fog
        fx,fz=ex+sy*V3_FAR*.5,ez+cy*V3_FAR*.5;eye=(ex,ey,ez)
        for (ax,az),faces in w.chunks.items():
            if (ax*8+4-fx)**2+(az*8+4-fz)**2>(V3_FAR*.5+7)**2:continue
            for axis,sign,plane,pts,color,wave in faces:
                if (eye[axis]-plane)*sign<=0:continue
                poly=[];deep=0
                for p in pts:
                    q=seen.get(p,0)
                    if q==0:
                        # project(), written inline for speed
                        dx=p[0]-ex;dy=p[1]-ey;dz=p[2]-ez;f=dx*sy+dz*cy;d=f*cp-dy*sp
                        if d<V3_NEAR:q=None
                        else:k=V3_FOCAL/d;q=(cx+(dx*cy-dz*sy)*k,cyy-(dy*cp+f*sp)*k,d)
                        seen[p]=q
                    if q is None:break
                    poly.append(q[:2]);deep+=q[2]
                else:
                    deep*=.25
                    if deep>V3_FAR:continue
                    x0=poly[0][0];x1=poly[2][0]
                    if (x0<-60 and x1<-60) or (x0>V3_W+60 and x1>V3_W+60):continue
                    level=int(8*max(0.,deep-11)/(V3_FAR-11));fk=(color,level)
                    c=fog.get(fk)
                    if c is None:c=fog[fk]=mix(color,haze,ease(level/8))
                    jobs.append((deep,0,poly,c,wave))
        def ball(x,y,z,r,c,bias=0.):
            q=project(x,y,z)
            if q and q[2]<V3_FAR:jobs.append((q[2]-bias,1,q,r*V3_FOCAL/q[2],grade(c)))
        def body(x,y,z,a,b,size,parts):
            for fwd,side,up,r,c in parts:ball(x+(a*fwd+b*side)*size,y+up*size,z+(b*fwd-a*side)*size,r*size,c,.32+up*.05)
        for q in [(g.x,g.y,g.z,.34)]+[(e[0],e[1]+.02,e[2],.36) for e in w.foes if e[4]]:
            h=w.floor(q[0],q[1]+.05,q[2])
            if h>-9:
                p=project(q[0],h+.02,q[2])
                if p and p[2]<V3_FAR:jobs.append((p[2]-.75,2,p,q[3]*V3_FOCAL/p[2],None))
        if g.state!='over' and not (g.inv and g.inv//4%2):
            k=S1(g.walk)*.2;air=not g.ground
            red=(191,43,31);blue=(40,68,184);skin=(239,184,117);brown=(92,48,18);white=(250,243,213)
            if getattr(g,'power',0)==2:red,blue=white,(191,43,31)
            parts=[(0,0,.38,.26,blue),(0,0,.55,.22,red),(.1,0,.53,.16,blue),
              (.07,0,.80,.24,skin),(.15,0,.92,.25,red),(.29,0,.91,.16,red),(.28,0,.76,.11,skin),
              (.28,.10,.81,.039,INK),(.28,-.10,.81,.039,INK),(.29,0,.68,.10,brown),
              (k,.13,.11+(.1 if air else 0),.13,brown),(-k,-.13,.11+(.1 if air else 0),.13,brown),
              (-k*.7,.26,.43+(.2 if air else 0),.11,red),(k*.7,-.26,.43+(.2 if air else 0),.11,red),
              (-k*.7,.30,.34+(.2 if air else 0),.09,white),(k*.7,-.30,.34+(.2 if air else 0),.09,white)]
            body(g.x,g.y,g.z,g.fx,g.fz,1.35 if g.power else 1,parts)
        for e in w.foes:
            if not e[4]:continue
            kind=e[5];c=FOE3D[kind];dx,dz=g.x-e[0],g.z-e[2];d=math.hypot(dx,dz) or 1;a,b=dx/d,dz/d
            size=2.1 if kind=='bowser' else 1;y=e[1]+(abs(S1(g.frame*.07+e[0]))*1.1 if kind=='hopper' else .3+.2*S1(g.frame*.06) if kind=='fish' else 0)
            wob=.03*S1(g.frame*.2)
            parts=[(0,0,.38+wob,.38,c)]
            if kind=='koopa':parts+=[(.36,0,.42,.2,(255,212,132)),(.42,.1,.7,.07,(255,212,132)),(.42,-.1,.7,.07,(255,212,132)),(.54,0,.46,.05,INK)]
            elif kind=='shell':parts=[(0,0,.3,.33,c),(0,0,.14,.3,(255,212,132))]
            elif kind=='goomba':parts+=[(.04,0,.18,.21,(242,196,136)),(.1,.19,.08,.15,(40,25,19)),(.1,-.19,.08,.15,(40,25,19)),(.27,.13,.48,.11,(250,240,221)),(.27,-.13,.48,.11,(250,240,221)),(.36,.13,.48,.05,INK),(.36,-.13,.48,.05,INK)]
            else:parts+=[(.32,.13,.52,.1,(255,255,250)),(.32,-.13,.52,.1,(255,255,250)),(.4,.13,.52,.05,INK),(.4,-.13,.52,.05,INK)]
            if kind in ('urchin','saw'):parts+=[(.36*C1(TAU*i/8),.36*S1(TAU*i/8),.42+.18*S1(i*2.5),.11,lit(c,.35)) for i in range(8)]
            if kind=='bowser':parts+=[(.2*C1(TAU*i/6),.2*S1(TAU*i/6),.8,.08,(255,204,64)) for i in range(6)]
            body(e[0],y,e[2],a,b,size,parts)
        for x,y,z in w.coins:
            q=project(x,y,z)
            if q and q[2]<V3_FAR:jobs.append((q[2],3,q,.26*V3_FOCAL/q[2],abs(C1(g.frame*.08+x))))
        for x,y,z in w.stars:
            q=project(x,y+.12*S1(g.frame*.06),z)
            if q:jobs.append((q[2],4,q,.42*V3_FOCAL/q[2],None))
        for x,y,z,k in w.items:
            q=project(x,y+.35,z)
            if q and q[2]<V3_FAR:jobs.append((q[2]-.3,5,q,.8*V3_FOCAL/q[2],k))
        if w.goal is not None:
            base=w.floor(w.goal,12,LANES/2)
            for i in range(14):ball(w.goal,max(0,base)+i*.35,LANES/2,.07,(240,240,226))
            for i in range(8):ball(w.goal,max(0,base)+4.3+.08*S1(i-g.frame*.12),LANES/2+.12+i*.16,.18,THEMES[w.theme][7])
        jobs.sort(key=lambda q:-q[0])
        polygon,circle=pg.draw.polygon,pg.draw.circle
        for deep,kind,q,a,b in jobs:
            if kind==0:
                polygon(t,a,q)
                if b and deep<14:
                    (x0,y0),(x1,y1),(x2,y2),(x3,y3)=q;pts=[]
                    for i in range(9):
                        u=.15+.7*i/8;v=.5-.24*S1(TAU*i/8)
                        pts.append(((x0+(x1-x0)*u)*(1-v)+(x3+(x2-x3)*u)*v,(y0+(y1-y0)*u)*(1-v)+(y3+(y2-y3)*u)*v))
                    pg.draw.lines(t,(124,58,20),False,pts,max(1,int(28/deep)))
            elif kind==1:
                circle(t,lit(b,-.22),q[:2],a);circle(t,b,(q[0]-a*.1,q[1]-a*.12),a*.86)
                if a>4:circle(t,lit(b,.35),(q[0]-a*.32,q[1]-a*.38),a*.3)
            elif kind==2:pg.draw.ellipse(t,grade(lit(THEMES[w.theme][5],-.55)),(q[0]-a,q[1]-a*.42,a*2,a*.84))
            elif kind==3:
                r=max(1,a*b);pg.draw.ellipse(t,(190,120,20),(q[0]-r-1,q[1]-a-1,2*r+2,2*a+2));pg.draw.ellipse(t,(255,212,70),(q[0]-r,q[1]-a,2*r,2*a))
            elif kind==4:
                spin=g.frame*.05;polygon(t,(120,70,10),lobe(q[0],q[1],a*1.1,a*1.1,(5,.3,spin),steps=40));polygon(t,(255,224,80),lobe(q[0],q[1],a*.9,a*.9,(5,.3,spin),steps=40))
            else:
                n=max(2,int(a));t.blit(pg.transform.scale(ITEM_ART[b],(n,n)),(q[0]-n/2,q[1]-n/2))
        self.hud(t);return t
    def hud(self,t):
        g=self.g;w=g.w;t.blit(mario,(8,6));outlined(t,f'x{max(0,g.lives)}',27,12)
        t.blit(mini_coin,(58,11));outlined(t,f'x{g.coins:02d}',68,12,(255,224,110))
        outlined(t,f'{THEMES[w.theme][0]}{" NIGHT" if self.night else ""}',108,12,(150,220,255))
        outlined(t,f'{g.score:06d}  {max(0,g.time):03d}',306,12)
        if g.need:t.blit(MINI_STAR,(8,28));outlined(t,f'{g.got}/{g.need}',20,28,(255,224,110))
        if g.frame<300:outlined(t,'ARROWS MOVE  Z JUMP  X RUN  C POUND  Q/E CAMERA'+('' if self.editor else '  TAB WORLD'),12,344)
        note={'win':'CLEAR!  PRESS ENTER','over':'GAME OVER - ENTER','dead':'OUCH!'}.get(g.state)
        if note:outlined(t,note,(V3_W-len(note)*12)//2,150,(255,226,120),HUD_BIG)


# ===== Koopa Engine 0.1.1: Course Maker =====
BUILDER_TITLE=f"{TITLE} - Course Maker"
EDITOR_W,EDITOR_H=640,360
EDITOR_TOP,EDITOR_LEFT=48,40
EDITOR_COLS=(EDITOR_W-80)//T
COURSE_WIDTH=212
BUILDER_THEMES=tuple(THEMES)
# Palette pages, like the maker games' part wheels.
PART_PAGES=(
 ('TERRAIN',(('ground','Ground'),('brick','Brick'),('step','Stone'),('cloud','Cloud'),('ice','Ice'),('note','Note'),('spike','Spikes'),('lava','Lava'),('pipe','Pipe'))),
 ('ITEMS',(('?','Coin ?'),('coin','Coin'),('mushroom','Mushroom'),('flower','Flame'),('sparkle','Star'),('heart','1-Up'),('M','? Mushroom'),('star','? Star'),('life','? 1-Up'))),
 ('ENEMIES',(('goomba','Goomba'),('koopa','Koopa'),('hopper','Hopper'),('urchin','Urchin'),('fish','Fish'),('stomper','Crusher'),('bowser','Bowser'),('wings','Wings'),('big','Big'))),
 ('GIZMOS',(('onoff','On/Off'),('red','Red'),('blue','Blue'),('beltL','Belt <'),('beltR','Belt >'),('firebar','Firebar'),('check','Check'),('spawn','Start'),('goal','Goal'))),
 ('DEVICES',(('hidden','Hidden'),('crumble','Crumble'),('door','Door'),('pswitch','P-Wave'),('cannon','Cannon'),('saw','Saw'))))
BUILDER_TOOLS=tuple(q for _,page in PART_PAGES for q in page)+(('erase','Erase'),('select','Select'),('stamp','Stamp'))
ENEMY_TOOLS=('goomba','koopa','fish','bowser','hopper','urchin','stomper','saw')
UNSTOMPABLE={'urchin','stomper','saw'}
HAZARD_FOES={'stomper','saw','dart'}  # not counted by the beat-all-enemies rule
PACKABLE=tuple(k for k in ENEMY_TOOLS if k not in HAZARD_FOES and k!='bowser')
ITEM_TOOLS={'mushroom':'mushroom','flower':'flower','sparkle':'star','heart':'life'}
MOD_TOOLS={'wings':'W','big':'B'}
CONTENT_HOLDERS=('?','brick','pipeL','hidden')
CLEAR_RULES=(('NONE',''),('COIN10','GET 10 COINS'),('COIN30','GET 30 COINS'),('FOES','BEAT ALL ENEMIES'))
SCROLL_SPEEDS=(('OFF',0.),('SLOW',.5),('MED',1.),('FAST',1.5))
TIMER_CHOICES=(100,200,300,400,500)
DEFAULT_SETTINGS={'night':False,'style':'SUPER','timer':START_TIME,'scroll':0,'rule':0}
class CourseBlueprint:
    """Immutable snapshots of a RAM-only editor course."""
    def __init__(self,template=False):
        self.width=COURSE_WIDTH;self.theme='overworld'
        self.tiles={(x,y):'ground' for x in range(self.width) for y in (13,14)}
        self.enemies={};self.spawn=(2,12);self.goal=28
        self.mods={};self.items={};self.contents={};self.settings=dict(DEFAULT_SETTINGS)
        if template:self.copy_campaign()
    def copy_campaign(self):
        g=Game();g.world=selected_world;g.stage=selected_stage;g.reset()
        self.width=g.level_w;self.theme=g.theme;self.tiles=dict(g.tiles)
        self.enemies={(int(e[0]//T),int(e[1]//T)-1):e[5] for e in g.enemies if e[4] and (int(e[0]//T),int(e[1]//T)-1) not in self.tiles and 0<=int(e[1]//T)-1<15}
        for hx,_ in g.hazards:self.tiles[int(hx//T),13]='firebar'
        self.spawn=(int(g.x//T),12);self.goal=int(g.goal//T)
    def snapshot(self):
        return (self.width,self.theme,dict(self.tiles),dict(self.enemies),self.spawn,self.goal,dict(self.mods),dict(self.items),dict(self.contents),dict(self.settings))
    def restore(self,state):
        self.width,self.theme,tiles,enemies,self.spawn,self.goal=state[:6]
        self.tiles=dict(tiles);self.enemies=dict(enemies)
        mods,items,contents,settings=state[6:] if len(state)>6 else ({},{},{},DEFAULT_SETTINGS)
        self.mods=dict(mods);self.items=dict(items);self.contents=dict(contents);self.settings={**DEFAULT_SETTINGS,**settings}
    def clone(self):
        q=CourseBlueprint.__new__(CourseBlueprint);q.restore(self.snapshot());return q

# v2 adds modifiers, loose items, block contents and course settings; v1 still opens.
KENGINE_VERSION=2
KENGINE_BYTES_LIMIT=1_000_000
COURSE_TILE_TYPES={'ground','brick','?','M','star','life','step','pipeL','pipeR','used',
 'cloud','ice','note','spike','lava','coin','onoff','red','blue','beltL','beltR','firebar','check','hidden','crumble','door','pswitch','cannon'}
def encode_course(course):
    return {'format':'KENGINE','version':KENGINE_VERSION,
        'width':course.width,'theme':course.theme,'spawn':list(course.spawn),'goal':course.goal,
        'tiles':[[x,y,k] for (x,y),k in sorted(course.tiles.items())],
        'enemies':[[x,y,k] for (x,y),k in sorted(course.enemies.items())],
        'mods':[[x,y,k] for (x,y),k in sorted(course.mods.items())],
        'items':[[x,y,k] for (x,y),k in sorted(course.items.items())],
        'contents':[[x,y,k] for (x,y),k in sorted(course.contents.items())],
        'settings':dict(course.settings)}
def decode_course(data):
    if type(data) is not dict or data.get('format')!='KENGINE' or type(data.get('version')) is not int or data['version'] not in (1,KENGINE_VERSION):
        raise ValueError('Not a supported KENGINE course.')
    width=data.get('width')
    if type(width) is not int or not 16<=width<=512:raise ValueError('Invalid course width.')
    theme=data.get('theme')
    if theme not in BUILDER_THEMES:raise ValueError('Invalid course theme.')
    def cell(x,y):
        if type(x) is not int or type(y) is not int or not 0<=x<width or not 0<=y<15:
            raise ValueError('Invalid course coordinates.')
        return x,y
    raw=data.get('spawn')
    if type(raw) is not list or len(raw)!=2:raise ValueError('Invalid starting position.')
    spawn=cell(*raw)
    goal=data.get('goal')
    if type(goal) is not int or not 0<=goal<width:raise ValueError('Invalid goal.')
    def parse_list(name,allowed):
        raw=data.get(name)
        if type(raw) is not list or len(raw)>width*15:raise ValueError('Invalid '+name+'.')
        out={}
        for entry in raw:
            if type(entry) is not list or len(entry)!=3:raise ValueError('Invalid '+name+' entry.')
            x,y,k=entry;pt=cell(x,y)
            if type(k) is not str or k not in allowed or pt in out:raise ValueError('Unknown or duplicate '+name+' entry.')
            out[pt]=k
        return out
    tiles=parse_list('tiles',COURSE_TILE_TYPES);enemies=parse_list('enemies',set(ENEMY_TOOLS))
    if spawn in tiles or spawn in enemies or set(tiles)&set(enemies):
        raise ValueError('A tile or enemy overlaps another placed object.')
    mods,items,contents,settings={},{},{},dict(DEFAULT_SETTINGS)
    if data['version']>=2:
        mods=parse_list('mods',{'B','W','BW'});items=parse_list('items',set(ITEM_TOOLS.values()))
        contents=parse_list('contents',set(ITEM_TOOLS.values())|set(PACKABLE))
        if set(mods)-set(enemies) or any(tiles.get(c) not in CONTENT_HOLDERS for c in contents) or set(items)&(set(tiles)|set(enemies)|{spawn}):
            raise ValueError('A modifier, item or hidden part is misplaced.')
        raw=data.get('settings')
        if type(raw) is not dict or set(raw)!=set(DEFAULT_SETTINGS) or any(type(raw[k]) is not type(v) for k,v in DEFAULT_SETTINGS.items()):raise ValueError('Invalid settings.')
        if raw['style'] not in ART_STYLES or raw['timer'] not in TIMER_CHOICES or not 0<=raw['scroll']<len(SCROLL_SPEEDS) or not 0<=raw['rule']<len(CLEAR_RULES):raise ValueError('Invalid settings.')
        settings=raw
    q=CourseBlueprint.__new__(CourseBlueprint);q.restore((width,theme,tiles,enemies,spawn,goal,mods,items,contents,settings))
    return q
def load_kengine(filename):
    p=Path(filename)
    if p.suffix.lower()!='.kengine':raise ValueError('Choose a .kengine course file.')
    # Bounded read; parsing JSON cannot execute Python code.
    with p.open('rb') as f:raw=f.read(KENGINE_BYTES_LIMIT+1)
    if len(raw)>KENGINE_BYTES_LIMIT:raise ValueError('Course exceeds 1 MB.')
    return decode_course(json.loads(raw.decode('utf-8')))
def save_kengine(course,filename,overwrite=False):
    p=Path(filename).expanduser()
    if p.suffix.lower()!='.kengine':p=p.with_name(p.name+'.kengine')
    # Verify both the schema and final data before replacing a user-selected file.
    data=encode_course(course);decode_course(data)
    raw=(json.dumps(data,ensure_ascii=True,separators=(',',':'))+'\n').encode('utf-8')
    if len(raw)>KENGINE_BYTES_LIMIT:raise ValueError('Course exceeds 1 MB.')
    # Write a complete sibling temporary file, then publish atomically.
    if p.exists() and not overwrite:raise FileExistsError('File already exists.')
    temp=None
    try:
        with tempfile.NamedTemporaryFile('wb',dir=str(p.parent),prefix='.'+p.name+'.',suffix='.tmp',delete=False) as f:
            temp=f.name;f.write(raw);f.flush();os.fsync(f.fileno())
        if not overwrite:
            # Hard-link creation is atomic and refuses to replace an existing file.
            try:os.link(temp,p)
            except FileExistsError:raise
            except OSError:
                # exFAT/FAT drives and some network folders have no hard links.
                with p.open('xb') as f:f.write(raw)
            os.unlink(temp);temp=None
        else:
            os.replace(temp,p);temp=None
    finally:
        if temp is not None:
            try:os.unlink(temp)
            except OSError:pass
    return p

class BuilderGame(Game):
    """A course from the maker, with every maker part's behaviour."""
    PASSABLE={'coin','lava','check','hidden','door'}
    def __init__(self,course,start=None):
        self.course=course.clone();self.start=start;self.checkpoint=None
        super().__init__()
    def reset(self):
        super().reset()
        p=self.course;q=p.settings
        self.tiles=dict(p.tiles);self.theme=p.theme
        self.crumbling={};self.wave_time=0;self.swapped=[]
        self.contents=dict(p.contents);self.switch=False
        self.night=q['night'];self.art_style=q['style'];self.time=q['timer']
        self.rule=q['rule'];self.course_coins=0;self.scroll_speed=SCROLL_SPEEDS[q['scroll']][1]
        self.level_w=p.width;self.goal=p.goal*T
        self.enemies=[]
        for (x,y),kind in p.enemies.items():
            speed=0. if kind in HAZARD_FOES else -.8 if kind=='fish' else -.4 if kind=='bowser' else -ENEMY_SPEED
            self.enemies.append([float(x*T),float((y+1)*T),speed,0.,True,kind,p.mods.get((x,y),''),float((y+1)*T)])
        self.census=len(self.enemies)
        self.items=[];self.shots=[]
        self.dormant=[[x*16.,y*16.,1.,0.,k] for (x,y),k in p.items.items()]
        self.hazards=[(x*T+8,y*T+8) for (x,y),k in p.tiles.items() if k=='firebar']
        sx,sy=self.checkpoint or self.start or p.spawn
        self.x=float(sx*T+2);self.y=float((sy+1)*T-15)
        self.cam=max(0.,min(self.level_w*T-W,self.x-110))
        self.active_cams=[self.cam];self.last_trail=getattr(self,"trail",[]);self.trail=[];self.feet=self.y+15
    def restart(self):
        self.checkpoint=None;super().restart()
    def advance(self):self.checkpoint=None;self.reset()
    def solid_kind(self,k):
        return k not in self.PASSABLE and not (k=='red' and self.switch) and not (k=='blue' and not self.switch)
    def solids(self,r):
        out=[]
        for x,y,b in super().solids(r):
            k=self.tiles[x,y]
            if not self.solid_kind(k):continue
            if k=='cloud':
                # One-way: only something coming down from above lands on it.
                if r.width==12:
                    if self.vy<0 or self.feet>b.top:continue
                elif r.bottom-b.top>7:continue
            out.append((x,y,b))
        return out
    def tile_name(self,x,y):
        k=tile_face(self.tiles,x,y)
        if k=='onoff':return 'onoffB' if self.switch else 'onoffR'
        if k in ('red','blue') and not self.solid_kind(k):return k+'off'
        if k=='hidden':return None
        if k=='check' and self.checkpoint==(x,y):return 'checkon'
        return k
    def ebox(self,e):
        if len(e)>6 and 'B' in e[6]:return pg.Rect(e[0],e[1]-26,32,26)
        return super().ebox(e)
    def stompable(self,e):return super().stompable(e) and e[5] not in UNSTOMPABLE
    def goal_open(self):
        if self.rule in (1,2):return self.course_coins>=(10,30)[self.rule-1]
        if self.rule==3:return self.foes_left()==0
        return True
    def foes_left(self):return sum(e[4] and e[5] not in HAZARD_FOES for e in self.enemies[:self.census])
    def coin(self):self.course_coins+=1;super().coin()
    def bump(self,x,y):
        k=self.tiles.get((x,y));c=self.contents.get((x,y))
        if k=='onoff':self.switch=not self.switch;sound('stomp');return
        if c and k in ('?','brick','hidden'):
            if c in ENEMY_TOOLS:self.enemies.append([x*16.,y*16.,-ENEMY_SPEED,-3.,True,c,''])
            else:self.items.append([x*16.,y*16.-16,1.,0.,c])
            self.tiles[x,y]='used';sound('grow');return
        super().bump(x,y)
    def harm(self):
        if self.star or self.inv:return
        if self.power:self.power=0;self.y+=15;self.inv=INV_FRAMES;sound('stomp')
        else:self.die()
    def near(self,e):return self.cam-32<e[0]<self.cam+W+32
    def update(self,keys,jump,fire):
        if self.state!='play':super().update(keys,jump,fire);return
        if jump and keys[pg.K_UP] and self.ground and self.enter_door():return
        r=self.box();self.feet=r.bottom;old_vx=self.vx;old_top=r.top
        under={self.tiles.get((c,r.bottom//T)) for c in (r.left//T,(r.right-1)//T)} if self.ground else set()
        slick='ice' in under or (self.night and self.theme=='snow' and self.ground)
        flying=[e for e in self.enemies if e[4] and 'W' in e[6] and e[5]!='fish']
        for e in flying:e[3]=1.3*S1(self.frame*.055)-.25
        darts=[(e,e[2]) for e in self.enemies if e[4] and e[5]=='dart']
        for e,_ in darts:e[3]=-.25
        for e in self.enemies:
            if e[5]=='saw':e[2]=1.2*S1(self.frame*.03);e[3]=-.25
            elif e[5]=='stomper':self.crush(e)
        for q in self.dormant[:]:
            if q[0]<self.cam+W:self.dormant.remove(q);self.items.append(q)
        super().update(keys,jump,fire)
        for e in flying:
            # A stomped flier only loses its wings.
            if (not e[4] or e[5]=='shell') and self.vy==STOMP_BOUNCE:
                if e[5]=='shell':e[5]='koopa';e[2]=-ENEMY_SPEED
                e[4]=True;e[6]=e[6].replace('W','');e[3]=0.
        for e,v in darts:
            if e[2]*v<0:e[4]=False
        if self.state!='play':return
        self.find_hidden(old_top)
        if slick and self.ground and not (keys[pg.K_LEFT] or keys[pg.K_RIGHT]):self.vx=old_vx*.985
        if self.theme=='moon' and not self.ground:self.vy-=GRAVITY*.45
        for e in self.enemies:
            if e[4] and e[5]=='hopper' and e[3]==0 and self.near(e) and (self.frame+int(e[0]))%46==0:e[3]=-4.4
        self.parts(keys)
        if self.state!='play':return
        if self.scroll_speed:
            self.cam=min(self.level_w*T-W,self.scrolled+self.scroll_speed) if hasattr(self,'scrolled') and self.frame>1 else self.cam
            self.scrolled=self.cam;self.x=max(self.cam,min(self.cam+W-12,self.x));self.active_cams=[self.cam]
            b=self.box()
            if any(b.colliderect(q) for _,_,q in self.solids(b)):self.die();return
        if self.frame%6==0 and len(self.trail)<1200:self.trail.append((self.x,self.y,self.power,int(self.face<0)))
    def crush(self,e):
        # Wait on high, drop when the player is close, then climb home.
        if len(e)<9:e.append('wait')
        if e[8]=='wait':
            e[3]=-.25
            if abs(self.box().centerx-self.ebox(e).centerx)<44 and self.y>e[1]-20:e[8]='fall';e[3]=1.
        elif e[8]=='fall':
            if e[3]==0:e[8]='rest';e.append(0);sound('stomp')
            else:e[3]=min(5.5,e[3]+.2)
        elif e[8]=='rest':
            e[9]+=1
            if e[9]>40:del e[9];e[8]='rise'
        if e[8]=='rise':
            e[3]=-.95
            if e[1]<=e[7]:e[1]=e[7];e[8]='wait'
    def find_hidden(self,old_top):
        r=self.box()
        if self.vy>=0:return
        for x in range(r.left//T,(r.right-1)//T+1):
            y=r.top//T;b=(y+1)*T
            if self.tiles.get((x,y))=='hidden' and old_top>=b-1:
                self.y=float(b);self.vy=0.
                if (x,y) in self.contents:self.bump(x,y)
                else:self.tiles[x,y]='used';self.coin()
                return
    def enter_door(self):
        doors=sorted(c for c,k in self.tiles.items() if k=='door' and self.tiles.get((c[0],c[1]+1))!='door')
        r=self.box();here=next((c for c in doors if c[1]*T<r.bottom<=(c[1]+1)*T and abs(r.centerx-(c[0]*T+8))<11),None)
        if here is None:return False
        i=doors.index(here)^1
        if i>=len(doors):return False
        x,y=doors[i];dest=pg.Rect(x*T+2,(y+1)*T-r.height,12,r.height)
        if not self.clear_at(dest):return False
        self.x,self.y=float(dest.x),float(dest.y);self.vx=self.vy=0.;self.inv=max(self.inv,30)
        self.cam=max(0.,min(self.level_w*T-W,self.x-110));self.scrolled=self.cam;self.active_cams=[self.cam];sound('grow');return True
    def wave_swap(self):
        # P-Wave: coins and plain bricks trade places for ten seconds.
        for c in self.swapped or [c for c,k in self.tiles.items() if k in ('coin','brick') and c not in self.contents]:
            k=self.tiles.get(c)
            if k=='coin':
                if not self.box().colliderect((c[0]*T,c[1]*T,T,T)):self.tiles[c]='brick'
            elif k=='brick':self.tiles[c]='coin'
    def parts(self,keys):
        r=self.box();cells=lambda q:[(x,y) for x in range(q.left//T,(q.right-1)//T+1) for y in range(q.top//T,(q.bottom-1)//T+1)]
        for c in cells(r):
            k=self.tiles.get(c)
            if k=='coin':del self.tiles[c];self.coin()
            elif k=='check' and self.checkpoint!=c:self.checkpoint=c;sound('grow')
            elif k=='lava' and r.bottom>c[1]*T+5:self.die();return
        if any(self.tiles.get(c)=='spike' for c in cells(r.inflate(2,2))):
            self.harm()
            if self.state!='play':return
        if self.ground:
            under=[self.tiles.get((x,self.box().bottom//T)) for x in (r.left//T,(r.right-1)//T)]
            for x in {r.left//T,(r.right-1)//T}:
                c=(x,self.box().bottom//T);k=self.tiles.get(c)
                if k=='crumble':self.crumbling.setdefault(c,0)
                elif k=='pswitch':
                    del self.tiles[c];self.vy=STOMP_BOUNCE;self.ground=False;sound('grow')
                    if not self.wave_time:
                        self.swapped=[];marked=[q for q,j in self.tiles.items() if j in ('coin','brick') and q not in self.contents]
                        self.wave_swap();self.swapped=marked
                    self.wave_time=600
            if 'note' in under:
                self.vy=-8.4 if (keys[pg.K_z] or keys[pg.K_SPACE] or keys[pg.K_UP]) else -5.6;self.ground=False;sound('jump')
            push=.8*(('beltR' in under)-('beltL' in under))
            if push:
                b=self.box().move(1 if push>0 else -1,0)
                if not any(b.colliderect(q) for _,_,q in self.solids(b)):self.x+=push
        if self.wave_time:
            self.wave_time-=1
            if not self.wave_time:self.wave_swap();self.swapped=[]
        for c,n in tuple(self.crumbling.items()):
            self.crumbling[c]=n+1
            if n==36:self.tiles.pop(c,None);sound('stomp')
            elif n>240 and not self.box().colliderect((c[0]*T,c[1]*T,T,T)):self.tiles[c]='crumble';del self.crumbling[c]
        if self.frame%120==40:
            for (x,y),k in self.tiles.items():
                if k=='cannon' and self.cam-16<x*T<self.cam+W and abs(self.x-x*T)>36:
                    d=1 if self.x>x*T else -1
                    if (x+d,y) not in self.tiles:self.enemies.append([(x+d)*16.,y*16.+14,1.7*d,0.,True,'dart','']);sound('fire')
        # Enemies loaded into pipes climb out on a timer.
        if self.frame%200==60:
            for (x,y),c in self.contents.items():
                if self.tiles.get((x,y))=='pipeL' and c in ENEMY_TOOLS and self.cam-16<x*T<self.cam+W and abs(self.x-(x+1)*T)>30:
                    if sum(e[4] for e in self.enemies[self.census:])<6:
                        self.enemies.append([x*16.+8,y*16.,ENEMY_SPEED if self.x>x*T else -ENEMY_SPEED,-2.,True,c,''])
    def draw(self,camera=None):
        super().draw(camera)
        if self.rule and self.state=='play':
            have=f'{self.course_coins}' if self.rule<3 else f'{self.foes_left()} LEFT'
            ok=self.goal_open();outlined(s,('GOAL OPEN!' if ok else f'{CLEAR_RULES[self.rule][1]}: {have}'),84,28,(150,255,160) if ok else (255,226,120))

class EditorPlayScene(PlayScene):
    def __init__(self,editor,start=None):
        Scene.__init__(self,'Builder playtest')
        self.editor=editor;self.mode='solo';self.g2=None;self.start=start
        self.g=BuilderGame(editor.course,start);self.bind_actors()
    def reset(self,world=1,stage=1):
        self.g=BuilderGame(self.editor.course,self.start);self.g2=None;self.bind_actors()
    def advance(self):
        if self.g.state=='win':self.reset()
    def leave(self):
        """Back to the maker at the same spot, with the run's trail."""
        q=self.editor;q.trail=(self.g.trail if len(self.g.trail)>8 else self.g.last_trail or self.g.trail)[:]
        if self.g.state=='win' and self.start is None:q.cleared=q.course.snapshot();q.status='Course clear! It is now marked as beatable.'
        else:q.status='Welcome back. Your trail shows the last run.'
        q.scroll=int(self.g.cam//T)-8;q.clamp_scroll()

class EditorScene(Scene):
    # key, label, tooltip
    LEFT_BUTTONS=(('theme','THEME','Pick one of 13 course themes'),('night','TIME','Day or night'),('style','STYLE','Art style: Super, Fami, Neon, Pastel'),
        ('timer','TIMER','Seconds on the clock'),('scroll','SCROLL','Auto-scroll speed'),('rule','CLEAR','Clear condition'),('trail','TRAIL','Show the last run'),('grid','GRID','Show the grid'))
    RIGHT_BUTTONS=(('select','SELECT','Drag a box, then drag it to move. Ctrl+C/X, Delete'),('copy','COPY','Copy the selection to a stamp'),('erase','ERASE','Eraser (or right-click)'),
        ('undo','UNDO','Ctrl+Z'),('redo','REDO','Ctrl+Y'),('new','NEW','Clear the whole course'),('template','LEVEL','Copy the campaign level from World Select'),
        ('save','SAVE','Ctrl+S'),('open','OPEN','Ctrl+O'),('menu','MENU','Back to the title'))
    def __init__(self):
        super().__init__(BUILDER_TITLE)
        self.course=CourseBlueprint();self.undo_stack=[];self.redo_stack=[]
        self.scroll=0;self.tool='ground';self.page=0;self.drag=None;self.hover=None
        self.last_cell=None;self.status='Place parts, then press PLAY. Drag parts to move them.'
        self.filename=None;self.saved_snapshot=None;self.prompt=None
        self.grab=None;self.sel=None;self.marquee=None;self.clip=None;self.pan_from=None
        self.trail=[];self.show_trail=True;self.show_grid=True;self.picker=False;self.cleared=None;self.pops=[]
        self.surface=pg.Surface((EDITOR_W,EDITOR_H));self.tick=0;self.plucks={}
        self.ui_font=SineFont(None,13);self.ui_small=self.ui_font
    def soundtrack(self):return 'maker',False
    def pluck(self,cell):
        """Every placed part sings: row picks a pentatonic note, tool the octave."""
        n=(0,2,4,7,9)[(14-cell[1])%5]+12*((14-cell[1])//5)+(sum(map(ord,self.tool))%3)*5
        if n not in self.plucks:self.plucks[n]=tone([(330*2**(n/12),.07)])
        if self.plucks[n]:self.plucks[n].play()
        self.pops.append([cell,0]);self.pops=self.pops[-40:]
    def remember(self):
        self.undo_stack.append(self.course.snapshot());self.undo_stack=self.undo_stack[-64:]
        self.redo_stack.clear()
    def forget_noop(self):
        """Drop the newest undo entry when a click changed nothing."""
        if self.undo_stack and self.undo_stack[-1]==self.course.snapshot():self.undo_stack.pop()
    def undo(self):
        if self.undo_stack:
            self.redo_stack.append(self.course.snapshot())
            self.course.restore(self.undo_stack.pop());self.status='Undo.'
            self.sel=None;self.clamp_scroll()
    def redo(self):
        if self.redo_stack:
            self.undo_stack.append(self.course.snapshot())
            self.course.restore(self.redo_stack.pop());self.status='Redo.'
            self.sel=None;self.clamp_scroll()
    def clamp_scroll(self):
        self.scroll=max(0,min(self.scroll,max(0,self.course.width-EDITOR_COLS)))
    def pan(self,n):
        self.scroll+=n;self.clamp_scroll()
    def new(self,template=False):
        self.remember();self.course=CourseBlueprint(template)
        self.scroll=0;self.sel=None;self.trail=[];self.filename=None;self.saved_snapshot=None;self.status=('Campaign layout copied.' if template else 'New blank course. Undo brings the old one back.')
    def change_theme(self,theme=None):
        self.remember();i=BUILDER_THEMES.index(self.course.theme)
        self.course.theme=theme or BUILDER_THEMES[(i+1)%len(BUILDER_THEMES)]
        self.status='Theme: '+THEMES[self.course.theme][0]
    def cycle(self,key):
        self.remember();q=self.course.settings
        if key=='night':q['night']=not q['night']
        elif key=='style':q['style']=ART_STYLES[(ART_STYLES.index(q['style'])+1)%len(ART_STYLES)]
        elif key=='timer':q['timer']=TIMER_CHOICES[(TIMER_CHOICES.index(q['timer'])+1)%len(TIMER_CHOICES)] if q['timer'] in TIMER_CHOICES else START_TIME
        elif key=='scroll':q['scroll']=(q['scroll']+1)%len(SCROLL_SPEEDS)
        elif key=='rule':q['rule']=(q['rule']+1)%len(CLEAR_RULES)
    def pointer(self,position):
        x,y,w,h=Camera.viewport(*screen.get_size(),EDITOR_W,EDITOR_H)
        px,py=position
        if not (x<=px<x+w and y<=py<y+h):return None
        return (math.floor((px-x)*EDITOR_W/w),math.floor((py-y)*EDITOR_H/h))
    def cell_at(self,pos):
        if pos is None:return None
        x,y=pos
        if not (EDITOR_LEFT<=x<EDITOR_LEFT+EDITOR_COLS*T and EDITOR_TOP<=y<EDITOR_TOP+15*T):return None
        cell=(self.scroll+(x-EDITOR_LEFT)//T,(y-EDITOR_TOP)//T)
        return cell if cell[0]<self.course.width else None
    def clear_cell(self,cell):
        """Empty one cell; a pipe always goes as a pair."""
        p=self.course;x,y=cell;kind=p.tiles.pop(cell,None)
        for layer in (p.enemies,p.mods,p.items,p.contents):layer.pop(cell,None)
        if kind=='pipeL' and p.tiles.get((x+1,y))=='pipeR':p.tiles.pop((x+1,y))
        if kind=='pipeR' and p.tiles.get((x-1,y))=='pipeL':p.tiles.pop((x-1,y));p.contents.pop((x-1,y),None)
    def modifies(self,cell,tool):
        """Would dropping this part change the thing already here?"""
        p=self.course
        if cell in p.enemies:return (tool in MOD_TOOLS and not (tool=='wings' and p.enemies[cell] in ('saw','stomper','fish'))) or tool=='mushroom'
        x,y=cell;k=p.tiles.get(cell)
        if k=='pipeR':k='pipeL'
        if k=='pipeL':return tool in PACKABLE
        return k in CONTENT_HOLDERS and (tool in ITEM_TOOLS or tool in PACKABLE)
    def apply(self,cell,tool):
        if cell is None:return
        x,y=cell;p=self.course
        if not (0<=x<p.width and 0<=y<15):return
        name=dict(BUILDER_TOOLS).get(tool,tool)
        if tool=='spawn':
            self.clear_cell(cell);p.spawn=cell
        elif tool=='goal':
            p.goal=x
        elif tool=='erase':
            self.clear_cell(cell)
        elif self.modifies(cell,tool):
            if cell in p.enemies:
                m='B' if tool in ('big','mushroom') else 'W';have=set(p.mods.get(cell,''))^{m}
                if have:p.mods[cell]=''.join(sorted(have))
                else:p.mods.pop(cell,None)
                self.status=f'{name}: modifier toggled at {x},{y}';return
            at=(x-1,y) if p.tiles[cell]=='pipeR' else cell
            p.contents[at]=ITEM_TOOLS.get(tool,tool);self.status=f'{name} hidden inside at {x},{y}';return
        elif tool in MOD_TOOLS:
            self.status=f'Drop {name} onto an enemy.';return
        elif tool=='pipe':
            if x+1>=p.width or p.spawn in (cell,(x+1,y)):return
            # Clear old pipe partners before installing a new pair.
            for pt in (cell,(x+1,y)):self.clear_cell(pt)
            p.tiles[cell]='pipeL';p.tiles[x+1,y]='pipeR'
        elif cell==p.spawn or tool in ('select','stamp'):return
        else:
            self.clear_cell(cell)
            if tool in ENEMY_TOOLS:p.enemies[cell]=tool
            elif tool in ITEM_TOOLS:p.items[cell]=ITEM_TOOLS[tool]
            else:p.tiles[cell]=tool
            if tool=='door' and y and not any((x,y-1) in q for q in self.layers()) and (x,y-1)!=p.spawn:p.tiles[x,y-1]='door'
        self.status=f'{name} at {x},{y}'
    def stroke(self,cell,tool):
        if cell is None:return
        # Fill skipped grid cells during fast drags, without adding extra undo entries.
        if self.last_cell is not None:
            if cell==self.last_cell or tool in MOD_TOOLS:return
            a,b=self.last_cell;dx=cell[0]-a;dy=cell[1]-b;n=max(abs(dx),abs(dy),1)
            for j in range(1,n+1):
                q=(round(a+dx*j/n),round(b+dy*j/n))
                # A pipe is two wide, so a sideways drag lays one every other cell.
                if tool!='pipe' or self.course.tiles.get(q)!='pipeR':self.apply(q,tool)
        else:self.apply(cell,tool)
        self.last_cell=cell;self.pluck(cell)
    # ---- grabbing, selecting and stamping -------------------------------------
    def layers(self):
        p=self.course;return (p.tiles,p.enemies,p.mods,p.items,p.contents)
    def lift(self,cells,origin,remove=True):
        """Copy (and optionally remove) parts as offsets from origin."""
        p=self.course;cells=set(cells)
        for x,y in tuple(cells):
            k=p.tiles.get((x,y))
            if k in ('pipeL','pipeR'):cells.add((x+1,y) if k=='pipeL' else (x-1,y))
        clip=[(c[0]-origin[0],c[1]-origin[1],i,layer[c]) for c in sorted(cells) for i,layer in enumerate(self.layers()) if c in layer]
        if remove:
            for c in cells:self.clear_cell(c)
        return clip
    def drop(self,clip,origin):
        """Place a clip. Refuses as a whole if a part would not fit."""
        p=self.course;at=lambda q:(origin[0]+q[0],origin[1]+q[1])
        if any(not (0<=at(q)[0]<p.width and 0<=at(q)[1]<15) or at(q)==p.spawn for q in clip):return False
        for c in {at(q) for q in clip}:self.clear_cell(c)
        for q in clip:self.layers()[q[2]][at(q)]=q[3]
        return True
    def begin_grab(self,cell):
        p=self.course
        if cell==p.spawn:self.grab={'kind':'spawn','from':cell};return True
        if cell[0]==p.goal and cell[1] in (1,2,3) and cell not in p.tiles:self.grab={'kind':'goal','from':cell};return True
        if any(cell in layer for layer in self.layers()) and p.tiles.get(cell)!='ground':
            self.grab={'kind':'clip','from':cell,'clip':self.lift([cell],cell)};return True
        return False
    def end_grab(self,cell):
        g=self.grab;self.grab=None;target=cell or g['from']
        if g['kind']=='spawn':
            if target!=g['from']:self.apply(target,'spawn')
        elif g['kind']=='goal':self.apply(target,'goal')
        elif not self.drop(g['clip'],target):
            self.drop(g['clip'],g['from']);self.status='That does not fit there.';target=g['from']
        if self.sel and 'sel' in g:
            dx,dy=target[0]-g['from'][0],target[1]-g['from'][1];a,b,c,d=self.sel;self.sel=(a+dx,b+dy,c+dx,d+dy)
        if target!=g['from']:self.pluck(target);self.status='Moved.'
        self.forget_noop()
    def sel_cells(self):
        if not self.sel:return []
        a,b,c,d=self.sel;return [(x,y) for x in range(a,c+1) for y in range(b,d+1)]
    def copy(self,cut=False):
        if not self.sel:self.tool='select';self.status='Drag a box around parts first.';return
        if cut:self.remember()
        self.clip=self.lift(self.sel_cells(),self.sel[:2],cut)
        if cut:self.sel=None
        if self.clip:self.tool='stamp';self.status='Click to stamp the copy. Right-click erases.'
        else:self.status='Nothing in the box.'
    # ---- playing -----------------------------------------------------------------
    def drop_point(self):
        """None if Start is on screen, else the first open floor in view."""
        p=self.course
        if self.scroll<=p.spawn[0]<self.scroll+EDITOR_COLS:return None
        for x in range(self.scroll+3,min(p.width,self.scroll+EDITOR_COLS)):
            for y in range(13,0,-1):
                if (x,y) in p.tiles and p.tiles[x,y] not in ('coin','lava','spike','check') and (x,y-1) not in p.tiles and (x,y-1) not in p.enemies:return (x,y-1)
        return None
    def play(self,engine,three=False):
        if self.course.goal<=self.course.spawn[0]:
            self.status='Place the goal to the right of the start.';return
        if self.course.spawn in self.course.tiles:
            self.status='Erase the block at the starting position.';return
        if self.grab:self.end_grab(None)
        self.drag=None;self.last_cell=None;self.marquee=None;self.picker=False
        engine.set_scene(Play3DScene(editor=self) if three else EditorPlayScene(self,self.drop_point()))
    def dirty(self):
        return self.saved_snapshot is None or self.course.snapshot()!=self.saved_snapshot
    def save_path(self,path,overwrite=False):
        try:
            path=save_kengine(self.course,path,overwrite)
            self.filename=str(path);self.saved_snapshot=self.course.snapshot()
            self.status='Saved: '+path.name
            return True
        except (OSError,ValueError,TypeError) as ex:
            self.status='Save failed: '+str(ex)[:90];return False
    def open_path(self,path):
        try:q=load_kengine(path)
        except (OSError,ValueError,TypeError,UnicodeError,RecursionError) as ex:
            self.status='Open failed: '+str(ex)[:90];return False
        # Swap only after full validation; opening can be undone.
        self.remember();self.course=q;self.filename=str(path);self.saved_snapshot=self.course.snapshot()
        self.scroll=0;self.sel=None;self.trail=[];self.clamp_scroll();self.status='Opened: '+Path(path).name;return True
    def file_dialog(self,mode):
        self.drag=None;self.last_cell=None
        root=None
        try:
            # Tk and SDL cannot share a process on macOS, so use the built-in prompt.
            if sys.platform=='darwin':raise RuntimeError('native dialog unavailable')
            import tkinter as tk
            from tkinter import filedialog
            root=tk.Tk();root.withdraw()
            try:root.attributes('-topmost',True)
            except tk.TclError:pass
            if mode=='save':
                name=filedialog.asksaveasfilename(parent=root,title=f'{ENGINE} - Save course as .kengine',
                    defaultextension='.kengine',initialfile=Path(self.filename).name if self.filename else 'my_course.kengine',
                    filetypes=[('KENGINE course','*.kengine')],confirmoverwrite=True)
            else:name=filedialog.askopenfilename(parent=root,title=f'{ENGINE} - Open .kengine course',
                    filetypes=[('KENGINE course','*.kengine')])
            if name:
                # Native save-as dialog explicitly confirms overwrite.
                (self.save_path(name,Path(name).suffix.lower()=='.kengine') if mode=='save' else self.open_path(name))
            else:self.status='File dialog cancelled.'
        except Exception:
            # Pygame-only fallback when Tk is absent or desktop dialogs fail.
            self.prompt={'mode':mode,'text':self.filename or ('my_course.kengine' if mode=='save' else ''),'confirm':False}
            pg.key.start_text_input()
        finally:
            if root is not None:
                try:root.destroy()
                except Exception:pass
    def handle_prompt(self,e):
        p=self.prompt
        if e.type==pg.TEXTINPUT:
            p['text']=(p['text']+e.text)[:1024];p['confirm']=False
        if e.type!=pg.KEYDOWN:return
        if e.key==pg.K_ESCAPE:
            self.prompt=None;pg.key.stop_text_input();self.status='File dialog cancelled.'
        elif e.key==pg.K_BACKSPACE:p['text']=p['text'][:-1];p['confirm']=False
        elif e.key==pg.K_a and getattr(e,'mod',0)&(pg.KMOD_CTRL|pg.KMOD_META):p['text']='';p['confirm']=False
        elif e.key==pg.K_RETURN and p['text'].strip():
            filename=p['text'].strip()
            if p['mode']=='save':
                path=Path(filename).expanduser()
                if path.suffix.lower()!='.kengine':path=path.with_name(path.name+'.kengine')
                if path.exists() and not p['confirm']:
                    p['confirm']=True;return
                ok=self.save_path(path,p['confirm'])
            else:ok=self.open_path(filename)
            if ok:self.prompt=None;pg.key.stop_text_input()
    def button(self,key,engine):
        if key=='menu':engine.set_scene(TitleScene())
        elif key=='play':self.play(engine)
        elif key=='play3d':self.play(engine,True)
        elif key=='save':self.file_dialog('save')
        elif key=='open':self.file_dialog('open')
        elif key=='undo':self.undo()
        elif key=='redo':self.redo()
        elif key=='new':self.new()
        elif key=='template':self.new(True)
        elif key=='theme':self.picker=not self.picker
        elif key in ('night','style','timer','scroll','rule'):self.cycle(key)
        elif key=='trail':self.show_trail=not self.show_trail
        elif key=='grid':self.show_grid=not self.show_grid
        elif key=='select':self.tool='select';self.sel=None
        elif key=='copy':self.copy()
        elif key=='erase':self.tool='erase'
    def button_at(self,pos):
        x,y=pos
        if EDITOR_TOP<=y<EDITOR_TOP+15*T:
            if x<EDITOR_LEFT:
                i=(y-EDITOR_TOP)//30
                if i<len(self.LEFT_BUTTONS):return self.LEFT_BUTTONS[i]
            elif x>=EDITOR_W-40:
                i=(y-EDITOR_TOP)//24
                if i<len(self.RIGHT_BUTTONS):return self.RIGHT_BUTTONS[i]
        if y>=292:
            if x<72:return ('play','PLAY','Play from here (F5)')
            if x>=EDITOR_W-72:return ('play3d','PLAY 3D','Play this course in 3D (F6)')
        return None
    @staticmethod
    def theme_slot(i):return pg.Rect(EDITOR_LEFT+20+(i%5)*105,EDITOR_TOP+34+(i//5)*66,98,60)
    def handle(self,e,engine):
        global menu_page
        if self.prompt is not None:self.handle_prompt(e);return
        if e.type==pg.KEYDOWN:
            mod=getattr(e,'mod',0);ctrl=mod&(pg.KMOD_CTRL|pg.KMOD_META)
            if e.key==pg.K_ESCAPE:
                if self.picker or self.sel or self.tool=='stamp':
                    self.picker=False;self.sel=None
                    if self.tool=='stamp':self.tool='select'
                else:menu_page='home';engine.set_scene(TitleScene())
            elif e.key==pg.K_F5 or e.key==pg.K_RETURN:self.play(engine)
            elif e.key==pg.K_F6:self.play(engine,True)
            elif ctrl and self.grab is None and self.drag is None:
                if e.key==pg.K_z:self.redo() if mod&pg.KMOD_SHIFT else self.undo()
                elif e.key==pg.K_y:self.redo()
                elif e.key==pg.K_n:self.new()
                elif e.key==pg.K_s:self.file_dialog('save')
                elif e.key==pg.K_o:self.file_dialog('open')
                elif e.key==pg.K_c:self.copy()
                elif e.key==pg.K_x:self.copy(True)
                elif e.key==pg.K_v and self.clip:self.tool='stamp'
            elif ctrl:pass
            elif e.key in (pg.K_DELETE,pg.K_BACKSPACE) and self.sel:
                self.remember()
                for c in self.sel_cells():self.clear_cell(c)
                self.sel=None;self.status='Selection erased.'
            elif e.key==pg.K_LEFT:self.pan(-4)
            elif e.key==pg.K_RIGHT:self.pan(4)
            elif e.key==pg.K_PAGEUP:self.pan(-EDITOR_COLS)
            elif e.key==pg.K_PAGEDOWN:self.pan(EDITOR_COLS)
            elif e.key==pg.K_TAB:self.page=(self.page+1)%len(PART_PAGES)
            elif e.key==pg.K_e:self.tool='erase'
            elif pg.K_1<=e.key<=pg.K_9:
                parts=PART_PAGES[self.page][1];i=e.key-pg.K_1
                if i<len(parts):self.tool=parts[i][0]
            return
        if e.type==pg.MOUSEWHEEL:self.pan(-e.y*4+e.x*4);return
        if e.type==pg.MOUSEBUTTONUP:
            # Only the button that began an action may finish it.
            if e.button==2:self.pan_from=None;return
            cell=self.cell_at(self.pointer(e.pos))
            if e.button==1 and self.grab:self.end_grab(cell)
            if e.button==1 and self.marquee:
                a=self.marquee;b=self.last_cell or a;self.marquee=None
                self.sel=(min(a[0],b[0]),min(a[1],b[1]),max(a[0],b[0]),max(a[1],b[1]));self.status='Drag the box to move it, or press COPY.'
            if self.drag:self.forget_noop()
            self.drag=None;self.last_cell=None;return
        if e.type not in (pg.MOUSEBUTTONDOWN,pg.MOUSEMOTION):return
        pos=self.pointer(e.pos);self.hover=pos
        if pos is None:
            if not self.marquee:self.last_cell=None
            return
        x,y=pos;cell=self.cell_at(pos)
        if e.type==pg.MOUSEBUTTONDOWN:
            if e.button in (4,5):return  # the MOUSEWHEEL event already scrolled
            if e.button==2:self.pan_from=(x,self.scroll);return
            if self.drag or self.grab or self.marquee:return
            if self.picker:
                for i,theme in enumerate(BUILDER_THEMES):
                    if self.theme_slot(i).collidepoint(pos):self.change_theme(theme)
                self.picker=False;return
            if e.button==1 and cell is None:
                if y<13:
                    if x//84<len(PART_PAGES):self.page=x//84
                elif y<EDITOR_TOP-2:
                    parts=PART_PAGES[self.page][1];n=(x-4)//52
                    if 0<=n<len(parts):self.tool=parts[n][0];self.status='Part: '+parts[n][1]
                elif 90<=x<550 and 292<=y<306:
                    self.scroll=int((x-90)*self.course.width/460)-EDITOR_COLS//2;self.clamp_scroll();self.drag='map'
                else:
                    b=self.button_at(pos)
                    if b:self.button(b[0],engine)
                return
            if cell is None or e.button not in (1,3):return
            self.last_cell=None
            if e.button==3:self.remember();self.drag='erase';self.stroke(cell,'erase')
            elif self.tool=='select':
                if self.sel and cell in self.sel_cells():
                    self.remember();self.grab={'kind':'clip','from':cell,'clip':self.lift(self.sel_cells(),cell),'sel':True}
                else:self.sel=None;self.marquee=cell;self.last_cell=cell
            elif self.tool=='stamp':
                self.remember()
                if self.clip and self.drop(self.clip,cell):self.pluck(cell)
                else:self.status='The stamp does not fit there.'
                self.forget_noop()
            else:
                self.remember()
                if self.tool!='erase' and not self.modifies(cell,self.tool) and self.begin_grab(cell):return
                self.drag=self.tool;self.stroke(cell,self.drag)
        elif self.pan_from:self.scroll=self.pan_from[1]-(x-self.pan_from[0])//T;self.clamp_scroll()
        elif self.drag=='map':self.scroll=int((x-90)*self.course.width/460)-EDITOR_COLS//2;self.clamp_scroll()
        elif self.marquee:self.last_cell=cell or self.last_cell
        elif self.drag:
            if cell:self.stroke(cell,self.drag)
            else:self.last_cell=None
    def label(self,target,label,x,y,color=(245,248,232),small=False):
        target.blit((self.ui_small if small else self.ui_font).render(str(label),False,color),(x,y))
    def icon(self,tool):
        if tool in ENEMY_TOOLS:
            im=enemy_art(tool,self.tick//2,False,self.course.theme)
            return pg.transform.scale(im,(16,15)) if tool=='bowser' else im
        if tool in ITEM_TOOLS:return styled(ITEM_ART[ITEM_TOOLS[tool]])
        if tool in ITEM_ART and tool not in ('star','life','coin'):return styled(ITEM_ART[tool])
        if tool=='spawn':return styled(mario)
        if tool in ('erase','select','stamp','goal','big','wings'):
            if tool not in EDITOR_ICONS:
                EDITOR_ICONS[tool]={'erase':lambda:paint(16,16,[shape((248,93,104),[(2,10),(9,3),(14,8),(7,15)]),shape((255,235,220),[(2,10),(5,7),(10,12),(7,15)])]),
                 'select':lambda:paint(16,16,[line((60,120,230),[(2+12*(i%10)/9 if i<20 else (2 if i<30 else 14),(2 if i<10 else 14) if i<20 else 2+12*(i%10)/9) for i in range(0,40,2)],1.6)],None),
                 'stamp':lambda:paint(16,16,[blob((214,150,80),8,4.5,3,3),shape((170,104,50),[(6.6,6),(9.4,6),(9.8,11),(6.2,11)]),shape((226,74,90),[(2.5,11),(13.5,11),(13.5,14),(2.5,14)])]),
                 'goal':lambda:paint(16,16,[line((246,245,215),sweep(4,2,4,14,0),1.8),shape((255,196,50),[(5+9*i/12,3+S1(i*.55)) for i in range(13)]+[(14-9*i/12,9+S1((12-i)*.55)) for i in range(13)],False)]),
                 'big':lambda:paint(16,16,[shape((255,150,50),[(8,1.6),(14,8),(10.4,8),(10.4,14),(5.6,14),(5.6,8),(2,8)],False)]),
                 'wings':lambda:paint(16,16,[blob((255,255,255),7,6,5.4,2.8,(3,.18,0)),blob((226,236,255),9,10,4.4,2.2)],(110,130,170))}[tool]()
            return EDITOR_ICONS[tool]
        return tile_art('pipeL' if tool=='pipe' else tool,self.course.theme,self.tick//10)
    def setting_text(self,key):
        q=self.course.settings
        return {'theme':THEMES[self.course.theme][0][:6],'night':'NIGHT' if q['night'] else 'DAY','style':q['style'],'timer':str(q['timer']),
            'scroll':SCROLL_SPEEDS[q['scroll']][0],'rule':CLEAR_RULES[q['rule']][0],'trail':'ON' if self.show_trail else 'OFF','grid':'ON' if self.show_grid else 'OFF'}[key]
    def draw(self,target=None):
        t=self.surface;p=self.course;self.tick+=1;tick=self.tick
        yellow,cream,brown=(255,208,56),(255,250,226),(92,54,20)
        t.fill(yellow)
        # Faint sine weave behind the maker's controls.
        for y in range(0,EDITOR_H,12):
            pts=[(x,y+3*S1(x*.05+y)) for x in range(0,EDITOR_W+1,16)];pg.draw.lines(t,(255,218,92),False,pts,3)
        set_look(p.settings['style'],p.settings['night'])
        for i,(name,_) in enumerate(PART_PAGES):
            on=i==self.page;pg.draw.rect(t,cream if on else (226,150,40),(i*84+4,1,80,14 if on else 12),border_top_left_radius=4,border_top_right_radius=4)
            self.label(t,name,i*84+44-len(name)*3,4,brown if on else cream)
        pg.draw.rect(t,cream,(0,13,EDITOR_W,33))
        for i,(tool,label) in enumerate(PART_PAGES[self.page][1]):
            x=4+i*52;on=tool==self.tool
            pg.draw.rect(t,(255,226,120) if on else (244,232,196),(x,15,50,29),border_radius=6)
            if on:pg.draw.rect(t,(236,92,28),(x,15,50,29),2,border_radius=6)
            im=self.icon(tool);t.blit(im,(x+25-im.get_width()//2,17+(16-im.get_height())//2-(int(2*abs(S1(tick*.12))) if on else 0)))
            self.label(t,label,x+25-len(label)*3,35,brown)
        im=self.icon(self.tool);t.blit(pg.transform.scale(im,(im.get_width()*2,im.get_height()*2)),(590,14))
        self.label(t,dict(BUILDER_TOOLS)[self.tool],510,26,brown)
        # Course window
        area=pg.Rect(EDITOR_LEFT,EDITOR_TOP,EDITOR_COLS*T,15*T);t.set_clip(area)
        sky=backdrop(p.theme);off=(self.scroll*T//4)%W
        for x in range(-off,area.width,W):t.blit(sky,(area.x+x,area.y))
        X=lambda c:EDITOR_LEFT+(c-self.scroll)*T
        Y=lambda c:EDITOR_TOP+c*T
        if self.show_grid:
            for x in range(EDITOR_COLS+1):pg.draw.line(t,mix(t.get_at((area.x+min(area.width-1,x*T),area.y+60))[:3],(255,255,255),.22),(area.x+x*T,area.y),(area.x+x*T,area.bottom))
            for y in range(16):pg.draw.line(t,mix(t.get_at((area.x+3,min(area.bottom-1,area.y+y*T)))[:3],(255,255,255),.22),(area.x,area.y+y*T),(area.right,area.y+y*T))
        draw=lambda c,im:t.blit(im,(X(c[0])+(16-im.get_width())//2,Y(c[1])+16-im.get_height()))
        for x in range(self.scroll,self.scroll+EDITOR_COLS):
            for y in range(15):
                c=(x,y)
                if c in p.tiles:t.blit(tile_art(tile_face(p.tiles,x,y),p.theme,tick//10),(X(x),Y(y)))
                if c in p.contents:
                    im=self.icon(p.contents[c]) if p.contents[c] in ENEMY_TOOLS else styled(ITEM_ART[p.contents[c]])
                    pg.draw.circle(t,cream,(X(x)+(16 if p.tiles.get(c)=='pipeL' else 8),Y(y)+8),6);t.blit(pg.transform.scale(im,(9,9)),(X(x)+(12 if p.tiles.get(c)=='pipeL' else 4),Y(y)+4))
        for c,k in p.items.items():
            if -1<=c[0]-self.scroll<=EDITOR_COLS:draw(c,styled(ITEM_ART[k]))
        for c,k in p.enemies.items():
            if -2<=c[0]-self.scroll<=EDITOR_COLS:
                m=p.mods.get(c,'');im=enemy_art(k,tick//2,False,p.theme,'B' in m)
                x=X(c[0])+(16 if 'B' in m else 8)-im.get_width()//2;y=Y(c[1])+16-im.get_height()-(int(2+2*S1(tick*.08)) if 'W' in m else 0)
                if 'W' in m:t.blit(WINGS[(tick//8)%2],(x+im.get_width()//2,y-5))
                t.blit(im,(x,y))
        for c,k in p.tiles.items():
            if k=='firebar' and -3<=c[0]-self.scroll<=EDITOR_COLS+2:
                for j in range(1,5):t.blit(EMBER,(X(c[0])+4+C1(tick*.035)*j*8,Y(c[1])+4+S1(tick*.035)*j*8))
        if -5<=p.goal-self.scroll<=EDITOR_COLS+1:draw_goal(t.subsurface(area),(p.goal-self.scroll)*T,tick,p.theme)
        x,y=X(p.spawn[0]),Y(p.spawn[1]);t.blit(styled(mario),(x,y));pg.draw.rect(t,(39,211,98),(x,y,T,T),1)
        outlined(t,'START',x-7,y-11,(190,255,190));outlined(t,'GOAL',X(p.goal)-6,EDITOR_TOP+30,(255,236,120))
        if self.show_trail:
            for i,(x,y,power,left) in enumerate(self.trail):
                x=EDITOR_LEFT+int(x)-2-self.scroll*T
                if area.x-16<x<area.right:
                    im=NES_FRAMES[power,False][left][i%3];im.set_alpha(110);t.blit(im,(x,EDITOR_TOP+int(y)));im.set_alpha(255)
        for q in self.pops:
            q[1]+=1;r=4+16*S1(math.pi/2*q[1]/12);pg.draw.circle(t,(255,255,255),(X(q[0][0])+8,Y(q[0][1])+8),r,max(1,3-q[1]//4))
        self.pops=[q for q in self.pops if q[1]<12]
        hover=self.cell_at(self.hover)
        clip,at=(self.grab.get('clip'),hover or self.grab['from']) if self.grab else (self.clip,hover) if self.tool=='stamp' else (None,None)
        if clip and at:
            for dx,dy,layer,k in clip:
                if layer in (2,4):continue
                im=tile_art(k,p.theme) if layer==0 else self.icon(k) if layer==1 else styled(ITEM_ART[k])
                x,y=X(at[0]+dx),Y(at[1]+dy)+int(2*S1(tick*.15));t.blit(im,(x,y));pg.draw.rect(t,(255,255,255),(x,y,T,T),1)
        elif self.grab and hover:t.blit(mario if self.grab['kind']=='spawn' else self.icon('goal'),(X(hover[0]),Y(hover[1])))
        elif hover and not self.picker:
            if self.tool not in ('erase','select','stamp') and hover not in p.tiles and not self.drag:
                ghost=self.icon(self.tool).copy();ghost.set_alpha(130);draw(hover,ghost)
            pg.draw.rect(t,(255,92,92) if 'erase' in (self.tool,self.drag) else (255,245,100),(X(hover[0]),Y(hover[1]),T,T),2)
        box=self.sel
        if self.marquee:
            a,b=self.marquee,self.last_cell or self.marquee;box=(min(a[0],b[0]),min(a[1],b[1]),max(a[0],b[0]),max(a[1],b[1]))
        if box and not self.grab:
            r=pg.Rect(X(box[0]),Y(box[1]),(box[2]-box[0]+1)*T,(box[3]-box[1]+1)*T)
            pg.draw.rect(t,(255,255,255) if S1(tick*.2)>0 else (60,120,230),r,2)
        t.set_clip(None);pg.draw.rect(t,brown,area.inflate(2,2),1)
        # Side buttons
        for bar,x,h in ((self.LEFT_BUTTONS,1,30),(self.RIGHT_BUTTONS,EDITOR_W-39,24)):
            for i,(key,label,_) in enumerate(bar):
                y=EDITOR_TOP+i*h;on=key==self.tool or (key=='theme' and self.picker)
                pg.draw.rect(t,(236,92,28) if on else cream,(x,y+1,38,h-3),border_radius=5)
                color=cream if on else brown
                if h==30:
                    self.label(t,label,x+19-len(label)*3,y+5,color);v=self.setting_text(key);self.label(t,v,x+19-len(v)*3,y+17,cream if on else (206,84,24))
                else:self.label(t,label,x+19-len(label)*3,y+8,color)
        # Play buttons, minimap and status
        for x,c,label,sub in ((4,(36,160,92),'PLAY','F5'),(EDITOR_W-70,(44,110,214),'3D','F6')):
            r=pg.Rect(x,294,66,60);pg.draw.rect(t,lit(c,-.4),r.move(0,3),border_radius=12);pg.draw.rect(t,c,r,border_radius=12)
            pg.draw.polygon(t,(255,255,255),[(x+24,302),(x+46+2*S1(tick*.1),314),(x+24,326)])
            f=self.ui_font.render(label,False,(255,255,255));t.blit(f,(x+33-f.get_width()//2,332));self.label(t,sub,x+27,343,lit(c,.6))
        pg.draw.rect(t,(24,34,56),(90,292,460,14))
        for (x,y),k in p.tiles.items():
            t.fill((255,214,70) if k in ('?','M','star','life','coin') else (104,205,92) if k=='ground' else (196,150,110),(90+int(x*460/p.width),292+int(y*14/15),2,1))
        for x,y in p.enemies:t.fill((255,84,120),(90+int(x*460/p.width),291+int(y*14/15),2,2))
        for x,c in ((p.spawn[0],(90,255,130)),(p.goal,(255,236,120))):t.fill(c,(90+int(x*460/p.width),292,2,14))
        pg.draw.rect(t,(255,255,255),(90+int(self.scroll*460/p.width),291,max(4,int(EDITOR_COLS*460/p.width)),16),2)
        flags=('SAVED' if not self.dirty() else 'UNSAVED')+('  |  CLEARED!' if self.cleared is not None and self.cleared==p.snapshot() else '')
        self.label(t,f'{ENGINE}  |  COL {self.scroll+1}-{min(p.width,self.scroll+EDITOR_COLS)}/{p.width}  |  {flags}',92,312,brown)
        tip=self.button_at(self.hover) if self.hover else None
        self.label(t,(f'{tip[1]}: {tip[2]}' if tip else self.status)[:76],92,325,(180,60,16))
        self.label(t,'LEFT PLACE/MOVE  RIGHT ERASE  WHEEL SCROLL  TAB PAGE  1-9 PART',92,338,(150,98,40))
        self.label(t,CREDIT,92,349,(190,136,60))
        if self.picker:
            pg.draw.rect(t,cream,area.inflate(-8,-2),border_radius=10);pg.draw.rect(t,(236,92,28),area.inflate(-8,-2),2,border_radius=10)
            self.label(t,'PICK A COURSE THEME',EDITOR_LEFT+22,EDITOR_TOP+14,brown)
            for i,theme in enumerate(BUILDER_THEMES):
                r=self.theme_slot(i);key='thumb',theme,look_key()
                if key not in TILE_CACHE:TILE_CACHE[key]=pg.transform.smoothscale(backdrop(theme).subsurface((0,60,256,130)),(94,46))
                t.blit(TILE_CACHE[key],(r.x+2,r.y+2));pg.draw.rect(t,(236,92,28) if theme==p.theme else brown,r,2,border_radius=3)
                self.label(t,THEMES[theme][0]+(' *' if theme in OWN_THEMES else ''),r.x+5,r.y+50,brown)
            self.label(t,'* = NEW KOOPA ENGINE THEME',EDITOR_LEFT+350,EDITOR_TOP+200,(206,84,24))
        if self.prompt:
            r=pg.Rect(46,113,548,120)
            pg.draw.rect(t,(25,40,56),r,border_radius=8)
            pg.draw.rect(t,(255,211,84),r,2,border_radius=8)
            self.label(t,(f'{ENGINE} - Save As .kengine' if self.prompt['mode']=='save' else f'{ENGINE} - Open .kengine'),58,125)
            pg.draw.rect(t,(238,244,246),(58,151,524,27),border_radius=4)
            self.label(t,self.prompt['text'][-84:],64,161,(32,43,52))
            self.label(t,('File exists! ENTER again to replace.' if self.prompt['confirm'] else 'Enter a path. ENTER to confirm | ESC to cancel | Ctrl+A clear'),58,187,(255,229,127),True)
            self.label(t,self.status[:86],58,206,(222,237,247),True)
        return t
EDITOR_ICONS={}

class Module:
    name='Module'
    def __init__(self,engine):self.engine=engine
    def shutdown(self):pass

class InputSystem(Module):
    name='Input'
    def __init__(self,engine):
        super().__init__(engine);self.clear()
    def clear(self):self.edges=[False]*4
    def handle(self,event):
        global music_enabled,menu_index,menu_page,selected_world,selected_stage,HUD_STYLE
        e=event;engine=self.engine
        if e.type==pg.QUIT:engine.running=False;return
        if e.type==getattr(pg,'WINDOWFOCUSLOST',-1):
            self.clear()
            if isinstance(engine.scene,EditorScene):
                if engine.scene.grab:engine.scene.end_grab(None)
                engine.scene.drag=engine.scene.marquee=engine.scene.pan_from=None;engine.scene.last_cell=None
            return
        if isinstance(engine.scene,EditorScene):
            engine.scene.handle(e,engine);return
        if e.type!=pg.KEYDOWN:return
        key=e.key
        if key==pg.K_m:
            music_enabled=not music_enabled;return
        if key==pg.K_F2:
            HUD_STYLE='beta' if HUD_STYLE=='maker' else 'maker';return
        if isinstance(engine.scene,TitleScene):
            if key==pg.K_ESCAPE:
                if menu_page!='home':menu_page='home'
                else:engine.running=False
            elif menu_page=='home':
                if key==pg.K_UP:menu_index=(menu_index-1)%len(menu_options)
                elif key==pg.K_DOWN:menu_index=(menu_index+1)%len(menu_options)
                elif key==pg.K_RETURN:
                    if menu_index in (0,1,2):
                        engine.set_scene(PlayScene(('solo','multi','boo')[menu_index]))
                    elif menu_index==3:engine.set_scene(Play3DScene())
                    elif menu_index==4:
                        if engine.editor is None:engine.editor=EditorScene()
                        engine.set_scene(engine.editor)
                    elif menu_index==5:menu_page='world'
                    elif menu_index==6:menu_page='help'
                    else:engine.running=False
            elif menu_page=='world':
                if key==pg.K_LEFT:selected_world=(selected_world-2)%8+1
                elif key==pg.K_RIGHT:selected_world=selected_world%8+1
                elif key==pg.K_UP:selected_stage=selected_stage%4+1
                elif key==pg.K_DOWN:selected_stage=(selected_stage-2)%4+1
                elif key==pg.K_RETURN:
                    engine.set_scene(PlayScene('solo',selected_world,selected_stage));menu_page='home'
            return
        if key==pg.K_ESCAPE:
            menu_page='home'
            engine.set_scene(getattr(engine.scene,'editor',None) or TitleScene())
            return
        if key in (pg.K_F5,pg.K_F6) and getattr(engine.scene,'editor',None):
            engine.set_scene(engine.scene.editor);return
        if key==pg.K_TAB and isinstance(engine.scene,Play3DScene):
            engine.scene.switch(1);return
        if key in (pg.K_z,pg.K_SPACE,pg.K_UP):self.edges[0]=True
        if key==pg.K_x:self.edges[1]=True
        if key in (pg.K_w,pg.K_f):self.edges[2]=True
        if key==pg.K_g:self.edges[3]=True
        if key==pg.K_RETURN:
            if isinstance(engine.scene,EditorPlayScene) and engine.scene.g.state=='win':
                engine.set_scene(engine.scene.editor)
            else:engine.scene.advance()
    def consume(self):
        r=tuple(self.edges);self.clear();return r

class PhysicsSystem(Module):
    name='Physics'
    def step(self,keys):
        scene=self.engine.scene
        if isinstance(scene,(PlayScene,Play3DScene)):
            scene.step(keys,self.engine.get_system('Input').consume())
        else:self.engine.get_system('Input').clear()

class AudioSource(Component):
    def __init__(self):
        super().__init__()
        self.clip=None
    def play(self,clip,fast=False):
        self.clip=clip
        music(clip,fast)
    def stop(self):
        self.clip=None;music(None)

class AudioSystem(Module):
    """Optional RAM-only sound module using the supplied synthesizer."""
    name='Audio'
    def __init__(self,engine):
        super().__init__(engine)
        self.listener=Actor('Main audio listener')
        self.source=self.listener.add_component(AudioSource())
    def update(self):
        name,fast=self.engine.scene.soundtrack()
        self.source.play(name,fast)
    def shutdown(self):self.source.stop()

class RenderSystem(Module):
    name='Render'
    def __init__(self,engine):
        super().__init__(engine)
        self.left=pg.Surface((W,H))
        self.right=pg.Surface((W,H))
        self.canvas=pg.Surface((W*2,H))
    def draw(self,present=True):
        scene=self.engine.scene
        if isinstance(scene,TitleScene):
            scene.draw(self.left);out=self.left
        elif isinstance(scene,EditorScene):
            out=scene.draw()
        elif isinstance(scene,Play3DScene):
            out=scene.draw()
        else:
            scene.renderers[0].draw(self.left)
            if scene.mode=='boo':scene.draw_ghost(self.left)
            if scene.mode=='multi':
                scene.renderers[1].draw(self.right)
                self.canvas.blit(self.left,(0,0));self.canvas.blit(self.right,(W,0))
                pg.draw.line(self.canvas,(255,255,255),(W,0),(W,H))
                out=self.canvas
            else:out=self.left
        if present:
            screen.fill((0,0,0));x,y,w,h=Camera.viewport(*screen.get_size(),*out.get_size())
            screen.blit(pg.transform.scale(out,(w,h)),(x,y));pg.display.flip()
        return out

class Engine:
    """Fixed-timestep module scheduler, based on Thunder's documented API model."""
    STEP=1/FAMICOM_HZ
    def __init__(self,with_audio=True):
        self.running=True;self.scene=TitleScene();self.editor=None
        self.modules={};self.accumulator=0.;self.simulation_steps=0
        for module in (InputSystem,PhysicsSystem,RenderSystem):
            self.add_module(module(self))
        if with_audio:self.add_module(AudioSystem(self))
    def add_module(self,module):self.modules[module.name]=module
    def get_system(self,name):return self.modules.get(name)
    def set_scene(self,scene):
        if hasattr(self.scene,'leave'):self.scene.leave()
        self.scene=scene;self.get_system('Input').clear()
        pg.display.set_caption(BUILDER_TITLE if isinstance(scene,EditorScene) else TITLE)
    def advance(self,elapsed,keys):
        # Simulate fixed Famicom-rate steps; cap long pauses to avoid a catch-up spiral.
        self.accumulator+=max(0.,min(.25,elapsed))
        count=0
        while self.accumulator+1e-10>=self.STEP:
            self.get_system('Physics').step(keys)
            self.accumulator-=self.STEP
            self.simulation_steps+=1;count+=1
        return count
    def run(self):
        try:
            last=due=time.perf_counter()
            while self.running:
                # Sleep close to the next Famicom frame, then settle on it exactly.
                due+=self.STEP;left=due-time.perf_counter()
                if left<-.1:due=time.perf_counter()
                if left>.003:pg.time.wait(int((left-.002)*1000))
                while time.perf_counter()<due:pass
                now=time.perf_counter();elapsed=now-last;last=now
                if abs(elapsed-self.STEP)<.004:elapsed=self.STEP
                for e in pg.event.get():self.get_system('Input').handle(e)
                if not self.running:break
                self.advance(elapsed,pg.key.get_pressed())
                audio=self.get_system('Audio')
                if audio:audio.update()
                self.get_system('Render').draw()
        finally:
            self.shutdown()
    def shutdown(self):
        for module in reversed(tuple(self.modules.values())):module.shutdown()
        pg.quit()

def selftest():
    """In-process smoke test, no game/resource files required."""
    class Keys:
        def __init__(self,*codes):self.codes=set(codes)
        def __getitem__(self,k):return k in self.codes
    e=Engine()
    try:
        assert FILES is False
        assert all(PLAYER_ART[p,t].get_size()==(16,30 if p else 16) for p in range(3) for t in (False,True))
        assert pg.image.tobytes(mario,'RGBA')!=pg.image.tobytes(luigi,'RGBA')
        assert pg.image.tobytes(ITEM_ART['mushroom'],'RGBA')!=pg.image.tobytes(ITEM_ART['life'],'RGBA')
        g=Game();g.tiles={(5,12):'pipeL',(6,12):'pipeR',(15,12):'pipeL',(16,12):'pipeR'}
        g.x=90.;g.y=177.;g.ground=True
        g.update(Keys(pg.K_DOWN),False,False)
        assert g.box().centerx==256 and g.box().bottom==192
        assert g.ground and g.vx==g.vy==0
        assert not g.try_pipe_warp(), 'Last pipe must not warp without an exit'

        assert MENU_LOGO.get_size() == (218, 98)
        assert MENU_LOGO.get_at((0, 0)).a < 255
        assert ENEMY_ART['goomba'][0][0].get_size()==(16,13)
        assert pg.image.tobytes(ENEMY_ART['goomba'][0][0],'RGBA') != pg.image.tobytes(UNDER_BLIP[0][0],'RGBA')
        assert all(im.get_size()==(16,16) for im in FLASH_OBJECTS.values())
        # Regression: falling onto a moving shell must stop it, not kill it.
        for direction in (-1, 1):
            g = Game()
            g.tiles.clear(); g.items.clear(); g.hazards.clear()
            g.theme = 'overworld'
            g.x, g.y = 100.0, 130.0
            g.vy = 3.0
            shell_enemy = [100.0 - direction * SHELL_SPEED, 160.0,
                           direction * SHELL_SPEED, 0.0, True, 'shell']
            g.enemies = [shell_enemy]
            g.update(Keys(), False, False)
            assert shell_enemy[2] == 0, 'Stomp must stop the moving shell'
            assert shell_enemy[4] is True, 'Moving shell must survive a stomp'
            assert g.vy == STOMP_BOUNCE and g.state == 'play', 'Player must bounce safely'
        assert e.get_system('Render').draw(False).get_size()==(W,H)
        e.set_scene(PlayScene('solo'))
        x=e.scene.g.x
        for _ in range(120):e.advance(1/120,Keys(pg.K_RIGHT))
        assert e.simulation_steps==60 and e.scene.g.x>x
        assert len(e.scene.actors)==2
        signatures=set()
        for world in range(1,9):
            for stage in range(1,5):
                e.set_scene(PlayScene('solo',world,stage))
                e.get_system('Render').draw(False)
                signatures.add((e.scene.g.theme,tuple(sorted(e.scene.g.tiles.items()))))
        assert len(signatures)==32
        e.set_scene(PlayScene('multi'))
        a,b=e.scene.g,e.scene.g2;ax,bx=a.x,b.x
        for _ in range(12):e.advance(1/60,Keys(pg.K_RIGHT))
        assert a.x>ax and b.x==bx
        ax,bx=a.x,b.x
        for _ in range(12):e.advance(1/60,Keys(pg.K_d))
        assert b.x>bx
        assert e.get_system('Render').draw(False).get_size()==(W*2,H)
        e.set_scene(PlayScene('boo'))
        e.advance(1/60,Keys())
        assert e.scene.boo>40 and e.scene.ghost.transform.x>40
        e.get_system('Render').draw(False)
        e.get_system('Audio').update()
        assert e.get_system('Audio').source.clip=='overworld'
        q=EditorScene();e.editor=q;e.set_scene(q)
        assert e.get_system('Render').draw(False).get_size()==(EDITOR_W,EDITOR_H)
        q.remember();q.apply((6,11),'?');q.apply((8,12),'goomba');q.apply((10,12),'pipe')
        assert q.course.tiles[(6,11)]=='?' and q.course.enemies[(8,12)]=='goomba'
        q.undo();assert (6,11) not in q.course.tiles and not q.course.enemies
        q.redo();assert q.course.tiles[(6,11)]=='?'
        snap=q.course.snapshot();q.play(e)
        assert isinstance(e.scene,EditorPlayScene)
        assert e.scene.g.tiles[(6,11)]=='?'
        e.scene.g.tiles[(6,11)]='used';e.scene.g.reset()
        assert e.scene.g.tiles[(6,11)]=='?' and q.course.snapshot()==snap
        e.get_system('Input').handle(pg.event.Event(pg.KEYDOWN,key=pg.K_ESCAPE))
        assert e.scene is q
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'test.kengine'
            assert q.save_path(path)
            assert load_kengine(path).snapshot()==q.course.snapshot()
            q.apply((30,10),'brick');assert q.dirty()
            assert q.open_path(path) and not q.dirty()
            # Maker parts, modifiers, contents and settings survive a v2 round trip.
            q.apply((40,9),'?');q.apply((40,9),'flower');q.apply((44,12),'koopa');q.apply((44,12),'wings');q.apply((44,12),'big')
            q.apply((46,8),'heart');q.apply((48,12),'spike');q.cycle('night');q.cycle('rule');q.change_theme('candy')
            assert q.course.contents[40,9]=='flower' and q.course.mods[44,12]=='BW' and q.course.items[46,8]=='life'
            assert q.save_path(path,True) and load_kengine(path).snapshot()==q.course.snapshot()
            old={k:v for k,v in encode_course(CourseBlueprint()).items() if k not in ('mods','items','contents','settings')};old['version']=1
            assert decode_course(old).settings==DEFAULT_SETTINGS
            bad=Path(tmp)/'invalid.kengine';bad.write_text('{"format":"KENGINE","version":99}')
            before=q.course.snapshot();assert not q.open_path(bad) and q.course.snapshot()==before
        # Regression: growing under a low ceiling must not push through it.
        g=Game();g.enemies=[];g.tiles={(x,13):'ground' for x in range(40)};g.tiles.update({(x,11):'step' for x in range(5,12)})
        g.x,g.y=120.,193.;g.ground=True;g.items=[[120.,192.,0,0,'mushroom']]
        for _ in range(5):g.update(Keys(),False,False)
        assert g.power==0 and g.pending==1 and g.y>=192
        for _ in range(90):g.update(Keys(pg.K_RIGHT),False,False)
        assert g.power==1 and g.box().bottom==208
        # Regression: no campaign enemy starts inside a block.
        for world in range(1,9):
            for stage in range(1,5):
                g=Game();g.world,g.stage=world,stage;g.reset();assert all(g.clear_at(g.ebox(q)) for q in g.enemies)
        # Every theme draws in 2D and 3D, by day and by night.
        three=Play3DScene()
        for i in range(2*len(THEMES)):
            assert three.g.w.stars and three.draw().get_size()==(V3_W,V3_H)
            three.g.update(Keys(pg.K_UP),i%3==0);three.switch(1)
        return 'PASS: Famicom clock, 13 themes, maker parts, 3D worlds, co-op, editor, KENGINE v1/v2, invalid-file rejection and bug regressions.'
    finally:e.shutdown()

if __name__=='__main__':
    if '--selftest' in sys.argv:print(selftest())
    else:Engine().run()

