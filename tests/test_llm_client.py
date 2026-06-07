"""Backend-agnostic helpers: JSON parsing (Gemini path) and pricing keys."""

from src import llm_client


def test_safe_json_plain():
    assert llm_client._safe_json('{"a": 1}') == {"a": 1}


def test_safe_json_strips_code_fences():
    assert llm_client._safe_json('```json\n{"a": 1}\n```') == {"a": 1}


def test_safe_json_extracts_embedded_object():
    assert llm_client._safe_json('Here you go: {"a": 1} done') == {"a": 1}


def test_safe_json_bad_returns_none():
    assert llm_client._safe_json("not json at all") is None
    assert llm_client._safe_json("") is None


def test_pricing_key_resolves_provider():
    assert llm_client._pricing_key("claude-haiku-4-5") == "haiku"
    assert llm_client._pricing_key("claude-sonnet-4-6") == "sonnet"
    assert llm_client._pricing_key("gemini-2.5-flash") == "gemini"


def test_gemini_cost_is_zero():
    from types import SimpleNamespace
    ct = llm_client.CostTracker()
    ct.record("gemini-2.5-flash",
              SimpleNamespace(input_tokens=10000, output_tokens=5000),
              batch=False)
    assert ct.as_dict()["estimated_cost_usd"] == 0.0
    assert ct.input_tokens == 10000
