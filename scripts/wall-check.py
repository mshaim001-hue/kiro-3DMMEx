#!/usr/bin/env python3
"""Compare engine frames of the same take rendered with the flat wall and with a Muse wall picture.
Usage: wall-check.py <flat-frames-dir> <wall-frames-dir> [frame numbers 1-based ...]
Asserts, per frame: every pixel that is not the flat wall colour (column, cube, overlay text) is identical in both renders
(occlusion and motion unchanged), and most wall pixels changed. Exit 1 on failure; prints the numbers."""
import sys
from collections import Counter
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from secondtake import art

flat_dir, wall_dir = Path(sys.argv[1]), Path(sys.argv[2])
frames = [int(x) for x in sys.argv[3:]] or [1]
bad = False
for n in frames:
    name = f"cel{n - 1:04d}.dib"
    a, b = art.read_bmp(flat_dir / name), art.read_bmp(wall_dir / name)
    assert (a.w, a.h) == (b.w, b.h), "frame sizes differ"
    wall_idx = Counter(v for r in a.px for v in r).most_common(1)[0][0]
    fg = fg_diff = bg = bg_changed = 0
    for ra, rb in zip(a.px, b.px):
        for x in range(a.w):
            if ra[x] != wall_idx:
                fg += 1
                fg_diff += ra[x] != rb[x]
            else:
                bg += 1
                bg_changed += rb[x] != wall_idx
    ok = fg_diff == 0 and bg > 0 and bg_changed / bg >= 0.8
    bad |= not ok
    print(f"frame {n}: {a.w}x{a.h} wall_index={wall_idx} foreground_px={fg} foreground_changed={fg_diff} "
          f"wall_px={bg} wall_changed={bg_changed} ({100 * bg_changed / max(1, bg):.1f}%) -> {'OK' if ok else 'FAIL'}")
sys.exit(1 if bad else 0)
