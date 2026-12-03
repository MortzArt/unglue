#!/usr/bin/env python3
"""
Generates every animation and picture of the Unglue app. Nothing is read from disk: each pixel is computed here,
so two runs give identical files.

    src/animations/unglue.anim   the little office worker of the front display, 72x16 at 25 fps
    src/images/back_*.png        the pictograms of the back display, 56x72, gray + alpha
    src/images/icon_source.png   16x16 RGBA, the pictogram the app icons are made from
    docs/img/*.png               the same pictograms in color for the web page, 4x, and the hero scene
    tools/sheets/*.png           everything enlarged, to look at without a bar (not committed)

Run it with the workspace's Python (3.14 + Pillow), from the app folder:

    ../../.tools/venv/bin/python tools/make_art.py

The .anim file is packed with the firmware's own encoder (scripts/seq2anim.py). FIRMWARE points at a copy of
busybar-firmware; without it the copy in <workspace>/.tools is used.

There are two figures, and both are drawn to be anybody.
On the front display it is a small office worker in color: a round head with a short crop of ginger hair on its
top, a straight mint shirt, bare arms, blue trousers, white shoes.
On the back display, on the web page and in the icon it is a pictogram, the kind a sign at a station shows: a
plain round head, a torso that is one straight bar, arms and legs that are bars of even width, all of it in one
tone, with no face, no hair and no clothes.
Both take their poses from the same list, and a violet office chair stands under them where the move is done
seated. The figure is seen from the front or from the side, whichever shows the move. On the front display it
stays in x 0..17 in every frame of every section; from x 18 on everything is transparent, that is the app's text.
The sections of unglue.anim:
  sit        loop      typing at the desk: a burst of key presses, a pause, the cursor blinking
  standup    loop      up from the chair with an arm in the air, under two arrow heads that keep rising
  walk       loop      a walk on the spot, two steps a loop
  stretch    loop      the arms go up in a wide V, a slow lean to each side, sparkles
  ready      loop      fists up, bouncing on the toes, twice a loop
  neck_l/r   loop      seated, from the front: the head tilts to the shoulder and holds
  shoulders  loop      seated, from the front: the shoulders go up, back, down
  chest      loop      seated, from the front: the arms open wide and the chest lifts
  twist_l/r  loop      seated, from the front: arms crossed, the upper body and the head turn, an arrow head
  wrists_l/r loop      seated, from the side: an arm straight out, the other hand bends its fingers up, then down
  march      loop      seated, from the side: the near knee lifts, then the far one
  reach      loop      standing, from the front: the hands go up and join over the head
  side_l/r   loop      standing, from the front: a hand on the hip, the other arm over the head, a lean
  arch       loop      standing, from the side: hands on the lower back, a lean backward
  heels      loop      standing, from the side: a hand on the desk, up on the balls of the feet
  done       one-shot  a crouch, a star jump among sparkles, a cheer; 30 frames, ends on the calm standing figure
_l and _r are mirror images of each other, and they name the side of the screen the figure moves to: in neck_l
the head goes to the left of the screen, as if the figure were your reflection. The mirror stands in the middle
of the art and so does the body of the figure, which keeps its place; in wrists, seen from the side, the chair
swaps to the other side and the figure faces the way it reaches. The back pictures and the web pictures show
the _r side.
The body is on columns 8 and 9 in every loop of a move, and in stretch, ready, walk and done; in sit and standup
the seated figure is 2 px further left, to make room for the desk and the arrows. Every loop of a move opens on
the figure sitting or standing at rest with its arms down, but for march (its hands already hold the seat) and
heels (its hand already on the desk).
The animation only uses fully opaque or fully transparent pixels and a small fixed set of colors: frames are stored
as differences, and a color seen before costs one byte.
"""

import hashlib
import json
import math
import os
import struct
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
APP = HERE.parent
FIRMWARE = Path(os.environ.get("FIRMWARE", Path(__file__).resolve().parents[3] / ".tools/busybar-firmware"))
SHEETS = HERE / "sheets"

W, H = 72, 16
FPS = 25
CLEAR = (0, 0, 0, 0)
ART_W = 18  # the art has x 0..17; from here on the frames are empty: that is the app's text


def rgb(hex_color):
    """An opaque color from '#RRGGBB'."""
    red, green, blue = bytes.fromhex(hex_color.lstrip("#"))
    return (red, green, blue, 255)


def nearest(value):
    """Rounds halves up, so a motion steps the same way on both of its sides."""
    return math.floor(value + 0.5)


# ------------------------------------------------------------------------------------------------------- colors
# Bright LEDs on black: the parts differ by hue, not by darkness, because a dark color looks switched off.

SKIN = rgb("#FFD2A0")
SKIN_FAR = rgb("#D08A58")  # the arm on the far side of a figure seen from the side
HAIR = rgb("#E8641E")
SHIRT = rgb("#2EE6A6")
PANTS = rgb("#5C8DFF")
PANTS_FAR = rgb("#3458C8")
SHOE = rgb("#E6ECFF")
CHAIR = rgb("#A45CFF")
DESK = rgb("#C8A064")
SCREEN = rgb("#7FE0FF")
SPARK = rgb("#FFE14D")
WHITE = rgb("#FFFFFF")
PALETTE = {SKIN, SKIN_FAR, HAIR, SHIRT, PANTS, PANTS_FAR, SHOE, CHAIR, DESK, SCREEN, SPARK, WHITE}  # of the animation
BODY = SHIRT  # the one color of the pictogram, where it is shown in color


class Bitmap:
    """A small picture kept as the pixels that are lit: {(x, y): color}. Everything else is transparent."""

    def __init__(self, width=W, height=H, limit=None):
        self.width, self.height = width, height
        self.limit = limit if limit is not None else width  # columns that may be lit
        self.lit = {}

    def plot(self, x, y, color):
        """Lights one pixel. A pixel outside the picture is a mistake in a pose, not something to clip."""
        if not (0 <= x < self.limit and 0 <= y < self.height):
            raise ValueError(f"pixel {x}, {y} is outside the art")
        self.lit[(x, y)] = color

    def line(self, a, b, color):
        """A 1 px line from pixel a to pixel b, both included."""
        for x, y in line_pixels(a, b):
            self.plot(x, y, color)

    def stamp(self, sprite, x, y, palette):
        """Draws a sprite (rows of palette keys, '.' is nothing) with its top left corner at x, y."""
        for j, row in enumerate(sprite):
            for i, key in enumerate(row):
                if key != ".":
                    self.plot(x + i, y + j, palette[key])

    def mirrored(self):
        """The picture seen in a mirror standing in the middle of the art."""
        other = Bitmap(self.width, self.height, self.limit)
        other.lit = {(self.limit - 1 - x, y): color for (x, y), color in self.lit.items()}
        return other

    def picture(self):
        """The bitmap as an RGBA image."""
        im = Image.new("RGBA", (self.width, self.height), CLEAR)
        for at, color in self.lit.items():
            im.putpixel(at, color)
        return im

    def colors(self):
        return set(self.lit.values())

    def __eq__(self, other):
        return (self.width, self.height, self.lit) == (other.width, other.height, other.lit)


def line_pixels(a, b):
    """The pixels of a line from a to b (Bresenham), always walked from the upper end so it mirrors cleanly."""
    (x0, y0), (x1, y1) = a, b
    if (y0, x0) > (y1, x1):
        x0, y0, x1, y1 = x1, y1, x0, y0
    dx, dy = abs(x1 - x0), abs(y1 - y0)
    step = 1 if x1 >= x0 else -1
    out = []
    if dy >= dx:
        for i in range(dy + 1):
            out.append((x0 + step * ((2 * i * dx + dy) // (2 * dy) if dy else 0), y0 + i))
    else:
        for i in range(dx + 1):
            out.append((x0 + step * i, y0 + (2 * i * dy + dx) // (2 * dx)))
    return out


# -------------------------------------------------------------------------------------------------------- poses
# A pose is the figure as a handful of joints, in pixels of the front display. The same poses are drawn as the
# 1 px office worker of the LEDs and, four times as large and with round limbs, as the pictogram of the back
# display and of the web page.
#
#   hip, neck    the left column of the bottom and of the top row of the torso, which is 2 px wide
#   head         the top left corner of the 4x4 head; face is -1, 0, 1 (looks left, at us, right) and tilt is in
#                degrees, clockwise
#   a1, a2       the arms: shoulder, elbow, hand, and fingertips where the hand matters
#   l1, l2       the legs: hip joint, knee, foot, toe
# Seen from the front, 1 is the limb on the left of the screen. Seen from the side, 1 is the far limb: it is drawn
# first and in a darker tone.

LIMBS = ("a1", "a2", "l1", "l2")


def pose(view, head, neck, hip, a1, a2, l1, l2, face=0, tilt=0, behind=(), sleeves=True):
    return {"view": view, "head": head, "neck": neck, "hip": hip, "a1": list(a1), "a2": list(a2), "l1": list(l1), "l2": list(l2), "face": face, "tilt": tilt, "behind": tuple(behind), "sleeves": sleeves}


def but(base, **changes):
    """A pose with some of its parts replaced."""
    out = dict(base)
    out.update(changes)
    return out


def moved(base, dx=0, dy=0, parts=None):
    """A pose with its body (or only the named parts) moved by dx, dy."""
    out = dict(base)
    for key in parts or ("head", "neck", "hip", *LIMBS):
        value = base[key]
        out[key] = [(x + dx, y + dy) for x, y in value] if isinstance(value, list) else (value[0] + dx, value[1] + dy)
    return out


def wrap(angle):
    """An angle brought into -pi..pi."""
    return (angle + math.pi) % (2 * math.pi) - math.pi


def swing(parent_a, a, parent_b, b, parent, t):
    """A joint between two poses: it turns around its parent the short way and keeps the limb's length."""
    ax, ay = a[0] - parent_a[0], a[1] - parent_a[1]
    bx, by = b[0] - parent_b[0], b[1] - parent_b[1]
    ra, rb = math.hypot(ax, ay), math.hypot(bx, by)
    if ra < 0.01 or rb < 0.01:
        return (parent[0] + ax + (bx - ax) * t, parent[1] + ay + (by - ay) * t)
    angle = math.atan2(ay, ax) + wrap(math.atan2(by, bx) - math.atan2(ay, ax)) * t
    reach = ra + (rb - ra) * t
    return (parent[0] + reach * math.cos(angle), parent[1] + reach * math.sin(angle))


def slide(parent_a, a, parent_b, b, parent, t):
    """A joint that keeps its place beside its parent."""
    return (parent[0] + (a[0] - parent_a[0]) * (1 - t) + (b[0] - parent_b[0]) * t, parent[1] + (a[1] - parent_a[1]) * (1 - t) + (b[1] - parent_b[1]) * t)


def limb_between(root, a, b, t):
    """
    A limb between two poses, from its root on. The first bone turns the short way; every next bone keeps the
    bend of its joint between the two poses, so an arm that goes up swings out instead of folding through the body.
    """
    count = max(len(a), len(b))
    a, b = a + [a[-1]] * (count - len(a)), b + [b[-1]] * (count - len(b))
    out, before = [root], None
    for i in range(1, count):
        ax, ay = a[i][0] - a[i - 1][0], a[i][1] - a[i - 1][1]
        bx, by = b[i][0] - b[i - 1][0], b[i][1] - b[i - 1][1]
        ra, rb = math.hypot(ax, ay), math.hypot(bx, by)
        if ra < 0.01 or rb < 0.01:
            out.append((out[-1][0] + ax + (bx - ax) * t, out[-1][1] + ay + (by - ay) * t))
            continue
        wa, wb = math.atan2(ay, ax), math.atan2(by, bx)
        if before is None:
            angle = wa + wrap(wb - wa) * t
        else:
            bend_a, bend_b = wrap(wa - before[0]), wrap(wb - before[1])
            angle = before[2] + bend_a + (bend_b - bend_a) * t
        reach = ra + (rb - ra) * t
        out.append((out[-1][0] + reach * math.cos(angle), out[-1][1] + reach * math.sin(angle)))
        before = (wa, wb, angle)
    return out


def between(p, q, t):
    """The pose a part t of the way from p to q."""
    if t <= 0:
        return p
    if t >= 1:
        return q
    out = dict(q if t >= 0.5 else p)
    out["tilt"] = p["tilt"] + (q["tilt"] - p["tilt"]) * t
    hip = out["hip"] = (p["hip"][0] + (q["hip"][0] - p["hip"][0]) * t, p["hip"][1] + (q["hip"][1] - p["hip"][1]) * t)
    neck = out["neck"] = swing(p["hip"], p["neck"], q["hip"], q["neck"], hip, t)
    out["head"] = swing(p["neck"], p["head"], q["neck"], q["head"], neck, t)
    for key in LIMBS:
        root_name = "neck" if key[0] == "a" else "hip"
        root = slide(p[root_name], p[key][0], q[root_name], q[key][0], out[root_name], t)
        a, b = p[key], q[key]
        if len(a) == len(b) and a[2:] == b[2:]:  # a planted foot, a hand that holds on: it stays, the joint gives
            out[key] = [root, (a[1][0] + (b[1][0] - a[1][0]) * t, a[1][1] + (b[1][1] - a[1][1]) * t), *a[2:]]
        else:
            out[key] = limb_between(root, a, b, t)
        # A swing may leave the art for a frame or two where both of its ends are inside: keep it in.
        out[key] = [(min(max(x, 0), ART_W - 1), min(max(y, 0), H - 1)) for x, y in out[key]]
    return out


def ease(t):
    """Slow out, slow in."""
    return t * t * (3 - 2 * t)


def play(steps, loop=True, curve=ease):
    """
    Poses for every frame of a motion. steps are (pose, hold, move): the pose is held for `hold` frames, then
    `move` frames lead to the next pose. A loop's last step leads back to the first pose; a one-shot's last step
    has no move.
    """
    out = []
    for i, (key, hold, move) in enumerate(steps):
        out += [key] * hold
        if move:
            target = steps[(i + 1) % len(steps)][0]
            assert loop or i + 1 < len(steps)
            out += [between(key, target, curve(k / (move + 1))) for k in range(1, move + 1)]
    return out


def at(point):
    return (nearest(point[0]), nearest(point[1]))


# ------------------------------------------------------------------------------------------- the figure in LEDs

# The hair is a short crop on the very top of the head, the same for anybody: nothing of it comes down the sides.
# Seen from the side one more pixel of it sits at the back of the crown, which shows where the figure looks.
HEADS = {  # by (face, lean): lean is -1, 0, 1 for a head tilted to the left, upright, to the right
    (0, 0): [".HH.", "SSSS", "SSSS", ".SS."],
    (1, 0): [".HH.", "HSSS", "SSSS", ".SS."],
    (-1, 0): [".HH.", "SSSH", "SSSS", ".SS."],
    (0, 1): ["..HH", ".SSH", "SSSS", "SSS."],
    (0, -1): ["HH..", "HSS.", "SSSS", ".SSS"],
}
HEAD_TONES = {"H": HAIR, "S": SKIN}


def draw_arm(canvas, arm, tone, sleeve=0):
    """An arm; its first `sleeve` pixels from the shoulder on are the shirt's."""
    joints = [at(joint) for joint in arm]
    pixels = []
    for a, b in zip(joints, joints[1:]):
        run = line_pixels(a, b)
        pixels += [px for px in (run if run[0] == a else run[::-1]) if px not in pixels]
    for index, (x, y) in enumerate(pixels):
        canvas.plot(x, y, SHIRT if index < sleeve else tone)


def draw_leg(canvas, leg, tone):
    joint, knee, foot, toe = (at(point) for point in leg)
    canvas.line(joint, knee, tone)
    canvas.line(knee, foot, tone)
    canvas.line(foot, toe, SHOE)


def draw_figure(canvas, p):
    """The figure of a pose as a stick figure: a round head with hair, a shirt, bare arms, trousers and shoes."""
    side = p["view"] == "side"
    arms = [("a1", SKIN_FAR if side else SKIN), ("a2", SKIN)]
    legs = [("l1", PANTS_FAR if side else PANTS), ("l2", PANTS)]
    behind = set(p["behind"]) | ({"a1", "l1"} if side else {"l1", "l2"})
    for key, tone in legs:
        if key in behind:
            draw_leg(canvas, p[key], tone)
    sleeve = (2 if side else 1) if p["sleeves"] else 0
    for key, tone in arms:
        if key in behind:
            draw_arm(canvas, p[key], tone, sleeve)
    neck, hip = at(p["neck"]), at(p["hip"])
    for x, y in line_pixels(neck, hip):
        canvas.plot(x, y, SHIRT)
        canvas.plot(x + 1, y, SHIRT)
    for key, tone in legs:
        if key not in behind:
            draw_leg(canvas, p[key], tone)
    lean = 0 if abs(p["tilt"]) < 12 else (1 if p["tilt"] > 0 else -1)
    hx, hy = at(p["head"])
    canvas.stamp(HEADS[(p["face"] if not lean else 0, lean)], hx, hy, HEAD_TONES)
    for key, tone in arms:
        if key not in behind:
            draw_arm(canvas, p[key], tone, sleeve)


# The pictogram at the size of the office worker, which is what the icon shows. Its head is round, 4 px wide and
# 3 px high, and the row under it stays unlit: head and body are one color, and the gap is what makes the head a head.
HEAD = [".XX.", "XXXX", "XXXX"]


def draw_limb(canvas, limb):
    joints = [at(joint) for joint in limb]
    for a, b in zip(joints, joints[1:]):
        canvas.line(a, b, BODY)


def draw_pictogram(canvas, p):
    """
    The pictogram of a pose in the pixels of the icon, in one color: a round head over an unlit row, a torso 2 px wide, limbs
    1 px wide with a foot of 1 px. Seen from the front an arm hangs one unlit column away from the torso, and a
    line joins its shoulder to the top of the torso wherever the pose lifts or spreads the shoulders.
    """
    side = p["view"] == "side"
    for key in LIMBS:
        draw_limb(canvas, p[key])
    neck, hip = at(p["neck"]), at(p["hip"])
    for x, y in line_pixels(neck, hip):
        canvas.plot(x, y, BODY)
        canvas.plot(x + 1, y, BODY)
    if not side:
        canvas.line(neck, at(p["a1"][0]), BODY)
        canvas.line((neck[0] + 1, neck[1]), at(p["a2"][0]), BODY)
    hx, hy = at(p["head"])
    canvas.stamp(HEAD, hx, hy, {"X": BODY})


def chair_front(canvas):
    """An office chair seen from the front: its armrests, the seat, the post."""
    for y in range(10, 13):
        for x in (5, 12):
            canvas.plot(x, y, CHAIR)
    for x in range(5, 13):
        canvas.plot(x, 13, CHAIR)
    for x in (8, 9):
        canvas.plot(x, 14, CHAIR)
        canvas.plot(x, 15, CHAIR)


def chair_side(canvas, dx=0):
    """The office chair seen from the side, its back on the left."""
    for y in range(7, 13):
        canvas.plot(4 + dx, y, CHAIR)
    for x in range(4, 10):
        canvas.plot(x + dx, 13, CHAIR)
    canvas.plot(6 + dx, 14, CHAIR)
    for x in range(4, 9):
        canvas.plot(x + dx, 15, CHAIR)


# ------------------------------------------------------------------------------------------------ the key poses
# Standing, the figure is 14 px tall, which leaves two rows over its head for raised hands. Seated, it is 2 px
# lower. Seen from the front its middle is the middle of the art, so a mirrored loop keeps its place.

STAND_F = pose("front", head=(7, 2), neck=(8, 6), hip=(8, 9),
               a1=[(7, 6), (6, 8), (6, 10)], a2=[(10, 6), (11, 8), (11, 10)],
               l1=[(8, 10), (7, 11), (7, 15), (6, 15)], l2=[(9, 10), (10, 11), (10, 15), (11, 15)])
SIT_F = pose("front", head=(7, 4), neck=(8, 8), hip=(8, 11),
             a1=[(7, 8), (6, 10), (7, 12)], a2=[(10, 8), (11, 10), (10, 12)],
             l1=[(8, 12), (7, 12), (7, 15), (6, 15)], l2=[(9, 12), (10, 12), (10, 15), (11, 15)])
STAND_S = pose("side", head=(7, 2), neck=(8, 6), hip=(8, 9), face=1,
               a1=[(9, 6), (9, 8), (9, 10)], a2=[(8, 6), (8, 8), (9, 10)],
               l1=[(8, 10), (8, 12), (8, 15), (9, 15)], l2=[(9, 10), (9, 12), (9, 15), (10, 15)])
SIT_S = pose("side", head=(5, 4), neck=(6, 8), hip=(6, 11), face=1,
             a1=[(7, 8), (7, 10), (9, 11)], a2=[(7, 8), (7, 10), (9, 11)],
             l1=[(6, 12), (10, 12), (10, 15), (11, 15)], l2=[(6, 12), (11, 12), (11, 15), (12, 15)])

# At the desk: hunched a little toward the screen, the hands on the keyboard.
SIT_TYPE = but(SIT_S, head=(6, 4), a1=[(7, 8), (8, 10), (11, 10)], a2=[(7, 8), (8, 10), (12, 10)])

# Standing up from the chair: lean forward, then up over the feet with one arm in the air.
UP_LEAN = but(SIT_S, head=(7, 5), neck=(8, 8), a1=[(9, 8), (10, 10), (11, 11)], a2=[(9, 8), (10, 10), (11, 11)])
UP_STAND = but(moved(STAND_S, dx=2), a2=[(10, 6), (12, 4), (13, 1)])

# Walking: the two contacts are 1 px lower than the two passings.
WALK = [
    but(moved(STAND_S, dy=1, parts=("head", "neck", "hip")),  # the near foot lands in front
        a1=[(9, 7), (10, 9), (11, 9)], a2=[(8, 7), (7, 9), (6, 10)],
        l1=[(8, 11), (7, 13), (5, 14), (6, 15)], l2=[(9, 11), (10, 13), (11, 15), (12, 15)]),
    but(STAND_S, a1=[(9, 6), (9, 8), (9, 10)], a2=[(8, 6), (8, 8), (8, 10)],  # the far leg swings through
        l1=[(8, 10), (10, 12), (9, 14), (10, 14)]),
    but(moved(STAND_S, dy=1, parts=("head", "neck", "hip")),  # the far foot lands in front
        a1=[(9, 7), (8, 9), (7, 10)], a2=[(8, 7), (10, 9), (11, 9)],
        l1=[(8, 11), (9, 13), (10, 15), (11, 15)], l2=[(9, 11), (8, 13), (6, 14), (7, 15)]),
    but(STAND_S, a1=[(9, 6), (9, 8), (9, 10)], a2=[(8, 6), (8, 8), (8, 10)],  # the near leg swings through
        l2=[(9, 10), (11, 12), (10, 14), (11, 14)]),
]

# The inviting stretch: arms up in a wide V, a slow lean to each side.
V_UP = but(STAND_F, a1=[(7, 6), (5, 4), (4, 1)], a2=[(10, 6), (12, 4), (13, 1)])
V_RIGHT = but(STAND_F, head=(8, 2), neck=(9, 6), a1=[(8, 6), (6, 4), (6, 1)], a2=[(11, 6), (13, 5), (15, 2)])
V_LEFT = but(STAND_F, head=(6, 2), neck=(7, 6), a1=[(6, 6), (4, 5), (2, 2)], a2=[(9, 6), (11, 4), (11, 1)])

# Ready: fists up, bouncing on the toes.
READY = but(STAND_F, a1=[(7, 6), (5, 8), (5, 6)], a2=[(10, 6), (12, 8), (12, 6)])
READY_UP = but(moved(READY, dy=-1), l1=[(8, 9), (7, 10), (7, 15), (7, 15)], l2=[(9, 9), (10, 10), (10, 15), (10, 15)])

# Done: a crouch, a star jump, the landing, a cheer.
CROUCH = but(moved(STAND_F, dy=2, parts=("head", "neck", "hip")), a1=[(7, 8), (5, 9), (5, 11)], a2=[(10, 8), (12, 9), (12, 11)],
             l1=[(8, 12), (6, 13), (7, 15), (6, 15)], l2=[(9, 12), (11, 13), (10, 15), (11, 15)])
JUMP = but(moved(STAND_F, dy=-2, parts=("head", "neck", "hip")), a1=[(7, 4), (5, 3), (3, 1)], a2=[(10, 4), (12, 3), (14, 1)],
           l1=[(8, 8), (6, 10), (5, 12), (4, 12)], l2=[(9, 8), (11, 10), (12, 12), (13, 12)])
LAND = but(moved(STAND_F, dy=1, parts=("head", "neck", "hip")), a1=[(7, 7), (5, 8), (4, 10)], a2=[(10, 7), (12, 8), (13, 10)],
           l1=[(8, 11), (6, 12), (7, 15), (6, 15)], l2=[(9, 11), (11, 12), (10, 15), (11, 15)])

# 1 Neck tilt: the ear goes to the shoulder; the shoulders stay where they are.
NECK_TILT = but(SIT_F, head=(8, 4), tilt=35)
# 2 Shoulder rolls: up to the ears, back, down.
ROLL_UP = but(SIT_F, a1=[(6, 7), (6, 9), (7, 11)], a2=[(11, 7), (11, 9), (10, 11)])
ROLL_BACK = but(SIT_F, a1=[(6, 8), (6, 10), (7, 12)], a2=[(11, 8), (11, 10), (10, 12)])
ROLL_DOWN = but(SIT_F, a1=[(7, 9), (6, 10), (7, 12)], a2=[(10, 9), (11, 10), (10, 12)])
# 3 Chest opener: the arms open wide and the chest lifts.
CHEST_OPEN = but(moved(SIT_F, dy=-1, parts=("head", "neck")), a1=[(7, 7), (4, 8), (2, 7)], a2=[(10, 7), (13, 8), (15, 7)])
# 4 Twist: the arms crossed, hands on the opposite shoulders; the upper body turns and the hips stay.
# On the LEDs only the forearms are drawn, from the elbows on: they make an X on the shirt.
CROSS = but(SIT_F, a1=[(7, 10), (7, 10), (10, 8)], a2=[(10, 10), (10, 10), (7, 8)], sleeves=False)
TWIST = but(CROSS, head=(8, 4), face=1, neck=(9, 8), a1=[(8, 10), (8, 10), (11, 8)], a2=[(11, 10), (11, 10), (8, 8)])
TWIST_BIG = but(TWIST, a1=[(8, 8), (8, 10), (11, 8)], a2=[(11, 8), (11, 10), (8, 8)])
# 5 Wrists: one arm straight out, the other hand bends its fingers up, then down.
WRIST_UP = but(SIT_S, a1=[(7, 8), (9, 10), (14, 7)], a2=[(7, 8), (10, 8), (13, 8), (13, 6)])
WRIST_DOWN = but(SIT_S, a1=[(7, 8), (9, 10), (14, 9)], a2=[(7, 8), (10, 8), (13, 8), (13, 10)])
# 6 Hip march: the hands hold the seat, one knee lifts, then the other.
MARCH = but(SIT_S, a1=[(7, 8), (7, 10), (7, 12)], a2=[(7, 8), (7, 10), (7, 12)])
MARCH_NEAR = but(MARCH, l2=[(6, 12), (10, 10), (10, 13), (11, 13)])
MARCH_FAR = but(MARCH, l1=[(6, 12), (9, 10), (9, 13), (10, 13)])
# 7 Overhead reach: the hands joined over the head, the back straight.
REACH = but(STAND_F, a1=[(6, 5), (6, 2), (8, 0)], a2=[(11, 5), (11, 2), (9, 0)])
# 8 Side bend: a hand on the hip, the other arm overhead, a lean toward the hand on the hip.
SIDE_UP = but(STAND_F, a1=[(6, 5), (6, 2), (6, 0)], a2=[(10, 6), (12, 8), (10, 9)])
SIDE_LEAN = but(STAND_F, head=(10, 3), neck=(10, 6), tilt=35, a1=[(9, 5), (9, 2), (13, 0)], a2=[(12, 6), (13, 8), (10, 9)])
# 9 Back arch: the hands on the lower back, the hips forward, the shoulders back, the eyes ahead.
ARCH_UP = but(STAND_S, a1=[(8, 6), (6, 8), (8, 9)], a2=[(8, 6), (6, 8), (8, 9)])
ARCH = but(STAND_S, head=(5, 2), neck=(7, 6), hip=(9, 9), a1=[(7, 6), (5, 8), (8, 9)], a2=[(7, 6), (5, 8), (8, 9)],
           l1=[(9, 10), (9, 12), (8, 15), (9, 15)], l2=[(10, 10), (10, 12), (9, 15), (10, 15)])
# 10 Heel raises: a hand on the desk, up on the balls of the feet.
HEEL_DOWN = but(STAND_S, a1=[(9, 6), (11, 7), (13, 8)], a2=[(9, 6), (11, 7), (13, 8)])
HEEL_UP = but(moved(HEEL_DOWN, dy=-1, parts=("head", "neck", "hip")), a1=[(9, 5), (11, 6), (13, 8)], a2=[(9, 5), (11, 6), (13, 8)],
              l1=[(8, 9), (8, 11), (8, 14), (9, 15)], l2=[(9, 9), (9, 11), (9, 14), (10, 15)])


# ------------------------------------------------------------------------------------------- props and marks


def desk(canvas, top=11):
    """The edge of a desk on the right of the art."""
    for x in range(12 if top == 11 else 13, 18):
        canvas.plot(x, top, DESK)
    for y in range(top + 1, 16):
        canvas.plot(17, y, DESK)


def laptop(canvas, cursor=False):
    for x in (13, 14, 15):
        canvas.plot(x, 10, WHITE)
    for x, y in ((15, 9), (16, 8), (16, 7), (17, 6)):
        canvas.plot(x, y, SCREEN)
    if cursor:
        canvas.plot(16, 8, WHITE)


def twinkle(canvas, x, y, size):
    """A sparkle: a dot, then a small cross with a white middle."""
    if size < 0:
        return
    canvas.plot(x, y, WHITE if size else SPARK)
    if size >= 1:
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            canvas.plot(x + dx, y + dy, SPARK)


TWINKLE = [0, 0, 1, 1, 1, 1, 0, 0]  # a sparkle opening and closing, a size per frame


def twinkling(canvas, k, start, x, y, sizes=TWINKLE):
    if 0 <= k - start < len(sizes):
        twinkle(canvas, x, y, sizes[k - start])


def up_arrows(canvas, y, x=16):
    """Two arrow heads pointing up, one over the other, the tip of the upper one at x, y."""
    for top, tip in ((y, WHITE), (y + 3, SPARK)):
        canvas.plot(x, top, tip)
        canvas.plot(x - 1, top + 1, SPARK)
        canvas.plot(x + 1, top + 1, SPARK)


def chevron(canvas, x, y, color=SPARK):
    """A small arrow head pointing right, its tip at x, y."""
    canvas.plot(x, y, color)
    canvas.plot(x - 1, y - 1, color)
    canvas.plot(x - 1, y + 1, color)


def shoot(poses, props=(), marks=None):
    """The frames of a list of poses: the props behind the figure, the marks over it."""
    out = []
    for k, p in enumerate(poses):
        canvas = Bitmap(W, H, ART_W)
        for prop in props:
            prop(canvas)
        draw_figure(canvas, p)
        if marks:
            marks(canvas, k)
        out.append(canvas)
    return out


# ------------------------------------------------------------------------------------------------- the sections


def sit():
    """Typing at the desk: a burst of key presses, a pause to read, the cursor blinking all along."""
    out = []
    for k in range(75):
        near, far = 10, 10
        if k < 44:
            near, far = (9, 10) if (k // 4) % 2 == 0 else (10, 9)
        p = but(SIT_TYPE, a1=[(7, 8), (8, 10), (11, far)], a2=[(7, 8), (8, 10), (12, near)])
        canvas = Bitmap(W, H, ART_W)
        chair_side(canvas)
        desk(canvas)
        laptop(canvas, cursor=(k // 12) % 2 == 1)
        draw_figure(canvas, p)
        out.append(canvas)
    return out


def standup():
    poses = play([(SIT_S, 8, 4), (UP_LEAN, 1, 5), (UP_STAND, 14, 8)])

    def marks(canvas, k):
        step = k % 10
        if step < 8:
            up_arrows(canvas, 9 - step)

    return shoot(poses, [chair_side], marks)


def walk():
    return shoot(play([(key, 1, 5) for key in WALK], curve=lambda t: t))


def stretch():
    poses = play([(STAND_F, 5, 9), (V_UP, 5, 5), (V_RIGHT, 7, 7), (V_LEFT, 7, 5), (V_UP, 2, 8)])

    def marks(canvas, k):
        twinkling(canvas, k, 14, 1, 4)
        twinkling(canvas, k, 22, 16, 9)
        twinkling(canvas, k, 34, 1, 11)
        twinkling(canvas, k, 42, 16, 5)

    return shoot(poses, marks=marks)


def ready():
    return shoot(play([(READY, 2, 4), (READY_UP, 2, 4)] * 2))


def done():
    poses = play([(STAND_F, 1, 2), (CROUCH, 1, 3), (JUMP, 4, 3), (LAND, 1, 2), (V_UP, 5, 6), (STAND_F, 2, 0)], loop=False)

    def marks(canvas, k):
        twinkling(canvas, k, 6, 1, 6)
        twinkling(canvas, k, 7, 16, 4)
        twinkling(canvas, k, 9, 2, 13)
        twinkling(canvas, k, 10, 15, 12)
        twinkling(canvas, k, 17, 1, 3)
        twinkling(canvas, k, 19, 16, 7)

    return shoot(poses, marks=marks)


def neck():
    return shoot(play([(SIT_F, 8, 10), (NECK_TILT, 30, 12)]), [chair_front])


def shoulders():
    return shoot(play([(SIT_F, 8, 6), (ROLL_UP, 8, 6), (ROLL_BACK, 6, 6), (ROLL_DOWN, 4, 6)]), [chair_front])


def chest():
    return shoot(play([(SIT_F, 6, 10), (CHEST_OPEN, 30, 10), (SIT_F, 6, 0)]), [chair_front])


def twist():
    poses = play([(SIT_F, 4, 6), (CROSS, 4, 8), (TWIST, 24, 8), (CROSS, 0, 6)])

    def marks(canvas, k):
        if 18 <= k < 46:
            chevron(canvas, 15 if k >= 22 else 14, 9)

    return shoot(poses, [chair_front], marks)


def middle_seat(poses):
    """
    The frames of a move done seated and seen from the side. The figure sits 2 px further right than at its desk:
    its body is then in the middle of the art, where the figure seen from the front has it, and stays there when
    the loop is mirrored.
    """
    return shoot([moved(p, dx=2) for p in poses], [lambda canvas: chair_side(canvas, dx=2)])


def wrists():
    return middle_seat(play([(SIT_S, 4, 8), (WRIST_UP, 22, 8), (WRIST_DOWN, 22, 11)]))


def march():
    return middle_seat(play([(MARCH, 4, 6), (MARCH_NEAR, 9, 6), (MARCH, 5, 6), (MARCH_FAR, 8, 6)]))


def reach():
    return shoot(play([(STAND_F, 4, 12), (REACH, 30, 12), (STAND_F, 4, 0)]))


def side():
    return shoot(play([(STAND_F, 4, 8), (SIDE_UP, 4, 10), (SIDE_LEAN, 24, 10)]))


def arch():
    poses = play([(STAND_S, 4, 8), (ARCH_UP, 4, 10), (ARCH, 22, 8), (ARCH_UP, 0, 4)])

    def marks(canvas, k):
        if 22 <= k < 48:  # a small arrow head behind the shoulders: lean back
            canvas.plot(1, 6, SPARK)
            canvas.plot(2, 5, SPARK)
            canvas.plot(2, 7, SPARK)

    return shoot(poses, marks=marks)


def heels():
    poses = play([(HEEL_DOWN, 8, 6), (HEEL_UP, 18, 8), (HEEL_DOWN, 10, 0)])

    def marks(canvas, k):
        if 12 <= k < 32:  # a small arrow head behind the lifted heels
            canvas.plot(5, 12, SPARK)
            canvas.plot(4, 13, SPARK)
            canvas.plot(6, 13, SPARK)

    return shoot(poses, [lambda canvas: desk(canvas, top=9)], marks)


def mirror(frames):
    return [picture.mirrored() for picture in frames]


def sections():
    """Every section of the animation, in the order they are stored: (name, frames)."""
    return [
        ("sit", sit()), ("standup", standup()), ("walk", walk()), ("stretch", stretch()), ("ready", ready()),
        ("neck_l", mirror(neck())), ("neck_r", neck()), ("shoulders", shoulders()), ("chest", chest()),
        ("twist_l", mirror(twist())), ("twist_r", twist()), ("wrists_l", mirror(wrists())), ("wrists_r", wrists()),
        ("march", march()), ("reach", reach()), ("side_l", mirror(side())), ("side_r", side()),
        ("arch", arch()), ("heels", heels()), ("done", done()),
    ]


# ----------------------------------------------------------------------------------------- the big pictures
# The back display and the web page show the poses as a pictogram, four times as large. A picture is a stack of layers; a
# layer is a shape, given as a test "is this point inside?", and what it is made of. Points are in the pixels of
# the front display, so a pose needs no translation. Every layer gets a 1 px outline: dark on the web page, a
# black gap on the back display. The pictogram is one color, so these gaps are what keeps an arm in front of the
# torso, or the near leg in front of the far one, apart from it.

BIG = 4  # big pixels per pixel of the front display
BACK_W, BACK_H = 56, 72
GROUND = 16.0  # the floor, in rows of the front display
INK = rgb("#23263A")
MATTER = {  # what a layer is made of: its color on the web page, its gray on the back display
    "body": (BODY, 221),
    "chair": (CHAIR, 68), "desk": (DESK, 102), "screen": (SCREEN, 204), "white": (WHITE, 255), "mark": (SPARK, 255),
    "leaf": (rgb("#3FCB6B"), 136), "pot": (rgb("#FF8A5C"), 170), "floor": (rgb("#C9CEDD"), 68),
    "ink": (INK, None),
}


def capsule(a, b, radius):
    """A thick line with round ends."""
    (ax, ay), (bx, by) = a, b
    vx, vy = bx - ax, by - ay
    length = vx * vx + vy * vy

    def inside(x, y):
        t = max(0.0, min(1.0, ((x - ax) * vx + (y - ay) * vy) / length)) if length else 0.0
        return math.hypot(x - ax - t * vx, y - ay - t * vy) <= radius

    return inside


def path(points, radius):
    """A thick line through several points."""
    return any_of(*(capsule(a, b, radius) for a, b in zip(points, points[1:])))


def disc(center, radius):
    return lambda x, y: math.hypot(x - center[0], y - center[1]) <= radius


def box(left, top, right, bottom, corner=0.0):
    """A box, with round corners if asked."""

    def inside(x, y):
        if not (left <= x <= right and top <= y <= bottom):
            return False
        dx = max(left + corner - x, x - (right - corner), 0.0)
        dy = max(top + corner - y, y - (bottom - corner), 0.0)
        return math.hypot(dx, dy) <= corner if dx and dy else True

    return inside


def triangle(a, b, c):
    def side(p, q, x, y):
        return (x - q[0]) * (p[1] - q[1]) - (p[0] - q[0]) * (y - q[1])

    def inside(x, y):
        d = (side(a, b, x, y), side(b, c, x, y), side(c, a, x, y))
        return not (min(d) < 0 and max(d) > 0)

    return inside


def star(center, reach):
    """A four-pointed sparkle."""
    return lambda x, y: math.sqrt(abs(x - center[0])) + math.sqrt(abs(y - center[1])) <= math.sqrt(reach)


def any_of(*shapes):
    return lambda x, y: any(shape(x, y) for shape in shapes)


def both(first, second):
    return lambda x, y: first(x, y) and second(x, y)


def arrow(points, width=0.22, head=0.75):
    """An arrow along a line of points, its head at the last one."""
    (ax, ay), (bx, by) = points[-2], points[-1]
    reach = math.hypot(bx - ax, by - ay)
    ux, uy = (bx - ax) / reach, (by - ay) / reach
    tip = (bx + ux * head, by + uy * head)
    wings = ((bx - uy * head, by + ux * head), (bx + uy * head, by - ux * head))
    return any_of(path(points, width), triangle(tip, *wings))


def arc(center, radius, start, end, squash=1.0, steps=14):
    """Points on a part of a circle (or of an ellipse squashed in y), from one angle to another, in degrees."""
    out = []
    for i in range(steps + 1):
        angle = math.radians(start + (end - start) * i / steps)
        out.append((center[0] + radius * math.cos(angle), center[1] + radius * math.sin(angle) * squash))
    return out


def turned(point, degrees):
    """A point turned clockwise around 0, 0."""
    c, s_ = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    return (point[0] * c - point[1] * s_, point[0] * s_ + point[1] * c)


def middle(joint):
    return (joint[0] + 0.5, joint[1] + 0.5)


HEAD_R = 1.75
NECK = 2.95  # from the base of the neck to the middle of an upright head
TORSO_R = 1.12
ARM_R = 0.52
LEG_R = 0.62


def big_head(p):
    """
    The head: a plain disc that floats over the torso, as on a sign. It is as far over the shoulders as the head
    of the stick figure, and a tilted head turns around the base of the neck.
    """
    if p["tilt"]:
        dx, dy = turned((0, -NECK), p["tilt"])
        return disc((p["neck"][0] + 1 + dx, p["neck"][1] + 0.5 + dy), HEAD_R)
    return disc((p["head"][0] + 2, p["head"][1] + 1.55), HEAD_R)


def big_arm(arm):
    """An arm: a round bar of even width from the shoulder to the hand."""
    return path([middle(joint) for joint in arm], ARM_R)


def big_leg(leg):
    """A leg: a round bar of even width, with a foot of the same width that is cut flat where it stands on the floor."""
    points = [middle(joint) for joint in leg]
    foot = capsule(points[2], points[3], LEG_R)
    return any_of(path(points[:3], LEG_R), both(foot, lambda x, y: y <= GROUND + 0.02 or points[2][1] < 15.4))


def big_figure(p):
    """
    The layers of the figure of a pose, all of them of the one body color. The torso is a straight bar with round
    ends, as wide as the two legs side by side, and it is one piece with the legs: nothing marks a waist.
    """
    side = p["view"] == "side"
    nx, ny = p["neck"]
    hx, hy = p["hip"]
    torso = capsule((nx + 1, ny + 1.0), (hx + 1, hy + 0.2), TORSO_R)
    arms = {key: big_arm(p[key]) for key in ("a1", "a2")}
    legs = {key: big_leg(p[key]) for key in ("l1", "l2")}
    behind = set(p["behind"]) | ({"a1", "l1"} if side else set())
    layers = [("body", part[key], True) for part in (legs, arms) for key in sorted(part) if key in behind]
    layers.append(("body", any_of(torso, *(legs[key] for key in sorted(legs) if key not in behind)), True))
    layers.append(("body", big_head(p), True))
    layers += [("body", arms[key], True) for key in sorted(arms) if key not in behind]
    return layers


def big_chair_side(dx=0.0):
    return [("chair", any_of(
        capsule((4.5 + dx, 7.4), (4.5 + dx, 13.0), 0.5), box(4.0 + dx, 12.95, 10.0 + dx, 13.95, 0.4),
        box(6.15 + dx, 13.9, 6.85 + dx, 15.3), box(4.3 + dx, 15.0, 8.7 + dx, 15.5, 0.2),
        disc((4.4 + dx, 15.6), 0.42), disc((8.6 + dx, 15.6), 0.42)), True)]


def big_chair_front():
    return [("chair", any_of(
        box(6.3, 8.6, 11.7, 13.2, 0.9),
        capsule((5.5, 10.6), (5.5, 13.0), 0.5), capsule((12.5, 10.6), (12.5, 13.0), 0.5), box(5.0, 12.95, 13.0, 13.95, 0.4),
        box(8.6, 13.9, 9.4, 15.3), box(6.6, 15.0, 11.4, 15.5, 0.2), disc((6.7, 15.6), 0.42), disc((11.3, 15.6), 0.42)), True)]


def big_desk(top=11.0, left=12.0, right=18.0):
    return [("desk", any_of(box(left, top, right, top + 0.9, 0.2), box(right - 1.1, top + 0.5, right - 0.3, GROUND)), True)]


def big_laptop(x=13.0, top=11.0):
    return [("white", box(x, top - 0.6, x + 3.0, top + 0.05, 0.15), True), ("screen", capsule((x + 2.7, top - 0.9), (x + 4.3, top - 4.3), 0.36), True)]


def mark(shape):
    return ("mark", shape, True)


def render(layers, width, height, left, top):
    """Paints layers, the first at the back: {(x, y): what}. `left`, `top` is the corner of the picture, in small pixels."""
    paint = {}
    for what, shape, outlined in layers:
        cover = {(x, y) for y in range(height) for x in range(width) if shape(left + (x + 0.5) / BIG, top + (y + 0.5) / BIG)}
        if outlined:
            for x, y in cover:
                for at in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                    if at not in cover and 0 <= at[0] < width and 0 <= at[1] < height:
                        paint[at] = "ink"
        for at in cover:
            paint[at] = what
    return paint


def web_image(paint, width, height, scale=4, whole=True):
    """The picture in color with its dark outline, enlarged for the web page; `whole` checks that no outline is cut off."""
    im = Image.new("RGBA", (width, height), CLEAR)
    for (x, y), what in paint.items():
        assert not whole or what == "ink" or (0 < x < width - 1 and 0 < y < height - 1), f"{what} touches the edge at {x}, {y}"
        im.putpixel((x, y), MATTER[what][0])
    return im.resize((width * scale, height * scale), Image.NEAREST)


# Moves done on each side: the back display gets a mirrored picture for the left.
TWO_SIDED = ("neck", "twist", "wrists", "side")


def back_image(paint, width, height):
    """The picture in grays for the back display; the outlines are left unlit."""
    im = Image.new("LA", (width, height), (0, 0))
    for at, what in paint.items():
        if what != "ink":
            im.putpixel(at, (MATTER[what][1], 255))
    return im


# The big pictures of the moves show the side the poses are written for: toward the right of the picture.
BIG_TOP = GROUND + 0.4 - BACK_H / BIG  # the floor is 2 px over the bottom edge
# Most pictures take the pose of the animation as it is. These are the ones that do not: wide poses are narrowed to
# fit 56 px, and where the pictogram has no color to tell its parts apart, a part is moved so that it shows.
SIT_BIG = but(SIT_F, a1=[(7, 8), (6, 9), (6, 12)], a2=[(10, 8), (11, 9), (11, 12)])  # the arms hang clear of the torso
NECK_BIG = but(SIT_BIG, head=(9, 5), tilt=35)  # the head comes down on the shoulder
ROLL_BIG = but(SIT_BIG, a1=[(7, 7), (6, 8), (6, 11)], a2=[(10, 7), (11, 8), (11, 11)])
ARCH_BIG = but(ARCH, l2=[(10, 10), (10, 12), (9, 15), (11, 15)])  # a longer foot shows which way the figure faces
HEEL_BIG = but(HEEL_UP, l2=[(9, 9), (9, 11), (9, 14), (11, 15)])
V_BIG = but(V_UP, a1=[(7, 6), (5, 5), (4, 1)], a2=[(10, 6), (12, 5), (13, 1)])  # the arms leave the shoulders clear of the head
CHEST_BIG = but(CHEST_OPEN, a1=[(7, 7), (4.6, 8), (3.2, 7)], a2=[(10, 7), (12.4, 8), (13.8, 7)])
JUMP_BIG = but(JUMP, a1=[(7, 4), (5.2, 3), (3.8, 1.2)], a2=[(10, 4), (11.8, 3), (13.2, 1.2)], l1=[(8, 8), (6.2, 10), (5.4, 12), (4.5, 12.2)], l2=[(9, 8), (10.8, 10), (11.6, 12), (12.5, 12.2)])


def big_pictures():
    """The pictures of the moves and of the other states: name -> (layers, left edge in small pixels)."""
    return {
        "neck": (big_chair_front() + big_figure(NECK_BIG) + [mark(arrow(arc((9, 8.2), 5.0, -46, -8)))], 2),
        "shoulders": (big_chair_front() + big_figure(ROLL_BIG) + [
            mark(arrow(arc((3.7, 7.6), 1.1, 100, 350))), mark(arrow(arc((14.3, 7.6), 1.1, 80, -170)))], 2),
        "chest": (big_chair_front() + big_figure(CHEST_BIG) + [
            mark(arrow(arc((7.5, 8.0), 3.4, 112, 158))), mark(arrow(arc((10.5, 8.0), 3.4, 68, 22)))], 2),
        "twist": (big_chair_front() + big_figure(TWIST_BIG) + [mark(arrow(arc((10, 10.2), 4.4, 165, 35, squash=0.42)))], 2),
        "wrists": (big_chair_side() + big_figure(WRIST_UP) + [mark(arrow(arc((13.5, 8.5), 3.2, -52, -112)))], 2.5),
        "march": (big_chair_side() + big_figure(MARCH_NEAR) + [mark(arrow([(13.6, 11.6), (13.6, 9.0)]))], 2.5),
        "reach": (big_figure(REACH) + [mark(arrow([(3.6, 5.2), (3.6, 2.2)])), mark(arrow([(14.4, 5.2), (14.4, 2.2)]))], 2),
        "side": (big_figure(SIDE_LEAN) + [mark(arrow(arc((9, 9.5), 7.8, -34, -10)))], 4.0),
        "arch": (big_figure(ARCH_BIG) + [mark(arrow(arc((10, 9.5), 8.2, -118, -150)))], 1.5),
        "heels": (big_desk(top=9.0, left=13.0, right=17.6) + big_figure(HEEL_BIG) + [mark(arrow([(5.6, 15.6), (5.6, 13.0)]))], 3.8),
        "sit": (big_chair_side() + big_desk(right=17.9) + big_laptop() + big_figure(SIT_TYPE), 4.1),
        "standup": (big_chair_side() + big_figure(UP_STAND) + [mark(arrow([(15.3, 9.5), (15.3, 5.5)], 0.3, 0.95))], 3.2),
        "walk": (big_figure(moved(WALK[0], dx=1)) + [mark(capsule((2.6, y), (4.6 - (y % 4) / 3, y), 0.2)) for y in (7.5, 10.0, 12.5)], 2),
        "done": (big_figure(JUMP_BIG) + [mark(star(at, reach)) for at, reach in (((3.3, 5.6), 1.5), ((14.6, 6.4), 1.2), ((4.2, 14.2), 1.0), ((13.6, 13.6), 1.4))], 2),
    }


MOVES = ("neck", "shoulders", "chest", "twist", "wrists", "march", "reach", "side", "arch", "heels")
HERO_W, HERO_H = 136, 76


def hero():
    """The scene of the web page: the figure stretching between its chair and its desk."""
    figure = moved(V_BIG, dx=7)
    layers = [("floor", box(0.6, GROUND + 0.15, 33.4, GROUND + 0.4), False)]
    layers += big_chair_side(dx=-2.6)
    layers += big_desk(top=10.6, left=22.4, right=31.6) + big_laptop(x=23.6, top=10.6)
    layers += [("pot", box(29.3, 9.2, 30.9, 10.65, 0.3), True), ("leaf", any_of(capsule((30.1, 9.0), (30.1, 7.2), 0.42), capsule((30.0, 8.8), (28.9, 7.6), 0.42), capsule((30.2, 8.8), (31.3, 7.7), 0.42)), True)]
    layers += big_figure(figure)
    layers += [mark(star(at, reach)) for at, reach in (((8.6, 3.2), 1.5), ((23.2, 2.6), 1.3), ((21.0, 6.2), 0.8), ((10.4, 7.4), 0.8))]
    return render(layers, HERO_W, HERO_H, 0.0, GROUND + 0.6 - HERO_H / BIG)


# ----------------------------------------------------------------------------------------------------- output


def firmware_encoder():
    """The firmware's .anim encoder, imported from its scripts folder."""
    scripts = FIRMWARE / "scripts"
    if str(scripts) not in sys.path:
        sys.path.insert(0, str(scripts))
    try:
        from seq2anim import BSBAnimConverter
    except ImportError as problem:
        raise SystemExit(f"Cannot import seq2anim from {scripts}: {problem}. Point FIRMWARE at a busybar-firmware checkout.")
    return BSBAnimConverter()


def encode_anim(frames, sections, target):
    """Writes bitmaps and their (name, first, last) sections as one .anim file; returns its size in bytes."""
    encoder = firmware_encoder()
    meta = {"fps": FPS, "color_mode": "argb8888", "sections": [{"name": n, "start": a, "end": b} for n, a, b in sections]}
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="unglue-frames-") as scratch:
        folder = Path(scratch)
        (folder / "meta.json").write_text(json.dumps(meta))
        for index, picture in enumerate(frames):
            picture.picture().save(folder / f"frame_{index}.png")
        encoder.convert_dir(folder, target)
    return target.stat().st_size


GUTTER = 4  # px between the tiles of a sheet
SHEET_GROUND = (40, 40, 60)
WINDOW = (0, 0, ART_W, H)  # the part of a frame the sheets show


def tile(bitmap, zoom=1, window=WINDOW):
    """A bitmap as it looks on the unlit display, cut to a window (left, top, right, bottom) and enlarged."""
    lit = bitmap.picture()
    seen = Image.new("RGB", lit.size, (0, 0, 0))
    seen.paste(lit, mask=lit)
    if window:
        seen = seen.crop(window)
    return seen.resize((seen.width * zoom, seen.height * zoom), Image.NEAREST) if zoom != 1 else seen


def labelled_sheet(items, target, zoom=8, columns=8):
    """Tiles of (label, bitmap) in reading order: each at 1x and enlarged, with its label under it."""
    step_x, step_y = ART_W * zoom + GUTTER, H * zoom + H + 14 + GUTTER
    board = Image.new("RGB", (min(columns, len(items)) * step_x, -(-len(items) // columns) * step_y), SHEET_GROUND)
    pen = ImageDraw.Draw(board)
    for index, (label, bitmap) in enumerate(items):
        line, column = divmod(index, columns)
        board.paste(tile(bitmap, zoom), (column * step_x, line * step_y))
        board.paste(tile(bitmap, 1), (column * step_x, line * step_y + H * zoom + 2))
        pen.text((column * step_x + ART_W + 4, line * step_y + H * zoom + 4), label, fill=(220, 220, 220))
    target.parent.mkdir(parents=True, exist_ok=True)
    board.save(target)


def distinct(frames):
    """The frames of a section without the repeats of its holds: (first index, how many, bitmap)."""
    out = []
    for k, picture in enumerate(frames):
        if out and out[-1][2] == picture:
            out[-1][1] += 1
        else:
            out.append([k, 1, picture])
    return out


def big_sheet(pictures, target, columns=7, grounds=((0, 0, 0), (255, 255, 255))):
    """Big pictures, (label, RGBA or LA image), on black and on white, at twice their size."""
    width, height = pictures[0][1].size
    zoom = 2 if width <= 64 else 1
    step_x, step_y = width * zoom + GUTTER, height * zoom + 14 + GUTTER
    lines = -(-len(pictures) // columns)
    board = Image.new("RGB", (min(columns, len(pictures)) * step_x, lines * step_y * len(grounds)), SHEET_GROUND)
    pen = ImageDraw.Draw(board)
    for half, ground in enumerate(grounds):
        for index, (label, picture) in enumerate(pictures):
            line, column = divmod(index, columns)
            seen = Image.new("RGBA", picture.size, (*ground, 255))
            seen.alpha_composite(picture.convert("RGBA"))
            seen = seen.convert("RGB").resize((width * zoom, height * zoom), Image.NEAREST)
            board.paste(seen, (column * step_x, (half * lines + line) * step_y))
            pen.text((column * step_x + 2, (half * lines + line) * step_y + height * zoom + 2), label, fill=(220, 220, 220))
    board.save(target)


def changed(a, b):
    """How many pixels differ between two bitmaps."""
    return sum(1 for at in a.lit.keys() | b.lit.keys() if a.lit.get(at) != b.lit.get(at))


ONE_SHOT = ("done",)
LOOP_MS = {  # the shortest and the longest a loop may be
    "sit": (2000, 4000), "standup": (1000, 2000), "walk": (900, 1100), "stretch": (1500, 3000), "ready": (900, 1100),
    **{name: (1500, 3000) for name in ("neck_l", "neck_r", "shoulders", "chest", "twist_l", "twist_r", "wrists_l", "wrists_r", "march", "reach", "side_l", "side_r", "arch", "heels")},
}
# The office worker of the front display is settled: the animation has to come out as these very bytes. If you mean
# to change it, change this too, and say so; if you did not mean to, you have changed a pose that it shares with the
# pictogram, and the pictogram needs a pose of its own (see SIT_BIG and its neighbors).
ANIM_SHA256 = "be0651a4045c8b51e52e53998d75a2167037e3cadae79acc137ffaba84ac643d"
SECTION_NAMES = ["sit", "standup", "walk", "stretch", "ready", "neck_l", "neck_r", "shoulders", "chest", "twist_l", "twist_r", "wrists_l", "wrists_r", "march", "reach", "side_l", "side_r", "arch", "heels", "done"]


def write_anim(stem, named):
    """Checks the frames of the animation, packs them into src/animations/<stem>.anim and writes its sheets."""
    assert [name for name, _ in named] == SECTION_NAMES
    for name, part in named:
        for i, picture in enumerate(part):
            assert (picture.width, picture.height) == (W, H)
            assert picture.colors() <= PALETTE, f"{name} frame {i} uses a color that is not in the palette"
            assert all(0 <= x < ART_W and 0 <= y < H for x, y in picture.lit), f"{name} frame {i} draws where the text goes"
        if name in LOOP_MS:
            low, high = LOOP_MS[name]
            assert low <= len(part) * 1000 // FPS <= high, f"{name} is {len(part)} frames"
            # The loop closes: its last frame is no further from its first than its biggest step.
            steps = [changed(a, b) for a, b in zip(part, part[1:])]
            assert changed(part[-1], part[0]) <= max(steps), f"{name} jumps where it starts over"
        else:
            assert name in ONE_SHOT

    frames, cuts = [], []
    for name, part in named:
        cuts.append((name, len(frames), len(frames) + len(part) - 1))
        frames += part
    anim = APP / f"src/animations/{stem}.anim"
    size = encode_anim(frames, cuts, anim)

    # Read the file back: its header and its sections.
    data = anim.read_bytes()
    head = "<8s BBBB HHBB II II"
    sig, _flags, width, height, mode, _mm, _mp, fps, _pad, _sections_len, _frames_len, section_count, frame_count = struct.unpack_from(head, data)
    assert (sig, width, height, mode, fps, frame_count) == (b"bicycle1", W, H, 2, FPS, len(frames))
    found, offset = [], struct.calcsize(head)
    for _ in range(section_count):
        start, end, _offs = struct.unpack_from("<III", data, offset)
        stop = data.index(b"\0", offset + 12)
        found.append((data[offset + 12 : stop].decode(), start, end))
        offset = stop + 1
    assert found == [("default", 0, len(frames) - 1)] + cuts, found
    made = hashlib.sha256(data).hexdigest()
    assert made == ANIM_SHA256, f"the animation changed: its sha256 is {made}, not {ANIM_SHA256}"

    colors = set().union(*(picture.colors() for picture in frames))
    print(f"src/animations/{stem}.anim: {W}x{H}, {FPS} fps, {len(frames)} frames, {len(colors)} colors, {size} bytes")
    with tempfile.TemporaryDirectory(prefix="unglue-size-") as tmp:
        for (name, first, last), (_, part) in zip(cuts, named):
            alone = encode_anim(part, [], Path(tmp) / f"{name}.anim")
            kind = "one-shot" if name in ONE_SHOT else "loop"
            print(f"  {name:<9} frames {first:>4}..{last:<4} {len(part):>2} frames  {len(part) * 1000 // FPS:>4} ms  {kind:<8} ~{alone} bytes")
    print("  colors: " + " ".join(sorted("#%02X%02X%02X" % color[:3] for color in colors)))

    for name, part in named:
        labelled_sheet([(f"{k} x{n}", picture) for k, n, picture in distinct(part)], SHEETS / f"anim-{name}.png", zoom=6, columns=10)
    return anim


# The frame of each section that shows it best, for the overview sheet.
KEY_FRAME = {"sit": 0, "standup": 22, "walk": 0, "stretch": 16, "ready": 6, "neck_l": 20, "neck_r": 20, "shoulders": 16, "chest": 20, "twist_l": 24, "twist_r": 24,
             "wrists_l": 14, "wrists_r": 44, "march": 12, "reach": 20, "side_l": 30, "side_r": 30, "arch": 30, "heels": 16, "done": 8}


def main():
    SHEETS.mkdir(parents=True, exist_ok=True)
    written = []

    named = sections()
    part = dict(named)
    assert len(part["done"]) == 30, "done is exactly 1200 ms"
    calm = shoot([STAND_F])[0]
    assert part["done"][-1] == calm, "done must end on the calm standing figure"
    for name in ("stretch", "reach", "side_r"):
        assert part[name][0] == calm, f"{name} must open on the calm standing figure"
    seated = shoot([SIT_F], [chair_front])[0]
    for name in ("neck_r", "shoulders", "chest", "twist_r"):
        assert part[name][0] == seated, f"{name} must open on the seated figure"
    written.append(write_anim("unglue", named))
    labelled_sheet([(name, part[name][KEY_FRAME[name]]) for name in SECTION_NAMES], SHEETS / "overview.png", zoom=10, columns=10)

    pictures = big_pictures()
    assert set(MOVES) < set(pictures)
    painted = {name: render(layers, BACK_W, BACK_H, left, BIG_TOP) for name, (layers, left) in pictures.items()}

    images = APP / "src/images"
    images.mkdir(parents=True, exist_ok=True)
    backs = []
    for name, paint in painted.items():
        im = back_image(paint, BACK_W, BACK_H)
        assert im.size == (BACK_W, BACK_H) and im.mode == "LA" and BACK_W <= 56 and BACK_H <= 72
        im.save(images / f"back_{name}.png", optimize=True)
        written.append(images / f"back_{name}.png")
        backs.append((name, im))
        if name in TWO_SIDED:
            # Drawn for the right side; the left side is its mirror image, as in the _l / _r animation sections.
            left_im = im.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
            left_im.save(images / f"back_{name}_l.png", optimize=True)
            written.append(images / f"back_{name}_l.png")
    box_ = Image.new("L", (BACK_W, BACK_H), 0)
    for _, im in backs:
        box_.paste(255, mask=im.getchannel("A"))
    print(f"src/images/back_*.png: {len(backs)} pictures, {BACK_W}x{BACK_H} LA, all of them inside the box {box_.getbbox()}")
    for name, im in backs:
        print(f"  back_{name}.png: figure and marks in {im.getchannel('A').getbbox()}, {(images / f'back_{name}.png').stat().st_size} bytes")

    # The icon: the pictogram with its arms up in a V, between two sparkles.
    icon = Bitmap(16, 16)
    draw_pictogram(icon, moved(V_BIG, dx=-1))
    twinkle(icon, 1, 6, 0)
    twinkle(icon, 14, 9, 0)
    icon.picture().save(images / "icon_source.png", optimize=True)
    written.append(images / "icon_source.png")
    print(f"src/images/icon_source.png: 16x16 RGBA, {(images / 'icon_source.png').stat().st_size} bytes")

    docs = APP / "docs/img"
    docs.mkdir(parents=True, exist_ok=True)
    webs = []
    for name in MOVES:
        im = web_image(painted[name], BACK_W, BACK_H)
        im.save(docs / f"{name}.png", optimize=True)
        written.append(docs / f"{name}.png")
        webs.append((name, im))
    scene = web_image(hero(), HERO_W, HERO_H)
    scene.save(docs / "hero.png", optimize=True)
    written.append(docs / "hero.png")
    print(f"docs/img/*.png: {len(webs)} moves at {webs[0][1].size[0]}x{webs[0][1].size[1]} and hero.png at {scene.size[0]}x{scene.size[1]}, RGBA, drawn at 1/4 of that")

    big_sheet(backs, SHEETS / "back.png", grounds=((0, 0, 0),))
    big_sheet([(name, web_image(painted[name], BACK_W, BACK_H, 1, whole=False)) for name in painted], SHEETS / "web.png")
    big_sheet([("hero", web_image(hero(), HERO_W, HERO_H, 1))], SHEETS / "hero.png")
    big_sheet([("hero 4x", scene)], SHEETS / "hero-4x.png")
    tile(icon, 16, None).save(SHEETS / "icon.png")

    digest = hashlib.sha256()
    for path_ in written:
        digest.update(path_.read_bytes())
    print(f"sheets in tools/sheets/; sha256 of the art {digest.hexdigest()[:16]}")


if __name__ == "__main__":
    main()
