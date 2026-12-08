"""
ProcuraX | ST2-SUP-001 Strict Dataset & Anti-Leakage Validator
Verifies uniqueness, referential integrity, currency/UOM consistency,
GRN quantity conservation, date ordering, and zero chronological split leakage.
"""
from decimal import Decimal
from typing import Dict, Set

from src.structuring.enums import InspectionStatus
from src.validation.policies import CurrencyPrecisionPolicy

from src.supplier_intelligence.dataset.schemas import SyntheticProcurementDataset
from src.supplier_intelligence.enums import AnomalyType, DatasetSplit
from src.supplier_intelligence.errors import (
    DatasetValidationError,
    LeakageViolationError,
)


def validate_dataset(dataset: SyntheticProcurementDataset) -> None:
    """
    Validates integrity, domain invariants, and strict temporal split separation
    across a SyntheticProcurementDataset. Raises DatasetValidationError or
    LeakageViolationError on any defect.
    """
    if not dataset.metadata.is_synthetic:
        raise DatasetValidationError("Dataset metadata must declare is_synthetic=True.")
    if not dataset.transactions:
        raise DatasetValidationError("Dataset must contain at least one transaction.")

    precision_policy = CurrencyPrecisionPolicy()

    supplier_ids: Set[str] = set()
    for sup in dataset.suppliers:
        if sup.supplier_id in supplier_ids:
            raise DatasetValidationError(f"Duplicate supplier_id '{sup.supplier_id}'.")
        supplier_ids.add(sup.supplier_id)

    product_map: Dict[str, tuple[str, str, str]] = {}
    for prod in dataset.products:
        if prod.sku in product_map:
            raise DatasetValidationError(f"Duplicate SKU '{prod.sku}'.")
        if precision_policy.get_scale(prod.currency) is None:
            raise DatasetValidationError(
                f"Product '{prod.sku}' has unsupported currency '{prod.currency}'."
            )
        product_map[prod.sku] = (prod.product_category, prod.unit_of_measure, prod.currency)

    seen_txn_ids: Set[str] = set()
    seen_po_lines: Set[tuple[str, int]] = set()
    seen_seq: Set[int] = set()
    prev_date = None
    prev_seq = -1

    split_dates: Dict[DatasetSplit, list] = {
        DatasetSplit.TRAIN: [],
        DatasetSplit.VALIDATION: [],
        DatasetSplit.TEST: [],
    }

    for txn in dataset.transactions:
        if not txn.is_synthetic:
            raise DatasetValidationError(
                f"Transaction '{txn.transaction_id}' must declare is_synthetic=True."
            )
        if txn.transaction_id in seen_txn_ids:
            raise DatasetValidationError(f"Duplicate transaction_id '{txn.transaction_id}'.")
        seen_txn_ids.add(txn.transaction_id)

        if txn.sequence_index in seen_seq or txn.sequence_index <= prev_seq:
            raise DatasetValidationError(
                f"Transactions must have strictly increasing sequence_index (saw {txn.sequence_index} after {prev_seq})."
            )
        seen_seq.add(txn.sequence_index)
        prev_seq = txn.sequence_index

        if prev_date is not None and txn.order_date < prev_date:
            raise LeakageViolationError(
                f"Transactions are not chronologically ordered: {txn.order_date} precedes {prev_date}."
            )
        prev_date = txn.order_date
        split_dates[txn.split].append(txn.order_date)

        po_key = (txn.po_number, txn.po_line_number)
        if po_key in seen_po_lines:
            raise DatasetValidationError(f"Duplicate PO line reference {po_key}.")
        seen_po_lines.add(po_key)

        if txn.supplier_id not in supplier_ids:
            raise DatasetValidationError(
                f"Transaction '{txn.transaction_id}' references unknown supplier_id '{txn.supplier_id}'."
            )
        if txn.sku not in product_map:
            raise DatasetValidationError(
                f"Transaction '{txn.transaction_id}' references unknown SKU '{txn.sku}'."
            )
        cat, uom, cur = product_map[txn.sku]
        if txn.product_category != cat:
            raise DatasetValidationError(
                f"Transaction '{txn.transaction_id}' category '{txn.product_category}' != catalog '{cat}'."
            )
        if txn.unit_of_measure != uom:
            raise DatasetValidationError(
                f"Transaction '{txn.transaction_id}' UOM '{txn.unit_of_measure}' != catalog '{uom}'."
            )
        if txn.currency != cur:
            raise DatasetValidationError(
                f"Transaction '{txn.transaction_id}' currency '{txn.currency}' != catalog '{cur}'."
            )

        if txn.expected_delivery_date is not None and txn.expected_delivery_date < txn.order_date:
            raise DatasetValidationError(
                f"Transaction '{txn.transaction_id}' expected_delivery_date precedes order_date."
            )
        if txn.actual_delivery_date is not None and txn.actual_delivery_date < txn.order_date:
            raise DatasetValidationError(
                f"Transaction '{txn.transaction_id}' actual_delivery_date precedes order_date."
            )
        if txn.invoice_date is not None and txn.invoice_date < txn.order_date:
            raise DatasetValidationError(
                f"Transaction '{txn.transaction_id}' invoice_date precedes order_date."
            )

        # GRN conservation validation
        rec = txn.quantity_received
        acc = txn.quantity_accepted
        rej = txn.quantity_rejected
        pend = txn.quantity_pending_inspection
        if rec is not None:
            acc_val = acc if acc is not None else Decimal("0")
            rej_val = rej if rej is not None else Decimal("0")
            pend_val = pend if pend is not None else Decimal("0")
            if acc_val + rej_val > rec:
                raise DatasetValidationError(
                    f"Transaction '{txn.transaction_id}': accepted ({acc_val}) + rejected ({rej_val}) > received ({rec})."
                )
            if txn.inspection_status == InspectionStatus.COMPLETED and (acc_val + rej_val) != rec:
                raise DatasetValidationError(
                    f"Transaction '{txn.transaction_id}': COMPLETED GRN conservation failed."
                )
            if txn.inspection_status == InspectionStatus.PENDING and (acc_val > Decimal("0") or rej_val > Decimal("0")):
                raise DatasetValidationError(
                    f"Transaction '{txn.transaction_id}': PENDING GRN cannot report non-zero accepted/rejected."
                )
            if txn.inspection_status == InspectionStatus.COMPLETED and pend_val > Decimal("0"):
                raise DatasetValidationError(
                    f"Transaction '{txn.transaction_id}': COMPLETED GRN cannot have pending > 0."
                )

    # Strict temporal boundary enforcement across splits (zero leakage!)
    if split_dates[DatasetSplit.TRAIN] and split_dates[DatasetSplit.VALIDATION]:
        if max(split_dates[DatasetSplit.TRAIN]) >= min(split_dates[DatasetSplit.VALIDATION]):
            raise LeakageViolationError(
                "Temporal leakage detected: TRAIN dates overlap with VALIDATION dates."
            )
    if split_dates[DatasetSplit.VALIDATION] and split_dates[DatasetSplit.TEST]:
        if max(split_dates[DatasetSplit.VALIDATION]) >= min(split_dates[DatasetSplit.TEST]):
            raise LeakageViolationError(
                "Temporal leakage detected: VALIDATION dates overlap with TEST dates."
            )
    if split_dates[DatasetSplit.TRAIN] and split_dates[DatasetSplit.TEST]:
        if max(split_dates[DatasetSplit.TRAIN]) >= min(split_dates[DatasetSplit.TEST]):
            raise LeakageViolationError(
                "Temporal leakage detected: TRAIN dates overlap with TEST dates."
            )

    # Ground-truth alignment & label consistency
    gt_by_id: Dict[str, object] = {}
    for gt in dataset.ground_truth:
        if gt.transaction_id in gt_by_id:
            raise DatasetValidationError(f"Duplicate ground-truth entry for '{gt.transaction_id}'.")
        if gt.is_price_anomaly and gt.anomaly_type == AnomalyType.NORMAL:
            raise DatasetValidationError(
                f"Ground-truth conflict for '{gt.transaction_id}': is_price_anomaly=True with NORMAL type."
            )
        gt_by_id[gt.transaction_id] = gt

    if set(gt_by_id.keys()) != seen_txn_ids:
        raise DatasetValidationError(
            "Ground-truth transaction_id set does not match dataset transactions 1-to-1."
        )
    if dataset.metadata.total_transactions != len(dataset.transactions):
        raise DatasetValidationError("Metadata total_transactions count mismatch.")
