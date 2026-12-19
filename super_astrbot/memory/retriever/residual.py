"""残差金字塔二次召回（RiverMemo 分解阶段，零模型纯函数）。

机制（对齐 VCP 迁移方案 §2-C）：主路按「与查询的相似度」截断后，落选候选里
可能藏着「与已选结果高度相关、但与查询字面不同域」的跨域记忆。把已选结果的
向量均值当作**基准向量**，未选候选对基准的**残差投影**（与基准相似、与查询
不相似的程度）大者，就是被主路漏掉的跨域相关，提权补回。

``residual_score`` 返回 0~1：``sim(cand, baseline) * (1 - sim(cand, query))``——
前者要求与已选簇共振，后者要求不是查询的简单变体（那会被去重逻辑处理）。
"""

from __future__ import annotations

import math
from typing import Sequence

_MIN_ENERGY = 1e-12


def baseline_vector(selected: Sequence[Sequence[float]]) -> list[float]:
    """已选向量的归一化均值（残差基准）。空入参返回空列表。"""
    if not selected:
        return []
    dim = len(selected[0])
    if any(len(vec) != dim for vec in selected):
        return []
    mean = [0.0] * dim
    for vec in selected:
        for index, value in enumerate(vec):
            mean[index] += value
    norm = math.sqrt(sum(value * value for value in mean))
    if norm <= _MIN_ENERGY:
        return []
    return [value / norm for value in mean]


def _cosine(left: Sequence[float], right: Sequence[float]) -> float:
    dot = 0.0
    left_norm = 0.0
    right_norm = 0.0
    for a, b in zip(left, right):
        dot += a * b
        left_norm += a * a
        right_norm += b * b
    if left_norm <= 0.0 or right_norm <= 0.0:
        return 0.0
    return dot / (math.sqrt(left_norm) * math.sqrt(right_norm))


def residual_score(
    query_vec: Sequence[float],
    baseline: Sequence[float],
    cand_vec: Sequence[float],
) -> float:
    """单条候选的残差分（0~1）。任何入参为空返回 0。"""
    if not baseline or not cand_vec or len(baseline) != len(cand_vec):
        return 0.0
    to_baseline = _cosine(cand_vec, baseline)
    if to_baseline <= 0.0:
        return 0.0
    to_query = _cosine(cand_vec, query_vec) if query_vec else 0.0
    return max(0.0, min(1.0, to_baseline * (1.0 - max(0.0, min(1.0, to_query)))))


__all__ = ["baseline_vector", "residual_score"]
