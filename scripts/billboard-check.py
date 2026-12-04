#!/usr/bin/env python3
"""Billboard actor checks. The same take (the cube goes behind the column) rendered three ways:
  flat   = reference content (flat wall, plain cube)       -> tells where the column is
  wall   = Muse wall, plain cube
  sprite = Muse wall, cut-out sprite instead of the cube
Usage: billboard-check.py <flat-frames> <wall-frames> <sprite-frames> [frame numbers 1-based ...]
Asserts per frame: (1) every column pixel of `flat` is unchanged in `sprite` vs `wall` (the column still hides the actor: occlusion),
(2) in the frames given first (actor away from the column) the sprite changed a good number of pixels, and (3) inside the
sprite's bounding box a part of the pixels still equals the wall (transparent texels: a silhouette, not a box)."""
import sys
from collections import Counter
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from secondtake import art

fd, wd, sd = (Path(x) for x in sys.argv[1:4])
frames = [int(x) for x in sys.argv[4:]] or [1]
bad = False
for k, n in enumerate(frames):
    name = f"cel{n - 1:04d}.dib"
    f, w, s = art.read_bmp(fd / name), art.read_bmp(wd / name), art.read_bmp(sd / name)
    cnt = Counter(v for r in f.px for v in r)
    col_idx = cnt.most_common(2)[1][0]
    col = col_bad = diff = 0
    x0 = y0 = 10 ** 9
    x1 = y1 = -1
    for y in range(f.h):
        for x in range(f.w):
            if f.px[y][x] == col_idx:
                col += 1
                col_bad += s.px[y][x] != w.px[y][x]
            if s.px[y][x] != w.px[y][x]:
                diff += 1
                x0, x1, y0, y1 = min(x0, x), max(x1, x), min(y0, y), max(y1, y)
    box = (x1 - x0 + 1) * (y1 - y0 + 1) if diff else 0
    same_in_box = sum(1 for y in range(y0, y1 + 1) for x in range(x0, x1 + 1) if s.px[y][x] == w.px[y][x]) if diff else 0
    first = k == 0
    ok = col_bad == 0 and (not first or (diff >= 400 and box > 0 and same_in_box >= 0.10 * box))
    bad |= not ok
    print(f"frame {n}: column_px={col} column_changed={col_bad} sprite_changed_px={diff} bbox={box} "
          f"transparent_in_bbox={same_in_box} ({100 * same_in_box / max(1, box):.0f}%) -> {'OK' if ok else 'FAIL'}")
sys.exit(1 if bad else 0)
