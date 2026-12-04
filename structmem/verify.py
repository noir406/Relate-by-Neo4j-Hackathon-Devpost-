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
from math import lcm, prod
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
    *,
    rule_id: str = "B75",
    rule_version: str = B75_RULE_VERSION,
) -> dict[str, Any]:
    """Verify B75 (Base-Rate Fallacy / False-Positive Dominance) with versioned caching & optional real Lean 4 check."""
    s = slots or {}
    norm, missing, err = _normalize_b75_inputs(s)

    if err:
        return {
            "rule_id": rule_id,
            "rule_version": rule_version,
            "status": "INVALID_INPUT",
            "reason": err,
            "input_source": input_source,
            "cache_hit": False,
            "lean_verified": False,
            "lean_witness": None,
        }

    if missing or norm is None:
        return {
            "rule_id": rule_id,
            "rule_version": rule_version,
            "status": "CONDITIONAL",
            "reason": f"Missing required B75 parameters: {missing} (or supply direct integer tp and fp).",
            "missing_slots": missing,
            "input_source": input_source,
            "cache_hit": False,
            "lean_verified": False,
            "lean_witness": None,
        }

    cache_key = hashlib.sha256(
        json.dumps({"rule_id": rule_id, "rule_version": rule_version, "inputs": norm}, sort_keys=True).encode("utf-8")
    ).hexdigest()[:24]

    audit_key = f"{cache_key}:lean"
    lean_unavailable_key = f"{cache_key}:lean-unavailable"
    lean_available = bool(shutil.which("lean"))
    if store is not None:
        accept = False
        if run_lean:
            cached = store.get_cached_verification(audit_key)
            if cached is None and not lean_available:
                # Without a local Lean toolchain a Lean request can only ever
                # produce a non-verified result; reuse that prior attempt.
                cached = store.get_cached_verification(lean_unavailable_key)
            accept = cached is not None and (
                not lean_available or cached["result"]["lean_verified"]
            )
        else:
            cached = store.get_cached_verification(cache_key)
            accept = cached is not None
        if accept:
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
        "rule_id": rule_id,
        "rule_version": rule_version,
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
        if lean_verified:
            store_key = audit_key
        elif run_lean and not lean_available:
            store_key = lean_unavailable_key
        else:
            store_key = cache_key
        store.put_cached_verification(
            cache_key=store_key,
            rule_id=rule_id,
            rule_version=rule_version,
            normalized_inputs=norm,
            status=status,
            result=result,
            lean_verified=lean_verified,
            lean_witness=lean_witness,
        )

    return result


def _verify_simpson(rule: dict[str, Any], slots: dict[str, Any] | None, input_source: str) -> dict[str, Any]:
    """Check stratified direction and its pooled rate exactly from integer counts."""
    result = {
        "rule_id": rule["id"],
        "rule_version": rule["rule_version"],
        "input_source": input_source,
        "cache_hit": False,
        "lean_verified": False,
        "lean_witness": None,
    }
    strata = (slots or {}).get("strata")
    if strata is None:
        return dict(result, status="CONDITIONAL", missing_slots=["strata"], reason="Supply success counts and totals for both arms in each stratum.")
    if not isinstance(strata, list) or len(strata) < 2:
        return dict(result, status="INVALID_INPUT", reason="Supply at least two strata.")
    fields = ("a_success", "a_total", "b_success", "b_total")
    pairs = []
    counts = [0, 0, 0, 0]
    for index, row in enumerate(strata):
        if not isinstance(row, dict) or any(type(row.get(key)) is not int for key in fields):
            return dict(result, status="INVALID_INPUT", reason=f"Stratum {index + 1} needs integer success counts and totals for A and B.")
        a, a_total, b, b_total = (row[key] for key in fields)
        if not (a_total > 0 and b_total > 0 and 0 <= a <= a_total and 0 <= b <= b_total):
            return dict(result, status="INVALID_INPUT", reason=f"Stratum {index + 1} has an invalid count or denominator.")
        pairs.append((Fraction(a, a_total), Fraction(b, b_total)))
        counts = [left + right for left, right in zip(counts, (a, a_total, b, b_total))]
    a, a_total, b, b_total = counts
    a_pooled, b_pooled = Fraction(a, a_total), Fraction(b, b_total)
    reversal = (all(x > y for x, y in pairs) and a_pooled < b_pooled) or (
        all(x < y for x, y in pairs) and a_pooled > b_pooled
    )
    return dict(
        result,
        status="HOLDS" if reversal else "REFUTED",
        reason="The pooled comparison reverses the strict within-stratum direction."
        if reversal else "The supplied counts do not show a strict pooled reversal.",
        stratum_rates=[{"a": str(x), "b": str(y)} for x, y in pairs],
        pooled_rates={"a": str(a_pooled), "b": str(b_pooled)},
    )


def verify_rule(
    store: RelateMemoryStore,
    rule_id: str,
    slots: dict[str, Any] | None,
    input_source: str,
    run_lean: bool = False,
) -> dict[str, Any]:
    rule = next((row for row in store.list_axioms() if row["id"] == rule_id), None)
    if rule and rule["implemented"]:
        if rule["verifier_kind"] == "quantitative_screening":
            return verify_b75(slots, input_source, store, run_lean, rule_id=rule_id, rule_version=rule["rule_version"])
        if rule["verifier_kind"] == "quantitative_simpson":
            return _verify_simpson(rule, slots, input_source)
        if rule["verifier_kind"] == "quantitative_gamble":
            return _verify_discrete_gamble(rule, slots, input_source)
    return {
        "rule_id": rule_id,
        "rule_version": rule["rule_version"] if rule else None,
        "status": "NOT_IMPLEMENTED",
        "reason": "This package does not enable an implemented verifier for the requested rule.",
        "input_source": input_source,
        "lean_verified": False,
        "lean_witness": None,
    }


def _verify_discrete_gamble(rule: dict[str, Any], slots: dict[str, Any] | None, input_source: str) -> dict[str, Any]:
    """Compare the exact population mean and a representative multiplicative path."""
    result = {
        "rule_id": rule["id"],
        "rule_version": rule["rule_version"],
        "input_source": input_source,
        "cache_hit": False,
        "lean_verified": False,
        "lean_witness": None,
    }
    outcomes = (slots or {}).get("outcomes")
    if outcomes is None:
        return dict(result, status="CONDITIONAL", missing_slots=["outcomes"], reason="Supply each possible outcome's probability and multiplier.")
    if not isinstance(outcomes, list) or not outcomes:
        return dict(result, status="INVALID_INPUT", reason="Supply a finite list of outcomes.")
    try:
        pairs = [(Fraction(str(item["prob"])), Fraction(str(item["mult"]))) for item in outcomes]
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return dict(result, status="INVALID_INPUT", reason="Each outcome needs rational prob and mult values.")
    if any(prob < 0 or mult < 0 for prob, mult in pairs) or sum(prob for prob, _ in pairs) != 1:
        return dict(result, status="INVALID_INPUT", reason="Probabilities must sum exactly to 1 and all values must be nonnegative.")
    mean = sum(prob * mult for prob, mult in pairs)
    result["exact_mean_multiplier"] = str(mean)
    if mean <= 1:
        return dict(result, status="REFUTED", reason="The single-period population mean does not exceed 1.")
    active = [(prob, mult) for prob, mult in pairs if prob]
    if any(mult == 0 for _, mult in active):
        return dict(result, status="HOLDS", reason="The population mean exceeds 1 and a positive-probability outcome absorbs the path at zero.")
    cycle = lcm(*(prob.denominator for prob, _ in active))
    powers = [(int(prob * cycle), mult) for prob, mult in active]
    # Estimate the numerator/denominator size before constructing exact large powers.
    bits = sum(power * (mult.numerator.bit_length() + mult.denominator.bit_length()) for power, mult in powers)
    if bits > 2_000_000:
        return dict(result, status="CONDITIONAL", reason="The exact representative cycle exceeds the verifier's computation budget.")
    decay = prod(mult ** power for power, mult in powers) < 1
    return dict(
        result,
        status="HOLDS" if decay else "REFUTED",
        reason="The population mean exceeds 1 while the representative multiplicative path decays."
        if decay else "The exact representative multiplicative cycle does not decay.",
    )
