# -*- coding: utf-8 -*-
"""Numerical rule verifier strictly aligned to lean_proto/axioms_spec.json.

First implemented rule:
  - B75 (AbstractMap.B75_FalsePositivesDominate): true-positive vs false-positive count check.
Rules:
  - Reuses cached calculation ONLY when (rule_id, rule_version, normalized_inputs) match.
  - Always preserves the current request's input_source and never mutates provenance.
  - Attaches lean_witness ONLY when a real local `lean` binary compiles the theorem with exit code 0.
"""
from __future__ import annotations

from fractions import Fraction
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from typing import Any

from .store import RelateMemoryStore

B75_RULE_VERSION = "b75-v1.0"


def _run_real_lean_b75(tp: int, fp: int, holds: bool) -> tuple[bool, str | None]:
    """Run real local Lean 4 compiler on a self-contained B75 theorem; returns (verified, witness)."""
    lean_bin = shutil.which("lean")
    if not lean_bin:
        return False, None

    if holds:
        code = (
            "def B75_FalsePositivesDominate (tp fp : Nat) : Prop := fp > tp\n"
            f"theorem b75_instance_holds : B75_FalsePositivesDominate {tp} {fp} := by\n"
            "  unfold B75_FalsePositivesDominate\n"
            "  omega\n"
        )
    else:
        code = (
            "def B75_FalsePositivesDominate (tp fp : Nat) : Prop := fp > tp\n"
            f"theorem b75_instance_refuted : ¬ B75_FalsePositivesDominate {tp} {fp} := by\n"
            "  unfold B75_FalsePositivesDominate\n"
            "  omega\n"
        )

    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile("w", suffix=".lean", encoding="utf-8", delete=False) as tf:
            tf.write(code)
            tmp_path = tf.name
        proc = subprocess.run([lean_bin, tmp_path], capture_output=True, timeout=30)
        if proc.returncode == 0:
            return True, code.strip()
        return False, None
    except Exception:
        return False, None
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


def _normalize_b75_inputs(slots: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str], str | None]:
    """Accept either direct integer counts (tp, fp) or screening rates (total, actual_pos, sensitivity, fpr)."""
    if slots.get("tp") is not None and slots.get("fp") is not None:
        try:
            tp = int(slots["tp"])
            fp = int(slots["fp"])
        except Exception:
            return None, [], "tp and fp must be non-negative integers."
        if tp < 0 or fp < 0:
            return None, [], "tp and fp must be >= 0."
        return {"mode": "direct_counts", "tp": tp, "fp": fp}, [], None

    req = ("total", "actual_pos", "sensitivity", "fpr")
    missing = [k for k in req if slots.get(k) is None]
    if missing:
        return None, missing, None

    try:
        total = int(slots["total"])
        actual_pos = int(slots["actual_pos"])
        sens = Fraction(str(slots["sensitivity"]))
        fpr = Fraction(str(slots["fpr"]))
    except Exception as e:
        return None, [], f"Invalid numeric parameter: {e}"

    if total <= 0 or actual_pos < 0 or actual_pos > total:
        return None, [], f"Invalid counts: require 0 <= actual_pos ({actual_pos}) <= total ({total}) and total > 0."
    if not (0 <= sens <= 1) or not (0 <= fpr <= 1):
        return None, [], "sensitivity and fpr must be within [0, 1]."

    normal = total - actual_pos
    tp_exact = Fraction(actual_pos) * sens
    fp_exact = Fraction(normal) * fpr
    # Use integer counts scaled cleanly if fractional (exact comparison preserves fp > tp identically)
    scale = tp_exact.denominator * fp_exact.denominator
    tp_int = int(tp_exact * scale)
    fp_int = int(fp_exact * scale)
    return {
        "mode": "screening_rates",
        "total": total,
        "actual_pos": actual_pos,
        "normal": normal,
        "sensitivity": str(sens),
        "fpr": str(fpr),
        "tp_display": float(tp_exact),
        "fp_display": float(fp_exact),
        "tp_scaled": tp_int,
        "fp_scaled": fp_int,
        "scale": scale,
    }, [], None


def verify_b75(
    slots: dict[str, Any] | None,
    input_source: str = "request://inline",
    store: RelateMemoryStore | None = None,
    run_lean: bool = False,
) -> dict[str, Any]:
    """Verify B75 (Base-Rate Fallacy / False-Positive Dominance) with versioned caching & optional real Lean 4 check."""
    s = slots or {}
    norm, missing, err = _normalize_b75_inputs(s)

    if err:
        return {
            "rule_id": "B75",
            "rule_version": B75_RULE_VERSION,
            "status": "INVALID_INPUT",
            "reason": err,
            "input_source": input_source,
            "cache_hit": False,
            "lean_verified": False,
            "lean_witness": None,
        }

    if missing or norm is None:
        return {
            "rule_id": "B75",
            "rule_version": B75_RULE_VERSION,
            "status": "CONDITIONAL",
            "reason": f"Missing required B75 parameters: {missing} (or supply direct integer tp and fp).",
            "missing_slots": missing,
            "input_source": input_source,
            "cache_hit": False,
            "lean_verified": False,
            "lean_witness": None,
        }

    cache_key = hashlib.sha256(
        json.dumps({"rule_id": "B75", "rule_version": B75_RULE_VERSION, "inputs": norm}, sort_keys=True).encode("utf-8")
    ).hexdigest()[:24]

    audit_key = f"{cache_key}:lean"
    if store is not None:
        cached = store.get_cached_verification(audit_key if run_lean else cache_key)
        if run_lean and cached is None:
            cached = store.get_cached_verification(cache_key)
        if cached is not None and (not run_lean or cached["result"]["lean_verified"]):
            res = dict(cached["result"])
            # Always preserve the CURRENT request's input_source provenance!
            res["input_source"] = input_source
            res["cache_hit"] = True
            return res

    if norm["mode"] == "direct_counts":
        tp_cmp, fp_cmp = norm["tp"], norm["fp"]
        tp_val, fp_val = norm["tp"], norm["fp"]
    else:
        tp_cmp, fp_cmp = norm["tp_scaled"], norm["fp_scaled"]
        tp_val, fp_val = norm["tp_display"], norm["fp_display"]

    holds = fp_cmp > tp_cmp
    status = "HOLDS" if holds else "REFUTED"
    ppv = round(tp_val / (tp_val + fp_val), 4) if (tp_val + fp_val) > 0 else None

    lean_verified, lean_witness = (False, None)
    if run_lean:
        lean_verified, lean_witness = _run_real_lean_b75(tp_cmp, fp_cmp, holds)

    result = {
        "rule_id": "B75",
        "rule_version": B75_RULE_VERSION,
        "status": status,
        "reason": (
            f"False positives ({fp_val:g}) exceed true positives ({tp_val:g}); positive predictive value is only {ppv}."
            if holds
            else f"True positives ({tp_val:g}) >= false positives ({fp_val:g}); false positives do not dominate (PPV={ppv})."
        ),
        "counts": {"tp": tp_val, "fp": fp_val, "ppv": ppv},
        "normalized_inputs": norm,
        "input_source": input_source,
        "cache_hit": False,
        "lean_def": "AbstractMap.B75_FalsePositivesDominate",
        "lean_verified": lean_verified,
        "lean_witness": lean_witness if lean_verified else None,
    }

    if store is not None:
        store.put_cached_verification(
            cache_key=audit_key if lean_verified else cache_key,
            rule_id="B75",
            rule_version=B75_RULE_VERSION,
            normalized_inputs=norm,
            status=status,
            result=result,
            lean_verified=lean_verified,
            lean_witness=lean_witness,
        )

    return result
