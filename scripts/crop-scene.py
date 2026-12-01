"""Crop the Second Take scene viewport out of full-screen screenshots of stock 3DMMEx.
The viewport is the bounding box of our background's wall colour, so the crop contains only our own content
(no studio UI). The on-screen RGB of a palette entry differs from the engine's frame dump (run 46588231968:
wall 166,202,240 on screen vs 150,189,236 in the dump), so the wall colour is detected: the most common
saturated colour. Prints per-shot counts of wall / column (dark brown) / cube (near white) pixels."""
import json, subprocess, sys
from collections import Counter
from pathlib import Path


def load(shot):
    s = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(shot)],
                                  capture_output=True, text=True).stdout or "{}").get("streams")
    if not s:
        return None
    w, h = s[0]["width"], s[0]["height"]
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(shot), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         capture_output=True).stdout
    return w, h, raw


sat = lambda p: max(p) - min(p) > 40
is_col = lambda p: p[0] > p[1] > p[2] and p[0] - p[2] > 30 and p[0] < 150
is_cube = lambda p: min(p) > 230
out = Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True)
shots = sorted(Path(sys.argv[1]).glob("*.xwd"))
votes = Counter()
for shot in shots:
    d = load(shot)
    if d:
        w, h, raw = d
        votes.update(p for p in (tuple(raw[i:i + 3]) for i in range(0, len(raw), 3 * 97)) if sat(p))
wall = votes.most_common(1)[0][0]
print(json.dumps({"wall_rgb_on_screen": wall}))
for shot in shots:
    d = load(shot)
    if not d:
        print(json.dumps({"shot": shot.name, "unreadable": True})); continue
    w, h, raw = d
    xs, ys = [], []
    for y in range(0, h, 2):
        for x in range(0, w, 2):
            i = (y * w + x) * 3
            if tuple(raw[i:i + 3]) == wall:
                xs.append(x); ys.append(y)
    if len(xs) < 5000:
        print(json.dumps({"shot": shot.name, "scene_visible": False})); continue
    x0, x1, y0, y1 = min(xs), max(xs) + 2, min(ys), max(ys) + 2
    cnt = Counter()
    for y in range(y0, y1):
        for x in range(x0, x1):
            p = tuple(raw[(y * w + x) * 3:(y * w + x) * 3 + 3])
            cnt["wall" if p == wall else "column" if is_col(p) else "cube" if is_cube(p) else "other"] += 1
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(shot), "-vf", f"crop={x1-x0}:{y1-y0}:{x0}:{y0}",
                    str(out / (shot.stem + ".png"))], check=True)
    print(json.dumps({"shot": shot.name, "scene_visible": True, "viewport": [x0, y0, x1 - x0, y1 - y0], **cnt}))
