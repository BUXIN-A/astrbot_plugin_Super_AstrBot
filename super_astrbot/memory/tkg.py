"""时序知识图谱（LATRACE 思想的进程内重写，对应总纲 §0.5 修正表）。

合规约束：LATRACE-AI 原方案是 docker REST 微服务；本项目按实施总纲要求
**重写为进程内模块**——建图 / 召回 / 证据链全部是普通 Python 函数调用，
数据落在本插件自己的 SQLite（``tkg_nodes`` / ``tkg_edges``），零外部进程。

与其他模块的边界：
- 实体抽取复用既有 ``graph.extractor``（零成本共现为主），本模块只负责
  「时序化 + 证据链 + 按发送者归属」，不重复实现抽取；
- 召回走既有 ``MemoryService.recall``（混合召回），本模块在结果之外
  追加「图上相邻记忆」并给每条结果附 provenance（来源路 / 证据实体 / 命中时间）；
- 不 import embedding / 不调用模型：GraphRAG 的「图扩展」用一跳邻居完成。

时间语义：
- 节点 ``first_seen`` / ``last_seen``：实体在记忆中的最早 / 最近出现；
- 边 ``valid_from`` / ``valid_to``：关系有效区间（``valid_to=0`` 表示仍在有效）；
- 证据 ``evidence``：来源引用（``memory:<id>`` / ``journal:<id>`` / ``distilly:offline``）。
"""

from __future__ import annotations

import time
from contextlib import asynccontextmanager
from typing import Any, Callable, Iterable, Mapping, Sequence

from ..spec.scopes import MemoryScope
from .tkg_aliases import resolve_alias
from .tkg_relations import relation_of

DEFAULT_ENTITY_TYPES: tuple[str, ...] = ("topic", "person", "place", "thing", "event")

_DECAY_FLOOR_WEIGHT = 0.1
"""边权重衰减到该阈值以下即软失效（``valid_to=now``），不再参与图扩展召回。"""


class TemporalGraphService:
    """时序知识图谱：ingest（增量建图）+ expand（图扩展召回）+ snapshot（可视化）。"""

    def __init__(
        self,
        *,
        db: Any | None = None,
        memories: Any | None = None,
        extractor: Any | None = None,
        max_nodes: int = 4000,
        recall_extra: int = 6,
        evidence_limit: int = 3,
        aliases: Mapping[str, str] | None = None,
        clock: Callable[[], float] | None = None,
        logger: Any | None = None,
    ) -> None:
        self._db = db
        self._memories = memories
        self._extractor = extractor
        self._max_nodes = int(max_nodes)
        self._recall_extra = int(recall_extra)
        self._evidence_limit = int(evidence_limit)
        self._aliases: dict[str, str] = dict(aliases or {})
        self._clock = clock or time.time
        self._logger = logger

    def enabled(self) -> bool:
        return self._db is not None and self._extractor is not None

    # ------------------------------------------------------------------ #
    # 建图
    # ------------------------------------------------------------------ #

    async def ingest_memory(
        self,
        *,
        memory_id: int,
        content: str,
        scope_type: str,
        scope_id: str,
        sender_id: str = "",
        created_at: float | None = None,
        source: str = "memory",
        evidence_key: str = "",
    ) -> dict[str, Any]:
        """把一条记忆写入时序图：实体 upsert + 共现边 upsert + 证据追加。

        ``evidence_key`` 用于非记忆来源（对话轮次 / 离线蒸馏产物）指定稳定引用；
        留空时按 ``<source>:<memory_id>`` 生成。
        """
        if not self.enabled():
            return {"entities": 0, "edges": 0}
        names = self._extract(content)
        if not names:
            return {"entities": 0, "edges": 0}
        moment = float(created_at or self._clock())
        evidence = str(evidence_key or "").strip() or f"{source}:{memory_id}"
        node_ids: list[int] = []
        node_names: list[str] = []
        node_types: list[str] = []
        edges = 0
        # 一条消息 = 一个事务：此前每个节点/每条边各自 BEGIN IMMEDIATE，单条消息最多
        # 12 节点 + 66 条边 ≈ 80 个事务，全部串行争用全局库锁，与对话期召回直接互斥。
        async with self._db.transaction() as tx:
            for raw_name in names:
                canonical = resolve_alias(raw_name, self._aliases)
                if not canonical:
                    continue
                node_id = await self._upsert_node(
                    name=canonical,
                    scope_type=scope_type,
                    scope_id=scope_id,
                    sender_id=sender_id,
                    evidence=evidence,
                    moment=moment,
                    tx=tx,
                )
                if node_id > 0:
                    # 同一条记忆里别名归并后会出现重复实体，去重避免自连边
                    if canonical in node_names:
                        continue
                    node_ids.append(node_id)
                    node_names.append(canonical)
                    node_types.append(_guess_type(canonical))
            for index, src in enumerate(node_ids):
                for offset, dst in enumerate(node_ids[index + 1 :]):
                    relation = relation_of(
                        node_names[index],
                        node_names[index + 1 + offset],
                        node_types[index],
                        node_types[index + 1 + offset],
                    )
                    if await self._upsert_edge(
                        src=src,
                        dst=dst,
                        relation=relation,
                        sender_id=sender_id,
                        evidence=evidence,
                        moment=moment,
                        tx=tx,
                    ):
                        edges += 1
        # 容量上限：超出即淘汰最久未出现的节点（连带其边）。放在事务外，
        # 避免 COUNT + 大批量 DELETE 拉长单条消息的持锁时间。
        await self._trim()
        return {"entities": len(node_ids), "edges": edges}

    async def rebuild(
        self, *, scope: MemoryScope | None = None, limit: int = 500
    ) -> dict[str, Any]:
        """从既有记忆重建图谱（面板「重建时序图谱」按钮 / 首次启用时的回填）。"""
        if not self.enabled():
            return {"ok": False, "message": "时序图谱不可用（缺少抽取器）"}
        if scope is None:
            rows = await self._db.query(
                "SELECT id, content, scope_type, scope_id, sender_id, created_at FROM memories"
                " WHERE status IN ('active','archived') ORDER BY created_at DESC LIMIT ?",
                (max(1, int(limit)),),
            )
        else:
            from ..spec.scopes import retrieval_scopes

            scopes = retrieval_scopes(scope)
            placeholders = ",".join("(?,?)" for _ in scopes)
            params: list[Any] = []
            for item in scopes:
                params.extend([item.scope_type, item.scope_id])
            rows = await self._db.query(
                f"SELECT id, content, scope_type, scope_id, sender_id, created_at FROM memories"
                f" WHERE (scope_type, scope_id) IN ({placeholders})"
                f" AND status IN ('active','archived') ORDER BY created_at DESC LIMIT ?",
                (*params, max(1, int(limit))),
            )
        total_entities = 0
        total_edges = 0
        for row in rows:
            result = await self.ingest_memory(
                memory_id=int(row["id"]),
                content=str(row["content"] or ""),
                scope_type=str(row["scope_type"] or ""),
                scope_id=str(row["scope_id"] or ""),
                sender_id=str(row["sender_id"] or ""),
                created_at=float(row["created_at"] or 0.0),
            )
            total_entities += int(result.get("entities") or 0)
            total_edges += int(result.get("edges") or 0)
        return {
            "ok": True,
            "memories": len(rows),
            "entities": total_entities,
            "edges": total_edges,
        }

    def _extract(self, content: str) -> list[str]:
        try:
            names = self._extractor.extract(content)  # type: ignore[union-attr]
        except Exception as exc:  # noqa: BLE001  抽取失败只跳过该条
            self._debug("实体抽取失败：%s", exc)
            return []
        cleaned: list[str] = []
        for name in names or []:
            text = str(name).strip()
            if not text or len(text) > 24:
                continue
            if text not in cleaned:
                cleaned.append(text)
        return cleaned[:12]

    @asynccontextmanager
    async def _tx(self, tx: Any | None) -> Any:
        """复用调用方事务；没有时自己开一个（保持旧签名可单独调用）。"""
        if tx is not None:
            yield tx
            return
        async with self._db.transaction() as own:
            yield own

    async def _upsert_node(
        self,
        *,
        name: str,
        scope_type: str,
        scope_id: str,
        sender_id: str,
        evidence: str,
        moment: float,
        tx: Any | None = None,
    ) -> int:
        canonical = name.lower()
        # 读-改-写整体放进事务：并发 ingest 时不会双双判定「不存在」而撞唯一索引。
        async with self._tx(tx) as handle:
            row = await handle.query_one(
                "SELECT id, evidence, mentions FROM tkg_nodes"
                " WHERE scope_type=? AND scope_id=? AND canonical=?",
                (scope_type, scope_id, canonical),
            )
            if row is None:
                cursor = await handle.execute(
                    "INSERT INTO tkg_nodes(scope_type, scope_id, name, canonical, entity_type,"
                    " sender_id, weight, mentions, evidence, first_seen, last_seen)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        scope_type,
                        scope_id,
                        name,
                        canonical,
                        _guess_type(name),
                        sender_id,
                        1.0,
                        1,
                        evidence,
                        moment,
                        moment,
                    ),
                )
                return int(getattr(cursor, "lastrowid", 0) or 0)

            node_id = int(row["id"])
            evidences = str(row["evidence"] or "")
            refs = {part.strip() for part in evidences.split(",") if part.strip()}
            if evidence in refs:
                # 同一条来源重复入库（例如重复执行重建）：只刷新时间，不重复计数
                await handle.execute(
                    "UPDATE tkg_nodes SET last_seen = MAX(last_seen, ?) WHERE id=?",
                    (moment, node_id),
                )
                return node_id
            merged = _merge_evidence(evidences, evidence, self._evidence_limit)
            await handle.execute(
                "UPDATE tkg_nodes SET mentions = mentions + 1, last_seen = MAX(last_seen, ?),"
                " weight = weight + 0.2, evidence = ?,"
                " sender_id = COALESCE(NULLIF(?, ''), sender_id) WHERE id=?",
                (moment, merged, sender_id, node_id),
            )
            return node_id

    async def _upsert_edge(
        self,
        *,
        src: int,
        dst: int,
        relation: str,
        sender_id: str,
        evidence: str,
        moment: float,
        tx: Any | None = None,
    ) -> bool:
        left, right = (src, dst) if src <= dst else (dst, src)
        async with self._tx(tx) as handle:
            row = await handle.query_one(
                "SELECT id, confidence, evidence FROM tkg_edges"
                " WHERE src_id=? AND dst_id=? AND relation=?",
                (left, right, relation),
            )
            if row is None:
                await handle.execute(
                    "INSERT INTO tkg_edges(src_id, dst_id, relation, weight, confidence, evidence,"
                    " sender_id, valid_from, valid_to, created_at, last_seen)"
                    " VALUES (?,?,?,?,?,?,?,?,0,?,?)",
                    (
                        left,
                        right,
                        relation,
                        1.0,
                        0.5,
                        evidence,
                        sender_id,
                        moment,
                        moment,
                        moment,
                    ),
                )
                return True
            confidence = min(1.0, float(row["confidence"] or 0.5) + 0.1)
            existing = str(row["evidence"] or "")
            refs = {part.strip() for part in existing.split(",") if part.strip()}
            if evidence in refs:
                await handle.execute(
                    "UPDATE tkg_edges SET valid_from = MIN(valid_from, ?), valid_to = 0,"
                    " last_seen = MAX(last_seen, ?) WHERE id=?",
                    (moment, moment, int(row["id"])),
                )
                return False
            merged = _merge_evidence(existing, evidence, self._evidence_limit)
            await handle.execute(
                "UPDATE tkg_edges SET weight = weight + 0.2, confidence = ?, evidence = ?,"
                " valid_to = 0, last_seen = MAX(last_seen, ?) WHERE id=?",
                (confidence, merged, moment, int(row["id"])),
            )
            return False

    async def _trim(self) -> None:
        total = await self._db.scalar("SELECT COUNT(*) FROM tkg_nodes", (), 0)
        extra = int(total or 0) - self._max_nodes
        if extra <= 0:
            return
        rows = await self._db.query(
            "SELECT id FROM tkg_nodes ORDER BY last_seen ASC LIMIT ?", (extra,)
        )
        ids = [int(row["id"]) for row in rows]
        if not ids:
            return
        placeholders = ",".join("?" for _ in ids)
        await self._db.execute(
            f"DELETE FROM tkg_edges WHERE src_id IN ({placeholders}) OR dst_id IN ({placeholders})",
            (*ids, *ids),
        )
        await self._db.execute(f"DELETE FROM tkg_nodes WHERE id IN ({placeholders})", tuple(ids))
        self._debug("时序图谱超出容量，淘汰 %s 个最久未活跃节点", len(ids))

    async def decay_edges(
        self, *, now: float | None = None, half_life_days: float = 30.0
    ) -> dict[str, int]:
        """按半衰期衰减活跃边的权重；跌破阈值的边软失效（``valid_to=now``）。

        此前 ``weight = weight + 0.2`` 单调递增、永不变旧，旧关系永远压过新关系，
        ``valid_to`` 形同虚设。衰减以边的 ``last_seen``（无则 ``valid_from``）为基准：
        ``weight *= 0.5 ** (days_since_seen / half_life)``；权重跌破
        ``_DECAY_FLOOR_WEIGHT`` 的边软失效——数据保留在表里（时间线与面板仍可见），
        只是从图扩展召回路径上摘掉。
        """
        if self._db is None:
            return {"decayed": 0, "expired": 0}
        moment = now if now is not None else self._clock()
        half_life = max(1.0, float(half_life_days or 30.0))
        try:
            # 纯 SQL 两条语句完成：万级边时不再「全表读进 Python + 逐行 UPDATE」，
            # 也不再与 ingest 的相对累加产生读改写竞态。
            # 基准时间 = ``last_seen``（无则 ``valid_from``），与旧实现保持一致。
            decayed_result = await self._db.execute(
                "UPDATE tkg_edges SET weight = ROUND(weight * power(0.5,"
                " (MAX(0.0, ? - COALESCE(NULLIF(last_seen, 0), valid_from)))"
                " / 86400.0 / ?), 6)"
                " WHERE valid_to = 0 AND COALESCE(NULLIF(last_seen, 0), valid_from) > 0"
                " AND weight > 0 AND ? > COALESCE(NULLIF(last_seen, 0), valid_from)",
                (moment, half_life, moment),
            )
            expired_result = await self._db.execute(
                "UPDATE tkg_edges SET valid_to = ? WHERE valid_to = 0 AND weight < ?"
                " AND COALESCE(NULLIF(last_seen, 0), valid_from) > 0"
                " AND ? > COALESCE(NULLIF(last_seen, 0), valid_from)",
                (moment, _DECAY_FLOOR_WEIGHT, moment),
            )
            decayed = int(getattr(decayed_result, "rowcount", 0) or 0)
            expired = int(getattr(expired_result, "rowcount", 0) or 0)
        except Exception as exc:  # noqa: BLE001  SQLite 未编译数学函数等
            self._debug("TKG 边衰减改用逐行处理（SQL 不可用）：%s", exc)
            decayed, expired = await self._decay_edges_rowwise(moment=moment, half_life=half_life)
        if decayed or expired:
            self._debug("TKG 边衰减：%d 条减弱，%d 条软失效", decayed, expired)
        return {"decayed": decayed, "expired": expired}

    async def _decay_edges_rowwise(self, *, moment: float, half_life: float) -> tuple[int, int]:
        """逐行衰减回退实现（仅在 SQL 数学函数不可用时使用）。"""
        rows = await self._db.query(
            "SELECT id, weight, COALESCE(NULLIF(last_seen, 0), valid_from) AS seen"
            " FROM tkg_edges WHERE valid_to = 0"
        )
        decayed = 0
        expired = 0
        for row in rows:
            edge_id = int(row["id"])
            weight = float(row["weight"] or 0.0)
            seen = float(row["seen"] or 0.0)
            if seen <= 0 or weight <= 0.0:
                continue
            days = max(0.0, (moment - seen) / 86400.0)
            if days <= 0.0:
                continue
            new_weight = weight * 0.5 ** (days / half_life)
            if new_weight < _DECAY_FLOOR_WEIGHT:
                await self._db.execute(
                    "UPDATE tkg_edges SET weight = ?, valid_to = ? WHERE id = ?",
                    (round(new_weight, 6), moment, edge_id),
                )
                expired += 1
                continue
            if abs(new_weight - weight) > 1e-6:
                await self._db.execute(
                    "UPDATE tkg_edges SET weight = ? WHERE id = ?",
                    (round(new_weight, 6), edge_id),
                )
                decayed += 1
        return decayed, expired

    async def migrate_scope(
        self,
        *,
        scope_type: str,
        to_scope_type: str,
        to_scope_id: str,
        dry_run: bool = True,
    ) -> dict[str, int]:
        """把某作用域类型下的时序图节点整体迁到目标作用域。

        边只引用节点 id、本身没有作用域列，节点迁走后边自然跟着生效。与记忆/
        现实桥/图谱迁移配套执行，避免「记忆已经归到新作用域、时序图还留在旧作用域」
        导致图扩展召回整体失联。
        """
        if self._db is None:
            return {"matched": 0, "moved": 0}
        matched = int(
            await self._db.scalar(
                "SELECT COUNT(*) FROM tkg_nodes WHERE scope_type=?", (scope_type,), 0
            )
        )
        if dry_run or matched == 0:
            return {"matched": matched, "moved": 0}
        async with self._db.transaction() as tx:
            cursor = await tx.execute(
                "UPDATE tkg_nodes SET scope_type=?, scope_id=? WHERE scope_type=?",
                (to_scope_type, to_scope_id, scope_type),
            )
        return {"matched": matched, "moved": int(getattr(cursor, "rowcount", 0) or 0)}

    async def merge_alias_nodes(self, src_canonical: str, dst_canonical: str) -> dict[str, Any]:
        """把 ``src`` 别名节点（连同其边与证据）并入 ``dst`` 规范节点后删除。

        别名表只影响新写入；历史数据里已存在的重复节点（同名不同 canonical）
        用本方法一次性归并。按 ``(scope_type, scope_id)`` 逐对处理；边冲突
        （同一 ``(src, dst, relation)`` 已存在）时合并权重 / 置信度 / 证据。
        """
        if self._db is None:
            return {"ok": False, "message": "持久层未就绪"}
        src_key = resolve_alias(src_canonical, self._aliases)
        dst_key = resolve_alias(dst_canonical, self._aliases)
        src_key = src_key or str(src_canonical or "").strip().lower()
        dst_key = dst_key or str(dst_canonical or "").strip().lower()
        if not src_key or not dst_key:
            return {"ok": False, "message": "用法：/sab tkg-merge <别名> <规范名>"}
        if src_key == dst_key:
            return {"ok": False, "message": "源与目标是同一个节点，无需归并"}

        pairs = await self._db.query(
            "SELECT s.id AS src_id, d.id AS dst_id, s.scope_type, s.scope_id"
            " FROM tkg_nodes s JOIN tkg_nodes d"
            " ON s.scope_type = d.scope_type AND s.scope_id = d.scope_id"
            " WHERE s.canonical = ? AND d.canonical = ?",
            (src_key, dst_key),
        )
        merged_nodes = 0
        moved_edges = 0
        merged_edges = 0
        # 整段单事务：此前逐条 autocommit，中途失败会留下「边引用已删节点」之类的
        # 半成品，而重跑时 src 已删、pairs 为空，半成品永远不会被修复。
        async with self._db.transaction() as tx:
            for pair in pairs:
                src_id = int(pair["src_id"])
                dst_id = int(pair["dst_id"])
                # 1) 搬边：先处理与既有边冲突的（合并权重/证据），再直接改挂
                src_edges = await tx.query(
                    "SELECT id, src_id, dst_id, relation, weight, confidence, evidence, sender_id,"
                    " valid_from, valid_to, last_seen FROM tkg_edges"
                    " WHERE src_id = ? OR dst_id = ?",
                    (src_id, src_id),
                )
                for edge in src_edges:
                    other = (
                        int(edge["dst_id"]) if int(edge["src_id"]) == src_id else int(edge["src_id"])
                    )
                    if other == dst_id:
                        await tx.execute("DELETE FROM tkg_edges WHERE id = ?", (int(edge["id"]),))
                        continue
                    left, right = sorted((other, dst_id))
                    existing = await tx.query_one(
                        "SELECT id, weight, confidence, evidence FROM tkg_edges"
                        " WHERE src_id = ? AND dst_id = ? AND relation = ?",
                        (left, right, str(edge["relation"] or "co_occur")),
                    )
                    if existing is not None:
                        merged_ev = _merge_evidence(
                            str(existing["evidence"] or ""),
                            str(edge["evidence"] or ""),
                            self._evidence_limit,
                        )
                        await tx.execute(
                            "UPDATE tkg_edges SET weight = MIN(5.0, weight + ?),"
                            " confidence = MAX(confidence, ?), evidence = ? WHERE id = ?",
                            (
                                float(edge["weight"] or 0.0),
                                float(edge["confidence"] or 0.0),
                                merged_ev,
                                int(existing["id"]),
                            ),
                        )
                        merged_edges += 1
                    else:
                        new_src, new_dst = (dst_id, other) if other >= dst_id else (other, dst_id)
                        await tx.execute(
                            "UPDATE tkg_edges SET src_id = ?, dst_id = ? WHERE id = ?",
                            (new_src, new_dst, int(edge["id"])),
                        )
                        moved_edges += 1
                # 2) 并节点：mentions/权重累加，证据合并，时间取并集
                src_node = await tx.query_one(
                    "SELECT mentions, weight, evidence, first_seen, last_seen"
                    " FROM tkg_nodes WHERE id = ?",
                    (src_id,),
                )
                if src_node is None:
                    # 已被前面的节点对处理过（同一次调用里的重复对）：跳过，保持幂等
                    continue
                await tx.execute(
                    "UPDATE tkg_nodes SET"
                    " mentions = mentions + ?, weight = MIN(5.0, weight + ?),"
                    " evidence = CASE WHEN ? = '' THEN evidence"
                    "   WHEN evidence = '' THEN ?"
                    "   ELSE evidence || ',' || ? END,"
                    " first_seen = MIN(first_seen, ?), last_seen = MAX(last_seen, ?)"
                    " WHERE id = ?",
                    (
                        int(src_node["mentions"] or 0),
                        float(src_node["weight"] or 0.0),
                        str(src_node["evidence"] or ""),
                        str(src_node["evidence"] or ""),
                        str(src_node["evidence"] or ""),
                        float(src_node["first_seen"] or 0.0),
                        float(src_node["last_seen"] or 0.0),
                        dst_id,
                    ),
                )
                await tx.execute("DELETE FROM tkg_nodes WHERE id = ?", (src_id,))
                merged_nodes += 1
        if merged_nodes:
            self._info(
                "TKG 别名归并：「%s」→「%s」，合并 %d 个节点、%d 条边（其中 %d 条并入既有边）",
                src_key,
                dst_key,
                merged_nodes,
                moved_edges + merged_edges,
                merged_edges,
            )
        return {
            "ok": True,
            "merged_nodes": merged_nodes,
            "moved_edges": moved_edges,
            "merged_edges": merged_edges,
            "src": src_key,
            "dst": dst_key,
        }

    # ------------------------------------------------------------------ #
    # 召回（证据链 + 图扩展）
    # ------------------------------------------------------------------ #

    async def provenance(
        self, *, memory_ids: Sequence[int], scope: MemoryScope | None = None
    ) -> dict[str, dict[str, Any]]:
        """为若干记忆查证据链：命中的实体、邻居实体、来源引用与时间。"""
        if self._db is None or not memory_ids:
            return {}
        evidence_keys = {f"memory:{int(mid)}" for mid in memory_ids}
        scope_sql = ""
        scope_params: list[Any] = []
        if scope is not None:
            from ..spec.scopes import retrieval_scopes

            placeholders = ",".join("(?,?)" for _ in retrieval_scopes(scope))
            scope_sql = f" AND (scope_type, scope_id) IN ({placeholders})"
            for item in retrieval_scopes(scope):
                scope_params.extend([item.scope_type, item.scope_id])
        rows = await self._db.query(
            "SELECT id, name, canonical, entity_type, weight, mentions, evidence, first_seen, last_seen,"
            " scope_type, scope_id, sender_id FROM tkg_nodes"
            f" WHERE evidence != ''{scope_sql} ORDER BY last_seen DESC LIMIT 4000",
            tuple(scope_params),
        )
        matched: dict[int, list[dict[str, Any]]] = {}
        node_ids: list[int] = []
        for row in rows:
            refs = {part.strip() for part in str(row["evidence"] or "").split(",") if part.strip()}
            common = evidence_keys & refs
            if not common:
                continue
            node = self._format_node(row)
            node_ids.append(int(row["id"]))
            for key in common:
                memory_id = int(key.split(":", 1)[1])
                matched.setdefault(memory_id, []).append(node)

        neighbors: dict[int, list[dict[str, Any]]] = {}
        if node_ids:
            placeholders = ",".join("?" for _ in node_ids)
            edges = await self._db.query(
                f"SELECT * FROM tkg_edges WHERE src_id IN ({placeholders}) OR dst_id IN ({placeholders})"
                f" ORDER BY weight DESC LIMIT 400",
                (*node_ids, *node_ids),
            )
            node_index = await self._node_index(
                {int(edge["src_id"]) for edge in edges} | {int(edge["dst_id"]) for edge in edges}
            )
            for edge in edges:
                src = int(edge["src_id"])
                dst = int(edge["dst_id"])
                formatted = {
                    "src": node_index.get(src, {}).get("name", str(src)),
                    "dst": node_index.get(dst, {}).get("name", str(dst)),
                    "relation": str(edge["relation"] or "co_occur"),
                    "weight": round(float(edge["weight"] or 0.0), 4),
                    "confidence": round(float(edge["confidence"] or 0.0), 4),
                    "evidence": str(edge["evidence"] or ""),
                    "valid_from": float(edge["valid_from"] or 0.0),
                    "valid_to": float(edge["valid_to"] or 0.0),
                }
                if src in node_ids:
                    neighbors.setdefault(src, []).append(formatted)
                if dst in node_ids:
                    neighbors.setdefault(dst, []).append(formatted)

        result: dict[int, dict[str, Any]] = {}
        for memory_id, nodes in matched.items():
            chains = []
            for node in nodes[: self._evidence_limit]:
                chains.append(
                    {
                        "entity": node["name"],
                        "entity_type": node["entity_type"],
                        "mentions": node["mentions"],
                        "first_seen": node["first_seen"],
                        "last_seen": node["last_seen"],
                        "evidence": node["evidence"],
                        "relations": neighbors.get(node["id"], [])[: self._evidence_limit],
                    }
                )
            result[memory_id] = {
                "entities": [node["name"] for node in nodes],
                "chains": chains,
                "source": "tkg",
            }
        return result

    async def expand(
        self,
        *,
        memory_ids: Sequence[int],
        scope: MemoryScope | None = None,
        user_scope: MemoryScope | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        """图扩展召回：给定已召回记忆，取其图上邻居实体最近关联的记忆。

        ``scope`` 不是装饰参数：种子节点按「当前作用域 + 当前用户 + 全局」过滤。
        不加这层过滤时，做过 ``migrate_scope`` 而 TKG 尚未重建的库里，旧证据仍指向
        原作用域的 memory_id，图扩展会把别人的记忆并进当前用户的召回结果（跨作用域泄漏）。
        ``user_scope`` 与主召回同口径：用户域存量记忆在 session/global 会话下也参与扩展。
        """
        if self._db is None or not memory_ids:
            return {"extra_ids": [], "via": {}}
        cap = int(limit or self._recall_extra)
        evidence_keys = [f"memory:{int(mid)}" for mid in memory_ids]
        scope_sql = ""
        scope_params: list[Any] = []
        if scope is not None:
            from ..spec.scopes import retrieval_scopes

            scopes = retrieval_scopes(scope, user=user_scope)
            placeholders = ",".join("(?,?)" for _ in scopes)
            scope_sql = f" AND (scope_type, scope_id) IN ({placeholders})"
            for item in scopes:
                scope_params.extend([item.scope_type, item.scope_id])
        # 确定性排序：节点数超过上限时按「权重高、最近出现」优先取种子，
        # 而不是让 SQLite 任意截断（否则种子实体可能整体落选，扩展静默返回空）。
        rows = await self._db.query(
            "SELECT id, evidence FROM tkg_nodes WHERE evidence != ''"
            f"{scope_sql} ORDER BY weight DESC, last_seen DESC LIMIT 4000",
            tuple(scope_params),
        )
        seed_ids: set[int] = set()
        for row in rows:
            refs = {part.strip() for part in str(row["evidence"] or "").split(",") if part.strip()}
            if refs & set(evidence_keys):
                seed_ids.add(int(row["id"]))
        if not seed_ids:
            return {"extra_ids": [], "via": {}}
        node_placeholders = ",".join("?" for _ in seed_ids)
        edges = await self._db.query(
            f"SELECT src_id, dst_id, relation, weight FROM tkg_edges"
            f" WHERE (src_id IN ({node_placeholders}) OR dst_id IN ({node_placeholders}))"
            f" AND valid_to = 0"
            f" ORDER BY weight DESC LIMIT 200",
            (*seed_ids, *seed_ids),
        )
        neighbor_ids: set[int] = set()
        neighbor_weights: dict[int, float] = {}
        for edge in edges:
            src = int(edge["src_id"])
            dst = int(edge["dst_id"])
            weight = float(edge["weight"] or 0.0)
            if src in seed_ids:
                neighbor_ids.add(dst)
                neighbor_weights[dst] = max(neighbor_weights.get(dst, 0.0), weight)
            if dst in seed_ids:
                neighbor_ids.add(src)
                neighbor_weights[src] = max(neighbor_weights.get(src, 0.0), weight)
        neighbor_ids -= seed_ids
        if not neighbor_ids:
            return {"extra_ids": [], "via": {}}

        n_placeholders = ",".join("?" for _ in neighbor_ids)
        neighbors = await self._db.query(
            f"SELECT id, name, evidence FROM tkg_nodes WHERE id IN ({n_placeholders})",
            tuple(neighbor_ids),
        )
        # 邻居按最强边权重排序：图扩展召回先给「关系最强」的实体让路
        ordered_neighbors = sorted(
            (row for row in neighbors if int(row["id"]) in neighbor_ids),
            key=lambda row: neighbor_weights.get(int(row["id"]), 0.0),
            reverse=True,
        )
        extra_ids: list[int] = []
        via: dict[int, str] = {}
        weights: dict[int, float] = {}
        excluded = {int(mid) for mid in memory_ids}
        for node in ordered_neighbors:
            refs = [
                part.strip()
                for part in str(node["evidence"] or "").split(",")
                if part.strip().startswith("memory:")
            ]
            for ref in reversed(refs):  # evidence 尾部是最新的引用
                memory_id = int(ref.split(":", 1)[1])
                if memory_id in excluded or memory_id in extra_ids:
                    continue
                extra_ids.append(memory_id)
                via[memory_id] = str(node["name"] or "")
                weights[memory_id] = neighbor_weights.get(int(node["id"]), 0.0)
                break
            if len(extra_ids) >= cap:
                break
        return {"extra_ids": extra_ids[:cap], "via": via, "weights": weights}

    async def snapshot(
        self,
        *,
        scope: MemoryScope | None = None,
        limit_nodes: int = 120,
        limit_edges: int = 240,
        sender_id: str = "",
    ) -> dict[str, Any]:
        """子图快照（可视化用）：带时间与证据字段。"""
        if self._db is None:
            return {"nodes": [], "edges": [], "truncated": False}
        params: list[Any] = []
        where = ""
        if scope is not None:
            where = " WHERE scope_type=? AND scope_id=?"
            params = [scope.scope_type, scope.scope_id]
        if sender_id:
            where = (where + " AND" if where else " WHERE") + " sender_id=?"
            params.append(sender_id)
        rows = await self._db.query(
            f"SELECT * FROM tkg_nodes{where} ORDER BY weight DESC, last_seen DESC LIMIT ?",
            (*params, max(1, int(limit_nodes))),
        )
        nodes = [self._format_node(row) for row in rows]
        ids = [node["id"] for node in nodes]
        truncated = False
        if not ids:
            return {"nodes": [], "edges": [], "truncated": False}
        placeholders = ",".join("?" for _ in ids)
        edge_rows = await self._db.query(
            f"SELECT * FROM tkg_edges WHERE src_id IN ({placeholders}) AND dst_id IN ({placeholders})"
            f" ORDER BY weight DESC LIMIT ?",
            (*ids, *ids, max(1, int(limit_edges))),
        )
        total_edges = await self._db.scalar(
            f"SELECT COUNT(*) FROM tkg_edges WHERE src_id IN ({placeholders}) AND dst_id IN ({placeholders})",
            (*ids, *ids),
            0,
        )
        if int(total_edges or 0) > len(edge_rows):
            truncated = True
        edges = [
            {
                "id": int(row["id"]),
                "src_id": int(row["src_id"]),
                "dst_id": int(row["dst_id"]),
                "relation": str(row["relation"] or "co_occur"),
                "weight": round(float(row["weight"] or 0.0), 4),
                "confidence": round(float(row["confidence"] or 0.0), 4),
                "evidence": str(row["evidence"] or ""),
                "sender_id": str(row["sender_id"] or ""),
                "valid_from": float(row["valid_from"] or 0.0),
                "valid_to": float(row["valid_to"] or 0.0),
            }
            for row in edge_rows
        ]
        return {"nodes": nodes, "edges": edges, "truncated": truncated}

    async def timeline(self, *, limit: int = 20) -> list[dict[str, Any]]:
        """最近发生的关系（时间线回溯）。"""
        if self._db is None:
            return []
        rows = await self._db.query(
            "SELECT * FROM tkg_edges ORDER BY valid_from DESC LIMIT ?",
            (max(1, min(100, int(limit))),),
        )
        node_ids = {int(row["src_id"]) for row in rows} | {int(row["dst_id"]) for row in rows}
        index = await self._node_index(node_ids)
        return [
            {
                "id": int(row["id"]),
                "src": index.get(int(row["src_id"]), {}).get("name", ""),
                "dst": index.get(int(row["dst_id"]), {}).get("name", ""),
                "relation": str(row["relation"] or "co_occur"),
                "weight": round(float(row["weight"] or 0.0), 4),
                "evidence": str(row["evidence"] or ""),
                "sender_id": str(row["sender_id"] or ""),
                "valid_from": float(row["valid_from"] or 0.0),
                "valid_to": float(row["valid_to"] or 0.0),
            }
            for row in rows
        ]

    async def _node_index(self, ids: Iterable[int]) -> dict[int, dict[str, Any]]:
        cleaned = [int(item) for item in ids if int(item) > 0]
        if not cleaned:
            return {}
        placeholders = ",".join("?" for _ in cleaned)
        rows = await self._db.query(
            f"SELECT id, name, canonical FROM tkg_nodes WHERE id IN ({placeholders})",
            tuple(cleaned),
        )
        return {
            int(row["id"]): {
                "name": str(row["name"] or ""),
                "canonical": str(row["canonical"] or ""),
            }
            for row in rows
        }

    # ------------------------------------------------------------------ #

    async def stats(self) -> dict[str, Any]:
        if self._db is None:
            return {"nodes": 0, "edges": 0}
        nodes = await self._db.scalar("SELECT COUNT(*) FROM tkg_nodes", (), 0)
        edges = await self._db.scalar("SELECT COUNT(*) FROM tkg_edges", (), 0)
        recent = await self._db.scalar(
            "SELECT COUNT(*) FROM tkg_edges WHERE valid_from >= ?",
            (self._clock() - 7 * 86400.0,),
            0,
        )
        senders = await self._db.scalar(
            "SELECT COUNT(DISTINCT sender_id) FROM tkg_nodes WHERE sender_id != ''", (), 0
        )
        return {
            "nodes": int(nodes or 0),
            "edges": int(edges or 0),
            "recent_edges_7d": int(recent or 0),
            "senders": int(senders or 0),
            "ready": bool(nodes),
        }

    async def clear_memories(self, memory_ids: Sequence[int]) -> int:
        """回收证据只指向这些记忆的边（归档 / 遗忘时调用）。

        为什么需要：边的 ``evidence`` 只是字符串 ``memory:<id>``，记忆归档后
        没有任何人回收它。实测 18391 条边里 11652 条（63%）指向已归档记忆——
        库越用越大，召回却用不到它们。

        只删「证据里的记忆引用全部落在待清理集合内」的边：一条边若还挂着
        别的活跃记忆（或对话证据），说明它仍有来源，保留。
        多证据边在归档单条记忆时会被保留，属于有意为之的保守策略。
        """
        if self._db is None or not memory_ids:
            return 0
        targets = {int(i) for i in memory_ids}
        ids = sorted(targets)
        rows: list[Any] = []
        for start in range(0, len(ids), 200):
            chunk = ids[start : start + 200]
            clause = " OR ".join("evidence LIKE ?" for _ in chunk)
            rows.extend(
                await self._db.query(
                    f"SELECT id, evidence FROM tkg_edges WHERE {clause}",
                    [f"%memory:{i}%" for i in chunk],
                )
            )
        if not rows:
            return 0
        doomed: list[int] = []
        for row in rows:
            refs = _memory_refs(row["evidence"])
            if refs and set(refs) <= targets:
                doomed.append(int(row["id"]))
        removed = 0
        for start in range(0, len(doomed), 200):
            chunk = doomed[start : start + 200]
            placeholders = ",".join("?" for _ in chunk)
            await self._db.execute(
                f"DELETE FROM tkg_edges WHERE id IN ({placeholders})", chunk
            )
            removed += len(chunk)
        if removed:
            self._debug("时序图谱回收 %s 条指向归档记忆的边", removed)
        return removed

    async def clear(self) -> dict[str, Any]:
        if self._db is None:
            return {"ok": False, "message": "持久层未就绪"}
        await self._db.execute("DELETE FROM tkg_edges")
        cursor = await self._db.execute("DELETE FROM tkg_nodes")
        return {"ok": True, "deleted": int(getattr(cursor, "rowcount", 0) or 0)}

    def _format_node(self, row: Any) -> dict[str, Any]:
        return {
            "id": int(row["id"]),
            "name": str(row["name"] or ""),
            "canonical": str(row["canonical"] or ""),
            "entity_type": str(row["entity_type"] or "topic"),
            "scope": f"{row['scope_type']}:{row['scope_id']}",
            "scope_type": str(row["scope_type"] or ""),
            "scope_id": str(row["scope_id"] or ""),
            "sender_id": str(row["sender_id"] or ""),
            "weight": round(float(row["weight"] or 0.0), 4),
            "mentions": int(row["mentions"] or 0),
            "evidence": str(row["evidence"] or ""),
            "first_seen": float(row["first_seen"] or 0.0),
            "last_seen": float(row["last_seen"] or 0.0),
            "label": str(row["name"] or ""),
        }

    def _debug(self, message: str, *args: Any) -> None:
        if self._logger is not None:
            try:
                self._logger.debug(message, *args)
            except Exception:  # noqa: BLE001
                pass

    def _info(self, message: str, *args: Any) -> None:
        if self._logger is not None:
            try:
                self._logger.info(message, *args)
            except Exception:  # noqa: BLE001
                pass


def _memory_refs(evidence: str) -> list[int]:
    """从证据串里解出全部 ``memory:<id>`` 引用（逗号分隔的多证据）。"""
    refs: list[int] = []
    for token in str(evidence or "").split(","):
        token = token.strip()
        if not token.startswith("memory:"):
            continue
        tail = token.split(":", 1)[1]
        if tail.isdigit():
            refs.append(int(tail))
    return refs


def _merge_evidence(existing: str, new: str, limit: int) -> str:
    """证据链按「最新在尾部」合并，去重并保留最近 ``limit`` 条。"""
    items = [part.strip() for part in str(existing or "").split(",") if part.strip()]
    incoming = str(new or "").strip()
    if incoming:
        items = [item for item in items if item != incoming]
        items.append(incoming)
    return ",".join(items[-max(1, int(limit)) :])


def _guess_type(name: str) -> str:
    """零成本实体类型猜测：只做可解释的形态判断，不调用模型。"""
    text = str(name or "")
    if not text:
        return "topic"
    if text.startswith("@") or (
        2 <= len(text) <= 6 and not any(ch.isdigit() for ch in text) and _is_cjk(text)
    ):
        return "person" if len(text) <= 4 else "topic"
    if any(
        token in text
        for token in ("群", "号", "房间", "实验室", "公司", "学校", "城市", "深圳", "北京", "上海")
    ):
        return "place"
    if any(
        token in text
        for token in ("考研", "论文", "项目", "答辩", "上线", "考试", "生日", "会议", "旅行")
    ):
        return "event"
    return "topic"


def _is_cjk(text: str) -> bool:
    return all("\u4e00" <= ch <= "\u9fff" for ch in text)


__all__ = ["DEFAULT_ENTITY_TYPES", "TemporalGraphService"]
