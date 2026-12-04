"""Meta Chat Completions provider: HTTP is mocked, no key or network needed."""
import io
import json
import urllib.error
import pytest
from secondtake import nlu

OK = {"supported": True, "actor": "куб", "behind": "колонна", "pause_s": 2.25}


class Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def chat(content):
    return Resp(json.dumps({"choices": [{"message": {"content": content}}]}).encode())


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    monkeypatch.setattr(nlu, "RETRY_DELAYS_S", (0, 0))
    for v in ("MODEL_API_KEY", "MODEL_API_BASE", "MUSE_MODEL"):
        monkeypatch.delenv(v, raising=False)


def test_no_key_is_explicit_error_and_no_request(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("network must not be touched")
    monkeypatch.setattr(nlu.urllib.request, "urlopen", boom)
    with pytest.raises(nlu.MissingApiKey, match="MODEL_API_KEY"):
        nlu._call_llm("x")


def test_request_shape_defaults(monkeypatch):
    monkeypatch.setenv("MODEL_API_KEY", "test-key")
    seen = {}

    def fake(req, timeout):
        seen["url"], seen["auth"] = req.full_url, req.get_header("Authorization")
        seen["body"] = json.loads(req.data)
        return chat(json.dumps(OK))
    monkeypatch.setattr(nlu.urllib.request, "urlopen", fake)
    assert nlu._call_llm("prompt") == OK
    assert seen["url"] == "https://api.meta.ai/v1/chat/completions"
    assert seen["auth"] == "Bearer test-key"
    assert seen["body"]["model"] == "muse-ember-1.0"
    assert seen["body"]["messages"] == [{"role": "user", "content": "prompt"}]
    assert seen["body"]["reasoning_effort"] == "low"
    rf = seen["body"]["response_format"]
    assert rf["type"] == "json_schema" and rf["json_schema"]["schema"]["additionalProperties"] is False
    assert "strict" not in rf["json_schema"]  # not in Meta docs; may be rejected


def test_env_overrides(monkeypatch):
    monkeypatch.setenv("MODEL_API_KEY", "k")
    monkeypatch.setenv("MODEL_API_BASE", "http://x.test/v9/")
    monkeypatch.setenv("MUSE_MODEL", "other")
    seen = {}
    monkeypatch.setattr(nlu.urllib.request, "urlopen",
                        lambda req, timeout: (seen.update(u=req.full_url, m=json.loads(req.data)["model"]), chat("{}"))[1])
    nlu._call_llm("p")
    assert seen == {"u": "http://x.test/v9/chat/completions", "m": "other"}


def test_code_fenced_json_is_accepted(monkeypatch):
    monkeypatch.setenv("MODEL_API_KEY", "k")
    monkeypatch.setattr(nlu.urllib.request, "urlopen",
                        lambda req, timeout: chat("```json\n" + json.dumps(OK) + "\n```"))
    assert nlu._call_llm("p") == OK


@pytest.mark.parametrize("code,hint", [(401, "MODEL_API_KEY"), (500, "HTTP 500")])
def test_http_errors_are_provider_errors_without_leaking_key(monkeypatch, code, hint):
    monkeypatch.setenv("MODEL_API_KEY", "secret-123")

    def fake(req, timeout):
        raise urllib.error.HTTPError(req.full_url, code, "err", {}, io.BytesIO(b"secret-123"))
    monkeypatch.setattr(nlu.urllib.request, "urlopen", fake)
    with pytest.raises(nlu.ProviderError, match=hint) as e:
        nlu._call_llm("p")
    assert "secret-123" not in str(e.value)


@pytest.mark.parametrize("content", ["не json", "[1]"])
def test_bad_model_output(monkeypatch, content):
    monkeypatch.setenv("MODEL_API_KEY", "k")
    monkeypatch.setattr(nlu.urllib.request, "urlopen", lambda req, timeout: chat(content))
    with pytest.raises(nlu.ProviderError):
        nlu._call_llm("p")


def test_unexpected_response_shape(monkeypatch):
    monkeypatch.setenv("MODEL_API_KEY", "k")
    monkeypatch.setattr(nlu.urllib.request, "urlopen", lambda req, timeout: Resp(b'{"x": 1}'))
    with pytest.raises(nlu.ProviderError, match="unexpected response format"):
        nlu._call_llm("p")


def test_network_failure(monkeypatch):
    monkeypatch.setenv("MODEL_API_KEY", "k")

    def fake(req, timeout):
        raise urllib.error.URLError("down")
    monkeypatch.setattr(nlu.urllib.request, "urlopen", fake)
    with pytest.raises(nlu.ProviderError, match="unreachable"):
        nlu._call_llm("p")


def test_one_retry_on_transient_404_then_success(monkeypatch):
    monkeypatch.setenv("MODEL_API_KEY", "k")
    n = {"c": 0}

    def fake(req, timeout):
        n["c"] += 1
        if n["c"] == 1:
            raise urllib.error.HTTPError(req.full_url, 404, "nf", {}, io.BytesIO(b"{}"))
        return chat(json.dumps(OK))
    monkeypatch.setattr(nlu.urllib.request, "urlopen", fake)
    assert nlu._call_llm("p") == OK and n["c"] == 2


def test_only_two_retries(monkeypatch):
    monkeypatch.setenv("MODEL_API_KEY", "k")
    n = {"c": 0}

    def fake(req, timeout):
        n["c"] += 1
        raise urllib.error.HTTPError(req.full_url, 503, "x", {}, io.BytesIO(b"{}"))
    monkeypatch.setattr(nlu.urllib.request, "urlopen", fake)
    with pytest.raises(nlu.ProviderError, match="503"):
        nlu._call_llm("p")
    assert n["c"] == 3   # one try and two retries


def test_prompt_lists_aliases():
    from secondtake.scene import load
    _, cfg = load("own_column")
    assert "столб" in nlu._prompt("x", cfg)


def test_falls_back_to_the_second_model_when_the_default_keeps_answering_404(monkeypatch):
    monkeypatch.setenv("MODEL_API_KEY", "k")
    models = []

    def fake(req, timeout):
        m = json.loads(req.data)["model"]
        models.append(m)
        if m == "muse-ember-1.0":
            raise urllib.error.HTTPError(req.full_url, 404, "nf", {}, io.BytesIO(b"{}"))
        return chat(json.dumps(OK))
    monkeypatch.setattr(nlu.urllib.request, "urlopen", fake)
    assert nlu._call_llm("p") == OK
    assert models == ["muse-ember-1.0"] * 3 + ["muse-spark-1.3"]


def test_explicit_model_has_no_fallback(monkeypatch):
    monkeypatch.setenv("MODEL_API_KEY", "k"); monkeypatch.setenv("MUSE_MODEL", "mine")
    seen = []

    def fake(req, timeout):
        seen.append(json.loads(req.data)["model"])
        raise urllib.error.HTTPError(req.full_url, 404, "nf", {}, io.BytesIO(b"{}"))
    monkeypatch.setattr(nlu.urllib.request, "urlopen", fake)
    with pytest.raises(nlu.ProviderError, match="404"):
        nlu._call_llm("p")
    assert set(seen) == {"mine"}
