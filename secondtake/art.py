"""Palette-indexed art for the 3DMM engine (pure Python, no image libraries).

The engine draws 8-bit images in its own 256-colour palette. Cut-out textures use palette index 0 as
transparent (BRender's textured rasterizers skip texel 0), so opaque art never uses index 0.
Backgrounds are 544x306; cut-out textures have power-of-two sides.
"""
from __future__ import annotations

import struct
from pathlib import Path

TRANSPARENT = 0
BKGD_SIZE = (544, 306)


class Palette:
    def __init__(self, rgb: list[tuple[int, int, int]]):
        if len(rgb) != 256:
            raise ValueError("palette must have 256 entries")
        self.rgb = rgb
        self._cache: dict[tuple[int, int, int], int] = {}

    @classmethod
    def load(cls, path: str | Path) -> "Palette":
        rows = [tuple(int(x) for x in line.split()) for line in Path(path).read_text().splitlines() if line.strip()]
        return cls(rows)  # type: ignore[arg-type]

    def nearest(self, rgb: tuple[int, int, int]) -> int:
        """Nearest palette index for an opaque colour (redmean-weighted distance, closer to perception than plain RGB);
        never returns the transparent index 0."""
        hit = self._cache.get(rgb)
        if hit is None:
            r, g, b = rgb
            def dist(i: int) -> float:
                pr, pg, pb = self.rgb[i]
                rm = (pr + r) / 2
                return (2 + rm / 256) * (pr - r) ** 2 + 4 * (pg - g) ** 2 + (2 + (255 - rm) / 256) * (pb - b) ** 2
            hit = min(range(1, 256), key=dist)
            self._cache[rgb] = hit
        return hit
class Image8:
    """Palette-index image; pixels[y][x], row 0 at the top."""

    def __init__(self, w: int, h: int, fill: int = TRANSPARENT):
        self.w, self.h = w, h
        self.px = [bytearray([fill]) * w for _ in range(h)]

    def rect(self, x0, y0, x1, y1, idx):
        for y in range(max(0, int(y0)), min(self.h, int(y1))):
            row = self.px[y]
            for x in range(max(0, int(x0)), min(self.w, int(x1))):
                row[x] = idx

    def ellipse(self, cx, cy, rx, ry, idx):
        for y in range(max(0, int(cy - ry)), min(self.h, int(cy + ry) + 1)):
            dy = (y - cy) / ry
            if abs(dy) > 1:
                continue
            half = rx * (1 - dy * dy) ** 0.5
            row = self.px[y]
            for x in range(max(0, int(cx - half)), min(self.w, int(cx + half) + 1)):
                row[x] = idx

    def vgradient(self, top: tuple[int, int, int], bottom: tuple[int, int, int], pal: Palette):
        for y in range(self.h):
            t = y / max(1, self.h - 1)
            c = tuple(int(a + (b - a) * t) for a, b in zip(top, bottom))
            self.px[y][:] = bytes([pal.nearest(c)]) * self.w  # type: ignore[arg-type]

    def save_bmp(self, path: str | Path, pal: Palette):
        """Top-down 8-bit BMP with the engine palette (negative height, as the engine's reader expects)."""
        row = (self.w + 3) & ~3
        pal_bytes = b"".join(struct.pack("<BBBB", b, g, r, 0) for r, g, b in pal.rgb)
        data = b"".join(bytes(r) + b"\0" * (row - self.w) for r in self.px)
        off = 14 + 40 + len(pal_bytes)
        hdr = struct.pack("<2sIHHI", b"BM", off + len(data), 0, 0, off)
        info = struct.pack("<IiiHHIIiiII", 40, self.w, -self.h, 1, 8, 0, len(data), 2835, 2835, 256, 256)
        Path(path).write_bytes(hdr + info + pal_bytes + data)


BAYER4 = ((0, 8, 2, 10), (12, 4, 14, 6), (3, 11, 1, 9), (15, 7, 13, 5))  # ordered-dither thresholds 0..15


def quantize_rgb(raw: bytes, w: int, h: int, pal: Palette, bits: int = 5, dither: float = 0.0) -> Image8:
    """RGB24 bytes (w*h*3, top row first) -> palette indices, never index 0. Colours are first bucketed to `bits` bits per
    channel so photo-like input needs only a few thousand nearest-colour searches instead of one per pixel.
    dither > 0: 4x4 ordered (Bayer) dither with an amplitude of `dither` levels per channel, which breaks banding of smooth
    gradients on a 256-colour palette; 0 keeps flat regions flat (sprites)."""
    if len(raw) != w * h * 3:
        raise ValueError(f"expected {w * h * 3} bytes of RGB24, got {len(raw)}")
    shift = 8 - bits
    half = (1 << shift) >> 1
    mask = (1 << bits) - 1
    cache: dict[int, int] = {}
    img = Image8(w, h, 1)
    for y in range(h):
        row, base, bay = img.px[y], y * w * 3, BAYER4[y & 3]
        for x in range(w):
            i = base + x * 3
            r, g, b = raw[i], raw[i + 1], raw[i + 2]
            if dither:
                d = (bay[x & 3] - 7.5) / 16.0 * dither
                r, g, b = (min(255, max(0, int(r + d))), min(255, max(0, int(g + d))), min(255, max(0, int(b + d))))
            key = ((r >> shift) << (2 * bits)) | ((g >> shift) << bits) | (b >> shift)
            idx = cache.get(key)
            if idx is None:
                idx = cache[key] = pal.nearest((min(255, ((key >> (2 * bits)) << shift) + half),
                                                min(255, (((key >> bits) & mask) << shift) + half),
                                                min(255, ((key & mask) << shift) + half)))
            row[x] = idx
    return img


def cutout_rgb(raw: bytes, w: int, h: int, pal: Palette, tol: float = 48.0, bits: int = 5) -> Image8:
    """Character on a plain background -> sprite texture: the background colour (median of the border) is removed by a flood
    fill from the border (so same-coloured parts inside the character stay), removed pixels get the transparent index 0, the
    rest is quantized to the engine palette (never index 0). One pixel of edge is also made transparent to avoid a halo."""
    if len(raw) != w * h * 3:
        raise ValueError(f"expected {w * h * 3} bytes of RGB24, got {len(raw)}")
    def px(x, y):
        i = (y * w + x) * 3
        return raw[i], raw[i + 1], raw[i + 2]
    border = [px(x, 0) for x in range(w)] + [px(x, h - 1) for x in range(w)] + [px(0, y) for y in range(h)] + [px(w - 1, y) for y in range(h)]
    bg = tuple(sorted(c[k] for c in border)[len(border) // 2] for k in range(3))
    t2 = tol * tol
    def is_bg(x, y):
        r, g, b = px(x, y)
        return (r - bg[0]) ** 2 + (g - bg[1]) ** 2 + (b - bg[2]) ** 2 <= t2
    seen = bytearray(w * h)
    stack = [(x, y) for x in range(w) for y in (0, h - 1)] + [(x, y) for y in range(h) for x in (0, w - 1)]
    while stack:
        x, y = stack.pop()
        if x < 0 or y < 0 or x >= w or y >= h or seen[y * w + x] or not is_bg(x, y):
            continue
        seen[y * w + x] = 1
        stack += [(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)]
    img = quantize_rgb(raw, w, h, pal, bits)
    for y in range(h):
        for x in range(w):
            near_bg = seen[y * w + x] or any(0 <= x + dx < w and 0 <= y + dy < h and seen[(y + dy) * w + x + dx]
                                             for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))
            if near_bg:
                img.px[y][x] = TRANSPARENT
    # stand on the floor: move the picture down so the lowest opaque row is the last row (feet at the route point)
    rows = [y for y in range(h) if any(v != TRANSPARENT for v in img.px[y])]
    if rows and rows[-1] < h - 1:
        d = h - 1 - rows[-1]
        img.px = [bytearray(w) for _ in range(d)] + img.px[: h - d]
    return img


def read_bmp(path: str | Path) -> Image8:
    """Read a top-down or bottom-up 8-bit uncompressed BMP written by save_bmp (indices only)."""
    b = Path(path).read_bytes()
    off = struct.unpack_from("<I", b, 10)[0]
    w, h = struct.unpack_from("<ii", b, 18)
    bpp = struct.unpack_from("<H", b, 28)[0]
    if bpp != 8:
        raise ValueError("expected 8-bit BMP")
    img = Image8(w, abs(h))
    row = (w + 3) & ~3
    for y in range(abs(h)):
        src = y if h < 0 else abs(h) - 1 - y
        img.px[y][:] = b[off + src * row: off + src * row + w]
    return img
