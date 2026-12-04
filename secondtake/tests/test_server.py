"""HTTP flow of the demo server with a stub engine script: busy guard (409), timeout kill, ZIP contents."""
import importlib
import json
import os
import threading
import time
import urllib.error
import urllib.request
import zipfile
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

STUB = """#!/bin/sh
# args: exe src ops outdir
mkdir -p "$4"; echo "secondtake: saved $4/take.3mm"; [ -n "$STUB_SLEEP" ] && sleep "$STUB_SLEEP"
echo "source sha256 unchanged: x"; cp "$2" "$4/take.3mm"; printf 'pos 1 6 0 2\\n' > "$4/events.txt"
echo "frames=45 distinct=25"; echo mp4 > "$4/take.mp4"
"""


@pytest.fixture()
def srv(tmp_path, monkeypatch):
    (tmp_path / "scripts").mkdir()
    stub = tmp_path / "scripts/secondtake-take.sh"
    stub.write_text(STUB); stub.chmod(0o755)
    src = tmp_path / "front.3mm"; src.write_bytes(b"MOVIE")
    content = tmp_path / "secondtake.3cn"; content.write_bytes(b"CONTENT")
    for k, v in {"SECONDTAKE_EXE": str(stub), "SECONDTAKE_SOURCE": str(src), "SECONDTAKE_CONTENT": str(content),
                 "SECONDTAKE_WORK": str(tmp_path / "work"), "SECONDTAKE_TIMEOUT": "3"}.items():
        monkeypatch.setenv(k, v)
    import secondtake.server as server
    server = importlib.reload(server)
    server.ROOT = tmp_path
    from secondtake import nlu
    real_parse = nlu.parse
    server.real_parse = real_parse
    fake_llm = lambda prompt: {"supported": True, "unsupported_reason": None,
                               "beats": [{"actor": "куб", "behind": "колонна", "pause_s": 2.25}]}
    monkeypatch.setattr(server.nlu, "parse", lambda c, cfg: real_parse("за колонной 2,25", cfg, llm=fake_llm))
    def fake_post(raw, outdir, **kw):  # no ffmpeg / network in server tests
        (outdir / "take-modern.mp4").write_bytes(b"MODERN")
        return {"status": "ffmpeg only", "modern_mp4": "take-modern.mp4", "poster": None, "stills": [], "notes": []}
    monkeypatch.setattr(server.post, "run", fake_post)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.H)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield server, f"http://127.0.0.1:{httpd.server_port}", src
    httpd.shutdown()


def post(base, cmd):
    req = urllib.request.Request(base + "/api/take", data=json.dumps({"command": cmd}).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def wait(base, jid, limit=20):
    for _ in range(limit * 10):
        j = json.loads(urllib.request.urlopen(f"{base}/api/job/{jid}").read())
        if j["status"] != "в работе":
            return j
        time.sleep(0.1)
    raise AssertionError("job did not finish")


def test_busy_guard_and_zip(srv, monkeypatch):
    server, base, src = srv
    monkeypatch.setenv("STUB_SLEEP", "1")
    code1, b1 = post(base, "куб за колонной и пауза 2,25")
    code2, b2 = post(base, "ещё одна")
    assert code1 == 202 and code2 == 409 and b2["busy"]
    j = wait(base, b1["id"])
    assert j["status"] == "готово" and j["source_unchanged"]
    assert "2,25 с → 14 кадров (6 кадров/с) → фактически 2,33 с" in j["applied"][1]
    zf = zipfile.ZipFile(server.WORK / "jobs" / b1["id"] / "second-take.zip")
    assert sorted(zf.namelist()) == ["second-take/README.txt", "second-take/secondtake.3cn", "second-take/take.3mm"]
    assert "EXPANSIONS" in zf.read("second-take/README.txt").decode()
    code3, _ = post(base, "после завершения")  # lock released
    assert code3 == 202


def test_timeout_kills_engine(srv, monkeypatch):
    server, base, src = srv
    monkeypatch.setenv("STUB_SLEEP", "30")
    t = time.time()
    code, b = post(base, "долгий рендер")
    j = wait(base, b["id"])
    assert j["status"] == "ошибка" and "longer than" in j["error"]["problems"][0]
    assert time.time() - t < 15 and src.read_bytes() == b"MOVIE"
    assert post(base, "снова")[0] == 202
def test_missing_key_is_reported_without_traceback(srv, monkeypatch):
    server, base, src = srv
    monkeypatch.delenv("MODEL_API_KEY", raising=False)
    monkeypatch.setattr(server.nlu, "parse", server.real_parse)  # real provider call -> MissingApiKey
    code, b = post(base, "куб за колонной")
    j = wait(base, b["id"])
    assert j["status"] == "ошибка"
    text = " ".join(j["error"]["problems"])
    assert "MODEL_API_KEY" in text and "Traceback" not in text
def upscale(base, jid):
    req = urllib.request.Request(base + "/api/upscale", data=json.dumps({"id": jid}).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def wait_upscale(base, jid, limit=20):
    for _ in range(limit * 10):
        j = json.loads(urllib.request.urlopen(f"{base}/api/job/{jid}").read())
        if j["upscale"]["state"] in ("done", "error"):
            return j
        time.sleep(0.1)
    raise AssertionError("upscale did not finish")


def test_shoot_has_no_modern_and_upscale_builds_it_later(srv):
    server, base, src = srv
    calls = []
    real = server.post.run
    server.post.run = lambda raw, outdir, **kw: (calls.append(raw), real(raw, outdir, **kw))[1]
    code, b = post(base, "куб за колонной и пауза 2,25")
    j = wait(base, b["id"])
    assert j["status"] == "готово" and j["state"] == "done" and j["message"] == "Done"
    assert "modern_mp4" not in j["files"] and calls == [] and j["upscale"] == {"state": "idle"}   # Shoot does not wait for modern
    code, r = upscale(base, b["id"])
    assert code == 202
    j = wait_upscale(base, b["id"])
    assert j["upscale"]["state"] == "done" and j["files"]["modern_mp4"].endswith("/take-modern.mp4")
    assert urllib.request.urlopen(base + j["files"]["modern_mp4"]).read() == b"MODERN"
    assert len(calls) == 1 and calls[0].name == "take.mp4"            # from the existing take, no new engine render
    assert j["render"]["frames"] == 45


def test_upscale_needs_a_finished_take_and_runs_one_at_a_time(srv):
    server, base, src = srv
    assert upscale(base, "0" * 32)[0] == 409                           # unknown job
    code, b = post(base, "куб за колонной и пауза 2,25")
    wait(base, b["id"])
    server.UPSCALE_LOCK.acquire()                                      # another upscale is running
    try:
        assert upscale(base, b["id"])[0] == 409
    finally:
        server.UPSCALE_LOCK.release()
    assert upscale(base, b["id"])[0] == 202
    wait_upscale(base, b["id"])


def test_messages_shown_in_the_page_are_english(srv, monkeypatch):
    server, base, src = srv
    from secondtake import nlu
    monkeypatch.setattr(server.nlu, "parse", lambda c, cfg: (_ for _ in ()).throw(nlu.Unsupported("the camera is fixed", {})))
    code, b = post(base, "turn the camera")
    j = wait(base, b["id"])
    assert j["state"] == "not_applied" and j["message"] == "Not applied: the camera is fixed"
    monkeypatch.delenv("MODEL_API_KEY", raising=False)
    monkeypatch.setattr(server.nlu, "parse", server.real_parse)
    code, b = post(base, "куб за колонной")
    j = wait(base, b["id"])
    assert j["state"] == "error" and j["message"].startswith("Failed: The text model is unavailable: MODEL_API_KEY is not set")
    import re
    assert not re.search("[а-яА-Я]", j["message"])


def _wall_setup(server, monkeypatch, tmp_path, build_ok):
    real = server.real_parse
    fake = lambda prompt: {"supported": True, "unsupported_reason": None,
                           "beats": [{"actor": "заяц", "behind": "дерево", "pause_s": 2.25}]}
    monkeypatch.setattr(server.nlu, "parse", lambda c, cfg: real("за деревом 2,25", cfg, llm=fake))
    pal = tmp_path / "pal"; pal.write_text("\n".join("1 2 3" for _ in range(256)))
    monkeypatch.setattr(server.assets, "palette_path", lambda: pal)
    monkeypatch.setattr(server.assets, "wanted", lambda labels: True)

    def fake_assets(labels, script, outdir, **kw):
        outdir.mkdir(parents=True, exist_ok=True)
        (outdir / "concept-bg.webp").write_bytes(b"IMG"); (outdir / "concept-actor.webp").write_bytes(b"IMG")
        return {"status": "degraded", "files": {"concept_bg": "concept-bg.webp", "concept_actor": "concept-actor.webp"},
                "paths": {"concept_bg": str(outdir / "concept-bg.webp"), "concept_actor": str(outdir / "concept-actor.webp")},
                "labels": labels, "notes": []}
    monkeypatch.setattr(server.assets, "run", fake_assets)
    monkeypatch.setattr(server.assets, "make_bkgd_bmp", lambda src, dst, **kw: (dst.write_bytes(b"BM"), dst)[1])
    monkeypatch.setattr(server.assets, "make_actor_bmp", lambda src, dst, **kw: (dst.write_bytes(b"BM"), dst)[1])
    monkeypatch.setattr(server.assets, "make_actor_cutout_bmp", lambda src, dst, **kw: (dst.write_bytes(b"BM"), dst)[1])
    used = {"calls": []}

    def fake_build(exe, job_dir, bmp=None, actor_bmp=None, actor_shape="cube", **kw):
        used["calls"].append((bmp is not None, actor_bmp is not None, actor_shape if actor_bmp else None))
        if build_ok is not True and (bmp, actor_bmp) != build_ok(bmp, actor_bmp, actor_shape):
            raise RuntimeError("engine said no")
        root = job_dir / "engine"; root.mkdir(parents=True, exist_ok=True)
        (root / "secondtake.3cn").write_bytes(b"CUSTOM-3CN")
        used["built"] = True
        return {"exe": root / "3dmovie", "content": root / "secondtake.3cn", "root": root,
                "wall": bmp is not None, "actor": actor_bmp is not None,
                "actor_shape": actor_shape if actor_bmp is not None else None}
    monkeypatch.setattr(server.overlay, "build", fake_build)
    return used


def test_wall_and_actor_in_engine_give_in_engine_status(srv, monkeypatch, tmp_path):
    server, base, src = srv
    used = _wall_setup(server, monkeypatch, tmp_path, True)
    code, b = post(base, "заяц уходит за дерево")
    j = wait(base, b["id"])
    assert j["status"] == "готово" and used["built"] and used["calls"] == [(True, True, "billboard")]
    assert j["assets"]["status"] == "in_engine" and j["assets"]["wall_in_engine"] and j["assets"]["actor_in_engine"]
    zf = zipfile.ZipFile(server.WORK / "jobs" / b["id"] / "second-take.zip")
    assert zf.read("second-take/secondtake.3cn") == b"CUSTOM-3CN"
    assert not (server.WORK / "jobs" / b["id"] / "engine").exists()  # overlay removed after the render


def test_actor_texture_failure_keeps_the_wall_and_is_partial(srv, monkeypatch, tmp_path):
    server, base, src = srv
    used = _wall_setup(server, monkeypatch, tmp_path, lambda bmp, actor, shape: (bmp, None))  # the engine refuses any actor
    code, b = post(base, "заяц уходит за дерево")
    j = wait(base, b["id"])
    assert j["status"] == "готово" and used["calls"] == [(True, True, "billboard"), (True, True, "cube"), (True, False, None)]
    assert j["assets"]["status"] == "partial" and j["assets"]["wall_in_engine"] and not j["assets"]["actor_in_engine"]
    assert j["assets"]["actor_in_engine"] is False


def test_engine_failure_falls_back_to_flat_content_and_still_renders(srv, monkeypatch, tmp_path):
    server, base, src = srv
    used = _wall_setup(server, monkeypatch, tmp_path, lambda bmp, actor, shape: ("refused", "refused"))  # every build fails
    code, b = post(base, "заяц уходит за дерево")
    j = wait(base, b["id"])
    assert j["status"] == "готово" and j["assets"]["status"] == "degraded"
    assert not j["assets"]["wall_in_engine"] and not j["assets"]["actor_in_engine"]
    assert used["calls"] == [(True, True, "billboard"), (True, True, "cube"), (True, False, None), (False, True, "billboard"), (False, True, "cube")]
    assert any("not built into the engine" in n for n in j["assets"]["notes"])
    zf = zipfile.ZipFile(server.WORK / "jobs" / b["id"] / "second-take.zip")
    assert zf.read("second-take/secondtake.3cn") == b"CONTENT"  # the reference content


def test_cube_texture_is_the_fallback_when_the_sprite_is_refused(srv, monkeypatch, tmp_path):
    server, base, src = srv
    used = _wall_setup(server, monkeypatch, tmp_path, lambda bmp, actor, shape: (bmp, actor) if shape == "cube" else ("no", "no"))
    code, b = post(base, "заяц уходит за дерево")
    j = wait(base, b["id"])
    assert j["status"] == "готово" and used["calls"] == [(True, True, "billboard"), (True, True, "cube")]
    assert j["assets"]["status"] == "in_engine" and j["assets"]["actor_shape"] == "cube"
    assert any("not built into the engine" in n for n in j["assets"]["notes"])


def test_page_is_minimal_english_in_the_agreed_order():
    import re
    from pathlib import Path
    html = (Path(__file__).resolve().parents[1] / "web" / "index.html").read_text(encoding="utf-8")
    assert not re.search("[а-яА-Я]", html)                                   # no Russian anywhere in the page
    body = html[html.index("<body>"):html.index("<script>")]
    order = ["<h1>Second Take</h1>", "<textarea", "Describe the take in plain English. Names like hare or tree are remapped to the "
             "scene’s actor and post.", ">Shoot</button>", 'id="v1"', ">Upscale</button>", 'id="v2"']
    pos = [body.index(x) for x in order]
    assert pos == sorted(pos)
    for gone in ("how we understood", "Как поняли", "provenance", "concept", "poster-strip", "<ul", "<pre", "ZIP", "orig"):
        assert gone not in body
    assert 'id="modern" hidden' in body and 'id="take" hidden' in body        # nothing but the form until a take exists
    assert "api/upscale" in html and html.count("fetch('/api/take'") == 0     # the take goes through post(), upscale is separate


def test_index_is_served(srv):
    server, base, src = srv
    page = urllib.request.urlopen(base + "/").read().decode()
    assert "<h1>Second Take</h1>" in page
