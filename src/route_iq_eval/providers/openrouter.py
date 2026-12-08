from __future__ import annotations

import os
import time
from typing import Any

import httpx

from route_iq_eval.contracts.models import ProviderError, ProviderResult, ProviderUsage


class OpenRouterProvider:
    name = "openrouter"

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        http_referer: str | None = None,
        app_title: str | None = None,
    ) -> None:
        self.api_key = api_key or os.environ.get("OPENROUTER_API_KEY", "")
        self.base_url = (base_url or os.environ.get("OPENROUTER_BASE_URL") or "https://openrouter.ai/api/v1").rstrip(
            "/"
        )
        self.http_referer = http_referer or os.environ.get("ROUTE_IQ_HTTP_REFERER")
        self.app_title = app_title or os.environ.get("ROUTE_IQ_APP_TITLE") or "Route-iQ Evaluation"

    def complete(
        self,
        *,
        model_id: str,
        messages: list[dict[str, str]],
        temperature: float,
        max_tokens: int,
        timeout_s: float,
    ) -> ProviderResult:
        if not self.api_key:
            return ProviderResult(
                latency_ms=0.0,
                error=ProviderError(message="OPENROUTER_API_KEY is not set", retryable=False),
            )
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        if self.http_referer:
            headers["HTTP-Referer"] = self.http_referer
        if self.app_title:
            headers["X-Title"] = self.app_title
        body = {
            "model": model_id,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        started = time.perf_counter()
        try:
            with httpx.Client(timeout=timeout_s) as client:
                response = client.post(f"{self.base_url}/chat/completions", headers=headers, json=body)
        except httpx.TimeoutException as exc:
            return ProviderResult(
                latency_ms=(time.perf_counter() - started) * 1000,
                error=ProviderError(message=f"timeout: {exc}", retryable=True),
            )
        except httpx.HTTPError as exc:
            return ProviderResult(
                latency_ms=(time.perf_counter() - started) * 1000,
                error=ProviderError(message=str(exc), retryable=True),
            )
        latency_ms = (time.perf_counter() - started) * 1000
        if response.status_code >= 400:
            retryable = response.status_code in {408, 409, 429} or response.status_code >= 500
            return ProviderResult(
                latency_ms=latency_ms,
                raw={"status_code": response.status_code, "body": _safe_json(response)},
                error=ProviderError(
                    message=f"http {response.status_code}: {response.text[:500]}",
                    status_code=response.status_code,
                    retryable=retryable,
                ),
            )
        payload = _safe_json(response)
        output = _extract_output(payload)
        usage_raw = payload.get("usage") if isinstance(payload, dict) else None
        usage = _parse_usage(usage_raw if isinstance(usage_raw, dict) else {})
        provider_cost = None
        if isinstance(usage_raw, dict) and usage_raw.get("cost") is not None:
            try:
                provider_cost = float(usage_raw["cost"])
            except (TypeError, ValueError):
                provider_cost = None
        return ProviderResult(
            output=output,
            usage=usage,
            latency_ms=latency_ms,
            provider_cost_usd=provider_cost,
            raw=payload if isinstance(payload, dict) else {"raw": payload},
        )


def _safe_json(response: httpx.Response) -> Any:
    try:
        return response.json()
    except ValueError:
        return {"text": response.text}


def _extract_output(payload: Any) -> str | None:
    if not isinstance(payload, dict):
        return None
    choices = payload.get("choices") or []
    if not choices:
        return None
    message = choices[0].get("message") or {}
    content = message.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        texts = [part.get("text", "") for part in content if isinstance(part, dict) and part.get("type") == "text"]
        return "\n".join(texts) if texts else None
    return None


def _parse_usage(usage: dict[str, Any]) -> ProviderUsage:
    prompt_details = usage.get("prompt_tokens_details") or {}
    completion_details = usage.get("completion_tokens_details") or {}
    cached = prompt_details.get("cached_tokens")
    reasoning = completion_details.get("reasoning_tokens")
    return ProviderUsage(
        prompt_tokens=_as_int(usage.get("prompt_tokens")),
        completion_tokens=_as_int(usage.get("completion_tokens")),
        cached_tokens=_as_int(cached),
        reasoning_tokens=_as_int(reasoning),
        total_tokens=_as_int(usage.get("total_tokens")),
    )


def _as_int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
