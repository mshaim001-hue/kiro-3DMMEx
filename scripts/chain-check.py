#!/usr/bin/env python3
"""Compare an engine take with predict() for a chain of ops. No network, no model.
Usage: chain-check.py <orig events.txt> <take events.txt> <ops 'op;op;...'>
Exit 1 when any frame differs; prints metrics (frames compared, max abs error, wait shift checks)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from secondtake.plan import predict


def load(path):
    pos = {}
    for line in Path(path).read_text().splitlines():
        p = line.split()
        if p and p[0] == "pos":
            pos[int(p[1])] = None if p[2] == "offstage" else tuple(map(float, p[2:5]))
    return pos


orig, got, ops = load(sys.argv[1]), load(sys.argv[2]), sys.argv[3].split(";")
want = predict(orig, ops)
bad, worst = [], 0.0
for f in sorted(orig):
    w, g = want[f], got.get(f)
    if w is None or g is None:
        if w != g:
            bad.append((f, w, g))
        continue
    err = max(abs(a - b) for a, b in zip(w, g))
    worst = max(worst, err)
    if err > 2e-3:
        bad.append((f, w, g))
# explicit hold assertions on the engine output: ops are already in the edited timeline, so a wait:F:N means
# the actor stands exactly where it was at frame F during frames F+1..F+N
checked = 0
starts = {int(op.split(":")[3]) for op in ops if op.split(":")[0] != "wait"}   # an op that begins inside a pause moves the actor from that frame on
for op in ops:
    k, *r = op.split(":")
    if k != "wait":
        continue
    f, n = int(r[2]), int(r[3])
    for j in range(1, n + 1):
        if f + j in starts:
            continue
        a, b = got.get(f), got.get(f + j)
        if a is None or b is None or max(abs(x - y) for x, y in zip(a, b)) > 2e-3:
            bad.append((f + j, "held", b))
        checked += 1
print(f"ops={ops}")
print(f"frames compared={len(orig)} max_abs_error={worst:.5f} wait_frames_checked={checked} mismatches={len(bad)}")
for b in bad[:10]:
    print("  MISMATCH frame, want, got:", b)
sys.exit(1 if bad else 0)
