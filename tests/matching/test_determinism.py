"""
Determinism, repeatability, and pure-Decimal static safety tests for ST2-MAT-001.
"""
import ast
from decimal import Decimal
from pathlib import Path

from src.matching.engine import ThreeWayMatchingEngine
from src.matching.reporting import result_to_json

from tests.matching.conftest import (
    make_grn,
    make_grn_line,
    make_inv,
    make_inv_line,
    make_po,
    make_po_line,
    make_policy,
)


def test_identical_inputs_produce_byte_identical_json():
    po = make_po(
        lines=[
            make_po_line(1, sku="SKU-1", qty=Decimal("10"), unit_price=Decimal("50.00")),
            make_po_line(2, sku="SKU-2", qty=Decimal("5"), unit_price=Decimal("20.00")),
        ]
    )
    grn = make_grn(
        lines=[
            make_grn_line(1, sku="SKU-1", received=Decimal("10"), accepted=Decimal("10")),
            make_grn_line(2, sku="SKU-2", received=Decimal("5"), accepted=Decimal("4"), rejected=Decimal("1"), rejection_reason="Bent pin"),
        ]
    )
    inv = make_inv(
        lines=[
            make_inv_line(1, sku="SKU-1", qty=Decimal("10"), unit_price=Decimal("50.25")),
            make_inv_line(2, sku="SKU-2", qty=Decimal("5"), unit_price=Decimal("20.00")),
        ]
    )
    policy = make_policy(pct=Decimal("1.0"))
    engine = ThreeWayMatchingEngine()

    payload_1 = result_to_json(engine.match(po, [grn], inv, tolerance_policy=policy))
    payload_2 = result_to_json(engine.match(po, [grn], inv, tolerance_policy=policy))
    assert payload_1 == payload_2


def test_zero_float_usage_in_src_matching():
    matching_dir = Path("src/matching")
    violations = []
    for py_file in sorted(matching_dir.glob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, float):
                violations.append(f"{py_file.name}:{node.lineno} float literal {node.value}")
            elif isinstance(node, ast.Name) and node.id == "float":
                violations.append(f"{py_file.name}:{node.lineno} float identifier")
    assert violations == [], f"Found prohibited float usage in src/matching: {violations}"
