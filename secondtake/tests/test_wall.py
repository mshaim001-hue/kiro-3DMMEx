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
    monkeypatch.setattr(assets, "decode_rgb", lambda src, w=544, h=306, runner=None, **kw: rgb_gradient(544, 306))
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
    def dec(src, w=544, h=306, runner=None, **kw):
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
            returncode = 0; stdout = ""; stderr = "secondtake: wall picture applied from x\nsecondtake: actor texture applied from " + str(env["SECONDTAKE_ACTOR_BMP"]) + " (" + env["SECONDTAKE_ACTOR_SHAPE"] + ")"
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


def smooth_gradient(w, h):
    return bytes(v for y in range(h) for x in range(w) for v in (60 + x * 120 // w, 90 + x * 100 // w, 150))


def block_mean_error(raw, img, pal, w, h):
    """Mean colour error over 4x4 blocks: what the eye sees after averaging neighbouring pixels."""
    tot = 0.0
    for by in range(0, h, 4):
        for bx in range(0, w, 4):
            tgt, got = [0.0] * 3, [0.0] * 3
            for y in range(by, by + 4):
                for x in range(bx, bx + 4):
                    i = (y * w + x) * 3
                    for c in range(3):
                        tgt[c] += raw[i + c]; got[c] += pal.rgb[img.px[y][x]][c]
            tot += sum(abs(a - b) / 16 for a, b in zip(tgt, got))
    return tot / ((w // 4) * (h // 4) * 3)


def test_ordered_dither_reduces_banding_error_and_stays_off_index_zero():
    w, h = 64, 32
    raw = smooth_gradient(w, h)
    flat = art.quantize_rgb(raw, w, h, PAL)
    dith = art.quantize_rgb(raw, w, h, PAL, dither=28.0)
    assert all(0 not in r for r in dith.px)
    assert block_mean_error(raw, dith, PAL, w, h) < block_mean_error(raw, flat, PAL, w, h)
    assert len({v for r in dith.px for v in r}) > len({v for r in flat.px for v in r})  # more distinct indices = smoother


def test_dither_does_not_shift_the_average_colour_of_a_flat_area():
    raw = bytes(PAL.rgb[100]) * 64
    img = art.quantize_rgb(raw, 8, 8, PAL, dither=28.0)
    assert block_mean_error(raw, img, PAL, 8, 8) < 12


def character_on_white(w, h):
    """White background, a red disc with a white eye inside (same colour as the background but enclosed)."""
    out = bytearray()
    for y in range(h):
        for x in range(w):
            d = (x - w / 2) ** 2 + (y - h / 2) ** 2
            out += bytes((255, 255, 255) if d > (w * 0.35) ** 2 or d < (w * 0.06) ** 2 else (200, 30, 30))
    return bytes(out)


def test_cutout_removes_the_outer_background_but_keeps_enclosed_same_colour_parts():
    w = h = 64
    img = art.cutout_rgb(character_on_white(w, h), w, h, PAL)
    assert img.px[0][0] == 0 and img.px[h - 1][w - 1] == 0 and img.px[0][w // 2] == 0   # corners and edges transparent
    assert img.px[h // 2][w // 2] != 0                                                   # the eye is kept (not connected to the border)
    assert img.px[h // 2][int(w * 0.25)] != 0                                            # the body
    opaque = sum(1 for r in img.px for v in r if v != 0) / (w * h)
    assert 0.2 < opaque < 0.5


def test_cutout_bmp_rejects_an_implausible_cutout(tmp_path, monkeypatch):
    monkeypatch.setattr(assets, "decode_rgb", lambda src, w=256, h=256, runner=None, **kw: bytes((255, 255, 255)) * (w * h))
    with pytest.raises(RuntimeError, match="вырез"):
        assets.make_actor_cutout_bmp(tmp_path / "a.png", tmp_path / "o.bmp", pal=PAL)   # nothing but background
    monkeypatch.setattr(assets, "decode_rgb", lambda src, w=256, h=256, runner=None, **kw: character_on_white(w, h))
    dst = assets.make_actor_cutout_bmp(tmp_path / "a.png", tmp_path / "o.bmp", pal=PAL)
    img = art.read_bmp(dst)
    assert (img.w, img.h) == (256, 256) and img.px[0][0] == 0


def test_prompts_follow_the_decided_wording():
    bg, ac = assets.prompts({"actor": "заяц"}, "Заяц уходит за столб")   # «столб» is the column: no label, empty centre
    assert "16:9" in bg and "no small noise" in bg and "peach and golden sky" in bg
    assert "no pole, no tree" in bg and "middle of the picture simple and open" in bg and "no visible panel" in bg
    assert "strip" not in bg   # a literal strip made the model paint a visible band
    assert "One single character" in ac and "white background" in ac and "no text" in ac and "заяц" in ac
    bg2, _ = assets.prompts({"actor": "заяц", "object": "дерево"}, "Заяц уходит за дерево")
    assert "In the exact centre stands one tall thin дерево" in bg2 and "no pole" not in bg2   # a named object is honoured


def test_cutout_stands_on_the_floor():
    w = h = 32
    raw = bytearray(bytes((255, 255, 255)) * (w * h))
    for y in range(4, 20):           # a red block with empty rows below it
        for x in range(12, 20):
            raw[(y * w + x) * 3: (y * w + x) * 3 + 3] = bytes((200, 30, 30))
    img = art.cutout_rgb(bytes(raw), w, h, PAL)
    opaque_rows = [y for y in range(h) if any(v != 0 for v in img.px[y])]
    assert opaque_rows[-1] == h - 1


def test_wall_defaults_are_the_chosen_ones():
    assert assets.WALL_DITHER == 14.0 and assets.WALL_BITS == 6


def test_wall_is_framed_so_the_ground_edge_moves_up(tmp_path, monkeypatch):
    monkeypatch.setattr(assets.shutil, "which", lambda n: "/usr/bin/ffmpeg")
    seen = {}
    class R:
        returncode = 0
        stdout = b"\x10" * (544 * 306 * 3)
    def run(cmd, **kw):
        seen["vf"] = cmd[cmd.index("-vf") + 1]
        return R()
    monkeypatch.setattr(assets, "decode_rgb", assets.decode_rgb)
    from secondtake import art
    assets.make_bkgd_bmp(tmp_path / "bg.webp", tmp_path / "bkgd.bmp", pal=PAL, runner=run)
    assert seen["vf"].startswith("crop=iw*0.7:ih*0.7:iw*0.15:ih*0.3,scale=544:306")      # bottom 70%, centred
    assets.make_actor_bmp(tmp_path / "a.webp", tmp_path / "a.bmp", pal=PAL, runner=run) if False else None
