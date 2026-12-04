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
    assert "NO tree" in calls[0][1]["prompt"] and "дерево" not in calls[0][1]["prompt"] and "заяц" in calls[1][1]["prompt"]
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


def flat_scene(w=160, h=90, bar=None):
    """Sky-to-meadow gradient; optionally a dark vertical bar (x0, x1) from top to bottom: a painted trunk or pole."""
    out = bytearray()
    for y in range(h):
        for x in range(w):
            c = (240 - y // 3, 200 - y // 4, 120 + y // 5)
            if bar and bar[0] <= x < bar[1]:
                c = (110, 70, 40)
            out += bytes(c)
    return bytes(out)


def test_centre_object_score_flags_tall_objects_but_not_empty_pictures():
    assert assets.centre_object_score(flat_scene(), 160, 90) < 0.05
    assert assets.centre_object_score(flat_scene(bar=(78, 82)), 160, 90) > 0.8      # slim pole
    assert assets.centre_object_score(flat_scene(bar=(70, 90)), 160, 90) > 0.8      # thick pillar
    assert assets.centre_object_score(flat_scene(bar=(10, 40)), 160, 90) < 0.05     # a hill at the side is fine


def test_wall_prompt_never_paints_a_centre_object_unless_asked(monkeypatch):
    bg, _ = assets.prompts({"actor": "hare", "object": "tree"}, "Hare hides behind the tree and waits")
    for word in ("NO tree", "NO trunk", "NO foliage", "NO pole", "NO post", "NO column", "NO pillar"):
        assert word in bg
    assert "behind the scenery" in bg and "behind the tree" not in bg     # tall-object words are taken out of the story part
    assert "In the exact centre stands" not in bg
    monkeypatch.setenv("SECONDTAKE_WALL_OBJECT", "1")
    bg2, _ = assets.prompts({"actor": "hare", "object": "tree"}, "x")
    assert "In the exact centre stands one tall thin tree" in bg2
    monkeypatch.delenv("SECONDTAKE_WALL_OBJECT")
    strict, _ = assets.prompts({}, "x", strict=True)
    assert "IMPORTANT" in strict and "IMPORTANT" not in assets.prompts({}, "x")[0]


def test_a_flagged_wall_is_generated_once_more_with_the_strict_prompt(tmp_path, monkeypatch):
    monkeypatch.setenv("MODEL_API_KEY", "k")
    scores = iter([flat_scene(bar=(78, 82)), flat_scene()])          # first picture has a pole, the retry is empty
    monkeypatch.setattr(assets, "decode_rgb", lambda src, w=544, h=306, runner=None, crop=None: next(scores))
    calls = []
    res = assets.run({"actor": "hare"}, "Hare behind the post", tmp_path, urlopen=img_ok(calls))
    prompts_sent = [c[1]["prompt"] for c in calls]
    assert len(calls) == 3 and sum("IMPORTANT" in p for p in prompts_sent) == 1
    assert res["status"] == "degraded" and any("retried" in n for n in res["notes"])
    assert not list(tmp_path.glob("*retry*"))      # the retry file replaced the first picture
