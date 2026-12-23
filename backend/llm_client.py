"""
Metered OpenAI client factory for BillOS.

Every agent and the chat engine build their LLM client through ``make_client()``
so token usage is tracked consistently by ``run_metrics`` across the platform.
"""
from __future__ import annotations

from typing import Optional

import run_metrics


def _record_usage(requested_model: str, actual_model: str, usage) -> None:
    """Record token usage for one LLM call without ever breaking the caller."""
    try:
        if usage is None:
            it = ot = tt = 0
        else:
            def _g(obj, key):
                if isinstance(obj, dict):
                    return obj.get(key)
                return getattr(obj, key, None)

            it = _g(usage, "prompt_tokens")
            if it is None:
                it = _g(usage, "input_tokens")
            ot = _g(usage, "completion_tokens")
            if ot is None:
                ot = _g(usage, "output_tokens")
            tt = _g(usage, "total_tokens")
        run_metrics.record_call(requested_model, it, ot, tt, actual_model=actual_model)
    except Exception:
        pass


def _extract_actual_model(resp) -> str:
    val = getattr(resp, "model", None)
    if isinstance(val, str) and val.strip():
        return val.strip()
    return ""


class _MeteredCompletions:
    def __init__(self, inner):
        self._inner = inner

    def create(self, *args, **kwargs):
        resp = self._inner.create(*args, **kwargs)
        requested = kwargs.get("model") or ""
        actual = _extract_actual_model(resp)
        _record_usage(requested, actual, getattr(resp, "usage", None))
        return resp

    def __getattr__(self, name):
        return getattr(self._inner, name)


class _MeteredChat:
    def __init__(self, inner):
        self._inner = inner
        self.completions = _MeteredCompletions(inner.completions)

    def __getattr__(self, name):
        return getattr(self._inner, name)


class _MeteredResponses:
    def __init__(self, inner):
        self._inner = inner

    def create(self, *args, **kwargs):
        resp = self._inner.create(*args, **kwargs)
        requested = kwargs.get("model") or ""
        actual = _extract_actual_model(resp)
        _record_usage(requested, actual, getattr(resp, "usage", None))
        return resp

    def __getattr__(self, name):
        return getattr(self._inner, name)


class _MeteredClient:
    """Transparent proxy over ``openai.OpenAI`` that meters every call."""

    def __init__(self, inner):
        self._inner = inner
        self.chat = _MeteredChat(inner.chat)
        self.responses = (
            _MeteredResponses(inner.responses)
            if getattr(inner, "responses", None) is not None
            else None
        )

    def __getattr__(self, name):
        return getattr(self._inner, name)


def make_client(api_key: Optional[str] = None, base_url: Optional[str] = None, **kwargs):
    """Return a metered ``openai.OpenAI`` client (works with OpenAI or Groq)."""
    from openai import OpenAI

    if base_url:
        kwargs["base_url"] = base_url
    client = OpenAI(api_key=api_key, **kwargs)
    return _MeteredClient(client)
