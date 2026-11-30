"""承载力分析领域服务：关联持力层可用测试凭据，提交时冻结当时采用的测试。"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store

# 受理（提交结果）之后的状态只允许按冻结快照回取，不再重新检索。
FROZEN_STATUSES = ("已提交", "已复核")
ACTIVE_STATUSES = ("待分析", "分析中")


class BearingCapacityService(BaseModuleService):
    MODULE = "bearing_capacity"
    ENTITY = "分析结果"
    OPERATION_TERM = "开始分析"
    ACTION_HOLD = None
    LIST_FIELDS = ["分析对象", "持力层深度", "承载力特征值", "变形模量", "分析依据", "分析人", "分析日期", "备注说明"]
    REQUIRED_FIELDS = ["分析对象", "持力层深度", "承载力特征值"]
    STATUS_ORDER = ["待分析", "分析中", "已提交", "已复核"]
    ACTION_RULES = {"开始分析": "分析中", "提交结果": "已提交", "复核通过": "已复核"}
    NEGATIVE_ACTIONS = []

    # ---- 凭据检索与复核 ----

    def query_evidence(self, entry_id: int, criteria: dict[str, Any]) -> dict[str, Any]:
        """分析人定位持力层对应测试：发起一次区间检索并生成索引回执。"""
        from app.services import SERVICES  # 延迟导入，规避循环依赖

        with store.edit(self.MODULE):
            entry = store.find(self.MODULE, entry_id)
            if entry is None:
                raise LookupError(f"{self.ENTITY} {entry_id} 不存在或已归档")
            if entry.get("status") in FROZEN_STATUSES:
                raise PermissionError("分析已受理，凭据已冻结，只能按原编号回取记录")

            in_situ = SERVICES["in_situ_test"]
            receipt = in_situ.search_evidence(
                project=criteria.get("所属项目"),
                borehole=criteria.get("测试钻孔"),
                test_type=criteria.get("测试类型"),
                depth_low=float(criteria["深度下限"]),
                depth_high=float(criteria["深度上限"]),
            )
            viewed_ids = set(entry.get("viewed_evidence_ids", []))
            items = []
            for item in receipt["items"]:
                state = "已复核" if item["id"] in viewed_ids else "新增"
                items.append({**item, "review_state": state})

            receipt_no = len(entry.get("evidence_receipts", [])) + 1
            record = {
                "receipt_no": receipt_no,
                "criteria": receipt["criteria"],
                "item_ids": [item["id"] for item in receipt["items"]],
                "items": items,
                "right_boundary_excluded": receipt["right_boundary_excluded"],
                "queried_at": datetime.now().isoformat(timespec="seconds"),
            }
            entry.setdefault("evidence_receipts", []).append(record)
            entry["evidence_criteria"] = receipt["criteria"]
            entry["evidence_viewed_ids"] = sorted(viewed_ids)
            return record

    def review_evidence(self, entry_id: int, evidence_ids: list[int] | None) -> dict[str, Any]:
        """操作员在检索页确认已查看结果：记录复核标记，不追溯到之后的补录。"""
        with store.edit(self.MODULE):
            entry = store.find(self.MODULE, entry_id)
            if entry is None:
                raise LookupError(f"{self.ENTITY} {entry_id} 不存在或已归档")
            if entry.get("status") not in ACTIVE_STATUSES:
                raise PermissionError("分析已受理，凭据已冻结，复核标记不再变化")
            if not entry.get("evidence_receipts"):
                raise PermissionError("尚未检索测试凭据，无结果可复核")

            latest = entry["evidence_receipts"][-1]
            candidate_ids = set(latest["item_ids"])
            if evidence_ids:
                picked = {int(value) for value in evidence_ids if int(value) in candidate_ids}
            else:
                picked = set(candidate_ids)
            if not picked:
                raise ValueError("所选记录不在本次检索候选内，请重新检索后再复核")

            viewed = set(entry.get("viewed_evidence_ids", [])) | picked
            entry["viewed_evidence_ids"] = sorted(viewed)
            entry["evidence_viewed_at"] = datetime.now().isoformat(timespec="seconds")
            # 只更新最新回执的展示状态；后续新补录的记录自然落在集合之外显示「新增」。
            for item in latest["items"]:
                item["review_state"] = "已复核" if item["id"] in viewed else "新增"
            return latest

    def view_evidence(self, entry_id: int) -> dict[str, Any]:
        """按分析编号回取凭据：受理前返回最新索引，受理后返回冻结快照。"""
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            raise LookupError(f"{self.ENTITY} {entry_id} 不存在或已归档")
        if entry.get("evidence_snapshot"):
            return {
                "frozen": True,
                "message": "分析已受理，以下为提交当时采用的测试，不受后续筛选条件或候选变化影响",
                **entry["evidence_snapshot"],
            }
        receipts = entry.get("evidence_receipts", [])
        if not receipts:
            return {
                "frozen": False,
                "message": "尚未检索测试凭据，请先按项目、孔号、试法和深度区间发起检索",
                "criteria": None,
                "items": [],
                "total": 0,
            }
        latest = receipts[-1]
        return {"frozen": False, "message": "分析受理前的最新索引回执", **latest}

    # ---- 提交动作：校验凭据资格并冻结 ----

    def _run_action(
        self,
        entry_id: int,
        action: str,
        evidence_ids: list[int] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        if action == "提交结果":
            return self._submit_with_evidence(entry_id, evidence_ids or [])
        return super()._run_action(entry_id, action)

    def _submit_with_evidence(
        self, entry_id: int, evidence_ids: list[int]
    ) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if entry.get("status") in FROZEN_STATUSES:
            return None, "分析已受理，凭据已冻结，不能重复提交"
        if not entry.get("evidence_receipts"):
            return None, "尚未检索测试凭据，请先按持力层深度区间检索并复核可用测试"
        if not evidence_ids:
            return None, "提交结果时必须关联持力层的可用测试凭据，请在检索回执中勾选"

        latest = entry["evidence_receipts"][-1]
        candidate_ids = {item["id"] for item in latest["items"]}
        unknown = [value for value in evidence_ids if value not in candidate_ids]
        if unknown:
            return None, (
                f"测试记录 {', '.join(map(str, unknown))} 不在本次检索候选内，"
                "请按原项目、孔号、试法与深度区间重新查询"
            )

        selected = [item for item in latest["items"] if item["id"] in evidence_ids]

        # 按仓库当前状态重新校验：检索后若发生补录替代或状态变化，以最新状态为准。
        from app.services import SERVICES
        in_situ = SERVICES["in_situ_test"]
        disqualified: list[str] = []
        for item in selected:
            qualified, reason = in_situ.eligibility(item["id"])
            if not qualified:
                disqualified.append(reason)
        if disqualified:
            detail = "；".join(disqualified)
            criteria = latest["criteria"]
            return None, (
                "选中的测试凭据因补录冲突或状态变化失去资格，请重新查询："
                f"{detail}。检索条件：项目「{criteria['所属项目']}」、孔号「{criteria['测试钻孔']}」、"
                f"试法「{criteria['测试类型']}」、{criteria['区间表达式']}"
            )

        snapshot = {
            "frozen_at": datetime.now().isoformat(timespec="seconds"),
            "criteria": latest["criteria"],
            "items": [{k: item[k] for k in (
                "id", "测试编号", "所属项目", "测试钻孔", "测试类型",
                "测试深度", "测试结果", "操作人", "测试日期",
            )} for item in selected],
            "item_ids": [item["id"] for item in selected],
        }
        entry["evidence_snapshot"] = snapshot
        entry["status"] = "已提交"
        entry["pending"] = False
        entry["abnormal"] = False
        return entry, (
            f"{self.ENTITY}已提交结果，关联 {len(selected)} 条持力层测试凭据并冻结，"
            f"引用范围：{snapshot['criteria']['区间表达式']}"
        )
