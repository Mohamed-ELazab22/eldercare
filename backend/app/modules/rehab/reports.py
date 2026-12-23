"""Progress reports and doctor comments (FR-054, FR-055; ADR-030).

A report is a header row (type, author) plus append-only versions: "editing" a report
adds the next version, and earlier versions stay exactly as written (the database
trigger refuses UPDATE and DELETE on progress_report_versions). Readers get the latest
version and the number of versions; the full history has its own endpoint.

Only the referral's physiotherapist writes reports, while the plan is active. Only the
referring doctor comments (FR-055), whenever they can read the referral. Comments are
append-only too.
"""

import uuid
from collections import defaultdict

from fastapi import Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.access import require_referral
from app.core.errors import ApiError
from app.modules.auth.models import User
from app.modules.rehab.common import audit_read, audit_referral, provider
from app.modules.rehab.models import (
    ProgressReport,
    ProgressReportVersion,
    RehabPlan,
    ReportComment,
)
from app.modules.rehab.plans import ensure_plan_open, plan_of
from app.modules.rehab.schemas import (
    CommentCreate,
    CommentOut,
    ReportCreate,
    ReportCreateText,
    ReportHistory,
    ReportList,
    ReportOut,
    ReportVersionOut,
)


def _version_out(row: ProgressReportVersion) -> ReportVersionOut:
    return ReportVersionOut(
        version=row.version,
        summary=row.summary,
        observations=row.observations,
        created_at=row.created_at,
    )


def _reports_out(db: Session, reports: list[ProgressReport]) -> list[ReportOut]:
    ids = [r.id for r in reports]
    versions: dict[uuid.UUID, list[ProgressReportVersion]] = defaultdict(list)
    for row in db.scalars(
        select(ProgressReportVersion)
        .where(ProgressReportVersion.report_id.in_(ids))
        .order_by(ProgressReportVersion.report_id, ProgressReportVersion.version)
    ):
        versions[row.report_id].append(row)
    comments: dict[uuid.UUID, list[ReportComment]] = defaultdict(list)
    for row in db.scalars(
        select(ReportComment)
        .where(ReportComment.report_id.in_(ids))
        .order_by(ReportComment.created_at, ReportComment.id)
    ):
        comments[row.report_id].append(row)
    return [
        ReportOut(
            id=report.id,
            report_type=report.report_type,
            physiotherapist=provider(db, report.physiotherapist_id),
            latest=_version_out(versions[report.id][-1]),
            version_count=len(versions[report.id]),
            comments=[
                CommentOut(
                    id=c.id,
                    doctor=provider(db, c.doctor_id),
                    body=c.body,
                    created_at=c.created_at,
                )
                for c in comments[report.id]
            ],
            created_at=report.created_at,
        )
        for report in reports
    ]


def _report_in(db: Session, plan: RehabPlan, report_id: uuid.UUID) -> ProgressReport:
    report = db.scalar(
        select(ProgressReport).where(
            ProgressReport.id == report_id, ProgressReport.plan_id == plan.id
        )
    )
    if report is None:
        raise ApiError(404, "report_not_found", "This report was not found in the plan.")
    return report


def list_reports(db: Session, user: User, referral_id: uuid.UUID, request: Request) -> ReportList:
    referral, _ = require_referral(db, user, referral_id, "read_reports", request)
    plan = plan_of(db, referral)
    reports = list(
        db.scalars(
            select(ProgressReport)
            .where(ProgressReport.plan_id == plan.id)
            .order_by(ProgressReport.created_at.desc(), ProgressReport.id)
        )
    )
    result = ReportList(items=_reports_out(db, reports))
    audit_read(db, user, referral, "reports")
    return result


def report_history(
    db: Session, user: User, referral_id: uuid.UUID, report_id: uuid.UUID, request: Request
) -> ReportHistory:
    referral, _ = require_referral(db, user, referral_id, "read_reports", request)
    report = _report_in(db, plan_of(db, referral), report_id)
    rows = db.scalars(
        select(ProgressReportVersion)
        .where(ProgressReportVersion.report_id == report.id)
        .order_by(ProgressReportVersion.version)
    )
    result = ReportHistory(report_id=report.id, versions=[_version_out(r) for r in rows])
    audit_read(db, user, referral, "reports")
    return result


def create_report(
    db: Session, user: User, referral_id: uuid.UUID, body: ReportCreate, request: Request
) -> ReportOut:
    referral, _ = require_referral(db, user, referral_id, "manage", request, lock=True)
    plan = plan_of(db, referral, lock=True)
    ensure_plan_open(referral, plan)
    report = ProgressReport(
        id=uuid.uuid4(), plan_id=plan.id, physiotherapist_id=user.id, report_type=body.report_type
    )
    db.add(report)
    db.flush()
    db.add(
        ProgressReportVersion(
            report_id=report.id, version=1, summary=body.summary, observations=body.observations
        )
    )
    audit_referral(db, user.id, "report.created", referral, report_id=str(report.id))
    db.commit()
    return _reports_out(db, [report])[0]


def add_version(
    db: Session,
    user: User,
    referral_id: uuid.UUID,
    report_id: uuid.UUID,
    body: ReportCreateText,
    request: Request,
) -> ReportOut:
    referral, _ = require_referral(db, user, referral_id, "manage", request, lock=True)
    plan = plan_of(db, referral, lock=True)
    ensure_plan_open(referral, plan)
    report = _report_in(db, plan, report_id)
    number = 1 + db.scalar(
        select(func.max(ProgressReportVersion.version)).where(
            ProgressReportVersion.report_id == report.id
        )
    )
    db.add(
        ProgressReportVersion(
            report_id=report.id,
            version=number,
            summary=body.summary,
            observations=body.observations,
        )
    )
    audit_referral(
        db, user.id, "report.versioned", referral, report_id=str(report.id), version=str(number)
    )
    db.commit()
    return _reports_out(db, [report])[0]


def add_comment(
    db: Session,
    user: User,
    referral_id: uuid.UUID,
    report_id: uuid.UUID,
    body: CommentCreate,
    request: Request,
) -> CommentOut:
    referral, _ = require_referral(db, user, referral_id, "comment", request)
    report = _report_in(db, plan_of(db, referral), report_id)
    comment = ReportComment(id=uuid.uuid4(), report_id=report.id, doctor_id=user.id, body=body.body)
    db.add(comment)
    audit_referral(db, user.id, "report.commented", referral, report_id=str(report.id))
    db.commit()
    db.refresh(comment)
    return CommentOut(
        id=comment.id,
        doctor=provider(db, comment.doctor_id),
        body=comment.body,
        created_at=comment.created_at,
    )
