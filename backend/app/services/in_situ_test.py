"""原位测试领域服务：测试方法与深度区间的精确检索、补录冲突标记。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.evidence import interval_text, parse_depth
from app.store import store

# 可作为承载力凭据的测试记录状态：数据已记录且未被标记异常。
EVIDENCE_STATUS = "已记录"
SUPERSEDED_FIELD = "被替代编号"


class InSituTestService(BaseModuleService):
    MODULE = "in_situ_test"
    ENTITY = "测试记录"
    OPERATION_TERM = "开始测试"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "测试编号", "所属项目", "测试钻孔", "测试类型", "测试深度",
        "测试结果", "操作人", "测试日期", "备注说明",
    ]
    REQUIRED_FIELDS = ["测试编号", "所属项目", "测试钻孔", "测试类型"]
    STATUS_ORDER = ["待测试", "已测试", "已记录", "异常数据"]
    ACTION_RULES = {"开始测试": "已测试", "记录数据": "已记录", "标记异常": "异常数据"}
    NEGATIVE_ACTIONS = []

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        with store.edit(self.MODULE):
            entry, missing = self._create_entry(values)
            if entry is not None:
                self._mark_conflicts(entry)
            return entry, missing

    def _mark_conflicts(self, entry: dict[str, Any]) -> None:
        """补录同项目、同孔号、同试法、同深度的测试时，原记录失去凭据资格。

        后补录的记录保留可用资格；旧记录通过 ``被替代编号`` 指向新编号，
        后续区间检索会在回执里给出具体深度和试法，供重新查询。
        """
        try:
            depth = parse_depth(entry.get("测试深度"))
        except ValueError:
            # 深度无法解析时不参与同深度冲突判定，区间检索同样会跳过该记录。
            return
        for row in store.rows(self.MODULE):
            if row["id"] == entry["id"]:
                continue
            if (
                str(row.get("所属项目", "")).strip() == str(entry.get("所属项目", "")).strip()
                and str(row.get("测试钻孔", "")).strip() == str(entry.get("测试钻孔", "")).strip()
                and str(row.get("测试类型", "")).strip() == str(entry.get("测试类型", "")).strip()
            ):
                try:
                    row_depth = parse_depth(row.get("测试深度"))
                except ValueError:
                    row_depth = None
                if row_depth is not None and depth is not None and row_depth == depth:
                    row[SUPERSEDED_FIELD] = str(entry.get("测试编号", ""))

    def search_evidence(
        self,
        *,
        project: str | None,
        borehole: str | None,
        test_type: str | None,
        depth_low: float,
        depth_high: float,
    ) -> dict[str, Any]:
        """按项目、孔号、试法和半开深度区间检索可引用的测试凭据。

        区间为左闭右开 ``[depth_low, depth_high)``：下限命中，右端点不命中。
        同孔号但项目不同、或测试方法不同的记录不会冒充证据。
        """
        if depth_low >= depth_high:
            raise ValueError("深度区间下限必须小于上限（区间左闭右开，右端点不命中）")
        criteria = {
            "所属项目": (project or "").strip(),
            "测试钻孔": (borehole or "").strip(),
            "测试类型": (test_type or "").strip(),
            "深度下限": depth_low,
            "深度上限": depth_high,
            "区间表达式": interval_text(depth_low, depth_high),
        }

        matches: list[dict[str, Any]] = []
        boundary_hits: list[dict[str, Any]] = []
        for row in store.rows(self.MODULE):
            if not self._identity_match(row, criteria):
                continue
            depth = self._row_depth(row)
            if depth is None:
                continue
            if depth_low <= depth < depth_high:
                matches.append(self._receipt_item(row, depth, criteria))
            elif depth == depth_high:
                # 右端点不命中，但单独回执，解释为什么 10.00 m 没被选中。
                boundary_hits.append({
                    "测试编号": row.get("测试编号"),
                    "测试深度": depth,
                    "说明": "等于区间右端点，左闭右开区间不纳入",
                })
        return {
            "criteria": criteria,
            "items": matches,
            "total": len(matches),
            "right_boundary_excluded": boundary_hits,
        }

    @staticmethod
    def _identity_match(row: dict[str, Any], criteria: dict[str, Any]) -> bool:
        for field in ("所属项目", "测试钻孔", "测试类型"):
            expected = criteria[field]
            if expected and str(row.get(field, "")).strip() != expected:
                return False
        return True

    @staticmethod
    def _row_depth(row: dict[str, Any]) -> float | None:
        try:
            return parse_depth(row.get("测试深度"))
        except ValueError:
            return None

    def _receipt_item(
        self, row: dict[str, Any], depth: float, criteria: dict[str, Any]
    ) -> dict[str, Any]:
        superseded_by = str(row.get(SUPERSEDED_FIELD, "")).strip()
        qualified = row.get("status") == EVIDENCE_STATUS and not superseded_by
        reason = self._ineligible_reason(row, superseded_by)
        return {
            "id": row["id"],
            "测试编号": row.get("测试编号"),
            "所属项目": row.get("所属项目"),
            "测试钻孔": row.get("测试钻孔"),
            "测试类型": row.get("测试类型"),
            "测试深度": depth,
            "测试结果": row.get("测试结果"),
            "操作人": row.get("操作人"),
            "测试日期": row.get("测试日期"),
            "status": row.get("status"),
            "qualified": qualified,
            "ineligible_reason": reason,
        }

    def eligibility(self, row_id: int) -> tuple[bool, str]:
        """按仓库当前状态判定记录是否仍可作为凭据（提交前的最终复核）。"""
        row = store.find(self.MODULE, row_id)
        if row is None:
            return False, f"测试记录 {row_id} 不存在或已归档，请重新查询"
        superseded_by = str(row.get(SUPERSEDED_FIELD, "")).strip()
        reason = self._ineligible_reason(row, superseded_by)
        return not reason, reason

    @staticmethod
    def _ineligible_reason(row: dict[str, Any], superseded_by: str) -> str:
        """给出失去凭据资格的具体深度与试法，供重新查询。"""
        if superseded_by:
            return (
                f"深度 {row.get('测试深度')} m、试法「{row.get('测试类型')}」的记录已被补录记录"
                f" {superseded_by} 替代，请按原项目、孔号、试法与深度区间重新查询"
            )
        status = row.get("status")
        if status == "异常数据":
            return f"深度 {row.get('测试深度')} m、试法「{row.get('测试类型')}」的记录已标记异常，不可作为凭据"
        if status != EVIDENCE_STATUS:
            return f"深度 {row.get('测试深度')} m、试法「{row.get('测试类型')}」的记录状态为{status}，数据尚未记录"
        return ""
