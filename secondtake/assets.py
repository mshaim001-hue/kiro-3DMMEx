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
BG_SIZE = (544, 306)  # engine background size (art.BKGD_SIZE); a ready-made crop for a future C++ import path


def wanted(labels: dict) -> bool:
    mode = os.environ.get("SECONDTAKE_ASSETS", "auto")
    if mode == "0" or not nlu.api_key():
        return False
    return mode == "always" or bool(labels.get("actor") or labels.get("object"))


def _clean(x) -> str:
    return " ".join(str(x or "").split())[:60]


def prompts(labels: dict, script: str) -> tuple[str, str]:
    """(wall prompt, actor prompt). Fixed wording, see .kiro/decisions/005 items 25 and 31.
    wall: the centre strip is EMPTY. The scene draws its own 3D post («столб», the occlusion column) there; a post or tree painted
          into the picture cannot be aligned with it (height and thickness of generated objects are not controllable) and
          showed as a brown box over a second object. If the script names another object for 'behind' (a tree), it is painted
          in the centre instead (the user asked for it);
    actor: one big character on a plain white background, so the background can be cut away."""
    actor = _clean(labels.get("actor")) or "a cube"
    obj = _clean(labels.get("object"))   # only set when the script named something that is not the column
    centre = (f"In the exact centre stands one tall thin {obj}, about 2% of the picture width wide. " if obj else
              "Keep the middle of the picture simple and open, one continuous landscape with no visible panel or band: just meadow "
              "and sky there, no pole, no tree, no building, no object, no shadow. ")
    ctx = _clean(script)[:200] if script else ""
    bg = (f"Stage backdrop for a short low-poly 3D animation, wide 16:9, soft golden-hour light. Story: {ctx}. {centre}"
          f"Camera at ground level looking straight ahead: the horizon line runs exactly through the middle of the picture, and the whole "
          f"lower half of the picture is smooth open meadow. Warm peach and golden sky (no blue, no grey), a few big "
          f"smooth low-poly hills and soft clouds far away at the sides. Large simple shapes, soft flat colours, smooth gradients, no small noise or fine detail, "
          f"no text, no characters, no animals.")
    ac = (f"One single character, large and centered, full body: {actor}. Plain solid white background, no ground, no shadow, "
          f"no text, no other objects. Simple bold shapes, soft flat shading, thin dark outline, clear silhouette. "
          f"Colour scheme that stands out against a warm golden-orange meadow: white or light cool grey with small soft accents, "
          f"not brown, not orange, not saturated pink.")
    return bg, ac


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
    def one(item):
        name, prompt, size = item
        try:
            blob, ext = post.muse_image_generate(prompt, size, **kw)
            fn = f"{name.replace('_', '-')}{ext}"
            (outdir / fn).write_bytes(blob)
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
