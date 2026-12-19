"""向量检索路（可选）。

实现方式为**应用层暴力余弦**：

- 不依赖 FAISS，也不要求宿主暴露向量库（AstrBot 的 ``FaissVecDB`` 与抽象基类
  存在签名不一致的历史包袱：``retrieve(k=...)`` vs ``retrieve(top_k=...)``，
  直接依赖容易踩坑）；
- 个人机器人规模（数千条记忆）下，纯 Python 余弦完全够用；
- 扫描条数由 ``vector_max_scan`` 限制，且**在 SQL 层就按作用域过滤**，
  保证额度只花在当前可见的记忆上。

Embedding 不可用时本路直接返回空，融合层会自然地只用关键词路的结果。
"""

from __future__ import annotations

import math
from typing import Sequence

from ...harness.protocols import EmbeddingGateway
from ...spec.scopes import MemoryScope
from ...storage import VectorRepository
from .base import Candidate
from .epa import epa_weight
from .residual import baseline_vector, residual_score


def cosine_similarity(left: Sequence[float], right: Sequence[float]) -> float:
    """余弦相似度；长度不一致或零向量返回 0。"""
    if not left or not right or len(left) != len(right):
        return 0.0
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


class VectorRetriever:
    """基于 Embedding 的语义检索。

    RiverMemo 嫁接（迁移方案 §2-A/C，均可关）：

    - **感应（EPA 向量重力扭曲）**：对每个候选计算与查询的投影分布熵，
      高共振（高逻辑深度）的低相似候选获得小幅加权（``epa_boost`` 系数）；
    - **分解（残差金字塔二次召回）**：主截断之外，取已选向量均值为基准，
      残差投影大的落选候选补回尾部（``residual_boost`` 系数）。
    """

    name = "vector"

    def __init__(
        self,
        embedding: EmbeddingGateway,
        vectors: VectorRepository,
        *,
        max_scan: int = 5000,
        epa_boost: float = 0.0,
        residual_boost: float = 0.0,
        residual_recall: int = 2,
    ) -> None:
        self._embedding = embedding
        self._vectors = vectors
        self._max_scan = max(100, int(max_scan or 5000))
        self._epa_boost = max(0.0, min(1.0, float(epa_boost or 0.0)))
        self._residual_boost = max(0.0, min(1.0, float(residual_boost or 0.0)))
        self._residual_recall = max(0, int(residual_recall or 0))

    async def search(
        self,
        scopes: Sequence[MemoryScope],
        query: str,
        *,
        limit: int,
    ) -> list[Candidate]:
        if not self._embedding.available or not query.strip():
            return []

        query_vector = await self._embedding.embed(query)
        if not query_vector:
            return []

        fingerprint = self._embedding.fingerprint()
        # 按作用域取向量：过滤在 SQL 层完成，避免其它作用域的向量挤占扫描额度。
        rows = await self._vectors.load_scoped(fingerprint, scopes, limit=self._max_scan)
        if not rows:
            return []

        scored: list[tuple[int, float, Sequence[float]]] = []
        for memory_id, dim, blob in rows:
            vector = VectorRepository.decode(blob, dim)
            if not vector:
                continue
            similarity = cosine_similarity(query_vector, vector)
            if similarity <= 0.0:
                continue
            scored.append((memory_id, similarity, vector))

        if not scored:
            return []

        # 感应阶段：EPA 共振加权（系数为 0 时保持原始相似度排序）
        adjusted: list[tuple[int, float, Sequence[float], float]] = []
        if self._epa_boost > 0.0:
            for memory_id, similarity, vector in scored:
                weight = epa_weight(query_vector, vector)
                boosted = min(1.0, similarity * (1.0 + self._epa_boost * weight))
                adjusted.append((memory_id, boosted, vector, weight))
        else:
            adjusted = [(memory_id, similarity, vector, 0.0) for memory_id, similarity, vector in scored]

        adjusted.sort(key=lambda item: item[1], reverse=True)
        selected = adjusted[: max(1, limit)]

        # 分解阶段：残差金字塔二次召回（从落选者里补回跨域相关）
        residual_note: dict[int, float] = {}
        extra: list[tuple[int, float, float]] = []
        if self._residual_boost > 0.0 and self._residual_recall > 0 and len(adjusted) > len(selected):
            baseline = baseline_vector([vector for _, _, vector, _ in selected])
            if baseline:
                remaining = adjusted[len(selected) : len(selected) + max(1, limit) * 2]
                residuals = [
                    (memory_id, residual_score(query_vector, baseline, vector), similarity)
                    for memory_id, similarity, vector, _ in remaining
                ]
                residuals = [entry for entry in residuals if entry[1] > 0.05]
                residuals.sort(key=lambda item: item[1], reverse=True)
                for memory_id, residual, _similarity in residuals[: self._residual_recall]:
                    extra.append((memory_id, self._residual_boost * residual, residual))
        if extra:
            residual_note = {memory_id: residual for memory_id, _, residual in extra}

        candidates: list[Candidate] = []
        for index, (memory_id, similarity, _vector, epa) in enumerate(selected):
            note: dict[str, float | str] = {}
            if epa > 0.0:
                note["epa_boost"] = round(epa, 4)
            if memory_id in residual_note:
                note["residual"] = round(residual_note[memory_id], 4)
            candidates.append(
                Candidate(
                    memory_id=memory_id,
                    rank=index,
                    relevance=round(similarity, 6),
                    route=self.name,
                    note=note or None,
                )
            )
        for memory_id, boosted, residual in extra:
            candidates.append(
                Candidate(
                    memory_id=memory_id,
                    rank=len(candidates),
                    relevance=round(boosted, 6),
                    route=self.name,
                    note={"residual": round(residual, 4)},
                )
            )
        return candidates
