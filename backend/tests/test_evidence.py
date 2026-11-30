"""测试凭据检索与承载力分析关联的领域测试。

覆盖：
- 左闭右开深度区间（右端点不命中、临界深度不被相邻区间反复命中）；
- 同孔号跨项目、不同测试方法不得冒充凭据；
- 索引回执区分已复核与补录新增，补录不会被追溯成已复核；
- 补录冲突使已选证据失去资格，提示具体深度与试法；
- 提交时冻结当时采用的测试，之后按原编号回取仍说明当时依据。
"""
from __future__ import annotations

import os
import tempfile
import unittest

_tmp = tempfile.mkdtemp(prefix="workbench-test-")
os.environ["WORKBENCH_DB"] = os.path.join(_tmp, "test.sqlite3")

from app.services import SERVICES  # noqa: E402
from app.store import store  # noqa: E402

in_situ = SERVICES["in_situ_test"]
bearing = SERVICES["bearing_capacity"]

PROJECT = "PROJ-A"
BOREHOLE = "ZK-A"
CPT = "静力触探"
ANALYSIS_ID = 1


def search(low: float, high: float, *, project: str = PROJECT, borehole: str = BOREHOLE,
           test_type: str = CPT) -> dict:
    return in_situ.search_evidence(
        project=project, borehole=borehole, test_type=test_type,
        depth_low=low, depth_high=high,
    )


class StoreTestCase(unittest.TestCase):
    """每个用例前把内存仓库复位成种子数据，避免补录记录跨用例污染。"""

    def setUp(self) -> None:
        store.reset()


class DepthIntervalSearchTests(StoreTestCase):
    def test_half_open_interval_selects_only_8m(self):
        receipt = search(8.0, 10.0)
        depths = [item["测试深度"] for item in receipt["items"]]
        # 7.99 低于下限，10.00 是右端点不命中，区间内只有 8.00。
        self.assertEqual(depths, [8.0])
        self.assertEqual(receipt["total"], 1)
        excluded = {item["测试编号"] for item in receipt["right_boundary_excluded"]}
        self.assertIn("IN_S-0003", excluded)
        self.assertEqual(
            receipt["criteria"]["区间表达式"], "8 m ≤ 测试深度 < 10 m"
        )

    def test_adjacent_interval_does_not_repeat_critical_depth(self):
        # 上一层位区间 6~8（右开）不能再把 8.00 选走。
        upper = search(6.0, 8.0)
        self.assertEqual([item["测试深度"] for item in upper["items"]], [7.99])
        lower = search(8.0, 10.0)
        self.assertEqual([item["测试深度"] for item in lower["items"]], [8.0])

    def test_same_borehole_other_project_excluded(self):
        receipt = search(8.0, 10.0)
        numbers = {item["测试编号"] for item in receipt["items"]}
        self.assertNotIn("IN_S-0004", numbers)  # PROJ-B 的同孔号 8.00
        # 放宽到另一项目检索时才能看到该项目自己的记录。
        other = search(8.0, 10.0, project="PROJ-B")
        self.assertEqual({item["测试编号"] for item in other["items"]}, {"IN_S-0004"})

    def test_different_test_method_excluded(self):
        receipt = search(8.0, 10.0)
        numbers = {item["测试编号"] for item in receipt["items"]}
        self.assertNotIn("IN_S-0005", numbers)  # 同孔同深的标准贯入
        spt = search(8.0, 10.0, test_type="标准贯入")
        self.assertEqual({item["测试编号"] for item in spt["items"]}, {"IN_S-0005"})

    def test_invalid_interval_rejected(self):
        with self.assertRaises(ValueError):
            search(10.0, 8.0)
        with self.assertRaises(ValueError):
            search(8.0, 8.0)

    def test_non_numeric_depth_is_ignored_not_crash(self):
        entry, missing = in_situ.create_entry({
            "测试编号": "IN_S-BAD", "所属项目": PROJECT, "测试钻孔": BOREHOLE,
            "测试类型": CPT, "测试深度": "不是数字",
        })
        self.assertIsNotNone(entry)
        receipt = search(8.0, 10.0)
        self.assertNotIn("IN_S-BAD", {item["测试编号"] for item in receipt["items"]})


class EvidenceReceiptAndReviewTests(StoreTestCase):
    def test_receipt_shows_new_supplement_without_marking_reviewed(self):
        # 分析 1 首次检索 8~10，只命中 8.00（记录 id=2）。
        receipt = bearing.query_evidence(ANALYSIS_ID, {
            "所属项目": PROJECT, "测试钻孔": BOREHOLE, "测试类型": CPT,
            "深度下限": 8.0, "深度上限": 10.0,
        })
        self.assertEqual([item["id"] for item in receipt["items"]], [2])
        self.assertEqual(receipt["items"][0]["review_state"], "新增")

        # 操作员查看结果并复核该页候选。
        reviewed = bearing.review_evidence(ANALYSIS_ID, [2])
        self.assertEqual(reviewed["items"][0]["review_state"], "已复核")

        # 测试人员随后补录 9.25 m，符合区间。
        created, missing = in_situ.create_entry({
            "测试编号": "IN_S-0007", "所属项目": PROJECT, "测试钻孔": BOREHOLE,
            "测试类型": CPT, "测试深度": 9.25, "测试结果": "qc=2.7MPa",
            "操作人": "测试员戊", "测试日期": "2026-09-06",
        })
        self.assertEqual(missing, [])
        in_situ.run_action(created["id"], "开始测试")
        in_situ.run_action(created["id"], "记录数据")

        # 分析尚未受理：再次检索的回执包含新记录和实际引用范围，
        # 新补录显示「新增」，不能冒充操作员已复核。
        again = bearing.query_evidence(ANALYSIS_ID, {
            "所属项目": PROJECT, "测试钻孔": BOREHOLE, "测试类型": CPT,
            "深度下限": 8.0, "深度上限": 10.0,
        })
        states = {item["测试编号"]: item["review_state"] for item in again["items"]}
        self.assertEqual(set(states), {"IN_S-0002", "IN_S-0007"})
        self.assertEqual(states["IN_S-0002"], "已复核")
        self.assertEqual(states["IN_S-0007"], "新增")
        self.assertEqual(again["criteria"]["区间表达式"], "8 m ≤ 测试深度 < 10 m")

    def test_review_requires_prior_query(self):
        # 分析 2 从未检索，直接复核应被拒绝。
        with self.assertRaises(PermissionError):
            bearing.review_evidence(2, [1])


class ConflictAndFreezeTests(StoreTestCase):
    def _prepare_conflicted_analysis(self) -> tuple[int, int]:
        analysis_id = self._new_analysis()
        bearing.query_evidence(analysis_id, {
            "所属项目": PROJECT, "测试钻孔": BOREHOLE, "测试类型": CPT,
            "深度下限": 8.0, "深度上限": 10.0,
        })
        bearing.review_evidence(analysis_id, None)

        # 补录一条同深度同试法的 8.00 m 记录，原 8.00 记录被替代。
        created, _ = in_situ.create_entry({
            "测试编号": "IN_S-DUP8", "所属项目": PROJECT, "测试钻孔": BOREHOLE,
            "测试类型": CPT, "测试深度": 8.0, "测试结果": "qc=2.5MPa",
            "操作人": "测试员戊", "测试日期": "2026-09-07",
        })
        in_situ.run_action(created["id"], "开始测试")
        in_situ.run_action(created["id"], "记录数据")
        old = store.find("in_situ_test", 2)
        self.assertEqual(old["被替代编号"], "IN_S-DUP8")

        receipt = bearing.query_evidence(analysis_id, {
            "所属项目": PROJECT, "测试钻孔": BOREHOLE, "测试类型": CPT,
            "深度下限": 8.0, "深度上限": 10.0,
        })
        target = next(item for item in receipt["items"] if item["id"] == 2)
        self.assertFalse(target["qualified"])
        self.assertIn("8.0", target["ineligible_reason"])
        self.assertIn(CPT, target["ineligible_reason"])

        # 用失去资格的旧记录提交，必须被拒绝并给出深度、试法和重新查询条件。
        entry, message = bearing.run_action(analysis_id, "提交结果", [2])
        self.assertIsNone(entry)
        self.assertIn("失去资格", message)
        self.assertIn("8.0", message)
        self.assertIn(CPT, message)
        self.assertIn("8 m ≤ 测试深度 < 10 m", message)

        # 改用新补录的合格记录提交成功。
        entry, message = bearing.run_action(
            analysis_id, "提交结果", [created["id"]]
        )
        self.assertIsNotNone(entry)
        self.assertEqual(entry["status"], "已提交")
        self.assertIn("冻结", message)
        return analysis_id, created["id"]

    def test_supplement_conflict_disqualifies_selected_evidence(self):
        self._prepare_conflicted_analysis()

    def test_frozen_analysis_returns_original_evidence_by_id(self):
        analysis_id, evidence_id = self._prepare_conflicted_analysis()

        # 受理后再补录同深度记录，制造候选变化。
        newer, _ = in_situ.create_entry({
            "测试编号": "IN_S-DUP8-2", "所属项目": PROJECT, "测试钻孔": BOREHOLE,
            "测试类型": CPT, "测试深度": 8.0, "测试结果": "qc=2.6MPa",
            "操作人": "测试员戊", "测试日期": "2026-09-08",
        })
        in_situ.run_action(newer["id"], "开始测试")
        in_situ.run_action(newer["id"], "记录数据")

        # 按原分析编号回取：仍是提交当时冻结的那条，不随候选变化。
        view = bearing.view_evidence(analysis_id)
        self.assertTrue(view["frozen"])
        self.assertEqual(view["item_ids"], [evidence_id])
        self.assertEqual(view["items"][0]["测试编号"], "IN_S-DUP8")

        # 受理后不允许再检索或复核。
        with self.assertRaises(PermissionError):
            bearing.query_evidence(analysis_id, {
                "所属项目": PROJECT, "测试钻孔": BOREHOLE, "测试类型": CPT,
                "深度下限": 8.0, "深度上限": 10.0,
            })
        with self.assertRaises(PermissionError):
            bearing.review_evidence(analysis_id, None)

    def test_submit_requires_evidence_selection(self):
        analysis_id = self._new_analysis()
        # 未检索先提交。
        entry, message = bearing.run_action(analysis_id, "提交结果", [2])
        self.assertIsNone(entry)
        self.assertIn("尚未检索", message)

        bearing.query_evidence(analysis_id, {
            "所属项目": PROJECT, "测试钻孔": BOREHOLE, "测试类型": CPT,
            "深度下限": 8.0, "深度上限": 10.0,
        })
        # 检索了但没勾选凭据。
        entry, message = bearing.run_action(analysis_id, "提交结果", [])
        self.assertIsNone(entry)
        self.assertIn("必须关联", message)
        # 勾选了区间外的记录。
        entry, message = bearing.run_action(analysis_id, "提交结果", [999])
        self.assertIsNone(entry)
        self.assertIn("不在本次检索候选内", message)

    def test_conflict_after_last_query_still_blocks_submission(self):
        analysis_id = self._new_analysis()
        bearing.query_evidence(analysis_id, {
            "所属项目": PROJECT, "测试钻孔": BOREHOLE, "测试类型": CPT,
            "深度下限": 8.0, "深度上限": 10.0,
        })
        # 不重新检索，直接补录同深度记录后提交：提交时必须按最新状态拦截。
        created, _ = in_situ.create_entry({
            "测试编号": "IN_S-LATE", "所属项目": PROJECT, "测试钻孔": BOREHOLE,
            "测试类型": CPT, "测试深度": 8.0, "测试结果": "qc=2.6MPa",
            "操作人": "测试员戊", "测试日期": "2026-09-09",
        })
        in_situ.run_action(created["id"], "开始测试")
        in_situ.run_action(created["id"], "记录数据")
        entry, message = bearing.run_action(analysis_id, "提交结果", [2])
        self.assertIsNone(entry)
        self.assertIn("失去资格", message)
        self.assertIn("8.0", message)
        self.assertIn(CPT, message)

    @staticmethod
    def _new_analysis() -> int:
        entry, _ = bearing.create_entry({
            "分析对象": "PROJ-A / ZK-A 复核用分析",
            "持力层深度": "8.00-10.00m",
            "承载力特征值": "180kPa",
        })
        bearing.run_action(entry["id"], "开始分析")
        return entry["id"]


if __name__ == "__main__":
    unittest.main(verbosity=2)
