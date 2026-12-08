from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from route_iq_eval.contracts.models import EvaluationRunConfig, ModelConfig


def load_yaml(path: Path) -> Any:
    with path.open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def load_models(path: Path) -> dict[str, ModelConfig]:
    raw = load_yaml(path)
    models = [ModelConfig.model_validate(item) for item in raw["models"]]
    by_id = {m.model_id: m for m in models}
    if len(by_id) != len(models):
        raise ValueError("duplicate model_id in catalog")
    return by_id


def load_eval_config(path: Path) -> EvaluationRunConfig:
    return EvaluationRunConfig.model_validate(load_yaml(path))
