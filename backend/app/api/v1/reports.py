from datetime import timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_roles
from app.core.db import get_db
from app.models.auth import User
from app.models.clinic import (
    Appointment,
    Invoice,
    InvoiceCharge,
    Patient,
    Payment,
    PrescriptionItem,
    QueueEntry,
    Refund,
    Visit,
)
from app.models.extras import FollowUp
from app.schemas.clinic import DepartmentLiteral
from app.schemas.common import CamelModel
from app.services.invoice_calc import compute_invoice_totals
from app.services.time_utils import IST, ist_day_bounds_utc, parse_ist_date

router = APIRouter(prefix="/reports", tags=["reports"])


class DailyReportPoint(CamelModel):
    date: str
    registrations: int
    appointments: int
    completed_visits: int
    collections: float
    billings: float


class DepartmentBreakdownItem(CamelModel):
    name: str
    appointments: int
    completed: int


class HourlyReportPoint(CamelModel):
    label: str
    patients: int
    billings: float


class CaseMixItem(CamelModel):
    name: str
    count: int


class ReportSummarySchema(CamelModel):
    from_date: str
    to_date: str
    department: DepartmentLiteral | None = None
    registrations: int
    appointments: int
    completed_visits: int
    walk_ins: int
    collections: float
    outstanding_balance: float
    follow_up_completion: int
    payment_methods: dict[str, float]
    daily: list[DailyReportPoint]
    department_activity: dict[str, int]
    department_breakdown: list[DepartmentBreakdownItem]
    consultation_revenue: float
    procedure_revenue: float
    total_billings: float
    new_visits_count: int
    follow_up_visits_count: int
    total_prescriptions: int
    total_medications_count: int
    clinical_case_mix: list[CaseMixItem]
    hourly: list[HourlyReportPoint]

    # Match exact frontend key "from" and "to"
    def model_dump(self, **kwargs):
        data = super().model_dump(**kwargs)
        if "fromDate" in data:
            data["from"] = data.pop("fromDate")
        if "toDate" in data:
            data["to"] = data.pop("toDate")
        return data


@router.get("/summary")
async def get_report_summary(
    from_str: str = Query(..., alias="from"),
    to_str: str = Query(..., alias="to"),
    department: DepartmentLiteral | None = Query(default=None),
    user: User = Depends(require_roles("reception", "orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    start_day = parse_ist_date(from_str)
    end_day = parse_ist_date(to_str)
    if end_day < start_day:
        end_day = start_day

    start_utc, _ = ist_day_bounds_utc(start_day)
    _, end_utc = ist_day_bounds_utc(end_day)

    eff_dept = department
    if user.role == "orthopaedics":
        eff_dept = user.department or user.role  # type: ignore[assignment]

    # Patients registered in range
    p_stmt = select(Patient).where(Patient.registered_at >= start_utc, Patient.registered_at <= end_utc)
    if eff_dept:
        p_stmt = p_stmt.where(Patient.departments.contains([eff_dept]))
    patients = (await db.scalars(p_stmt)).all()

    # Appointments in range
    a_stmt = select(Appointment).where(Appointment.starts_at >= start_utc, Appointment.starts_at <= end_utc)
    if eff_dept:
        a_stmt = a_stmt.where(Appointment.department == eff_dept)
    appts = (await db.scalars(a_stmt)).all()

    # Queue in range
    q_stmt = select(QueueEntry).where(QueueEntry.arrival_at >= start_utc, QueueEntry.arrival_at <= end_utc)
    if eff_dept:
        q_stmt = q_stmt.where(QueueEntry.department == eff_dept)
    queues = (await db.scalars(q_stmt)).all()

    # Visits in range
    v_stmt = select(Visit).where(Visit.visited_at >= start_utc, Visit.visited_at <= end_utc)
    if eff_dept:
        v_stmt = v_stmt.where(Visit.department == eff_dept)
    visits = (await db.scalars(v_stmt)).all()

    # Invoices in range
    inv_stmt = select(Invoice).where(Invoice.date >= start_utc, Invoice.date <= end_utc)
    if eff_dept:
        inv_stmt = inv_stmt.where(Invoice.department == eff_dept)
    invoices = (await db.scalars(inv_stmt)).all()

    # Payments in range (even for older invoices, matching frontend ReportsPage logic)
    pay_stmt = (
        select(Payment, Invoice.department)
        .join(Invoice, Payment.invoice_id == Invoice.id)
        .where(
            Payment.voided_at.is_(None),
            Payment.paid_at >= start_utc,
            Payment.paid_at <= end_utc,
        )
    )
    if eff_dept:
        pay_stmt = pay_stmt.where(Invoice.department == eff_dept)
    payments_in_range = (await db.execute(pay_stmt)).all()

    ref_stmt = (
        select(Refund)
        .join(Invoice, Refund.invoice_id == Invoice.id)
        .where(Refund.refunded_at >= start_utc, Refund.refunded_at <= end_utc)
    )
    if eff_dept:
        ref_stmt = ref_stmt.where(Invoice.department == eff_dept)
    refunds_in_range = (await db.scalars(ref_stmt)).all()

    collections_dec = sum((Decimal(p.amount) for p, _ in payments_in_range), Decimal("0.00")) - sum(
        (Decimal(r.amount) for r in refunds_in_range), Decimal("0.00")
    )
    collections_dec = max(Decimal("0.00"), collections_dec)

    payment_methods: dict[str, float] = {}
    for p, _ in payments_in_range:
        payment_methods[p.method] = payment_methods.get(p.method, 0.0) + float(p.amount)

    consultation_rev = Decimal("0.00")
    procedure_rev = Decimal("0.00")
    outstanding_dec = Decimal("0.00")
    inv_billings_by_day: dict[str, Decimal] = {}
    inv_consult_by_hour: dict[int, Decimal] = {}

    for inv in invoices:
        charges = (await db.scalars(select(InvoiceCharge).where(InvoiceCharge.invoice_id == inv.id))).all()
        pays = (await db.scalars(select(Payment).where(Payment.invoice_id == inv.id))).all()
        refs = (await db.scalars(select(Refund).where(Refund.invoice_id == inv.id))).all()
        total_inv, _, bal, _ = compute_invoice_totals(inv.consultation_fee, charges, pays, refs)
        consultation_rev += Decimal(inv.consultation_fee)
        procedure_rev += sum((Decimal(c.amount) for c in charges), Decimal("0.00"))
        outstanding_dec += bal

        inv_ist = inv.date.astimezone(IST)
        day_k = inv_ist.date().isoformat()
        inv_billings_by_day[day_k] = inv_billings_by_day.get(day_k, Decimal("0.00")) + total_inv
        inv_consult_by_hour[inv_ist.hour] = inv_consult_by_hour.get(inv_ist.hour, Decimal("0.00")) + Decimal(
            inv.consultation_fee
        )

    # Follow-ups in range
    fu_stmt = select(FollowUp).where(
        FollowUp.deleted_at.is_(None),
        FollowUp.date >= start_day.isoformat(),
        FollowUp.date <= end_day.isoformat(),
    )
    if eff_dept:
        fu_stmt = fu_stmt.where(FollowUp.department == eff_dept)
    follow_ups = (await db.scalars(fu_stmt)).all()
    fu_comp = (
        round(sum(1 for f in follow_ups if f.status == "Completed") / len(follow_ups) * 100)
        if follow_ups
        else 0
    )

    # Daily series
    num_days = min(60, (end_day - start_day).days + 1)
    daily: list[DailyReportPoint] = []
    for i in range(num_days):
        d = start_day + timedelta(days=i)
        d_str = d.isoformat()
        d_regs = sum(1 for p in patients if p.registered_at.astimezone(IST).date() == d)
        d_appts = sum(1 for a in appts if a.starts_at.astimezone(IST).date() == d)
        d_comp = sum(1 for q in queues if q.status == "Completed" and q.arrival_at.astimezone(IST).date() == d)
        d_coll = sum(
            (Decimal(p.amount) for p, _ in payments_in_range if p.paid_at.astimezone(IST).date() == d),
            Decimal("0.00"),
        )
        d_bill = inv_billings_by_day.get(d_str, Decimal("0.00"))
        daily.append(
            DailyReportPoint(
                date=d_str,
                registrations=d_regs,
                appointments=d_appts,
                completed_visits=d_comp,
                collections=float(d_coll),
                billings=float(d_bill),
            )
        )

    dept_activity: dict[str, int] = {}
    dept_breakdown: list[DepartmentBreakdownItem] = []
    for d_key, d_label in (("orthopaedics", "Orthopaedics"),):
        a_cnt = sum(1 for a in appts if a.department == d_key)
        c_cnt = sum(1 for q in queues if q.department == d_key and q.status == "Completed")
        if a_cnt > 0 or c_cnt > 0:
            dept_activity[d_key] = a_cnt
        dept_breakdown.append(DepartmentBreakdownItem(name=d_label, appointments=a_cnt, completed=c_cnt))

    # Prescriptions & case mix
    visit_ids = [v.id for v in visits]
    rx_count_by_visit: dict[str, int] = {}
    if visit_ids:
        rx_rows = (
            await db.execute(
                select(PrescriptionItem.visit_id, func.count(PrescriptionItem.id))
                .where(PrescriptionItem.visit_id.in_(visit_ids))
                .group_by(PrescriptionItem.visit_id)
            )
        ).all()
        for vid, cnt in rx_rows:
            rx_count_by_visit[vid] = cnt

    total_prescriptions = len(rx_count_by_visit)
    total_medications = sum(rx_count_by_visit.values())

    case_counts: dict[str, int] = {}
    for v in visits:
        label = v.pain_location or "General Joint / Spine"
        case_counts[label] = case_counts.get(label, 0) + 1
    clinical_case_mix = [CaseMixItem(name=k, count=cnt) for k, cnt in case_counts.items()]

    hourly: list[HourlyReportPoint] = []
    if start_day == end_day:
        for hr in range(9, 18):
            hr_label = f"{hr - 12 if hr > 12 else hr}:00 {'PM' if hr >= 12 else 'AM'}"
            q_cnt = sum(1 for q in queues if q.arrival_at.astimezone(IST).hour == hr)
            a_cnt = sum(1 for a in appts if a.starts_at.astimezone(IST).hour == hr)
            v_cnt = sum(1 for v in visits if v.visited_at.astimezone(IST).hour == hr)
            hourly.append(
                HourlyReportPoint(
                    label=hr_label,
                    patients=max(q_cnt, a_cnt, v_cnt),
                    billings=float(inv_consult_by_hour.get(hr, Decimal("0.00"))),
                )
            )

    summary = ReportSummarySchema(
        from_date=start_day.isoformat(),
        to_date=end_day.isoformat(),
        department=eff_dept,
        registrations=len(patients),
        appointments=len(appts),
        completed_visits=sum(1 for q in queues if q.status == "Completed"),
        walk_ins=sum(1 for a in appts if a.visit_type == "Walk-in"),
        collections=float(collections_dec),
        outstanding_balance=float(outstanding_dec),
        follow_up_completion=fu_comp,
        payment_methods=payment_methods,
        daily=daily,
        department_activity=dept_activity,
        department_breakdown=dept_breakdown,
        consultation_revenue=float(consultation_rev),
        procedure_revenue=0.0,
        total_billings=float(consultation_rev + procedure_rev),
        new_visits_count=sum(1 for a in appts if a.visit_type == "New"),
        follow_up_visits_count=sum(1 for a in appts if a.visit_type == "Follow-up"),
        total_prescriptions=total_prescriptions,
        total_medications_count=total_medications,
        clinical_case_mix=clinical_case_mix,
        hourly=hourly,
    )
    return summary.model_dump(by_alias=True)
