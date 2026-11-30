"""测试凭据检索共享逻辑：深度半开区间判定与深度格式化。

区间统一采用左闭右开 ``[下限, 上限)``，右端点不命中，避免临界深度附近的记录
在相邻层位区间里被反复命中。
"""
from __future__ import annotations

from typing import Any


def parse_depth(value: Any) -> float | None:
    """把接口入参或记录字段解析成米制深度；空值返回 None，非法数字抛 ValueError。"""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        return float(text)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"深度「{text}」不是有效数字") from exc


def format_depth(value: float) -> str:
    """把浮点深度格式化成不带多余 0 的字符串，便于回执与提示语展示。"""
    return f"{value:.6f}".rstrip("0").rstrip(".")


def interval_text(low: float, high: float) -> str:
    return f"{format_depth(low)} m ≤ 测试深度 < {format_depth(high)} m"
