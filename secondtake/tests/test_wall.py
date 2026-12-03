"""Wall picture pipeline without network or engine: quantize, BMP, resize command, overlay layout, server fallback."""
import os
import shutil
import struct
import subprocess
from pathlib import Path
import pytest
from secondtake import art, assets, overlay

PAL = art.Palette([(i, (255 - i), (i * 7) % 256) for i in range(256)])


def rgb_gradient(w, h):
    return bytes(v for y in range(h) for x in range(w) for v in (x * 255 // max(1, w - 1), y * 255 // max(1, h - 1), 128))


def test_quantize_never_uses_index_zero_and_picks_close_colours():
    w, h = 16, 8
    img = art.quantize_rgb(rgb_gradient(w, h), w, h, PAL)
    flat = b"".join(bytes(r) for r in img.px)
    assert 0 not in flat and len(flat) == w * h
    # a palette colour maps to itself (bucket centre is within 4 levels of the input)
    one = art.quantize_rgb(bytes(PAL.rgb[200]) * 4, 2, 2, PAL)
    assert all(abs(PAL.rgb[one.px[0][0]][c] - PAL.rgb[200][c]) <= 8 for c in range(3))


def test_quantize_rejects_wrong_size():
    with pytest.raises(ValueError):
        art.quantize_rgb(b"\0" * 10, 4, 4, PAL)


def test_bmp_roundtrip_matches_what_the_engine_reader_expects(tmp_path):
    img = art.quantize_rgb(rgb_gradient(544, 306), 544, 306, PAL)
    p = tmp_path / "bkgd.bmp"
    img.save_bmp(p, PAL)
    b = p.read_bytes()
    off, = struct.unpack_from("<I", b, 10)
    w, h, planes, bpp, comp = struct.unpack_from("<iiHHI", b, 18)
    assert (b[:2], w, h, bpp, comp, off) == (b"BM", 544, -306, 8, 0, 14 + 40 + 1024)  # 8-bit, top-down, uncompressed
    back = art.read_bmp(p)
    assert [bytes(r) for r in back.px] == [bytes(r) for r in img.px]


def test_decode_rgb_command_scales_to_cover_and_crops(tmp_path, monkeypatch):
    monkeypatch.setattr(assets.shutil, "which", lambda n: "/usr/bin/ffmpeg")
    seen = {}

    class R:
        returncode = 0
        stdout = b"\x10" * (544 * 306 * 3)

    def run(cmd, **kw):
        seen["cmd"] = cmd
        return R()
    out = assets.decode_rgb(tmp_path / "bg.webp", runner=run)
    vf = seen["cmd"][seen["cmd"].index("-vf") + 1]
    assert len(out) == 544 * 306 * 3 and "scale=544:306:force_original_aspect_ratio=increase" in vf and "crop=544:306" in vf


def test_make_bkgd_bmp_end_to_end_with_stub_decoder(tmp_path, monkeypatch):
    monkeypatch.setattr(assets, "decode_rgb", lambda src, w=544, h=306, runner=None: rgb_gradient(544, 306))
    dst = assets.make_bkgd_bmp(tmp_path / "bg.webp", tmp_path / "bkgd.bmp", pal=PAL)
    img = art.read_bmp(dst)
    assert (img.w, img.h) == (544, 306) and all(0 not in r for r in img.px)


def test_final_status_values():
    assert assets.final_status({"files": {}}, False) == "skipped"
    assert assets.final_status({"files": {"concept_bg": "x"}}, False) == "degraded"
    assert assets.final_status({"files": {"concept_bg": "x"}}, True) == "partial"
    assert assets.final_status({"files": {"concept_bg": "x"}}, False, True) == "partial"
    assert assets.final_status({"files": {"concept_bg": "x"}}, True, True) == "in_engine"
    assert assets.final_status({"files": {}}, True, True) == "skipped"


def make_install(root: Path):
    (root / "Microsoft Kids/EXPANSIONS").mkdir(parents=True)
    (root / "Microsoft Kids/Users").mkdir(parents=True)
    (root / "3dmovie").write_bytes(b"EXE")
    (root / "Microsoft Kids/EXPANSIONS/secondtake.3cn").write_bytes(b"REFERENCE")
    (root / "Microsoft Kids/3dmovie.chk").write_bytes(b"CHK")
    return root / "3dmovie"


def test_overlay_leaves_the_shared_install_untouched(tmp_path):
    exe = make_install(tmp_path / "dist")
    bmp = tmp_path / "bkgd.bmp"; bmp.write_bytes(b"BM")
    calls = []

    def run(cmd, env, **kw):
        calls.append((cmd, env))
        Path(env["SECONDTAKE_BUILD"]).write_bytes(b"CUSTOM")

        class R:
            returncode = 0; stdout = ""; stderr = "secondtake: wall picture applied from x"
        return R()
    info = overlay.build(exe, tmp_path / "job", bmp, run=run)
    root = info["root"]
    assert info["exe"] == root / "3dmovie" and not info["exe"].is_symlink()  # the executable is a copy
    assert (root / "Microsoft Kids/3dmovie.chk").is_symlink() and (root / "Microsoft Kids/Users").is_dir()
    assert info["content"].read_bytes() == b"CUSTOM"
    assert (tmp_path / "dist/Microsoft Kids/EXPANSIONS/secondtake.3cn").read_bytes() == b"REFERENCE"  # reference intact
    assert calls[0][1]["SECONDTAKE_BKGD_BMP"] == str(bmp) and calls[0][0][0] == "xvfb-run"
    overlay.cleanup(info)
    assert not root.exists() and (tmp_path / "dist/3dmovie").read_bytes() == b"EXE"


def test_overlay_failure_raises_and_cleans_up(tmp_path):
    exe = make_install(tmp_path / "dist")
    def run(cmd, env, **kw):
        class R:
            returncode = 1; stdout = ""; stderr = "secondtake: SECONDTAKE_BKGD_BMP unusable"
        return R()
    with pytest.raises(RuntimeError, match="unusable"):
        overlay.build(exe, tmp_path / "job", tmp_path / "x.bmp", run=run)
    assert not (tmp_path / "job/engine").exists()


def test_committed_engine_palette_is_usable():
    pal = art.Palette.load(assets.palette_path())
    assert len(pal.rgb) == 256 and pal.rgb[0] == (0, 0, 0)
    img = art.quantize_rgb(rgb_gradient(32, 16), 32, 16, pal)
    assert all(0 not in r for r in img.px)


def test_actor_texture_is_128_square_power_of_two_with_engine_indices(tmp_path, monkeypatch):
    seen = {}
    def dec(src, w=544, h=306, runner=None):
        seen["size"] = (w, h)
        return rgb_gradient(w, h)
    monkeypatch.setattr(assets, "decode_rgb", dec)
    dst = assets.make_actor_bmp(tmp_path / "a.webp", tmp_path / "actor.bmp", pal=PAL)
    img = art.read_bmp(dst)
    w, h = seen["size"]
    assert (img.w, img.h) == (w, h) == (128, 128) and (w & (w - 1)) == 0
    assert all(0 not in r for r in img.px)  # index 0 would punch holes (transparent texel)


def test_overlay_passes_actor_and_wall_envs_and_requires_both_markers(tmp_path):
    exe = make_install(tmp_path / "dist")
    seen = {}
    def run(cmd, env, **kw):
        seen["env"] = env
        Path(env["SECONDTAKE_BUILD"]).write_bytes(b"CUSTOM")
        class R:
            returncode = 0; stdout = ""; stderr = "secondtake: wall picture applied from x\nsecondtake: actor texture applied from y"
        return R()
    info = overlay.build(exe, tmp_path / "job", tmp_path / "w.bmp", run=run, actor_bmp=tmp_path / "a.bmp")
    assert info["wall"] and info["actor"]
    assert seen["env"]["SECONDTAKE_BKGD_BMP"].endswith("w.bmp") and seen["env"]["SECONDTAKE_ACTOR_BMP"].endswith("a.bmp")
    overlay.cleanup(info)
    def run_no_actor(cmd, env, **kw):
        Path(env["SECONDTAKE_BUILD"]).write_bytes(b"CUSTOM")
        class R:
            returncode = 0; stdout = ""; stderr = "secondtake: wall picture applied from x"
        return R()
    with pytest.raises(RuntimeError):  # actor requested but the engine never said it applied the texture
        overlay.build(exe, tmp_path / "job2", None, run=run_no_actor, actor_bmp=tmp_path / "a.bmp")
    with pytest.raises(RuntimeError):
        overlay.build(exe, tmp_path / "job3", None, run=run)
