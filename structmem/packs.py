"""Load a versioned mechanism package before seeding a Relate store."""
from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any


_DATA = Path(__file__).resolve().parent.parent / "data"
_PACK_FILES = {
    "public-demo": _DATA / "public_seed.json",
    "public-seed": _DATA / "public_seed.json",
    "project-decisions": _DATA / "project_decisions.json",
    "analogy-smokescreen": _DATA / "analogy_smokescreen_dlc.json",
}

# Routing metadata for stores created before a package was recorded.
LEGACY_ROUTES = {
    "B37a": ["margin", "upfront", "parent", "subsidiary", "shell", "refund", "supplier", "factory", "liability",
             "分红", "预付", "母公司", "空壳", "退款", "代工厂", "违约", "兜底转移", "谁先收款", "承担损失"],
    "B46": ["bailout", "moral hazard", "too big to fail", "safety net", "more reckless", "expanded leverage",
            "救市", "刚性兑付", "道德风险", "加杠杆飙车", "事前冒险"],
    "B4a5": ["quiet coffee", "compliance alignment", "dog whistle", "deniable", "coded", "insiders decode",
             "喝茶", "吃鱼", "狗哨", "暗语", "默契解码", "免责空间"],
    "B4a3": ["graduating talent", "euphemism", "rebranding layoffs", "cost optimization", "输送人才", "薪酬优化", "委婉美化", "性价比"],
    "B72": ["root key", "root certificate", "revoked", "kill-switch", "signing key", "intact copies", "根证书", "根签名", "吊销", "权源", "门禁卡"],
    "B22": ["flooded", "mass-produced clones", "oversupply", "crowding out", "洗稿", "换皮量产", "铺满货架", "审美疲劳"],
    "B75": ["false positive", "base rate", "sensitivity", "fpr", "screening test", "true positive", "假阳性", "基础概率", "检出率", "误报率", "筛查"],
}


def load_pack(name_or_path: str = "public-demo") -> dict[str, Any]:
    path = _PACK_FILES.get(name_or_path) or Path(name_or_path)
    doc = json.loads(path.read_text(encoding="utf-8-sig"))
    if path == _PACK_FILES["public-demo"]:
        doc["id"] = "public-demo"
    validate_pack(doc)
    return doc


def validate_pack(doc: dict[str, Any]) -> None:
    if not all(isinstance(doc.get(k), str) and doc[k].strip() for k in ("id", "version")):
        raise ValueError("A mechanism package needs an id and version.")
    mechanisms = doc.get("mechanisms", [])
    ids = {m["id"] for m in mechanisms}
    if not ids or len(ids) != len(mechanisms):
        raise ValueError("Mechanism IDs must be present and unique within a package.")
    for mechanism in mechanisms:
        for group in mechanism.get("route_groups", []):
            if not group or not all(isinstance(term, str) and term.strip() for term in group):
                raise ValueError(f"Empty routing group on {mechanism['id']}.")
    for edge in doc.get("confusable_pairs", []):
        if edge["source_id"] not in ids or edge["target_id"] not in ids:
            raise ValueError(f"Unknown mechanism in CONFUSABLE_WITH: {edge['source_id']} -> {edge['target_id']}.")
    condition_ids = set()
    for edge in doc.get("evolves_to", []):
        if edge["from_id"] not in ids or edge["to_id"] not in ids or not edge["trigger"].strip():
            raise ValueError(f"Invalid EVOLVES_TO: {edge['from_id']} -> {edge['to_id']}.")
        condition_id = edge.get("condition_id")
        if condition_id:
            if condition_id in condition_ids:
                raise ValueError(f"Duplicate condition ID: {condition_id}.")
            condition_ids.add(condition_id)
        if "evidence_contract" in edge:
            contract = edge["evidence_contract"]
            if not condition_id or not isinstance(contract, dict) or not all(
                isinstance(contract.get(key), str) and contract[key].strip()
                for key in ("required_artifact", "confirm_if", "prune_if", "missing_proof")
            ):
                raise ValueError(f"Incomplete evidence contract for {condition_id!r}.")
            for key in ("clue_patterns", "weak_clue_patterns", "polarity_contradict_confirm", "polarity_contradict_refute"):
                patterns = contract.get(key, [])
                if not isinstance(patterns, list) or any(not isinstance(pattern, str) or not pattern.strip() for pattern in patterns):
                    raise ValueError(f"Invalid {key} for {condition_id}.")
                try:
                    for pattern in patterns:
                        re.compile(pattern)
                except re.error as error:
                    raise ValueError(f"Invalid {key} for {condition_id}: {error}") from error
            criteria = contract.get("criteria", [])
            if not isinstance(criteria, list) or any(
                not isinstance(row, dict) or not all(isinstance(row.get(key), str) and row[key].strip()
                    for key in ("id", "label", "required_artifact", "confirm_if", "prune_if"))
                for row in criteria
            ):
                raise ValueError(f"Invalid evidence criteria for {condition_id}.")
            if len({row["id"] for row in criteria}) != len(criteria):
                raise ValueError(f"Duplicate evidence criterion for {condition_id}.")
            for criterion in criteria:
                indicators = criterion.get("indicators", [])
                if not isinstance(indicators, list) or not all(isinstance(pattern, str) and pattern.strip() for pattern in indicators):
                    raise ValueError(f"Invalid indicators for {condition_id}/{criterion['id']}.")
                try:
                    for pattern in indicators:
                        re.compile(pattern)
                except re.error as error:
                    raise ValueError(f"Invalid indicators for {condition_id}/{criterion['id']}: {error}") from error
    for item in doc.get("axioms", []) + doc.get("synthetic_demo_memories", []):
        if item["mechanism_id"] not in ids:
            raise ValueError(f"Unknown mechanism on {item['id']}: {item['mechanism_id']}.")
