from decimal import Decimal

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_roles
from app.core.config import get_settings
from app.core.db import get_db
from app.models.auth import DepartmentModel, User
from app.models.clinic import ClinicSetting, FeeSetting
from app.schemas.clinic import (
    BmiSchemeLiteral,
    BmiSchemeOptionSchema,
    BmiSchemeResponseSchema,
    DepartmentLiteral,
    FeeConfigurationSchema,
    UpdateBmiSchemeRequest,
    UpdateFeeRequest,
)
from app.services.audit import log_audit
from app.services.bmi import BMI_SCHEME_DEFINITIONS, DEFAULT_BMI_SCHEME

router = APIRouter(prefix="/settings/fees", tags=["settings"])
bmi_router = APIRouter(prefix="/settings/bmi-scheme", tags=["settings"])
upload_limits_router = APIRouter(prefix="/settings/upload-limits", tags=["settings"])

_BMI_SETTING_KEY = "bmi_scheme"
_BMI_NOTICE = "Draft configuration; clinic doctor must confirm. Not medical advice."


async def get_bmi_scheme(db: AsyncSession) -> BmiSchemeLiteral:
    row = await db.scalar(select(ClinicSetting).where(ClinicSetting.key == _BMI_SETTING_KEY))
    if row and isinstance(row.value, dict):
        scheme = row.value.get("scheme")
        if scheme in ("asia_pacific", "who"):
            return scheme  # type: ignore[return-value]
    return DEFAULT_BMI_SCHEME


def _build_bmi_scheme_response(scheme: BmiSchemeLiteral) -> BmiSchemeResponseSchema:
    return BmiSchemeResponseSchema(
        scheme=scheme,
        schemes=[BmiSchemeOptionSchema.model_validate(item) for item in BMI_SCHEME_DEFINITIONS],
        notice=_BMI_NOTICE,
    )

_DEFAULT_FEES = {"orthopaedics": Decimal("900.00")}


async def get_fee_map(db: AsyncSession) -> dict[str, Decimal]:
    rows = (await db.scalars(select(FeeSetting))).all()
    fee_map = dict(_DEFAULT_FEES)
    for row in rows:
        fee_map[row.department] = Decimal(row.amount)
    return fee_map


@router.get("", response_model=FeeConfigurationSchema)
async def get_fees(
    _user: User = Depends(require_roles("reception", "orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    fee_map = await get_fee_map(db)
    return FeeConfigurationSchema(
        orthopaedics=float(fee_map["orthopaedics"]),
        currency="INR",
    )


@router.put("/{department}", response_model=FeeConfigurationSchema)
async def update_fee(
    department: DepartmentLiteral,
    request: Request,
    payload: UpdateFeeRequest,
    user: User = Depends(require_roles("reception", "admin")),
    db: AsyncSession = Depends(get_db),
):
    dept = await db.scalar(select(DepartmentModel).where(DepartmentModel.id == department))
    if dept is None:
        db.add(
            DepartmentModel(
                id=department,
                name="Orthopaedics",
                is_active=(department == "orthopaedics"),
            )
        )
        await db.flush()

    row = await db.scalar(select(FeeSetting).where(FeeSetting.department == department))
    before = {"amount": float(row.amount)} if row else None
    if row is None:
        row = FeeSetting(department=department, amount=payload.amount, currency=payload.currency)
        db.add(row)
    else:
        row.amount = payload.amount
        row.currency = payload.currency

    await log_audit(
        db,
        user_id=user.id,
        action="UPDATE_FEE_SETTING",
        entity_type="fee_setting",
        entity_id=department,
        request=request,
        before_data=before,
        after_data={"amount": float(payload.amount)},
    )
    await db.commit()

    fee_map = await get_fee_map(db)
    return FeeConfigurationSchema(
        orthopaedics=float(fee_map["orthopaedics"]),
        currency="INR",
    )


@bmi_router.get("", response_model=BmiSchemeResponseSchema)
async def read_bmi_scheme(
    _user: User = Depends(require_roles("reception", "orthopaedics", "admin")),
    db: AsyncSession = Depends(get_db),
):
    scheme = await get_bmi_scheme(db)
    return _build_bmi_scheme_response(scheme)


@bmi_router.put("", response_model=BmiSchemeResponseSchema)
async def update_bmi_scheme(
    request: Request,
    payload: UpdateBmiSchemeRequest,
    user: User = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_db),
):
    row = await db.scalar(select(ClinicSetting).where(ClinicSetting.key == _BMI_SETTING_KEY))
    before = {"scheme": row.value.get("scheme")} if row and isinstance(row.value, dict) else {"scheme": DEFAULT_BMI_SCHEME}
    if row is None:
        row = ClinicSetting(
            key=_BMI_SETTING_KEY,
            value={"scheme": payload.scheme},
            updated_by=user.id,
        )
        db.add(row)
    else:
        row.value = {"scheme": payload.scheme}
        row.updated_by = user.id

    await log_audit(
        db,
        user_id=user.id,
        action="UPDATE_BMI_SCHEME",
        entity_type="settings",
        entity_id=_BMI_SETTING_KEY,
        request=request,
        before_data=before,
        after_data={"scheme": payload.scheme},
    )
    await db.commit()
    return _build_bmi_scheme_response(payload.scheme)


@upload_limits_router.get("")
async def read_upload_limits(
    _user: User = Depends(require_roles("reception", "orthopaedics", "admin")),
):
    settings = get_settings()
    max_bytes = settings.effective_max_upload_bytes
    return {
        "maxUploadBytes": max_bytes,
        "maxUploadMb": round(max_bytes / (1024 * 1024), 2),
        "storageBackend": settings.STORAGE_BACKEND,
    }
