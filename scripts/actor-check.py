#!/usr/bin/env python3
"""Check a take rendered with a textured cube against the same take with the plain cube (both with the same wall picture).
Usage: actor-check.py <flat-frames> <wall-frames> <wall+actor-frames> [frame numbers 1-based ...]
  flat   = flat wall, plain cube (reference content): tells where the wall, the column and the cube are
  wall   = Muse wall, plain cube
  actor  = Muse wall, textured cube
Per frame: pixels that differ between `wall` and `actor` must lie (almost) only inside the cube silhouette of `flat`
(nothing else may change: wall and column intact, occlusion intact), and when the cube is visible a good part of its
pixels must have changed (the texture shows). Exit 1 on failure."""
import sys
from collections import Counter
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from secondtake import art

fd, wd, ad = (Path(x) for x in sys.argv[1:4])
frames = [int(x) for x in sys.argv[4:]] or [1]
bad = False
for n in frames:
    name = f"cel{n - 1:04d}.dib"
    f, w, a = art.read_bmp(fd / name), art.read_bmp(wd / name), art.read_bmp(ad / name)
    cnt = Counter(v for r in f.px for v in r)
    wall_idx = cnt.most_common(1)[0][0]
    col_idx = cnt.most_common(2)[1][0]          # the column is one flat colour, the second most common index
    cube = diff = diff_in = diff_out = 0
    for y in range(f.h):
        for x in range(f.w):
            is_cube = f.px[y][x] not in (wall_idx, col_idx)
            cube += is_cube
            if w.px[y][x] != a.px[y][x]:
                diff += 1
                if is_cube:
                    diff_in += 1
                else:
                    diff_out += 1
    tol = max(3, int(0.03 * cube))              # rasteriser edge pixels of the textured faces
    ok = diff_out <= tol and (cube == 0 and diff == diff_out or cube > 0 and diff_in >= 0.4 * cube)
    bad |= not ok
    print(f"frame {n}: cube_px={cube} changed_inside_cube={diff_in} changed_outside_cube={diff_out} (tolerance {tol}) -> "
          f"{'OK' if ok else 'FAIL'}")
sys.exit(1 if bad else 0)
