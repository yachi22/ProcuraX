"""
CLI and deterministic JSON reporting tests for `python -m src.matching`.
"""
import json
from decimal import Decimal
from pathlib import Path
import pytest

from src.structuring.enums import DocumentType

from src.matching.__main__ import main
from src.matching.errors import MatchingSerializationError
from src.matching.models import LineLinkageHint
from src.matching.reporting import result_to_dict, write_match_report

from tests.matching.conftest import (
    make_grn,
    make_grn_line,
    make_inv,
    make_inv_line,
    make_po,
    make_po_line,
    make_policy,
)


def _dump_model(path: Path, model) -> Path:
    path.write_text(json.dumps(model.model_dump(mode="json"), indent=2), encoding="utf-8")
    return path


def test_cli_clean_match_exit_zero_and_writes_output(tmp_path: Path, capsys):
    po_path = _dump_model(tmp_path / "po.json", make_po())
    grn_path = _dump_model(tmp_path / "grn.json", make_grn())
    inv_path = _dump_model(tmp_path / "inv.json", make_inv())
    tol_path = _dump_model(tmp_path / "tol.json", make_policy())
    out_path = tmp_path / "report.json"

    exit_code = main(
        [
            "--po", str(po_path),
            "--grn", str(grn_path),
            "--invoice", str(inv_path),
            "--tolerance", str(tol_path),
            "--output", str(out_path),
        ]
    )
    assert exit_code == 0
    captured = json.loads(capsys.readouterr().out)
    assert captured["overall_status"] == "MATCHED"
    assert out_path.exists()
    assert json.loads(out_path.read_text(encoding="utf-8")) == captured


def test_cli_multiple_grns_and_linkages_exit_two_on_mismatch(tmp_path: Path, capsys):
    po = make_po(lines=[make_po_line(1, sku="SKU-1", qty=Decimal("10"), unit_price=Decimal("50.00"))])
    grn1 = make_grn("GRN-A", lines=[make_grn_line(1, sku=None, description="Alt A", received=Decimal("4"), accepted=Decimal("4"))])
    grn2 = make_grn("GRN-B", lines=[make_grn_line(1, sku=None, description="Alt B", received=Decimal("6"), accepted=Decimal("6"))])
    inv = make_inv(lines=[make_inv_line(1, sku="SKU-1", qty=Decimal("10"), unit_price=Decimal("60.00"))])
    hints = [
        LineLinkageHint(source_document_type=DocumentType.GOODS_RECEIPT_NOTE, source_document_number="GRN-A", source_line_number=1, po_line_number=1),
        LineLinkageHint(source_document_type=DocumentType.GOODS_RECEIPT_NOTE, source_document_number="GRN-B", source_line_number=1, po_line_number=1),
    ]

    po_path = _dump_model(tmp_path / "po.json", po)
    g1_path = _dump_model(tmp_path / "grn1.json", grn1)
    g2_path = _dump_model(tmp_path / "grn2.json", grn2)
    inv_path = _dump_model(tmp_path / "inv.json", inv)
    tol_path = _dump_model(tmp_path / "tol.json", make_policy(pct=Decimal("1.0")))
    hints_path = tmp_path / "linkages.json"
    hints_path.write_text(json.dumps([h.model_dump(mode="json") for h in hints]), encoding="utf-8")

    exit_code = main(
        [
            "--po", str(po_path),
            "--grn", str(g1_path),
            "--grn", str(g2_path),
            "--invoice", str(inv_path),
            "--tolerance", str(tol_path),
            "--linkages", str(hints_path),
        ]
    )
    assert exit_code == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["overall_status"] == "MISMATCHED"
    assert payload["grn_references"] == ["GRN-A", "GRN-B"]


def test_cli_missing_file_returns_one(tmp_path: Path):
    assert main(["--po", str(tmp_path / "missing.json")]) == 1


def test_reporting_rejects_invalid_type(tmp_path: Path):
    with pytest.raises(MatchingSerializationError):
        result_to_dict({"bad": "type"})  # type: ignore[arg-type]
    with pytest.raises(MatchingSerializationError):
        write_match_report("bad", tmp_path / "x.json")  # type: ignore[arg-type]
