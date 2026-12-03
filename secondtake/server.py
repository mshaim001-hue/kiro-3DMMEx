"""Second Take demo server (stdlib only).

One director's note -> model -> validated parameters (plan.py) -> 3DMMEx edits the source .3mm, saves a new
file, reopens it and renders a fresh take (scripts/secondtake-take.sh). One render at a time: a second request
while the engine is busy gets HTTP 409 with the current status. Each render has a hard timeout; on timeout the
whole engine process group is killed and the source is left untouched.

Environment:
  SECONDTAKE_EXE      3dmovie executable (Linux debug build: frame dump)
  SECONDTAKE_SOURCE   source .3mm (never modified)
  SECONDTAKE_CONTENT  secondtake.3cn (packed into the download ZIP)
  SECONDTAKE_SCENE    scene config id in secondtake/scenes (default own_column)
  SECONDTAKE_WORK     work directory (default ./st-work)
  SECONDTAKE_TIMEOUT  seconds per render (default 300)
  PORT                default 8080
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import threading
import time
import urllib.request
import uuid
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from secondtake import assets, nlu, overlay, post
from secondtake.plan import EditError, plan_script, supported_examples
from secondtake.scene import load

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
EXE = os.environ.get("SECONDTAKE_EXE", "")
SOURCE = Path(os.environ["SECONDTAKE_SOURCE"]).resolve() if os.environ.get("SECONDTAKE_SOURCE") else None
CONTENT = Path(os.environ["SECONDTAKE_CONTENT"]).resolve() if os.environ.get("SECONDTAKE_CONTENT") else None
SCENE_ID = os.environ.get("SECONDTAKE_SCENE", "own_column")
WORK = Path(os.environ.get("SECONDTAKE_WORK", "st-work")).resolve()
TIMEOUT = int(os.environ.get("SECONDTAKE_TIMEOUT", "300"))
ASSET_WAIT = 75  # seconds to wait for concept art before falling back to the flat wall
STARTED = time.time()

MANIFEST, CFG = load(SCENE_ID)
LOCK = threading.Lock()  # held for the whole job: model + engine
JOBS: dict[str, dict] = {}
STATE = {"active": None}
ORIGINAL: dict = {}


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _render(ops: list[str], outdir: Path, job: dict | None = None, exe: str | None = None) -> dict:
    """Run the engine in its own process group. ops == [] renders the source unchanged."""
    cmd = [str(ROOT / "scripts/secondtake-take.sh"), str(exe or EXE), str(SOURCE), ";".join(ops), str(outdir)]
    t0 = time.time()
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True,
                         env={**os.environ, "SECONDTAKE_TRACK": "0:0"})
    lines = []

    def reader():  # stream stage markers into the visible status
        for line in p.stdout:
            lines.append(line.rstrip())
            if job is not None:
                if line.startswith("secondtake: saved"):
                    job["stage"] = "сохранён новый .3mm, повторное открытие"
                elif line.startswith("source sha256"):
                    job["stage"] = "рендер кадров"
                elif line.startswith("frames="):
                    job["stage"] = "сборка MP4"

    rt = threading.Thread(target=reader, daemon=True)
    rt.start()
    try:
        p.wait(timeout=TIMEOUT)  # hard limit even if the engine hangs silently
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL)
        p.wait()
        raise
    rt.join(5)
    log = "\n".join(l for l in lines if l.startswith(("secondtake", "source sha256", "frames=")) or "Assert" in l
                    or "SOURCE" in l)
    if p.returncode != 0:
        tail = "\n".join(l for l in lines[-15:] if "ALSA" not in l and "jack" not in l.lower())
        raise RuntimeError(f"движок завершился с кодом {p.returncode}\n{log[-1500:]}\n{tail}")
    m = re.search(r"frames=(\d+)", log)
    return {"seconds": round(time.time() - t0, 1), "frames": int(m.group(1)) if m else None}


def _track(outdir: Path) -> dict:
    out = {}
    ev = outdir / "events.txt"
    for line in ev.read_text().splitlines() if ev.exists() else []:
        if line.startswith("pos "):
            p = line.split()
            out[int(p[1])] = None if p[2] == "offstage" else [float(p[2]), float(p[4])]
    return out


def _zip(outdir: Path, job: dict) -> Path:
    readme = (HERE / "README_PROJECT.txt").read_text(encoding="utf-8").format(
        applied="; ".join(job.get("applied", [])), command=job["command"])
    z = outdir / "second-take.zip"
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.write(outdir / "take.3mm", "second-take/take.3mm")
        zf.write(outdir / "secondtake.3cn" if (outdir / "secondtake.3cn").exists() else CONTENT, "second-take/secondtake.3cn")
        for extra in (outdir / post.OUT_MP4, *outdir.glob(post.OUT_POSTER + ".*"), *outdir.glob("take-modern-still-*"),
                      *outdir.glob("concept-*")):
            if extra.exists():
                zf.write(extra, f"second-take/{extra.name}")
        zf.writestr("second-take/README.txt", readme)
    return z


def _job(jid: str):
    job = JOBS[jid]
    t0 = time.time()
    try:
        job["stage"] = "распознаю команду (модель)"
        try:
            script, raw = nlu.parse(job["command"], CFG)
        except (nlu.MissingApiKey, nlu.ProviderError) as e:  # message only: no traceback, no key
            job.update(status="ошибка", error={"problems": [f"модель недоступна: {e}"], "examples": []})
            return
        except nlu.Unsupported as e:
            job.update(status="не применено", error={"problems": [f"вне словаря: {e.reason}"],
                                                     "examples": supported_examples(MANIFEST)}, model=e.raw)
            return
        job["model"] = raw
        job["understood"] = list(script.mapping)  # "how we understood": script names -> scene slots
        job["params"] = [{k: (str(v) if v is not None else None) for k, v in b.__dict__.items()} for b in script.beats]
        try:
            rep = plan_script(script, MANIFEST)
        except EditError as e:
            job.update(status="не применено", error={"problems": e.problems, "examples": e.examples})
            return
        job.update(ops=rep.ops, applied=rep.applied, warnings=rep.warnings)
        labels = {m["kind"]: m["said"] for m in script.mapping if m["remapped"]}
        job["labels"] = labels
        box = {}
        athread = threading.Thread(target=lambda: box.update(r=assets.run(labels, job["command"], WORK / "jobs" / jid)), daemon=True)
        athread.start()  # concept art (Muse Image) runs in parallel with the engine; never stops the take
        before = _sha(SOURCE)
        outdir = WORK / "jobs" / jid
        outdir.mkdir(parents=True, exist_ok=True)
        # Wall picture: when concept art is expected, wait for it, quantize to the engine palette and build a job-private
        # engine overlay whose secondtake.3cn has that wall (column, z-buffer and camera unchanged). Any failure: flat wall.
        ov = None
        if assets.wanted(labels):
            job["stage"] = "картинки Muse Image: фон и актёр"
            athread.join(ASSET_WAIT)
            res = box.get("r")
            if res and assets.palette_path().exists():
                made = {}
                for key, make, name in (("concept_bg", assets.make_bkgd_bmp, "bkgd.bmp"),
                                        ("concept_actor", assets.make_actor_cutout_bmp, "actor-cutout.bmp"),
                                        ("concept_actor", assets.make_actor_bmp, "actor.bmp")):
                    if res["paths"].get(key):
                        try:
                            made[name] = make(Path(res["paths"][key]), outdir / name)
                        except Exception as e:
                            res["notes"].append(f"{name}: не подготовлена для движка: {e}")
                bg, cut, cube = made.get("bkgd.bmp"), made.get("actor-cutout.bmp"), made.get("actor.bmp")
                # best to worst: wall + sprite, wall + textured cube, wall only, sprite only, cube only; each failure falls back
                # to the next, and finally to the flat procedural content
                tries = []
                for t in ((bg, cut, "billboard"), (bg, cube, "cube"), (bg, None, "cube"), (None, cut, "billboard"),
                          (None, cube, "cube")):
                    if (t[0], t[1]) != (None, None) and t not in tries:
                        tries.append(t)
                for w, a, shape in tries:
                    try:
                        ov = overlay.build(Path(EXE), outdir, w, actor_bmp=a, actor_shape=shape)
                        shutil.copy2(ov["content"], outdir / "secondtake.3cn")  # the ZIP gets the same content
                        break
                    except Exception as e:
                        ov = None
                        res["notes"].append("в движок не вошло (" + " + ".join(
                            x for x, f in (("фон", w), (f"актёр: {'спрайт' if shape == 'billboard' else 'куб'}", a)) if f) + f"): {e}")
        job["stage"] = "движок: правка маршрута"
        try:
            job["render"] = _render(rep.ops, outdir, job, exe=ov["exe"] if ov else None)
        finally:
            overlay.cleanup(ov)
        job["source_unchanged"] = _sha(SOURCE) == before
        job["track"] = _track(outdir)
        job["stage"] = "современный вид (ffmpeg, Muse Image)"
        athread.join(ASSET_WAIT)
        job["assets"] = box.get("r") or {"status": "skipped", "files": {}, "paths": {}, "labels": labels,
                                           "notes": ["картинки не успели"]}
        wall_in, actor_in = bool(ov and ov["wall"]), bool(ov and ov["actor"])
        job["assets"]["status"] = assets.final_status(job["assets"], wall_in, actor_in)
        job["assets"]["wall_in_engine"], job["assets"]["actor_in_engine"] = wall_in, actor_in
        job["assets"]["actor_shape"] = ov.get("actor_shape") if ov else None
        if wall_in or actor_in:
            job["assets"]["notes"].append("в движке: " + ", ".join(
                x for x, f in (("фон из Muse Image", wall_in), (("актёр из Muse Image (вырезанный спрайт)" if ov and ov.get("actor_shape") == "billboard" else "актёр из Muse Image (текстура куба)"), actor_in)) if f)
                + ("; актёр остаётся концептом" if not actor_in else ""))
        if ov is not None and ov.get("wall"):  # the clean backdrop + engine foreground composite needs these
            job["assets"].setdefault("paths", {}).update(wall_bmp=str(outdir / "bkgd.bmp"), frames=str(outdir / "frames"))
        job["modern"] = post.run(outdir / "take.mp4", outdir, assets=job["assets"])  # never raises; raw take stays primary
        _zip(outdir, job)
        job["files"] = {"mp4": f"/files/jobs/{jid}/take.mp4", "zip": f"/files/jobs/{jid}/second-take.zip"}
        if job["modern"]["modern_mp4"]:
            job["files"]["modern_mp4"] = f"/files/jobs/{jid}/{job['modern']['modern_mp4']}"
        for k, fn in job["assets"]["files"].items():
            job["files"][k] = f"/files/jobs/{jid}/{fn}"
        job["assets"] = {k: v for k, v in job["assets"].items() if k != "paths"}  # no server paths in the API
        if job["modern"]["stills"]:
            job["files"]["modern_stills"] = [f"/files/jobs/{jid}/{n}" for n in job["modern"]["stills"]]
        if job["modern"]["poster"]:
            job["files"]["poster"] = f"/files/jobs/{jid}/{job['modern']['poster']}"
        job["status"] = "готово"
    except subprocess.TimeoutExpired:
        job.update(status="ошибка", error={"problems": [f"рендер не уложился в {TIMEOUT} с и остановлен; исходник не изменён"],
                                           "examples": []})
    except Exception as e:  # report, never touch the source
        job.update(status="ошибка", error={"problems": [str(e)], "examples": []})
    finally:
        job["seconds_total"] = round(time.time() - t0, 1)
        job["stage"] = None
        STATE["active"] = None
        LOCK.release()


def prepare_original():
    outdir = WORK / "orig"
    if not (outdir / "take.mp4").exists():
        _render([], outdir)
    return {"mp4": "/files/orig/take.mp4", "track": _track(outdir)}


FILES = {"take.mp4": ("video/mp4", None), "second-take.zip": ("application/zip", "second-take.zip"),
         "take-modern.mp4": ("video/mp4", None), "take-modern-poster.webp": ("image/webp", None),
         "take-modern-poster.png": ("image/png", None), "take-modern-poster.jpg": ("image/jpeg", None)}


class H(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt, *a):
        pass

    def _busy(self):
        a = STATE["active"]
        j = JOBS.get(a) if a else None
        return {"busy": j is not None, "stage": j and j.get("stage"),
                "seconds": j and round(time.time() - j["t0"], 1)}

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            return self._send(200, (HERE / "web/index.html").read_bytes(), "text/html; charset=utf-8")
        if path == "/healthz":  # readiness: original take rendered (server only listens after it) + model reachable
            llm = bool(nlu.api_key())  # key configured; no network call per probe
            ok = llm and bool(ORIGINAL)
            return self._send(200 if ok else 503, {"ready": ok, "engine": bool(ORIGINAL), "llm": llm,
                                                   "busy": STATE["active"] is not None,
                                                   "uptime": round(time.time() - STARTED)})
        if path == "/api/scene":
            return self._send(200, {"title": CFG["title"], "camera": CFG["camera"], "fps": MANIFEST.fps,
                                    "provenance": CFG["provenance"], "examples": supported_examples(MANIFEST),
                                    "original": ORIGINAL, "timeout": TIMEOUT, "uptime": round(time.time() - STARTED),
                                    "finished": sum(1 for j in JOBS.values() if j["status"] != "в работе"),
                                    **self._busy()})
        m = re.fullmatch(r"/api/job/([0-9a-f]{32})", path)
        if m:
            j = JOBS.get(m.group(1))
            if j and j.get("stage"):
                j["seconds"] = round(time.time() - j["t0"], 1)
            return self._send(200 if j else 404, j or {"error": "нет такой задачи"})
        m = re.fullmatch(r"/files/(orig|jobs/[0-9a-f]{32})/(take\.mp4|second-take\.zip|take-modern\.mp4|take-modern-poster\.(?:webp|png|jpg)|take-modern-still-[23]\.(?:webp|png|jpg)|concept-[a-z0-9-]+\.(?:webp|png|jpg))", path)
        if m:
            f = WORK / m.group(1) / m.group(2)
            if f.exists():
                ctype, name = FILES.get(m.group(2)) or ({"webp": "image/webp", "png": "image/png", "jpg": "image/jpeg"}[m.group(2).rsplit(".", 1)[1]], None)
                dl = self.path.endswith("?download=1")
                extra = {"Content-Disposition": f"attachment; filename={name or 'second-take.mp4'}"} if (name or dl) else {}
                return self._send(200, f.read_bytes(), ctype, extra)
        self._send(404, {"error": "not found"})

    def do_POST(self):
        if self.path != "/api/take":
            return self._send(404, {"error": "not found"})
        n = int(self.headers.get("Content-Length", "0"))
        if n > 4000:
            return self._send(413, {"error": "слишком длинная команда"})
        try:
            command = str(json.loads(self.rfile.read(n) or b"{}").get("command", "")).strip()[:4000]  # script (textarea); API field stays "command"
        except json.JSONDecodeError:
            return self._send(400, {"error": "ожидается JSON"})
        if not command:
            return self._send(400, {"error": "пустая команда"})
        if not LOCK.acquire(blocking=False):  # one render at a time; no queue
            return self._send(409, {"error": "движок занят другим дублем, повторите после завершения", **self._busy()})
        jid = uuid.uuid4().hex
        JOBS[jid] = {"id": jid, "command": command, "status": "в работе", "stage": "в очереди", "t0": time.time()}
        STATE["active"] = jid
        threading.Thread(target=_job, args=(jid,), daemon=True).start()
        self._send(202, {"id": jid})


if __name__ == "__main__":
    for name, v in (("SECONDTAKE_EXE", EXE), ("SECONDTAKE_SOURCE", SOURCE), ("SECONDTAKE_CONTENT", CONTENT)):
        if not v or not Path(v).exists():
            raise SystemExit(f"нужен {name}")
    WORK.mkdir(parents=True, exist_ok=True)
    t = time.time()
    ORIGINAL = prepare_original()
    port = int(os.environ.get("PORT", "8080"))
    print(f"Second Take: scene {SCENE_ID}, source {SOURCE}, original take {time.time() - t:.1f} s, "
          f"http://0.0.0.0:{port}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), H).serve_forever()
