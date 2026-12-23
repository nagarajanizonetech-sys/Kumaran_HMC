from collections.abc import Iterable
from decimal import Decimal

from app.models.clinic import Invoice, InvoiceCharge, Payment, Refund


def compute_invoice_totals(
    consultation_fee: Decimal,
    charges: Iterable[InvoiceCharge],
    payments: Iterable[Payment],
    refunds: Iterable[Refund] = (),
) -> tuple[Decimal, Decimal, Decimal, str]:
    fee = Decimal(consultation_fee or 0)
    charges_total = sum((Decimal(c.amount) for c in charges), Decimal("0.00"))
    total = fee + charges_total

    active_paid = sum((Decimal(p.amount) for p in payments if p.voided_at is None), Decimal("0.00"))
    refunded = sum((Decimal(r.amount) for r in refunds), Decimal("0.00"))
    net_paid = active_paid - refunded
    balance = max(Decimal("0.00"), total - net_paid)

    if net_paid >= total:
        status = "Paid"
    elif net_paid > Decimal("0.00"):
        status = "Partial"
    else:
        status = "Due"

    return total, net_paid, balance, status


def serialize_invoice(
    invoice: Invoice,
    charges: list[InvoiceCharge],
    payments: list[Payment],
    refunds: list[Refund] = (),
) -> dict:
    active_payments = [p for p in payments if p.voided_at is None]
    total, paid, balance, inv_status = compute_invoice_totals(
        invoice.consultation_fee, charges, active_payments, refunds
    )
    return {
        "id": invoice.id,
        "patientId": invoice.patient_id,
        "visitId": invoice.visit_id,
        "department": invoice.department,
        "visitLabel": invoice.visit_label,
        "date": invoice.date,
        "consultationFee": float(invoice.consultation_fee),
        "charges": [
            {
                "id": c.id,
                "description": c.description,
                "amount": float(c.amount),
                "addedBy": c.added_by,
                "createdAt": c.created_at,
                "qty": c.qty,
                "unitPrice": float(c.unit_price) if c.unit_price is not None else None,
            }
            for c in charges
        ],
        "payments": [
            {
                "id": p.id,
                "amount": float(p.amount),
                "method": p.method,
                "transactionReference": p.transaction_reference,
                "paidAt": p.paid_at,
            }
            for p in active_payments
        ],
        "total": float(total),
        "paid": float(paid),
        "balance": float(balance),
        "status": inv_status,
    }
