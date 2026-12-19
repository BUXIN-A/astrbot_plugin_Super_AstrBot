"""融合与后处理：RRF 排名融合、多因子加权、词袋去重。

为什么用 RRF（Reciprocal Rank Fusion）而不是分数相加：

- 关键词路（bm25）与向量路（余弦）的分数**口径完全不同**，直接相加没有意义；
- RRF 只依赖排名：``score = Σ 1/(k + rank)``，天然对冲了不同检索路的量纲差异；
- k 越大越平滑（更倾向「多路都命中」），k 越小越偏向单路高分。
"""

from __future__ import annotations

from typing import Iterable, Sequence

from ...support import half_life_factor, jaccard, tokenize
from ..models import MemoryItem
from .base import RouteOutcome


def rrf_fuse(outcomes: Iterable[RouteOutcome], *, k: int = 60) -> dict[int, float]:
    """把多条检索路的结果融合为 ``{memory_id: rrf_score}``。"""
    safe_k = max(1, int(k or 60))
    fused: dict[int, float] = {}
    for outcome in outcomes:
        for candidate in outcome.candidates:
            fused[candidate.memory_id] = fused.get(candidate.memory_id, 0.0) + 1.0 / (
                safe_k + candidate.rank + 1
            )
    return fused


def normalize(values: dict[int, float]) -> dict[int, float]:
    """把分数线性归一化到 0~1（最大值映射为 1）。"""
    if not values:
        return {}
    maximum = max(values.values())
    if maximum <= 0:
        return {key: 0.0 for key in values}
    return {key: value / maximum for key, value in values.items()}


def recency_score(
    created_at: float,
    last_access_at: float,
    *,
    now: float,
    half_life_days: float,
) -> float:
    """指数时间衰减：``0.5 ** (age_days / half_life_days)``。"""
    base = max(float(created_at or 0.0), float(last_access_at or 0.0))
    if base <= 0:
        return 0.0
    age_days = max(0.0, (now - base) / 86400.0)
    return half_life_factor(half_life_days or 14.0, elapsed_days=age_days, minimum_half_life=0.1)


_BETA_MAX_SHIFT = 0.15
"""动态加权允许的最大权重位移量（relevance 与 recency 各自对半承担）。"""


def dynamic_beta(query: str) -> float:
    """查询复杂度（0~1），RiverMemo「重塑」阶段的动态相关性加权。

    长且多关键词的复杂查询（叙述一段经历、连续追问细节）更依赖**语义相关性**，
    新近度反而会引入「最近聊过但答非所问」的噪声；短的即时提问（「在吗」「吃了吗」）
    更依赖**新近度**。纯文本启发式：长度与词元数各占一半，零模型成本。

    返回 0（纯即时短问）~1（高复杂度叙述）。
    """
    text = (query or "").strip()
    if not text:
        return 0.0
    tokens = [token for token in tokenize(text) if token]
    if not tokens:
        return 0.0
    length_factor = min(1.0, len(text) / 60.0)
    token_factor = min(1.0, len(tokens) / 8.0)
    return round(min(1.0, 0.5 * length_factor + 0.5 * token_factor), 4)


def shifted_weights(
    weight_relevance: float,
    weight_importance: float,
    weight_recency: float,
    *,
    beta: float,
) -> tuple[float, float, float]:
    """按查询复杂度位移 relevance / recency 权重并保持总和不变。

    复杂查询（beta→1）抬高 relevance、压低 recency；简单查询（beta→0）反之；
    beta=0.5（中性）保持原值。importance 不参与位移，三者和恒等于原总和。
    """
    shift = _BETA_MAX_SHIFT * (min(1.0, max(0.0, beta)) - 0.5) * 2.0
    relevance = max(0.0, weight_relevance + shift)
    recency = max(0.0, weight_recency - shift)
    total = relevance + max(0.0, weight_importance) + recency
    if total <= 0.0:
        return weight_relevance, weight_importance, weight_recency
    target = weight_relevance + weight_importance + weight_recency
    scale = (target if target > 0 else 1.0) / total
    return relevance * scale, max(0.0, weight_importance), recency * scale


def dedupe_by_similarity(
    items: Sequence[MemoryItem],
    *,
    threshold: float,
    max_items: int,
) -> list[MemoryItem]:
    """按词袋 Jaccard 去重，保留分数更高的那条。

    ``items`` 需已按分数降序排列。
    """
    if threshold >= 1.0:
        return list(items[:max_items])

    kept: list[MemoryItem] = []
    kept_tokens: list[set[str]] = []
    for item in items:
        tokens = set(tokenize(item.content))
        if not tokens:
            kept.append(item)
            if len(kept) >= max_items:
                break
            kept_tokens.append(tokens)
            continue
        duplicate = False
        for existing in kept_tokens:
            if jaccard(tokens, existing) >= threshold:
                duplicate = True
                break
        if duplicate:
            continue
        kept.append(item)
        kept_tokens.append(tokens)
        if len(kept) >= max_items:
            break
    return kept
