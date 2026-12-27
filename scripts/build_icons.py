#!/usr/bin/env python3
"""Draw the app's icons as TGA files, the only image format its renderer reads. Standard library only."""
import math
from pathlib import Path
import struct

OUT = Path(__file__).resolve().parents[1]/"ui/images"
SIZE, GRID = 96, 4
WHITE = (255, 255, 255)


def line(x1, y1, x2, y2, width):
    def inside(x, y):
        dx, dy = x2-x1, y2-y1
        t = max(0, min(1, ((x-x1)*dx+(y-y1)*dy)/(dx*dx+dy*dy)))
        return math.hypot(x-x1-t*dx, y-y1-t*dy) <= width/2
    return inside


def disc(cx, cy, r): return lambda x, y: math.hypot(x-cx, y-cy) <= r
def frame(l, t, r, b, w): return [line(l, t, r, t, w), line(r, t, r, b, w), line(r, b, l, b, w), line(l, b, l, t, w)]
def ring(cx, cy, r, w): return lambda x, y: abs(math.hypot(x-cx, y-cy)-r) <= w/2


def polygon(*points):
    def inside(x, y):
        hit = False
        for (ax, ay), (bx, by) in zip(points, points[1:]+points[:1]):
            if (ay > y) != (by > y) and x < (bx-ax)*(y-ay)/(by-ay)+ax: hit = not hit
        return hit
    return inside


def flake():
    shapes = []
    for i in range(6):
        a = i*math.pi/3; dx, dy = math.sin(a), -math.cos(a)
        shapes.append(line(.5, .5, .5+dx*.42, .5+dy*.42, .06))
        for side in (-1, 1):
            b = a+side*math.pi/4
            shapes.append(line(.5+dx*.25, .5+dy*.25, .5+dx*.25+math.sin(b)*.14, .5+dy*.25-math.cos(b)*.14, .05))
    return shapes


OUTLINE, DARK, MID, LIGHT, SHINE = (46, 68, 36), (108, 146, 74), (165, 204, 122), (196, 226, 156), (232, 246, 206)
ROWS = 64


def width(y):
    """Half the bishop's width at each of its 64 rows."""
    if y < 2 or y > 61: return 0
    if y <= 8: return max(0, 3.4**2-(y-5)**2)**.5 if y < 8 else 1.8
    if y < 30: return max(1.8 if y < 11 else 0, 11.6*math.sin(math.pi*min(1, ((y-8)/24)**1.4))**.78, 6 if y > 26 else 0)
    if y < 32: return 10.4
    if y < 34: return 6.6
    if y < 36: return 8.8
    if y < 51: return 4.8+4.2*((y-36)/15)**2.2
    if y < 53: return 11.4
    if y < 57: return 12.4+(y-53)*1.1
    return 17.4 if y in (57, 61) else 18.4


def bishop():
    """Flat pixel art: an outline and a few solid tones, as {(column, row): color}."""
    shape = {(x, y) for y in range(ROWS) for x in range(ROWS) if width(y) and abs(x+.5-32) <= width(y)}
    pixels = {}
    for x, y in shape:
        u = (x+.5-32)/width(y)
        edge = any((x+dx, y+dy) not in shape for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))
        cut = (x-37)*.8+(y-17)*.62  # the slit in the hat
        if edge or (10 < y < 25 and x > 31 and abs(cut) < 1.3): color = OUTLINE
        elif y in (32, 33, 36): color = DARK
        elif u > .42: color = DARK
        elif -.72 < u < -.46 and (13 < y < 26 or 38 < y < 50 or 54 < y < 60): color = SHINE
        elif u < -.2: color = LIGHT
        else: color = MID
        pixels[x, y] = color
    return pixels


def draw_bishop(size):
    pixels, rows, grid = bishop(), bytearray(), 8
    for py in range(size):
        for px in range(size):
            colors = [pixels[key] for i in range(grid*grid) if (key := (int((px+(i % grid+.5)/grid)*ROWS/size), int((py+(i//grid+.5)/grid)*ROWS/size))) in pixels]
            r, g, b = (sum(c[i] for c in colors)//len(colors) for i in range(3)) if colors else MID
            rows += bytes((b, g, r, len(colors)*255//(grid*grid)))
    return tga(size, rows)


ICONS = {
    "flake": [(s, WHITE) for s in flake()],
    "send": [(line(.5, .84, .5, .2, .1), WHITE), (line(.5, .18, .24, .44, .1), WHITE), (line(.5, .18, .76, .44, .1), WHITE)],
    "stop": [(polygon((.25, .25), (.75, .25), (.75, .75), (.25, .75)), WHITE)],
    "plus": [(line(.5, .16, .5, .84, .08), WHITE), (line(.16, .5, .84, .5, .08), WHITE)],
    "close": [(line(.25, .25, .75, .75, .09), WHITE), (line(.75, .25, .25, .75, .09), WHITE)],
    "sidebar": [(s, WHITE) for s in frame(.1, .16, .9, .84, .07)]+[(line(.38, .16, .38, .84, .07), WHITE)],
    "dots": [(disc(x, .5, .075), WHITE) for x in (.2, .5, .8)],
    "down": [(line(.22, .38, .5, .66, .09), WHITE), (line(.78, .38, .5, .66, .09), WHITE)],
    "chart": [(line(x, .86, x, top, .13), WHITE) for x, top in ((.2, .58), (.5, .36), (.8, .16))],
    "clock": [(ring(.5, .5, .38, .07), WHITE), (line(.5, .27, .5, .52, .07), WHITE), (line(.5, .52, .66, .62, .07), WHITE)],
    "folder": [(s, WHITE) for s in frame(.1, .28, .9, .84, .07)]+[(line(.1, .28, .1, .18, .07), WHITE), (line(.1, .18, .38, .18, .07), WHITE), (line(.38, .18, .47, .28, .07), WHITE)],
    "laptop": [(s, WHITE) for s in frame(.18, .2, .82, .68, .07)]+[(line(.06, .82, .94, .82, .07), WHITE)],
    "search": [(ring(.42, .42, .28, .08), WHITE), (line(.62, .62, .86, .86, .09), WHITE)],
}


def draw(shapes):
    rows = bytearray()
    for py in range(SIZE):
        for px in range(SIZE):
            total, seen = [0, 0, 0], 0
            for i in range(GRID*GRID):
                x, y = (px+(i % GRID+.5)/GRID)/SIZE, (py+(i//GRID+.5)/GRID)/SIZE
                color = next((c for inside, c in reversed(shapes) if inside(x, y)), None)
                if color: seen += 1; total = [t+c for t, c in zip(total, color)]
            r, g, b = (t//seen for t in total) if seen else WHITE
            rows += bytes((b, g, r, seen*255//(GRID*GRID)))
    return tga(SIZE, rows)


def tga(size, rows): return struct.pack("<BBBHHBHHHHBB", 0, 0, 2, 0, 0, 0, 0, 0, size, size, 32, 0x28)+rows


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for name, shapes in ICONS.items(): (OUT/(name+".tga")).write_bytes(draw(shapes))
    (OUT/"bishop.tga").write_bytes(draw_bishop(256))
    (OUT/"bishop-small.tga").write_bytes(draw_bishop(40))
