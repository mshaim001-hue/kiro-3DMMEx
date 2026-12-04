"""T9 (stage 2): concept art from the script via Muse Image. The wall picture goes into the engine (server.py: palette ->
SECONDTAKE_BKGD_BMP -> overlay); the actor picture stays a concept image.

Status "degraded" = pictures only beside the take (wall not built into the engine, see final_status). Why the actor is not
inserted and why the wall needed an engine change: the 3D scene content (secondtake.3cn) is built by C++ with a flat
background and a depth map that makes the column occlude the cube; a generated picture has no matching depth map, so
using it as the engine background would break `occlusion_verified`. Also the engine palette (3dmovie.chk) is only available
inside the engine, and the headless palette is task T27 (not touched). So the images stay beside the take
(files.concept_*) and anchor the modern poster (post.py). See .kiro/decisions/005 (item 16).
At most 2 image requests per take, run in parallel with the engine render. No key -> status "skipped"; failures never stop a take."""
from __future__ import annotations
import os
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from secondtake import nlu, post

WALL_DITHER = 14.0  # Bayer amplitude (levels per channel); 8 bands, 20+ is noisy (previews of iteration 1)
WALL_BITS = 6       # colour buckets before the palette search
# Framing of the wall picture: the engine's column stands on the floor line at 64% of the frame height, but generated pictures put
# their ground edge at 65-72% (it does not obey "horizon in the middle"), so the posts hover above the meadow. Cropping the bottom
# 70% of the picture, centred, brings that edge to 50-60%. The clean backdrop of the modern composite uses the same crop.
WALL_CROP_H, WALL_CROP_TOP = 0.7, 0.3
WALL_CROP = f"crop=iw*{WALL_CROP_H}:ih*{WALL_CROP_H}:iw*{round((1 - WALL_CROP_H) / 2, 4)}:ih*{WALL_CROP_TOP}"
CENTRE_LIMIT = 0.25  # centre_object_score above this = a painted tall object (poles score 0.8+, empty pictures 0.0-0.1)
BG_SIZE = (544, 306)  # engine background size (art.BKGD_SIZE); a ready-made crop for a future C++ import path


def wanted(labels: dict) -> bool:
    mode = os.environ.get("SECONDTAKE_ASSETS", "auto")
    if mode == "0" or not nlu.api_key():
        return False
    return mode == "always" or bool(labels.get("actor") or labels.get("object"))


def _clean(x) -> str:
    return " ".join(str(x or "").split())[:60]


# Words that would make the model paint a tall object in the middle of the wall: removed from the story part of the prompt.
_TALL = re.compile(r"(?i)\b(tree|trees|trunk|pole|poles|post|posts|column|columns|pillar|pillars|stake|stick|pine|oak|"
                   r"столб\w*|колонн\w*|дерев\w*|пн\w*|ствол\w*|сосн\w*|ёлк\w*|елк\w*)\b")

EMPTY_CENTRE = ("The exact centre of the picture is plain open ground and sky: a separate 3D post will be placed there later, so do "
                "NOT paint it. Paint NO tree, NO trunk, NO foliage, NO pole, NO post, NO column, NO pillar, NO tower, NO sign, "
                "no tall or vertical object and no shadow of one anywhere in the middle third of the picture. Only open meadow "
                "and sky there, one continuous landscape with no visible panel or band. ")
EMPTY_CENTRE_STRICT = ("IMPORTANT: the whole middle third of the picture, from the top edge to the bottom edge, must be only smooth "
                       "sky and flat meadow. Absolutely nothing stands there. Put hills, clouds and rocks only at the far left and "
                       "far right sides. ")


def prompts(labels: dict, script: str, strict: bool = False) -> tuple[str, str]:
    """(wall prompt, actor prompt). Fixed wording, see .kiro/decisions/005 items 25, 31 and 35.
    wall: the centre is EMPTY for every script (also when the script says tree or post): the scene draws its own 3D post there,
          and anything painted under it (a trunk with a crown sticking out above the box) is wrong. The story part of the prompt
          has tall-object words removed. `strict` repeats the rule more firmly (used for the retry). Setting the env
          SECONDTAKE_WALL_OBJECT=1 paints a named object in the centre again (labels["object"]).
    actor: one big character on a plain white background, so the background can be cut away."""
    actor = _clean(labels.get("actor")) or "a cube"
    obj = _clean(labels.get("object")) if os.environ.get("SECONDTAKE_WALL_OBJECT") == "1" else ""
    centre = f"In the exact centre stands one tall thin {obj}, about 2% of the picture width wide. " if obj else EMPTY_CENTRE
    if strict and not obj:
        centre += EMPTY_CENTRE_STRICT
    ctx = _clean(_TALL.sub("scenery", script))[:200] if script else ""
    bg = (f"Stage backdrop for a short low-poly 3D animation, wide 16:9, soft golden-hour light. Mood from this story: {ctx}. {centre}"
          f"Camera at ground level looking straight ahead: the horizon line runs exactly through the middle of the picture, and the whole "
          f"lower half of the picture is smooth open meadow. Warm peach and golden sky (no blue, no grey), a few big "
          f"smooth low-poly hills and soft clouds far away at the sides. Large simple shapes, soft flat colours, smooth gradients, "
          f"no small noise or fine detail, no text, no characters, no animals.")
    ac = (f"One single character, large and centered, full body: {actor}. Plain solid white background, no ground, no shadow, "
          f"no text, no other objects. Simple bold shapes, soft flat shading, thin dark outline, clear silhouette. "
          f"Colour scheme that stands out against a warm golden-orange meadow: white or light cool grey with small soft accents, "
          f"not brown, not orange, not saturated pink.")
    return bg, ac


def centre_object_score(raw: bytes, w: int, h: int) -> float:
    """Longest run of rows (as a fraction of the height) in which a thin vertical thing in the middle of the picture differs from
    the landscape on both sides: a trunk, a pole, a tower. `raw` is RGB24 of the framed wall picture (small, e.g. 160x90).
    Smooth gradients, clouds and hills at the sides do not count; sky/meadow in the centre does not either."""
    def px(x, y):
        i = (y * w + x) * 3
        return raw[i], raw[i + 1], raw[i + 2]
    cx0, cx1 = int(w * 0.44), int(w * 0.56)
    left = range(int(w * 0.26), int(w * 0.38))
    right = range(int(w * 0.62), int(w * 0.74))
    best = run = 0
    for y in range(int(h * 0.03), int(h * 0.97)):
        side = [px(x, y) for x in (*left, *right)]
        ref = [sum(c[k] for c in side) / len(side) for k in range(3)]
        dev = max(sum(abs(px(x, y)[k] - ref[k]) for k in range(3)) for x in range(cx0, cx1))
        run = run + 1 if dev > 90 else 0
        best = max(best, run)
    return best / h


def run(labels: dict, script: str, outdir: Path, urlopen=None, runner=subprocess.run) -> dict:
    """Never raises. Returns {"status": "degraded"|"skipped"|"unavailable", "files": {name: filename}, "paths": {...},
    "labels": labels, "notes": [...]}."""
    kw = {"urlopen": urlopen} if urlopen else {}
    res = {"status": "skipped", "files": {}, "paths": {}, "labels": labels, "notes": []}
    if not wanted(labels):
        res["notes"].append("нет ключа, нет своих названий в сценарии или SECONDTAKE_ASSETS=0")
        return res
    outdir.mkdir(parents=True, exist_ok=True)
    bg_prompt, actor_prompt = prompts(labels, script)
    def bg_flagged(path: Path) -> float:
        """Score of a tall thing in the centre; 0.0 when it cannot be measured (no ffmpeg): then the picture is accepted."""
        try:
            return centre_object_score(decode_rgb(path, 160, 90, runner=runner, crop=WALL_CROP), 160, 90)
        except Exception:
            return 0.0

    def one(item):
        name, prompt, size = item
        try:
            blob, ext = post.muse_image_generate(prompt, size, **kw)
            fn = f"{name.replace('_', '-')}{ext}"
            (outdir / fn).write_bytes(blob)
            if name == "concept_bg":          # a painted tree/pole in the centre sits under the 3D post: retry once, firmer
                sc = bg_flagged(outdir / fn)
                if sc > CENTRE_LIMIT:
                    blob2, ext2 = post.muse_image_generate(prompts(labels, script, strict=True)[0], size, **kw)
                    fn2 = f"{name.replace('_', '-')}-retry{ext2}"
                    (outdir / fn2).write_bytes(blob2)
                    sc2 = bg_flagged(outdir / fn2)
                    res["notes"].append(f"wall: tall object in the centre (score {sc:.2f}), retried (score {sc2:.2f})")
                    if sc2 < sc:
                        (outdir / fn).unlink(missing_ok=True)
                        fn = f"{name.replace('_', '-')}{ext2}"
                        (outdir / fn2).replace(outdir / fn)
                    else:
                        (outdir / fn2).unlink(missing_ok=True)
            return name, fn, None
        except Exception as e:
            return name, None, f"{name}: {e}"
    jobs = (("concept_bg", bg_prompt, "1792x1024"), ("concept_actor", actor_prompt, "1024x1024"))
    with ThreadPoolExecutor(max_workers=2) as pool:  # a request takes ~35 s; run both at once
        for name, fn, err in pool.map(one, jobs):
            if fn:
                res["files"][name] = fn
                res["paths"][name] = str(outdir / fn)
            else:
                res["notes"].append(err)
    if "concept_bg" in res["files"] and shutil.which("ffmpeg"):  # engine-sized crop for a future import path
        src, dst = res["paths"]["concept_bg"], outdir / "concept-bg-544x306.png"
        try:
            r = runner(["ffmpeg", "-loglevel", "error", "-y", "-i", src, "-vf",
                        f"scale={BG_SIZE[0]}:{BG_SIZE[1]}:force_original_aspect_ratio=increase,crop={BG_SIZE[0]}:{BG_SIZE[1]}",
                        str(dst)], capture_output=True, text=True, timeout=60)
            if r.returncode == 0 and dst.exists():
                res["files"]["concept_bg_544x306"] = dst.name
        except Exception:
            pass
    if res["files"]:
        res["status"] = "degraded"
        res["notes"].append("концепт-картинки сохранены рядом с дублем (decision 005, п. 16 и 18)")
    else:
        res["status"] = "unavailable"
    return res


# ---- wall picture for the engine (stage 2b): concept_bg -> 544x306 -> engine palette indices -> 8-bit BMP -------------
def palette_path() -> Path:
    return Path(os.environ.get("SECONDTAKE_PALETTE") or Path(__file__).parent / "data" / "engine.palette")


def decode_rgb(src: Path, w: int = BG_SIZE[0], h: int = BG_SIZE[1], runner=subprocess.run, crop: str | None = None) -> bytes:
    """Decode any image to w*h RGB24 with ffmpeg: optional framing crop, then scale to cover and centre-crop (16:9 art -> 544x306)."""
    exe = shutil.which("ffmpeg")
    if not exe:
        raise RuntimeError("ffmpeg не найден")
    r = runner([exe, "-loglevel", "error", "-i", str(src), "-vf",
                (crop + "," if crop else "") + f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h}",
                "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, timeout=60)
    if r.returncode != 0 or len(r.stdout) != w * h * 3:
        raise RuntimeError("не удалось подготовить картинку фона 544x306")
    return r.stdout


def make_bkgd_bmp(src: Path, dst: Path, pal=None, runner=subprocess.run) -> Path:
    from secondtake import art
    pal = pal or art.Palette.load(palette_path())
    img = art.quantize_rgb(decode_rgb(src, runner=runner, crop=WALL_CROP), *BG_SIZE, pal, bits=WALL_BITS, dither=WALL_DITHER)
    img.save_bmp(dst, pal)
    return dst


ACTOR_TEX = (128, 128)  # texture sides must be powers of two (BRender)
ACTOR_CUT = (256, 256)  # cut-out sprite texture


def make_actor_bmp(src: Path, dst: Path, pal=None, runner=subprocess.run) -> Path:
    """concept_actor -> 128x128 8-bit BMP in engine palette indices: the skin of the cube (shown on every face)."""
    from secondtake import art
    pal = pal or art.Palette.load(palette_path())
    img = art.quantize_rgb(decode_rgb(src, *ACTOR_TEX, runner=runner), *ACTOR_TEX, pal)
    img.save_bmp(dst, pal)
    return dst


def make_actor_cutout_bmp(src: Path, dst: Path, pal=None, runner=subprocess.run) -> Path:
    """concept_actor -> 256x256 8-bit BMP, plain background removed (palette index 0 = transparent). Raises RuntimeError when
    the cut-out is implausible (nothing removed, or almost everything removed): the caller then uses the cube texture."""
    from secondtake import art
    pal = pal or art.Palette.load(palette_path())
    w, h = ACTOR_CUT
    img = art.cutout_rgb(decode_rgb(src, w, h, runner=runner), w, h, pal)
    opaque = sum(1 for r in img.px for v in r if v != art.TRANSPARENT) / (w * h)
    if not 0.03 <= opaque <= 0.85:
        raise RuntimeError(f"вырез не получился (непрозрачных пикселей {opaque:.0%})")
    img.save_bmp(dst, pal)
    return dst


def final_status(res: dict, wall_in_engine: bool, actor_in_engine: bool = False) -> str:
    """in_engine: wall and actor are both in the engine; partial: one of them is; degraded: pictures only beside the take;
    skipped: no pictures."""
    if not res.get("files"):
        return "skipped"
    if wall_in_engine and actor_in_engine:
        return "in_engine"
    return "partial" if (wall_in_engine or actor_in_engine) else "degraded"
