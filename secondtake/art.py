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
        """Nearest palette index for an opaque colour; never returns the transparent index 0."""
        hit = self._cache.get(rgb)
        if hit is None:
            r, g, b = rgb
            hit = min(range(1, 256), key=lambda i: (self.rgb[i][0] - r) ** 2 * 3 + (self.rgb[i][1] - g) ** 2 * 4
                      + (self.rgb[i][2] - b) ** 2 * 2)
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


def quantize_rgb(raw: bytes, w: int, h: int, pal: Palette, bits: int = 5) -> Image8:
    """RGB24 bytes (w*h*3, top row first) -> palette indices, never index 0. Colours are first bucketed to `bits` bits per
    channel so that photo-like input needs only a few thousand nearest-colour searches instead of one per pixel."""
    if len(raw) != w * h * 3:
        raise ValueError(f"expected {w * h * 3} bytes of RGB24, got {len(raw)}")
    shift = 8 - bits
    half = (1 << shift) >> 1
    cache: dict[int, int] = {}
    img = Image8(w, h, 1)
    for y in range(h):
        row, base = img.px[y], y * w * 3
        for x in range(w):
            i = base + x * 3
            key = ((raw[i] >> shift) << (2 * bits)) | ((raw[i + 1] >> shift) << bits) | (raw[i + 2] >> shift)
            idx = cache.get(key)
            if idx is None:
                r, g, b = ((key >> (2 * bits)) << shift) + half, (((key >> bits) & ((1 << bits) - 1)) << shift) + half, \
                    ((key & ((1 << bits) - 1)) << shift) + half
                idx = cache[key] = pal.nearest((min(r, 255), min(g, 255), min(b, 255)))
            row[x] = idx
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
