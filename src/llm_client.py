"""LLM client wrapper with two backends, selected by ``LLM_PROVIDER``.

  * anthropic (default) — forced tool use, prompt caching, Batch API, tenacity
    retries, per-token cost logging.
  * gemini — Google's free tier via its OpenAI-compatible endpoint, driven by
    JSON-output mode (robust against Gemini's stricter function-call schema
    support). Free tier may train on inputs — testing/dummy data only.

Both expose the same surface to the pipeline: ``run_tool_requests`` / ``call_tool``
returning the tool's input dict, plus a ``cost`` tracker. The fuzzy jobs only ever
need a small JSON object back, so the JSON-mode path is equivalent in practice.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

from tenacity import (
    retry, retry_if_exception_type, stop_after_attempt, wait_exponential,
)

import config
from config import (
    BATCH_DISCOUNT, CACHE_READ_MULTIPLIER, CACHE_WRITE_MULTIPLIER,
    MODEL_PRICING_KEY, PRICING,
)

log = logging.getLogger(__name__)

PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"


def load_prompt(name: str) -> str:
    return (PROMPTS_DIR / f"{name}.txt").read_text(encoding="utf-8")


@dataclass
class ToolRequest:
    custom_id: str
    system: str
    user_text: str
    tool: dict
    max_tokens: int


# --------------------------------------------------------------------------- #
# Gemini JSON-mode: per-tool shape hints (avoid relying on function-call schema)
# --------------------------------------------------------------------------- #
_GEMINI_JSON_HINT = {
    "extract_transactions": (
        '{"transactions":[{"srl":int|null,"txn_date":"YYYY-MM-DD",'
        '"value_date":"YYYY-MM-DD"|null,"description":str,"cheque_no":str|null,'
        '"cr_dr":"Cr."|"Dr.","amount":number,"balance":number|null}]}'
    ),
    "extract_metadata": (
        '{"bank_name":str|null,"account_holder":str|null,"account_no":str|null,'
        '"currency":str,"opening_balance":number|null,"closing_balance":number|null}'
    ),
    "map_columns": '{"header_row_index":int,"column_roles":{"<role>":int}}',
    "categorize": '{"assignments":{"<description>":"<label>"}}',
    "review_questions": '{"items":[{"srl":int,"question":str}]}',
}


def _safe_json(content: str | None) -> dict | None:
    if not content:
        return None
    s = content.strip()
    if s.startswith("```"):
        s = re.sub(r"^```(?:json)?\s*", "", s)
        s = re.sub(r"\s*```$", "", s)
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        i, j = s.find("{"), s.rfind("}")
        if 0 <= i < j:
            try:
                return json.loads(s[i:j + 1])
            except json.JSONDecodeError:
                return None
        return None


def _pricing_key(model: str) -> str:
    if model in MODEL_PRICING_KEY:
        return MODEL_PRICING_KEY[model]
    low = model.lower()
    for key in PRICING:
        if key in low:
            return key
    return "haiku"


def _tool_input_from_message(message) -> dict | None:
    for block in message.content:
        if getattr(block, "type", None) == "tool_use":
            return dict(block.input)
    return None


class CostTracker:
    def __init__(self) -> None:
        self.calls = 0
        self.input_tokens = 0
        self.output_tokens = 0
        self.cache_read_tokens = 0
        self.cache_write_tokens = 0
        self.cost_usd = Decimal("0")

    def record(self, model: str, usage, *, batch: bool) -> None:
        rates = PRICING[_pricing_key(model)]
        inp = getattr(usage, "input_tokens", 0) or 0
        out = getattr(usage, "output_tokens", 0) or 0
        cw = getattr(usage, "cache_creation_input_tokens", 0) or 0
        cr = getattr(usage, "cache_read_input_tokens", 0) or 0
        in_rate = Decimal(str(rates["input"]))
        out_rate = Decimal(str(rates["output"]))
        cost = (
            inp * in_rate
            + cw * in_rate * Decimal(str(CACHE_WRITE_MULTIPLIER))
            + cr * in_rate * Decimal(str(CACHE_READ_MULTIPLIER))
            + out * out_rate
        ) / Decimal(1_000_000)
        if batch:
            cost *= Decimal(str(BATCH_DISCOUNT))
        self.calls += 1
        self.input_tokens += inp
        self.output_tokens += out
        self.cache_read_tokens += cr
        self.cache_write_tokens += cw
        self.cost_usd += cost

    def as_dict(self) -> dict:
        return {
            "calls": self.calls,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cache_read_tokens": self.cache_read_tokens,
            "cache_write_tokens": self.cache_write_tokens,
            "estimated_cost_usd": float(round(self.cost_usd, 6)),
        }

    def log_summary(self) -> None:
        d = self.as_dict()
        log.info("LLM cost: %d call(s), in=%d out=%d cache_read=%d -> ~$%.4f",
                 d["calls"], d["input_tokens"], d["output_tokens"],
                 d["cache_read_tokens"], d["estimated_cost_usd"])


class LLMClient:
    def __init__(self, *, batch: bool = False, poll_interval: float = 10.0) -> None:
        self.provider = config.LLM_PROVIDER
        self.batch = batch
        self.poll_interval = poll_interval
        self.cost = CostTracker()

        if self.provider == "gemini":
            import openai  # lazy: only needed for this backend
            key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
            if not key:
                raise RuntimeError(
                    "LLM_PROVIDER=gemini but no GEMINI_API_KEY (or GOOGLE_API_KEY) "
                    "found. Get a free key at aistudio.google.com and add it to .env."
                )
            self._openai = openai
            self.client = openai.OpenAI(api_key=key, base_url=config.GEMINI_BASE_URL,
                                        max_retries=5)
            # Transient errors worth retrying (NOT BadRequest — that won't self-fix).
            self._openai_transient = (
                openai.RateLimitError, openai.InternalServerError,
                openai.APIConnectionError, openai.APITimeoutError,
            )
            self.batch = False  # no Batch API on the Gemini path
        else:
            import anthropic
            self._anthropic = anthropic
            self.client = anthropic.Anthropic()
            self._retryable = (
                anthropic.RateLimitError, anthropic.APIConnectionError,
                anthropic.APITimeoutError, anthropic.InternalServerError,
            )

    # ---- Anthropic backend --------------------------------------------- #
    @staticmethod
    def _system_blocks(system: str) -> list[dict]:
        return [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}]

    def _create_anthropic(self, model: str, req: ToolRequest):
        @retry(retry=retry_if_exception_type(self._retryable),
               wait=wait_exponential(multiplier=1, min=2, max=60),
               stop=stop_after_attempt(5), reraise=True)
        def _call():
            return self.client.messages.create(
                model=model,
                max_tokens=req.max_tokens,
                system=self._system_blocks(req.system),
                messages=[{"role": "user", "content": req.user_text}],
                tools=[req.tool],
                tool_choice={"type": "tool", "name": req.tool["name"]},
            )
        resp = _call()
        self.cost.record(model, resp.usage, batch=False)
        if resp.stop_reason == "max_tokens":
            log.warning(
                "Response for %s hit max_tokens (%d) and was truncated — the tool "
                "JSON is likely incomplete and rows may be lost. Reduce the chunk size.",
                req.custom_id, req.max_tokens,
            )
        return _tool_input_from_message(resp)

    # ---- Gemini backend (JSON-output mode) ----------------------------- #
    def _create_gemini(self, model: str, req: ToolRequest) -> dict | None:
        hint = _GEMINI_JSON_HINT.get(req.tool["name"], "")
        system = (
            req.system
            + "\n\nReturn ONLY a single JSON object"
            + (f" of the form: {hint}" if hint else "")
            + ". No prose, no markdown code fences."
        )
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": req.user_text},
        ]
        base = dict(model=model, messages=messages, max_tokens=req.max_tokens)

        # Try the best config first, then drop unsupported params on a 400.
        #   reasoning_effort="none": critical — Gemini 2.5 "thinking" otherwise
        #   eats the output budget and truncates the JSON.
        ladders = [
            {**base, "response_format": {"type": "json_object"}, "reasoning_effort": "none"},
            {**base, "response_format": {"type": "json_object"}},
            {**base, "reasoning_effort": "none"},
            {**base},
        ]

        @retry(retry=retry_if_exception_type(self._openai_transient),
               wait=wait_exponential(multiplier=1, min=2, max=60),
               stop=stop_after_attempt(5), reraise=True)
        def _call(kwargs):
            return self.client.chat.completions.create(**kwargs)

        resp = None
        last_exc = None
        for kwargs in ladders:
            try:
                resp = _call(kwargs)
                break
            except self._openai.BadRequestError as exc:
                last_exc = exc
                continue
        if resp is None:
            raise last_exc

        usage = getattr(resp, "usage", None)
        norm = SimpleNamespace(
            input_tokens=getattr(usage, "prompt_tokens", 0) or 0,
            output_tokens=getattr(usage, "completion_tokens", 0) or 0,
            cache_creation_input_tokens=0, cache_read_input_tokens=0,
        )
        self.cost.record(model, norm, batch=False)

        choice = resp.choices[0]
        parsed = _safe_json(choice.message.content)
        if parsed is None and choice.finish_reason == "length":
            log.warning("Gemini response truncated (finish_reason=length) for %s; "
                        "consider a smaller batch or higher max_tokens.", req.custom_id)
        return parsed

    # ---- Dispatch ------------------------------------------------------ #
    def call_tool(self, model: str, req: ToolRequest) -> dict | None:
        if self.provider == "gemini":
            return self._create_gemini(model, req)
        return self._create_anthropic(model, req)

    def run_tool_requests(self, model: str, reqs: list[ToolRequest]) -> list[dict | None]:
        if not reqs:
            return []
        if self.provider == "anthropic" and self.batch:
            return self._run_batch(model, reqs)
        return [self.call_tool(model, r) for r in reqs]

    def _run_batch(self, model: str, reqs: list[ToolRequest]) -> list[dict | None]:
        from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
        from anthropic.types.messages.batch_create_params import Request

        batch_requests = [
            Request(
                custom_id=r.custom_id,
                params=MessageCreateParamsNonStreaming(
                    model=model,
                    max_tokens=r.max_tokens,
                    system=self._system_blocks(r.system),
                    messages=[{"role": "user", "content": r.user_text}],
                    tools=[r.tool],
                    tool_choice={"type": "tool", "name": r.tool["name"]},
                ),
            )
            for r in reqs
        ]
        batch = self.client.messages.batches.create(requests=batch_requests)
        log.info("Submitted batch %s (%d requests); polling...", batch.id, len(batch_requests))
        while True:
            current = self.client.messages.batches.retrieve(batch.id)
            if current.processing_status == "ended":
                break
            time.sleep(self.poll_interval)

        by_id: dict[str, dict | None] = {}
        for result in self.client.messages.batches.results(batch.id):
            if result.result.type == "succeeded":
                msg = result.result.message
                self.cost.record(model, msg.usage, batch=True)
                by_id[result.custom_id] = _tool_input_from_message(msg)
            else:
                log.warning("Batch request %s ended as %s.", result.custom_id, result.result.type)
                by_id[result.custom_id] = None
        return [by_id.get(r.custom_id) for r in reqs]
