"""Milestone test: one transparent cut-out (two poses) and one editable caption.
Usage: cutout-caption-test.py <palette.txt> <work dir> <content.3cn path>   -> writes art + spec.txt
       cutout-caption-test.py --check <palette.txt> <frames dir> <events.txt> -> numeric checks (exit 1 on failure)
"""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from secondtake.art import Image8, Palette, read_bmp, TRANSPARENT

SNOW, SKY, HARE, HARE2, EAR = (225, 232, 240), (150, 170, 205), (176, 132, 92), (120, 80, 160), (240, 190, 190)
CAPTION = "HACKATHON DEADLINE IN 2 HOURS"


def build(pal_path, work, content):
    pal = Palette.load(pal_path); work = Path(work); work.mkdir(parents=True, exist_ok=True)
    bg = Image8(544, 306); bg.vgradient(SKY, SNOW, pal); bg.save_bmp(work / "bg.bmp", pal)
    for i, body in enumerate((HARE, HARE2)):           # pose 1 = different colour, same silhouette
        t = Image8(128, 256)                            # index 0 everywhere else: transparent
        t.ellipse(64, 180, 44, 70, pal.nearest(body))   # body
        t.ellipse(64, 95, 30, 30, pal.nearest(body))    # head
        t.ellipse(48, 40, 9, 40, pal.nearest(EAR)); t.ellipse(80, 40, 9, 40, pal.nearest(EAR))
        t.save_bmp(work / f"hare{i}.bmp", pal)
    spec = f"""content {content}
bkgd 54540001 {work/'bg.bmp'} Test snow
cutout 54540101 3.0 6.0 {work/'hare0.bmp'} {work/'hare1.bmp'} | Test hare
movie {work/'test.3mm'}
scene 54540001
length 18
actor 54540101 1 -3 0 2
pos 7 2 0 2
pose 10 1
text 6 18 100 40 340 70 24 255 255 255 DejaVu Sans|{CAPTION}
end
"""
    (work / "spec.txt").write_text(spec)
    json.dump({"bg": pal.nearest(SKY), "body": [pal.nearest(HARE), pal.nearest(HARE2)]}, open(work / "expect.json", "w"))


def check(pal_path, frames, events):
    pal = Palette.load(pal_path); ok = True
    ev = Path(events).read_text()
    print("tbox lines:", [l for l in ev.splitlines() if l.startswith("tbox")])
    ok &= f'text "{CAPTION}"' in ev                      # editable text stored in the reopened movie
    ok &= "aet 2 " in ev                                  # costume (pose) event present
    body0, body1 = pal.nearest(HARE), pal.nearest(HARE2)
    white = {i for i, c in enumerate(pal.rgb) if min(c) > 235}
    rows = []
    for f in sorted(Path(frames).glob("cel*.dib")):
        n = int(f.stem[3:]) + 1
        img = read_bmp(f)
        cnt = {"idx0": 0, "pose0": 0, "pose1": 0, "white_caption": 0}
        for y in range(img.h):
            row = img.px[y]
            for x in range(img.w):
                p = row[x]
                if p == TRANSPARENT: cnt["idx0"] += 1
                elif p == body0: cnt["pose0"] += 1
                elif p == body1: cnt["pose1"] += 1
                if p in white and 40 <= y < 110 and 100 <= x < 440: cnt["white_caption"] += 1
        rows.append((n, cnt)); print(n, cnt)
    for n, c in rows:
        ok &= c["idx0"] == 0                              # transparent texels never reach the frame
        ok &= (c["pose1"] > 0) == (n >= 10) and (c["pose0"] > 0) == (n < 10)
        ok &= (c["white_caption"] > 0) == (6 <= n < 18)
    print("CHECK", "PASS" if ok else "FAIL"); sys.exit(0 if ok else 1)


if __name__ == "__main__":
    if sys.argv[1] == "--check": check(*sys.argv[2:5])
    else: build(*sys.argv[1:4])
