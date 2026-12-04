"""Render: restyle a finished engine take as Pixar-style 3D animation with Muse Image. No new engine run.
Strategy (see decision 005, items 41 and 43): the engine frames of the take (outdir/frames/cel*.dib, 6 fps) are the reference.
Every 2nd frame is restyled (N = ceil(frames / MAX_CALLS), MAX_CALLS = 23 by default: 45 frames -> 23 calls, first and last frame
always included). Continuity: every call gets (1) the current engine frame, (2) the previous restyled frame of its lane (the first
restyled frame for the first call of a lane), (3) the concept art. The keys after the first one run in LANES parallel lanes, each
lane in time order, so the character design, materials and light carry over. Stitching holds each restyled still until the next
key and cuts: no cross-fade, so there is never a double or triple rabbit. The engine take is never touched.
Every failure raises RenderError with one short English line; the key is never logged or returned."""
from __future__ import annotations
import math
import os
import shutil
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from secondtake import post
OUT_MP4, OUT_POSTER = "take-modern.mp4", "take-modern-poster.png"
SIZE = (1280, 720)
FPS_OUT = 30
LANES = 4          # parallel lanes of consecutive keys (each lane is sequential)
PROMPT = ("Pixar-style 3D animation still. Redraw this simple low-poly frame as a finished feature-film 3D render: "
          "keep the character's pose, the staging, the camera and the occlusion exactly as in the frame (the character stays "
          "hidden where the post covers it, the post stays in front); do not add or remove characters or objects. "
          "Warm cinematic lighting, soft global illumination, rich materials (soft fur for the character, wood grain for the "
          "post), gentle depth of field, soft contact shadows on the ground. No text, no border, no watermark.")
PREV_PROMPT = (" The FIRST image is the frame to redraw: match its pose and occlusion. The SECOND image is the previous frame of the "
               "same film, already redrawn: keep exactly the same character design, fur, colours, materials, post, ground and "
               "lighting as in it, so the two frames look like consecutive frames of one shot.")
CONCEPT_PROMPT = " The remaining images are concept art of the same character and setting: copy their look and colours."
class RenderError(RuntimeError):
    pass
def max_calls() -> int:
    try:
        return max(2, min(30, int(os.environ.get("SECONDTAKE_RENDER_MAX_CALLS", "23"))))
    except ValueError:
        return 23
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
def stitch(keys: list[Path], idx: list[int], n_frames: int, fps: int, dst: Path, run=subprocess.run) -> None:
    """Hold each restyled still until the next key (hard cut, no blend), at the take's frame rate, then 30 fps by repeating
    frames. Same length as the take."""
    d = dst.parent / "pixar"
    k = 0
    for j in range(n_frames):
        while k + 1 < len(idx) and idx[k + 1] <= j:
            k += 1
        shutil.copyfile(keys[k], d / f"h{j + 1:04d}.png")
    tmp = dst.with_suffix(".part.mp4")
    _run([_ffmpeg(), "-loglevel", "error", "-y", "-framerate", str(fps), "-i", str(d / "h%04d.png"),
          "-vf", f"fps={FPS_OUT},format=yuv420p", "-an", "-c:v", "libx264", "-crf", "17", "-preset", "fast",
          "-movflags", "+faststart", str(tmp)], run, 120)
    if not tmp.exists() or tmp.stat().st_size == 0:
        raise RenderError("the video was not written")
    tmp.replace(dst)
def lanes(ks: list[int], n: int = LANES) -> list[list[int]]:
    """Key numbers after the first one, cut into at most n runs of consecutive keys (each run is restyled in time order)."""
    rest = ks[1:]
    n = max(1, min(n, len(rest)))
    size, extra = divmod(len(rest), n)
    out, i = [], 0
    for q in range(n):
        m = size + (1 if q < extra else 0)
        out.append(rest[i:i + m])
        i += m
    return [x for x in out if x]
def render(outdir: Path, refs: list[bytes] = (), fps: int = 6, progress=lambda done, total: None, run=subprocess.run,
           urlopen=None, workers: int = LANES) -> dict:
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
    ok: dict[int, Path] = {}
    errors = []
    state = {"done": 0}
    total = len(idx)
    lock = threading.Lock()
    def one(k: int, prev: Path | None):
        """Restyle key k (1-based); `prev` = a restyled still to keep continuity with. Returns the restyled path or None."""
        ref = work / f"ref{k:03d}.png"
        err = None
        try:
            reference_png(frames[idx[k - 1]], ref, run=run)
        except RenderError as e:
            err = str(e)
        else:
            imgs = [ref.read_bytes()] + ([prev.read_bytes()] if prev else [])
            prompt = PROMPT + (PREV_PROMPT if prev else "") + (CONCEPT_PROMPT if refs else "")
            for _ in range(2):
                try:
                    blob, ext = post.muse_image_edit(imgs[0], refs=tuple(imgs[1:]) + tuple(refs), prompt=prompt, **kw)
                    raw = work / f"raw{k:03d}{ext}"
                    raw.write_bytes(blob)
                    normalise(raw, work / f"n{k:03d}.png", run=run)
                    err = None
                    break
                except (RuntimeError, OSError) as e:   # RenderError is a RuntimeError; image_call raises RuntimeError
                    err = str(e)
        with lock:
            state["done"] += 1
            progress(state["done"], total)
            if err is None:
                ok[k] = work / f"n{k:03d}.png"
            else:
                errors.append(f"frame {idx[k - 1] + 1}: {err}")
        return ok.get(k)
    progress(0, total)
    ks = list(range(1, total + 1))
    first = one(1, None)                      # the anchor: every lane continues from it
    def lane(run_keys: list[int]):
        prev = first
        for k in run_keys:
            got = one(k, prev)
            prev = got or prev
    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(lane, lanes(ks, workers)))
    if len(ok) < 2:
        raise RenderError("The image model did not answer" + (f" ({errors[0]})" if errors else ""))
    ordered = []
    for k in ks:   # a failed frame holds the nearest restyled one so the timeline stays even
        src = ok.get(k) or ok[min(ok, key=lambda j: abs(j - k))]
        if src != work / f"n{k:03d}.png":
            shutil.copyfile(src, work / f"n{k:03d}.png")
        ordered.append(work / f"n{k:03d}.png")
    stitch(ordered, idx, len(frames), fps, outdir / OUT_MP4, run=run)
    best = ordered[(len(ordered) - 1) // 2]   # poster = the restyled still from the middle of the take
    shutil.copyfile(best, outdir / OUT_POSTER)
    return {"calls": total, "step": step, "frames": len(frames), "restyled": len(ok), "failed": sorted(errors)}
