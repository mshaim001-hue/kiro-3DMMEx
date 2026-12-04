"""Modern post without network or a real ffmpeg: subprocess and HTTP are stubbed."""
import base64
import io
import json
import subprocess
import urllib.error
from pathlib import Path
import pytest
from secondtake import post


class Done:
    def __init__(self, rc=0, err=""):
        self.returncode, self.stderr = rc, err


def fake_ffmpeg(rc=0, err=""):
    """Writes the last argument (the output file) like ffmpeg would."""
    def run(cmd, **kw):
        out = Path(cmd[-1])
        if rc == 0:
            out.write_bytes(b"MP4DATA")
        return Done(rc, err)
    return run


@pytest.fixture(autouse=True)
def env(monkeypatch):
    for v in ("MODEL_API_KEY", "MUSE_IMAGE_MODEL", "SECONDTAKE_MODERN_IMAGE", "MODEL_API_BASE"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setattr(post.shutil, "which", lambda n: "/usr/bin/ffmpeg")


def img_ok(calls):
    def urlopen(req, timeout):
        calls.append((req.full_url, json.loads(req.data)))
        return Resp(json.dumps({"data": [{"b64_json": base64.b64encode(b"IMG").decode()}], "output_format": "webp"}).encode())
    return urlopen


class Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_ffmpeg_only_without_key(tmp_path):
    raw = tmp_path / "take.mp4"; raw.write_bytes(b"RAW")
    res = post.run(raw, tmp_path, runner=fake_ffmpeg())
    assert res["status"] == "ffmpeg only" and res["modern_mp4"] == "take-modern.mp4" and res["poster"] is None
    assert (tmp_path / "take-modern.mp4").read_bytes() == b"MP4DATA" and raw.read_bytes() == b"RAW"


def test_ffmpeg_command_is_upscale_sharpen_cfr(tmp_path):
    seen = {}
    def run(cmd, **kw):
        seen["cmd"] = cmd; Path(cmd[-1]).write_bytes(b"x"); return Done()
    post.ffmpeg_modern(tmp_path / "in.mp4", tmp_path / "out.mp4", run=run)
    vf = seen["cmd"][seen["cmd"].index("-vf") + 1]
    assert "scale=iw*2" in vf and "unsharp" in vf and "fps=30" in vf and "-an" in seen["cmd"]


def test_no_ffmpeg_is_a_status_not_a_crash(tmp_path, monkeypatch):
    monkeypatch.setattr(post.shutil, "which", lambda n: None)
    res = post.run(tmp_path / "take.mp4", tmp_path)
    assert res["status"] == "unavailable" and "ffmpeg not found" in res["notes"][0]


def test_ffmpeg_failure_leaves_no_partial_file(tmp_path):
    res = post.run(tmp_path / "take.mp4", tmp_path, runner=fake_ffmpeg(rc=1, err="boom"))
    assert res["status"] == "unavailable" and "boom" in res["notes"][0]
    assert not list(tmp_path.glob("*.mp4"))


def test_image_poster_on_success_and_key_not_leaked(tmp_path, monkeypatch):
    monkeypatch.setenv("MODEL_API_KEY", "secret-abc")
    raw = tmp_path / "take.mp4"; raw.write_bytes(b"RAW")
    calls = []
    def run(cmd, **kw):
        out = Path(cmd[-1]); out.write_bytes(b"X"); return Done()
    def urlopen(req, timeout):
        calls.append((req.full_url, req.get_header("Authorization"), json.loads(req.data)))
        return Resp(json.dumps({"data": [{"b64_json": base64.b64encode(b"IMG").decode()}], "output_format": "webp"}).encode())
    res = post.run(raw, tmp_path, runner=run, urlopen=urlopen)
    assert res["status"] == "ffmpeg + image" and res["poster"] == "take-modern-poster.webp"
    assert (tmp_path / res["poster"]).read_bytes() == b"IMG"
    url, auth, body = calls[0]
    assert url == "https://api.meta.ai/v1/images/edits" and auth == "Bearer secret-abc"
    assert body["model"] == "muse-image-1.0" and body["images"][0]["image_url"].startswith("data:image/png;base64,")
    assert "secret-abc" not in json.dumps(res)


def test_image_400_retries_minimal_body_then_degrades(tmp_path, monkeypatch):
    monkeypatch.setenv("SECONDTAKE_MODERN_STILLS", "3")
    monkeypatch.setenv("MODEL_API_KEY", "secret-abc")
    raw = tmp_path / "take.mp4"; raw.write_bytes(b"RAW")
    bodies = []
    def urlopen(req, timeout):
        bodies.append(json.loads(req.data))
        raise urllib.error.HTTPError(req.full_url, 400, "bad", {}, io.BytesIO(
            json.dumps({"error": {"message": "unknown field secret-abc"}}).encode()))
    def run(cmd, **kw):
        Path(cmd[-1]).write_bytes(b"X"); return Done()
    res = post.run(raw, tmp_path, runner=run, urlopen=urlopen)
    assert res["status"] == "ffmpeg only" and res["modern_mp4"] and res["poster"] is None and res["stills"] == []
    assert len(bodies) == 6  # three key frames, each: full body, then the documented minimum
    assert sum("reasoning_strength" in b for b in bodies) == 3
    note = " ".join(res["notes"])
    assert "HTTP 400" in note and "secret-abc" not in note


def test_three_stills_are_made_and_anchored_on_concept_art(tmp_path, monkeypatch):
    monkeypatch.setenv("SECONDTAKE_MODERN_STILLS", "3")
    monkeypatch.setenv("MODEL_API_KEY", "k")
    raw = tmp_path / "take.mp4"; raw.write_bytes(b"RAW")
    bg = tmp_path / "concept-bg.webp"; bg.write_bytes(b"RIFFxxxxWEBP")
    ac = tmp_path / "concept-actor.png"; ac.write_bytes(b"\x89PNGxxxx")
    seeks = []
    def run(cmd, **kw):
        if "-ss" in cmd:
            seeks.append(float(cmd[cmd.index("-ss") + 1]))
        Path(cmd[-1]).write_bytes(b"X"); return Done()
    calls = []
    res = post.run(raw, tmp_path, runner=run, urlopen=img_ok(calls),
                   assets={"paths": {"concept_bg": str(bg), "concept_actor": str(ac)}, "labels": {"actor": "заяц", "object": "дерево"}})
    assert res["status"] == "ffmpeg + image" and res["poster"] == "take-modern-poster.webp"
    assert res["stills"] == ["take-modern-still-2.webp", "take-modern-still-3.webp"] and len(calls) == 3
    assert seeks == sorted(seeks) and len(set(seeks)) == 3  # start, middle, end of the take
    body = calls[0][1]
    assert len(body["images"]) == 3 and "character" in body["prompt"] and "заяц" in body["prompt"]


def test_image_can_be_switched_off(tmp_path, monkeypatch):
    monkeypatch.setenv("MODEL_API_KEY", "k"); monkeypatch.setenv("SECONDTAKE_MODERN_IMAGE", "0")
    def urlopen(*a, **k):
        raise AssertionError("no network")
    res = post.run(tmp_path / "take.mp4", tmp_path, runner=fake_ffmpeg(), urlopen=urlopen)
    assert res["status"] == "ffmpeg only"


def make_frames(tmp_path, n=3, w=8, h=4):
    from secondtake import art
    pal = art.Palette([(i, i, i) for i in range(256)])
    wall = art.Image8(w, h, 7)
    wall.save_bmp(tmp_path / "bkgd.bmp", pal)
    (tmp_path / "frames").mkdir()
    for k in range(n):
        fr = art.Image8(w, h, 7)
        fr.px[1][k + 1] = 50          # a "sprite" pixel that moves one column per frame
        fr.save_bmp(tmp_path / "frames" / f"cel{k:04d}.dib", pal)
    return tmp_path / "frames", tmp_path / "bkgd.bmp"


def test_foreground_mask_marks_only_what_differs_from_the_wall(tmp_path):
    frames, wall = make_frames(tmp_path)
    n = post.write_fg_mask(frames, wall, tmp_path / "m.raw")
    raw = (tmp_path / "m.raw").read_bytes()
    assert n == 3 and len(raw) == 3 * 8 * 4
    for k in range(3):
        frame = raw[k * 32:(k + 1) * 32]
        assert [i for i, v in enumerate(frame) if v] == [1 * 8 + k + 1]   # exactly the moving pixel


def test_composite_command_and_fallback_to_plain_modern(tmp_path, monkeypatch):
    frames, wall = make_frames(tmp_path)
    bg = tmp_path / "concept-bg.webp"; bg.write_bytes(b"RIFFxxxxWEBP")
    raw = tmp_path / "take.mp4"; raw.write_bytes(b"R")
    seen = []

    def run(cmd, **kw):
        seen.append(cmd)
        if "-filter_complex" in cmd:
            Path(cmd[-1]).write_bytes(b"COMPOSITE")
        else:
            Path(cmd[-1]).write_bytes(b"PLAIN")
        return Done()
    assets = {"paths": {"frames": str(frames), "wall_bmp": str(wall), "concept_bg": str(bg)}, "labels": {}}
    monkeypatch.delenv("MODEL_API_KEY", raising=False)
    res = post.run(raw, tmp_path, runner=run, assets=assets)
    assert res["how"] == "composite" and (tmp_path / "take-modern.mp4").read_bytes() == b"COMPOSITE"
    graph = seen[0][seen[0].index("-filter_complex") + 1]
    assert "maskedmerge" in graph and "gblur" in graph and "format=gbrp" in graph and "2176" in graph
    cmd = seen[0]
    k = [j for j, c in enumerate(cmd) if c.endswith("cel%04d.dib")][0]
    assert cmd[k - 1] == "-i" and cmd[k - 5:k - 1] == ["-f", "image2", "-c:v", "bmp"]   # .dib is not auto-detected
    assert not (tmp_path / "take-modern.mask.raw").exists()   # the mask file is removed
    # a failing composite falls back to the plain upscale and says so
    def run_bad(cmd, **kw):
        if "-filter_complex" in cmd:
            return Done(1, "no maskedmerge")
        Path(cmd[-1]).write_bytes(b"PLAIN"); return Done()
    res = post.run(raw, tmp_path, runner=run_bad, assets=assets)
    assert res["how"] == "ffmpeg" and (tmp_path / "take-modern.mp4").read_bytes() == b"PLAIN"
    assert any("clean-backdrop composite failed" in n for n in res["notes"])


def test_only_the_poster_is_made_by_default(tmp_path, monkeypatch):
    monkeypatch.setenv("MODEL_API_KEY", "k")
    raw = tmp_path / "take.mp4"; raw.write_bytes(b"RAW")
    def run(cmd, **kw):
        Path(cmd[-1]).write_bytes(b"X"); return Done()
    calls = []
    res = post.run(raw, tmp_path, runner=run, urlopen=img_ok(calls))
    assert len(calls) == 1 and res["poster"] == "take-modern-poster.webp" and res["stills"] == []
