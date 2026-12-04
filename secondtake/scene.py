"""Scene configuration -> plan.Manifest. Swapping the demo scene means swapping the JSON file."""
from __future__ import annotations

import json
from pathlib import Path

from secondtake.plan import Actor, Manifest, Obstacle

SCENES = Path(__file__).parent / "scenes"


def load(scene_id: str) -> tuple[Manifest, dict]:
    cfg = json.loads((SCENES / f"{scene_id}.json").read_text(encoding="utf-8"))
    actors = tuple(Actor(a["name"], a["scene"], a["index"], a["first_frame"], a["last_frame"]) for a in cfg["actors"])
    obstacles = tuple(Obstacle(o["name"], o["occlusion_verified"], tuple(o.get("behind_offset", (0, 0, 0))),
                               {k: tuple(v) for k, v in o.get("peek_offsets", {}).items()}, o.get("pass_frame"),
                               {k: o[k] for k in ("approach_frame", "away_offset", "peek_dx") if k in o})
                      for o in cfg.get("obstacles", []))
    m = Manifest(movie=cfg["movie_spec"], camera=cfg["camera"], actors=actors, obstacles=obstacles, fps=cfg["fps"],
                 scene_last_frame=cfg.get("scene_last_frame"), motion_end_frame=cfg.get("motion_end_frame"),
                 marks=dict(cfg.get("marks", {})))
    return m, cfg


def canonical(name: str | None, cfg: dict, kind: str) -> str | None:
    """Map an alias the model returned to the configured name; unknown names pass through (plan rejects them)."""
    if name is None:
        return None
    n = name.strip().strip("«»\"'").lower()
    for item in cfg[kind]:
        if n == item["name"].lower() or n in (x.lower() for x in item.get("aliases", [])):
            return item["name"]
    return name
