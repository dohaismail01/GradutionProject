"""Which model the backend uses, and logging of every LLM call to the llm_calls table.

- FAKE_LLM=1     -> Farah's offline fake model (tests/fakes.py): free, no API key needed.
- otherwise      -> Farah's `build_model()` (MODEL_ID + FALLBACK_MODEL_ID from .env, via OpenRouter).
Every model (primary and fallback separately) is wrapped in `LoggingModel`, so we know which one answered.
"""
from __future__ import annotations

import logging
import time
from typing import Any

from pydantic_ai.models import Model
from pydantic_ai.models.fallback import FallbackModel
from pydantic_ai.models.wrapper import WrapperModel
from sqlalchemy.orm import sessionmaker

from ..llm import LLM, build_model
from .db import LLMCall
from .store import current_session_id, current_user_id

log = logging.getLogger("clinical_trainer.llm_calls")


def call_type(messages: list[Any]) -> str:
    """Which of Farah's three agents sent the request (read from its instructions)."""
    text = " ".join(str(getattr(m, "instructions", "") or "") for m in messages).lower()
    if "placement test" in text:
        return "placement"
    if "narrator" in text:
        return "narrate"
    if "grade a medical student" in text:
        return "justification"
    if "extract a medical knowledge graph" in text:
        return "graph"
    return "other"


def _cost(resp: Any) -> float | None:
    details = getattr(resp, "provider_details", None) or {}
    for key in ("cost", "total_cost"):
        if isinstance(details.get(key), (int, float)):
            return float(details[key])
    try:  # pydantic-ai's own price table (genai-prices), when the model is known there
        price = resp.cost()
        return float(price.total_price)
    except Exception:
        return None


class LoggingModel(WrapperModel):
    """Passes every request to the wrapped model and writes one llm_calls row."""

    def __init__(self, wrapped: Model, session_factory: sessionmaker | None):
        super().__init__(wrapped)
        self._sf = session_factory

    async def request(self, messages, model_settings, model_request_parameters):
        t0 = time.perf_counter()
        kind = call_type(messages)
        try:
            resp = await super().request(messages, model_settings, model_request_parameters)
        except Exception as e:
            self._log(kind, t0, False, f"{type(e).__name__}: {e}"[:2000], None)
            raise
        self._log(kind, t0, True, None, resp)
        return resp

    def _log(self, kind: str, t0: float, ok: bool, error: str | None, resp: Any) -> None:
        latency = int((time.perf_counter() - t0) * 1000)
        usage = getattr(resp, "usage", None)
        row = LLMCall(
            model=self.model_name, call_type=kind, latency_ms=latency, success=ok, error=error,
            input_tokens=getattr(usage, "input_tokens", None), output_tokens=getattr(usage, "output_tokens", None),
            cost_usd=_cost(resp) if resp is not None else None,
            user_id=current_user_id(), session_id=current_session_id(),
        )
        log.info("llm call %s model=%s %sms ok=%s", kind, self.model_name, latency, ok)
        if self._sf is None:
            return
        try:
            with self._sf() as db, db.begin():
                db.add(row)
        except Exception as e:  # never break a session because logging failed
            log.warning("could not log LLM call: %s", e)


def build_backend_llm(session_factory: sessionmaker | None, fake: bool) -> LLM:
    if fake:
        from tests.fakes import make_fake

        model: Any = make_fake()
    else:
        model = build_model()
    if model is None:  # no OPENROUTER_API_KEY: the case still runs on authored text, placement returns 503
        llm = LLM(None)
        llm.model = None
        return llm
    if isinstance(model, FallbackModel):
        model = FallbackModel(*[LoggingModel(m, session_factory) for m in model.models])
    else:
        model = LoggingModel(model, session_factory)
    return LLM(model)
