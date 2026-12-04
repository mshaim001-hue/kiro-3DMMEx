"""Render strategy and plumbing with a fake ffmpeg and a fake image model (no network, no ffmpeg needed)."""
from pathlib import Path
import pytest
from secondtake import pixar, post
def test_pick_is_every_2nd_frame_by_default_with_first_and_last():
    assert pixar.max_calls() == 23
    assert pixar.pick(45, 23) == list(range(0, 45, 2))                            # every 2nd frame: 23 calls, first and last included
    assert pixar.pick(10, 23) == list(range(10))                                  # short take: every frame
    assert pixar.pick(2, 23) == [0, 1] and pixar.pick(0, 23) == []
    assert pixar.pick(45, 12)[1] == 4                                             # the old density is still one env value away
    for n in range(2, 120):
        for calls in (2, 12, 23, 30):
            idx = pixar.pick(n, calls)
            assert idx[0] == 0 and idx[-1] == n - 1 and len(idx) <= max(calls, 2) and idx == sorted(set(idx))
def test_env_override_is_capped(monkeypatch):
    for v, want in (("12", 12), ("99", 30), ("1", 2), ("x", 23)):
        monkeypatch.setenv("SECONDTAKE_RENDER_MAX_CALLS", v)
        assert pixar.max_calls() == want
def test_lanes_cover_every_key_after_the_first_once_in_order():
    ks = list(range(1, 24))
    ls = pixar.lanes(ks, 4)
    assert len(ls) == 4 and [k for l in ls for k in l] == ks[1:] and all(l == sorted(l) for l in ls)
    assert pixar.lanes([1, 2], 4) == [[2]] and pixar.lanes([1], 4) == []
def fake_run(calls):
    def run(cmd, **kw):
        calls.append(cmd)
        Path(cmd[-1]).write_bytes(Path(cmd[-1]).name.encode())   # the file says which file it is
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
def test_render_restyles_every_2nd_frame_with_previous_frame_as_reference(take, monkeypatch):
    seen = []
    def edit(png, urlopen=None, timeout=0, refs=(), prompt=""):
        seen.append((png.decode(), [r.decode() for r in refs], prompt))
        return b"img", ".webp"
    monkeypatch.setattr(post, "muse_image_edit", edit)
    ff, prog = [], []
    info = pixar.render(take, refs=[b"actor"], progress=lambda d, t: prog.append((d, t)), run=fake_run(ff))
    assert info == {"calls": 23, "step": 2, "frames": 45, "restyled": 23, "failed": []}
    assert len(seen) == 23 and all("Pixar" in p for _, _, p in seen)
    lanes = pixar.lanes(list(range(1, 24)))
    prev_of = {l[0]: 1 for l in lanes}                                           # the first key of a lane continues from key 1
    for l in lanes:
        prev_of.update({k: k - 1 for k in l[1:]})
    by_ref = {png: (refs, p) for png, refs, p in seen}
    assert by_ref["ref001.png"][0] == ["actor"] and "SECOND image" not in by_ref["ref001.png"][1]      # the anchor has no previous frame
    for k, pk in prev_of.items():
        refs_, prompt = by_ref[f"ref{k:03d}.png"]
        assert refs_ == [f"n{pk:03d}.png", "actor"], k                            # current frame, previous restyled frame, concept art
        assert "previous frame of the same film" in prompt and "concept art" in prompt
    assert (take / "take-modern.mp4").exists() and (take / "take-modern-poster.png").exists()
    assert prog[0] == (0, 23) and prog[-1] == (23, 23)
def test_stitch_holds_each_still_and_never_blends(take, monkeypatch):
    monkeypatch.setattr(post, "muse_image_edit", lambda png, **kw: (b"img", ".png"))
    ff = []
    pixar.render(take, run=fake_run(ff))
    cmd = ff[-1]
    vf = cmd[cmd.index("-vf") + 1]
    assert vf == "fps=30,format=yuv420p" and "framerate=" not in vf and "blend" not in vf and "minterpolate" not in vf
    assert cmd[cmd.index("-framerate") + 1] == "6"                                 # the take's own rate, 45 frames = 7.5 s
    held = sorted((take / "pixar").glob("h*.png"))
    assert len(held) == 45
    names = [h.read_bytes().decode() for h in held]                                # which restyled still each take frame shows
    assert names[0] == names[1] == "n001.png" and names[2] == names[3] == "n002.png" and names[44] == "n023.png"
    assert all(names[i] == names[i - 1] or names[i] == f"n{int(names[i - 1][1:4]) + 1:03d}.png" for i in range(1, 45))   # steps forward, never back
def test_a_failed_frame_reuses_the_nearest_one_and_is_reported(take, monkeypatch):
    n = {"i": 0}
    def edit(png, **kw):
        n["i"] += 1
        if n["i"] in (3, 4):                 # one frame fails twice (two attempts)
            raise RuntimeError("Image API: HTTP 500")
        return b"img", ".png"
    monkeypatch.setattr(post, "muse_image_edit", edit)
    info = pixar.render(take, run=fake_run([]), workers=1)
    assert info["restyled"] == 22 and len(info["failed"]) == 1 and info["failed"][0].startswith("frame ")
    assert len(list((take / "pixar").glob("n*.png"))) == 23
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
