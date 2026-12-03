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


def build(exe: Path, job_dir: Path, bmp: Path, run=subprocess.run, timeout: float = 180, env: dict | None = None) -> dict:
    """Returns {"exe": Path, "content": Path, "root": Path}. Raises RuntimeError (short message) on any failure; the caller
    falls back to the procedural wall."""
    root = job_dir / "engine"
    shutil.rmtree(root, ignore_errors=True)
    new_exe = mirror(exe, root)
    content = root / CONTENT_REL
    e = {**os.environ, **(env or {}), "SECONDTAKE_BUILD": str(content), "SECONDTAKE_BKGD_BMP": str(bmp)}
    try:
        r = run(["xvfb-run", "-a", str(new_exe), "-A", BOOT], env=e, capture_output=True, text=True, timeout=timeout)
    except (subprocess.TimeoutExpired, FileNotFoundError) as ex:
        shutil.rmtree(root, ignore_errors=True)
        raise RuntimeError(f"сборка контента: {type(ex).__name__}")
    out = (r.stdout or "") + (r.stderr or "")
    if r.returncode != 0 or not content.exists() or content.stat().st_size == 0 or "wall picture applied" not in out:
        tail = " | ".join(l for l in out.splitlines() if "secondtake" in l)[-200:]
        shutil.rmtree(root, ignore_errors=True)
        raise RuntimeError(f"движок не собрал контент с фоном (код {r.returncode}): {tail}")
    return {"exe": new_exe, "content": content, "root": root}


def cleanup(info: dict | None) -> None:
    if info:
        shutil.rmtree(info["root"], ignore_errors=True)
