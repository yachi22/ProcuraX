"""
Offline CLI tests for `python -m src.governance`:
validate-policy, evaluate-approval, classify-exceptions,
inspect-exception, and inspect-approval-history.
"""
import json
from pathlib import Path

from src.governance.__main__ import main
from src.governance.review_service import GovernanceReviewService
from tests.governance.conftest import (
    make_default_policy,
    make_fin_and_match_reports,
    utc_ts,
)


def _dump(path: Path, model) -> Path:
    path.write_text(json.dumps(model.model_dump(mode="json"), indent=2), encoding="utf-8")
    return path


def test_cli_governance_subcommands(tmp_path: Path, capsys):
    pol = make_default_policy()
    pol_p = _dump(tmp_path / "policy.json", pol)

    assert main(["validate-policy", "--policy", str(pol_p)]) == 0
    vp = json.loads(capsys.readouterr().out)
    assert vp["valid"] is True
    assert vp["policy_id"] == pol.policy_id

    plan_p = tmp_path / "plan.json"
    assert (
        main(
            [
                "evaluate-approval",
                "--workflow-id", "WF-CLI-GOV",
                "--policy", str(pol_p),
                "--amount", "30000.00",
                "--currency", "USD",
                "--output", str(plan_p),
            ]
        )
        == 0
    )
    ea = json.loads(capsys.readouterr().out)
    assert ea["selected_tier"] == "Tier 3"
    assert len(ea["plan"]["stages"]) == 3

    _, _, _, fin_rep, mat_rep = make_fin_and_match_reports(invalid_fin=True, mismatch_qty=True)
    fin_p = _dump(tmp_path / "fin.json", fin_rep)
    mat_p = _dump(tmp_path / "mat.json", mat_rep)
    assert (
        main(
            [
                "classify-exceptions",
                "--workflow-id", "WF-CLI-GOV",
                "--fin-report", str(fin_p),
                "--match-report", str(mat_p),
            ]
        )
        == 0
    )
    classified = json.loads(capsys.readouterr().out)
    assert len(classified) == 2

    gov_state = GovernanceReviewService().initialize_governance(
        workflow_id="WF-CLI-GOV",
        policy=pol,
        amount=fin_rep.policy_snapshot and __import__("decimal").Decimal("30000.00"),
        currency="USD",
        created_at=utc_ts(8),
        financial_validation_result=fin_rep,
        three_way_matching_result=mat_rep,
    )
    st_p = _dump(tmp_path / "gov_state.json", gov_state)
    assert main(["inspect-exception", "--state", str(st_p)]) == 0
    ie = json.loads(capsys.readouterr().out)
    assert len(ie) == 2

    assert main(["inspect-approval-history", "--state", str(st_p)]) == 0
    ih = json.loads(capsys.readouterr().out)
    assert len(ih["audit_log"]) >= 3


def test_cli_missing_file_returns_nonzero(tmp_path: Path):
    assert main(["validate-policy", "--policy", str(tmp_path / "nope.json")]) == 1
