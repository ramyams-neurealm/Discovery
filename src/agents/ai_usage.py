"""Observability for the AI steps: tokens, estimated cost, time, retries.

How it works
------------
* The supervisor opens one ``track_stage()`` scope per AI step
  (Classification, Compliance). The scope lives in a context variable, so
  every AI client built inside it - including in asyncio tasks and
  ``asyncio.to_thread`` workers, which copy the context - reports to it.
* ``build_llm`` attaches ``UsageCallbackHandler`` to every AI client. The
  handler records each call: tokens in/out, time taken, success or failure.
* The agents add what only they know: retries, fallbacks and guardrail
  flags (``note_usage``).
* At the end of the step the supervisor logs one summary line and saves the
  totals with the stage (``discovery_run_stages.ai_usage``).

Nothing here changes what the AI is asked or what is saved as a result.
Outside a ``track_stage()`` scope every function is a no-op.
"""

from __future__ import annotations

import threading
import time
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any, Iterator
from uuid import UUID

from langchain_core.callbacks import BaseCallbackHandler

# gpt-4o list prices in USD per 1 million tokens; override in settings.
DEFAULT_PRICES = {
    "input": 2.50,
    "cached_input": 1.25,
    "output": 10.00,
}

_SETTING_FOR_PRICE = {
    "input": "ai_input_cost_per_million",
    "cached_input": "ai_cached_input_cost_per_million",
    "output": "ai_output_cost_per_million",
}


def prices_from(settings: Any) -> dict[str, float]:
    """Prices per 1M tokens from settings, falling back to the defaults for anything invalid."""
    prices: dict[str, float] = {}
    for key, default in DEFAULT_PRICES.items():
        raw = getattr(settings, _SETTING_FOR_PRICE[key], None)
        try:
            value = float(raw)
        except (TypeError, ValueError):
            value = default
        prices[key] = value if value >= 0 else default
    return prices


@dataclass
class AIUsageTracker:
    """Running totals for one AI step of one run. Safe to update from several threads."""

    prices: dict[str, float] = field(default_factory=lambda: dict(DEFAULT_PRICES))
    ai_calls: int = 0
    failed_calls: int = 0
    input_tokens: int = 0
    cached_input_tokens: int = 0
    output_tokens: int = 0
    ai_call_seconds: float = 0.0
    retries: int = 0
    fallbacks: int = 0
    guard_flagged_requests: int = 0
    models: set[str] = field(default_factory=set)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False, compare=False)

    def record_call(
        self,
        *,
        seconds: float,
        ok: bool,
        input_tokens: int = 0,
        output_tokens: int = 0,
        cached_input_tokens: int = 0,
        model: str | None = None,
    ) -> None:
        with self._lock:
            self.ai_calls += 1
            if not ok:
                self.failed_calls += 1
            self.input_tokens += max(0, int(input_tokens or 0))
            self.output_tokens += max(0, int(output_tokens or 0))
            self.cached_input_tokens += max(0, int(cached_input_tokens or 0))
            self.ai_call_seconds += max(0.0, float(seconds or 0.0))
            if model:
                self.models.add(str(model))

    def note(self, *, retries: int = 0, fallbacks: int = 0, guard_flagged_requests: int = 0) -> None:
        with self._lock:
            self.retries += max(0, int(retries))
            self.fallbacks += max(0, int(fallbacks))
            self.guard_flagged_requests += max(0, int(guard_flagged_requests))

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens

    @property
    def estimated_cost_usd(self) -> float:
        cached = min(self.cached_input_tokens, self.input_tokens)
        cost = (
            (self.input_tokens - cached) * self.prices["input"]
            + cached * self.prices["cached_input"]
            + self.output_tokens * self.prices["output"]
        ) / 1_000_000
        return round(cost, 6)

    def to_dict(self) -> dict[str, Any]:
        with self._lock:
            return {
                "ai_calls": self.ai_calls,
                "failed_calls": self.failed_calls,
                "retries": self.retries,
                "fallbacks": self.fallbacks,
                "guard_flagged_requests": self.guard_flagged_requests,
                "input_tokens": self.input_tokens,
                "cached_input_tokens": self.cached_input_tokens,
                "output_tokens": self.output_tokens,
                "total_tokens": self.total_tokens,
                "estimated_cost_usd": self.estimated_cost_usd,
                "ai_call_seconds": round(self.ai_call_seconds, 3),
                "models": sorted(self.models),
                "prices_per_million_usd": dict(self.prices),
            }

    def summary_line(self, stage_name: str, run_id: Any) -> str:
        data = self.to_dict()
        failed = f", {data['failed_calls']} failed" if data["failed_calls"] else ""
        extra = []
        if data["fallbacks"]:
            extra.append(f"{data['fallbacks']} fallback(s)")
        if data["guard_flagged_requests"]:
            extra.append(f"{data['guard_flagged_requests']} guardrail flag(s)")
        tail = f"; {', '.join(extra)}" if extra else ""
        return (
            f"AI usage for {stage_name} in run {run_id}: {data['ai_calls']} AI call(s) "
            f"({data['retries']} retr{'y' if data['retries'] == 1 else 'ies'}{failed}), "
            f"{data['total_tokens']:,} tokens ({data['input_tokens']:,} in / {data['output_tokens']:,} out), "
            f"~${data['estimated_cost_usd']:.4f}, {data['ai_call_seconds']:.1f}s of AI calls{tail}"
        )


_current: ContextVar[AIUsageTracker | None] = ContextVar("dbdiscovery_ai_usage", default=None)


def current_tracker() -> AIUsageTracker | None:
    return _current.get()


@contextmanager
def track_stage(settings: Any = None) -> Iterator[AIUsageTracker]:
    """Collect AI usage for everything that runs inside this block."""
    tracker = AIUsageTracker(prices=prices_from(settings))
    token = _current.set(tracker)
    try:
        yield tracker
    finally:
        _current.reset(token)


def note_usage(**counts: int) -> None:
    """Add retries/fallbacks/guardrail flags to the current step, if one is being tracked."""
    tracker = current_tracker()
    if tracker is not None:
        tracker.note(**counts)


def _usage_from_result(response: Any) -> tuple[int, int, int, str | None]:
    """(input, output, cached input, model) from an LLMResult, whichever format the provider used."""
    llm_output = getattr(response, "llm_output", None) or {}
    model = llm_output.get("model_name") or llm_output.get("model")

    for generations in getattr(response, "generations", None) or []:
        for generation in generations:
            message = getattr(generation, "message", None)
            usage = getattr(message, "usage_metadata", None)
            if usage:
                details = usage.get("input_token_details") or {}
                meta = getattr(message, "response_metadata", None) or {}
                return (
                    usage.get("input_tokens", 0),
                    usage.get("output_tokens", 0),
                    details.get("cache_read", 0) or 0,
                    model or meta.get("model_name"),
                )

    token_usage = llm_output.get("token_usage") or {}
    cached = (token_usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0) or 0
    return (
        token_usage.get("prompt_tokens", 0),
        token_usage.get("completion_tokens", 0),
        cached,
        model,
    )


class UsageCallbackHandler(BaseCallbackHandler):
    """Records every AI call made by the client it is attached to into one tracker."""

    raise_error = False  # observability must never break a scan

    def __init__(self, tracker: AIUsageTracker):
        self.tracker = tracker
        self._started: dict[UUID, float] = {}
        self._lock = threading.Lock()

    def _start(self, run_id: UUID) -> None:
        with self._lock:
            self._started[run_id] = time.perf_counter()

    def _elapsed(self, run_id: UUID) -> float:
        with self._lock:
            started = self._started.pop(run_id, None)
        return time.perf_counter() - started if started is not None else 0.0

    def on_chat_model_start(self, serialized, messages, *, run_id: UUID, **kwargs: Any) -> None:
        self._start(run_id)

    def on_llm_start(self, serialized, prompts, *, run_id: UUID, **kwargs: Any) -> None:
        self._start(run_id)

    def on_llm_end(self, response, *, run_id: UUID, **kwargs: Any) -> None:
        input_tokens, output_tokens, cached, model = _usage_from_result(response)
        self.tracker.record_call(
            seconds=self._elapsed(run_id),
            ok=True,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cached_input_tokens=cached,
            model=model,
        )

    def on_llm_error(self, error: BaseException, *, run_id: UUID, **kwargs: Any) -> None:
        self.tracker.record_call(seconds=self._elapsed(run_id), ok=False)


def usage_callbacks() -> list[BaseCallbackHandler]:
    """Callbacks to attach to a new AI client: one handler if a step is being tracked, else none."""
    tracker = current_tracker()
    return [UsageCallbackHandler(tracker)] if tracker is not None else []
