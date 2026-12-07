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
from math import gcd, lcm, prod
import os
import re
import shutil
import subprocess
import tempfile
from typing import Any

from .store import RelateMemoryStore

B75_RULE_VERSION = "b75-v1.0"


def _find_lean_bin() -> str:
    p = shutil.which("lean")
    if p:
        return p
    for cand in (
        os.path.join(os.environ.get("ELAN_HOME", ""), "bin", "lean.exe"),
        os.path.join(os.environ.get("ELAN_HOME", ""), "bin", "lean"),
        os.path.join(os.path.expanduser("~"), ".elan", "bin", "lean.exe"),
        os.path.join(os.path.expanduser("~"), ".elan", "bin", "lean"),
    ):
        if cand and os.path.isfile(cand):
            return cand
    return ""


def _compile_lean_code(code: str, timeout_sec: int = 30) -> tuple[bool, str | None]:
    lean_bin = _find_lean_bin()
    if not lean_bin or not code.strip():
        return False, None
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile("w", suffix=".lean", encoding="utf-8", delete=False) as tf:
            tf.write(code)
            tmp_path = tf.name
        proc = subprocess.run([lean_bin, tmp_path], capture_output=True, timeout=timeout_sec)
        if proc.returncode == 0 and "sorry" not in code:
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


def _run_real_lean_b75(tp: int, fp: int, holds: bool) -> tuple[bool, str | None]:
    """Run real local Lean 4 compiler on a self-contained B75 theorem; returns (verified, witness)."""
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
    return _compile_lean_code(code)


def _run_real_lean_b76(a1: int, na1: int, a2: int, na2: int, b1: int, nb1: int, b2: int, nb2: int, holds: bool) -> tuple[bool, str | None]:
    header = (
        "def B76_SimpsonReversal (a1 na1 a2 na2 b1 nb1 b2 nb2 : Nat) : Prop :=\n"
        "  (a1 * nb1 > b1 * na1 ∧ a2 * nb2 > b2 * na2 ∧ (a1 + a2) * (nb1 + nb2) < (b1 + b2) * (na1 + na2)) ∨\n"
        "  (b1 * na1 > a1 * nb1 ∧ b2 * na2 > a2 * nb2 ∧ (b1 + b2) * (na1 + na2) < (a1 + a2) * (nb1 + nb2))\n"
    )
    name, prop = (
        ("b76_instance_holds", f"B76_SimpsonReversal {a1} {na1} {a2} {na2} {b1} {nb1} {b2} {nb2}")
        if holds
        else ("b76_instance_refuted", f"¬ B76_SimpsonReversal {a1} {na1} {a2} {na2} {b1} {nb1} {b2} {nb2}")
    )
    code = f"{header}theorem {name} : {prop} := by\n  unfold B76_SimpsonReversal\n  decide\n"
    return _compile_lean_code(code)


def _run_real_lean_b78(pairs: list[tuple[Fraction, Fraction]], holds: bool) -> tuple[bool, str | None]:
    raw_pden = lcm(*(p.denominator for p, _ in pairs))
    p_nums = [int(p * raw_pden) for p, _ in pairs]
    gp = gcd(*p_nums, raw_pden)
    p_nums = [x // gp for x in p_nums]
    p_den = raw_pden // gp
    if p_den > 100:
        return False, None
    raw_mden = lcm(*(m.denominator for _, m in pairs))
    m_nums = [int(m * raw_mden) for _, m in pairs]
    gm = gcd(*m_nums, raw_mden)
    m_nums = [x // gm for x in m_nums]
    m_den = raw_mden // gm
    os_str = ", ".join(f"({pn}, {mn})" for pn, mn in zip(p_nums, m_nums))
    header = (
        "def discreteProbSum (os : List (Nat × Nat)) : Nat := os.foldl (fun acc x => acc + x.1) 0\n"
        "def discreteEnsSum (os : List (Nat × Nat)) : Nat := os.foldl (fun acc x => acc + x.1 * x.2) 0\n"
        "def discreteCycleProd (os : List (Nat × Nat)) : Nat := os.foldl (fun acc x => acc * (x.2 ^ x.1)) 1\n"
        "def B78_DiscreteErgodicityBreaking (os : List (Nat × Nat)) (pDen mDen : Nat) : Prop :=\n"
        "  discreteProbSum os = pDen ∧ discreteEnsSum os > pDen * mDen ∧ discreteCycleProd os < mDen ^ pDen\n"
    )
    name, prop = (
        ("b78_instance_holds", f"B78_DiscreteErgodicityBreaking [{os_str}] {p_den} {m_den}")
        if holds
        else ("b78_instance_refuted", f"¬ B78_DiscreteErgodicityBreaking [{os_str}] {p_den} {m_den}")
    )
    code = (
        f"{header}theorem {name} : {prop} := by\n"
        "  unfold B78_DiscreteErgodicityBreaking discreteProbSum discreteEnsSum discreteCycleProd\n"
        "  decide\n"
    )
    return _compile_lean_code(code)


def _parse_rate_token(num_str: str, is_pct: bool) -> str | None:
    try:
        val = Fraction(re.sub(r"[\s,]+", "", num_str))
    except (ValueError, ZeroDivisionError):
        return None
    if is_pct:
        val = val / 100
    if not (0 <= val <= 1):
        return None
    return str(val)


def extract_b75_slots_from_text(text: str) -> dict[str, Any] | None:
    """Strictly extractive deterministic parser for explicit B75 screening numbers in prose."""
    low = (text or "").lower()
    slots: dict[str, Any] = {}
    count_token = r"([+-]?\d[\d,]*)(?!\d|[.,]\d)"

    direct_count = r"([+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)(?!\w|[.,]\d)"
    direct = {}
    for field in ("tp", "fp"):
        match = re.search(rf"\b{field}\s*[:=]\s*{direct_count}", low)
        if match:
            count = Fraction(match.group(1).replace(",", ""))
            direct[field] = int(count) if count.denominator == 1 else str(count)
    if len(direct) == 2:
        return direct

    decimal = r"\d+(?:\.\d+)?"
    fraction = r"\d+\s*/\s*\d+"
    rate_labels = (
        (
            "sensitivity",
            r"sensitivity|sensitive|true[- ]?positive(?:\s+rate)?|detection\s+rate",
            r"sensitivity|true[- ]?positive\s+rate|detection\s+rate|检出率|灵敏度",
        ),
        (
            "fpr",
            r"false[- ]?positive(?:\s+rate)?|fpr|false[- ]?alarm(?:\s+rate)?",
            r"false[- ]?positive(?:\s+rate)?|fpr|false[- ]?alarm(?:\s+rate)?|误报率|假阳性率",
        ),
    )
    rate_fractions = set()
    for field, after_number, before_number in rate_labels:
        for pat in (
            rf"({decimal})\s*(%)\s*(?:{after_number})",
            rf"(?:{before_number})\s*(?:of|is|=|:|为)?\s*({fraction}|{decimal})\s*(%)?",
            rf"(?<![\w.,+-])({fraction})\s*(%)?\s*(?:{after_number})",
        ):
            for match in re.finditer(pat, low):
                number = match.group(1)
                if "/" in number:
                    rate_fractions.add(match.start(1))
                if field not in slots:
                    rate = _parse_rate_token(number, bool(match.group(2)))
                    if rate is not None:
                        slots[field] = rate

    base_rate_labels = r"base\s+rate|prevalence|incidence|基础概率|患病率"
    base_rate_prefix = re.compile(rf"(?:{base_rate_labels})\s*(?:of|is|=|:|为)?\s*$")
    ratio = r"(?<![\w.,+-])([+-]?\d[\d,]*)\s*(?:in|out of|/)\s*([+-]?\d[\d,]*)(?![\w]|[.,]\d)"
    m_ratio = next((
        match for match in re.finditer(ratio, low)
        if match.start(1) not in rate_fractions or base_rate_prefix.search(low, 0, match.start(1))
    ), None)
    if m_ratio:
        slots["actual_pos"] = int(m_ratio.group(1).replace(",", ""))
        slots["total"] = int(m_ratio.group(2).replace(",", ""))

    if "total" not in slots:
        m_tot = re.search(rf"(?:total|population|sample(?:\s+size)?|out of|总样本|总共)\s*(?:of|is|=|:|为)?\s*{count_token}", low)
        if not m_tot:
            m_tot = re.search(r"(?<![\w.,+-])([+-]?\d[\d,]*)\s*(?:people|patients|users|samples|transactions|cases|人|例)\b", low)
        if m_tot:
            slots["total"] = int(m_tot.group(1).replace(",", ""))

    if "actual_pos" not in slots:
        m_pos = re.search(rf"(?:actual[- _]?pos(?:itive)?s?|truly\s+(?:sick|positive|fraudulent)|患病|真阳性)\s*(?:of|is|=|:|为)?\s*{count_token}", low)
        if not m_pos:
            m_pos = re.search(r"(?<![\w.,+-])([+-]?\d[\d,]*)\s*(?:actual\s+positives?|positives?|truly\s+(?:sick|fraudulent)|fraudsters?)\b", low)
        if m_pos:
            slots["actual_pos"] = int(m_pos.group(1).replace(",", ""))

    if "actual_pos" not in slots:
        for pat in (
            rf"({decimal})\s*(%)\s*(?:{base_rate_labels})",
            rf"(?:{base_rate_labels})\s*(?:of|is|=|:|为)?\s*({decimal})\s*(%)?",
        ):
            m = re.search(pat, low)
            if m:
                rate_str = _parse_rate_token(m.group(1), bool(m.group(2)))
                if rate_str is not None:
                    frac = Fraction(rate_str)
                    if "total" not in slots:
                        slots["actual_pos"] = frac.numerator
                        slots["total"] = frac.denominator
                    elif (count := frac * slots["total"]).denominator == 1:
                        slots["actual_pos"] = int(count)
                    break

    return slots or None


def _integer_count(value: Any) -> int:
    count = int(value)
    if isinstance(value, bool) or (not isinstance(value, str) and count != value):
        raise ValueError("Expected an integer count.")
    return count


def _normalize_b75_inputs(slots: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str], str | None]:
    """Accept either direct integer counts (tp, fp) or screening rates (total, actual_pos, sensitivity, fpr)."""
    if slots.get("tp") is not None and slots.get("fp") is not None:
        try:
            tp = _integer_count(slots["tp"])
            fp = _integer_count(slots["fp"])
        except (TypeError, ValueError, OverflowError):
            return None, [], "tp and fp must be non-negative integers."
        if tp < 0 or fp < 0:
            return None, [], "tp and fp must be >= 0."
        return {"mode": "direct_counts", "tp": tp, "fp": fp}, [], None

    try:
        counts = {key: _integer_count(slots[key]) for key in ("total", "actual_pos") if slots.get(key) is not None}
    except (TypeError, ValueError, OverflowError):
        return None, [], "total and actual_pos must be integers."
    total, actual_pos = counts.get("total"), counts.get("actual_pos")
    if total is not None and total <= 0:
        return None, [], "total must be > 0."
    if actual_pos is not None and (actual_pos < 0 or (total is not None and actual_pos > total)):
        return None, [], "actual_pos must be non-negative and cannot exceed total."

    req = ("total", "actual_pos", "sensitivity", "fpr")
    missing = [k for k in req if slots.get(k) is None]
    if missing:
        return None, missing, None

    try:
        sens = Fraction(str(slots["sensitivity"]))
        fpr = Fraction(str(slots["fpr"]))
    except (TypeError, ValueError, ZeroDivisionError) as e:
        return None, [], f"Invalid numeric parameter: {e}"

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


def _verify_simpson(
    rule: dict[str, Any], slots: dict[str, Any] | None, input_source: str, run_lean: bool = False
) -> dict[str, Any]:
    """Check stratified direction and its pooled rate exactly from integer counts."""
    result = {
        "rule_id": rule["id"],
        "rule_version": rule["rule_version"],
        "input_source": input_source,
        "cache_hit": False,
        "lean_verified": False,
        "lean_witness": None,
    }
    s = slots or {}
    strata = s.get("strata")
    flat_keys = ("a1", "na1", "a2", "na2", "b1", "nb1", "b2", "nb2")
    if strata is None and all(k in s for k in flat_keys):
        strata = [
            {"a_success": s["a1"], "a_total": s["na1"], "b_success": s["b1"], "b_total": s["nb1"]},
            {"a_success": s["a2"], "a_total": s["na2"], "b_success": s["b2"], "b_total": s["nb2"]},
        ]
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
    lean_verified, lean_witness = (False, None)
    if run_lean and len(strata) == 2:
        r0, r1 = strata[0], strata[1]
        lean_verified, lean_witness = _run_real_lean_b76(
            r0["a_success"], r0["a_total"], r1["a_success"], r1["a_total"],
            r0["b_success"], r0["b_total"], r1["b_success"], r1["b_total"],
            reversal,
        )
    return dict(
        result,
        status="HOLDS" if reversal else "REFUTED",
        reason="The pooled comparison reverses the strict within-stratum direction."
        if reversal else "The supplied counts do not show a strict pooled reversal.",
        stratum_rates=[{"a": str(x), "b": str(y)} for x, y in pairs],
        pooled_rates={"a": str(a_pooled), "b": str(b_pooled)},
        lean_verified=lean_verified,
        lean_witness=lean_witness if lean_verified else None,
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
            return _verify_simpson(rule, slots, input_source, run_lean=run_lean)
        if rule["verifier_kind"] == "quantitative_gamble":
            return _verify_discrete_gamble(rule, slots, input_source, run_lean=run_lean)
    return {
        "rule_id": rule_id,
        "rule_version": rule["rule_version"] if rule else None,
        "status": "NOT_IMPLEMENTED",
        "reason": "This package does not enable an implemented verifier for the requested rule.",
        "input_source": input_source,
        "lean_verified": False,
        "lean_witness": None,
    }


def _verify_discrete_gamble(
    rule: dict[str, Any], slots: dict[str, Any] | None, input_source: str, run_lean: bool = False
) -> dict[str, Any]:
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
        lean_v, lean_w = _run_real_lean_b78(pairs, False) if run_lean else (False, None)
        return dict(result, status="REFUTED", reason="The single-period population mean does not exceed 1.", lean_verified=lean_v, lean_witness=lean_w)
    active = [(prob, mult) for prob, mult in pairs if prob]
    if any(mult == 0 for _, mult in active):
        lean_v, lean_w = _run_real_lean_b78(pairs, True) if run_lean else (False, None)
        return dict(result, status="HOLDS", reason="The population mean exceeds 1 and a positive-probability outcome absorbs the path at zero.", lean_verified=lean_v, lean_witness=lean_w)
    cycle = lcm(*(prob.denominator for prob, _ in active))
    powers = [(int(prob * cycle), mult) for prob, mult in active]
    bits = sum(power * (mult.numerator.bit_length() + mult.denominator.bit_length()) for power, mult in powers)
    if bits > 2_000_000:
        return dict(result, status="CONDITIONAL", reason="The exact representative cycle exceeds the verifier's computation budget.")
    decay = prod(mult ** power for power, mult in powers) < 1
    lean_v, lean_w = _run_real_lean_b78(pairs, decay) if run_lean else (False, None)
    return dict(
        result,
        status="HOLDS" if decay else "REFUTED",
        reason="The population mean exceeds 1 while the representative multiplicative path decays."
        if decay else "The exact representative multiplicative cycle does not decay.",
        lean_verified=lean_v,
        lean_witness=lean_w if lean_v else None,
    )
