"""Leeward's logo: a sailing boat heeling to leeward, brand blue on a white tile.

Usage: python -I tools/logo.py [--png SIZE FILE] [--svg FILE]

The boat is a vector drawing (tools/logo-boat.svg: one path, Bezier curves,
even-odd fill). This file places it on the tile and makes every use from that
one drawing: the SVG (theme icon, docs/logo.svg) keeps the curves, the raster
images of the Windows icon (tools/build_exe.py) flatten them and fill by
scanline with supersampling. Small sizes (48 px and below, and the theme's
32 px icon) use tools/logo-boat-small.svg, the same boat with bolder lines, so
it stays recognisable in a taskbar. No libraries.

Both drawings are traced from the original artwork (a PNG) with potrace; the
small one from the artwork with its lines grown by 12 px. Tracing is a
one-time step outside the build, which only reads the SVGs.
"""
from __future__ import annotations

import argparse
import bisect
import re
import struct
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
BOAT = HERE / "logo-boat.svg"
BOAT_SMALL = HERE / "logo-boat-small.svg"

BLUE = (0x0F, 0x6C, 0xBD)     # brand blue (src/tokens: --lw-brand-80)
WHITE = (0xFF, 0xFF, 0xFF)
EDGE = (0xD4, 0xE2, 0xF3)     # hairline round the tile, so it shows on white
SIZE, RADIUS, EDGE_WIDTH = 64, 14, 1.0
BOX = (6.0, 4.0, 58.0, 60.0)  # where the boat goes in the tile: x0, y0, x1, y1
SMALL = 48                    # up to this many pixels the bolder drawing is used

Point = tuple[float, float]


# --- the drawing ----------------------------------------------------------------

def _drawing(path: Path) -> tuple[tuple[float, float], str]:
    text = path.read_text(encoding="utf-8")
    w, h = (float(v) for v in re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', text).groups())
    return (w, h), re.search(r' d="([^"]+)"', text)[1]


def _subpaths(d: str, steps: int = 12) -> list[list[Point]]:
    """The path's outlines as polygons (absolute M, L, C, Z only)."""
    tokens = re.findall(r"[MLCZ]|-?\d+(?:\.\d+)?", d)
    out: list[list[Point]] = []
    i, cur, poly = 0, (0.0, 0.0), []
    while i < len(tokens):
        cmd = tokens[i]
        i += 1
        if cmd == "M":
            cur = (float(tokens[i]), float(tokens[i + 1]))
            i += 2
            poly = [cur]
        elif cmd == "L":
            cur = (float(tokens[i]), float(tokens[i + 1]))
            i += 2
            poly.append(cur)
        elif cmd == "C":
            c1, c2, end = ((float(tokens[i + k]), float(tokens[i + k + 1])) for k in (0, 2, 4))
            i += 6
            for s in range(1, steps + 1):
                t = s / steps
                u = 1 - t
                poly.append((u ** 3 * cur[0] + 3 * u * u * t * c1[0] + 3 * u * t * t * c2[0] + t ** 3 * end[0],
                             u ** 3 * cur[1] + 3 * u * u * t * c1[1] + 3 * u * t * t * c2[1] + t ** 3 * end[1]))
            cur = end
        elif cmd == "Z":
            out.append(poly)
    return out


def _placement(size: tuple[float, float]) -> tuple[float, float, float]:
    """Scale and offset that fit the drawing into BOX, centred."""
    w, h = size
    x0, y0, x1, y1 = BOX
    s = min((x1 - x0) / w, (y1 - y0) / h)
    return s, x0 + ((x1 - x0) - w * s) / 2, y0 + ((y1 - y0) - h * s) / 2


def boat(small: bool = False) -> list[list[Point]]:
    """The boat's outlines in the 64x64 tile."""
    size, d = _drawing(BOAT_SMALL if small else BOAT)
    s, tx, ty = _placement(size)
    return [[(tx + x * s, ty + y * s) for x, y in poly] for poly in _subpaths(d)]


# --- SVG ------------------------------------------------------------------------

def _hex(c: tuple[int, int, int]) -> str:
    return "#%02x%02x%02x" % c


def svg(small: bool = False) -> str:
    size, d = _drawing(BOAT_SMALL if small else BOAT)
    s, tx, ty = _placement(size)
    half = EDGE_WIDTH / 2
    return "\n".join([
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">',
        f'  <rect width="64" height="64" rx="{RADIUS}" fill="{_hex(WHITE)}"/>',
        f'  <rect x="{half}" y="{half}" width="{SIZE - EDGE_WIDTH}" height="{SIZE - EDGE_WIDTH}" '
        f'rx="{RADIUS - half}" fill="none" stroke="{_hex(EDGE)}" stroke-width="{EDGE_WIDTH}"/>',
        f'  <path transform="translate({tx:.3f} {ty:.3f}) scale({s:.5f})" fill="{_hex(BLUE)}" fill-rule="evenodd"',
        f'        d="{d}"/>',
        "</svg>",
        "",
    ])


# --- raster -------------------------------------------------------------------

def _in_round_rect(x: float, y: float, inset: float) -> bool:
    lo, hi, r = inset, SIZE - inset, RADIUS - inset
    if not (lo <= x <= hi and lo <= y <= hi):
        return False
    cx = min(max(x, lo + r), hi - r)
    cy = min(max(y, lo + r), hi - r)
    return (x - cx) ** 2 + (y - cy) ** 2 <= r * r


def _crossings(polys: list[list[Point]], y: float) -> list[float]:
    """Sorted x where a horizontal line at y crosses any outline (even-odd)."""
    xs = []
    for poly in polys:
        for (x0, y0), (x1, y1) in zip(poly, poly[1:] + poly[:1]):
            if (y0 <= y) != (y1 <= y):
                xs.append(x0 + (y - y0) * (x1 - x0) / (y1 - y0))
    return sorted(xs)


def pixels(size: int) -> list[bytes]:
    """RGBA rows of the logo at size x size pixels."""
    n = 4 if size <= 64 else 2
    unit = SIZE / size
    outlines = boat(small=size <= SMALL)
    rows = []
    for py in range(size):
        sub_ys = [(py + (sy + 0.5) / n) * unit for sy in range(n)]
        crossings = [_crossings(outlines, y) for y in sub_ys]
        row = bytearray()
        for px in range(size):
            acc = [0, 0, 0, 0]
            for si, y in enumerate(sub_ys):
                for sx in range(n):
                    x = (px + (sx + 0.5) / n) * unit
                    if not _in_round_rect(x, y, 0):
                        continue
                    if bisect.bisect(crossings[si], x) % 2:
                        colour = BLUE
                    elif not _in_round_rect(x, y, EDGE_WIDTH):
                        colour = EDGE
                    else:
                        colour = WHITE
                    acc[0] += colour[0]
                    acc[1] += colour[1]
                    acc[2] += colour[2]
                    acc[3] += 1
            if acc[3]:
                row += bytes((round(acc[0] / acc[3]), round(acc[1] / acc[3]), round(acc[2] / acc[3]),
                              round(255 * acc[3] / (n * n))))
            else:
                row += bytes(4)
        rows.append(bytes(row))
    return rows


def png(size: int) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    raw = b"".join(b"\x00" + row for row in pixels(size))
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


def ico(sizes: tuple[int, ...] = (16, 20, 24, 32, 40, 48, 64, 256)) -> bytes:
    images = [png(s) for s in sizes]
    head = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries = b""
    for size, data in zip(sizes, images):
        entries += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    return head + entries + b"".join(images)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--png", nargs=2, metavar=("SIZE", "FILE"), help="write a PNG")
    ap.add_argument("--svg", metavar="FILE", help="write the SVG")
    args = ap.parse_args(argv)
    if args.png:
        Path(args.png[1]).write_bytes(png(int(args.png[0])))
    if args.svg:
        Path(args.svg).write_text(svg(), encoding="utf-8", newline="\n")
    if not (args.png or args.svg):
        sys.stdout.write(svg())
    return 0


if __name__ == "__main__":
    sys.exit(main())
