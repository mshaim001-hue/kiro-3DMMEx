"""Render: restyle a finished engine take as Pixar-style 3D animation with Muse Image. No new engine run.
Strategy (see decision 005): the engine frames of the take (outdir/frames/cel*.dib, 6 fps) are the reference. Restyling every
frame would be 45+ image calls of 10-35 s each, so every Nth frame is restyled (N = ceil(frames / MAX_CALLS), at most
MAX_CALLS = 12 calls, first and last frame always included). The restyled stills are placed on the take's timeline and the
frames between them are cross-faded by ffmpeg (`framerate` filter) up to 30 fps. The engine take is never touched.
Every failure raises RenderError with one short English line; the key is never logged or returned."""
from __future__ import annotations
import math
import os
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from secondtake import post
OUT_MP4, OUT_POSTER = "take-modern.mp4", "take-modern-poster.png"
SIZE = (1280, 720)
FPS_OUT = 30
PROMPT = ("Pixar-style 3D animation still. Redraw this simple low-poly frame as a finished feature-film 3D render: "
          "keep the character's pose, the staging, the camera and the occlusion exactly as in the frame (the character stays "
          "hidden where the post covers it, the post stays in front); do not add or remove characters or objects. "
          "Warm cinematic lighting, soft global illumination, rich materials (soft fur for the character, wood grain for the "
          "post), gentle depth of field, soft contact shadows on the ground. No text, no border, no watermark.")
class RenderError(RuntimeError):
    pass
def max_calls() -> int:
    try:
        return max(2, min(30, int(os.environ.get("SECONDTAKE_RENDER_MAX_CALLS", "12"))))
    except ValueError:
        return 12
def pick(n_frames: int, calls: int) -> list[int]:
    """Indices (0-based) of the frames to restyle: every Nth, N = ceil(frames / calls), first and last always included."""
    if n_frames <= 0:
        return []
    step = max(1, math.ceil(n_frames / calls))
    idx = list(range(0, n_frames, step))
    if idx[-1] != n_frames - 1:
        idx.append(n_frames - 1)
    while len(idx) > calls and len(idx) > 2:   # the forced last frame can push past the budget: drop the one before it
        idx.pop(-2)
    return idx
def _ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise RenderError("ffmpeg is not available")
    return exe
def _run(cmd, run, timeout):
    try:
        r = run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise RenderError("ffmpeg ran out of time")
    if r.returncode != 0:
        raise RenderError("ffmpeg failed: " + (r.stderr or "")[-160:].strip())
def reference_png(dib: Path, dst: Path, run=subprocess.run) -> None:
    """Engine frame (544x306 palette BMP) -> clean 2x PNG for the model (nearest keeps the engine's flat colours)."""
    _run([_ffmpeg(), "-loglevel", "error", "-y", "-f", "image2", "-c:v", "bmp", "-i", str(dib),
          "-vf", "scale=iw*2:ih*2:flags=neighbor", "-frames:v", "1", str(dst)], run, 60)
def normalise(src: Path, dst: Path, run=subprocess.run) -> None:
    w, h = SIZE
    _run([_ffmpeg(), "-loglevel", "error", "-y", "-i", str(src), "-vf",
          f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h}", "-frames:v", "1", str(dst)], run, 60)
def stitch(stills: list[Path], fps: int, n_frames: int, dst: Path, run=subprocess.run) -> None:
    """Stills (one per picked frame, evenly spread over the take) -> MP4 at FPS_OUT with cross-fades; same length as the take."""
    d = dst.parent / "pixar"
    tmp = dst.with_suffix(".part.mp4")
    _run([_ffmpeg(), "-loglevel", "error", "-y", "-framerate", f"{len(stills) * fps}/{n_frames}", "-i", str(d / "n%03d.png"),
          "-vf", f"framerate=fps={FPS_OUT}:scene=100,format=yuv420p", "-an", "-c:v", "libx264", "-crf", "17", "-preset", "fast",
          "-movflags", "+faststart", str(tmp)], run, 120)
    if not tmp.exists() or tmp.stat().st_size == 0:
        raise RenderError("the video was not written")
    tmp.replace(dst)
def render(outdir: Path, refs: list[bytes] = (), fps: int = 6, progress=lambda done, total: None, run=subprocess.run,
           urlopen=None, workers: int = 4) -> dict:
    """Frames -> restyled stills -> take-modern.mp4 + poster. Returns {"calls", "step", "frames", "restyled", "failed"}.
    Raises RenderError. A frame whose call fails twice reuses the nearest restyled frame; fewer than 2 restyled = error."""
    frames = sorted((outdir / "frames").glob("cel*.dib"))
    if len(frames) < 2:
        raise RenderError("There is no take to render")
    if not post.image_enabled():
        raise RenderError("The image model is not available (no key)")
    idx = pick(len(frames), max_calls())
    step = idx[1] - idx[0] if len(idx) > 1 else 1
    work = outdir / "pixar"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir()
    kw = {"urlopen": urlopen} if urlopen else {}
    prompt = PROMPT
    if refs:
        prompt += " The second image is concept art of the same character and the same setting: copy its look, colours and design."
    done = [0]
    def one(item):
        k, i = item
        ref = work / f"ref{k:03d}.png"
        try:
            reference_png(frames[i], ref, run=run)
        except RenderError as e:
            return k, None, str(e)
        err = None
        for _ in range(2):
            try:
                blob, ext = post.muse_image_edit(ref.read_bytes(), refs=refs, prompt=prompt, **kw)
                raw = work / f"raw{k:03d}{ext}"
                raw.write_bytes(blob)
                normalise(raw, work / f"n{k:03d}.png", run=run)
                return k, work / f"n{k:03d}.png", None
            except (RuntimeError, OSError) as e:   # RenderError is a RuntimeError; image_call raises RuntimeError
                err = str(e)
        return k, None, err
    ok: dict[int, Path] = {}
    errors = []
    progress(0, len(idx))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for k, path, err in pool.map(one, list(enumerate(idx, 1))):
            done[0] += 1
            progress(done[0], len(idx))
            if path:
                ok[k] = path
            else:
                errors.append(f"frame {idx[k - 1] + 1}: {err}")
    if len(ok) < 2:
        raise RenderError("The image model did not answer" + (f" ({errors[0]})" if errors else ""))
    ordered = []
    for k in range(1, len(idx) + 1):   # a failed frame copies the nearest restyled one so the timeline stays even
        src = ok.get(k) or ok[min(ok, key=lambda j: abs(j - k))]
        if src != work / f"n{k:03d}.png":
            shutil.copyfile(src, work / f"n{k:03d}.png")
        ordered.append(work / f"n{k:03d}.png")
    stitch(ordered, fps, len(frames), outdir / OUT_MP4, run=run)
    best = ordered[(len(ordered) - 1) // 2]   # poster = the restyled still from the middle of the take
    shutil.copyfile(best, outdir / OUT_POSTER)
    return {"calls": len(idx), "step": step, "frames": len(frames), "restyled": len(ok), "failed": errors}
