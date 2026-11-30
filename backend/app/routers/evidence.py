"""测试凭据路由：原位测试的方法/深度区间检索，以及承载力分析的凭据关联。

与通用资源路由分开注册，承载半开区间、索引回执、复核标记和冻结快照等专用语义。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from app.schemas import EvidenceQueryPayload, EvidenceReviewPayload
from app.services import SERVICES
from app.services.evidence import parse_depth

router = APIRouter(prefix="/api", tags=["测试凭据"])


def _service(module: str):
    service = SERVICES.get(module)
    if service is None:
        raise HTTPException(status_code=404, detail=f"未知业务模块：{module}")
    return service


@router.get("/in_situ_test/evidence/search")
def search_in_situ_evidence(
    所属项目: str = Query(..., alias="所属项目"),
    测试钻孔: str = Query(..., alias="测试钻孔"),
    测试类型: str = Query(..., alias="测试类型"),
    深度下限: str = Query(..., alias="深度下限"),
    深度上限: str = Query(..., alias="深度上限"),
) -> dict[str, Any]:
    """按项目、孔号、试法和左闭右开深度区间检索可引用的原位测试凭据。"""
    try:
        low = parse_depth(深度下限)
        high = parse_depth(深度上限)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if low is None or high is None:
        raise HTTPException(status_code=400, detail="深度下限与深度上限必须填写")
    try:
        return _service("in_situ_test").search_evidence(
            project=所属项目,
            borehole=测试钻孔,
            test_type=测试类型,
            depth_low=low,
            depth_high=high,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/bearing_capacity/{entry_id}/evidence/query")
def query_bearing_evidence(entry_id: int, payload: EvidenceQueryPayload) -> dict[str, Any]:
    """分析人从承载力分析页发起检索，生成带实际引用范围的索引回执。"""
    try:
        return _service("bearing_capacity").query_evidence(entry_id, payload.model_dump())
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (PermissionError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/bearing_capacity/{entry_id}/evidence/review")
def review_bearing_evidence(entry_id: int, payload: EvidenceReviewPayload) -> dict[str, Any]:
    """操作员确认已查看检索结果；补录的新记录不会被追溯标记为已复核。"""
    try:
        return _service("bearing_capacity").review_evidence(entry_id, payload.evidence_ids)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (PermissionError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/bearing_capacity/{entry_id}/evidence")
def get_bearing_evidence(entry_id: int) -> dict[str, Any]:
    """按分析编号回取凭据：受理前返回最新回执，受理后返回提交当时的冻结快照。"""
    try:
        return _service("bearing_capacity").view_evidence(entry_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
