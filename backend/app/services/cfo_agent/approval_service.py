"""
SmartLedger Autonomous CFO Agent — Safe Human-in-the-Loop Approval Service (Person 3).

Security & Financial Safety Invariants:
- Strict single transition: `pending -> approved | rejected` enforced atomically in SQL (`409` on repeat).
- Cross-tenant approval lookups fail closed with `ApprovalNotFoundError` (`404`).
- Explicit non-ledger action allowlist ONLY:
    * flag_transactions_for_review
    * create_budget_alert
    * export_audit_pack
    * review_vendor_contract
    * propose_adjustment
- Unknown action types are rejected on approval (`UnsupportedApprovalActionError` -> `400`).
- ZERO mutation of financial ledger tables (`transactions`, `cash_flow_entries`,
  `accounts`, `budgets`, `budget_lines`, or any other source/ledger table).
- Immutable audit trail recorded via existing `DataManagementAuditLog` (`cfo_agent_approval_decided`).
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Literal

from sqlalchemy import and_, select, update
from sqlalchemy.orm import Session

from app.api.deps import TenantContext
from app.core.config import get_settings
from app.models.base import utcnow
from app.models.cfo_agent import CFOAgentApproval, CFOAgentRecommendation
from app.models.transactions import Transaction
from app.services.cfo_agent import repository as repo


class ApprovalNotFoundError(LookupError):
    """Raised when an approval does not exist for the authenticated tenant company."""


class ApprovalAlreadyDecidedError(RuntimeError):
    """Raised when attempting to decide an approval that is no longer `pending`."""


class UnsupportedApprovalActionError(ValueError):
    """Raised when attempting to approve an action_type outside the explicit safe allowlist."""


ApprovalDecision = Literal["approve", "reject"]

ALLOWED_APPROVAL_ACTION_TYPES: frozenset[str] = frozenset(
    {
        "flag_transactions_for_review",
        "create_budget_alert",
        "export_audit_pack",
        "review_vendor_contract",
        "propose_adjustment",
    }
)


def _exec_flag_transactions_for_review(
    db: Session,
    ctx: TenantContext,
    approval: CFOAgentApproval,
    rec: CFOAgentRecommendation,
    executed_at: datetime,
) -> dict[str, Any]:
    """
    Record flagged transaction IDs for human review strictly inside `execution_result`.
    Performs ONLY optional read-only tenant-scoped validation of IDs; NEVER mutates `transactions`.
    """
    payload = dict(rec.proposed_payload or {})
    raw_ids = payload.get("transaction_ids") or payload.get("record_ids") or []
    candidate_uuids: list[uuid.UUID] = []
    for item in raw_ids if isinstance(raw_ids, list) else []:
        try:
            candidate_uuids.append(uuid.UUID(str(item)))
        except ValueError:
            continue

    verified_ids: list[str] = []
    if candidate_uuids:
        found = db.scalars(
            select(Transaction.id).where(
                and_(
                    Transaction.company_id == ctx.company.id,
                    Transaction.id.in_(candidate_uuids),
                )
            )
        ).all()
        verified_ids = [str(tid) for tid in found]

    return {
        "action_type": "flag_transactions_for_review",
        "status": "flagged_for_human_review",
        "company_id": str(ctx.company.id),
        "run_id": str(approval.run_id),
        "flagged_transaction_ids": verified_ids,
        "requested_transaction_ids": [str(u) for u in candidate_uuids],
        "review_criteria": {
            k: v
            for k, v in payload.items()
            if k not in ("transaction_ids", "record_ids")
        },
        "executed_at": executed_at.isoformat(),
        "ledger_mutated": False,
    }


def _exec_create_budget_alert(
    _db: Session,
    ctx: TenantContext,
    approval: CFOAgentApproval,
    rec: CFOAgentRecommendation,
    executed_at: datetime,
) -> dict[str, Any]:
    """Store a structured non-ledger budget alert definition in `execution_result`."""
    payload = dict(rec.proposed_payload or {})
    return {
        "action_type": "create_budget_alert",
        "status": "budget_alert_recorded",
        "company_id": str(ctx.company.id),
        "run_id": str(approval.run_id),
        "category": payload.get("category"),
        "currency": payload.get("currency") or ctx.company.base_currency,
        "budget_cap": payload.get("budget_cap") or payload.get("threshold"),
        "observed_actual": payload.get("observed_actual"),
        "alert_title": rec.title,
        "alert_details": payload,
        "executed_at": executed_at.isoformat(),
        "ledger_mutated": False,
    }


def _exec_export_audit_pack(
    db: Session,
    ctx: TenantContext,
    approval: CFOAgentApproval,
    rec: CFOAgentRecommendation,
    executed_at: datetime,
) -> dict[str, Any]:
    """
    Generate a read-only audit pack file (PDF when report service is available,
    otherwise verified JSON audit manifest) and persist its path in `execution_result`.
    """
    settings = get_settings()
    run = repo.get_run(db, ctx.company.id, approval.run_id, with_children=True)
    export_dir: Path = settings.backup_path / "cfo_agent_audit_packs" / str(ctx.company.id)
    export_dir.mkdir(parents=True, exist_ok=True)

    pdf_bytes: bytes | None = None
    try:
        from app.services.cfo_agent import report as report_mod  # type: ignore[attr-defined]

        render_fn = getattr(report_mod, "render_cfo_agent_run_pdf", None)
        if callable(render_fn) and run is not None:
            pdf_bytes = render_fn(run, ctx.company)
    except ImportError:
        pdf_bytes = None

    if pdf_bytes is not None:
        artifact_path = export_dir / f"cfo_agent_run_{approval.run_id}.pdf"
        artifact_path.write_bytes(pdf_bytes)
        artifact_format = "pdf"
        size_bytes = len(pdf_bytes)
    else:
        artifact_path = export_dir / f"cfo_agent_run_{approval.run_id}_audit_pack.json"
        manifest = {
            "company_id": str(ctx.company.id),
            "company_name": ctx.company.name,
            "run_id": str(approval.run_id),
            "recommendation_id": str(rec.id),
            "objective": run.objective if run is not None else "",
            "currency": run.currency if run is not None else ctx.company.base_currency,
            "period_start": run.period_start.isoformat() if run is not None else None,
            "period_end": run.period_end.isoformat() if run is not None else None,
            "status": run.status if run is not None else "unknown",
            "executive_summary": run.executive_summary if run is not None else "",
            "findings_count": len(run.findings) if run is not None else 0,
            "tool_calls_count": len(run.tool_calls) if run is not None else 0,
            "generated_at": executed_at.isoformat(),
        }
        encoded = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
        artifact_path.write_bytes(encoded)
        artifact_format = "json"
        size_bytes = len(encoded)

    return {
        "action_type": "export_audit_pack",
        "status": "audit_pack_exported",
        "company_id": str(ctx.company.id),
        "run_id": str(approval.run_id),
        "artifact_path": str(artifact_path),
        "artifact_format": artifact_format,
        "size_bytes": size_bytes,
        "executed_at": executed_at.isoformat(),
        "ledger_mutated": False,
    }


def _exec_review_vendor_contract(
    _db: Session,
    ctx: TenantContext,
    approval: CFOAgentApproval,
    rec: CFOAgentRecommendation,
    executed_at: datetime,
) -> dict[str, Any]:
    """Store a structured human-review memo for vendor/category contract renegotiation."""
    return {
        "action_type": "review_vendor_contract",
        "status": "review_memo_recorded",
        "company_id": str(ctx.company.id),
        "run_id": str(approval.run_id),
        "memo_title": rec.title,
        "memo_rationale": rec.rationale,
        "proposed_terms": dict(rec.proposed_payload or {}),
        "executed_at": executed_at.isoformat(),
        "ledger_mutated": False,
    }


def _exec_propose_adjustment(
    _db: Session,
    ctx: TenantContext,
    approval: CFOAgentApproval,
    rec: CFOAgentRecommendation,
    executed_at: datetime,
) -> dict[str, Any]:
    """
    Store a non-binding human-review adjustment proposal memo in `execution_result`.
    Explicitly NEVER writes to `transactions`, `budgets`, or any financial ledger table.
    """
    return {
        "action_type": "propose_adjustment",
        "status": "adjustment_proposal_memo_recorded",
        "company_id": str(ctx.company.id),
        "run_id": str(approval.run_id),
        "proposal_title": rec.title,
        "proposal_rationale": rec.rationale,
        "proposed_figures": dict(rec.proposed_payload or {}),
        "requires_manual_accounting_entry": True,
        "executed_at": executed_at.isoformat(),
        "ledger_mutated": False,
    }


SafeActionHandler = Callable[
    [Session, TenantContext, CFOAgentApproval, CFOAgentRecommendation, datetime],
    dict[str, Any],
]

_SAFE_ACTION_HANDLERS: dict[str, SafeActionHandler] = {
    "flag_transactions_for_review": _exec_flag_transactions_for_review,
    "create_budget_alert": _exec_create_budget_alert,
    "export_audit_pack": _exec_export_audit_pack,
    "review_vendor_contract": _exec_review_vendor_contract,
    "propose_adjustment": _exec_propose_adjustment,
}


def decide_approval(
    db: Session,
    *,
    ctx: TenantContext,
    approval_id: uuid.UUID,
    decision: ApprovalDecision,
    decision_note: str | None = None,
) -> CFOAgentApproval:
    """
    Atomically decide a pending approval (`pending -> approved | rejected`).

    - Cross-tenant or missing ID -> `ApprovalNotFoundError` (`404`).
    - Already decided -> `ApprovalAlreadyDecidedError` (`409`).
    - Approving an action_type not in `ALLOWED_APPROVAL_ACTION_TYPES` -> `UnsupportedApprovalActionError` (`400`).
    - Records `DataManagementAuditLog` with operation `cfo_agent_approval_decided`.
    - Guarantees zero financial ledger mutation.
    """
    approval = repo.get_approval(db, ctx.company.id, approval_id)
    if approval is None:
        raise ApprovalNotFoundError("Approval record not found.")

    if approval.status != "pending":
        raise ApprovalAlreadyDecidedError(
            f"Approval has already been decided with status '{approval.status}'."
        )

    rec = approval.recommendation
    action_type = (rec.action_type if rec is not None else "").strip()

    if decision == "approve":
        if action_type not in ALLOWED_APPROVAL_ACTION_TYPES or action_type not in _SAFE_ACTION_HANDLERS:
            raise UnsupportedApprovalActionError(
                f"Action type '{action_type}' is not in the explicit safe non-ledger allowlist."
            )

    target_status = "approved" if decision == "approve" else "rejected"
    now = utcnow()
    clean_note = decision_note.strip() if isinstance(decision_note, str) and decision_note.strip() else None

    update_res = db.execute(
        update(CFOAgentApproval)
        .where(
            and_(
                CFOAgentApproval.id == approval_id,
                CFOAgentApproval.company_id == ctx.company.id,
                CFOAgentApproval.status == "pending",
            )
        )
        .values(
            status=target_status,
            decided_by_user_id=ctx.user.id,
            decision_note=clean_note,
            decided_at=now,
            updated_at=now,
        )
    )
    if update_res.rowcount != 1:
        db.rollback()
        raise ApprovalAlreadyDecidedError("Approval has already been decided.")

    execution_result: dict[str, Any] | None = None
    executed_at: datetime | None = None

    if decision == "approve" and rec is not None:
        handler = _SAFE_ACTION_HANDLERS[action_type]
        executed_at = utcnow()
        execution_result = handler(db, ctx, approval, rec, executed_at)
        db.execute(
            update(CFOAgentApproval)
            .where(
                and_(
                    CFOAgentApproval.id == approval_id,
                    CFOAgentApproval.company_id == ctx.company.id,
                )
            )
            .values(
                executed_at=executed_at,
                execution_result=execution_result,
                updated_at=executed_at,
            )
        )

    if rec is not None:
        db.execute(
            update(CFOAgentRecommendation)
            .where(
                and_(
                    CFOAgentRecommendation.id == rec.id,
                    CFOAgentRecommendation.company_id == ctx.company.id,
                )
            )
            .values(status=target_status, updated_at=now)
        )

    repo.record_audit_log(
        db,
        ctx=ctx,
        operation="cfo_agent_approval_decided",
        details={
            "approval_id": str(approval_id),
            "run_id": str(approval.run_id),
            "recommendation_id": str(approval.recommendation_id),
            "action_type": action_type,
            "decision": decision,
            "status": target_status,
            "executed": decision == "approve",
            "ledger_mutated": False,
        },
    )

    db.commit()
    db.expire_all()
    updated = repo.get_approval(db, ctx.company.id, approval_id)
    assert updated is not None
    return updated
