from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import Field

from app.schemas.clinic import DepartmentLiteral, PaymentStatusLiteral
from app.schemas.common import CamelModel
from app.schemas.visits import ChargeItemSchema

PaymentMethodLiteral = Literal["Cash", "UPI", "GPay", "PhonePe", "Card", "Other"]


class PaymentSchema(CamelModel):
    id: str
    amount: float
    method: PaymentMethodLiteral
    transaction_reference: str | None = None
    paid_at: datetime


class InvoiceSchema(CamelModel):
    id: str
    patient_id: str
    visit_id: str | None = None
    department: DepartmentLiteral
    visit_label: str
    date: datetime
    consultation_fee: float
    charges: list[ChargeItemSchema] = Field(default_factory=list)
    payments: list[PaymentSchema] = Field(default_factory=list)
    total: float
    paid: float
    balance: float
    status: PaymentStatusLiteral


class UpdateInvoiceRequest(CamelModel):
    consultation_fee: Decimal = Field(..., ge=0)


class UpdateInvoiceChargeRequest(CamelModel):
    description: str = Field(..., min_length=2, max_length=255)
    amount: Decimal = Field(..., gt=0)
    qty: int | None = Field(default=None, ge=1)
    unit_price: Decimal | None = Field(default=None, gt=0)


class RecordPaymentRequest(CamelModel):
    amount: Decimal = Field(..., gt=0)
    method: PaymentMethodLiteral
    transaction_reference: str | None = Field(default=None, max_length=120)


class RecordRefundRequest(CamelModel):
    amount: Decimal = Field(..., gt=0)
    reason: str = Field(..., min_length=2, max_length=255)
    method: PaymentMethodLiteral = "Cash"


class RefundSchema(CamelModel):
    id: str
    invoice_id: str
    amount: float
    method: PaymentMethodLiteral
    reason: str
    refunded_by: str
    refunded_at: datetime
