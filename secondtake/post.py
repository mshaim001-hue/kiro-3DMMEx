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
from pathlib import Path
from secondtake import nlu

IMAGE_MODEL = "muse-image-1.0"
STYLE_PROMPT = ("Restyle this low-resolution retro 3D render as a clean, modern, high-quality 3D animation still. "
                "Keep the exact composition, camera, object positions, shapes and colours; do not add or remove objects.")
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
        raise RuntimeError("ffmpeg не найден")
    tmp = dst.with_suffix(".part.mp4")
    cmd = [exe, "-loglevel", "error", "-y", "-i", str(src), "-vf", VF, "-an", "-c:v", "libx264", "-crf", "18",
           "-preset", "fast", "-movflags", "+faststart", str(tmp)]
    try:
        r = run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        tmp.unlink(missing_ok=True)
        raise RuntimeError("ffmpeg не уложился во время")
    if r.returncode != 0 or not tmp.exists() or tmp.stat().st_size == 0:
        tmp.unlink(missing_ok=True)
        raise RuntimeError("ffmpeg завершился с ошибкой: " + (r.stderr or "")[-200:].strip())
    tmp.replace(dst)


def key_frame(src: Path, dst_png: Path, run=subprocess.run, at_s: float = 3.0) -> None:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise RuntimeError("ffmpeg не найден")
    r = run([exe, "-loglevel", "error", "-y", "-ss", str(at_s), "-i", str(src), "-frames:v", "1", str(dst_png)],
            capture_output=True, text=True, timeout=60)
    if r.returncode != 0 or not dst_png.exists():
        raise RuntimeError("не удалось взять ключевой кадр")


def _sniff_mime(b: bytes) -> str:
    return "image/webp" if b[:4] == b"RIFF" else "image/jpeg" if b[:3] == b"\xff\xd8\xff" else "image/png"


def image_call(path: str, body: dict, urlopen=urllib.request.urlopen, timeout: float = 120) -> tuple[bytes, str]:
    """POST {base}{path} (images/edits or images/generations). Returns (image bytes, extension). Raises RuntimeError with a
    short message (never the key or the body). On HTTP 400 retries once with the documented minimum (no extra fields)."""
    key = nlu.api_key()
    if not key:
        raise RuntimeError("нет MODEL_API_KEY")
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
    raise RuntimeError(last or "Image API: ошибка")


def muse_image_edit(png: bytes, urlopen=urllib.request.urlopen, timeout: float = 120, refs=(), prompt: str = STYLE_PROMPT):
    """One restyled frame via images/edits (JSON form). `refs` are extra reference images (concept art)."""
    imgs = [{"image_url": f"data:{_sniff_mime(b)};base64," + base64.b64encode(b).decode()} for b in (png, *refs)]
    return image_call("/images/edits", {"model": image_model(), "prompt": prompt, "images": imgs, "n": 1},
                      urlopen=urlopen, timeout=timeout)


def muse_image_generate(prompt: str, size: str = "1792x1024", urlopen=urllib.request.urlopen, timeout: float = 120):
    return image_call("/images/generations", {"model": image_model(), "prompt": prompt, "n": 1, "size": size},
                      urlopen=urlopen, timeout=timeout)


def run(raw: Path, outdir: Path, runner=subprocess.run, urlopen=urllib.request.urlopen, assets: dict | None = None) -> dict:
    """Returns {"status": "ffmpeg only"|"ffmpeg + image"|"unavailable", "modern_mp4": name|None, "poster": name|None,
    "notes": [...]}. Never raises."""
    res = {"status": "unavailable", "modern_mp4": None, "poster": None, "notes": []}
    try:
        ffmpeg_modern(raw, outdir / OUT_MP4, run=runner)
    except Exception as e:  # post is optional: the raw take stays the result
        res["notes"].append(f"modern: {e}")
        return res
    res.update(status="ffmpeg only", modern_mp4=OUT_MP4)
    if not image_enabled():
        res["notes"].append("Muse Image пропущен: нет ключа или отключён (SECONDTAKE_MODERN_IMAGE=0)")
        return res
    try:
        png = outdir / "keyframe.png"
        key_frame(raw, png, run=runner)
        refs, prompt = [], STYLE_PROMPT
        bg = (assets or {}).get("paths", {}).get("concept_bg")
        if bg and Path(bg).exists():  # anchor the poster on the concept art generated from the script
            refs.append(Path(bg).read_bytes())
            prompt += " The second image is concept art of the intended setting: take its style, lighting and mood."
            lab = (assets or {}).get("labels") or {}
            if lab.get("actor") or lab.get("object"):
                prompt += f" The cube stands for: {lab.get('actor') or 'the cube'}; the column stands for: {lab.get('object') or 'the column'}."
        blob, ext = muse_image_edit(png.read_bytes(), urlopen=urlopen, refs=refs, prompt=prompt)
        (outdir / (OUT_POSTER + ext)).write_bytes(blob)
        res.update(status="ffmpeg + image", poster=OUT_POSTER + ext)
    except Exception as e:
        res["notes"].append(f"Muse Image недоступен, остался ffmpeg: {e}")
    return res
