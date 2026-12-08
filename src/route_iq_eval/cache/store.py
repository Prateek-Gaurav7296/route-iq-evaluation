from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from route_iq_eval.contracts.models import ProviderResult, ProviderUsage


class ResponseCache:
    def __init__(self, root: Path, enabled: bool = True) -> None:
        self.root = root
        self.enabled = enabled
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        return self.root / f"{key}.json"

    @staticmethod
    def make_key(
        *,
        provider: str,
        model_id: str,
        messages: list[dict[str, str]],
        temperature: float,
        max_tokens: int,
    ) -> str:
        payload = {
            "provider": provider,
            "model_id": model_id,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        blob = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        return hashlib.sha256(blob).hexdigest()

    def get(self, key: str) -> ProviderResult | None:
        if not self.enabled:
            return None
        path = self._path(key)
        if not path.exists():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        usage = ProviderUsage.model_validate(data.get("usage") or {})
        return ProviderResult(
            output=data.get("output"),
            usage=usage,
            latency_ms=float(data["original_latency_ms"]),
            provider_cost_usd=data.get("provider_cost_usd"),
            raw=data.get("raw") or {},
            cached=True,
            original_latency_ms=float(data["original_latency_ms"]),
        )

    def put(self, key: str, result: ProviderResult) -> None:
        if not self.enabled or result.error is not None or result.cached:
            return
        payload: dict[str, Any] = {
            "output": result.output,
            "usage": result.usage.model_dump(),
            "original_latency_ms": result.latency_ms,
            "provider_cost_usd": result.provider_cost_usd,
            "raw": result.raw,
        }
        self._path(key).write_text(json.dumps(payload), encoding="utf-8")
