"""Render strategy and plumbing with a fake ffmpeg and a fake image model (no network, no ffmpeg needed)."""
from pathlib import Path
import pytest
from secondtake import pixar, post
def test_pick_is_every_nth_with_first_and_last_and_at_most_the_budget():
    assert pixar.pick(45, 12) == [0, 4, 8, 12, 16, 20, 24, 28, 32, 36, 40, 44]    # every 4th frame, 12 calls
    assert pixar.pick(10, 12) == list(range(10))                                  # short take: every frame
    assert pixar.pick(2, 12) == [0, 1] and pixar.pick(0, 12) == []
    for n in range(2, 120):
        idx = pixar.pick(n, 12)
        assert idx[0] == 0 and idx[-1] == n - 1 and len(idx) <= 12 and idx == sorted(set(idx))
def fake_run(calls):
    def run(cmd, **kw):
        calls.append(cmd)
        Path(cmd[-1]).write_bytes(b"x")
        class R: returncode, stderr = 0, ""
        return R()
    return run
@pytest.fixture()
def take(tmp_path, monkeypatch):
    (tmp_path / "frames").mkdir()
    for i in range(1, 46):
        (tmp_path / "frames" / f"cel{i:04d}.dib").write_bytes(b"d")
    monkeypatch.setattr(pixar, "_ffmpeg", lambda: "ffmpeg")
    monkeypatch.setattr(post, "image_enabled", lambda: True)
    return tmp_path
def test_render_restyles_every_4th_frame_and_stitches(take, monkeypatch):
    seen = []
    def edit(png, urlopen=None, timeout=0, refs=(), prompt=""):
        seen.append((png, len(refs), prompt))
        return b"img", ".webp"
    monkeypatch.setattr(post, "muse_image_edit", edit)
    ff, prog = [], []
    info = pixar.render(take, refs=[b"actor"], progress=lambda d, t: prog.append((d, t)), run=fake_run(ff))
    assert info == {"calls": 12, "step": 4, "frames": 45, "restyled": 12, "failed": []}
    assert len(seen) == 12 and all("Pixar" in p and n == 1 for _, n, p in seen)
    assert (take / "take-modern.mp4").exists() and (take / "take-modern-poster.png").exists()
    stitch = ff[-1]
    assert "72/45" in stitch and "framerate=fps=30" in stitch[stitch.index("-vf") + 1]   # 12 stills over the 45 frames of the take, cross-faded to 30 fps
    assert prog[0] == (0, 12) and prog[-1] == (12, 12)
def test_a_failed_frame_reuses_the_nearest_one_and_is_reported(take, monkeypatch):
    n = {"i": 0}
    def edit(png, **kw):
        n["i"] += 1
        if n["i"] in (3, 4):                 # one frame fails twice (two attempts)
            raise RuntimeError("Image API: HTTP 500")
        return b"img", ".png"
    monkeypatch.setattr(post, "muse_image_edit", edit)
    info = pixar.render(take, run=fake_run([]), workers=1)
    assert info["restyled"] == 11 and len(info["failed"]) == 1 and info["failed"][0].startswith("frame ")
    assert len(list((take / "pixar").glob("n*.png"))) == 12
def test_render_fails_clearly_when_the_model_does_not_answer(take, monkeypatch):
    def edit(png, **kw):
        raise RuntimeError("Image API: HTTP 429")
    monkeypatch.setattr(post, "muse_image_edit", edit)
    with pytest.raises(pixar.RenderError, match="did not answer"):
        pixar.render(take, run=fake_run([]))
    assert not (take / "take-modern.mp4").exists()
def test_render_needs_frames_and_a_key(take, monkeypatch, tmp_path):
    with pytest.raises(pixar.RenderError, match="no take"):
        pixar.render(tmp_path / "empty", run=fake_run([]))
    monkeypatch.setattr(post, "image_enabled", lambda: False)
    with pytest.raises(pixar.RenderError, match="no key"):
        pixar.render(take, run=fake_run([]))
