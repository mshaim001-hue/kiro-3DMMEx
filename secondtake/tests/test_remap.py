"""Soft remap: names outside the catalogue map to the cube / the verified column slot. No network."""
import copy
import json
import pytest
from secondtake import nlu
from secondtake.plan import EditError, plan_script
from secondtake.scene import load

M, CFG = load("own_column")


def beat(**kw):
    return {"actor": "куб", "behind": None, "behind_from_s": None, "behind_to_s": None, "pause_s": None,
            "pause_at_s": None, "keep_until_s": None, "peek": None, **kw}


def stub(*beats, cfg=None):
    raw = {"supported": True, "beats": list(beats), "unsupported_reason": None}
    return lambda prompt: json.loads(json.dumps(raw))


def go(text, *beats, cfg=CFG):
    script, raw = nlu.parse(text, cfg, llm=stub(*beats))
    return script, plan_script(script, M).ops


def test_hare_and_tree_become_cube_and_column_with_labels():
    script, ops = go("Заяц уходит за дерево и замирает на 1,5 секунды",
                     beat(actor="заяц", behind="дерево", pause_s=1.5))
    assert ops == ["move:0:0:2:-1:0:0:-4", "wait:0:0:13:9"]  # identical to the cube/column take
    assert script.beats[0].actor == "куб" and script.beats[0].behind == "колонна"
    assert script.mapping == ({"kind": "actor", "said": "заяц", "slot": "куб", "remapped": True},
                              {"kind": "object", "said": "дерево", "slot": "колонна", "remapped": True})


def test_old_cube_column_path_is_unchanged():
    script, ops = go("пройди за колонной и замри там на полторы секунды", beat(behind="колонной", pause_s=1.5))
    assert ops == ["move:0:0:2:-1:0:0:-4", "wait:0:0:13:9"]
    assert all(not m["remapped"] for m in script.mapping)
    s2, ops2 = go("куб, уйди за столб и постой за ним 2,25 секунды", beat(behind="столб", pause_s=2.25))
    assert ops2 == ["move:0:0:2:-1:0:0:-4", "wait:0:0:13:14"] and not any(m["remapped"] for m in s2.mapping)


def test_unknown_actor_only_pause_still_works():
    script, ops = go("заяц замирает на 1 секунду на 1 секунде", beat(actor="заяц", pause_s=1, pause_at_s=1))
    assert ops == ["wait:0:0:7:6"] and script.mapping[0]["said"] == "заяц" and script.mapping[0]["slot"] == "куб"


def test_mixed_known_and_unknown_names():
    script, _ = go("куб идёт за деревом", beat(actor="куб", behind="дерево"))
    assert [(m["said"], m["remapped"]) for m in script.mapping] == [("куб", False), ("дерево", True)]


def test_unknown_object_is_not_mapped_without_a_verified_obstacle():
    cfg = copy.deepcopy(CFG)
    for o in cfg["obstacles"]:
        o["occlusion_verified"] = False
    script, raw = nlu.parse("уйди за дерево", cfg, llm=stub(beat(behind="дерево")))
    assert script.beats[0].behind == "дерево" and script.mapping[-1]["remapped"] is False
    with pytest.raises(EditError):
        plan_script(script, M)  # plan.py refuses an object it cannot occlude


def test_out_of_vocabulary_action_is_still_refused():
    with pytest.raises(nlu.Unsupported, match="прыж"):
        nlu.parse("заяц прыгает", CFG, llm=lambda p: {"supported": False, "beats": [], "unsupported_reason": "прыжки не поддерживаются"})


def test_prompt_tells_model_that_other_names_are_fine():
    p = nlu._prompt("x", CFG)
    assert "hare" in p and "the scene maps it to its actor and post" in p
