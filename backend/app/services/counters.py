from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.clinic import Counter
from app.services.time_utils import today_ist

_DEFAULT_STARTS = {
    "patient": 1000,
    "appointment": 7200,
    "visit": 8800,
    "invoice": 3400,
    "payment": 0,
    "refund": 0,
    "charge": 100,
    "followup": 500,
    "document": 100,
    "queue": 100,
    "medicine": 100,
    "exam_node": 100,
    "investigation_catalog": 100,
    "investigation_rule": 100,
    "investigation_order": 100,
    "past_history_catalog": 100,
}


async def next_counter(db: AsyncSession, name: str, start_at: int | None = None) -> int:
    initial = _DEFAULT_STARTS.get(name, 0) if start_at is None else start_at
    # Ensure counter row exists atomically
    stmt = (
        insert(Counter)
        .values(name=name, value=initial)
        .on_conflict_do_nothing(index_elements=["name"])
    )
    await db.execute(stmt)

    row = await db.scalar(select(Counter).where(Counter.name == name).with_for_update())
    assert row is not None
    row.value += 1
    await db.flush()
    return row.value


async def next_uhid(db: AsyncSession) -> str:
    n = await next_counter(db, "patient", start_at=1000)
    return f"UHID-{n}"


async def next_appointment_id(db: AsyncSession) -> str:
    n = await next_counter(db, "appointment", start_at=7200)
    return f"APT-{n}"


async def next_visit_id(db: AsyncSession) -> str:
    n = await next_counter(db, "visit", start_at=8800)
    return f"VIS-{n}"


async def next_invoice_id(db: AsyncSession) -> str:
    n = await next_counter(db, "invoice", start_at=3400)
    return f"INV-{n}"


async def next_payment_id(db: AsyncSession) -> str:
    n = await next_counter(db, "payment", start_at=0)
    return f"PAY-{n}"


async def next_refund_id(db: AsyncSession) -> str:
    n = await next_counter(db, "refund", start_at=0)
    return f"REF-{n}"


async def next_charge_id(db: AsyncSession) -> str:
    n = await next_counter(db, "charge", start_at=310)
    return f"CHG-{n}"


async def next_queue_id(db: AsyncSession) -> str:
    n = await next_counter(db, "queue", start_at=100)
    return f"QUE-{n}"


async def next_medicine_id(db: AsyncSession) -> str:
    n = await next_counter(db, "medicine", start_at=100)
    return f"MED-{n}"


async def next_exam_node_id(db: AsyncSession) -> str:
    n = await next_counter(db, "exam_node", start_at=100)
    return f"EXN-{n}"


async def next_investigation_catalog_id(db: AsyncSession) -> str:
    n = await next_counter(db, "investigation_catalog", start_at=100)
    return f"IVX-{n}"


async def next_investigation_rule_id(db: AsyncSession) -> str:
    n = await next_counter(db, "investigation_rule", start_at=100)
    return f"IVR-{n}"


async def next_investigation_order_id(db: AsyncSession) -> str:
    n = await next_counter(db, "investigation_order", start_at=1000)
    return f"IVO-{n}"


async def next_past_history_catalog_id(db: AsyncSession) -> str:
    n = await next_counter(db, "past_history_catalog", start_at=100)
    return f"PHC-{n}"


async def next_daily_token(db: AsyncSession, department: str) -> str:
    day_str = today_ist().isoformat()
    prefix = "O"
    n = await next_counter(db, f"token:{department}:{day_str}", start_at=100)
    return f"{prefix}-{n}"
