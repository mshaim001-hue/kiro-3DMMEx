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

DEFAULT_API_BASE = "https://api.meta.ai/v1"
REASONING_EFFORT = "low"  # "none" is rejected by Muse models (HTTP 400); see .kiro/decisions/005
RETRY_CODES = (404, 429, 500, 502, 503, 504)
RETRY_DELAYS_S = (2.0, 6.0)   # up to 3 attempts per model
FALLBACK_MODELS = ["muse-spark-1.3"]  # only when MUSE_MODEL is not set; tried after the default answers 404
MAX_TOKENS = 4096  # reasoning tokens count toward this limit
_NUM = {"type": ["number", "null"]}
_STR = {"type": ["string", "null"]}
_BEAT_FIELDS = ("actor", "behind", "behind_from_s", "behind_to_s", "pause_s", "pause_at_s", "keep_until_s", "peek")
_BEAT = {"type": "object",
         "properties": {"actor": _STR, "behind": _STR, "behind_from_s": _NUM, "behind_to_s": _NUM, "pause_s": _NUM,
                        "pause_at_s": _NUM, "keep_until_s": _NUM,
                        "peek": {"type": ["string", "null"], "enum": ["left", "right", None]}},
         "required": list(_BEAT_FIELDS), "additionalProperties": False}
# One beat = one EditParams. No recursion ($ref) and no maxItems: the beat limit is enforced in code.
RESPONSE_FORMAT = {"type": "json_schema", "json_schema": {"name": "script_plan", "schema": {
    "type": "object",
    "properties": {"supported": {"type": "boolean"}, "beats": {"type": "array", "items": _BEAT},
                   "unsupported_reason": _STR},
    "required": ["supported", "beats", "unsupported_reason"], "additionalProperties": False}}}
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
        return x["name"] + (f" (также: {', '.join(al)})" if al else "")
    actors = ", ".join(named(a) for a in cfg["actors"])
    obstacles = ", ".join(named(o) for o in cfg["obstacles"] if o["occlusion_verified"]) or "нет"
    return f"""Ты переводишь сценарий (одно или несколько предложений) для короткой 3D-сцены в JSON. Отвечай только JSON.
Сцена: актёры: {actors}. Объекты, за которыми можно пройти: {obstacles}. Камера фиксирована.
Сценарий может быть на английском или на русском. Поле unsupported_reason всегда пиши по-английски, одной короткой фразой.
Сценарий разбей на упорядоченные биты (beats) в порядке времени. Один бит = одно действие актёра.
В бит попадают только действия из словаря сцены:
- пройти за объектом (behind = имя объекта; behind_from_s / behind_to_s = секунды от начала, если сказаны);
- пауза/замереть на N секунд (pause_s = N; pause_at_s = через сколько секунд от начала, если сказано);
- выглянуть слева/справа из-за объекта (peek = "left" | "right");
- «начало оставь как есть» без числа не задаёт ничего.
«Уйди за объект и замри там» — это ОДИН бит (behind и pause_s вместе), а не два.
Все времена считай от начала исходного дубля, а не от конца предыдущего бита.
Не больше {MAX_BEATS} битов. Если действий больше, ставь supported=false и объясни это в unsupported_reason.
Актёр и объект могут называться в сценарии иначе (заяц, hare, дерево, tree, пень): это не отказ. Пиши в actor и behind имя так,
как оно сказано в сценарии (если оно есть в списке, то основное имя из списка); сцена сама подставит доступный слот. Всё остальное (цвет, размер, звук, новые объекты, камера, прыжки, повороты, скорость) не поддерживается:
если в сценарии есть хоть одна неподдерживаемая часть, ставь supported=false, beats=[] и объясни её в unsupported_reason.
Схема ответа:
{{"supported": true|false, "beats": [{{"actor": строка|null, "behind": строка|null, "behind_from_s": число|null,
 "behind_to_s": число|null, "pause_s": число|null, "pause_at_s": число|null, "keep_until_s": число|null,
 "peek": "left"|"right"|null}}], "unsupported_reason": строка|null}}
Числа пиши цифрами с точкой: «полторы» = 1.5, «две с четвертью» = 2.25, "one and a half seconds" = 1.5, "half a second" = 0.5.
Каждое числовое поле заполняй только числом, которое прямо сказано в сценарии; иначе null.
Пауза «там», «за ним» без времени означает паузу за объектом: pause_at_s = null.
«Постой», «замри», «подожди», «остановись», "wait", "freeze", "stop", "stand still" — это пауза. «Уйди за», «спрячься за», «пройди за», "go behind", "hide behind", "walk behind" — это behind.
Примеры:
Сценарий: спрячь куб за колонной
{{"supported": true, "beats": [{{"actor": "куб", "behind": "колонна", "behind_from_s": null, "behind_to_s": null, "pause_s": null, "pause_at_s": null, "keep_until_s": null, "peek": null}}], "unsupported_reason": null}}
Сценарий: Куб идёт как обычно. Через 3 секунды он замирает на 2 секунды. Потом, на 8 секунде, замирает ещё на 1 секунду.
{{"supported": true, "beats": [{{"actor": "куб", "behind": null, "behind_from_s": null, "behind_to_s": null, "pause_s": 2, "pause_at_s": 3, "keep_until_s": null, "peek": null}}, {{"actor": "куб", "behind": null, "behind_from_s": null, "behind_to_s": null, "pause_s": 1, "pause_at_s": 8, "keep_until_s": null, "peek": null}}], "unsupported_reason": null}}
Сценарий: The hare walks behind the post and freezes there for one and a half seconds.
{{"supported": true, "beats": [{{"actor": "hare", "behind": "post", "behind_from_s": null, "behind_to_s": null, "pause_s": 1.5, "pause_at_s": null, "keep_until_s": null, "peek": null}}], "unsupported_reason": null}}
Сценарий: поверни камеру влево
{{"supported": false, "beats": [], "unsupported_reason": "the camera is fixed"}}
Сценарий: {command}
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
          "две": "2", "два": "2", "три": "3", "четыре": "4", "пять": "5"}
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
def parse(command: str, cfg: dict, llm=_call_llm) -> tuple[ScriptPlan, dict]:
    """Returns (ScriptPlan, raw model JSON). Raises Unsupported when the model flags the script as out of vocabulary,
    returns no beats, returns more than MAX_BEATS, or when a number stated in the script was not used."""
    raw = llm(_prompt(command, cfg))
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
