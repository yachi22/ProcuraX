"""
ProcuraX | Empirical Evaluation — Three-Way Matching Metrics (ST2-VAL-001)
Computes match-status accuracy, partial/insufficient recalls, and discrepancy detection F1.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence


def compute_matching_metrics(case_records: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Aggregate per-scenario three-way matching results cleanly."""
    total = len(case_records)
    if total == 0:
        return {
            "total_scenarios": 0,
            "passed_scenarios": 0,
            "exact_match_rate": None,
            "mismatch_detection_recall": None,
            "partial_match_accuracy": None,
            "insufficient_evidence_accuracy": None,
            "false_matches": 0,
            "missed_mismatches": 0,
            "line_level_accuracy": None,
            "quantity_discrepancy_recall": None,
            "price_discrepancy_recall": None,
            "scenario_outcomes": [],
        }

    status_hits = 0
    passed_count = 0
    false_matches = 0
    missed_mismatches = 0
    mismatch_exp = 0
    mismatch_hit = 0
    partial_exp = 0
    partial_hit = 0
    insuff_exp = 0
    insuff_hit = 0
    qty_exp = 0
    qty_hit = 0
    price_exp = 0
    price_hit = 0
    line_total = 0
    line_ok = 0
    outcomes: List[Dict[str, Any]] = []

    for rec in case_records:
        exp_status = str(rec["expected_status"])
        act_status = str(rec["actual_status"])
        exp_disc = bool(rec["expected_has_discrepancy"])
        act_disc = bool(rec["actual_has_discrepancy"])

        status_ok = exp_status == act_status
        if status_ok:
            status_hits += 1

        if exp_status == "MISMATCHED":
            mismatch_exp += 1
            if act_status == "MISMATCHED":
                mismatch_hit += 1
            elif act_status in ("MATCHED", "MATCHED_WITHIN_TOLERANCE"):
                false_matches += 1
                missed_mismatches += 1
            else:
                missed_mismatches += 1

        if exp_status == "PARTIALLY_MATCHED":
            partial_exp += 1
            if act_status == "PARTIALLY_MATCHED":
                partial_hit += 1

        if exp_status == "INSUFFICIENT_EVIDENCE":
            insuff_exp += 1
            if act_status == "INSUFFICIENT_EVIDENCE":
                insuff_hit += 1

        expected_types = sorted(set(str(t) for t in rec.get("expected_discrepancy_types", [])))
        actual_types = sorted(set(str(t) for t in rec.get("actual_discrepancy_types", [])))
        types_ok = all(t in actual_types for t in expected_types) if expected_types else True

        for t in expected_types:
            if "QTY" in t:
                qty_exp += 1
                if t in actual_types:
                    qty_hit += 1
            if "PRICE" in t:
                price_exp += 1
                if t in actual_types:
                    price_hit += 1

        line_total += int(rec.get("line_count", 0))
        line_ok += int(rec.get("matched_expected_line_count", 0))

        scenario_passed = status_ok and (exp_disc == act_disc) and types_ok
        if scenario_passed:
            passed_count += 1

        outcomes.append(
            {
                "scenario_id": rec["scenario_id"],
                "expected_status": exp_status,
                "actual_status": act_status,
                "expected_has_discrepancy": exp_disc,
                "actual_has_discrepancy": act_disc,
                "expected_discrepancy_types": expected_types,
                "actual_discrepancy_types": actual_types,
                "passed": scenario_passed,
            }
        )

    return {
        "total_scenarios": total,
        "passed_scenarios": passed_count,
        "exact_match_rate": round(status_hits / total, 6),
        "mismatch_detection_recall": round(mismatch_hit / mismatch_exp, 6) if mismatch_exp > 0 else None,
        "partial_match_accuracy": round(partial_hit / partial_exp, 6) if partial_exp > 0 else None,
        "insufficient_evidence_accuracy": round(insuff_hit / insuff_exp, 6) if insuff_exp > 0 else None,
        "false_matches": false_matches,
        "missed_mismatches": missed_mismatches,
        "line_level_accuracy": round(line_ok / line_total, 6) if line_total > 0 else None,
        "quantity_discrepancy_recall": round(qty_hit / qty_exp, 6) if qty_exp > 0 else None,
        "price_discrepancy_recall": round(price_hit / price_exp, 6) if price_exp > 0 else None,
        "scenario_outcomes": outcomes,
    }
