from __future__ import annotations

import hashlib
import json
from pathlib import Path

from route_iq_eval.catalog.loader import load_yaml
from route_iq_eval.contracts.models import DatasetManifest


def load_dataset(path: Path) -> DatasetManifest:
    data = load_yaml(path)
    return DatasetManifest.model_validate(data)


def dataset_fingerprint(manifest: DatasetManifest) -> str:
    payload = manifest.model_dump(mode="json")
    blob = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    digest = hashlib.sha256(blob).hexdigest()[:16]
    return f"{manifest.id}@{manifest.version}:{digest}"
