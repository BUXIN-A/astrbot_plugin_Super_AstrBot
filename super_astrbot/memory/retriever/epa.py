"""EPA 风格的「向量重力扭曲」（RiverMemo 感应阶段，零模型纯函数）。

机制（对齐 VCP 迁移方案 §2-A）：余弦相似度只看「字面近邻」，与查询只差一个
投影角的低相似候选可能恰恰是跨域共振的那条。这里对每个候选计算它与查询的
**投影分布熵**：把候选向量与查询逐维乘积取绝对值、归一化为分布——

- 分布越「尖」（能量集中在少数维度）→ 候选与查询的共振越结构化，逻辑深度高；
- 分布越「平」（能量摊薄在所有维度）→ 越像泛化噪声。

返回 0~1 的共振权重，由向量检索路以小系数叠加到相似度上，
让高逻辑深度的低相似候选有机会浮上来，而不动摇字面近邻的榜首。
"""

from __future__ import annotations

import math
from typing import Sequence

_MIN_ENERGY = 1e-12


def epa_weight(query_vec: Sequence[float], cand_vec: Sequence[float]) -> float:
    """计算候选相对查询的 EPA 共振权重（0~1）。

    长度不一致或能量为零时返回 0（与 ``cosine_similarity`` 的降级口径一致）。
    """
    if not query_vec or not cand_vec or len(query_vec) != len(cand_vec):
        return 0.0
    total = 0.0
    energy = 0.0
    for q, c in zip(query_vec, cand_vec):
        value = abs(q * c)
        total += value
        energy += q * q
    if total <= _MIN_ENERGY or energy <= _MIN_ENERGY:
        return 0.0
    entropy = 0.0
    norm = 0.0
    for q, c in zip(query_vec, cand_vec):
        p = abs(q * c) / total
        if p > 0.0:
            entropy -= p * math.log(p)
            norm += p * p
    if norm <= 0.0:
        return 0.0
    dims = len(query_vec)
    if dims <= 1:
        return 0.0
    normalized_entropy = entropy / math.log(dims)
    # 熵越低共振越尖锐；再乘以「有效维度占比」惩罚把能量摊到极少数维度的退化情况
    effective = math.sqrt(norm) * math.log(dims)
    return max(0.0, min(1.0, (1.0 - normalized_entropy) * min(1.0, effective)))


__all__ = ["epa_weight"]
