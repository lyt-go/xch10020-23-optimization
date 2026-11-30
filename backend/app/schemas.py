"""通用接口契约；模块字段由领域服务持有，不再为每个模块复制一份模型类。"""
from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class PageResult(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int = 1
    size: int = 20


class ActionResult(BaseModel):
    ok: bool
    message: str
    entry: dict[str, Any] | None = None


class EntryPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    remark: str | None = None


class ActionPayload(BaseModel):
    action: str
    remark: str | None = None
    # 承载力分析提交结果时关联的原位测试记录 id 列表。
    evidence_ids: list[int] | None = None


class EvidenceQueryPayload(BaseModel):
    """承载力分析发起持力层测试凭据检索的条件。"""
    所属项目: str
    测试钻孔: str
    测试类型: str
    深度下限: float
    深度上限: float


class EvidenceReviewPayload(BaseModel):
    """操作员标记已查看的检索候选；为空表示复核本次检索全部候选。"""
    evidence_ids: list[int] | None = None
