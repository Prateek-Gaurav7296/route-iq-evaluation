from __future__ import annotations

from typing import Protocol

from route_iq_eval.contracts.models import ProviderResult


class CompletionProvider(Protocol):
    name: str

    def complete(
        self,
        *,
        model_id: str,
        messages: list[dict[str, str]],
        temperature: float,
        max_tokens: int,
        timeout_s: float,
    ) -> ProviderResult: ...
