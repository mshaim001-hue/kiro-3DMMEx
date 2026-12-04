"""Script / director's note (free text) -> structured edit parameters via an LLM.
The model only fills a fixed JSON schema (response_format json_schema). Everything it returns is validated
by plan.py; the model never produces engine ops. Provider: Meta Model API, Chat Completions
(OpenAI-compatible). Env: MODEL_API_KEY (required), MODEL_API_BASE, MUSE_MODEL. Without a key: MissingApiKey."""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from decimal import Decimal, InvalidOperation

from secondtake.plan import EditParams, MAX_BEATS, ScriptPlan
from secondtake.scene import canonical
from secondtake.verbs import MAX_VERB_BEATS, VERBS, VerbBeat

DEFAULT_API_BASE = "https://api.meta.ai/v1"
REASONING_EFFORT = "low"  # "none" is rejected by Muse models (HTTP 400); see .kiro/decisions/005
RETRY_CODES = (404, 429, 500, 502, 503, 504)
RETRY_DELAYS_S = (2.0, 6.0)   # up to 3 attempts per model
FALLBACK_MODELS = ["muse-spark-1.3"]  # only when MUSE_MODEL is not set; tried after the default answers 404
MAX_TOKENS = 4096  # reasoning tokens count toward this limit
_NUM = {"type": ["number", "null"]}
_STR = {"type": ["string", "null"]}
_BEAT_FIELDS = ("actor", "behind", "behind_from_s", "behind_to_s", "pause_s", "pause_at_s", "keep_until_s", "peek")
_VERB_FIELDS = ("verb", "actor", "target", "at_s", "duration_s", "amount", "side")
# One beat = one verb from the fixed list (secondtake/verbs.py). No recursion ($ref) and no maxItems: limits are enforced in code.
_BEAT = {"type": "object",
         "properties": {"verb": {"type": "string", "enum": list(VERBS)}, "actor": _STR, "target": _STR, "at_s": _NUM,
                        "duration_s": _NUM, "amount": _NUM, "side": {"type": ["string", "null"], "enum": ["left", "right", None]}},
         "required": list(_VERB_FIELDS), "additionalProperties": False}
RESPONSE_FORMAT = {"type": "json_schema", "json_schema": {"name": "script_plan", "schema": {
    "type": "object",
    "properties": {"supported": {"type": "boolean"}, "beats": {"type": "array", "items": _BEAT},
                   "dropped": {"type": "array", "items": {"type": "string"}}, "unsupported_reason": _STR},
    "required": ["supported", "beats", "dropped", "unsupported_reason"], "additionalProperties": False}}}
DEFAULT_MODEL = "muse-ember-1.0"
class MissingApiKey(RuntimeError):
    pass
class ProviderError(RuntimeError):
    pass
def api_key() -> str:
    return os.environ.get("MODEL_API_KEY", "").strip()
def api_base() -> str:
    return (os.environ.get("MODEL_API_BASE") or DEFAULT_API_BASE).rstrip("/")
def model_name() -> str:
    return os.environ.get("MUSE_MODEL") or DEFAULT_MODEL



def _prompt(command: str, cfg: dict) -> str:
    def named(x):  # name plus the aliases the scene config accepts ("столб" = колонна)
        al = [a for a in x.get("aliases", []) if a != x["name"]]
        return x["name"] + (f" (also: {', '.join(al)})" if al else "")
    actors = ", ".join(named(a) for a in cfg["actors"])
    obstacles = ", ".join(named(o) for o in cfg["obstacles"] if o["occlusion_verified"]) or "none"
    return f"""You turn a short story script (English or Russian) into JSON for a tiny 3D scene. Answer with JSON only.
Scene: one actor: {actors}. One post the actor can use: {obstacles}. The camera is fixed.
Split the script into an ordered list of beats (at most {MAX_VERB_BEATS}), in story order. One beat = one action from this fixed list:
- walk: the actor just walks along its route (duration_s = how long, only if said).
- approach: walk up to the post and stop next to it (target = the post).
- leave: walk away from the post (target).
- hide: go behind the post and stay hidden there (target; duration_s = how long, only if said).
- freeze: stand still (duration_s only if said; otherwise null).
- peek: look out from behind the post (side = "left" or "right"); it only makes sense after hide.
- hop: jump up and down (amount = number of hops, only if said).
- rise: fly or float up (amount = height only if a number is said).
- land: come back down to the ground.
- turn: turn around (amount = degrees only if said; side).
- shrink / grow: become smaller / bigger (amount = factor only if said).
- lie: lie down.
Russian hints: подошёл/подойди = approach; постоял/замри/стой/жди = freeze; спрятался/спрячься/уйди за/встань за = hide; выглянул = peek;
подпрыгнул/прыгнул = hop; взлетел/поднялся = rise; приземлился/опустился = land; повернулся = turn; уменьшился = shrink; вырос = grow;
лёг = lie; ушёл/отошёл от = leave; пошёл/идёт = walk.
Fields of a beat: verb, actor (name as written in the script, or null), target (post name as written, or null),
at_s (second of the take when it happens, only if the script says so), duration_s, amount, side. Use null for anything not said.
Names like hare, rabbit, tree, stump, post are fine: copy the name as written; the scene maps it to its actor and post.
"Hide behind X and wait there" is two beats only if the script gives separate times; otherwise hide with duration_s.
Times are seconds from the start of the take. Only write a number the script really says.
Anything the list cannot do (running or speed, colours, sounds, other characters, camera moves, new objects) is NOT a beat:
put a short English phrase with the reason in "dropped", for example "ran fast (speed is not supported)". Never refuse the whole
script because of such a phrase. If nothing at all can be done, beats=[], supported=false and unsupported_reason says why in English.
Answer schema: {{"supported": true|false, "beats": [{{"verb": ..., "actor": string|null, "target": string|null, "at_s": number|null,
"duration_s": number|null, "amount": number|null, "side": "left"|"right"|null}}], "dropped": [string], "unsupported_reason": string|null}}
Examples:
Script: The hare walked up to the tree, stood for a while and hid behind the tree.
{{"supported": true, "beats": [{{"verb": "approach", "actor": "hare", "target": "tree", "at_s": null, "duration_s": null, "amount": null, "side": null}}, {{"verb": "freeze", "actor": "hare", "target": null, "at_s": null, "duration_s": null, "amount": null, "side": null}}, {{"verb": "hide", "actor": "hare", "target": "tree", "at_s": null, "duration_s": null, "amount": null, "side": null}}], "dropped": [], "unsupported_reason": null}}
Script: Заяц побежал к дереву, подпрыгнул два раза и спрятался.
{{"supported": true, "beats": [{{"verb": "approach", "actor": "заяц", "target": "дереву", "at_s": null, "duration_s": null, "amount": null, "side": null}}, {{"verb": "hop", "actor": "заяц", "target": null, "at_s": null, "duration_s": null, "amount": 2, "side": null}}, {{"verb": "hide", "actor": "заяц", "target": null, "at_s": null, "duration_s": null, "amount": null, "side": null}}], "dropped": ["побежал (ran fast: speed is not supported)"], "unsupported_reason": null}}
Script: After 3 seconds the cube turns around and freezes for one and a half seconds.
{{"supported": true, "beats": [{{"verb": "turn", "actor": "cube", "target": null, "at_s": 3, "duration_s": null, "amount": null, "side": null}}, {{"verb": "freeze", "actor": "cube", "target": null, "at_s": null, "duration_s": 1.5, "amount": null, "side": null}}], "dropped": [], "unsupported_reason": null}}
Script: turn the camera to the left
{{"supported": false, "beats": [], "dropped": [], "unsupported_reason": "the camera is fixed"}}
Script: {command}
"""
def _extract_json(text: str) -> dict:
    t = (text or "").strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", t, re.S)
    if m:
        t = m.group(1).strip()
    if not t.startswith("{"):
        i, j = t.find("{"), t.rfind("}")
        if 0 <= i < j:
            t = t[i:j + 1]
    try:
        out = json.loads(t)
    except ValueError:
        raise ProviderError("the model did not return JSON")
    if not isinstance(out, dict):
        raise ProviderError("the model did not return a JSON object")
    return out
def _api_detail(e, key: str) -> str:
    """Short API error text (error.message), truncated, with the key redacted. Never the whole body."""
    try:
        msg = str(json.loads(e.read()).get("error", {}).get("message", ""))[:200]
    except Exception:
        return ""
    return f": {msg.replace(key, '***')}" if msg else ""
def _call_llm(prompt: str, timeout: float = 60) -> dict:
    key = api_key()
    if not key:
        raise MissingApiKey("MODEL_API_KEY is not set: put your Meta API key in the environment (see .env.example)")
    models = [model_name()]
    if not os.environ.get("MUSE_MODEL"):
        models += FALLBACK_MODELS      # the default may answer "model not found" for a while; same API, same key
    try:
        for mi, model in enumerate(models):
            body = json.dumps({"model": model, "temperature": 0, "reasoning_effort": REASONING_EFFORT,
                               "max_tokens": MAX_TOKENS, "response_format": RESPONSE_FORMAT,
                               "messages": [{"role": "user", "content": prompt}]}).encode()
            req = urllib.request.Request(f"{api_base()}/chat/completions", data=body, method="POST",
                                         headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
            try:
                for delay in (*RETRY_DELAYS_S, None):
                    try:
                        with urllib.request.urlopen(req, timeout=timeout) as r:
                            data = json.loads(r.read())
                        break
                    except urllib.error.HTTPError as e:
                        if e.code not in RETRY_CODES or delay is None:
                            raise
                        time.sleep(delay)  # transient: CI runs 46935159512 and 47100826859 got "model not found" for an existing model
                break
            except urllib.error.HTTPError as e:
                if e.code != 404 or mi == len(models) - 1:
                    raise
    except urllib.error.HTTPError as e:
        raise ProviderError(f"Meta API: HTTP {e.code}" + {401: " (check MODEL_API_KEY)", 403: " (check MODEL_API_KEY)",
                                                   400: " (request rejected: check MUSE_MODEL and parameters)",
                                                   429: " (rate limit, try again later)"}.get(e.code, "")
                            + _api_detail(e, key))
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise ProviderError(f"Meta API is unreachable: {type(e).__name__}")
    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        raise ProviderError("Meta API: unexpected response format")
    return _extract_json(content)
def resolve(name, cfg: dict, kind: str):
    """(slot, said, remapped). Known names/aliases keep their slot. An unknown actor takes the first actor slot; an unknown
    'behind' object takes the first occlusion-verified obstacle (the engine can only occlude what was verified).
    With no verified obstacle the name passes through and plan.py refuses it."""
    if not name or not str(name).strip():
        return None, None, False
    said = str(name).strip().strip("«»\"'")
    c = canonical(said, cfg, kind)
    items = cfg[kind]
    if any(c == i["name"] for i in items):
        return c, said, False
    slots = items if kind == "actors" else [o for o in items if o.get("occlusion_verified")]
    return (slots[0]["name"], said, True) if slots else (c, said, False)
def _dec(v):
    if v is None or v == "":
        return None
    try:
        return Decimal(str(v).replace(",", "."))
    except InvalidOperation:
        raise ValueError(f"not a number: {v!r}")


_WORDS = {"полторы": "1.5", "полтора": "1.5", "половину": "0.5", "пол": "0.5", "одну": "1", "одна": "1", "один": "1",
          "две": "2", "два": "2", "три": "3", "четыре": "4", "пять": "5", "дважды": "2", "трижды": "3"}
_COMPOUND = {"две с четвертью": "2.25", "две с половиной": "2.5", "одну с четвертью": "1.25", "три с половиной": "3.5"}


_EN_NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
_EN_FRAC = {"half": "0.5", "quarter": "0.25"}
_EN_UNIT = r"(?:seconds?|secs?)\b"
_EN_W = r"(one|two|three|four|five|six|seven|eight|nine|ten)"
# English number words count only next to a time unit, so "one hare" or "no one" never become a stated time.
_EN_PATTERNS = [
    (re.compile(r"\b(?:a|one)\s+second\s+and\s+(?:a\s+)?(half|quarter)\b"), lambda m: Decimal(1) + Decimal(_EN_FRAC[m.group(1)])),
    (re.compile(r"\bhalf\s+(?:a\s+)?second\b"), lambda m: Decimal("0.5")),
    (re.compile(r"\b(?:a\s+)?quarter\s+(?:of\s+)?(?:a\s+)?second\b"), lambda m: Decimal("0.25")),
    (re.compile(r"\b" + _EN_W + r"\s+and\s+(?:a\s+)?(half|quarter)\s+" + _EN_UNIT),
     lambda m: Decimal(_EN_NUM[m.group(1)]) + Decimal(_EN_FRAC[m.group(2)])),
    (re.compile(r"\b" + _EN_W + r"\s+" + _EN_UNIT), lambda m: Decimal(_EN_NUM[m.group(1)])),
    (re.compile(r"\ba\s+second\b"), lambda m: Decimal(1)),
    (re.compile(r"\btwice\b"), lambda m: Decimal(2)),
    (re.compile(r"\b" + _EN_W + r"\s+times\b"), lambda m: Decimal(_EN_NUM[m.group(1)])),
]


def numbers_in(text: str) -> set:
    """Numbers stated in the script, as Decimals: digits with ',' or '.', common Russian number words, and English number words
    next to a time unit ("two seconds", "one and a half seconds", "half a second")."""
    t = text.lower().replace("ё", "е")
    found = {Decimal(m.replace(",", ".")) for m in re.findall(r"\d+(?:[.,]\d+)?", t)}
    for rx, val in _EN_PATTERNS:
        for m in rx.finditer(t):
            found.add(val(m))
        t = rx.sub(" ", t)
    for k, v in _COMPOUND.items():
        if k in t:
            found.add(Decimal(v))
            t = t.replace(k, " ")
    for w in re.findall(r"[а-я]+", t):
        if w in _WORDS:
            found.add(Decimal(_WORDS[w]))
    return found
NUMERIC = ("behind_from_s", "behind_to_s", "pause_s", "pause_at_s", "keep_until_s")


class Unsupported(Exception):
    def __init__(self, reason: str, raw: dict):
        super().__init__(reason)
        self.reason = reason
        self.raw = raw


def _merge_pause_behind(beats: list) -> list:
    """'Go behind X and wait there' is one beat. Models sometimes split it into [behind] + [pause without a time]; join them."""
    out = []
    for b in beats:
        prev = out[-1] if out else None
        only_pause = (b.get("pause_s") is not None and b.get("pause_at_s") is None and not b.get("behind")
                      and not b.get("peek") and b.get("behind_from_s") is None and b.get("behind_to_s") is None)
        if (prev and only_pause and prev.get("behind") and prev.get("pause_s") is None
                and prev.get("behind_to_s") is None and (b.get("actor") in (None, prev.get("actor")))):
            prev["pause_s"] = b["pause_s"]
            continue
        out.append(b)
    return out
def _parse_verbs(command: str, cfg: dict, raw: dict) -> tuple[ScriptPlan, dict]:
    """Soft mapping: unknown verbs, ungrounded numbers and extra beats are dropped with a short note; the script is refused only
    when nothing usable is left."""
    notes = [f"Skipped: {str(x).strip()[:120]}" for x in (raw.get("dropped") or []) if str(x).strip()]
    beats = [b for b in raw.get("beats") or [] if isinstance(b, dict)]
    good = []
    for b in beats:
        if b.get("verb") in VERBS:
            good.append(b)
        else:
            notes.append(f"Skipped: unknown action \"{b.get('verb')}\"")
    if len(good) > MAX_VERB_BEATS:
        notes.append(f"Skipped: only the first {MAX_VERB_BEATS} actions fit one take")
        good = good[:MAX_VERB_BEATS]
    if not good:
        raise Unsupported(raw.get("unsupported_reason") or "the script has no supported action", raw)
    stated = numbers_in(command)
    used, out, mapping, seen = set(), [], [], set()
    dropped_numbers = []

    def note(kind, said, slot, remapped):
        if said and (kind, said.lower()) not in seen:
            seen.add((kind, said.lower()))
            mapping.append({"kind": kind, "said": said, "slot": slot, "remapped": remapped})
    for b in good:
        vals = {}
        for k in ("at_s", "duration_s", "amount"):
            v = _dec(b.get(k))
            if v is not None and v not in stated:
                dropped_numbers.append(f"{k}={v}")
                v = None
            if v is not None:
                used.add(v)
            vals[k] = v
        actor, a_said, a_re = resolve(b.get("actor"), cfg, "actors")
        actor = actor or cfg["actors"][0]["name"]
        if a_said:
            note("actor", a_said, actor, a_re)
        target, t_said, t_re = resolve(b.get("target"), cfg, "obstacles")
        if target is not None:
            note("object", t_said, target, t_re)
        side = b.get("side") if b.get("side") in ("left", "right") else None
        out.append(VerbBeat(b["verb"], actor, target, vals["at_s"], vals["duration_s"], vals["amount"], side))
    raw["_dropped_unstated_numbers"] = dropped_numbers
    unused = sorted(stated - used)
    if unused:
        notes.append("Ignored the number " + ", ".join(str(u) for u in unused))
    return ScriptPlan((), tuple(mapping), tuple(out), tuple(notes)), raw


def parse(command: str, cfg: dict, llm=_call_llm) -> tuple[ScriptPlan, dict]:
    """Returns (ScriptPlan, raw model JSON). Verb beats (the live schema) become ScriptPlan.verbs; the older edit-parameter beats
    (behind / pause_s ...) still parse into ScriptPlan.beats. Raises Unsupported when nothing usable is left."""
    raw = llm(_prompt(command, cfg))
    if any(isinstance(b, dict) and "verb" in b for b in raw.get("beats") or []) or ("dropped" in raw and not raw.get("beats")):
        return _parse_verbs(command, cfg, raw)
    return _parse_edit_params(command, cfg, raw)


def _parse_edit_params(command: str, cfg: dict, raw: dict) -> tuple[ScriptPlan, dict]:
    if not raw.get("supported", True):
        raise Unsupported(raw.get("unsupported_reason") or "the script is outside what the scene supports", raw)
    beats = raw.get("beats")
    if not isinstance(beats, list) or not beats:
        raise Unsupported("the script has no supported action", raw)
    if len(beats) > MAX_BEATS:
        raise Unsupported(f"the script has {len(beats)} actions; one take supports at most {MAX_BEATS}", raw)
    # Grounding: a number the model returned is kept only if the script actually states it (whole text, any beat).
    stated = numbers_in(command)
    dropped = []
    for i, beat in enumerate(beats, 1):
        for k in NUMERIC:
            v = _dec(beat.get(k))
            if v is not None and v not in stated:
                dropped.append(f"beat{i}.{k}={v}" if len(beats) > 1 else f"{k}={v}")
                beat[k] = None
    raw["_dropped_unstated_numbers"] = dropped
    # Reverse grounding: a number stated in the script must end up in some field of some beat; otherwise part of the
    # script was silently ignored and the edit is refused instead of applying half of it.
    used = {_dec(b.get(k)) for b in beats for k in NUMERIC} - {None}
    unused = sorted(stated - used)
    if unused:
        raise Unsupported("could not tell what the number " + ", ".join(str(u) for u in unused)
                          + " refers to; try something like: \"freeze behind the post for 2.25 seconds\"", raw)
    beats = _merge_pause_behind(beats)
    out, mapping, seen = [], [], set()
    def note(kind, said, slot, remapped):
        if said and (kind, said.lower()) not in seen:
            seen.add((kind, said.lower()))
            mapping.append({"kind": kind, "said": said, "slot": slot, "remapped": remapped})
    for beat in beats:
        actor, a_said, a_re = resolve(beat.get("actor"), cfg, "actors")
        if actor is None:
            actor = cfg["actors"][0]["name"]
        else:
            note("actor", a_said, actor, a_re)
        behind, b_said, b_re = resolve(beat.get("behind"), cfg, "obstacles")
        if behind is not None:
            note("object", b_said, behind, b_re)
        out.append(EditParams(
            actor=actor,
            keep_until_s=_dec(beat.get("keep_until_s")) or Decimal(0),
            pause_at_s=_dec(beat.get("pause_at_s")),
            pause_s=_dec(beat.get("pause_s")),
            behind=behind,
            behind_from_s=_dec(beat.get("behind_from_s")),
            behind_to_s=_dec(beat.get("behind_to_s")),
            peek=beat.get("peek"),
        ))
    return ScriptPlan(tuple(out), tuple(mapping)), raw
