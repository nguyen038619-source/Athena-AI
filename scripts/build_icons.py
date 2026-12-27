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


BISHOP = """......###......
.....#####.....
......###......
.....#####.....
....####..#....
...####..###...
..####..#####..
..###..######..
..###########..
..###########..
...#########...
....#######....
..###########..
.....#####.....
.....#####.....
.....#####.....
.....#####.....
....#######....
...#########...
.#############.
...............
###############
###############""".split("\n")


def bishop(x, y):
    row, column = int(y*25)-1, int(x*25)-5
    return 0 <= row < 23 and 0 <= column < 15 and BISHOP[row][column] == "#"


ICONS = {
    "bishop": [(bishop, (165, 204, 122))],
    "flake": [(s, WHITE) for s in flake()],
    "send": [(line(.5, .84, .5, .2, .1), WHITE), (line(.5, .18, .24, .44, .1), WHITE), (line(.5, .18, .76, .44, .1), WHITE)],
    "stop": [(polygon((.25, .25), (.75, .25), (.75, .75), (.25, .75)), WHITE)],
    "plus": [(line(.5, .16, .5, .84, .08), WHITE), (line(.16, .5, .84, .5, .08), WHITE)],
    "close": [(line(.25, .25, .75, .75, .09), WHITE), (line(.75, .25, .25, .75, .09), WHITE)],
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
    return struct.pack("<BBBHHBHHHHBB", 0, 0, 2, 0, 0, 0, 0, 0, SIZE, SIZE, 32, 0x28)+rows


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for name, shapes in ICONS.items(): (OUT/(name+".tga")).write_bytes(draw(shapes))
