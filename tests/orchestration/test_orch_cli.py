"""
Offline CLI tests for `python -m src.orchestration`:
validate-config, inspect-graph, run, resume, and report.
"""
from decimal import Decimal
import json
from pathlib import Path

from src.orchestration.__main__ import main
from tests.orchestration.conftest import (
    make_clean_grn,
    make_clean_invoice,
    make_clean_po,
    make_match_policy,
    make_valid_fin_policy,
)


def _dump_json(path: Path, model) -> Path:
    path.write_text(json.dumps(model.model_dump(mode="json"), indent=2), encoding="utf-8")
    return path


def test_cli_validate_config_and_inspect_graph(capsys):
    assert main(["validate-config"]) == 0
    vc = json.loads(capsys.readouterr().out)
    assert vc["valid"] is True

    assert main(["inspect-graph"]) == 0
    topo = json.loads(capsys.readouterr().out)
    assert "DECISION" in topo["nodes"]
    assert "HUMAN_REVIEW" in topo["nodes"]
    assert "FINALIZATION" in topo["nodes"]


def test_cli_run_resume_and_report_sqlite_flow(tmp_path: Path, capsys):
    db_path = tmp_path / "cli_checkpoints.sqlite"
    po_p = _dump_json(tmp_path / "po.json", make_clean_po(unit_price=Decimal("50.00")))
    grn_p = _dump_json(tmp_path / "grn.json", make_clean_grn())
    inv_p = _dump_json(tmp_path / "inv.json", make_clean_invoice(unit_price=Decimal("70.00")))
    fin_p = _dump_json(tmp_path / "fin_pol.json", make_valid_fin_policy())
    mat_p = _dump_json(tmp_path / "mat_pol.json", make_match_policy())
    rep_p = tmp_path / "final_report.json"

    # Initial run pauses at HUMAN_REVIEW (matching MISMATCHED -> exit 2)
    rc_run = main(
        [
            "run",
            "--workflow-id", "WF-CLI",
            "--execution-id", "EX-CLI",
            "--thread-id", "cli-thread-1",
            "--document-id", "DOC-CLI-1",
            "--po", str(po_p),
            "--grn", str(grn_p),
            "--invoice", str(inv_p),
            "--fin-policy", str(fin_p),
            "--match-tolerance", str(mat_p),
            "--sqlite-db", str(db_path),
        ]
    )
    assert rc_run == 2
    paused_rep = json.loads(capsys.readouterr().out)
    assert paused_rep["review_required"] is True

    # Resume with APPROVE -> exit 0
    rc_res = main(
        [
            "resume",
            "--thread-id", "cli-thread-1",
            "--review-id", "REV-CLI-1",
            "--decision", "APPROVE",
            "--reviewer-id", "controller@procurax",
            "--sqlite-db", str(db_path),
            "--output", str(rep_p),
        ]
    )
    assert rc_res == 0
    res_rep = json.loads(capsys.readouterr().out)
    assert res_rep["final_outcome"] == "COMPLETED"
    assert res_rep["matching_status"] == "MISMATCHED"
    assert rep_p.exists()

    # Report command reads checkpoint cleanly
    rc_rep = main(
        ["report", "--thread-id", "cli-thread-1", "--sqlite-db", str(db_path)]
    )
    assert rc_rep == 0
    loaded_rep = json.loads(capsys.readouterr().out)
    assert loaded_rep["execution_id"] == "EX-CLI"
    assert loaded_rep["final_outcome"] == "COMPLETED"
