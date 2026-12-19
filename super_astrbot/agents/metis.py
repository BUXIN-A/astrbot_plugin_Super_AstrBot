"""元思考后台 Agent：周期性审视自身记忆/图谱/待审队列的健康度（迁移方案 §8）。

设计铁律：**只读 + 建议**。巡检绝不直接改数据——报告写入 ``kv_state["metis:report"]``，
任何落地动作（批量驳回过期待审、剪枝孤立节点）必须由 ``/sab metis-apply``
显式确认后才执行（``apply()`` 是唯一的写路径，且只执行报告里列出的建议）。

巡检项（每项独立容错，单项失败不影响其余）：

1. **待审积压**：``pending_reviews`` 里超过 ``backlog_days`` 的陈年记录——
   它们几乎不会被人工审批了，只会污染待审列表；
2. **TKG 孤立节点**：没有任何边挂在上面的实体——共现抽取的噪声产物，
   建议剪枝以还原图谱信噪比；
3. **记忆冲突**：同作用域内内容高度相似、但重要度差距悬殊的记录对——
   多半是「同一件事被两条记录各说各话」。
"""

from __future__ import annotations

import time
from typing import Any

from ..support import jaccard, tokenize

REPORT_KEY = "metis:report"

_CONFLICT_SIMILARITY = 0.55
"""判定「内容相似」的 Jaccard 阈值（2-gram 词袋口径与去重模块一致）。"""

_CONFLICT_IMPORTANCE_GAP = 0.35
"""相似内容判定为冲突所需的最小重要度差。"""

_CONFLICT_SCAN_LIMIT = 200
"""冲突扫描只看最近的正式记忆（成本有界，冲突本来就是近期写入造成的）。"""


class MetaAgent:
    """元认知巡检：周期触发 ``run()``，产出建议报告；``apply()`` 执行建议。"""

    def __init__(
        self,
        *,
        db: Any,
        reviews: Any,
        tkg: Any | None = None,
        store: Any | None = None,
        backlog_days: float = 7.0,
        logger: Any | None = None,
    ) -> None:
        self._db = db
        self._reviews = reviews
        self._tkg = tkg
        self._store = store
        self._backlog_days = max(1.0, float(backlog_days or 7.0))
        self._logger = logger

    # ------------------------------------------------------------------ #
    # 巡检
    # ------------------------------------------------------------------ #

    async def run(self, *, now: float | None = None) -> dict[str, Any]:
        """执行一轮巡检并落盘报告；返回报告本身（供 ``/sab metis`` 直接展示）。"""
        moment = now if now is not None else time.time()
        report: dict[str, Any] = {
            "generated_at": moment,
            "pending_backlog": {},
            "isolated_nodes": [],
            "conflicts": [],
            "suggestions": [],
        }

        backlog = await self._scan_backlog(moment)
        report["pending_backlog"] = backlog
        if backlog.get("count"):
            report["suggestions"].append(
                f"待审积压 {backlog['count']} 条（最老 {backlog.get('oldest_days', 0):.1f} 天），"
                "建议 /sab metis-apply 批量驳回"
            )

        isolated = await self._scan_isolated_nodes()
        report["isolated_nodes"] = isolated
        if isolated:
            report["suggestions"].append(
                f"时序图谱有 {len(isolated)} 个孤立节点（无边悬挂），建议 metis-apply 剪枝"
            )

        conflicts = await self._scan_conflicts()
        report["conflicts"] = conflicts
        if conflicts:
            report["suggestions"].append(
                f"发现 {len(conflicts)} 对疑似冲突记忆（内容相似但重要度悬殊），建议人工复核"
            )

        if self._store is not None:
            try:
                await self._store.set(REPORT_KEY, report)
            except Exception as exc:
                self._warn("元认知报告写入失败：%s", exc)
        self._info("元认知巡检完成：待审积压 %s，孤立节点 %s，冲突 %s",
                   backlog.get("count", 0), len(isolated), len(conflicts))
        return report

    async def report(self) -> dict[str, Any]:
        """读取最近一次巡检报告（没有则空报告）。"""
        if self._store is None:
            return {}
        try:
            value = await self._store.get(REPORT_KEY, {})
        except Exception:
            return {}
        return value if isinstance(value, dict) else {}

    async def stats(self) -> dict[str, Any]:
        """融合健康面板用：最近一次巡检的摘要（只读，不触发新巡检）。"""
        report = await self.report()
        if not report:
            return {"last_run": 0.0, "pending": 0, "stale": 0, "isolated": 0, "conflicts": 0}
        backlog = report.get("pending_backlog") or {}
        return {
            "last_run": float(report.get("generated_at") or 0.0),
            "pending": int(backlog.get("count") or 0),
            "stale": int(backlog.get("stale") or 0),
            "isolated": len(report.get("isolated_nodes") or []),
            "conflicts": len(report.get("conflicts") or []),
        }

    async def _scan_backlog(self, now: float) -> dict[str, Any]:
        try:
            rows = await self._db.query(
                "SELECT COUNT(*) AS count, MIN(created_at) AS oldest FROM pending_reviews"
                " WHERE status = 'pending'"
            )
        except Exception as exc:
            self._warn("待审积压扫描失败：%s", exc)
            return {"count": 0, "oldest_days": 0.0}
        count = int(rows[0]["count"] or 0) if rows else 0
        oldest = float(rows[0]["oldest"] or 0.0) if rows and rows[0]["oldest"] else 0.0
        stale = 0
        if oldest > 0:
            stale_rows = await self._db.query(
                "SELECT COUNT(*) AS count FROM pending_reviews"
                " WHERE status = 'pending' AND created_at <= ?",
                (now - self._backlog_days * 86400.0,),
            )
            stale = int(stale_rows[0]["count"] or 0) if stale_rows else 0
        return {
            "count": count,
            "stale": stale,
            "oldest_days": (now - oldest) / 86400.0 if oldest > 0 else 0.0,
            "backlog_days": self._backlog_days,
        }

    async def _scan_isolated_nodes(self, *, limit: int = 50) -> list[dict[str, Any]]:
        if self._tkg is None:
            return []
        try:
            rows = await self._db.query(
                "SELECT n.id, n.name, n.canonical, n.weight, n.mentions, n.last_seen"
                " FROM tkg_nodes n WHERE NOT EXISTS"
                " (SELECT 1 FROM tkg_edges e WHERE e.src_id = n.id OR e.dst_id = n.id)"
                " ORDER BY n.weight DESC LIMIT ?",
                (max(1, int(limit)),),
            )
        except Exception as exc:
            self._warn("TKG 孤立节点扫描失败：%s", exc)
            return []
        return [
            {
                "id": int(row["id"]),
                "name": str(row["name"] or ""),
                "weight": round(float(row["weight"] or 0.0), 4),
                "mentions": int(row["mentions"] or 0),
                "last_seen": float(row["last_seen"] or 0.0),
            }
            for row in rows
        ]

    async def _scan_conflicts(self, *, limit: int = 10) -> list[dict[str, Any]]:
        try:
            rows = await self._db.query(
                "SELECT id, content, importance, scope_type, scope_id FROM memories"
                " WHERE status = 'active' ORDER BY updated_at DESC LIMIT ?",
                (_CONFLICT_SCAN_LIMIT,),
            )
        except Exception as exc:
            self._warn("记忆冲突扫描失败：%s", exc)
            return []
        items = [
            {
                "id": int(row["id"]),
                "content": str(row["content"] or ""),
                "importance": float(row["importance"] or 0.0),
                "scope": f"{row['scope_type']}:{row['scope_id']}",
                "tokens": set(tokenize(str(row["content"] or ""))),
            }
            for row in rows
        ]
        conflicts: list[dict[str, Any]] = []
        seen_pairs: set[tuple[int, int]] = set()
        for index, left in enumerate(items):
            for right in items[index + 1 :]:
                if left["scope"] != right["scope"]:
                    continue
                if not left["tokens"] or not right["tokens"]:
                    continue
                if jaccard(left["tokens"], right["tokens"]) < _CONFLICT_SIMILARITY:
                    continue
                gap = abs(left["importance"] - right["importance"])
                if gap < _CONFLICT_IMPORTANCE_GAP:
                    continue
                pair = (min(left["id"], right["id"]), max(left["id"], right["id"]))
                if pair in seen_pairs:
                    continue
                seen_pairs.add(pair)
                conflicts.append(
                    {
                        "memory_ids": [left["id"], right["id"]],
                        "scope": left["scope"],
                        "importance_gap": round(gap, 3),
                        "excerpt": left["content"][:80],
                    }
                )
                if len(conflicts) >= limit:
                    return conflicts
        return conflicts

    # ------------------------------------------------------------------ #
    # 建议执行（唯一写路径，须 /sab metis-apply 显式触发）
    # ------------------------------------------------------------------ #

    async def apply(self, *, now: float | None = None, max_actions: int = 50) -> dict[str, Any]:
        """执行最近一次报告里的可落地建议：驳回过期待审 + 剪枝孤立节点。

        冲突记忆不自动处理（涉及正文取舍，必须人工裁决），只在结果里提示。
        """
        moment = now if now is not None else time.time()
        result: dict[str, Any] = {"rejected_reviews": 0, "pruned_nodes": 0, "conflicts_left": 0}
        report = await self.report()
        if not report:
            return {"ok": False, "message": "暂无巡检报告，请先触发 /sab metis 或等待调度"}

        backlog = report.get("pending_backlog") or {}
        stale = int(backlog.get("stale") or 0)
        if stale > 0:
            cutoff = moment - self._backlog_days * 86400.0
            try:
                rows = await self._db.query(
                    "SELECT id FROM pending_reviews WHERE status = 'pending' AND created_at <= ?"
                    " LIMIT ?",
                    (cutoff, max(1, int(max_actions))),
                )
                for row in rows:
                    await self._reviews.set_status(int(row["id"]), "rejected", at=moment)
                    result["rejected_reviews"] += 1
            except Exception as exc:
                self._warn("批量驳回过期待审失败：%s", exc)

        isolated = report.get("isolated_nodes") or []
        if isolated:
            ids = [int(item.get("id") or 0) for item in isolated[: max(1, int(max_actions))]]
            ids = [node_id for node_id in ids if node_id > 0]
            if ids:
                placeholders = ",".join("?" for _ in ids)
                try:
                    cursor = await self._db.execute(
                        f"DELETE FROM tkg_nodes WHERE id IN ({placeholders})", tuple(ids)
                    )
                    result["pruned_nodes"] = int(getattr(cursor, "rowcount", 0) or 0)
                except Exception as exc:
                    self._warn("孤立节点剪枝失败：%s", exc)

        conflicts = report.get("conflicts") or []
        result["conflicts_left"] = len(conflicts)
        if result["rejected_reviews"] or result["pruned_nodes"]:
            self._info(
                "元认知建议已执行：驳回待审 %s 条，剪枝孤立节点 %s 个",
                result["rejected_reviews"],
                result["pruned_nodes"],
            )
        return {"ok": True, **result}

    # ------------------------------------------------------------------ #

    def _info(self, message: str, *args: Any) -> None:
        if self._logger is not None:
            self._logger.info(message, *args)

    def _warn(self, message: str, *args: Any) -> None:
        if self._logger is not None:
            self._logger.warning(message, *args)


__all__ = ["REPORT_KEY", "MetaAgent"]
