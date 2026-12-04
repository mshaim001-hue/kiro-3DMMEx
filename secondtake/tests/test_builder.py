"""Beat builder: validation of the page's rows and their translation into engine ops (no engine, no model)."""
import pytest
from secondtake.builder import BuilderError, SECONDS, parse_rows, to_script
from secondtake.plan import plan_script
from secondtake.scene import load
from secondtake.verbs import VERBS
M, CFG = load("own_column")
ACTOR = M.actors[0].name
def ops(rows):
    return plan_script(to_script(rows, ACTOR, M.fps), M)
def test_every_verb_of_verbs_py_is_accepted_with_every_second():
    for v in VERBS:
        for d in SECONDS:
            assert parse_rows([{"verb": v, "duration_s": d}]) == [(v, d)]
@pytest.mark.parametrize("bad", [None, [], "x", [{"verb": "dance", "duration_s": 1}], [{"verb": "hop", "duration_s": 0}],
                                 [{"verb": "hop", "duration_s": 6}], [{"verb": "hop", "duration_s": 1.5}],
                                 [{"verb": "hop", "duration_s": True}], [{"verb": "hop"}], ["hop"],
                                 [{"verb": "hop", "duration_s": 1}] * 4])
def test_bad_rows_are_refused(bad):
    with pytest.raises(BuilderError):
        parse_rows(bad)
def test_float_seconds_that_are_whole_numbers_pass():
    assert parse_rows([{"verb": "hide", "duration_s": 2.0}]) == [("hide", 2)]
def test_hop_approach_hide_example_uses_every_beat():
    r = ops([("hop", 2), ("approach", 2), ("hide", 3)])
    assert r.ops[0] == "wait:0:0:2:12"                                   # 2 s of hopping on the spot (3 hops of 4 frames)
    assert sum(o.startswith("move:0:0:") and o.endswith(":0.8:0") for o in r.ops) == 6
    assert "wait:0:0:22:12" in r.ops                                     # approach: stands 2 s at the post
    assert any(o.endswith(":0:-4") for o in r.ops)                       # hide: behind the post
    assert [a.split(":")[0] for a in r.applied] == ["hop x3", "approach", "freeze for 12 frames", "hide"]
    assert not any(n.startswith("Skipped") for n in r.notes)
def test_hop_does_not_make_approach_impossible():
    # without in_place the hop would walk the actor past the post and "approach" would be skipped
    assert "approach" in " ".join(ops([("hop", 2), ("approach", 1)]).applied)
def test_time_beyond_the_take_is_trimmed_with_a_note():
    r = ops([("approach", 2), ("hide", 5)])
    assert any("Shortened hide" in n for n in r.notes)
def test_every_single_verb_plans_or_says_why_not():
    from secondtake.plan import EditError
    for v in VERBS:
        try:
            r = ops([(v, 2)])
            assert r.ops or v == "walk" or r.notes, v
        except EditError as e:                  # alone, peek (not hidden) and land (not lifted) have nothing to do
            assert v in ("peek", "land") and e.problems[0].startswith(f"Skipped {v}:")

def test_actor_label_is_the_hare_remapped_to_the_scene_actor():
    s = to_script([("hop", 1)], ACTOR)
    assert s.mapping == ({"kind": "actor", "said": "hare", "slot": ACTOR, "remapped": True},)
