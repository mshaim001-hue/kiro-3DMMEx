"""Script -> beats -> one op list. No network: the model is a stub."""
import json
from decimal import Decimal as D
import pytest
from secondtake import nlu
from secondtake.plan import EditError, EditParams, MAX_BEATS, ScriptPlan, plan_script, predict
from secondtake.scene import load

M, CFG = load("own_column")


def beat(**kw):
    return {"actor": "куб", "behind": None, "behind_from_s": None, "behind_to_s": None, "pause_s": None,
            "pause_at_s": None, "keep_until_s": None, "peek": None, **kw}


def stub(*beats, supported=True, reason=None):
    raw = {"supported": supported, "beats": list(beats), "unsupported_reason": reason}
    return lambda prompt: json.loads(json.dumps(raw))


def ops_for(text, *beats):
    script, raw = nlu.parse(text, CFG, llm=stub(*beats))
    return plan_script(script, M).ops


def test_one_beat_regression_matches_verified_takes():
    assert ops_for("пройди за колонной и замри там на полторы секунды",
                   beat(behind="колонна", pause_s=1.5)) == ["move:0:0:2:-1:0:0:-4", "wait:0:0:13:9"]
    assert ops_for("куб, уйди за столб и постой за ним 2,25 секунды",
                   beat(behind="столб", pause_s=2.25)) == ["move:0:0:2:-1:0:0:-4", "wait:0:0:13:14"]


def test_two_beats_second_is_shifted_by_first_wait():
    ops = ops_for("Через 1 секунду куб замирает на 1 секунду. На 4 секунде он замирает на 2 секунды.",
                  beat(pause_s=1, pause_at_s=1), beat(pause_s=2, pause_at_s=4))
    assert ops == ["wait:0:0:7:6", "wait:0:0:31:12"]  # 4 s = frame 25 in the original, +6 inserted frames


def test_three_beats_move_then_two_pauses():
    ops = ops_for("С 1 до 3 секунды куб за колонной. На 4 секунде замирает на 1 секунду, на 5 секунде ещё на 1 секунду.",
                  beat(behind="колонна", behind_from_s=1, behind_to_s=3),
                  beat(pause_s=1, pause_at_s=4), beat(pause_s=1, pause_at_s=5))
    assert ops == ["move:0:0:7:19:0:0:-4", "wait:0:0:25:6", "wait:0:0:37:6"]


def test_shifted_beat_that_no_longer_fits_the_scene_is_refused():
    # CI run 46933191017: this chain (second wait at 37 -> 43 after the shift, ending at 49 > 45) hung the engine.
    with pytest.raises(EditError, match="runs past the end of the scene"):
        ops_for("с 1 до 3 за колонной, на 4 с замри на 1, на 6 с замри на 1",
                beat(behind="колонна", behind_from_s=1, behind_to_s=3),
                beat(pause_s=1, pause_at_s=4), beat(pause_s=1, pause_at_s=6))


def test_predict_open_ended_move():
    track = {f: (0.0, 0.0, 2.0) for f in range(1, 46)}
    out = predict(track, ["wait:0:0:7:6", "move:0:0:31:-1:0:0:-4"])
    assert out[30][2] == 2.0 and out[31][2] == -2.0 and out[45][2] == -2.0


def test_chain_matches_sequential_model_of_original_times():
    # Two waits at original frames 7 and 25: predict() on the merged list must equal "hold, then lag" per wait.
    track = {f: (float(f), 0.0, 0.0) for f in range(1, 46)}
    out = predict(track, ["wait:0:0:7:6", "wait:0:0:31:12"])
    assert out[7] == out[13] == track[7]                 # held for 6 frames
    assert out[14] == track[8]                           # resumes with the original route
    assert out[25 + 6] == track[25]                      # second pause point (original 25) reached 6 frames late
    assert out[31 + 12] == track[25] and out[44] == track[26]  # held 12 frames, then resumes
    assert out[45] == track[27]                          # scene length fixed: tail of the route is cut


def test_more_than_max_beats_is_refused_by_parse_and_plan():
    many = [beat(pause_s=1, pause_at_s=i) for i in range(1, MAX_BEATS + 2)]
    with pytest.raises(nlu.Unsupported, match=str(MAX_BEATS)):
        nlu.parse("замри на 1 секунду через 1, 2, 3, 4", CFG, llm=stub(*many))
    with pytest.raises(EditError, match=str(MAX_BEATS)):
        plan_script(ScriptPlan(tuple(EditParams("куб", pause_s=D(1), pause_at_s=D(i)) for i in range(1, 5))), M)


def test_unsupported_and_empty_scripts():
    with pytest.raises(nlu.Unsupported, match="камера"):
        nlu.parse("поверни камеру и замри на 1 секунду", CFG, llm=stub(supported=False, reason="камера фиксирована"))
    with pytest.raises(nlu.Unsupported):
        nlu.parse("привет", CFG, llm=stub())  # supported but no beats


def test_overlapping_or_unordered_beats_are_refused():
    with pytest.raises(EditError, match="must not overlap"):
        ops_for("на 4 секунде замри на 1, потом на 2 секунде замри на 1",
                beat(pause_s=1, pause_at_s=4), beat(pause_s=1, pause_at_s=2))
    with pytest.raises(EditError, match="must not overlap"):  # open-ended 'behind' runs to the end of the scene
        ops_for("пройди за колонной, на 4 секунде замри на 1", beat(behind="колонна"), beat(pause_s=1, pause_at_s=4))


def test_problem_in_one_beat_rejects_everything_and_names_the_beat():
    with pytest.raises(EditError) as e:
        ops_for("на 1 секунде замри на 1, потом на 30 секунде замри на 1",
                beat(pause_s=1, pause_at_s=1), beat(pause_s=1, pause_at_s=30))
    assert any(p.startswith("Action 2:") for p in e.value.problems)


def test_numbers_are_grounded_across_the_whole_text():
    text = "На 1 секунде замри на 2 секунды, потом на 4 секунде ещё на 3 секунды."
    # invented number 9 is dropped; every stated number lands in some beat
    script, raw = nlu.parse(text, CFG, llm=stub(beat(pause_s=2, pause_at_s=1, keep_until_s=9),
                                                beat(pause_s=3, pause_at_s=4)))
    assert raw["_dropped_unstated_numbers"] == ["beat1.keep_until_s=9"]
    assert [b.pause_s for b in script.beats] == [D(2), D(3)]
    # the model ignored the second pause: its numbers 4 and 3 are unused -> refuse instead of half-applying
    with pytest.raises(nlu.Unsupported, match="3"):
        nlu.parse(text, CFG, llm=stub(beat(pause_s=2, pause_at_s=1)))


def test_schema_and_prompt_describe_beats():
    schema = nlu.RESPONSE_FORMAT["json_schema"]["schema"]
    assert schema["required"] == ["supported", "beats", "dropped", "unsupported_reason"]
    item = schema["properties"]["beats"]["items"]
    assert item["additionalProperties"] is False and set(item["required"]) == set(item["properties"])
    assert "$ref" not in json.dumps(schema)  # recursive schemas are rejected by the API
    p = nlu._prompt("x", CFG)
    assert "beats" in p and "at most 8" in p and "approach" in p and "hide" in p


def test_split_behind_and_pause_is_merged_into_one_beat():
    # CI run 46936475583: the model returned [behind, pause] for "уйди за столб и постой за ним 2,25 секунды"
    ops = ops_for("Куб, уйди за столб и постой за ним 2,25 секунды",
                  beat(behind="столб"), beat(pause_s=2.25))
    assert ops == ["move:0:0:2:-1:0:0:-4", "wait:0:0:13:14"]


def test_timed_pause_after_behind_is_not_merged():
    with pytest.raises(EditError):  # open-ended 'behind' + a pause at 4 s are separate beats and overlap
        ops_for("за колонной, а на 4 секунде замри на 1", beat(behind="колонна"), beat(pause_s=1, pause_at_s=4))
