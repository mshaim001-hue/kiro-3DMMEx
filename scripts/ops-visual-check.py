#!/usr/bin/env python3
"""Compare the frames of an edited take with the original take (same scene, cube + column content).
Usage: ops-visual-check.py <orig-frames-dir> <take-frames-dir> <spec> [<spec> ...]   (frame numbers are 1-based, inclusive)
  same:A:B           every pixel of frames A..B is identical to the original (nothing changed yet / the edit was undone)
  differ:A:B         every frame in A..B differs from the original in at least 80 pixels (the edit is visible)
  area:A:B:LO:HI     the actor's pixel count (not wall, not column) relative to the original is between LO and HI (mean over A..B)
Exit 1 when a spec fails; prints the numbers."""
import sys
from collections import Counter
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from secondtake import art

od, td = Path(sys.argv[1]), Path(sys.argv[2])
read = lambda d, n: art.read_bmp(d / f"cel{n - 1:04d}.dib")
f1 = read(od, 1)
cnt = Counter(v for r in f1.px for v in r)
wall, col = cnt.most_common(1)[0][0], cnt.most_common(2)[1][0]


def diff(a, b):
    return sum(x != y for ra, rb in zip(a.px, b.px) for x, y in zip(ra, rb))


def actor_px(f):
    return sum(v not in (wall, col) for r in f.px for v in r)


bad = False
for spec in sys.argv[3:]:
    kind, *r = spec.split(":")
    a, b = int(r[0]), int(r[1])
    if kind in ("same", "differ"):
        ds = [diff(read(od, n), read(td, n)) for n in range(a, b + 1)]
        ok = all(d == 0 for d in ds) if kind == "same" else all(d >= 80 for d in ds)
        print(f"{spec}: changed pixels per frame min={min(ds)} max={max(ds)} -> {'OK' if ok else 'FAIL'}")
    else:
        lo, hi = float(r[2]), float(r[3])
        ratios = [actor_px(read(td, n)) / max(1, actor_px(read(od, n))) for n in range(a, b + 1) if actor_px(read(od, n)) > 200]
        m = sum(ratios) / max(1, len(ratios))
        ok = bool(ratios) and lo <= m <= hi
        print(f"{spec}: actor area ratio mean={m:.2f} over {len(ratios)} frames -> {'OK' if ok else 'FAIL'}")
    bad |= not ok
sys.exit(1 if bad else 0)
