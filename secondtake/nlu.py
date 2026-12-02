"""Script / director's note (free text) -> structured edit parameters via an LLM.
The model only fills a fixed JSON schema (response_format json_schema). Everything it returns is validated
by plan.py; the model never produces engine ops. Provider: Meta Model API, Chat Completions
(OpenAI-compatible). Env: MODEL_API_KEY (required), MODEL_API_BASE, MUSE_MODEL. Without a key: MissingApiKey."""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from decimal import Decimal, InvalidOperation

from secondtake.plan import EditParams
from secondtake.scene import canonical

DEFAULT_API_BASE = "https://api.meta.ai/v1"
REASONING_EFFORT = "low"  # "none" is rejected by Muse models (HTTP 400); see .kiro/decisions/005
MAX_TOKENS = 4096  # reasoning tokens count toward this limit
_NUM = {"type": ["number", "null"]}
_STR = {"type": ["string", "null"]}
RESPONSE_FORMAT = {"type": "json_schema", "json_schema": {"name": "edit_params", "schema": {
    "type": "object",
    "properties": {"supported": {"type": "boolean"}, "actor": _STR, "behind": _STR, "behind_from_s": _NUM,
                   "behind_to_s": _NUM, "pause_s": _NUM, "pause_at_s": _NUM, "keep_until_s": _NUM,
                   "peek": {"type": ["string", "null"], "enum": ["left", "right", None]},
                   "unsupported_reason": _STR},
    "required": ["supported", "actor", "behind", "behind_from_s", "behind_to_s", "pause_s", "pause_at_s",
                 "keep_until_s", "peek", "unsupported_reason"],
    "additionalProperties": False}}}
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

FIELDS = ("actor", "behind", "behind_from_s", "behind_to_s", "pause_s", "pause_at_s", "keep_until_s", "peek")


def _prompt(command: str, cfg: dict) -> str:
    actors = ", ".join(a["name"] for a in cfg["actors"])
    obstacles = ", ".join(o["name"] for o in cfg["obstacles"] if o["occlusion_verified"]) or "нет"
    return f"""Ты переводишь сценарий или режиссёрскую правку для короткой 3D-сцены в JSON. Отвечай только JSON.
Сцена: актёры: {actors}. Объекты, за которыми можно пройти: {obstacles}. Камера фиксирована.
Поддерживаются только такие правки:
- пройти за объектом (behind = имя объекта; behind_from_s = с какой секунды, если сказано);
- пауза/замереть на N секунд (pause_s = N; pause_at_s = через сколько секунд от начала, если сказано);
- «начало оставь как есть» без числа не задаёт ничего.
Всё остальное (цвет, размер, звук, новые объекты, камера, прыжки, повороты, скорость) не поддерживается.
Схема ответа:
{{"supported": true|false, "actor": строка|null, "behind": строка|null, "behind_from_s": число|null,
 "behind_to_s": число|null, "pause_s": число|null, "pause_at_s": число|null, "keep_until_s": число|null,
 "peek": "left"|"right"|null, "unsupported_reason": строка|null}}
Числа пиши цифрами с точкой: «полторы» = 1.5, «две с четвертью» = 2.25.
Каждое числовое поле заполняй только числом, которое прямо сказано в правке; иначе null.
Пауза «там», «за ним» без времени означает паузу за объектом: pause_at_s = null.
«Постой», «замри», «подожди», «остановись» — это пауза. «Уйди за», «спрячься за», «пройди за» — это behind.
Если в правке есть хоть одна неподдерживаемая часть, ставь supported=false и объясни её в unsupported_reason.
Примеры:
Правка: спрячь куб за колонной
{{"supported": true, "actor": "куб", "behind": "колонна", "behind_from_s": null, "behind_to_s": null, "pause_s": null, "pause_at_s": null, "keep_until_s": null, "peek": null, "unsupported_reason": null}}
Правка: через 3 секунды пусть куб подождёт 2 секунды
{{"supported": true, "actor": "куб", "behind": null, "behind_from_s": null, "behind_to_s": null, "pause_s": 2, "pause_at_s": 3, "keep_until_s": null, "peek": null, "unsupported_reason": null}}
Правка: поверни камеру влево
{{"supported": false, "actor": null, "behind": null, "behind_from_s": null, "behind_to_s": null, "pause_s": null, "pause_at_s": null, "keep_until_s": null, "peek": null, "unsupported_reason": "камера фиксирована"}}
Правка: {command}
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
        raise ProviderError("модель вернула не JSON")
    if not isinstance(out, dict):
        raise ProviderError("модель вернула не объект JSON")
    return out
def _call_llm(prompt: str, timeout: float = 60) -> dict:
    key = api_key()
    if not key:
        raise MissingApiKey("не задан MODEL_API_KEY: укажите ключ Meta API в окружении (см. .env.example)")
    body = json.dumps({"model": model_name(), "temperature": 0, "reasoning_effort": REASONING_EFFORT,
                       "max_tokens": MAX_TOKENS, "response_format": RESPONSE_FORMAT,
                       "messages": [{"role": "user", "content": prompt}]}).encode()
    req = urllib.request.Request(f"{api_base()}/chat/completions", data=body, method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise ProviderError(f"Meta API: HTTP {e.code}" + {401: " (проверьте MODEL_API_KEY)", 403: " (проверьте MODEL_API_KEY)",
                                                   400: " (запрос отклонён: проверьте MUSE_MODEL и параметры)",
                                                   429: " (лимит запросов, повторите позже)"}.get(e.code, ""))
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise ProviderError(f"Meta API недоступен: {type(e).__name__}")
    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        raise ProviderError("Meta API: неожиданный формат ответа")
    return _extract_json(content)
def _dec(v):
    if v is None or v == "":
        return None
    try:
        return Decimal(str(v).replace(",", "."))
    except InvalidOperation:
        raise ValueError(f"не число: {v!r}")


_WORDS = {"полторы": "1.5", "полтора": "1.5", "половину": "0.5", "пол": "0.5", "одну": "1", "одна": "1", "один": "1",
          "две": "2", "два": "2", "три": "3", "четыре": "4", "пять": "5"}
_COMPOUND = {"две с четвертью": "2.25", "две с половиной": "2.5", "одну с четвертью": "1.25", "три с половиной": "3.5"}


def numbers_in(text: str) -> set:
    """Numbers stated in the note, as Decimals (digits with ',' or '.', and common Russian number words)."""
    t = text.lower().replace("ё", "е")
    found = {Decimal(m.replace(",", ".")) for m in re.findall(r"\d+(?:[.,]\d+)?", t)}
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


def parse(command: str, cfg: dict, llm=_call_llm) -> tuple[EditParams, dict]:
    """Returns (params, raw model JSON). Raises Unsupported when the model flags the note as out of vocabulary."""
    raw = llm(_prompt(command, cfg))
    if not raw.get("supported", True):
        raise Unsupported(raw.get("unsupported_reason") or "правка вне словаря", raw)
    # Grounding: a number the model returned is kept only if the note actually states it.
    stated = numbers_in(command)
    dropped = []
    for k in NUMERIC:
        v = _dec(raw.get(k))
        if v is not None and v not in stated:
            dropped.append(f"{k}={v}")
            raw[k] = None
    raw["_dropped_unstated_numbers"] = dropped
    # Reverse grounding: a number stated in the note must end up in some field; otherwise part of the note was
    # silently ignored (e.g. a pause dropped) and the edit is refused instead of applying half of it.
    used = {_dec(raw.get(k)) for k in NUMERIC} - {None}
    unused = sorted(stated - used)
    if unused:
        raise Unsupported("не удалось однозначно понять часть команды с числом "
                          + ", ".join(str(u).replace(".", ",") for u in unused)
                          + "; сформулируйте, например: «замри за колонной на 2,25 секунды»", raw)
    actor = canonical(raw.get("actor"), cfg, "actors") or cfg["actors"][0]["name"]
    params = EditParams(
        actor=actor,
        keep_until_s=_dec(raw.get("keep_until_s")) or Decimal(0),
        pause_at_s=_dec(raw.get("pause_at_s")),
        pause_s=_dec(raw.get("pause_s")),
        behind=canonical(raw.get("behind"), cfg, "obstacles"),
        behind_from_s=_dec(raw.get("behind_from_s")),
        behind_to_s=_dec(raw.get("behind_to_s")),
        peek=raw.get("peek"),
    )
    return params, raw
