"""Second Take demo server (stdlib only).

One director's note -> model -> validated parameters (plan.py) -> 3DMMEx edits the source .3mm, saves a new
file, reopens it and renders a fresh take (scripts/secondtake-take.sh). One render at a time, with status
and a timeout. Every successful request goes through the real engine.

Environment:
  SECONDTAKE_EXE      3dmovie executable (Linux, debug build: frame dump)
  SECONDTAKE_SOURCE   source .3mm (never modified)
  SECONDTAKE_SCENE    scene config id in secondtake/scenes (default own_column)
  SECONDTAKE_WORK     work directory (default ./st-work)
  SECONDTAKE_TIMEOUT  seconds per render (default 600)
  PORT                default 8080
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from secondtake import nlu
from secondtake.plan import EditError, plan_report, supported_examples
from secondtake.scene import load

ROOT = Path(__file__).resolve().parent.parent
EXE = os.environ.get("SECONDTAKE_EXE", "")
SOURCE = Path(os.environ.get("SECONDTAKE_SOURCE", "")).resolve() if os.environ.get("SECONDTAKE_SOURCE") else None
SCENE_ID = os.environ.get("SECONDTAKE_SCENE", "own_column")
WORK = Path(os.environ.get("SECONDTAKE_WORK", "st-work")).resolve()
TIMEOUT = int(os.environ.get("SECONDTAKE_TIMEOUT", "600"))

MANIFEST, CFG = load(SCENE_ID)
LOCK = threading.Lock()
JOBS: dict[str, dict] = {}


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _render(ops: list[str], outdir: Path) -> dict:
    """Run the engine. ops == [] renders the source unchanged."""
    cmd = [str(ROOT / "scripts/secondtake-take.sh"), EXE, str(SOURCE), ";".join(ops), str(outdir)]
    t0 = time.time()
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT,
                       env={**os.environ, "SECONDTAKE_TRACK": "0:0"})
    log = "\n".join(l for l in (p.stdout + p.stderr).splitlines()
                    if l.startswith(("secondtake", "source sha256", "frames=")) or "Assert" in l or "SOURCE" in l)
    if p.returncode != 0:
        raise RuntimeError(f"движок завершился с кодом {p.returncode}\n{log[-2000:]}")
    m = re.search(r"frames=(\d+)", log)
    return {"seconds": round(time.time() - t0, 1), "frames": int(m.group(1)) if m else None, "log": log}


def _track(outdir: Path) -> dict:
    out = {}
    ev = outdir / "events.txt"
    for line in ev.read_text().splitlines() if ev.exists() else []:
        if line.startswith("pos "):
            p = line.split()
            out[int(p[1])] = None if p[2] == "offstage" else [float(p[2]), float(p[4])]
    return out


def _job(jid: str, command: str):
    job = JOBS[jid]
    try:
        job["status"] = "распознаю команду"
        try:
            params, raw = nlu.parse(command, CFG)
        except nlu.Unsupported as e:
            job.update(status="не применено", error={"problems": [f"вне словаря: {e.reason}"],
                                                     "examples": supported_examples(MANIFEST)}, model=e.raw)
            return
        job["model"] = raw
        job["params"] = {k: (str(v) if v is not None else None) for k, v in params.__dict__.items()}
        try:
            rep = plan_report(params, MANIFEST)
        except EditError as e:
            job.update(status="не применено", error={"problems": e.problems, "examples": e.examples})
            return
        job.update(ops=rep.ops, applied=rep.applied, warnings=rep.warnings)
        if not LOCK.acquire(blocking=False):
            job.update(status="не применено", error={"problems": ["движок занят другим дублем, повторите позже"],
                                                     "examples": []})
            return
        try:
            job["status"] = "движок: правка → сохранение → повторное открытие → рендер"
            before = _sha(SOURCE)
            outdir = WORK / "jobs" / jid
            job["render"] = _render(rep.ops, outdir)
            job["source_unchanged"] = _sha(SOURCE) == before
            job["track"] = _track(outdir)
            job["files"] = {"mp4": f"/files/jobs/{jid}/take.mp4", "3mm": f"/files/jobs/{jid}/take.3mm"}
            job["status"] = "готово"
        finally:
            LOCK.release()
    except subprocess.TimeoutExpired:
        job.update(status="ошибка", error={"problems": [f"рендер не уложился в {TIMEOUT} с"], "examples": []})
    except Exception as e:  # report, never touch the source
        job.update(status="ошибка", error={"problems": [str(e)], "examples": []})


def prepare_original():
    outdir = WORK / "orig"
    if not (outdir / "take.mp4").exists():
        _render([], outdir)
    return {"mp4": "/files/orig/take.mp4", "track": _track(outdir)}


class H(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt, *a):
        pass

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            return self._send(200, (Path(__file__).parent / "web/index.html").read_bytes(), "text/html; charset=utf-8")
        if self.path == "/api/scene":
            return self._send(200, {"title": CFG["title"], "camera": CFG["camera"], "fps": MANIFEST.fps,
                                    "provenance": CFG["provenance"], "examples": supported_examples(MANIFEST),
                                    "original": ORIGINAL, "busy": LOCK.locked()})
        m = re.fullmatch(r"/api/job/([0-9a-f]{32})", self.path)
        if m:
            j = JOBS.get(m.group(1))
            return self._send(200 if j else 404, j or {"error": "нет такой задачи"})
        m = re.fullmatch(r"/files/(orig|jobs/[0-9a-f]{32})/(take\.mp4|take\.3mm)", self.path)
        if m:
            f = WORK / m.group(1) / m.group(2)
            if f.exists():
                ctype = "video/mp4" if f.suffix == ".mp4" else "application/octet-stream"
                extra = {"Content-Disposition": "attachment; filename=second-take.3mm"} if f.suffix == ".3mm" else {}
                return self._send(200, f.read_bytes(), ctype, extra)
        self._send(404, {"error": "not found"})

    def do_POST(self):
        if self.path != "/api/take":
            return self._send(404, {"error": "not found"})
        n = int(self.headers.get("Content-Length", "0"))
        if n > 4000:
            return self._send(413, {"error": "слишком длинная команда"})
        try:
            command = str(json.loads(self.rfile.read(n) or b"{}").get("command", "")).strip()[:500]
        except json.JSONDecodeError:
            return self._send(400, {"error": "ожидается JSON"})
        if not command:
            return self._send(400, {"error": "пустая команда"})
        jid = uuid.uuid4().hex
        JOBS[jid] = {"id": jid, "command": command, "status": "в очереди"}
        threading.Thread(target=_job, args=(jid, command), daemon=True).start()
        self._send(202, {"id": jid})


ORIGINAL: dict = {}

if __name__ == "__main__":
    if not EXE or SOURCE is None or not SOURCE.exists():
        raise SystemExit("нужны SECONDTAKE_EXE и SECONDTAKE_SOURCE")
    WORK.mkdir(parents=True, exist_ok=True)
    ORIGINAL = prepare_original()
    port = int(os.environ.get("PORT", "8080"))
    print(f"Second Take: scene {SCENE_ID}, source {SOURCE}, http://0.0.0.0:{port}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), H).serve_forever()
