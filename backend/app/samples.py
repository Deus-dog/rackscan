"""Метаданные и генератор встроенных синтетических демо-стоек (42U, 24U, 12U)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from .schemas import SampleInfo

SAMPLES_DIR = Path(__file__).resolve().parents[1] / "samples"
META_PATH = SAMPLES_DIR / "manifest.json"


def list_samples() -> list[SampleInfo]:
    if not META_PATH.is_file():
        return []
    data = json.loads(META_PATH.read_text(encoding="utf-8"))
    return [SampleInfo(**item) for item in data]


def get_sample_path(sample_id: str) -> Optional[tuple[SampleInfo, Path]]:
    for item in list_samples():
        if item.id == sample_id:
            path = SAMPLES_DIR / item.filename
            if path.is_file():
                return item, path
    return None
