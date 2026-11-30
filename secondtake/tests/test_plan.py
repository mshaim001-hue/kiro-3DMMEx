"""Property tests for the pure parameters -> ops layer, plus engine control cases from CI run 46440294341."""
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

import pytest
from hypothesis import given, strategies as st

from secondtake.plan import (EditError, EditParams, Manifest, Actor, Obstacle, plan, predict,
                             seconds_to_frames, FPS)

JOG = Manifest(movie="projects/jog.3mm", camera="2/32",
               actors=(Actor("Fabrice the Rat", scene=0, index=0, first_frame=87, last_frame=139),),
               obstacles=(Obstacle("колонна", occlusion_verified=True, behind_offset=(50.0, 0.0, 0.0),
                                   peek_offsets={"left": (0.0, 0.0, 0.0)}),
                          Obstacle("лоток", occlusion_verified=False)))

quarter_seconds = st.integers(min_value=0, max_value=200).map(lambda q: Decimal(q) / 4)
decimals = st.decimals(min_value=0, max_value=60, places=3, allow_nan=False, allow_infinity=False)


# --- rounding ---------------------------------------------------------------
def test_rounding_examples():
    assert seconds_to_frames("1.5") == 9
    assert seconds_to_frames("2.25") == 14  # 13.5 rounds half up
    assert seconds_to_frames("0.08") == 0
    assert seconds_to_frames("0.0834") == 1


@given(decimals)
def test_rounding_error_at_most_half_frame(s):
    n = seconds_to_frames(s)
    assert abs(Decimal(n) / FPS - s) <= Decimal(1) / (2 * FPS)


@given(decimals, decimals)
def test_rounding_monotonic(a, b):
    if a <= b:
        assert seconds_to_frames(a) <= seconds_to_frames(b)


@given(st.integers(min_value=0, max_value=10000))
def test_whole_frames_exact(n):
    assert seconds_to_frames(Fraction(n, FPS)) == n


@given(st.integers(min_value=0, max_value=10000))
def test_half_frame_rounds_up(n):
    assert seconds_to_frames(Fraction(2 * n + 1, 2 * FPS)) == n + 1
    assert seconds_to_frames(Fraction(2 * n + 1, 2 * FPS) - Fraction(1, 10**9)) == n


# --- edit window --------------------------------------------------------------
@given(quarter_seconds, quarter_seconds, quarter_seconds)
def test_pause_ops_inside_window_or_rejected(at, dur, keep):
    p = EditParams(actor="Fabrice the Rat", pause_at_s=at, pause_s=dur, keep_until_s=keep)
    a = JOG.actors[0]
    try:
        ops = plan(p, JOG)
    except EditError as e:
        assert e.problems and e.examples
        return
    (op,) = ops
    kind, s, i, f, n = op.split(":")
    f, n = int(f), int(n)
    assert kind == "wait" and n >= 1
    assert f >= a.first_frame + seconds_to_frames(keep)  # beginning kept
    assert a.first_frame <= f and f + n <= a.last_frame


def test_unknown_actor_and_unverified_obstacle_rejected():
    with pytest.raises(EditError) as e:
        plan(EditParams(actor="Bob", pause_s=Decimal(1)), JOG)
    assert "Fabrice" in e.value.problems[0]
    with pytest.raises(EditError) as e:
        plan(EditParams(actor="Fabrice the Rat", behind="лоток", behind_from_s=Decimal(1),
                        behind_to_s=Decimal(3)), JOG)
    assert "не подтверждено" in e.value.problems[0]
    assert all("лоток" not in x for x in e.value.examples)
    with pytest.raises(EditError) as e:
        plan(EditParams(actor="Fabrice the Rat", behind="колонна", behind_from_s=Decimal(1),
                        behind_to_s=Decimal(8), peek="right"), JOG)
    assert any("right" in p for p in e.value.problems)


def test_behind_column_peek_left():
    ops = plan(EditParams(actor="Fabrice the Rat", behind="колонна", behind_from_s=Decimal("1.5"),
                          behind_to_s=Decimal("8"), peek="left"), JOG)
    assert ops == ["move:0:0:96:135:50:0:0"]


def test_demo_commands():
    a = plan(EditParams(actor="Fabrice the Rat", pause_at_s=Decimal("2.25"), pause_s=Decimal("1.5")), JOG)
    b = plan(EditParams(actor="Fabrice the Rat", pause_at_s=Decimal("2.25"), pause_s=Decimal("2.25")), JOG)
    assert a == ["wait:0:0:101:9"] and b == ["wait:0:0:101:14"]


# --- predicted effect -----------------------------------------------------------
tracks = st.dictionaries(st.integers(1, 139), st.tuples(*[st.floats(-500, 500, allow_nan=False)] * 3),
                         min_size=139, max_size=139)


@given(tracks, st.integers(1, 120), st.integers(1, 18))
def test_wait_keeps_events_before_and_lags_after(track, f, n):
    out = predict(track, [f"wait:0:0:{f}:{n}"])
    for fr in track:
        if fr <= f:
            assert out[fr] == track[fr]  # outside (before) the edit: unchanged
        elif fr <= f + n:
            assert out[fr] == track[f]  # held
        else:
            assert out[fr] == track.get(fr - n)  # later route shifted by exactly n frames


@given(tracks, st.integers(1, 130), st.integers(1, 9), st.floats(-50, 50, allow_nan=False))
def test_move_only_inside_window(track, f1, length, dx):
    f2 = f1 + length
    out = predict(track, [f"move:0:0:{f1}:{f2}:{dx}:0:0"])
    for fr in track:
        if f1 <= fr < f2:
            assert out[fr][0] == track[fr][0] + dx
        else:
            assert out[fr] == track[fr]


# --- engine control cases (real CI output) --------------------------------------
FIX = Path(__file__).parent / "fixtures" / "run46440294341"


def load(name):
    pos, events = {}, {}
    actor = None
    for line in (FIX / f"{name}.txt").read_text().splitlines():
        p = line.split()
        if p[0] == "actor":
            actor = int(p[1]); events[actor] = []
        elif p[0] == "aev":
            events[actor].append(tuple(p[3::2]))  # aet, nfrm, rtel...
        elif p[0] == "pos":
            pos[int(p[1])] = None if p[2] == "offstage" else tuple(map(float, p[2:5]))
    return pos, events


@pytest.mark.parametrize("name,ops", [("w15", ["wait:0:0:100:9"]), ("w225", ["wait:0:0:100:14"]),
                                      ("o8", ["move:0:0:95:135:8:0:0"]), ("o12", ["move:0:0:95:135:12:0:0"])])
def test_engine_matches_prediction(name, ops):
    orig, ev0 = load("orig")
    got, ev = load(name)
    want = predict(orig, ops)
    for f in orig:
        if want[f] is None:
            assert got[f] is None
        else:
            assert got[f] == pytest.approx(want[f], abs=2e-3), f
    for a in ev0:  # other actors' events untouched
        if a != 0:
            assert ev[a] == ev0[a]
