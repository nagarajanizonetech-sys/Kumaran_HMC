import hashlib
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_roles
from app.core.db import get_db
from app.core.errors import AppError
from app.core.ws_manager import ws_manager
from app.models.auth import User
from app.models.extras import ExamCatalogNode, InvestigationCatalogItem, InvestigationRule
from app.schemas.common import PaginatedResponse
from app.schemas.exam_catalog import (
    ExaminationTreeResponse,
    ExamNodeCreateRequest,
    ExamNodeOut,
    ExamNodeUpdateRequest,
    InvestigationCatalogCreateRequest,
    InvestigationCatalogItemOut,
    InvestigationCatalogUpdateRequest,
    InvestigationRuleCreateRequest,
    InvestigationRuleOut,
    InvestigationRuleUpdateRequest,
    InvestigationSuggestionOut,
    InvestigationSuggestionsRequest,
    InvestigationSuggestionsResponse,
    RegionTreeNodeOut,
)
from app.services.audit import log_audit
from app.services.counters import (
    next_exam_node_id,
    next_investigation_catalog_id,
    next_investigation_rule_id,
)
from app.services.investigation_suggestions import (
    CatalogItemInfo,
    RuleInfo,
    match_investigation_suggestions,
)

router = APIRouter(prefix="/catalog", tags=["exam-catalog"])

DRAFT_NOTICE = (
    "Starter orthopaedic examination tree & investigation rules (contentStatus: draft). "
    "Needs review by the clinic's orthopaedic doctor; not medical advice."
)


def _node_out(row: ExamCatalogNode) -> ExamNodeOut:
    return ExamNodeOut(
        id=row.id,
        parent_id=row.parent_id,
        kind=row.kind,  # type: ignore[arg-type]
        code=row.code,
        label=row.label,
        sort_order=row.sort_order,
        is_active=row.is_active,
        applies_to=row.applies_to or {},
        red_flag=row.red_flag,
        content_status=row.content_status,  # type: ignore[arg-type]
        reviewed_by=row.reviewed_by,
        reviewed_at=row.reviewed_at,
    )


def _inv_out(row: InvestigationCatalogItem) -> InvestigationCatalogItemOut:
    return InvestigationCatalogItemOut(
        id=row.id,
        name=row.name,
        modality=row.modality,  # type: ignore[arg-type]
        default_view=row.default_view,
        body_part_code=row.body_part_code,
        is_active=row.is_active,
    )


def _rule_out(row: InvestigationRule) -> InvestigationRuleOut:
    return InvestigationRuleOut(
        id=row.id,
        condition=row.condition or {},
        investigation_id=row.investigation_id,
        priority=row.priority,  # type: ignore[arg-type]
        reason=row.reason,
        sort_order=row.sort_order,
        is_active=row.is_active,
        content_status=row.content_status,  # type: ignore[arg-type]
        reviewed_by=row.reviewed_by,
        reviewed_at=row.reviewed_at,
    )


@router.get("/examination-tree", response_model=ExaminationTreeResponse)
async def get_examination_tree(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_roles("orthopaedics", "admin")),
):
    rows = (
        await db.scalars(
            select(ExamCatalogNode)
            .where(ExamCatalogNode.deleted_at.is_(None), ExamCatalogNode.is_active.is_(True))
            .order_by(ExamCatalogNode.sort_order.asc(), ExamCatalogNode.id.asc())
        )
    ).all()

    sig_src = "|".join(f"{r.id}:{r.updated_at.isoformat() if r.updated_at else ''}:{r.content_status}" for r in rows)
    etag = f'"{hashlib.sha256(sig_src.encode("utf-8")).hexdigest()[:16]}"'
    response.headers["ETag"] = etag
    response.headers["Cache-Control"] = "private, max-age=60"
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=status.HTTP_304_NOT_MODIFIED, headers={"ETag": etag, "Cache-Control": "private, max-age=60"})

    complaint_chips: list[ExamNodeOut] = []
    regions_raw: list[ExamCatalogNode] = []
    locations_by_parent: dict[str, list[ExamNodeOut]] = {}
    problem_types: list[ExamNodeOut] = []
    detail_nodes: list[ExamNodeOut] = []
    has_draft = False

    for r in rows:
        if r.content_status == "draft":
            has_draft = True
        if r.kind == "complaint_chip":
            complaint_chips.append(_node_out(r))
        elif r.kind == "region":
            regions_raw.append(r)
        elif r.kind == "location" and r.parent_id:
            locations_by_parent.setdefault(r.parent_id, []).append(_node_out(r))
        elif r.kind == "problem_type":
            problem_types.append(_node_out(r))
        elif r.kind == "detail":
            detail_nodes.append(_node_out(r))

    regions = [
        RegionTreeNodeOut(
            **_node_out(reg).model_dump(),
            locations=locations_by_parent.get(reg.id, []),
        )
        for reg in regions_raw
    ]

    return ExaminationTreeResponse(
        content_status_notice=DRAFT_NOTICE if has_draft else "Reviewed clinical examination catalog.",
        has_draft_content=has_draft,
        complaint_chips=complaint_chips,
        regions=regions,
        problem_types=problem_types,
        detail_nodes=detail_nodes,
    )


@router.get("/investigations", response_model=PaginatedResponse[InvestigationCatalogItemOut])
async def list_investigations(
    query: str | None = Query(default=None),
    modality: str | None = Query(default=None),
    active_only: bool = Query(default=True, alias="activeOnly"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200, alias="pageSize"),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_roles("orthopaedics", "admin")),
):
    stmt = select(InvestigationCatalogItem).where(InvestigationCatalogItem.deleted_at.is_(None))
    if active_only:
        stmt = stmt.where(InvestigationCatalogItem.is_active.is_(True))
    if modality and modality.strip():
        stmt = stmt.where(InvestigationCatalogItem.modality == modality.strip())
    if query and query.strip():
        pattern = f"%{query.strip()}%"
        stmt = stmt.where(
            or_(
                InvestigationCatalogItem.name.ilike(pattern),
                InvestigationCatalogItem.default_view.ilike(pattern),
                InvestigationCatalogItem.modality.ilike(pattern),
            )
        )

    total = int(await db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = (
        await db.scalars(
            stmt.order_by(InvestigationCatalogItem.modality.asc(), InvestigationCatalogItem.name.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()

    return PaginatedResponse(
        items=[_inv_out(r) for r in rows],
        page=page,
        page_size=page_size,
        total=total,
    )


@router.post("/investigation-suggestions", response_model=InvestigationSuggestionsResponse)
async def suggest_investigations(
    payload: InvestigationSuggestionsRequest,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_roles("orthopaedics", "admin")),
):
    inv_rows = (
        await db.scalars(
            select(InvestigationCatalogItem).where(
                InvestigationCatalogItem.deleted_at.is_(None),
                InvestigationCatalogItem.is_active.is_(True),
            )
        )
    ).all()
    catalog_by_id = {
        r.id: CatalogItemInfo(
            id=r.id,
            name=r.name,
            modality=r.modality,
            default_view=r.default_view,
            body_part_code=r.body_part_code,
        )
        for r in inv_rows
    }

    rule_rows = (
        await db.scalars(
            select(InvestigationRule)
            .where(InvestigationRule.deleted_at.is_(None), InvestigationRule.is_active.is_(True))
            .order_by(InvestigationRule.sort_order.asc(), InvestigationRule.id.asc())
        )
    ).all()
    rules = [
        RuleInfo(
            id=r.id,
            condition=r.condition or {},
            investigation_id=r.investigation_id,
            priority=r.priority,
            reason=r.reason,
            sort_order=r.sort_order,
        )
        for r in rule_rows
    ]

    region_rows = (
        await db.scalars(
            select(ExamCatalogNode).where(
                ExamCatalogNode.kind == "region",
                ExamCatalogNode.deleted_at.is_(None),
            )
        )
    ).all()
    region_labels = {r.code.lower(): r.label for r in region_rows}

    findings_dicts = [f.model_dump(by_alias=True) for f in payload.findings]
    matched = match_investigation_suggestions(findings_dicts, rules, catalog_by_id, region_labels)
    return InvestigationSuggestionsResponse(
        suggestions=[InvestigationSuggestionOut.model_validate(item) for item in matched],
    )


# ---------------------------------------------------------------------------
# Admin-only management endpoints
# ---------------------------------------------------------------------------


@router.post("/examination-nodes", response_model=ExamNodeOut, status_code=status.HTTP_201_CREATED)
async def create_exam_node(
    payload: ExamNodeCreateRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_roles("admin")),
):
    if payload.parent_id:
        parent = await db.scalar(
            select(ExamCatalogNode).where(ExamCatalogNode.id == payload.parent_id, ExamCatalogNode.deleted_at.is_(None))
        )
        if parent is None:
            raise AppError("Parent examination node not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")

    node_id = await next_exam_node_id(db)
    node = ExamCatalogNode(
        id=node_id,
        parent_id=payload.parent_id,
        kind=payload.kind,
        code=payload.code.strip(),
        label=payload.label.strip(),
        sort_order=payload.sort_order,
        is_active=payload.is_active,
        applies_to=payload.applies_to,
        red_flag=payload.red_flag,
        content_status="draft",
    )
    db.add(node)
    await db.flush()
    out = _node_out(node)
    await log_audit(
        db,
        user_id=user.id,
        action="CREATE_EXAM_NODE",
        entity_type="exam_catalog_node",
        entity_id=node.id,
        request=request,
        after_data=out.model_dump(by_alias=True, mode="json"),
        summary=f"Created exam node {node.code} ({node.kind})",
    )
    await db.commit()
    await ws_manager.broadcast("catalog.updated", {"kind": "exam_node", "id": node.id})
    return out


@router.put("/examination-nodes/{node_id}", response_model=ExamNodeOut)
async def update_exam_node(
    node_id: str,
    payload: ExamNodeUpdateRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_roles("admin")),
):
    node = await db.scalar(
        select(ExamCatalogNode).where(ExamCatalogNode.id == node_id, ExamCatalogNode.deleted_at.is_(None))
    )
    if node is None:
        raise AppError("Examination node not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")

    before = _node_out(node).model_dump(by_alias=True, mode="json")
    for field in ("parent_id", "code", "label", "sort_order", "is_active", "applies_to", "red_flag"):
        val = getattr(payload, field)
        if val is not None:
            setattr(node, field, val.strip() if isinstance(val, str) else val)

    await db.flush()
    out = _node_out(node)
    await log_audit(
        db,
        user_id=user.id,
        action="UPDATE_EXAM_NODE",
        entity_type="exam_catalog_node",
        entity_id=node.id,
        request=request,
        before_data=before,
        after_data=out.model_dump(by_alias=True, mode="json"),
        summary=f"Updated exam node {node.code}",
    )
    await db.commit()
    await ws_manager.broadcast("catalog.updated", {"kind": "exam_node", "id": node.id})
    return out


@router.delete("/examination-nodes/{node_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_exam_node(
    node_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_roles("admin")),
):
    node = await db.scalar(
        select(ExamCatalogNode).where(ExamCatalogNode.id == node_id, ExamCatalogNode.deleted_at.is_(None))
    )
    if node is None:
        raise AppError("Examination node not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")

    before = _node_out(node).model_dump(by_alias=True, mode="json")
    node.deleted_at = datetime.now(UTC)
    node.is_active = False
    await log_audit(
        db,
        user_id=user.id,
        action="DELETE_EXAM_NODE",
        entity_type="exam_catalog_node",
        entity_id=node.id,
        request=request,
        before_data=before,
        summary=f"Deleted exam node {node.code}",
    )
    await db.commit()
    await ws_manager.broadcast("catalog.updated", {"kind": "exam_node", "id": node.id})
    return None


@router.post("/examination-nodes/{node_id}/review", response_model=ExamNodeOut)
async def mark_exam_node_reviewed(
    node_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_roles("admin")),
):
    node = await db.scalar(
        select(ExamCatalogNode).where(ExamCatalogNode.id == node_id, ExamCatalogNode.deleted_at.is_(None))
    )
    if node is None:
        raise AppError("Examination node not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")

    node.content_status = "reviewed"
    node.reviewed_by = user.id
    node.reviewed_at = datetime.now(UTC)
    await db.flush()
    out = _node_out(node)
    await log_audit(
        db,
        user_id=user.id,
        action="REVIEW_EXAM_NODE",
        entity_type="exam_catalog_node",
        entity_id=node.id,
        request=request,
        after_data=out.model_dump(by_alias=True, mode="json"),
        summary=f"Marked exam node {node.code} as reviewed",
    )
    await db.commit()
    await ws_manager.broadcast("catalog.updated", {"kind": "exam_node", "id": node.id})
    return out


@router.post("/investigations", response_model=InvestigationCatalogItemOut, status_code=status.HTTP_201_CREATED)
async def create_investigation_item(
    payload: InvestigationCatalogCreateRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_roles("admin")),
):
    item_id = await next_investigation_catalog_id(db)
    item = InvestigationCatalogItem(
        id=item_id,
        name=payload.name.strip(),
        modality=payload.modality,
        default_view=payload.default_view.strip(),
        body_part_code=payload.body_part_code,
        is_active=payload.is_active,
    )
    db.add(item)
    await db.flush()
    out = _inv_out(item)
    await log_audit(
        db,
        user_id=user.id,
        action="CREATE_INVESTIGATION_ITEM",
        entity_type="investigation_catalog",
        entity_id=item.id,
        request=request,
        after_data=out.model_dump(by_alias=True, mode="json"),
        summary=f"Added investigation {item.name} ({item.modality})",
    )
    await db.commit()
    await ws_manager.broadcast("catalog.updated", {"kind": "investigation", "id": item.id})
    return out


@router.put("/investigations/{item_id}", response_model=InvestigationCatalogItemOut)
async def update_investigation_item(
    item_id: str,
    payload: InvestigationCatalogUpdateRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_roles("admin")),
):
    item = await db.scalar(
        select(InvestigationCatalogItem).where(
            InvestigationCatalogItem.id == item_id,
            InvestigationCatalogItem.deleted_at.is_(None),
        )
    )
    if item is None:
        raise AppError("Investigation item not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")

    before = _inv_out(item).model_dump(by_alias=True, mode="json")
    for field in ("name", "modality", "default_view", "body_part_code", "is_active"):
        val = getattr(payload, field)
        if val is not None:
            setattr(item, field, val.strip() if isinstance(val, str) else val)

    await db.flush()
    out = _inv_out(item)
    await log_audit(
        db,
        user_id=user.id,
        action="UPDATE_INVESTIGATION_ITEM",
        entity_type="investigation_catalog",
        entity_id=item.id,
        request=request,
        before_data=before,
        after_data=out.model_dump(by_alias=True, mode="json"),
        summary=f"Updated investigation {item.name}",
    )
    await db.commit()
    await ws_manager.broadcast("catalog.updated", {"kind": "investigation", "id": item.id})
    return out


@router.delete("/investigations/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_investigation_item(
    item_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_roles("admin")),
):
    item = await db.scalar(
        select(InvestigationCatalogItem).where(
            InvestigationCatalogItem.id == item_id,
            InvestigationCatalogItem.deleted_at.is_(None),
        )
    )
    if item is None:
        raise AppError("Investigation item not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")

    before = _inv_out(item).model_dump(by_alias=True, mode="json")
    item.deleted_at = datetime.now(UTC)
    item.is_active = False
    await log_audit(
        db,
        user_id=user.id,
        action="DELETE_INVESTIGATION_ITEM",
        entity_type="investigation_catalog",
        entity_id=item.id,
        request=request,
        before_data=before,
        summary=f"Deleted investigation {item.name}",
    )
    await db.commit()
    await ws_manager.broadcast("catalog.updated", {"kind": "investigation", "id": item.id})
    return None


@router.get("/investigation-rules", response_model=list[InvestigationRuleOut])
async def list_investigation_rules(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_roles("admin")),
):
    rows = (
        await db.scalars(
            select(InvestigationRule)
            .where(InvestigationRule.deleted_at.is_(None))
            .order_by(InvestigationRule.sort_order.asc(), InvestigationRule.id.asc())
        )
    ).all()
    return [_rule_out(r) for r in rows]


@router.post("/investigation-rules", response_model=InvestigationRuleOut, status_code=status.HTTP_201_CREATED)
async def create_investigation_rule(
    payload: InvestigationRuleCreateRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_roles("admin")),
):
    inv = await db.scalar(
        select(InvestigationCatalogItem).where(
            InvestigationCatalogItem.id == payload.investigation_id,
            InvestigationCatalogItem.deleted_at.is_(None),
        )
    )
    if inv is None:
        raise AppError("Investigation catalog item not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")

    rule_id = await next_investigation_rule_id(db)
    rule = InvestigationRule(
        id=rule_id,
        condition=payload.condition,
        investigation_id=payload.investigation_id,
        priority=payload.priority,
        reason=payload.reason.strip(),
        sort_order=payload.sort_order,
        is_active=payload.is_active,
        content_status="draft",
    )
    db.add(rule)
    await db.flush()
    out = _rule_out(rule)
    await log_audit(
        db,
        user_id=user.id,
        action="CREATE_INVESTIGATION_RULE",
        entity_type="investigation_rule",
        entity_id=rule.id,
        request=request,
        after_data=out.model_dump(by_alias=True, mode="json"),
        summary=f"Created investigation rule {rule.id}",
    )
    await db.commit()
    await ws_manager.broadcast("catalog.updated", {"kind": "investigation_rule", "id": rule.id})
    return out


@router.put("/investigation-rules/{rule_id}", response_model=InvestigationRuleOut)
async def update_investigation_rule(
    rule_id: str,
    payload: InvestigationRuleUpdateRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_roles("admin")),
):
    rule = await db.scalar(
        select(InvestigationRule).where(InvestigationRule.id == rule_id, InvestigationRule.deleted_at.is_(None))
    )
    if rule is None:
        raise AppError("Investigation rule not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")

    before = _rule_out(rule).model_dump(by_alias=True, mode="json")
    for field in ("condition", "investigation_id", "priority", "reason", "sort_order", "is_active"):
        val = getattr(payload, field)
        if val is not None:
            setattr(rule, field, val.strip() if isinstance(val, str) else val)

    await db.flush()
    out = _rule_out(rule)
    await log_audit(
        db,
        user_id=user.id,
        action="UPDATE_INVESTIGATION_RULE",
        entity_type="investigation_rule",
        entity_id=rule.id,
        request=request,
        before_data=before,
        after_data=out.model_dump(by_alias=True, mode="json"),
        summary=f"Updated investigation rule {rule.id}",
    )
    await db.commit()
    await ws_manager.broadcast("catalog.updated", {"kind": "investigation_rule", "id": rule.id})
    return out


@router.delete("/investigation-rules/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_investigation_rule(
    rule_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_roles("admin")),
):
    rule = await db.scalar(
        select(InvestigationRule).where(InvestigationRule.id == rule_id, InvestigationRule.deleted_at.is_(None))
    )
    if rule is None:
        raise AppError("Investigation rule not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")

    before = _rule_out(rule).model_dump(by_alias=True, mode="json")
    rule.deleted_at = datetime.now(UTC)
    rule.is_active = False
    await log_audit(
        db,
        user_id=user.id,
        action="DELETE_INVESTIGATION_RULE",
        entity_type="investigation_rule",
        entity_id=rule.id,
        request=request,
        before_data=before,
        summary=f"Deleted investigation rule {rule.id}",
    )
    await db.commit()
    await ws_manager.broadcast("catalog.updated", {"kind": "investigation_rule", "id": rule.id})
    return None


@router.post("/investigation-rules/{rule_id}/review", response_model=InvestigationRuleOut)
async def mark_investigation_rule_reviewed(
    rule_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_roles("admin")),
):
    rule = await db.scalar(
        select(InvestigationRule).where(InvestigationRule.id == rule_id, InvestigationRule.deleted_at.is_(None))
    )
    if rule is None:
        raise AppError("Investigation rule not found.", status.HTTP_404_NOT_FOUND, "NOT_FOUND")

    rule.content_status = "reviewed"
    rule.reviewed_by = user.id
    rule.reviewed_at = datetime.now(UTC)
    await db.flush()
    out = _rule_out(rule)
    await log_audit(
        db,
        user_id=user.id,
        action="REVIEW_INVESTIGATION_RULE",
        entity_type="investigation_rule",
        entity_id=rule.id,
        request=request,
        after_data=out.model_dump(by_alias=True, mode="json"),
        summary=f"Marked investigation rule {rule.id} as reviewed",
    )
    await db.commit()
    await ws_manager.broadcast("catalog.updated", {"kind": "investigation_rule", "id": rule.id})
    return out
