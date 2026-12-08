"""
ProcuraX | ST2-VAL-001 Deterministic Grouped Dataset Splitting
Groups related transaction documents and partitions them with explicit seed while
preventing forced arbitrary percentages on tiny samples.
"""
from decimal import Decimal
import random
from typing import Dict, List

from src.empirical_evaluation.dataset.integrity import validate_no_split_leakage
from src.empirical_evaluation.dataset.manifest import EmpiricalDatasetManifest
from src.empirical_evaluation.enums import EvaluationSplit


def assign_grouped_splits(
    manifest: EmpiricalDatasetManifest,
    *,
    seed: int = 42,
    dev_ratio: Decimal = Decimal("0.50"),
    val_ratio: Decimal = Decimal("0.25"),
) -> tuple[EmpiricalDatasetManifest, List[str]]:
    """
    Deterministically assigns `EvaluationSplit` values per `transaction_group_id`
    on eligible documents and returns `(updated_manifest, split_warnings)`.
    """
    eligible = [d for d in manifest.documents if d.evaluation_eligible]
    groups = sorted({d.transaction_group_id for d in eligible})
    warnings: List[str] = []

    if not groups:
        warnings.append("No eligible documents available to split.")
        return manifest, warnings

    rng = random.Random(seed)
    shuffled = list(groups)
    rng.shuffle(shuffled)

    n = len(shuffled)
    group_split: Dict[str, EvaluationSplit] = {}
    if n < 3:
        warnings.append(
            f"Only {n} transaction group(s) available; assigned directly to TEST without forcing "
            "three-way ratios."
        )
        for g in shuffled:
            group_split[g] = EvaluationSplit.TEST
    else:
        n_dev = max(1, int(Decimal(n) * dev_ratio))
        n_val = max(1, int(Decimal(n) * val_ratio))
        if n_dev + n_val >= n:
            n_dev = max(1, n - 2)
            n_val = 1
        for idx, g in enumerate(shuffled):
            if idx < n_dev:
                group_split[g] = EvaluationSplit.DEVELOPMENT
            elif idx < n_dev + n_val:
                group_split[g] = EvaluationSplit.VALIDATION
            else:
                group_split[g] = EvaluationSplit.TEST

    updated_docs = [
        doc.model_copy(
            update={
                "assigned_split": group_split[doc.transaction_group_id]
                if doc.evaluation_eligible
                else None
            }
        )
        for doc in manifest.documents
    ]
    out = manifest.model_copy(update={"split_seed": seed, "documents": updated_docs})
    validate_no_split_leakage(out)
    return out, warnings
