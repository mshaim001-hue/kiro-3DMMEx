"""Second Take deterministic layer.

Structured edit parameters (what the LLM is allowed to return) -> validated engine ops.
Pure functions only: no engine, no I/O. The engine op grammar is defined in inc/secondtake.h.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from fractions import Fraction
import math
from typing import Optional

FPS = 6  # inc/socdef.h: #define kfps 6


class EditError(ValueError):
    """Edit cannot be applied. `problems` lists what failed; `examples` lists valid commands."""

    def __init__(self, problems: list[str], examples: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems
        self.examples = examples


@dataclass(frozen=True)
class Actor:
    name: str
    scene: int
    index: int  # index in the scene roll call
    first_frame: int  # first frame the actor is on stage
    last_frame: int  # last frame of the scene in which the actor moves


@dataclass(frozen=True)
class Obstacle:
    name: str
    # Verified by rendering that the background occludes an actor offset by `behind_offset`.
    occlusion_verified: bool
    behind_offset: tuple[float, float, float] = (0.0, 0.0, 0.0)
    # Screen side (camera view) where the actor reappears for each peek side: world offset to apply.
    peek_offsets: dict = field(default_factory=dict)
    # Frame at which the actor's original path passes the obstacle (default pause point "behind it").
    pass_frame: Optional[int] = None
    # Scene marks for the spatial verbs (measured on the scene, like behind_offset): approach_frame (route frame next to the
    # obstacle), away_offset (dx, dy, dz for "leave"), peek_dx (sideways step that shows the actor beside the obstacle).
    marks: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Manifest:
    movie: str
    camera: str
    actors: tuple[Actor, ...]
    obstacles: tuple[Obstacle, ...] = ()
    fps: int = FPS
    # Last frame of the scene (fixed length) and last frame in which the actor still moves.
    scene_last_frame: Optional[int] = None
    motion_end_frame: Optional[int] = None
    # Scene-level marks: hop_height, hop_frames, rise_height, turn_degrees, shrink_factor, grow_factor, lie_degrees,
    # lie_flatten, peek_seconds, hold_seconds.
    marks: dict = field(default_factory=dict)


@dataclass(frozen=True)
class EditParams:
    """Structured parameters. Times are seconds from the start of the actor's scene."""

    actor: str
    keep_until_s: Decimal = Decimal(0)  # "keep the beginning": no edit before this time
    pause_at_s: Optional[Decimal] = None
    pause_s: Optional[Decimal] = None
    behind: Optional[str] = None  # obstacle name
    behind_from_s: Optional[Decimal] = None
    behind_to_s: Optional[Decimal] = None
    peek: Optional[str] = None  # "left" | "right" (screen sides of the fixed camera)


def seconds_to_frames(seconds: "Decimal | Fraction | str | int", fps: int = FPS) -> int:
    """Exact rational arithmetic, round half up to a whole frame:
    1.5 s -> 9, 2.25 s -> 13.5 -> 14 (at 6 fps)."""
    s = seconds if isinstance(seconds, Fraction) else Fraction(str(seconds))
    if s < 0:
        raise ValueError("negative duration")
    return math.floor(s * fps + Fraction(1, 2))


def supported_examples(manifest: Manifest) -> list[str]:
    a = manifest.actors[0].name if manifest.actors else "actor"
    ex = [
        f"{a}: пауза 1,5 секунды на 3-й секунде",
        f"{a}: замри на 2,25 секунды через 1 секунду, начало оставь как есть",
    ]
    for o in manifest.obstacles:
        if o.occlusion_verified:
            ex.append(f"{a}: пройди за объектом «{o.name}»")
            ex.append(f"{a}: пройди за объектом «{o.name}» и замри за ним на 1,5 секунды")
            sides = {"left": "слева", "right": "справа"}
            for side in sorted(o.peek_offsets):
                ex.append(f"{a}: пройди за объектом «{o.name}» и выгляни {sides.get(side, side)}")
    return ex


@dataclass(frozen=True)
class Report:
    ops: list
    applied: list  # human-readable lines: what will change
    warnings: list
    notes: list = field(default_factory=list)  # short English "skipped ..." lines shown next to a finished take


def _fmt_dec(v) -> str:
    return format(Decimal(str(v)).normalize(), "f").replace(".", ",")


def _fmt_s(frames: int, fps: int) -> str:
    return f"{Fraction(frames, fps).__float__():.2f}".rstrip("0").rstrip(".").replace(".", ",")


def plan_report(params: EditParams, manifest: Manifest) -> Report:
    """plan() plus a description of the applied edit and warnings (e.g. motion cut by the fixed scene length)."""
    ops = plan(params, manifest)
    fps = manifest.fps
    applied, warnings = [], []
    for op in ops:
        kind, *r = op.split(":")
        if kind == "move":
            f1, f2 = int(r[2]), int(r[3])
            until = "до конца сцены" if f2 < 0 else f"до кадра {f2 - 1}"
            applied.append(f"{params.actor}: проходит за объектом «{params.behind}» с кадра {f1} {until}")
        elif kind == "wait":
            f, n = int(r[2]), int(r[3])
            req = params.pause_s
            applied.append(f"{params.actor}: пауза: запрошено {_fmt_dec(req)} с → {n} кадров ({fps} кадров/с) → "
                           f"фактически {_fmt_s(n, fps)} с; стоит на кадрах {f + 1}–{f + n}")
            if manifest.motion_end_frame is not None and manifest.scene_last_frame is not None:
                cut = manifest.motion_end_frame + n - manifest.scene_last_frame
                if cut > 0:
                    warnings.append(f"длина сцены фиксирована ({manifest.scene_last_frame} кадров): последние {cut} "
                                    f"кадров движения не войдут в дубль")
    return Report(ops, applied, warnings)


def plan(params: EditParams, manifest: Manifest) -> list[str]:
    """Validate parameters and build the engine op list. Raises EditError, never partially applies."""
    problems: list[str] = []
    actors = {a.name.lower(): a for a in manifest.actors}
    actor = actors.get(params.actor.lower())
    if actor is None:
        problems.append(f"No actor \"{params.actor}\"; available: {', '.join(a.name for a in manifest.actors)}")
        raise EditError(problems, supported_examples(manifest))

    fps = manifest.fps
    keep = actor.first_frame + seconds_to_frames(params.keep_until_s, fps)
    ops: list[str] = []

    if params.behind is not None or params.peek is not None:
        obstacles = {o.name.lower(): o for o in manifest.obstacles}
        o = obstacles.get((params.behind or "").lower())
        if o is None:
            problems.append(f"No object \"{params.behind}\" in the scene")
        elif not o.occlusion_verified:
            problems.append(f"Hiding behind \"{o.name}\" is not verified by a render")
        else:
            f1 = actor.first_frame + seconds_to_frames(params.behind_from_s or 0, fps)
            # The add frame (first_frame) carries the actor's add event; route edits start after it.
            f1 = max(f1, keep, actor.first_frame + 1)
            if params.behind_to_s is None:
                f2 = -1  # stay behind until the end of the scene
                if not (actor.first_frame < f1 <= actor.last_frame):
                    problems.append(f"The move starts at frame {f1}, outside the actor's frames {actor.first_frame + 1}-{actor.last_frame}")
            else:
                f2 = actor.first_frame + seconds_to_frames(params.behind_to_s, fps)
                if not (actor.first_frame < f1 < f2 <= actor.last_frame):
                    problems.append(f"The move {f1}-{f2} is outside the actor's frames {actor.first_frame + 1}-{actor.last_frame}")
            dx, dy, dz = o.behind_offset
            if params.peek is not None:
                if params.peek not in o.peek_offsets:
                    problems.append(f"Peek \"{params.peek}\": allowed {sorted(o.peek_offsets)}")
                else:
                    px, py, pz = o.peek_offsets[params.peek]
                    dx, dy, dz = dx + px, dy + py, dz + pz
            ops.append(f"move:{actor.scene}:{actor.index}:{f1}:{f2}:{dx:g}:{dy:g}:{dz:g}")

    if params.pause_s is not None:
        n = seconds_to_frames(params.pause_s, fps)
        if params.pause_at_s is not None:
            at = actor.first_frame + seconds_to_frames(params.pause_at_s, fps)
        else:
            o = {x.name.lower(): x for x in manifest.obstacles}.get((params.behind or "").lower())
            if o is not None and o.pass_frame is not None:
                at = o.pass_frame
            else:
                problems.append("Say when the pause starts (for example, \"after 2 seconds\")")
                at = actor.first_frame
        if n <= 0:
            problems.append("The pause is shorter than one frame")
        if at < keep:
            problems.append("The pause starts inside the part that must stay unchanged")
        if not (actor.first_frame <= at and at + n <= actor.last_frame):
            problems.append(f"The pause {at}-{at + n} is outside the actor's frames {actor.first_frame}-{actor.last_frame}")
        ops.append(f"wait:{actor.scene}:{actor.index}:{at}:{n}")

    if not ops and not problems:
        problems.append("The script has no supported action")
    if problems:
        raise EditError(problems, supported_examples(manifest))
    return ops


# ---- Predicted effect on a per-frame position track (used to check the engine) ----

Track = dict  # frame -> (x, y, z) or None when off stage


def predict(track: Track, ops: list[str]) -> Track:
    """Predict the edited actor's track from the original one, for the ops above.

    move:S:A:F1:F2:dx:dy:dz  -> offset added for frames in [F1, F2); F2 = -1 means until the end of the scene
    wait:S:A:F:N             -> position at F held for frames F..F+N, later frames lag by N;
                                the scene length is fixed, so the last N route frames are cut.
    """
    out = dict(track)
    for op in ops:
        kind, *rest = op.split(":")
        if kind == "move":
            _, _, f1, f2, dx, dy, dz = rest
            f1, f2, d = int(f1), int(f2), (float(dx), float(dy), float(dz))
            out = {f: (tuple(p + q for p, q in zip(v, d)) if v is not None and f1 <= f and (f2 < 0 or f < f2) else v)
                   for f, v in out.items()}
        elif kind == "wait":
            _, _, f, n = rest
            f, n = int(f), int(n)
            prev = dict(out)
            out = {fr: (prev[fr] if fr <= f else prev[f] if fr <= f + n else prev.get(fr - n))
                   for fr in prev}
        elif kind in ("rotate", "pull"):
            continue   # orientation and size do not move the actor's route point
        else:
            raise ValueError(op)
    return out
# ---- Script plan: an ordered list of beats (each beat is one EditParams) -> one op list for one engine run ----
MAX_BEATS = 3


@dataclass(frozen=True)
class ScriptPlan:
    beats: tuple  # tuple[EditParams, ...], in script order
    # "How we understood": what the script called actors/objects -> scene slots. Items: {"kind": "actor"|"object",
    # "said": str, "slot": str, "remapped": bool}. Names outside the catalogue map to the first actor / first
    # occlusion-verified obstacle; the engine only ever sees slot names.
    mapping: tuple = ()
    verbs: tuple = ()   # tuple[VerbBeat, ...]: the live schema (see secondtake/verbs.py); beats stays empty then
    notes: tuple = ()   # short English notes about clauses the model dropped


def _span(op: str, actor: Actor) -> tuple[int, int]:
    """Frames of the ORIGINAL timeline an op touches: [start, end]. Open-ended move runs to the actor's last frame."""
    kind, *r = op.split(":")
    if kind == "move":
        f1, f2 = int(r[2]), int(r[3])
        return f1, (actor.last_frame if f2 < 0 else f2)
    f = int(r[2])
    return f, f


def _shift(op: str, d: int) -> str:
    """Move an op into the edited timeline: earlier waits of the same actor delayed everything after them by d frames."""
    if d == 0:
        return op
    kind, *r = op.split(":")
    if kind == "move":
        r[2] = str(int(r[2]) + d)
        if int(r[3]) >= 0:
            r[3] = str(int(r[3]) + d)
    else:
        r[2] = str(int(r[2]) + d)
    return ":".join([kind, *r])


def plan_script(script: ScriptPlan, manifest: Manifest) -> Report:
    """Validate every beat with plan_report (original-timeline times), check order, merge into one op list.
    Times in every beat are seconds of the ORIGINAL take. Beats of one actor must not overlap and must follow the
    script order; ops of later beats are moved by the frames earlier waits of that actor inserted (see predict).
    Raises EditError listing the problems of all beats; nothing is partially applied."""
    ex = supported_examples(manifest)
    if script.verbs:
        from secondtake.verbs import plan_verbs, MAX_VERB_BEATS
        if len(script.verbs) > MAX_VERB_BEATS:
            raise EditError([f"The script has {len(script.verbs)} actions; one take supports at most {MAX_VERB_BEATS}"], ex)
        vp = plan_verbs(list(script.verbs), manifest)
        notes = list(script.notes) + vp.notes
        if not vp.ops and not any(v.verb == "walk" for v in script.verbs):
            raise EditError(vp.notes or ["The script has no supported action"], ex)
        return Report(vp.ops, vp.applied, vp.warnings, notes)
    beats = script.beats
    if not beats:
        raise EditError(["The script has no supported action"], ex)
    if len(beats) > MAX_BEATS:
        raise EditError([f"The script has {len(beats)} actions; one take supports at most {MAX_BEATS}"], ex)
    problems: list[str] = []
    reports = []
    for i, b in enumerate(beats, 1):
        try:
            reports.append(plan_report(b, manifest))
        except EditError as e:
            problems += [f"Action {i}: {p}" if len(beats) > 1 else p for p in e.problems]
            reports.append(None)
    if problems:
        raise EditError(problems, ex)
    actors = {a.name.lower(): a for a in manifest.actors}
    end_of: dict[str, int] = {}      # actor -> last original frame used by earlier beats
    inserted: dict[str, int] = {}    # actor -> frames inserted by earlier waits
    ops: list[str] = []
    applied: list[str] = []
    warnings: list[str] = []
    for i, (b, rep) in enumerate(zip(beats, reports), 1):
        a = actors[b.actor.lower()]
        spans = [_span(o, a) for o in rep.ops]
        start, end = min(s for s, _ in spans), max(e for _, e in spans)
        if a.name in end_of and start < end_of[a.name]:
            problems.append(f"Action {i} starts at frame {start}, before the previous action of this actor ends (frame {end_of[a.name]}): "
                            f"actions must follow each other in time and must not overlap")
        end_of[a.name] = max(end_of.get(a.name, 0), end)
        d = inserted.get(a.name, 0)
        shifted = [_shift(o, d) for o in rep.ops]
        for o in shifted:  # earlier pauses push this beat later; it must still fit into the actor's frames
            r = o.split(":")
            end = int(r[3]) + int(r[4]) if r[0] == "wait" else max(int(r[3]), int(r[4]))
            if end > a.last_frame:
                problems.append(f"Action {i}: after the pauses of the earlier actions it runs past the end of the scene "
                                f"(frame {end}, last frame {a.last_frame}); shorten the pauses or drop an action")
                break
        ops += shifted
        inserted[a.name] = d + sum(int(o.split(":")[4]) for o in rep.ops if o.startswith("wait:"))
        pre = f"Действие {i}: " if len(beats) > 1 else ""
        applied += [pre + line for line in rep.applied]
        warnings += [w for w in rep.warnings if not w.startswith("длина сцены")]
    if problems:
        raise EditError(problems, ex)
    if manifest.motion_end_frame is not None and manifest.scene_last_frame is not None:
        cut = manifest.motion_end_frame + max(inserted.values(), default=0) - manifest.scene_last_frame
        if cut > 0:
            warnings.append(f"длина сцены фиксирована ({manifest.scene_last_frame} кадров): последние {cut} "
                            f"кадров движения не войдут в дубль")
    return Report(ops, applied, warnings)
