"""Concept art (T9, degraded): Muse Image mocked, no network, no ffmpeg needed."""
import base64
import io
import json
from pathlib import Path
import pytest
from secondtake import assets, post


class Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def img_ok(calls):
    def urlopen(req, timeout):
        calls.append((req.full_url, json.loads(req.data)))
        return Resp(json.dumps({"data": [{"b64_json": base64.b64encode(b"IMG").decode()}], "output_format": "webp"}).encode())
    return urlopen


@pytest.fixture(autouse=True)
def env(monkeypatch):
    for v in ("MODEL_API_KEY", "SECONDTAKE_ASSETS", "MODEL_API_BASE"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setattr(post.shutil, "which", lambda n: None)
    monkeypatch.setattr(assets.shutil, "which", lambda n: None)


def test_skipped_without_key_or_labels(tmp_path, monkeypatch):
    calls = []
    assert assets.run({"actor": "заяц"}, "x", tmp_path, urlopen=img_ok(calls))["status"] == "skipped"  # no key
    monkeypatch.setenv("MODEL_API_KEY", "k")
    assert assets.run({}, "куб за колонной", tmp_path, urlopen=img_ok(calls))["status"] == "skipped"  # default path: no extra images
    assert calls == []


def test_degraded_with_two_requests_and_key_not_leaked(tmp_path, monkeypatch):
    monkeypatch.setenv("MODEL_API_KEY", "secret-xyz")
    calls = []
    res = assets.run({"actor": "заяц", "object": "дерево"}, "Заяц уходит за дерево", tmp_path, urlopen=img_ok(calls))
    assert res["status"] == "degraded" and set(res["files"]) == {"concept_bg", "concept_actor"}
    assert [c[0].rsplit("/", 1)[1] for c in calls] == ["generations", "generations"] and len(calls) == 2
    assert "дерево" in calls[0][1]["prompt"] and "заяц" in calls[1][1]["prompt"]  # an explicit label is honoured
    assert calls[0][1]["model"] == "muse-image-1.0" and calls[0][1]["size"] == "1792x1024"
    assert (tmp_path / res["files"]["concept_bg"]).read_bytes() == b"IMG"
    assert "secret-xyz" not in json.dumps({k: v for k, v in res.items()})


def test_api_failure_is_unavailable_not_an_exception(tmp_path, monkeypatch):
    monkeypatch.setenv("MODEL_API_KEY", "k")
    def boom(req, timeout):
        raise OSError("down")
    res = assets.run({"actor": "заяц"}, "x", tmp_path, urlopen=boom)
    assert res["status"] == "unavailable" and res["files"] == {}


def test_always_mode_and_off_switch(tmp_path, monkeypatch):
    monkeypatch.setenv("MODEL_API_KEY", "k")
    calls = []
    monkeypatch.setenv("SECONDTAKE_ASSETS", "always")
    assert assets.run({}, "x", tmp_path, urlopen=img_ok(calls))["status"] == "degraded"
    monkeypatch.setenv("SECONDTAKE_ASSETS", "0")
    assert assets.run({"actor": "заяц"}, "x", tmp_path, urlopen=img_ok(calls))["status"] == "skipped"


def test_poster_is_anchored_on_concept_art(tmp_path, monkeypatch):
    monkeypatch.setenv("MODEL_API_KEY", "k")
    monkeypatch.setattr(post.shutil, "which", lambda n: "/usr/bin/ffmpeg")
    bg = tmp_path / "concept-bg.webp"; bg.write_bytes(b"RIFFxxxxWEBP")
    raw = tmp_path / "take.mp4"; raw.write_bytes(b"R")
    def run(cmd, **kw):
        Path(cmd[-1]).write_bytes(b"X")
        class D: returncode = 0; stderr = ""
        return D()
    calls = []
    res = post.run(raw, tmp_path, runner=run, urlopen=img_ok(calls),
                   assets={"paths": {"concept_bg": str(bg)}, "labels": {"actor": "заяц", "object": "дерево"}})
    assert res["status"] == "ffmpeg + image"
    body = calls[0][1]
    assert len(body["images"]) == 2 and body["images"][1]["image_url"].startswith("data:image/webp;base64,")
    assert "заяц" in body["prompt"] and "дерево" in body["prompt"]
