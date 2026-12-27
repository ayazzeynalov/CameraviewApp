"""The scene in front of the virtual camera: a house, a garden, and things that move."""

import math
from datetime import datetime

from PIL import Image, ImageDraw, ImageFont

WORLD = (1600, 900)
FRAME = (640, 360)

# Seconds. A visitor walks to the door and back, then the scene is quiet for a while.
VISIT_PERIOD = 60
VISIT_LENGTH = 24


def _font(size: int) -> ImageFont.ImageFont:
    return ImageFont.load_default(size)


def _vertical_gradient(size: tuple[int, int], top: tuple, bottom: tuple) -> Image.Image:
    column = Image.new("RGB", (1, size[1]))
    for y in range(size[1]):
        share = y / (size[1] - 1)
        column.putpixel((0, y), tuple(round(a + (b - a) * share) for a, b in zip(top, bottom)))
    return column.resize(size)


def draw_background() -> Image.Image:
    world = _vertical_gradient(WORLD, (92, 148, 196), (206, 226, 236))
    draw = ImageDraw.Draw(world)

    # Hills, lawn, street
    draw.polygon([(0, 470), (260, 360), (560, 450), (900, 340), (1250, 440), (1600, 370), (1600, 620), (0, 620)], fill=(118, 150, 128))
    draw.rectangle([0, 520, 1600, 780], fill=(96, 142, 84))
    for x in range(0, 1600, 16):
        height = 4 + (x * 7) % 9
        draw.line([(x, 780), (x + 3, 780 - height)], fill=(78, 122, 68), width=2)
    draw.rectangle([0, 780, 1600, 900], fill=(84, 88, 94))
    draw.rectangle([0, 780, 1600, 792], fill=(150, 152, 154))
    for x in range(20, 1600, 130):
        draw.rectangle([x, 842, x + 66, 850], fill=(222, 220, 208))

    # House
    draw.rectangle([560, 300, 1060, 620], fill=(226, 214, 196))
    for y in range(316, 620, 18):
        draw.line([(560, y), (1060, y)], fill=(214, 201, 182))
    draw.polygon([(520, 304), (810, 150), (1100, 304)], fill=(128, 66, 54))
    draw.rectangle([930, 170, 972, 250], fill=(150, 92, 76))
    for x in (610, 920):
        draw.rectangle([x, 370, x + 90, 470], fill=(250, 250, 246))
        draw.rectangle([x + 7, 377, x + 83, 463], fill=(94, 124, 148))
        draw.line([(x + 45, 377), (x + 45, 463)], fill=(250, 250, 246), width=5)
        draw.line([(x + 7, 420), (x + 83, 420)], fill=(250, 250, 246), width=5)
    draw.rectangle([766, 430, 856, 620], fill=(250, 250, 246))
    draw.rectangle([774, 438, 848, 620], fill=(58, 86, 82))
    draw.ellipse([834, 530, 844, 540], fill=(226, 190, 92))
    draw.rectangle([786, 396, 836, 420], fill=(58, 62, 68))
    draw.text((811, 408), "24", fill=(244, 244, 240), font=_font(18), anchor="mm")

    # Path, garage, fence, trees, mailbox
    draw.polygon([(770, 620), (852, 620), (900, 780), (720, 780)], fill=(186, 178, 164))
    draw.rectangle([1100, 400, 1370, 620], fill=(212, 200, 182))
    draw.polygon([(1080, 404), (1235, 320), (1390, 404)], fill=(112, 58, 48))
    draw.rectangle([1130, 450, 1340, 620], fill=(238, 238, 234))
    for y in range(480, 620, 30):
        draw.line([(1130, y), (1340, y)], fill=(206, 206, 202), width=2)
    for x in range(0, 540, 36):
        draw.polygon([(x, 600), (x + 12, 584), (x + 24, 600), (x + 24, 690), (x, 690)], fill=(240, 238, 230))
    draw.rectangle([0, 620, 540, 630], fill=(224, 222, 214))
    draw.rectangle([0, 658, 540, 668], fill=(224, 222, 214))
    for x, y, r in ((250, 420, 96), (1490, 440, 84)):
        draw.rectangle([x - 13, y + 40, x + 13, y + 190], fill=(104, 76, 56))
        for dx, dy, k in ((-0.5, 0.2, 0.75), (0.5, 0.15, 0.8), (0, -0.4, 0.9), (0, 0.2, 0.85)):
            draw.ellipse([x + dx * r - k * r, y + dy * r - k * r, x + dx * r + k * r, y + dy * r + k * r], fill=(66, 110, 66))
    draw.rectangle([1010, 700, 1018, 770], fill=(96, 74, 58))
    draw.rounded_rectangle([992, 676, 1038, 704], 8, fill=(176, 62, 54))
    return world


def _draw_cloud(draw: ImageDraw.ImageDraw, x: float, y: float, size: float) -> None:
    for dx, dy, r in ((0, 0, 1.0), (1.1, 0.15, 0.8), (-1.0, 0.2, 0.7), (0.4, -0.45, 0.75)):
        cx, cy, radius = x + dx * size, y + dy * size, r * size
        draw.ellipse([cx - radius * 1.3, cy - radius * 0.7, cx + radius * 1.3, cy + radius * 0.7], fill=(240, 245, 248))


def _draw_person(draw: ImageDraw.ImageDraw, x: float, y: float, height: float, step: float) -> None:
    swing = math.sin(step) * height * 0.14
    hip, shoulder = y - height * 0.45, y - height * 0.8
    for direction in (1, -1):
        draw.line([(x, hip), (x + direction * swing, y)], fill=(44, 52, 70), width=max(3, int(height * 0.09)))
        draw.line([(x, shoulder + 6), (x - direction * swing, hip)], fill=(196, 96, 48), width=max(3, int(height * 0.07)))
    draw.rounded_rectangle([x - height * 0.13, shoulder, x + height * 0.13, hip + 4], 6, fill=(208, 104, 52))
    radius = height * 0.1
    draw.ellipse([x - radius, shoulder - radius * 2.1, x + radius, shoulder - radius * 0.1], fill=(224, 182, 152))


def visitor_position(now: float) -> tuple[float, float, float] | None:
    """Where the visitor stands: x, y and height. None while nobody is there."""
    elapsed = now % VISIT_PERIOD
    if elapsed >= VISIT_LENGTH:
        return None

    route = [(0, 1560, 770, 128), (6, 830, 770, 128), (11, 812, 630, 96), (14, 812, 630, 96), (18, 830, 770, 128), (24, 40, 770, 128)]
    for (t0, *start), (t1, *end) in zip(route, route[1:]):
        if t0 <= elapsed <= t1:
            share = (elapsed - t0) / (t1 - t0)
            return tuple(a + (b - a) * share for a, b in zip(start, end))
    return None


def draw_scene(background: Image.Image, now: float) -> Image.Image:
    world = background.copy()
    draw = ImageDraw.Draw(world)

    for index, (y, size, speed) in enumerate(((90, 34, 3.0), (150, 24, 2.0), (60, 20, 4.0))):
        _draw_cloud(draw, (index * 620 + now * speed) % 1800 - 100, y, size)

    visitor = visitor_position(now)
    if visitor:
        x, y, height = visitor
        _draw_person(draw, x, y, height, now * 7)
    return world


class View:
    """What the camera looks at. Positions run from -1 to 1, zoom from 0 to 1."""

    def __init__(self) -> None:
        self.pan = 0.0
        self.tilt = 0.0
        self.zoom = 0.0

    def move(self, pan: float, tilt: float, zoom: float) -> None:
        self.pan = max(-1.0, min(1.0, self.pan + pan))
        self.tilt = max(-1.0, min(1.0, self.tilt + tilt))
        self.zoom = max(0.0, min(1.0, self.zoom + zoom))

    def box(self) -> tuple[float, float, float, float]:
        width = 1200 - 800 * self.zoom
        height = width * FRAME[1] / FRAME[0]
        left = (WORLD[0] - width) * (self.pan + 1) / 2
        top = (WORLD[1] - height) * (1 - self.tilt) / 2
        return left, top, left + width, top + height


def render(background: Image.Image, view: View, now: float) -> bytes:
    frame = draw_scene(background, now).resize(FRAME, Image.Resampling.BILINEAR, box=view.box())
    draw = ImageDraw.Draw(frame)
    stamp = datetime.fromtimestamp(now).strftime("%Y-%m-%d %H:%M:%S")
    draw.rectangle([0, 0, FRAME[0], 22], fill=(16, 20, 26))
    draw.text((8, 11), "DEMO CAMERA", fill=(236, 240, 244), font=_font(13), anchor="lm")
    draw.text((FRAME[0] - 8, 11), stamp, fill=(236, 240, 244), font=_font(13), anchor="rm")
    return frame.tobytes()
