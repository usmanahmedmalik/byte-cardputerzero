"""A small offline creature with time-based poses and gentle keyboard reactions."""
from dataclasses import dataclass
import math
import random


@dataclass(frozen=True)
class Pose:
    state: str = "idle"
    blink: bool = False
    look: float = 0
    bob: float = 0
    hop: float = 0
    squash: float = 1
    wave: float = 0
    lean: float = 0
    dangle: float = 0


class Companion:
    def __init__(self, seed=None):
        self.random = random.Random(seed)
        self.last_input = None
        self.pet_until = -1
        self.next_blink = None
        self.blink_until = -1
        self.context = None
        self.context_since = 0
        self.tilt = 0
        self.lifted = False
        self.pickup_until = -1
        self.setdown_at = -100

    def motion(self, now, frame):
        if not frame.available:
            self.tilt, self.lifted = 0, False
            self.pickup_until, self.setdown_at = -1, -100
            return
        previous = self.tilt
        self.tilt = max(-1,min(1,frame.tilt))
        self.lifted = frame.lifted
        if frame.event == "pickup":
            self.pickup_until = now+1.1
            self.setdown_at = -100
            self.interact(now)
        elif frame.event == "setdown":
            self.pickup_until = -1
            self.setdown_at = now
            self.interact(now)
        elif abs(self.tilt) > .12 and abs(self.tilt-previous) > .025:
            self.interact(now)

    def interact(self, now, pet=False):
        self.last_input = now
        if pet:
            self.pet_until = now + 2.8

    def sample(self, now, context="home", calm=False):
        if self.last_input is None:
            self.last_input = now
        if self.context != context:
            self.context, self.context_since = context, now
        if self.next_blink is None or now >= self.next_blink:
            if self.next_blink is not None:
                self.blink_until = now + .16
            self.next_blink = now + self.random.uniform(2.7, 6.2)
        idle = max(0, now-self.last_input)
        t = now-self.context_since
        state = "focusing" if context == "focus" else "tired" if context == "paused" else "celebrating" if context == "complete" else "curious" if context == "break" else "asleep" if idle >= 120 else "tired" if idle >= 75 else "curious" if int(idle//9)%3 == 1 else "idle"
        if calm and state in ("tired", "asleep"):
            state = "idle"
        if context == "home" and now < self.pet_until:
            state = "happy"
        elif context == "home" and not calm and now < self.pickup_until:
            state = "surprised"
        elif context == "home" and not calm and self.lifted:
            state = "curious"
        elif context == "home" and not calm and 0 <= now-self.setdown_at < 1.2:
            state = "settling"
        slow = state in ("focusing", "asleep", "tired")
        bob = math.sin(now*(1.4 if slow else 2.1))*(.6 if slow else 1.2)
        hop = max(0, math.sin(t*7))*8 if state == "celebrating" and t < 7 else 0
        squash = .84 if state == "asleep" else .94+.025*math.sin(now*4) if state == "happy" else 1+.012*math.sin(now*2.1)
        look = math.sin(now*.55)*2.2 if state == "curious" else math.sin(now*.22)*.8
        wave = .5+.5*math.sin(now*9) if state in ("happy", "celebrating") else 0
        quiet = .25 if calm or context in ("focus", "paused", "break") else 0 if context == "complete" else 1
        lean = -self.tilt*quiet
        dangle = float(self.lifted)*quiet
        if dangle:
            hop += 3*dangle
        settled = now-self.setdown_at
        if 0 <= settled < 1.2 and context != "complete":
            decay = math.exp(-settled*3)*quiet
            hop += max(0,math.sin(settled*9))*3*decay
            squash = 1-.06*math.cos(settled*9)*decay
        return Pose(state, now < self.blink_until, look, bob, hop, squash, wave,lean,dangle)


def shade(color, amount):
    color = color.lstrip("#")
    return tuple(max(0,min(255,int(int(color[i:i+2],16)*amount))) for i in (0,2,4))


def draw_creature(draw, ground=(160,140), scale=1, color="#88efb1", ink="#091713", pose=None, level=1):
    pose = pose or Pose()
    x, y = ground
    edge, belly = shade(color,.65), shade(color,1.08)
    stretch = 1/pose.squash
    def box(a,b,c,d):
        return (round(x+(a*stretch-b/110*pose.lean*8)*scale),round(y+b*scale*pose.squash-pose.hop*scale+pose.bob*scale),
                round(x+(c*stretch-d/110*pose.lean*8)*scale),round(y+d*scale*pose.squash-pose.hop*scale+pose.bob*scale))
    def point(a,b):
        return box(a,b,a,b)[:2]
    stroke=max(1,round(2*scale))
    draw.ellipse((round(x-46*scale),round(y-4*scale),round(x+46*scale),round(y+3*scale)),fill=shade(color,.22))
    # Stubby feet, little ears and rounded paws remain readable at native size.
    for a in (-33,8):
        draw.ellipse(box(a,-15,a+25,pose.dangle*6),fill=color,outline=edge,width=stroke)
    for a in (-37,19):
        draw.ellipse(box(a,-110,a+18,-85),fill=color,outline=edge,width=stroke)
    draw.ellipse(box(-62,-55,-40,-32),fill=color,outline=edge,width=stroke)
    wave=pose.wave*13
    draw.ellipse(box(40,-55-wave,62,-32-wave),fill=color,outline=edge,width=stroke)
    draw.ellipse(box(-51,-104,51,-7),fill=color,outline=edge,width=stroke)
    draw.ellipse(box(-30,-48,30,-17),fill=belly)
    draw.arc(box(-43,-94,43,-19),195,250,fill=shade(color,1.12),width=max(1,round(3*scale)))
    if level >= 3:
        draw.line((point(0,-102),point(0,-119)),fill=edge,width=stroke)
        draw.ellipse(box(-12,-123,0,-115),fill=color)
        draw.ellipse(box(0,-126,12,-118),fill=color)
        if level >= 6:
            draw.ellipse(box(-4,-126,4,-118),fill="#f6ca82")
    closed = pose.blink or pose.state in ("happy", "asleep", "celebrating")
    for center in (-20,20):
        center += pose.look
        if closed:
            if pose.state in ("happy", "celebrating") and not pose.blink:
                draw.arc(box(center-8,-78,center+8,-65),180,360,fill=ink,width=stroke)
            else:
                draw.line((point(center-7,-67),point(center+7,-67)),fill=ink,width=stroke)
        else:
            height=11 if pose.state=="tired" else 17 if pose.state=="focusing" else 23
            draw.rounded_rectangle(box(center-7,-69-height/2,center+7,-69+height/2),radius=max(1,round(6*scale)),fill=ink)
            draw.ellipse(box(center-4,-66-height/2,center,-62-height/2),fill="#effff1")
    for center in (-34,34):
        draw.ellipse(box(center-5,-61,center+5,-55),fill="#eaa4ab")
    if pose.state in ("asleep", "surprised"):
        draw.ellipse(box(-4,-55,4,-47),fill=ink)
    elif pose.state == "focusing":
        draw.line((point(-6,-51),point(6,-51)),fill=ink,width=stroke)
    else:
        draw.arc(box(-9,-58,9,-44),0,180,fill=ink,width=stroke)
    if pose.state in ("happy", "celebrating"):
        for a,b in ((-67,-85),(67,-94)):
            draw.line((point(a-3,b),point(a+3,b)),fill="#f6ca82",width=stroke)
            draw.line((point(a,b-3),point(a,b+3)),fill="#f6ca82",width=stroke)
