"""Spatial verbs -> engine ops (move / wait / rotate / pull). Pure functions, no engine, no model, no I/O.

The model only picks verbs from a fixed list and fills a few numbers; this module turns the ordered verbs into op strings for
SECONDTAKE_EDIT (see inc/secondtake.h). It works on a cursor in the ORIGINAL take: verbs without a time continue from where the
previous verb ended, `at_s` jumps forward to an absolute second. Pauses insert frames, so every later op is shifted by the
frames inserted so far (the same rule as plan_script). Anything that cannot be done (hiding after the actor already walked past
the post, peeking when not hidden, landing when never lifted ...) is skipped with a short English note instead of failing the script.
Muse never writes ops: it only styles the pictures.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Optional
from secondtake.plan import Manifest, Obstacle, Actor, seconds_to_frames

VERBS = ("walk", "approach", "leave", "hide", "freeze", "peek", "hop", "rise", "land", "turn", "shrink", "grow", "lie")
MAX_VERB_BEATS = 8
OWN_PAUSE = ("freeze", "peek", "hop", "rise", "land")   # verbs that pause the actor in place by themselves
NEEDS_TARGET = ("approach", "leave", "hide", "peek")


@dataclass(frozen=True)
class VerbBeat:
    verb: str
    actor: Optional[str] = None         # scene slot name (after remap)
    target: Optional[str] = None        # obstacle slot name (after remap)
    at_s: Optional[Decimal] = None      # absolute second of the ORIGINAL take
    duration_s: Optional[Decimal] = None
    amount: Optional[Decimal] = None    # hop count / degrees / scale factor / height, depending on the verb
    side: Optional[str] = None          # "left" | "right"
    in_place: bool = False              # hop / rise / land happen on the spot (extra frames), never while walking on


@dataclass
class VerbPlan:
    ops: list = field(default_factory=list)
    applied: list = field(default_factory=list)
    notes: list = field(default_factory=list)      # short English "skipped: ..." lines
    warnings: list = field(default_factory=list)


class _State:
    def __init__(self, actor: Actor):
        self.actor = actor
        self.cursor = actor.first_frame     # frame of the original take the actor is at
        self.shift = 0                      # frames inserted by earlier pauses of this actor
        self.behind = False                 # hidden at the post (held there)
        self.holding = False                # standing still (after approach / hide): hop, rise, land then happen in place
        self.lift = 0.0                     # height gained by "rise"
        self.scale = 1.0
        self.turned = 0.0


def _num(x, default):
    return default if x is None else float(x)


def _fmt(v: float) -> str:
    return f"{v:g}"


def plan_verbs(beats: list, manifest: Manifest) -> VerbPlan:
    out = VerbPlan()
    marks = manifest.marks or {}
    fps = manifest.fps
    actors = {a.name.lower(): a for a in manifest.actors}
    obstacles = {o.name.lower(): o for o in manifest.obstacles}
    states: dict[str, _State] = {}
    last_idx = len(beats) - 1

    def skip(i, b, why):
        out.notes.append(f"Skipped {b.verb}: {why}")

    for i, b in enumerate(beats):
        actor = actors.get((b.actor or manifest.actors[0].name).lower())
        if actor is None:
            skip(i, b, f"there is no actor \"{b.actor}\"")
            continue
        st = states.setdefault(actor.name, _State(actor))
        first, last = actor.first_frame, actor.last_frame
        S, A = actor.scene, actor.index
        ob: Optional[Obstacle] = None
        if b.verb in NEEDS_TARGET:
            ob = obstacles.get((b.target or "").lower()) or next((o for o in manifest.obstacles if o.occlusion_verified), None)
            if ob is None or not ob.occlusion_verified:
                skip(i, b, "there is no post to use in this scene")
                continue
        if b.at_s is not None:
            target = first + seconds_to_frames(b.at_s, fps)
            if target >= st.cursor:
                st.cursor = target
            else:
                out.notes.append(f"Skipped time of {b.verb}: it is earlier than the previous action, continued from there")

        def edit(frame: int) -> int:             # original frame -> frame of the edited take
            return frame + st.shift

        def op_ok(*frames) -> bool:
            return all(first < f <= last for f in frames)

        cur = st.cursor
        verb = b.verb
        if verb == "walk":
            st.holding = False
            if b.duration_s is not None:
                st.cursor = cur + seconds_to_frames(b.duration_s, fps)
            out.applied.append("walk: the actor follows its route")
        elif verb == "approach":
            af = int(ob.marks.get("approach_frame", ob.pass_frame or cur))
            if cur > af:
                skip(i, b, "the actor is already past the post")
                continue
            st.cursor = af
            st.holding = True
            out.applied.append(f"approach: walk until next to the {ob.name} (frame {af})")
            if i == last_idx:                    # last action: stay there
                at = edit(af)
                n = last - at
                if n >= 1:
                    out.ops.append(f"wait:{S}:{A}:{at}:{n}")
                    st.shift += n
        elif verb == "leave":
            dx, dy, dz = ob.marks.get("away_offset", (1.5, 0.0, 3.0))
            f = max(edit(cur), first + 1)
            if not op_ok(f):
                skip(i, b, "no time left in the scene")
                continue
            out.ops.append(f"move:{S}:{A}:{f}:-1:{_fmt(dx)}:{_fmt(dy)}:{_fmt(dz)}")
            st.behind = False
            st.holding = False
            out.applied.append(f"leave: move away from the {ob.name}")
        elif verb == "hide":
            pf = ob.pass_frame
            if pf is None or ob.behind_offset is None:
                skip(i, b, "this post cannot hide the actor")
                continue
            if cur > pf:
                skip(i, b, "the actor has already walked past the post")
                continue
            f = max(edit(cur), first + 1)
            dx, dy, dz = ob.behind_offset
            if not op_ok(f):
                skip(i, b, "no time left in the scene")
                continue
            out.ops.append(f"move:{S}:{A}:{f}:-1:{_fmt(dx)}:{_fmt(dy)}:{_fmt(dz)}")
            st.cursor = pf
            at = edit(pf)
            if b.duration_s is not None:
                n = seconds_to_frames(b.duration_s, fps)
            elif i == last_idx:
                n = last - at                    # last action: stay hidden to the end
            elif i + 1 <= last_idx and beats[i + 1].verb in OWN_PAUSE:
                n = 0                            # the next action stands still itself (freeze, peek, hop ...): no extra hold
            else:
                n = seconds_to_frames(Decimal(str(marks.get("hold_seconds", 1.0))), fps)
            if n > last - at:
                n = max(last - at, 0)
                out.notes.append(f"Shortened hide to fit the scene ({n} frames)")
            if n >= 1:
                out.ops.append(f"wait:{S}:{A}:{at}:{n}")
                st.shift += n
            st.behind = True
            st.holding = True
            out.applied.append(f"hide: go behind the {ob.name} and stay there")
        elif verb == "freeze":
            n = seconds_to_frames(Decimal(str(b.duration_s)) if b.duration_s is not None
                                  else Decimal(str(marks.get("hold_seconds", 1.0))), fps)
            at = edit(cur)
            if at < first or n < 1:
                skip(i, b, "the pause is shorter than one frame")
                continue
            if at + n > last:
                n = last - at
                if n < 1:
                    skip(i, b, "no time left in the scene")
                    continue
                out.notes.append(f"Shortened freeze to fit the scene ({n} frames)")
            out.ops.append(f"wait:{S}:{A}:{at}:{n}")
            st.shift += n
            out.applied.append(f"freeze for {n} frames")
        elif verb == "peek":
            if not st.behind:
                skip(i, b, "peeking needs hiding behind the post first")
                continue
            dxp = float(ob.marks.get("peek_dx", 0.9)) * (-1 if b.side == "left" else 1)
            n = seconds_to_frames(b.duration_s if b.duration_s is not None else Decimal(str(marks.get("peek_seconds", 0.75))), fps)
            at = edit(cur)
            n = min(max(n, 2), last - at - 1)
            if n < 2:
                skip(i, b, "no time left in the scene")
                continue
            out.ops.append(f"wait:{S}:{A}:{at}:{n}")
            out.ops.append(f"move:{S}:{A}:{at}:{at + n}:{_fmt(dxp)}:0:0")
            st.shift += n
            out.applied.append(f"peek {b.side or 'right'}")
        elif verb in ("hop", "rise", "land"):
            h = float(marks.get("hop_height", 1.6))
            hf = int(marks.get("hop_frames", 4))
            f = max(edit(cur), first + 1)

            def in_place(n: int) -> bool:
                """Standing still (after approach / hide): the action takes n extra frames at this spot, as a pause."""
                if not (st.holding or b.in_place):
                    return True
                if f + n > last:
                    return False
                out.ops.append(f"wait:{S}:{A}:{f}:{n}")
                st.shift += n
                return True
            if verb == "hop":
                count = max(1, min(3, int(_num(b.amount, 1))))
                if not op_ok(f, f + hf * count) or not in_place(hf * count):
                    skip(i, b, "no time left in the scene")
                    continue
                for k in range(count):
                    g = f + k * hf
                    out.ops.append(f"move:{S}:{A}:{g}:{g + hf}:0:{_fmt(h / 2)}:0")
                    out.ops.append(f"move:{S}:{A}:{g + 1}:{g + hf - 1}:0:{_fmt(h / 2)}:0")
                if not (st.holding or b.in_place):
                    st.cursor = f - st.shift + hf * count   # walking on: the next action starts where the last hop ended
                out.applied.append(f"hop x{count}")
            elif verb == "rise":
                height = max(0.5, min(5.0, _num(b.amount, float(marks.get("rise_height", 3.0)))))
                if not op_ok(f, f + 5) or not in_place(5):
                    skip(i, b, "no time left in the scene")
                    continue
                for k in range(3):
                    out.ops.append(f"move:{S}:{A}:{f + 2 * k}:-1:0:{_fmt(round(height / 3, 3))}:0")
                st.lift += height
                if not (st.holding or b.in_place):
                    st.cursor = f - st.shift + 5
                out.applied.append(f"rise by {height:g}")
            else:  # land
                if st.lift <= 0:
                    skip(i, b, "the actor is already on the ground")
                    continue
                if not op_ok(f, f + 5) or not in_place(5):
                    skip(i, b, "no time left in the scene")
                    continue
                for k in range(3):
                    out.ops.append(f"move:{S}:{A}:{f + 2 * k}:-1:0:{_fmt(round(-st.lift / 3, 3))}:0")
                st.lift = 0.0
                if not (st.holding or b.in_place):
                    st.cursor = f - st.shift + 5
                out.applied.append("land")
        elif verb == "turn":
            deg = _num(b.amount, float(marks.get("turn_degrees", 180)))
            deg = max(10.0, min(360.0, abs(deg))) * (-1 if b.side == "left" else 1)
            f = max(edit(cur), first + 1)
            if not op_ok(f):
                skip(i, b, "no time left in the scene")
                continue
            out.ops.append(f"rotate:{S}:{A}:{f}:-1:0:{_fmt(deg)}:0")
            st.turned += deg
            out.applied.append(f"turn {deg:g} degrees")
        elif verb in ("shrink", "grow"):
            default = float(marks.get("shrink_factor", 0.5)) if verb == "shrink" else float(marks.get("grow_factor", 1.6))
            fac = _num(b.amount, default)
            if verb == "shrink" and fac > 1:
                fac = 1 / fac                      # "shrink 2 times" -> half
            if verb == "grow" and fac < 1:
                fac = 1 / fac if fac > 0 else default
            fac = max(0.3, min(3.0, fac))
            f = max(edit(cur), first + 1)
            if not op_ok(f):
                skip(i, b, "no time left in the scene")
                continue
            if not 0.25 <= st.scale * fac <= 4:
                skip(i, b, "the actor would become too small or too large")
                continue
            out.ops.append(f"pull:{S}:{A}:{f}:-1:{_fmt(round(fac, 3))}:{_fmt(round(fac, 3))}:{_fmt(round(fac, 3))}")
            st.scale *= fac
            out.applied.append(f"{verb} x{fac:g}")
        elif verb == "lie":
            deg = float(marks.get("lie_degrees", 90)) * (-1 if b.side == "left" else 1)
            flat = float(marks.get("lie_flatten", 0.75))
            f = max(edit(cur), first + 1)
            if not op_ok(f):
                skip(i, b, "no time left in the scene")
                continue
            out.ops.append(f"rotate:{S}:{A}:{f}:-1:0:0:{_fmt(deg)}")
            out.ops.append(f"pull:{S}:{A}:{f}:-1:1:{_fmt(flat)}:1")
            out.applied.append("lie down")
        else:
            skip(i, b, "not a known action")
    if manifest.motion_end_frame is not None and manifest.scene_last_frame is not None:
        total = sum(st.shift for st in states.values())
        cut = manifest.motion_end_frame + total - manifest.scene_last_frame
        if cut > 0:
            out.warnings.append(f"scene length is fixed ({manifest.scene_last_frame} frames): the last {cut} frames of motion are cut")
    return out
