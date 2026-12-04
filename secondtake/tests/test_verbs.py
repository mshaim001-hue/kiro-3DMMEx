"""Spatial verbs -> ops, soft mapping of a script, no network."""
import json
from decimal import Decimal as D
import pytest
from secondtake import nlu
from secondtake.plan import EditError, plan_script, predict
from secondtake.scene import load
from secondtake.verbs import MAX_VERB_BEATS, VERBS, VerbBeat as B, plan_verbs

M, CFG = load("own_column")
CUBE, POST = "куб", "колонна"


def ops(*beats):
    return plan_verbs(list(beats), M)


def beat(verb, **kw):
    return {"verb": verb, "actor": None, "target": None, "at_s": None, "duration_s": None, "amount": None, "side": None, **kw}


def stub(*beats, dropped=(), supported=True, reason=None):
    raw = {"supported": supported, "beats": list(beats), "dropped": list(dropped), "unsupported_reason": reason}
    return lambda prompt: json.loads(json.dumps(raw))


def test_every_verb_in_the_list_has_a_plan():
    assert len(VERBS) == 13 and MAX_VERB_BEATS == 8
    needs_hidden = {"peek"}
    for v in VERBS:
        if v in needs_hidden:
            continue
        beats = [B("rise", CUBE), B(v, CUBE, POST)] if v == "land" else [B(v, CUBE, POST)]
        assert ops(*beats).ops or v == "walk", v


def test_walk_is_the_natural_route_and_needs_no_op():
    p = ops(B("walk", CUBE, duration_s=D(2)))
    assert p.ops == [] and p.notes == []


def test_approach_stops_next_to_the_post_and_stays_when_last():
    assert ops(B("approach", CUBE, POST)).ops == ["wait:0:0:10:35"]          # frame 10 = x 1.5 beside the post; holds to the end


def test_freeze_defaults_to_one_second_and_honours_a_duration():
    assert ops(B("freeze", CUBE)).ops == ["wait:0:0:1:6"]
    assert ops(B("freeze", CUBE, duration_s=D("1.5"))).ops == ["wait:0:0:1:9"]
    assert ops(B("freeze", CUBE, at_s=D(2))).ops == ["wait:0:0:13:6"]


def test_hide_goes_behind_and_stays_to_the_end_when_last():
    assert ops(B("hide", CUBE, POST)).ops == ["move:0:0:2:-1:0:0:-4", "wait:0:0:13:32"]
    assert ops(B("hide", CUBE, POST, duration_s=D(2))).ops == ["move:0:0:2:-1:0:0:-4", "wait:0:0:13:12"]


def test_hare_and_tree_story_is_approach_wait_hide():
    p = ops(B("approach", CUBE, POST), B("freeze", CUBE), B("hide", CUBE, POST))
    assert p.ops == ["wait:0:0:10:6", "move:0:0:16:-1:0:0:-4", "wait:0:0:19:26"]
    assert p.notes == []
    # the cube stands still next to the post (frames 10-16), then goes behind it and stays
    track = {f: (6 - 0.5 * (f - 1), 0.0, 2.0) for f in range(1, 46)}
    out = predict(track, p.ops)
    assert out[10] == out[15] and out[16][2] == 2.0 - 4 and out[19] == out[44]


def test_leave_moves_away_towards_the_camera():
    assert ops(B("leave", CUBE, POST)).ops == ["move:0:0:2:-1:1.5:0:3"]


def test_peek_needs_hiding_first_then_steps_sideways_while_frozen():
    p = ops(B("peek", CUBE, POST, side="right"))
    assert p.ops == [] and "peeking needs hiding" in p.notes[0]
    p = ops(B("hide", CUBE, POST, duration_s=D(2)), B("peek", CUBE, POST, side="left"))
    assert p.ops[-2:] == ["wait:0:0:25:5", "move:0:0:25:30:-0.9:0:0"]


def test_hop_is_two_overlapping_moves_per_hop_and_hops_do_not_overlap():
    assert ops(B("hop", CUBE)).ops == ["move:0:0:2:6:0:0.8:0", "move:0:0:3:5:0:0.8:0"]
    two = ops(B("hop", CUBE, amount=D(2))).ops
    assert two == ["move:0:0:2:6:0:0.8:0", "move:0:0:3:5:0:0.8:0", "move:0:0:6:10:0:0.8:0", "move:0:0:7:9:0:0.8:0"]
    track = {f: (0.0, 0.0, 0.0) for f in range(1, 46)}
    ys = [predict(track, two)[f][1] for f in range(1, 12)]
    assert max(ys) == pytest.approx(1.6) and ys[0] == 0 and ys[-1] == 0          # up to 1.6 and back to the ground


def test_rise_then_land_returns_to_the_ground():
    p = ops(B("rise", CUBE), B("land", CUBE))
    assert p.ops[0] == "move:0:0:2:-1:0:1:0" and len(p.ops) == 6
    track = {f: (0.0, 0.0, 0.0) for f in range(1, 46)}
    out = predict(track, p.ops)
    assert max(v[1] for v in out.values()) == pytest.approx(3.0) and out[45][1] == pytest.approx(0)
    assert "already on the ground" in ops(B("land", CUBE)).notes[0]


def test_turn_shrink_grow_lie_use_the_new_engine_ops():
    assert ops(B("turn", CUBE)).ops == ["rotate:0:0:2:-1:0:180:0"]
    assert ops(B("turn", CUBE, amount=D(90), side="left")).ops == ["rotate:0:0:2:-1:0:-90:0"]
    assert ops(B("shrink", CUBE)).ops == ["pull:0:0:2:-1:0.5:0.5:0.5"]
    assert ops(B("grow", CUBE)).ops == ["pull:0:0:2:-1:1.6:1.6:1.6"]
    assert ops(B("shrink", CUBE, amount=D(2))).ops == ["pull:0:0:2:-1:0.5:0.5:0.5"]        # "2 times smaller"
    assert ops(B("lie", CUBE)).ops == ["rotate:0:0:2:-1:0:0:90", "pull:0:0:2:-1:1:0.75:1"]
    track = {f: (1.0, 0.0, 2.0) for f in range(1, 46)}
    assert predict(track, ops(B("turn", CUBE)).ops) == track            # orientation does not move the route point


def test_things_that_cannot_be_done_are_skipped_with_a_note_not_rejected():
    p = ops(B("walk", CUBE, at_s=D(4)), B("hide", CUBE, POST))
    assert p.ops == [] and p.notes == ["Skipped hide: the actor has already walked past the post"]
    p = ops(B("hop", CUBE), B("hide", CUBE, POST))
    assert p.notes == [] and p.ops[-2:] == ["move:0:0:6:-1:0:0:-4", "wait:0:0:13:32"]
    p = ops(B("grow", CUBE), B("grow", CUBE), B("grow", CUBE))                  # 1.6^3 = 4.1 > 4: the third is refused
    assert len(p.ops) == 2 and "too small or too large" in p.notes[0]


def test_plan_script_runs_verbs_and_keeps_notes():
    script, raw = nlu.parse("The hare walked to the tree, stood a while and hid behind the tree",
                            CFG, llm=stub(beat("approach", actor="hare", target="tree"), beat("freeze", actor="hare"),
                                          beat("hide", actor="hare", target="tree"), dropped=["ran fast (speed is not supported)"]))
    rep = plan_script(script, M)
    assert rep.ops == ["wait:0:0:10:6", "move:0:0:16:-1:0:0:-4", "wait:0:0:19:26"]
    assert rep.notes == ["Skipped: ran fast (speed is not supported)"]
    assert [(m["said"], m["slot"]) for m in script.mapping] == [("hare", "куб"), ("tree", "колонна")]
    with pytest.raises(EditError, match="peeking needs hiding"):
        plan_script(nlu.parse("x", CFG, llm=stub(beat("peek", target="tree")))[0], M)    # nothing could be applied


def test_russian_story_with_a_dropped_clause_still_applies():
    script, raw = nlu.parse("заяц подошёл к дереву, постоял, спрятался за дерево", CFG,
                            llm=stub(beat("approach", actor="заяц", target="дереву"), beat("freeze", actor="заяц"),
                                     beat("hide", actor="заяц", target="дерево")))
    assert plan_script(script, M).ops == ["wait:0:0:10:6", "move:0:0:16:-1:0:0:-4", "wait:0:0:19:26"]
    script, _ = nlu.parse("заяц побежал к дереву и спрятался", CFG, llm=stub(
        beat("approach", actor="заяц", target="дереву"), beat("hide", actor="заяц"), dropped=["побежал (ran fast: speed is not supported)"]))
    rep = plan_script(script, M)
    assert rep.ops and rep.notes == ["Skipped: побежал (ran fast: speed is not supported)"]    # one bad phrase does not reject the script


def test_numbers_are_grounded_and_unused_ones_become_notes():
    script, raw = nlu.parse("The cube hops twice then freezes for 2 seconds", CFG,
                            llm=stub(beat("hop", actor="cube", amount=2), beat("freeze", actor="cube", duration_s=2)))
    assert [(b.verb, b.amount, b.duration_s) for b in script.verbs] == [("hop", D(2), None), ("freeze", None, D(2))]
    script, raw = nlu.parse("The cube hops", CFG, llm=stub(beat("hop", actor="cube", amount=5)))     # 5 is not in the script
    assert script.verbs[0].amount is None and raw["_dropped_unstated_numbers"] == ["amount=5"]
    script, raw = nlu.parse("The cube freezes for 9 seconds near 7 hares", CFG, llm=stub(beat("freeze", actor="cube", duration_s=9)))
    assert script.notes == ("Ignored the number 7",)


def test_unknown_verbs_and_extra_beats_are_dropped_not_fatal():
    many = [beat("hop")] * 10
    script, _ = nlu.parse("x", CFG, llm=stub(*many, beat("dance")))
    assert len(script.verbs) == MAX_VERB_BEATS and any("only the first 8" in n for n in script.notes)
    script, _ = nlu.parse("x", CFG, llm=stub(beat("dance"), beat("hop")))
    assert [b.verb for b in script.verbs] == ["hop"] and script.notes == ('Skipped: unknown action "dance"',)


def test_nothing_usable_is_refused_with_the_models_reason():
    with pytest.raises(nlu.Unsupported, match="camera is fixed"):
        nlu.parse("turn the camera left", CFG, llm=stub(supported=False, reason="the camera is fixed"))
    with pytest.raises(nlu.Unsupported):
        nlu.parse("blah", CFG, llm=stub(dropped=["blah (not an action)"]))


def test_prompt_and_schema_list_all_verbs_and_the_soft_policy():
    p = nlu._prompt("x", CFG)
    for v in VERBS:
        assert f"- {v}" in p or f"- {v} /" in p or v in p
    assert "Never refuse the whole" in p and "dropped" in p and "побежал" in p
    item = nlu.RESPONSE_FORMAT["json_schema"]["schema"]["properties"]["beats"]["items"]
    assert item["properties"]["verb"]["enum"] == list(VERBS)
    assert nlu.numbers_in("hops twice") == {D(2)} and nlu.numbers_in("hops three times") == {D(3)}


def test_actions_after_approach_or_hide_happen_in_place_so_the_story_continues():
    # live model run: "ran to the tree, hopped and hid": the hop must not carry the actor past the post
    p = ops(B("approach", CUBE, POST), B("hop", CUBE), B("hide", CUBE, POST))
    assert p.ops == ["wait:0:0:10:4", "move:0:0:10:14:0:0.8:0", "move:0:0:11:13:0:0.8:0", "move:0:0:14:-1:0:0:-4", "wait:0:0:17:28"]
    assert p.notes == []
    p = ops(B("hide", CUBE, POST, duration_s=D(1)), B("hop", CUBE))
    assert p.ops[2:] == ["wait:0:0:19:4", "move:0:0:19:23:0:0.8:0", "move:0:0:20:22:0:0.8:0"]
    track = {f: (6 - 0.5 * (f - 1), 0.0, 2.0) for f in range(1, 46)}
    ys = {f: v[1] for f, v in predict(track, ops(B("approach", CUBE, POST), B("hop", CUBE)).ops).items()}
    assert max(ys.values()) == pytest.approx(1.6) and ys[45] == 0


def test_hide_then_freeze_is_one_pause_not_two():
    # live run: "уйди за столб и замри там на полторы секунды" came back as hide + freeze(1.5); it must equal the verified take
    p = ops(B("hide", CUBE, POST), B("freeze", CUBE, duration_s=D("1.5")))
    assert p.ops == ["move:0:0:2:-1:0:0:-4", "wait:0:0:13:9"]
    assert ops(B("hide", CUBE, POST), B("leave", CUBE, POST)).ops[:2] == ["move:0:0:2:-1:0:0:-4", "wait:0:0:13:6"]   # a plain follow-up keeps 1 s hidden
