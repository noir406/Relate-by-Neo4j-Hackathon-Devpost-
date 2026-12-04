"""Compatibility exports for the original public seed package."""
from __future__ import annotations

import json
from pathlib import Path

from .packs import load_pack


PUBLIC_SEED = load_pack()


def export_public_seed_json(path: str) -> str:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(PUBLIC_SEED, ensure_ascii=False, indent=2), encoding="utf-8")
    return path
