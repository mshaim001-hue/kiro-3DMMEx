"""Modern post (R5): raw engine take.mp4 -> take-modern.mp4 (+ optional poster). The engine and the .3mm are never touched.
Base path: ffmpeg only (upscale, light sharpen/colour, constant frame rate; CPU, no GPU). Optional: one key frame is
restyled with Muse Image (POST {base}/images/edits) and saved as a poster next to the video. Every failure degrades to
a status string; nothing here raises into the job. The API key is never logged or returned."""
from __future__ import annotations
import base64
import json
import os
import shutil
import subprocess
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from secondtake import nlu

IMAGE_MODEL = "muse-image-1.0"
STYLE_PROMPT = ("Restyle this simple 3D animation frame as a clean, modern, high-quality 3D render with soft cinematic light. "
                "Keep the exact composition, camera, positions and sizes of everything; do not add or remove objects. "
                "The tall brown rectangle is a wooden post: give it wood grain, volume and a soft shadow on the ground. "
                "Give the character soft fur or material detail and a soft contact shadow on the ground. "
                "No text, no frame, no border.")
VF = "scale=iw*2:ih*2:flags=lanczos,unsharp=5:5:0.8:5:5:0.0,eq=contrast=1.06:saturation=1.12,fps=30,format=yuv420p"
OUT_MP4, OUT_POSTER = "take-modern.mp4", "take-modern-poster"


def image_model() -> str:
    return os.environ.get("MUSE_IMAGE_MODEL") or IMAGE_MODEL


def image_enabled() -> bool:
    return os.environ.get("SECONDTAKE_MODERN_IMAGE", "1") != "0" and bool(nlu.api_key())


def ffmpeg_modern(src: Path, dst: Path, run=subprocess.run, timeout: float = 180) -> None:
    """Raises RuntimeError with a short message; never leaves a half-written dst."""
    exe = shutil.which("ffmpeg")
    if not exe:
        raise RuntimeError("ffmpeg not found")
    tmp = dst.with_suffix(".part.mp4")
    cmd = [exe, "-loglevel", "error", "-y", "-i", str(src), "-vf", VF, "-an", "-c:v", "libx264", "-crf", "18",
           "-preset", "fast", "-movflags", "+faststart", str(tmp)]
    try:
        r = run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        tmp.unlink(missing_ok=True)
        raise RuntimeError("ffmpeg ran out of time")
    if r.returncode != 0 or not tmp.exists() or tmp.stat().st_size == 0:
        tmp.unlink(missing_ok=True)
        raise RuntimeError("ffmpeg failed: " + (r.stderr or "")[-200:].strip())
    tmp.replace(dst)


def write_fg_mask(frames_dir: Path, wall_bmp: Path, dst_raw: Path) -> int:
    """One gray byte per pixel, frame after frame: 255 where the engine frame differs from the wall picture (column, actor,
    caption = foreground), 0 where it is exactly the wall (background). Returns the number of frames."""
    from secondtake import art
    wall = art.read_bmp(wall_bmp)
    n = 0
    with open(dst_raw, "wb") as out:
        for f in sorted(Path(frames_dir).glob("cel*.dib")):
            fr = art.read_bmp(f)
            if (fr.w, fr.h) != (wall.w, wall.h):
                raise RuntimeError("frame size does not match the wall picture")
            for ra, rb in zip(fr.px, wall.px):
                out.write(bytes(0 if x == y else 255 for x, y in zip(ra, rb)))
            n += 1
    if not n:
        raise RuntimeError("no engine frames")
    return n


def composite_modern(frames_dir: Path, wall_bmp: Path, clean_bg: Path, dst: Path, fps: int = 6, run=subprocess.run,
                     timeout: float = 240, size: tuple[int, int] = (2176, 1224)) -> None:
    """Modern view without the 256-colour wall: the clean picture the wall was made from is the backdrop, and what the engine
    drew in front of the wall (the column and the actor, 4x smooth upscale) is put over it. Motion is the engine's. Raises
    RuntimeError; the caller falls back to ffmpeg_modern()."""
    exe = shutil.which("ffmpeg")
    if not exe:
        raise RuntimeError("ffmpeg not found")
    from secondtake import assets as assets_mod   # local import: assets imports this module
    wall_crop = assets_mod.WALL_CROP
    w, h = size
    mask = dst.with_suffix(".mask.raw")
    try:
        n = write_fg_mask(frames_dir, wall_bmp, mask)
        from secondtake import art
        fw = art.read_bmp(wall_bmp)
        graph = (f"[0:v]format=rgb24,scale={w}:{h}:flags=lanczos,format=gbrp[fg];"
                 f"[1:v]scale={w}:{h}:flags=bicubic,gblur=sigma=1.4,format=gbrp[m];"
                 f"[2:v]{wall_crop},scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h},format=gbrp[bg];"
                 f"[bg][fg][m]maskedmerge,unsharp=5:5:0.5:5:5:0.0,eq=contrast=1.04:saturation=1.08,fps=30,format=yuv420p")
        tmp = dst.with_suffix(".part.mp4")
        cmd = [exe, "-loglevel", "error", "-y",
               "-framerate", str(fps), "-f", "image2", "-c:v", "bmp", "-i", str(Path(frames_dir) / "cel%04d.dib"),   # as secondtake-take.sh reads them
               "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{fw.w}x{fw.h}", "-framerate", str(fps), "-i", str(mask),
               "-loop", "1", "-framerate", str(fps), "-i", str(clean_bg),
               "-filter_complex", graph, "-frames:v", str(n * 30 // fps), "-an", "-c:v", "libx264", "-crf", "17",
               "-preset", "fast", "-movflags", "+faststart", str(tmp)]
        r = run(cmd, capture_output=True, text=True, timeout=timeout)
        if r.returncode != 0 or not tmp.exists() or tmp.stat().st_size == 0:
            tmp.unlink(missing_ok=True)
            raise RuntimeError("ffmpeg composite: " + (r.stderr or "")[-200:].strip())
        tmp.replace(dst)
    except subprocess.TimeoutExpired:
        raise RuntimeError("composite ran out of time")
    finally:
        mask.unlink(missing_ok=True)


def duration_s(src: Path, run=subprocess.run) -> float:
    exe = shutil.which("ffprobe")
    try:
        r = run([exe, "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(src)],
                capture_output=True, text=True, timeout=30)
        return float(r.stdout.strip())
    except Exception:
        return 7.5  # the 45-frame demo scene at 6 fps


def key_frame(src: Path, dst_png: Path, run=subprocess.run, at_s: float = 3.0) -> None:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise RuntimeError("ffmpeg not found")
    r = run([exe, "-loglevel", "error", "-y", "-ss", f"{at_s:.2f}", "-i", str(src), "-frames:v", "1", str(dst_png)],
            capture_output=True, text=True, timeout=60)
    if r.returncode != 0 or not dst_png.exists():
        raise RuntimeError("could not take a key frame")


def _sniff_mime(b: bytes) -> str:
    return "image/webp" if b[:4] == b"RIFF" else "image/jpeg" if b[:3] == b"\xff\xd8\xff" else "image/png"


def image_call(path: str, body: dict, urlopen=urllib.request.urlopen, timeout: float = 120) -> tuple[bytes, str]:
    """POST {base}{path} (images/edits or images/generations). Returns (image bytes, extension). Raises RuntimeError with a
    short message (never the key or the body). On HTTP 400 retries once with the documented minimum (no extra fields)."""
    key = nlu.api_key()
    if not key:
        raise RuntimeError("MODEL_API_KEY is not set")
    extra = {"reasoning_strength": "low", "tool_enablement": {"enable_web_search": False, "enable_image_search": False,
                                                              "enable_shell": False}}
    last = None
    for payload in ({**body, **extra}, body):
        req = urllib.request.Request(f"{nlu.api_base()}{path}", data=json.dumps(payload).encode(), method="POST",
                                     headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
        try:
            with urlopen(req, timeout=timeout) as r:
                data = json.loads(r.read())
            b64 = data["data"][0]["b64_json"]
            return base64.b64decode(b64), "." + str(data.get("output_format") or "webp").lower().replace("jpeg", "jpg")
        except urllib.error.HTTPError as e:
            last = f"Image API: HTTP {e.code}"
            try:
                msg = str(json.loads(e.read()).get("error", {}).get("message", ""))[:160]
            except Exception:
                msg = ""
            if msg:
                last += ": " + msg.replace(key, "***")
            if e.code != 400:
                break
        except (urllib.error.URLError, OSError, ValueError, KeyError, IndexError, TypeError) as e:
            last = f"Image API: {type(e).__name__}"
            break
    raise RuntimeError(last or "Image API: error")


def muse_image_edit(png: bytes, urlopen=urllib.request.urlopen, timeout: float = 120, refs=(), prompt: str = STYLE_PROMPT):
    """One restyled frame via images/edits (JSON form). `refs` are extra reference images (concept art)."""
    imgs = [{"image_url": f"data:{_sniff_mime(b)};base64," + base64.b64encode(b).decode()} for b in (png, *refs)]
    return image_call("/images/edits", {"model": image_model(), "prompt": prompt, "images": imgs, "n": 1},
                      urlopen=urlopen, timeout=timeout)


def muse_image_generate(prompt: str, size: str = "1792x1024", urlopen=urllib.request.urlopen, timeout: float = 120):
    return image_call("/images/generations", {"model": image_model(), "prompt": prompt, "n": 1, "size": size},
                      urlopen=urlopen, timeout=timeout)


STILL_AT = (0.18, 0.5, 0.82)  # fractions of the take: start, middle, end


def still_count() -> int:
    """How many key frames Muse Image restyles. 1 = only the poster of the modern player (the page shows nothing else);
    SECONDTAKE_MODERN_STILLS=3 also makes the middle and end stills for the API/ZIP."""
    try:
        return max(1, min(len(STILL_AT), int(os.environ.get("SECONDTAKE_MODERN_STILLS", "1"))))
    except ValueError:
        return 1


def run(raw: Path, outdir: Path, runner=subprocess.run, urlopen=urllib.request.urlopen, assets: dict | None = None) -> dict:
    """Returns {"status": "ffmpeg only"|"ffmpeg + image"|"unavailable", "modern_mp4": name|None, "poster": name|None,
    "stills": [names], "notes": [...]}. Never raises. The raw retro take is never modified.
    Modern = post-processing only: ffmpeg grade of the whole take, plus up to 3 key frames restyled by Muse Image (edits),
    each anchored on the concept art of the job (setting and character) when it exists."""
    res = {"status": "unavailable", "modern_mp4": None, "poster": None, "stills": [], "notes": [], "how": None}
    paths = (assets or {}).get("paths", {})
    how = "ffmpeg"
    try:
        if paths.get("frames") and paths.get("wall_bmp") and paths.get("concept_bg") and os.environ.get("SECONDTAKE_COMPOSITE", "1") != "0":
            try:
                composite_modern(Path(paths["frames"]), Path(paths["wall_bmp"]), Path(paths["concept_bg"]), outdir / OUT_MP4, run=runner)
                how = "composite"
            except Exception as e:
                res["notes"].append(f"clean-backdrop composite failed, plain upscale used: {e}")
        if how != "composite":
            ffmpeg_modern(raw, outdir / OUT_MP4, run=runner)
    except Exception as e:  # post is optional: the raw take stays the result
        res["notes"].append(f"modern: {e}")
        return res
    res.update(status="ffmpeg only", modern_mp4=OUT_MP4, how=how)
    if not image_enabled():
        res["notes"].append("Muse Image skipped: no key, or switched off (SECONDTAKE_MODERN_IMAGE=0)")
        return res
    refs, prompt = [], STYLE_PROMPT
    names = []
    for key, what in (("concept_bg", "the setting"), ("concept_actor", "the character")):
        pth = paths.get(key)
        if pth and Path(pth).exists():
            refs.append(Path(pth).read_bytes())
            names.append(what)
    if refs:
        order = ["second", "third"]
        prompt += " The following images are concept art made from the same story, in this order: " + "; ".join(
            f"the {order[i]} image is {what}" for i, what in enumerate(names)) + (
            ". Take their style, lighting and mood, and redraw the character of the first image like the concept character."
            if "the character" in names else ". Take their style, lighting and mood.")
        lab = (assets or {}).get("labels") or {}
        if lab.get("actor") or lab.get("object"):
            prompt += f" The cube/sprite stands for: {lab.get('actor') or 'the actor'}; the column stands for: {lab.get('object') or 'the column'}."
    try:
        src_for_stills = outdir / OUT_MP4 if how == "composite" else raw   # the clean composite gives cleaner stills
        total = duration_s(src_for_stills, run=runner)
        frames = []
        for i, f in enumerate(STILL_AT[:still_count()], 1):
            png = outdir / f"keyframe-{i}.png"
            try:
                key_frame(src_for_stills, png, run=runner, at_s=max(0.0, min(total - 0.2, total * f)))
                frames.append((i, png))
            except Exception as e:
                res["notes"].append(f"frame {i}: {e}")
        def one(item):
            i, png = item
            try:
                blob, ext = muse_image_edit(png.read_bytes(), urlopen=urlopen, refs=refs, prompt=prompt)
                name = (OUT_POSTER if i == 1 else f"take-modern-still-{i}") + ext
                (outdir / name).write_bytes(blob)
                return i, name, None
            except Exception as e:
                return i, None, f"Muse Image, frame {i}: {e}"
        with ThreadPoolExecutor(max_workers=3) as pool:  # each edit takes ~10-35 s: run them together
            for i, name, err in sorted(pool.map(one, frames)):
                if name and i == 1:
                    res["poster"] = name
                elif name:
                    res["stills"].append(name)
                else:
                    res["notes"].append(err)
    except Exception as e:
        res["notes"].append(f"Muse Image unavailable, ffmpeg only: {e}")
    if res["poster"] or res["stills"]:
        res["status"] = "ffmpeg + image"
    return res
