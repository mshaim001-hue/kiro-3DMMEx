"""Per-job engine overlay: a private copy of the engine install in the job's work dir whose content file
(Microsoft Kids/EXPANSIONS/secondtake.3cn) is rebuilt with a custom wall picture. The shared install and the reference
secondtake.3cn are never modified: everything except the executable and that one file is symlinked."""
from __future__ import annotations
import os
import shutil
import subprocess
from pathlib import Path

CONTENT_REL = Path("Microsoft Kids/EXPANSIONS/secondtake.3cn")
BOOT = "/tmp/secondtake-boot-does-not-exist.3mm"  # -A with a missing file opens a blank movie (see bootstrap.sh)


def mirror(exe: Path, dst: Path) -> Path:
    """Directories are real, files are symlinks, the executable is a copy (the engine may locate its install via the
    executable's own path). Returns the new executable path. The content file is left out for the caller to build."""
    root = exe.parent
    dst.mkdir(parents=True, exist_ok=True)
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root)
        t = dst / rel
        if p.is_dir() and not p.is_symlink():
            t.mkdir(parents=True, exist_ok=True)
        elif rel == CONTENT_REL:
            continue
        elif p == exe:
            shutil.copy2(p, t)
        else:
            t.parent.mkdir(parents=True, exist_ok=True)
            t.symlink_to(p.resolve())
    (dst / CONTENT_REL).parent.mkdir(parents=True, exist_ok=True)
    return dst / exe.name


def build(exe: Path, job_dir: Path, bmp: Path | None = None, run=subprocess.run, timeout: float = 180,
          env: dict | None = None, actor_bmp: Path | None = None, actor_shape: str = "cube") -> dict:
    """Build a job-private engine install whose secondtake.3cn has a picture wall (`bmp`, SECONDTAKE_BKGD_BMP) and/or a
    textured cube (`actor_bmp`, SECONDTAKE_ACTOR_BMP). Returns {"exe", "content", "root", "wall", "actor"}. Raises
    RuntimeError (short message) on any failure; the caller falls back to fewer pictures or to the procedural content."""
    if bmp is None and actor_bmp is None:
        raise RuntimeError("нечего встраивать")
    root = job_dir / "engine"
    shutil.rmtree(root, ignore_errors=True)
    new_exe = mirror(exe, root)
    content = root / CONTENT_REL
    e = {**os.environ, **(env or {}), "SECONDTAKE_BUILD": str(content)}
    e.pop("SECONDTAKE_BKGD_BMP", None)
    e.pop("SECONDTAKE_ACTOR_BMP", None)
    e.pop("SECONDTAKE_ACTOR_SHAPE", None)
    if bmp is not None:
        e["SECONDTAKE_BKGD_BMP"] = str(bmp)
    if actor_bmp is not None:
        e["SECONDTAKE_ACTOR_BMP"] = str(actor_bmp)
        e["SECONDTAKE_ACTOR_SHAPE"] = actor_shape  # "cube" (textured cube) or "billboard" (cut-out sprite)
    try:
        r = run(["xvfb-run", "-a", str(new_exe), "-A", BOOT], env=e, capture_output=True, text=True, timeout=timeout)
    except (subprocess.TimeoutExpired, FileNotFoundError) as ex:
        shutil.rmtree(root, ignore_errors=True)
        raise RuntimeError(f"сборка контента: {type(ex).__name__}")
    out = (r.stdout or "") + (r.stderr or "")
    need = (["wall picture applied"] if bmp is not None else []) + ([f"actor texture applied from {actor_bmp} ({actor_shape})"] if actor_bmp is not None else [])
    if r.returncode != 0 or not content.exists() or content.stat().st_size == 0 or any(n not in out for n in need):
        tail = " | ".join(l for l in out.splitlines() if "secondtake" in l)[-200:]
        shutil.rmtree(root, ignore_errors=True)
        raise RuntimeError(f"движок не собрал контент с картинками (код {r.returncode}): {tail}")
    return {"exe": new_exe, "content": content, "root": root, "wall": bmp is not None, "actor": actor_bmp is not None,
            "actor_shape": actor_shape if actor_bmp is not None else None}


def cleanup(info: dict | None) -> None:
    if info:
        shutil.rmtree(info["root"], ignore_errors=True)
