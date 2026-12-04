"""Beat builder: the page sends up to 3 rows {verb, duration_s}; this turns them into the verb beats of verbs.py.
No model, no I/O. The scene is a fixed playground (one hare, one post), so the rows need no language understanding.
Seconds means "how long this beat lasts on screen", realised per verb:
  walk, leave          the actor keeps walking for that long (leave then goes on away from the post)
  hide, freeze, peek   the actor stays hidden / still / peeking for that long
  hop                  hops 1-3 times (each hop is 4 frames); any time left over is a short stand-still
  approach, rise, land, turn, shrink, grow, lie
                       the change happens, then the actor holds still for that long
The take itself is a fixed 45 frames (7.5 s): time that does not fit is cut by plan_verbs, which says so in a short note."""
from __future__ import annotations
from decimal import Decimal
from secondtake.plan import ScriptPlan
from secondtake.verbs import VERBS, VerbBeat
MAX_ROWS = 3
SECONDS = (1, 2, 3, 4, 5)
HOLD_AFTER = ("approach", "rise", "land", "turn", "shrink", "grow", "lie")
HOP_SECONDS = Decimal(4) / Decimal(6)   # hop_frames / fps of the playground; verbs.py reads the real marks
class BuilderError(ValueError):
    pass
def parse_rows(raw) -> list[tuple[str, int]]:
    """Validate the request body part {"beats": [{"verb", "duration_s"}]}; BuilderError carries one short message."""
    if not isinstance(raw, list) or not raw:
        raise BuilderError("Add at least one beat")
    if len(raw) > MAX_ROWS:
        raise BuilderError(f"A take has at most {MAX_ROWS} beats")
    rows = []
    for r in raw:
        verb = r.get("verb") if isinstance(r, dict) else None
        d = r.get("duration_s") if isinstance(r, dict) else None
        if verb not in VERBS:
            raise BuilderError(f"Unknown action: {str(verb)[:20]}")
        if isinstance(d, bool) or not isinstance(d, (int, float)) or d != int(d) or int(d) not in SECONDS:
            raise BuilderError("Seconds must be 1 to 5")
        rows.append((verb, int(d)))
    return rows
def to_script(rows: list[tuple[str, int]], actor: str, fps: int = 6) -> ScriptPlan:
    out: list[VerbBeat] = []
    def freeze(sec):
        out.append(VerbBeat("freeze", actor, duration_s=Decimal(sec)))
    for verb, d in rows:
        sec = Decimal(d)
        if verb in ("walk", "hide", "freeze", "peek"):
            out.append(VerbBeat(verb, actor, duration_s=sec))
        elif verb == "leave":
            out.append(VerbBeat("leave", actor))
            out.append(VerbBeat("walk", actor, duration_s=sec))   # moves the time cursor on; the actor is already walking away
        elif verb == "hop":
            count = max(1, min(3, int((sec / HOP_SECONDS).to_integral_value())))
            out.append(VerbBeat("hop", actor, amount=Decimal(count), in_place=True))
            rest = sec - HOP_SECONDS * count
            if rest >= Decimal("0.5"):
                freeze(rest.quantize(Decimal("0.01")))
        elif verb in HOLD_AFTER:
            out.append(VerbBeat(verb, actor, in_place=verb in ("rise", "land")))
            freeze(sec)
    mapping = ({"kind": "actor", "said": "hare", "slot": actor, "remapped": True},)
    return ScriptPlan((), mapping, tuple(out), ())
