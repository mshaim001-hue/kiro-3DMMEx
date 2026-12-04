"""Grounding of model output against the note, and plan_report warnings, on the own scene config."""
import json
from decimal import Decimal

import pytest
from hypothesis import given, strategies as st

from secondtake import nlu
from secondtake.plan import EditError, EditParams, plan_report
from secondtake.scene import load

M, CFG = load("own_column")


def fake(raw):
    return lambda prompt: json.loads(json.dumps(raw))
def script(*beats):
    return {"supported": True, "beats": list(beats), "unsupported_reason": None}


def test_numbers_in():
    assert nlu.numbers_in("замри на полторы секунды") == {Decimal("1.5")}
    assert nlu.numbers_in("постой 2,25 секунды через 3") == {Decimal("2.25"), Decimal(3)}
    assert Decimal("2.25") in nlu.numbers_in("две с четвертью секунды")


def test_unstated_numbers_dropped():
    sp, raw = nlu.parse("пройди за колонной", CFG, llm=fake(script({"actor": "куб", "behind": "колонной",
                                                                    "behind_to_s": 1.5, "keep_until_s": 1.5})))
    p = sp.beats[0]
    assert p.behind == "колонна" and p.behind_to_s is None and p.keep_until_s == 0
    assert set(raw["_dropped_unstated_numbers"]) == {"behind_to_s=1.5", "keep_until_s=1.5"}


def test_unsupported_raises():
    with pytest.raises(nlu.Unsupported):
        nlu.parse("сделай куб красным", CFG, llm=fake({"supported": False, "beats": [], "unsupported_reason": "цвет"}))


@given(st.integers(1, 40))
def test_cut_warning_iff_motion_exceeds_scene(n):
    params = EditParams(actor="куб", behind="колонна", pause_s=Decimal(n) / 6)
    at = 13  # pass frame of the column
    if at + n > M.scene_last_frame:  # pause itself does not fit: rejected, nothing applied
        with pytest.raises(EditError):
            plan_report(params, M)
        return
    r = plan_report(params, M)
    cut = M.motion_end_frame + n - M.scene_last_frame
    if cut > 0:
        assert r.warnings and f"{cut} кадров" in r.warnings[0]
    else:
        assert not r.warnings


def test_demo_ops_match_verified_takes():
    # run 46492524887: takes bw15 / bw225
    assert plan_report(EditParams(actor="куб", behind="колонна", pause_s=Decimal("1.5")), M).ops == \
        ["move:0:0:2:-1:0:0:-4", "wait:0:0:13:9"]
    assert plan_report(EditParams(actor="куб", behind="колонна", pause_s=Decimal("2.25")), M).ops == \
        ["move:0:0:2:-1:0:0:-4", "wait:0:0:13:14"]


def test_stated_number_ignored_by_model_is_refused():
    with pytest.raises(nlu.Unsupported) as e:
        nlu.parse("пройди за колонной и замри на полторы секунды", CFG,
                  llm=fake(script({"actor": "куб", "behind": "колонна"})))
    assert "1.5" in e.value.reason
