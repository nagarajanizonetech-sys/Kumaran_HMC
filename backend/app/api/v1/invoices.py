import hashlib
import json
from datetime import UTC, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, Header, Query, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_roles
from app.core.db import get_db
from app.core.errors import AppError
from app.core.ws_manager import ws_manager
from app.models.auth import User
from app.models.clinic import (
    IdempotencyKey,
    Invoice,
    InvoiceCharge,
    Payment,
    Refund,
    VisitProcedure,
)
from app.schemas.billing import (
    InvoiceSchema,
    PaymentSchema,
    RecordPaymentRequest,
    RecordRefundRequest,
    RefundSchema,
    UpdateInvoiceChargeRequest,
    UpdateInvoiceRequest,
)
from app.schemas.clinic import DepartmentLiteral, PaymentStatusLiteral
from app.schemas.common import PaginatedResponse
from app.schemas.visits import ChargeItemSchema, CreateVisitChargeRequest
from app.services.audit import log_audit
from app.services.counters import next_charge_id, next_payment_id, next_refund_id
from app.services.invoice_calc import compute_invoice_totals, serialize_invoice

router = APIRouter(prefix="/invoices", tags=["invoices"])


async def _load_invoice_parts(db: AsyncSession, invoice_id: str):
    charges = (
        await db.scalars(
            select(InvoiceCharge)
            .where(InvoiceCharge.invoice_id == invoice_id)
            .order_by(InvoiceCharge.created_at.asc())
        )
    ).all()
    payments = (
        await db.scalars(
            select(Payment)
            .where(Payment.invoice_id == invoice_id)
            .order_by(Payment.paid_at.asc())
        )
    ).all()
    refunds = (
        await db.scalars(
            select(Refund)
            .where(Refund.invoice_id == invoice_id)
            .order_by(Refund.refunded_at.asc())
        )
    ).all()
    return list(charges), list(payments), list(refunds)


def _check_invoice_dept(user: User, inv: Invoice) -> None:
    if user.role == "orthopaedics" and inv.department != (user.department or user.role):
        raise AppError("Cannot access invoice from another department.", status.HTTP_403_FORBIDDEN, "FORBIDDEN")


@router.get("", response_model=PaginatedResponse[InvoiceSchema])
async def list_invoices(
    department: DepartmentLiteral | None = Query(default=None),
    status_filter: PaymentStatusLiteral | None = Query(default=None, alias="status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200, alias="pageSize"),
    user: User = Depends(require_roles("reception", "orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Invoice)
    effective_dept = department
    if user.role == "orthopaedics":
        effective_dept = user.department or user.role  # type: ignore[assignment]
    if effective_dept:
        stmt = stmt.where(Invoice.department == effective_dept)

    rows = (await db.scalars(stmt.order_by(Invoice.date.desc()))).all()
    serialized: list[dict] = []
    for inv in rows:
        charges, payments, refunds = await _load_invoice_parts(db, inv.id)
        item = serialize_invoice(inv, charges, payments, refunds)
        if status_filter and item["status"] != status_filter:
            continue
        serialized.append(item)

    total = len(serialized)
    paged = serialized[(page - 1) * page_size : page * page_size]
    return PaginatedResponse(
        items=[InvoiceSchema.model_validate(x) for x in paged],
        page=page,
        page_size=page_size,
        total=total,
    )


@router.patch("/{invoice_id}", response_model=InvoiceSchema)
async def update_invoice(
    invoice_id: str,
    request: Request,
    payload: UpdateInvoiceRequest,
    user: User = Depends(require_roles("reception", "admin")),
    db: AsyncSession = Depends(get_db),
):
    inv = await db.scalar(select(Invoice).where(Invoice.id == invoice_id))
    if inv is None:
        raise AppError("Invoice not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")

    charges, payments, refunds = await _load_invoice_parts(db, inv.id)
    _, net_paid, _, _ = compute_invoice_totals(inv.consultation_fee, charges, payments, refunds)
    new_total = payload.consultation_fee + sum((Decimal(c.amount) for c in charges), Decimal("0.00"))
    if new_total < net_paid:
        raise AppError(
            "Cannot reduce consultation fee below the amount already paid.",
            status.HTTP_409_CONFLICT,
            "CHARGE_LOCKED",
        )

    before = {"consultationFee": float(inv.consultation_fee)}
    inv.consultation_fee = payload.consultation_fee
    await log_audit(
        db,
        user_id=user.id,
        action="UPDATE_INVOICE_FEE",
        entity_type="invoice",
        entity_id=inv.id,
        patient_id=inv.patient_id,
        request=request,
        before_data=before,
        after_data={"consultationFee": float(inv.consultation_fee)},
    )
    await db.commit()
    await db.refresh(inv)
    return InvoiceSchema.model_validate(serialize_invoice(inv, charges, payments, refunds))


@router.post("/{invoice_id}/charges", response_model=ChargeItemSchema, status_code=status.HTTP_201_CREATED)
async def add_invoice_charge(
    invoice_id: str,
    request: Request,
    payload: CreateVisitChargeRequest,
    user: User = Depends(require_roles("reception", "orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    inv = await db.scalar(select(Invoice).where(Invoice.id == invoice_id))
    if inv is None:
        raise AppError("Invoice not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")
    _check_invoice_dept(user, inv)

    now = datetime.now(UTC)
    charge_id = await next_charge_id(db)
    charge = InvoiceCharge(
        id=charge_id,
        invoice_id=inv.id,
        description=payload.description.strip(),
        amount=payload.amount,
        added_by=user.display_name,
        created_at=now,
        qty=payload.qty,
        unit_price=payload.unit_price,
    )
    db.add(charge)

    await log_audit(
        db,
        user_id=user.id,
        action="ADD_INVOICE_CHARGE",
        entity_type="invoice",
        entity_id=inv.id,
        patient_id=inv.patient_id,
        request=request,
        after_data={"chargeId": charge.id, "description": charge.description, "amount": float(charge.amount)},
    )
    await db.commit()
    await db.refresh(charge)
    return ChargeItemSchema(
        id=charge.id,
        description=charge.description,
        amount=float(charge.amount),
        added_by=charge.added_by,
        created_at=charge.created_at,
        qty=charge.qty,
        unit_price=float(charge.unit_price) if charge.unit_price is not None else None,
    )


@router.patch("/{invoice_id}/charges/{charge_id}", response_model=ChargeItemSchema)
async def update_invoice_charge(
    invoice_id: str,
    charge_id: str,
    request: Request,
    payload: UpdateInvoiceChargeRequest,
    user: User = Depends(require_roles("reception", "admin")),
    db: AsyncSession = Depends(get_db),
):
    inv = await db.scalar(select(Invoice).where(Invoice.id == invoice_id))
    if inv is None:
        raise AppError("Invoice not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")

    charge = await db.scalar(
        select(InvoiceCharge).where(InvoiceCharge.id == charge_id, InvoiceCharge.invoice_id == invoice_id)
    )
    if charge is None:
        raise AppError("Invoice charge not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")

    charges, payments, refunds = await _load_invoice_parts(db, inv.id)
    _, net_paid, _, _ = compute_invoice_totals(inv.consultation_fee, charges, payments, refunds)
    other_charges = sum((Decimal(c.amount) for c in charges if c.id != charge_id), Decimal("0.00"))
    new_total = Decimal(inv.consultation_fee) + other_charges + payload.amount
    if new_total < net_paid:
        raise AppError(
            "Cannot reduce charge below the amount already paid.",
            status.HTTP_409_CONFLICT,
            "CHARGE_LOCKED",
        )

    before = {"description": charge.description, "amount": float(charge.amount)}
    charge.description = payload.description.strip()
    charge.amount = payload.amount
    if payload.qty is not None:
        charge.qty = payload.qty
    if payload.unit_price is not None:
        charge.unit_price = payload.unit_price

    if charge.visit_procedure_id:
        vp = await db.scalar(select(VisitProcedure).where(VisitProcedure.id == charge.visit_procedure_id))
        if vp is not None:
            vp.description = charge.description
            vp.amount = charge.amount

    await log_audit(
        db,
        user_id=user.id,
        action="UPDATE_INVOICE_CHARGE",
        entity_type="invoice",
        entity_id=inv.id,
        patient_id=inv.patient_id,
        request=request,
        before_data=before,
        after_data={"chargeId": charge.id, "description": charge.description, "amount": float(charge.amount)},
    )
    await db.commit()
    await db.refresh(charge)
    return ChargeItemSchema(
        id=charge.id,
        description=charge.description,
        amount=float(charge.amount),
        added_by=charge.added_by,
        created_at=charge.created_at,
        qty=charge.qty,
        unit_price=float(charge.unit_price) if charge.unit_price is not None else None,
    )


@router.delete("/{invoice_id}/charges/{charge_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_invoice_charge(
    invoice_id: str,
    charge_id: str,
    request: Request,
    user: User = Depends(require_roles("reception", "admin")),
    db: AsyncSession = Depends(get_db),
):
    inv = await db.scalar(select(Invoice).where(Invoice.id == invoice_id))
    if inv is None:
        raise AppError("Invoice not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")

    charge = await db.scalar(
        select(InvoiceCharge).where(InvoiceCharge.id == charge_id, InvoiceCharge.invoice_id == invoice_id)
    )
    if charge is None:
        raise AppError("Invoice charge not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")

    charges, payments, refunds = await _load_invoice_parts(db, inv.id)
    _, net_paid, _, _ = compute_invoice_totals(inv.consultation_fee, charges, payments, refunds)
    remaining_charges = sum((Decimal(c.amount) for c in charges if c.id != charge_id), Decimal("0.00"))
    if Decimal(inv.consultation_fee) + remaining_charges < net_paid:
        raise AppError(
            "Cannot delete charge because invoice total would drop below paid amount.",
            status.HTTP_409_CONFLICT,
            "CHARGE_LOCKED",
        )

    vp_id = charge.visit_procedure_id
    await db.delete(charge)
    if vp_id:
        await db.execute(delete(VisitProcedure).where(VisitProcedure.id == vp_id))

    await log_audit(
        db,
        user_id=user.id,
        action="DELETE_INVOICE_CHARGE",
        entity_type="invoice",
        entity_id=inv.id,
        patient_id=inv.patient_id,
        request=request,
        before_data={"chargeId": charge_id, "description": charge.description, "amount": float(charge.amount)},
    )
    await db.commit()
    await ws_manager.broadcast("invoice.charge_deleted", {"invoiceId": invoice_id, "chargeId": charge_id})
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{invoice_id}/payments", response_model=PaymentSchema, status_code=status.HTTP_201_CREATED)
async def record_payment(
    invoice_id: str,
    request: Request,
    payload: RecordPaymentRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    user: User = Depends(require_roles("reception", "admin")),
    db: AsyncSession = Depends(get_db),
):
    endpoint_key = f"POST:/invoices/{invoice_id}/payments"
    req_hash = hashlib.sha256(
        json.dumps(payload.model_dump(mode="json"), sort_keys=True).encode("utf-8")
    ).hexdigest()

    if idempotency_key:
        existing_idem = await db.scalar(
            select(IdempotencyKey).where(
                IdempotencyKey.key == idempotency_key,
                IdempotencyKey.user_id == user.id,
                IdempotencyKey.endpoint == endpoint_key,
            )
        )
        if existing_idem is not None:
            if existing_idem.request_hash != req_hash:
                raise AppError(
                    "Idempotency-Key already used with a different request payload.",
                    status.HTTP_422_UNPROCESSABLE_ENTITY,
                    "IDEMPOTENCY_CONFLICT",
                )
            return JSONResponse(status_code=existing_idem.status_code, content=existing_idem.response_body)

    inv = await db.scalar(select(Invoice).where(Invoice.id == invoice_id))
    if inv is None:
        raise AppError("Invoice not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")

    charges, payments, refunds = await _load_invoice_parts(db, inv.id)
    _, _, balance, _ = compute_invoice_totals(inv.consultation_fee, charges, payments, refunds)
    if payload.amount > balance:
        raise AppError(
            f"Payment amount exceeds remaining invoice balance ({float(balance):.2f}).",
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "PAYMENT_EXCEEDS_BALANCE",
        )

    pay_id = await next_payment_id(db)
    now = datetime.now(UTC)
    payment = Payment(
        id=pay_id,
        invoice_id=inv.id,
        amount=payload.amount,
        method=payload.method,
        transaction_reference=payload.transaction_reference,
        paid_at=now,
    )
    db.add(payment)

    res_obj = PaymentSchema(
        id=payment.id,
        amount=float(payment.amount),
        method=payment.method,  # type: ignore[arg-type]
        transaction_reference=payment.transaction_reference,
        paid_at=payment.paid_at,
    )
    res_json = res_obj.model_dump(by_alias=True, mode="json")

    if idempotency_key:
        db.add(
            IdempotencyKey(
                key=idempotency_key,
                user_id=user.id,
                endpoint=endpoint_key,
                request_hash=req_hash,
                status_code=status.HTTP_201_CREATED,
                response_body=res_json,
            )
        )

    await log_audit(
        db,
        user_id=user.id,
        action="RECORD_PAYMENT",
        entity_type="invoice",
        entity_id=inv.id,
        patient_id=inv.patient_id,
        request=request,
        after_data={"paymentId": payment.id, "amount": float(payment.amount), "method": payment.method},
    )
    await db.commit()
    await ws_manager.broadcast("invoice.payment_recorded", {"invoiceId": inv.id, "paymentId": payment.id})
    return res_obj


@router.delete("/{invoice_id}/payments/{payment_id}", status_code=status.HTTP_204_NO_CONTENT)
async def void_payment(
    invoice_id: str,
    payment_id: str,
    request: Request,
    reason: str | None = Query(default="Voided by reception"),
    user: User = Depends(require_roles("reception", "admin")),
    db: AsyncSession = Depends(get_db),
):
    payment = await db.scalar(
        select(Payment).where(
            Payment.id == payment_id,
            Payment.invoice_id == invoice_id,
            Payment.voided_at.is_(None),
        )
    )
    if payment is None:
        raise AppError("Payment not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")

    payment.voided_at = datetime.now(UTC)
    payment.voided_by = user.id
    payment.void_reason = reason
    inv_patient_id = await db.scalar(select(Invoice.patient_id).where(Invoice.id == invoice_id))

    await log_audit(
        db,
        user_id=user.id,
        action="VOID_PAYMENT",
        entity_type="invoice",
        entity_id=invoice_id,
        patient_id=inv_patient_id,
        request=request,
        before_data={"paymentId": payment.id, "amount": float(payment.amount)},
        after_data={"voidedBy": user.id, "reason": reason},
    )
    await db.commit()
    await ws_manager.broadcast("invoice.payment_voided", {"invoiceId": invoice_id, "paymentId": payment_id})
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{invoice_id}/refunds", response_model=RefundSchema, status_code=status.HTTP_201_CREATED)
async def record_refund(
    invoice_id: str,
    request: Request,
    payload: RecordRefundRequest,
    user: User = Depends(require_roles("reception", "admin")),
    db: AsyncSession = Depends(get_db),
):
    inv = await db.scalar(select(Invoice).where(Invoice.id == invoice_id))
    if inv is None:
        raise AppError("Invoice not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")

    charges, payments, refunds = await _load_invoice_parts(db, inv.id)
    _, net_paid, _, _ = compute_invoice_totals(inv.consultation_fee, charges, payments, refunds)
    if payload.amount > net_paid:
        raise AppError(
            f"Refund amount exceeds net paid amount ({float(net_paid):.2f}).",
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "REFUND_EXCEEDS_PAID",
        )

    refund_id = await next_refund_id(db)
    refund = Refund(
        id=refund_id,
        invoice_id=inv.id,
        amount=payload.amount,
        method=payload.method,
        reason=payload.reason.strip(),
        refunded_by=user.id,
        refunded_at=datetime.now(UTC),
    )
    db.add(refund)

    await log_audit(
        db,
        user_id=user.id,
        action="RECORD_REFUND",
        entity_type="invoice",
        entity_id=inv.id,
        patient_id=inv.patient_id,
        request=request,
        after_data={"refundId": refund.id, "amount": float(refund.amount), "reason": refund.reason},
    )
    await db.commit()
    await db.refresh(refund)
    return RefundSchema(
        id=refund.id,
        invoice_id=refund.invoice_id,
        amount=float(refund.amount),
        method=refund.method,  # type: ignore[arg-type]
        reason=refund.reason,
        refunded_by=refund.refunded_by,
        refunded_at=refund.refunded_at,
    )
