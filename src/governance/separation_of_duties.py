"""
ProcuraX | ST2-AGT-002 Separation of Duties (SoD) & Assignment Integrity Guards
"""
from datetime import datetime
from typing import Optional

from src.governance.errors import (
    DecisionIntegrityError,
    DuplicateApprovalError,
    ExpiredAssignmentError,
    SeparationOfDutiesError,
)
from src.governance.identity import OrganizationalIdentity
from src.governance.models import (
    ApprovalPlanState,
    ApprovalStageState,
    StageDecisionSubmission,
)


def enforce_separation_of_duties(
    *,
    plan: ApprovalPlanState,
    stage: ApprovalStageState,
    actor: OrganizationalIdentity,
    submission: StageDecisionSubmission,
    enforce_requester_sod: bool,
) -> None:
    """
    Enforces:
    1. Unique submission_id (`GOV-DUP-001`).
    2. Requester self-approval prohibition (`GOV-SOD-001`).
    3. Explicitly excluded actor prohibition (`GOV-SOD-001`).
    4. Distinct-reviewer requirement within parallel/multi-approval stages (`GOV-SOD-001`).
    5. Active assignment validity after reassignments (`GOV-DEC-001`).
    6. Explicit SLA deadline enforcement (`GOV-EXP-001`).
    """
    if submission.submission_id in plan.processed_submission_ids:
        raise DuplicateApprovalError(
            f"Duplicate approval submission rejected for submission_id '{submission.submission_id}'."
        )

    if enforce_requester_sod and plan.requester_id and actor.user_id == plan.requester_id:
        raise SeparationOfDutiesError(
            f"Requester '{actor.user_id}' cannot approve their own procurement request."
        )

    if actor.user_id in stage.excluded_user_ids:
        raise SeparationOfDutiesError(
            f"Actor '{actor.user_id}' is excluded from approving stage '{stage.stage_name}'."
        )

    if stage.require_distinct_reviewers and actor.user_id in stage.approved_by_user_ids:
        raise SeparationOfDutiesError(
            f"Actor '{actor.user_id}' has already approved stage '{stage.stage_name}'; "
            "duplicate approvals from the same person cannot satisfy distinct approval counts."
        )

    # Check active assignment validity (blocks stale assignments invalidated by reassignment)
    if stage.active_assignment is not None:
        active = stage.active_assignment
        if not active.active:
            raise DecisionIntegrityError(
                f"Assignment '{active.assignment_id}' for stage '{stage.stage_name}' is inactive."
            )
        if submission.assignment_id is not None and submission.assignment_id != active.assignment_id:
            raise DecisionIntegrityError(
                f"Submitted assignment_id '{submission.assignment_id}' has been superseded or invalidated."
            )
        if active.assigned_user_id != actor.user_id:
            raise SeparationOfDutiesError(
                f"Stage '{stage.stage_name}' is actively assigned to '{active.assigned_user_id}', "
                f"not '{actor.user_id}'."
            )
    elif submission.assignment_id is not None:
        # Assignment history check: reject explicitly invalidated historical assignment
        for hist in stage.assignment_history:
            if hist.assignment_id == submission.assignment_id and not hist.active:
                raise DecisionIntegrityError(
                    f"Assignment '{submission.assignment_id}' was invalidated by reassignment."
                )

    if stage.deadline_at is not None:
        deadline_dt = datetime.fromisoformat(stage.deadline_at)
        sub_dt = submission.submitted_at
        # Normalize naive/aware comparison conservatively
        if deadline_dt.tzinfo is not None and sub_dt.tzinfo is None:
            sub_dt = sub_dt.replace(tzinfo=deadline_dt.tzinfo)
        elif deadline_dt.tzinfo is None and sub_dt.tzinfo is not None:
            deadline_dt = deadline_dt.replace(tzinfo=sub_dt.tzinfo)
        if sub_dt > deadline_dt:
            raise ExpiredAssignmentError(
                f"Approval deadline ({stage.deadline_at}) for stage '{stage.stage_name}' has expired."
            )
