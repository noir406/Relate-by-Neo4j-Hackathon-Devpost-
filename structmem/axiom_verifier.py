# -*- coding: utf-8 -*-
"""Proof-Carrying Cache: Deterministic numerical verifiers (+ Lean 4 theorem witnesses)
for B75/B76/B78 and honest CONDITIONAL soft-premise checklists for prose axioms like B71.
"""
from __future__ import annotations

from typing import Any


def verify_b75(slots: dict[str, Any]) -> dict[str, Any]:
    """B75: Simpson / Mean-Median Scissors."""
    req = ("mean_before", "mean_after", "median_before", "median_after")
    if any(slots.get(k) is None for k in req):
        missing = [k for k in req if slots.get(k) is None]
        return {
            "axiom_id": "B75",
            "status": "CONDITIONAL",
            "reason": f"Missing numeric slots: {missing}",
            "missing_slots": missing,
            "lean_theorem": "AbstractMap.B75_Holds",
        }
    mb, ma = float(slots["mean_before"]), float(slots["mean_after"])
    medb, meda = float(slots["median_before"]), float(slots["median_after"])
    mean_up = ma > mb
    median_down = meda < medb
    holds = mean_up and median_down
    status = "HOLDS" if holds else "REFUTED"
    lean_witness = (
        f"-- Lean 4 witness (B75)\n"
        f"example : ({int(round(ma*100))} > {int(round(mb*100))}) ∧ "
        f"({int(round(meda*100))} < {int(round(medb*100))}) := by omega"
        if holds
        else f"-- Refuted: delta_mean={ma-mb:+.4f}, delta_median={meda-medb:+.4f}"
    )
    return {
        "axiom_id": "B75",
        "status": status,
        "reason": (
            f"Mean rose ({mb} -> {ma}) while median fell ({medb} -> {meda}): headline average masks majority decline."
            if holds
            else f"Scissors condition not met (mean {mb}->{ma}, median {medb}->{meda})."
        ),
        "metrics": {"delta_mean": round(ma - mb, 6), "delta_median": round(meda - medb, 6)},
        "lean_theorem": "AbstractMap.B75_Holds",
        "lean_witness": lean_witness,
    }


def verify_b76(slots: dict[str, Any]) -> dict[str, Any]:
    """B76: Asymmetric Compounding Collapse — (1 + g)(1 - l) < 1."""
    if slots.get("gain_pct") is None or slots.get("loss_pct") is None:
        missing = [k for k in ("gain_pct", "loss_pct") if slots.get(k) is None]
        return {
            "axiom_id": "B76",
            "status": "CONDITIONAL",
            "reason": f"Missing numeric slots: {missing}",
            "missing_slots": missing,
            "lean_theorem": "AbstractMap.B76_Holds",
        }
    g = float(slots["gain_pct"])
    l = float(slots["loss_pct"])
    if g > 1.0 or l > 1.0:
        g_frac, l_frac = g / 100.0, l / 100.0
    else:
        g_frac, l_frac = g, l
    factor = (1.0 + g_frac) * (1.0 - l_frac)
    net_pct = round((factor - 1.0) * 100.0, 4)
    holds = factor < 1.0
    return {
        "axiom_id": "B76",
        "status": "HOLDS" if holds else "REFUTED",
        "reason": (
            f"Compounding factor (1+{g_frac:.4f})(1-{l_frac:.4f}) = {factor:.6f} < 1 (net {net_pct:+.2f}%)."
            if holds
            else f"Compounding factor = {factor:.6f} >= 1 (net {net_pct:+.2f}%): no multiplicative drawdown."
        ),
        "metrics": {"compound_factor": round(factor, 6), "net_change_pct": net_pct},
        "lean_theorem": "AbstractMap.B76_Holds",
    }


def verify_b78(slots: dict[str, Any]) -> dict[str, Any]:
    """B78: Finite discrete distribution expected value + probability conservation guard."""
    outcomes = slots.get("outcomes")
    if not isinstance(outcomes, list) or not outcomes:
        return {
            "axiom_id": "B78",
            "status": "CONDITIONAL",
            "reason": "Missing discrete outcomes list: [{prob, payoff}, ...].",
            "missing_slots": ["outcomes"],
            "lean_theorem": "AbstractMap.B78_FiniteDiscrete_Holds",
        }
    probs: list[float] = []
    payoffs: list[float] = []
    for item in outcomes:
        if not isinstance(item, dict) or "prob" not in item or "payoff" not in item:
            return {
                "axiom_id": "B78",
                "status": "REFUTED",
                "reason": "Malformed outcome entry; each item requires numeric 'prob' and 'payoff'.",
                "lean_theorem": "AbstractMap.B78_FiniteDiscrete_Holds",
            }
        p = float(item["prob"])
        v = float(item["payoff"])
        if p < 0.0 or p > 1.0:
            return {
                "axiom_id": "B78",
                "status": "REFUTED",
                "reason": f"Probability conservation violated: prob={p} outside [0, 1].",
                "lean_theorem": "AbstractMap.B78_FiniteDiscrete_Holds",
            }
        probs.append(p)
        payoffs.append(v)

    prob_sum = sum(probs)
    if abs(prob_sum - 1.0) > 1e-6:
        return {
            "axiom_id": "B78",
            "status": "REFUTED",
            "reason": f"Probability conservation violated: sum(p_i) = {prob_sum:.6f} != 1.0.",
            "metrics": {"prob_sum": round(prob_sum, 6)},
            "lean_theorem": "AbstractMap.B78_FiniteDiscrete_Holds",
        }

    ev = sum(p * v for p, v in zip(probs, payoffs))
    min_payoff = min(payoffs)
    max_payoff = max(payoffs)
    holds = ev < 0.0 and max_payoff > 0.0 and min_payoff < 0.0
    return {
        "axiom_id": "B78",
        "status": "HOLDS" if holds else "REFUTED",
        "reason": (
            f"Valid distribution (sum p=1.0), exact EV = {ev:+.4f} < 0 despite positive headline payoff ({max_payoff:+.4f}): tail risk dominates."
            if holds
            else f"Valid distribution (sum p=1.0), exact EV = {ev:+.4f} >= 0: negative-EV tail trap does not hold."
        ),
        "metrics": {"prob_sum": round(prob_sum, 6), "expected_value": round(ev, 6), "min_payoff": min_payoff, "max_payoff": max_payoff},
        "lean_theorem": "AbstractMap.B78_FiniteDiscrete_Holds",
    }


def verify_b71_soft_checklist(slots: dict[str, Any] | None = None) -> dict[str, Any]:
    """B71: Soft prose-boolean premises are NEVER auto-binarized; emits an explicit checklist."""
    return {
        "axiom_id": "B71",
        "status": "CONDITIONAL",
        "reason": "Prose-boolean premises require human/evidence audit; refusing to hallucinate strict closed-loop collapse.",
        "checklist": [
            "P1 (recursiveSelfSampling): Are model outputs demonstrably fed back into the next training cycle (not just inference)?",
            "P2 (externalSourceCut): Is fresh external human/ground-truth training data actually cut off (partial layoffs != 100% cutoff)?",
            "P3 (unfilteredFeedback): Is there zero external verifier or ground-truth filter rejecting synthetic errors before retraining?",
        ],
        "lean_theorem": "AbstractMap.B71_Holds",
    }


def verify_axiom(axiom_id: str, slots: dict[str, Any] | None = None) -> dict[str, Any] | None:
    s = slots or {}
    if axiom_id == "B75":
        return verify_b75(s)
    if axiom_id == "B76":
        return verify_b76(s)
    if axiom_id == "B78":
        return verify_b78(s)
    if axiom_id == "B71":
        return verify_b71_soft_checklist(s)
    return None
