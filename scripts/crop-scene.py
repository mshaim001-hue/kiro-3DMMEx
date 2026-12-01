"""Crop the Second Take scene viewport out of full-screen screenshots of stock 3DMMEx.
The viewport is the bounding box of the exact wall colour of our own background, so the crop contains only
our own content (no studio UI). Prints per-shot pixel counts of wall / column / cube colours."""
import json, subprocess, sys
from collections import Counter
from pathlib import Path
WALL, COLUMN, CUBE = (150, 189, 236), (87, 52, 29), (247, 247, 247)
TOL = 6  # display path may round palette entries


def near(p, c):
    return all(abs(a - b) <= TOL for a, b in zip(p, c))
out = Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True); rows = []
for shot in sorted(Path(sys.argv[1]).glob("*.xwd")):
    streams = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(shot)],
                                        capture_output=True, text=True).stdout or "{}").get("streams")
    if not streams:  # truncated capture while the app was exiting
        rows.append({"shot": shot.name, "unreadable": True}); continue
    probe = streams[0]
    w, h = probe["width"], probe["height"]
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(shot), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         capture_output=True).stdout
    xs, ys = [], []
    for y in range(0, h, 2):
        for x in range(0, w, 2):
            i = (y * w + x) * 3
            if near(tuple(raw[i:i + 3]), WALL):
                xs.append(x); ys.append(y)
    if len(xs) < 2000:
        top = Counter(tuple(raw[i:i + 3]) for i in range(0, len(raw), 3 * 97)).most_common(5)
        rows.append({"shot": shot.name, "scene_visible": False, "size": [w, h], "top_colors": top}); continue
    x0, x1, y0, y1 = min(xs), max(xs) + 2, min(ys), max(ys) + 2
    cnt = {"wall": 0, "column": 0, "cube": 0}
    for y in range(y0, y1):
        for x in range(x0, x1):
            p = tuple(raw[(y * w + x) * 3:(y * w + x) * 3 + 3])
            for k, c in (("wall", WALL), ("column", COLUMN), ("cube", CUBE)):
                if near(p, c):
                    cnt[k] += 1
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(shot), "-vf", f"crop={x1-x0}:{y1-y0}:{x0}:{y0}",
                    str(out / (shot.stem + ".png"))], check=True)
    rows.append({"shot": shot.name, "scene_visible": True, "viewport": [x0, y0, x1 - x0, y1 - y0], **cnt})
for r in rows:
    print(json.dumps(r))
