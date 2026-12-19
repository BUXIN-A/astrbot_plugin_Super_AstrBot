"""仓储层：把 SQL 收敛在少数几个类中。

约定：

- 仓储只接受/返回**普通字典型数据**，不返回 ORM 对象，避免上层被存储细节污染；
- 单条写走 ``Database.execute``（autocommit），需要跨语句原子性时由服务层显式
  使用 ``Database.transaction()``（事务边界与写日志由服务层决定）；
- 时间戳统一由调用方传入（便于测试注入固定时钟）。
"""

from __future__ import annotations

import json
import struct
from typing import Any, Mapping, Sequence

from ..spec.entry_types import DEFAULT_ENTRY_TYPE, ENTRY_TYPES
from ..spec.scopes import MemoryScope
from .db import Database


def _scope_where(scopes: Sequence[MemoryScope], alias: str = "") -> tuple[str, list[Any]]:
    """构造作用域过滤 SQL 片段与参数。"""
    prefix = f"{alias}." if alias else ""
    if not scopes:
        return "0", []
    clauses: list[str] = []
    params: list[Any] = []
    for scope in scopes:
        clauses.append(f"({prefix}scope_type=? AND {prefix}scope_id=?)")
        params.extend([scope.scope_type.value, scope.scope_id])
    return " OR ".join(clauses), params


def _like_pattern(term: str) -> str:
    """把关键词包装成 LIKE 模式并转义通配符。

    不转义时用户输入里的 ``%`` / ``_`` 会被当作通配符，导致匹配范围意外放大。
    """
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def row_to_dict(row: Any) -> dict[str, Any]:
    if row is None:
        return {}
    return {key: row[key] for key in row.keys()}


def rows_to_dicts(rows: Sequence[Any]) -> list[dict[str, Any]]:
    """批量行转字典。"""
    return [row_to_dict(row) for row in rows]


MEMORY_SORT_OPTIONS: dict[str, str] = {
    "created_desc": "created_at DESC, id DESC",
    "created_asc": "created_at ASC, id ASC",
    "updated_desc": "updated_at DESC, id DESC",
    "importance_desc": "importance DESC, id DESC",
    "importance_asc": "importance ASC, id DESC",
    "access_desc": "access_count DESC, id DESC",
    "last_access_desc": "last_access_at DESC, id DESC",
}
"""记忆列表可选排序：``键`` → ``ORDER BY`` 片段（白名单，避免拼接用户输入）。"""

DEFAULT_MEMORY_SORT = "created_desc"


def memory_order_clause(sort: str) -> str:
    """把排序键翻成 SQL；未知键回退默认。"""
    return MEMORY_SORT_OPTIONS.get(sort, MEMORY_SORT_OPTIONS[DEFAULT_MEMORY_SORT])


JOURNAL_SORT_OPTIONS: dict[str, str] = {
    "event_desc": "event_time DESC, id DESC",
    "event_asc": "event_time ASC, id ASC",
    "created_desc": "created_at DESC, id DESC",
}
"""周记列表可选排序。"""

DEFAULT_JOURNAL_SORT = "event_desc"


def journal_order_clause(sort: str) -> str:
    """把周记排序键翻成 SQL；未知键回退默认。"""
    return JOURNAL_SORT_OPTIONS.get(sort, JOURNAL_SORT_OPTIONS[DEFAULT_JOURNAL_SORT])


def _journal_type_filter(entry_type: str) -> tuple[str, list[Any]]:
    """类型过滤 SQL 片段；空值或未登记的类型视为「不限类型」。

    只接受词表内的取值（``ENTRY_TYPES``），因此可以直接参数化拼接，无需转义。
    """
    token = str(entry_type or "").strip().lower()
    if token not in ENTRY_TYPES:
        return "", []
    return " AND entry_type=?", [token]


# --------------------------------------------------------------------------- #
# 记忆
# --------------------------------------------------------------------------- #


_MEMORY_TIER_WHERE: dict[str, str] = {
    # 与 memory/tiers.py 的 classify() 同一口径（只读规则）：
    # archived/forgotten → archive；importance>=0.75 或访问>=3 → core；
    # importance<0.35 → archive；稳定类型且置信/重要度达标 → core；其余 recall。
    "core": (
        "(status NOT IN ('archived','forgotten') AND (COALESCE(importance, 0) >= 0.75"
        " OR COALESCE(access_count, 0) >= 3 OR (kind IN ('preference','insight')"
        " AND COALESCE(confidence, 0) >= 0.8 AND COALESCE(importance, 0) >= 0.6)))"
    ),
    "archive": (
        "(status IN ('archived','forgotten') OR (status NOT IN ('archived','forgotten')"
        " AND COALESCE(importance, 0) < 0.35))"
    ),
    "recall": (
        "(status NOT IN ('archived','forgotten') AND COALESCE(importance, 0) < 0.75"
        " AND COALESCE(access_count, 0) < 3 AND NOT (kind IN ('preference','insight')"
        " AND COALESCE(confidence, 0) >= 0.8 AND COALESCE(importance, 0) >= 0.6)"
        " AND COALESCE(importance, 0) >= 0.35)"
    ),
}
"""层级筛选的 SQL 条件（与面板 ``classify`` 同口径，避免前后端两套规则漂移）。"""


class MemoryRepository:
    """``memories`` 表访问。"""

    def __init__(self, db: Database) -> None:
        self._db = db

    async def insert(
        self,
        *,
        scope_type: str,
        scope_id: str,
        kind: str,
        content: str,
        importance: float,
        confidence: float,
        source: str,
        tags: Sequence[str],
        created_at: float,
        status: str = "active",
        sender_id: str = "",
        sender_name: str = "",
        origin_umo: str = "",
        updated_at: float | None = None,
        last_access_at: float | None = None,
        access_count: int | None = None,
        event_time: float | None = None,
    ) -> int:
        cursor = await self._db.execute(
            "INSERT INTO memories(scope_type, scope_id, kind, content, importance, confidence,"
            " source, tags, created_at, updated_at, last_access_at, access_count, status,"
            " sender_id, sender_name, origin_umo, event_time)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                scope_type,
                scope_id,
                kind,
                content,
                float(importance),
                float(confidence),
                source,
                json.dumps(list(tags), ensure_ascii=False),
                created_at,
                created_at if updated_at is None else float(updated_at),
                0.0 if last_access_at is None else float(last_access_at),
                0 if access_count is None else int(access_count),
                status,
                sender_id,
                sender_name,
                origin_umo,
                created_at if event_time is None else float(event_time),
            ),
        )
        return int(cursor.lastrowid)

    async def get(self, memory_id: int) -> dict[str, Any] | None:
        row = await self._db.query_one("SELECT * FROM memories WHERE id=?", (memory_id,))
        return None if row is None else row_to_dict(row)

    async def get_many(self, ids: Sequence[int]) -> list[dict[str, Any]]:
        if not ids:
            return []
        placeholders = ",".join("?" for _ in ids)
        rows = await self._db.query(
            f"SELECT * FROM memories WHERE id IN ({placeholders})", list(ids)
        )
        return [row_to_dict(row) for row in rows]

    async def update_fields(self, memory_id: int, **fields: Any) -> None:
        if not fields:
            return
        allowed = {
            "content",
            "kind",
            "importance",
            "confidence",
            "source",
            "status",
            "tags",
            "updated_at",
            "last_access_at",
            "access_count",
        }
        assignments: list[str] = []
        params: list[Any] = []
        for key, value in fields.items():
            if key not in allowed:
                continue
            if key == "tags" and not isinstance(value, str):
                value = json.dumps(list(value or []), ensure_ascii=False)
            assignments.append(f"{key}=?")
            params.append(value)
        if not assignments:
            return
        params.append(memory_id)
        await self._db.execute(f"UPDATE memories SET {', '.join(assignments)} WHERE id=?", params)

    async def touch_access(self, ids: Sequence[int], at: float) -> None:
        """更新访问时间与计数（单条 SQL，避免读改写竞争）。"""
        if not ids:
            return
        placeholders = ",".join("?" for _ in ids)
        await self._db.execute(
            f"UPDATE memories SET last_access_at=?, access_count=access_count+1"
            f" WHERE id IN ({placeholders})",
            [at, *ids],
        )

    async def delete(self, memory_id: int) -> bool:
        cursor = await self._db.execute("DELETE FROM memories WHERE id=?", (memory_id,))
        return bool(getattr(cursor, "rowcount", 0))

    async def set_status(self, memory_id: int, status: str, *, at: float) -> None:
        await self._db.execute(
            "UPDATE memories SET status=?, updated_at=? WHERE id=?", (status, at, memory_id)
        )

    async def update_status_bulk(self, ids: Sequence[int], status: str, *, at: float) -> int:
        """批量改状态（反思消费缓冲记忆、归档、遗忘都用它）。"""
        if not ids:
            return 0
        placeholders = ",".join("?" for _ in ids)
        result = await self._db.execute(
            f"UPDATE memories SET status=?, updated_at=? WHERE id IN ({placeholders})",
            [status, at, *ids],
        )
        return int(result.rowcount or 0)

    async def list_by_status(
        self,
        scopes: Sequence[MemoryScope],
        *,
        status: str,
        limit: int,
        ascending: bool = True,
    ) -> list[dict[str, Any]]:
        """按状态取列表。``status='buffered'`` 即「待反思的对话缓冲」。"""
        where, params = _scope_where(scopes)
        order = "ASC" if ascending else "DESC"
        rows = await self._db.query(
            f"SELECT * FROM memories WHERE status=? AND ({where})"
            f" ORDER BY created_at {order} LIMIT ?",
            [status, *params, limit],
        )
        return [row_to_dict(row) for row in rows]

    async def trim_status(self, scopes: Sequence[MemoryScope], *, status: str, keep: int) -> int:
        """只保留最新 ``keep`` 条指定状态记录，其余删除（对话缓冲控量）。"""
        if keep <= 0:
            return 0
        where, params = _scope_where(scopes)
        result = await self._db.execute(
            f"DELETE FROM memories WHERE status=? AND ({where}) AND id NOT IN ("
            f" SELECT id FROM memories WHERE status=? AND ({where})"
            f" ORDER BY created_at DESC LIMIT ?)",
            [status, *params, status, *params, keep],
        )
        return int(result.rowcount or 0)

    async def count_by_status(self, scopes: Sequence[MemoryScope], status: str) -> int:
        where, params = _scope_where(scopes)
        return int(
            await self._db.scalar(
                f"SELECT COUNT(*) FROM memories WHERE status=? AND ({where})",
                [status, *params],
                default=0,
            )
        )

    async def count_by_status_all(self, status: str) -> int:
        """跨**全部作用域**统计指定状态的行数（不受 scope 过滤影响）。

        与 ``count_by_status`` 的区别：后者按给定作用域并集过滤，前者是「整库总量」。
        存在的原因是 ``basic.default_scope=session`` 会把缓冲切成许多互不可见的小作用域，
        单作用域计数无法反映「其实已经攒了很多待反思内容」。
        """
        return int(
            await self._db.scalar(
                "SELECT COUNT(*) FROM memories WHERE status=?", (status,), default=0
            )
        )

    async def purge_status_before(
        self, scopes: Sequence[MemoryScope], *, status: str, before: float
    ) -> int:
        """清理早于某时间点的指定状态记录（防止缓冲无限增长）。"""
        where, params = _scope_where(scopes)
        result = await self._db.execute(
            f"DELETE FROM memories WHERE status=? AND created_at<? AND ({where})",
            [status, before, *params],
        )
        return int(result.rowcount or 0)

    async def purge_archived_capture(self, *, before: float) -> int:
        """删除保留期之外的「已消费对话流水」。

        为什么需要：``consume_buffer`` 只是把 capture 行改成 archived，全库没有
        任何一处删除它们——实测 1855 行记忆里 1200 行是已消费的流水墓碑，
        占行数 67%、正文却只有 35 字/条。这类行不参与检索、不建索引，
        留着只是把表撑大。只动 ``source='capture'``，事实与叙事一概不碰。
        """
        result = await self._db.execute(
            "DELETE FROM memories WHERE source='capture'"
            " AND status IN ('archived','forgotten') AND created_at<?",
            (float(before),),
        )
        return int(result.rowcount or 0)

    async def all_scopes(self, *, status: str = "active") -> list[tuple[str, str]]:
        """列出存在数据的作用域，供维护任务遍历。"""
        rows = await self._db.query(
            "SELECT DISTINCT scope_type, scope_id FROM memories WHERE status=?", (status,)
        )
        return [(str(row["scope_type"]), str(row["scope_id"])) for row in rows]

    async def list_maintenance_after(
        self, *, status: str, after_id: int, limit: int
    ) -> list[dict[str, Any]]:
        """按主键 keyset 分页（衰减/重建索引等维护任务专用）。

        用 keyset 而非 OFFSET：维护任务会更新 ``updated_at``，OFFSET 分页会因排序变化
        导致漏处理或重复处理。
        """
        rows = await self._db.query(
            "SELECT * FROM memories WHERE status=? AND id>? ORDER BY id ASC LIMIT ?",
            (status, after_id, limit),
        )
        return [row_to_dict(row) for row in rows]

    async def list_consolidation_candidates(
        self,
        *,
        max_importance: float,
        created_before: float,
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        """整合候选：active、重要度低、足够旧；按作用域+时间排序，便于顺序分组。

        排除 journal（周记有独立生命周期）与已整合产物（按 source 排除，避免反复吞并）。
        排除反思叙事（kind='episode' AND source='reflection'）：叙事是「一条生长中的
        生命线」，只能由反思续写/压缩，被整合器当素材折叠掉就等于把记忆的年轮抹了
        ——实测叙事初始重要度 0.6，按 0.02/天衰减约 9 天就跌破 0.5 成为候选，
        随后被总结成 insight、原叙事归档，于是又得从零重开一条。
        字面量与 ``memory.models`` 的常量对应（storage 不反向依赖 memory）。
        """
        rows = await self._db.query(
            "SELECT * FROM memories "
            "WHERE status = 'active' AND importance <= ? AND created_at <= ? "
            "AND kind != 'journal' AND source != 'consolidation' "
            "AND NOT (kind = 'episode' AND source = 'reflection') "
            "ORDER BY scope_type ASC, scope_id ASC, created_at ASC "
            "LIMIT ?",
            (float(max_importance), float(created_before), int(limit)),
        )
        return [row_to_dict(row) for row in rows]

    async def latest_reflection_episode(
        self,
        scopes: Sequence[MemoryScope],
        *,
        created_after: float,
    ) -> dict[str, Any] | None:
        """取最近一条「反思产出的叙事记忆」（叙事续写的基础）。

        字面量对应：kind='episode'、source='reflection'、status='active'。
        只看 ``created_after`` 之后创建的：太旧的叙事不再续写（另起一条新叙事），
        避免「一条记忆无限生长」跨度失控。
        """
        where, params = _scope_where(scopes)
        row = await self._db.query_one(
            f"SELECT * FROM memories "
            f"WHERE ({where}) AND kind = 'episode' AND source = 'reflection' "
            f"AND status = 'active' AND created_at >= ? "
            f"ORDER BY created_at DESC, id DESC LIMIT 1",
            [*params, float(created_after)],
        )
        return None if row is None else row_to_dict(row)

    # ------------------------------------------------------------------ #
    # 作用域分布与迁移（跨会话识别用户的核心维护动作）
    # ------------------------------------------------------------------ #

    async def scope_distribution(self, *, limit: int = 50) -> dict[str, Any]:
        """作用域分布：按类型汇总状态数 + 活跃作用域明细。

        「可归属」一列是关键：只有带 ``sender_id`` 的记忆才能迁到 ``user`` 作用域，
        历史记忆大多为空——这正是迁移必须先看分布、再动手的原因。
        """
        by_type = await self._db.query(
            "SELECT scope_type, status, COUNT(*) AS total FROM memories GROUP BY scope_type, status"
        )
        types: dict[str, dict[str, int]] = {}
        for row in by_type:
            bucket = types.setdefault(str(row["scope_type"]), {})
            bucket[str(row["status"])] = int(row["total"])

        detail = await self._db.query(
            "SELECT scope_type, scope_id, COUNT(*) AS total,"
            " SUM(CASE WHEN status='active' THEN 1 ELSE 0 END) AS active,"
            " SUM(CASE WHEN sender_id<>'' THEN 1 ELSE 0 END) AS attributed,"
            " MAX(created_at) AS last_at"
            " FROM memories GROUP BY scope_type, scope_id"
            " ORDER BY total DESC LIMIT ?",
            (int(limit),),
        )
        scopes = [
            {
                "scope_type": str(row["scope_type"]),
                "scope_id": str(row["scope_id"]),
                "total": int(row["total"] or 0),
                "active": int(row["active"] or 0),
                "attributed": int(row["attributed"] or 0),
                "last_at": float(row["last_at"] or 0.0),
            }
            for row in detail
        ]
        return {"types": types, "scopes": scopes}

    async def migrate_scope(
        self,
        *,
        to: str,
        from_scope_type: str = "",
        ids: Sequence[int] | None = None,
        only_attributed: bool = True,
        dry_run: bool = True,
    ) -> dict[str, int]:
        """把符合条件的记忆迁到新作用域（或归档）。

        ``to`` 取值：

        - ``user``：``scope_id`` 改写为该条记忆的 ``sender_id``——只能处理带身份的记忆；
        - ``global``：整体提升为全局可见（隐私风险由调用方在界面上提示）；
        - ``archive``：仅归档，作用域不动；
        - ``user_else_archive``：能归属的迁到 user，其余归档（迁移报告推荐的处置）。

        返回值语义（``dry_run`` 时给的是**计划值**，便于先预览再落库）：

        - ``matched``：符合条件的记录总数（不含「必须有身份」这一附加条件）；
        - ``attributed``：其中带 ``sender_id``、可归属到用户的条数；
        - ``moved`` / ``archived``：将迁到 user / 将归档的条数；
        - ``skipped``：既不迁移也不归档的条数（例如 ``to=user`` 且无身份的记录）。
        """
        clauses: list[str] = []
        params: list[Any] = []
        if from_scope_type:
            clauses.append("scope_type=?")
            params.append(from_scope_type)
        if ids:
            placeholders = ",".join("?" for _ in ids)
            clauses.append(f"id IN ({placeholders})")
            params.extend(int(item) for item in ids)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        attributed_sql = f"{where} AND sender_id<>''" if where else " WHERE sender_id<>''"

        matched = int(
            await self._db.scalar(f"SELECT COUNT(*) FROM memories{where}", params, default=0)
        )
        attributed = int(
            await self._db.scalar(
                f"SELECT COUNT(*) FROM memories{attributed_sql}", params, default=0
            )
        )
        plan = self._migration_plan(
            to=to, matched=matched, attributed=attributed, only_attributed=only_attributed
        )
        stats: dict[str, int] = {"matched": matched, "attributed": attributed, **plan}
        if dry_run or matched == 0:
            return stats

        if to == "user":
            target_sql = attributed_sql if only_attributed else where
            cursor = await self._db.execute(
                f"UPDATE memories SET scope_type='user', scope_id=sender_id{target_sql}", params
            )
            stats["moved"] = int(cursor.rowcount or 0)
            return stats

        if to == "global":
            cursor = await self._db.execute(
                f"UPDATE memories SET scope_type='global', scope_id='*'{where}", params
            )
            stats["moved"] = int(cursor.rowcount or 0)
            return stats

        if to == "archive":
            cursor = await self._db.execute(f"UPDATE memories SET status='archived'{where}", params)
            stats["archived"] = int(cursor.rowcount or 0)
            return stats

        if to == "user_else_archive":
            # 两条 UPDATE 必须同事务：第二条失败时若第一条已提交，会留下
            # 「一部分已归属 user、另一部分仍是旧作用域」的半迁移状态。
            rest_sql = f"{where} AND sender_id=''" if where else " WHERE sender_id=''"
            async with self._db.transaction() as tx:
                moved = await tx.execute(
                    f"UPDATE memories SET scope_type='user', scope_id=sender_id{attributed_sql}",
                    params,
                )
                archived = await tx.execute(
                    f"UPDATE memories SET status='archived'{rest_sql}", params
                )
            stats["moved"] = int(moved.rowcount or 0)
            stats["archived"] = int(archived.rowcount or 0)
            return stats

        raise ValueError(f"不支持的作用域迁移目标：{to}")

    @staticmethod
    def _migration_plan(
        *, to: str, matched: int, attributed: int, only_attributed: bool
    ) -> dict[str, int]:
        """按目标算出「将迁移/将归档/将跳过」的条数（预览与执行共用一份口径）。"""
        if to == "user":
            moved = attributed if only_attributed else matched
            return {"moved": moved, "archived": 0, "skipped": matched - moved}
        if to == "global":
            return {"moved": matched, "archived": 0, "skipped": 0}
        if to == "archive":
            return {"moved": 0, "archived": matched, "skipped": 0}
        return {"moved": attributed, "archived": matched - attributed, "skipped": 0}

    async def count(
        self, scopes: Sequence[MemoryScope] | None = None, *, status: str = "active"
    ) -> int:
        if scopes:
            where, params = _scope_where(scopes)
            sql = f"SELECT COUNT(*) FROM memories WHERE status=? AND ({where})"
            return int(await self._db.scalar(sql, [status, *params], default=0))
        return int(
            await self._db.scalar(
                "SELECT COUNT(*) FROM memories WHERE status=?", (status,), default=0
            )
        )

    async def list_recent(
        self,
        scopes: Sequence[MemoryScope],
        *,
        limit: int,
        status: str = "active",
    ) -> list[dict[str, Any]]:
        where, params = _scope_where(scopes)
        rows = await self._db.query(
            f"SELECT * FROM memories WHERE status=? AND ({where}) ORDER BY created_at DESC LIMIT ?",
            [status, *params, limit],
        )
        return [row_to_dict(row) for row in rows]

    async def list_page(
        self,
        scopes: Sequence[MemoryScope],
        *,
        offset: int,
        limit: int,
        keyword: str = "",
        status: str = "active",
    ) -> list[dict[str, Any]]:
        """面板用的分页查询（关键词为简单的 LIKE 过滤）。"""
        clauses = ["status=?"]
        params: list[Any] = [status]
        where, scope_params = _scope_where(scopes)
        clauses.append(f"({where})")
        params.extend(scope_params)
        if keyword:
            clauses.append("content LIKE ? ESCAPE '\\'")
            params.append(_like_pattern(keyword))
        params.extend([limit, offset])
        rows = await self._db.query(
            f"SELECT * FROM memories WHERE {' AND '.join(clauses)}"
            " ORDER BY created_at DESC LIMIT ? OFFSET ?",
            params,
        )
        return [row_to_dict(row) for row in rows]

    async def list_all_page(
        self,
        *,
        offset: int,
        limit: int,
        keyword: str = "",
        status: str = "active",
        exclude_status: str = "",
        kind: str = "",
        source: str = "",
        sender_id: str = "",
        tier: str = "",
        sort: str = DEFAULT_MEMORY_SORT,
    ) -> list[dict[str, Any]]:
        """跨作用域分页（面板总览用），支持按状态/类型/来源/发送者/层级/关键词过滤与排序。

        ``status`` 为空表示不过滤状态；``exclude_status`` 用于反向排除
        （面板「全部」用它排除对话缓冲，避免原始聊天碎片混进记忆列表）。
        ``tier`` 在 SQL 层过滤（``core`` / ``recall`` / ``archive``）——放在前端
        过滤只能过滤「本批最多 100 条」，翻页时会静默漏数据。
        """
        clauses: list[str] = []
        params: list[Any] = []
        if status:
            clauses.append("status=?")
            params.append(status)
        if exclude_status:
            clauses.append("status != ?")
            params.append(exclude_status)
        if kind:
            clauses.append("kind=?")
            params.append(kind)
        if source:
            clauses.append("source=?")
            params.append(source)
        if sender_id:
            clauses.append("sender_id=?")
            params.append(sender_id)
        tier_clause = _MEMORY_TIER_WHERE.get(str(tier or "").strip().lower(), "")
        if tier_clause:
            clauses.append(tier_clause)
        if keyword:
            clauses.append("content LIKE ? ESCAPE '\\'")
            params.append(_like_pattern(keyword))
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        params.extend([limit, offset])
        rows = await self._db.query(
            f"SELECT * FROM memories{where} ORDER BY {memory_order_clause(sort)} LIMIT ? OFFSET ?",
            params,
        )
        return rows_to_dicts(rows)

    async def count_filtered(
        self,
        *,
        status: str = "active",
        exclude_status: str = "",
        kind: str = "",
        source: str = "",
        keyword: str = "",
        sender_id: str = "",
        tier: str = "",
    ) -> int:
        """与 ``list_all_page`` 同条件的总数（面板分页需要）。``status`` 为空表示不过滤。"""
        clauses: list[str] = []
        params: list[Any] = []
        if status:
            clauses.append("status=?")
            params.append(status)
        if exclude_status:
            clauses.append("status != ?")
            params.append(exclude_status)
        if kind:
            clauses.append("kind=?")
            params.append(kind)
        if source:
            clauses.append("source=?")
            params.append(source)
        if sender_id:
            clauses.append("sender_id=?")
            params.append(sender_id)
        tier_clause = _MEMORY_TIER_WHERE.get(str(tier or "").strip().lower(), "")
        if tier_clause:
            clauses.append(tier_clause)
        if keyword:
            clauses.append("content LIKE ? ESCAPE '\\'")
            params.append(_like_pattern(keyword))
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        return int(
            await self._db.scalar(
                f"SELECT COUNT(*) FROM memories{where}",
                params,
                default=0,
            )
        )

    async def count_all(self, *, status: str = "active") -> int:
        return int(
            await self._db.scalar(
                "SELECT COUNT(*) FROM memories WHERE status=?", (status,), default=0
            )
        )

    async def export_by_source(
        self,
        source: str = "",
        *,
        limit: int = 100_000,
        status: str = "active",
    ) -> list[dict[str, Any]]:
        """按来源导出记忆（面板导出 JSON 用）；只导面板可见状态，已遗忘的不导出。

        ``source`` 为空串时不限来源（记忆页全量导出用）。
        """
        clauses: list[str] = []
        params: list[Any] = []
        if source:
            clauses.append("source=?")
            params.append(source)
        if status:
            clauses.append("status=?")
            params.append(status)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = await self._db.query(
            f"SELECT * FROM memories{where} ORDER BY created_at DESC LIMIT ?",
            (*params, limit),
        )
        return rows_to_dicts(rows)

    async def export_visible(
        self,
        *,
        limit: int = 100_000,
        exclude: tuple[str, ...] = ("forgotten", "buffered"),
    ) -> list[dict[str, Any]]:
        """导出全部「有效」记忆（排除已遗忘与对话缓冲，备份用）。"""
        clauses: list[str] = []
        params: list[Any] = []
        if exclude:
            placeholders = ",".join("?" for _ in exclude)
            clauses.append(f"status NOT IN ({placeholders})")
            params.extend(exclude)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = await self._db.query(
            f"SELECT * FROM memories{where} ORDER BY created_at DESC LIMIT ?",
            (*params, limit),
        )
        return rows_to_dicts(rows)

    async def index_tokens(self, memory_id: int, tokens_text: str) -> None:
        if not self._db.fts_available:
            return
        await self._db.execute("DELETE FROM memory_index WHERE rowid=?", (memory_id,))
        if tokens_text:
            await self._db.execute(
                "INSERT INTO memory_index(rowid, tokens) VALUES (?,?)", (memory_id, tokens_text)
            )

    async def clear_index(self) -> int:
        """清空整张 FTS 索引（整库/覆盖恢复前调用）。

        覆盖恢复会把 ``memories`` 整表重灌，但 FTS 是独立虚拟表、行按 rowid 关联：
        残留的 token 会挂到「同 id 的新记忆」上，造成检索命中错内容或漏命中。
        因此覆盖前必须清空，随后按新正文重建。
        """
        if not self._db.fts_available:
            return 0
        cursor = await self._db.execute("DELETE FROM memory_index")
        return int(getattr(cursor, "rowcount", 0) or 0)

    async def delete_index_many(self, ids: Sequence[int]) -> None:
        """批量删除 FTS 索引（批量归档/遗忘时避免逐条删除）。"""
        if not ids or not self._db.fts_available:
            return
        placeholders = ",".join("?" for _ in ids)
        await self._db.execute(
            f"DELETE FROM memory_index WHERE rowid IN ({placeholders})", list(ids)
        )

    async def fts_search(
        self,
        scopes: Sequence[MemoryScope],
        match_query: str,
        *,
        limit: int,
    ) -> list[tuple[int, float]]:
        """返回 ``[(memory_id, bm25_score)]``，分数越小越相关。"""
        if not self._db.fts_available or not match_query:
            return []
        where, params = _scope_where(scopes, alias="m")
        sql = (
            "SELECT m.id AS id, bm25(memory_index) AS score"
            " FROM memory_index JOIN memories m ON m.id = memory_index.rowid"
            " WHERE memory_index MATCH ? AND m.status='active' AND ("
            + where
            + ") ORDER BY score LIMIT ?"
        )
        rows = await self._db.query(sql, [match_query, *params, limit])
        return [(int(row["id"]), float(row["score"])) for row in rows]

    async def like_search(
        self,
        scopes: Sequence[MemoryScope],
        terms: Sequence[str],
        *,
        limit: int,
    ) -> list[int]:
        """FTS 不可用时的降级检索。"""
        if not terms:
            return []
        where, params = _scope_where(scopes)
        term_clauses = " OR ".join("content LIKE ? ESCAPE '\\'" for _ in terms)
        rows = await self._db.query(
            f"SELECT id FROM memories WHERE status='active' AND ({where})"
            f" AND ({term_clauses}) ORDER BY created_at DESC LIMIT ?",
            [*params, *[_like_pattern(term) for term in terms], limit],
        )
        return [int(row["id"]) for row in rows]


# --------------------------------------------------------------------------- #
# 向量
# --------------------------------------------------------------------------- #


class VectorRepository:
    """``memory_vectors`` 表访问。向量以 ``float32`` 小端字节序列存储。"""

    def __init__(self, db: Database) -> None:
        self._db = db

    @staticmethod
    def encode(vector: Sequence[float]) -> bytes:
        return struct.pack(f"<{len(vector)}f", *vector)

    @staticmethod
    def decode(blob: bytes, dim: int) -> list[float]:
        if not blob or dim <= 0:
            return []
        try:
            return list(struct.unpack(f"<{dim}f", blob))
        except struct.error:
            return []

    async def upsert(
        self, memory_id: int, fingerprint: str, vector: Sequence[float], *, at: float
    ) -> None:
        await self._db.execute(
            "INSERT INTO memory_vectors(memory_id, fingerprint, dim, vector, updated_at)"
            " VALUES (?,?,?,?,?)"
            " ON CONFLICT(memory_id) DO UPDATE SET fingerprint=excluded.fingerprint,"
            " dim=excluded.dim, vector=excluded.vector, updated_at=excluded.updated_at",
            (memory_id, fingerprint, len(vector), self.encode(vector), at),
        )

    async def delete_many(self, ids: Sequence[int]) -> int:
        """批量删除向量（批量归档/遗忘时避免逐条删除）。"""
        if not ids:
            return 0
        placeholders = ",".join("?" for _ in ids)
        result = await self._db.execute(
            f"DELETE FROM memory_vectors WHERE memory_id IN ({placeholders})", list(ids)
        )
        return int(result.rowcount or 0)

    async def load_scoped(
        self, fingerprint: str, scopes: Sequence[MemoryScope], *, limit: int
    ) -> list[tuple[int, int, bytes]]:
        """按作用域加载可用向量（仅 ``active`` 记忆）。

        必须在 SQL 层与 ``memories`` 联结后按作用域过滤：若先全库取 ``limit`` 条
        再在应用层过滤，其它作用域的向量会挤占扫描额度，当前作用域的向量可能
        一条都取不到（进而让向量路静默失效）。
        """
        where, params = _scope_where(scopes, alias="m")
        rows = await self._db.query(
            "SELECT v.memory_id AS memory_id, v.dim AS dim, v.vector AS vector"
            " FROM memory_vectors v JOIN memories m ON m.id = v.memory_id"
            f" WHERE v.fingerprint=? AND m.status='active' AND ({where})"
            " ORDER BY v.updated_at DESC LIMIT ?",
            [fingerprint, *params, limit],
        )
        return [(int(row["memory_id"]), int(row["dim"]), bytes(row["vector"])) for row in rows]

    async def count(self, fingerprint: str | None = None) -> int:
        if fingerprint:
            return int(
                await self._db.scalar(
                    "SELECT COUNT(*) FROM memory_vectors WHERE fingerprint=?",
                    (fingerprint,),
                    default=0,
                )
            )
        return int(await self._db.scalar("SELECT COUNT(*) FROM memory_vectors", default=0))

    async def clear(self, fingerprint: str | None = None) -> int:
        if fingerprint:
            cursor = await self._db.execute(
                "DELETE FROM memory_vectors WHERE fingerprint=?", (fingerprint,)
            )
        else:
            cursor = await self._db.execute("DELETE FROM memory_vectors")
        return int(cursor.rowcount or 0)

    async def delete_other_fingerprints(self, fingerprint: str) -> int:
        """删除与给定指纹不同的所有向量（模型更换后旧向量失效）。"""
        result = await self._db.execute(
            "DELETE FROM memory_vectors WHERE fingerprint<>?", (fingerprint,)
        )
        return int(result.rowcount or 0)


# --------------------------------------------------------------------------- #
# 周记
# --------------------------------------------------------------------------- #


class JournalRepository:
    """``journals`` 表访问（现实桥：周记 / 日记 / 随笔共用）。"""

    def __init__(self, db: Database) -> None:
        self._db = db

    async def insert(
        self,
        *,
        scope_type: str,
        scope_id: str,
        content: str,
        tags: Sequence[str],
        emotion: int | None,
        event_time: float,
        memory_id: int | None,
        created_at: float,
        title: str = "",
        entry_type: str = DEFAULT_ENTRY_TYPE,
    ) -> int:
        cursor = await self._db.execute(
            "INSERT INTO journals(scope_type, scope_id, content, tags, emotion, event_time,"
            " memory_id, created_at, title, entry_type) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                scope_type,
                scope_id,
                content,
                json.dumps(list(tags), ensure_ascii=False),
                emotion,
                event_time,
                memory_id,
                created_at,
                title,
                entry_type,
            ),
        )
        return int(cursor.lastrowid)

    async def get(self, journal_id: int) -> dict[str, Any] | None:
        row = await self._db.query_one("SELECT * FROM journals WHERE id=?", (journal_id,))
        return None if row is None else row_to_dict(row)

    async def list_recent(
        self, scopes: Sequence[MemoryScope], *, limit: int, entry_type: str = ""
    ) -> list[dict[str, Any]]:
        where, params = _scope_where(scopes)
        suffix, extra = _journal_type_filter(entry_type)
        rows = await self._db.query(
            f"SELECT * FROM journals WHERE ({where}){suffix} ORDER BY event_time DESC LIMIT ?",
            [*params, *extra, limit],
        )
        return [row_to_dict(row) for row in rows]

    async def list_between(
        self, scopes: Sequence[MemoryScope], *, start: float, end: float, limit: int = 200
    ) -> list[dict[str, Any]]:
        where, params = _scope_where(scopes)
        rows = await self._db.query(
            f"SELECT * FROM journals WHERE ({where}) AND event_time>=? AND event_time<?"
            " ORDER BY event_time ASC LIMIT ?",
            [*params, start, end, limit],
        )
        return [row_to_dict(row) for row in rows]

    async def list_page(
        self,
        scopes: Sequence[MemoryScope],
        *,
        offset: int,
        limit: int,
        entry_type: str = "",
    ) -> list[dict[str, Any]]:
        where, params = _scope_where(scopes)
        suffix, extra = _journal_type_filter(entry_type)
        rows = await self._db.query(
            f"SELECT * FROM journals WHERE ({where}){suffix}"
            " ORDER BY event_time DESC LIMIT ? OFFSET ?",
            [*params, *extra, limit, offset],
        )
        return [row_to_dict(row) for row in rows]

    async def update(
        self,
        journal_id: int,
        *,
        content: str,
        tags: Sequence[str] | None = None,
        emotion: int | None = None,
        title: str | None = None,
        entry_type: str | None = None,
    ) -> bool:
        """更新记录内容/标签/情绪/标题/类型；``None`` 表示保持不变。"""
        assignments = ["content=?"]
        params: list[Any] = [content]
        if tags is not None:
            assignments.append("tags=?")
            params.append(json.dumps(list(tags), ensure_ascii=False))
        if emotion is not None:
            assignments.append("emotion=?")
            params.append(emotion)
        if title is not None:
            assignments.append("title=?")
            params.append(title)
        if entry_type is not None:
            assignments.append("entry_type=?")
            params.append(entry_type)
        params.append(journal_id)
        cursor = await self._db.execute(
            f"UPDATE journals SET {', '.join(assignments)} WHERE id=?", params
        )
        return bool(getattr(cursor, "rowcount", 0))

    async def export_all(
        self,
        *,
        limit: int = 100_000,
        ids: Sequence[int] | None = None,
        entry_type: str = "",
        keyword: str = "",
    ) -> list[dict[str, Any]]:
        """导出记录（跨作用域）。

        ``ids`` 非空时只导出这些条目（面板勾选导出）；否则按 ``entry_type`` /
        ``keyword`` 筛选导出，两者都为空即全量导出。
        """
        where, params = self._journal_filter(keyword, entry_type)
        if ids:
            placeholders = ",".join("?" for _ in ids)
            where = f"({where}) AND id IN ({placeholders})"
            params.extend(int(item) for item in ids)
        params.append(limit)
        rows = await self._db.query(
            f"SELECT * FROM journals WHERE {where} ORDER BY event_time DESC LIMIT ?", params
        )
        return rows_to_dicts(rows)

    async def delete(self, journal_id: int) -> bool:
        cursor = await self._db.execute("DELETE FROM journals WHERE id=?", (journal_id,))
        return bool(getattr(cursor, "rowcount", 0))

    async def count(self, scopes: Sequence[MemoryScope]) -> int:
        where, params = _scope_where(scopes)
        return int(
            await self._db.scalar(
                f"SELECT COUNT(*) FROM journals WHERE ({where})", params, default=0
            )
        )

    async def all_scopes(self) -> list[tuple[str, str]]:
        """列出存在记录的作用域（供周度洞察遍历）。"""
        rows = await self._db.query("SELECT DISTINCT scope_type, scope_id FROM journals")
        return [(str(row["scope_type"]), str(row["scope_id"])) for row in rows]

    async def list_all_page(
        self,
        *,
        offset: int,
        limit: int,
        keyword: str = "",
        sort: str = DEFAULT_JOURNAL_SORT,
        entry_type: str = "",
    ) -> list[dict[str, Any]]:
        """跨作用域分页（面板总览用），支持关键词、类型过滤与排序。"""
        where, params = self._journal_filter(keyword, entry_type)
        params.extend([limit, offset])
        rows = await self._db.query(
            f"SELECT * FROM journals WHERE {where}"
            f" ORDER BY {journal_order_clause(sort)} LIMIT ? OFFSET ?",
            params,
        )
        return rows_to_dicts(rows)

    async def count_all(self, *, keyword: str = "", entry_type: str = "") -> int:
        where, params = self._journal_filter(keyword, entry_type)
        return int(
            await self._db.scalar(f"SELECT COUNT(*) FROM journals WHERE {where}", params, default=0)
        )

    async def count_by_type(self) -> dict[str, int]:
        """各类型条目数（面板筛选下拉显示计数用）。"""
        rows = await self._db.query(
            "SELECT entry_type, COUNT(*) AS total FROM journals GROUP BY entry_type"
        )
        return {str(row["entry_type"]): int(row["total"]) for row in rows}

    async def migrate_scope(
        self, *, scope_type: str, to_scope_type: str, to_scope_id: str, dry_run: bool = True
    ) -> dict[str, int]:
        """把某作用域类型下的现实桥记录整体迁到目标作用域（与记忆迁移同批执行）。"""
        matched = int(
            await self._db.scalar(
                "SELECT COUNT(*) FROM journals WHERE scope_type=?", (scope_type,), default=0
            )
        )
        if dry_run or matched == 0:
            return {"matched": matched, "moved": 0}
        cursor = await self._db.execute(
            "UPDATE journals SET scope_type=?, scope_id=? WHERE scope_type=?",
            (to_scope_type, to_scope_id, scope_type),
        )
        return {"matched": matched, "moved": int(getattr(cursor, "rowcount", 0) or 0)}

    @staticmethod
    def _journal_filter(keyword: str = "", entry_type: str = "") -> tuple[str, list[Any]]:
        """记录过滤：类型精确匹配，关键词命中标题/正文/标签任一即可。"""
        clauses: list[str] = []
        params: list[Any] = []
        token = str(entry_type or "").strip().lower()
        if token in ENTRY_TYPES:
            clauses.append("entry_type=?")
            params.append(token)
        if keyword:
            pattern = _like_pattern(keyword)
            clauses.append(
                "(title LIKE ? ESCAPE '\\' OR content LIKE ? ESCAPE '\\'"
                " OR tags LIKE ? ESCAPE '\\')"
            )
            params.extend([pattern, pattern, pattern])
        return (" AND ".join(clauses) if clauses else "1"), params


# --------------------------------------------------------------------------- #
# 身份观测
# --------------------------------------------------------------------------- #


class IdentityRepository:
    """``identity_seen`` 表访问：观测「谁在哪个会话里说过话」。

    存在的意义是让「平台用户标识是否跨会话稳定」变成可观察的事实，
    而不是靠猜——这决定了能不能把记忆作用域切到 ``user``。
    """

    def __init__(self, db: Database) -> None:
        self._db = db

    async def observe(
        self,
        *,
        umo: str,
        platform: str = "",
        sender_id: str = "",
        sender_name: str = "",
        scope_type: str = "",
        scope_id: str = "",
        user_key: str = "",
        now: float,
    ) -> None:
        """记录一次身份观测（同一 umo 只保留一行，累积事件数与时间窗）。"""
        await self._db.execute(
            "INSERT INTO identity_seen(umo, platform, sender_id, sender_name, scope_type,"
            " scope_id, user_key, first_seen, last_seen, events)"
            " VALUES (?,?,?,?,?,?,?,?,?,1)"
            " ON CONFLICT(umo) DO UPDATE SET"
            " platform=excluded.platform, sender_id=excluded.sender_id,"
            " sender_name=excluded.sender_name, scope_type=excluded.scope_type,"
            " scope_id=excluded.scope_id, user_key=excluded.user_key,"
            " last_seen=excluded.last_seen, events=identity_seen.events+1",
            (
                umo,
                platform,
                sender_id,
                sender_name,
                scope_type,
                scope_id,
                user_key,
                now,
                now,
            ),
        )

    async def list_all(self, *, limit: int = 200) -> list[dict[str, Any]]:
        rows = await self._db.query(
            "SELECT * FROM identity_seen ORDER BY last_seen DESC LIMIT ?", (int(limit),)
        )
        return rows_to_dicts(rows)

    async def count(self) -> int:
        return int(await self._db.scalar("SELECT COUNT(*) FROM identity_seen", default=0))

    async def clear(self) -> int:
        cursor = await self._db.execute("DELETE FROM identity_seen")
        return int(getattr(cursor, "rowcount", 0) or 0)


# --------------------------------------------------------------------------- #
# 反思与审批
# --------------------------------------------------------------------------- #


class ReflectionRepository:
    """``reflection_logs`` 表访问。"""

    def __init__(self, db: Database) -> None:
        self._db = db

    async def start(self, *, scope_type: str, scope_id: str, started_at: float) -> int:
        cursor = await self._db.execute(
            "INSERT INTO reflection_logs(scope_type, scope_id, started_at, status, produced,"
            " detail, error) VALUES (?,?,?, 'running', 0, '', '')",
            (scope_type, scope_id, started_at),
        )
        return int(cursor.lastrowid)

    async def finish(
        self,
        log_id: int,
        *,
        finished_at: float,
        status: str,
        produced: int,
        detail: str = "",
        error: str = "",
    ) -> None:
        await self._db.execute(
            "UPDATE reflection_logs SET finished_at=?, status=?, produced=?, detail=?, error=?"
            " WHERE id=?",
            (finished_at, status, produced, detail, error, log_id),
        )

    async def list_recent(
        self, scopes: Sequence[MemoryScope], *, limit: int
    ) -> list[dict[str, Any]]:
        where, params = _scope_where(scopes)
        rows = await self._db.query(
            f"SELECT * FROM reflection_logs WHERE ({where}) ORDER BY started_at DESC LIMIT ?",
            [*params, limit],
        )
        return [row_to_dict(row) for row in rows]

    async def last_finished_at(self, scopes: Sequence[MemoryScope]) -> float:
        where, params = _scope_where(scopes)
        value = await self._db.scalar(
            f"SELECT MAX(finished_at) FROM reflection_logs WHERE ({where}) AND status='ok'",
            params,
            default=0.0,
        )
        return float(value or 0.0)


class ReviewRepository:
    """``pending_reviews`` 表访问（审批制写入）。"""

    def __init__(self, db: Database) -> None:
        self._db = db

    async def add(
        self,
        *,
        scope_type: str,
        scope_id: str,
        origin: str,
        payload: dict[str, Any],
        created_at: float,
    ) -> int:
        cursor = await self._db.execute(
            "INSERT INTO pending_reviews(scope_type, scope_id, origin, payload, status, created_at)"
            " VALUES (?,?,?,?, 'pending', ?)",
            (scope_type, scope_id, origin, json.dumps(payload, ensure_ascii=False), created_at),
        )
        return int(cursor.lastrowid)

    async def list_pending(
        self,
        scopes: Sequence[MemoryScope],
        *,
        limit: int,
        offset: int = 0,
        origin: str = "",
    ) -> list[dict[str, Any]]:
        where, params = self._pending_where(scopes, origin)
        params.extend([limit, offset])
        # 以 id 作为次级排序键：同一秒创建的记录较多时，仅按 created_at 排序结果不确定。
        rows = await self._db.query(
            f"SELECT * FROM pending_reviews WHERE {where}"
            " ORDER BY created_at ASC, id ASC LIMIT ? OFFSET ?",
            params,
        )
        return rows_to_dicts(rows)

    async def get(self, review_id: int) -> dict[str, Any] | None:
        row = await self._db.query_one("SELECT * FROM pending_reviews WHERE id=?", (review_id,))
        return None if row is None else row_to_dict(row)

    async def set_status(
        self, review_id: int, status: str, *, at: float, decided_by: str = ""
    ) -> bool:
        cursor = await self._db.execute(
            "UPDATE pending_reviews SET status=?, decided_at=?, decided_by=?"
            " WHERE id=? AND status='pending'",
            (status, at, decided_by, review_id),
        )
        return bool(getattr(cursor, "rowcount", 0))

    async def mark_decided_by(self, review_id: int, decided_by: str) -> bool:
        """只补写「判定者」标记（自动审核留痕）。

        与 ``set_status`` 分开是因为：审批由业务域落地、状态已被改写，
        此时再走带 ``status='pending'`` 条件的更新会静默失败。
        """
        if not decided_by:
            return False
        cursor = await self._db.execute(
            "UPDATE pending_reviews SET decided_by=? WHERE id=?", (decided_by, review_id)
        )
        return bool(getattr(cursor, "rowcount", 0))

    async def count_pending(self, scopes: Sequence[MemoryScope], *, origin: str = "") -> int:
        where, params = self._pending_where(scopes, origin)
        return int(
            await self._db.scalar(
                f"SELECT COUNT(*) FROM pending_reviews WHERE {where}", params, default=0
            )
        )

    async def list_all_pending(
        self, *, limit: int, offset: int = 0, origin: str = ""
    ) -> list[dict[str, Any]]:
        """跨作用域读取待审队列（面板默认视角）。"""
        where, params = self._pending_where((), origin)
        params.extend([limit, offset])
        rows = await self._db.query(
            f"SELECT * FROM pending_reviews WHERE {where}"
            " ORDER BY created_at ASC, id ASC LIMIT ? OFFSET ?",
            params,
        )
        return rows_to_dicts(rows)

    async def count_all_pending(self, *, origin: str = "") -> int:
        """跨作用域待审总数（面板分页需要）。"""
        where, params = self._pending_where((), origin)
        return int(
            await self._db.scalar(
                f"SELECT COUNT(*) FROM pending_reviews WHERE {where}", params, default=0
            )
        )

    @staticmethod
    def _pending_where(scopes: Sequence[MemoryScope], origin: str) -> tuple[str, list[Any]]:
        """待审队列的过滤条件：状态 + 作用域（为空表示跨作用域）+ 来源。"""
        clauses = ["status='pending'"]
        params: list[Any] = []
        if scopes:
            where, scope_params = _scope_where(scopes)
            clauses.append(f"({where})")
            params.extend(scope_params)
        if origin:
            clauses.append("origin=?")
            params.append(origin)
        return " AND ".join(clauses), params

    async def distinct_origins(self) -> list[str]:
        """待审队列出现过的来源（供面板筛选下拉）。"""
        rows = await self._db.query(
            "SELECT DISTINCT origin FROM pending_reviews WHERE status='pending' ORDER BY origin"
        )
        return [str(row["origin"]) for row in rows if row["origin"]]

    async def list_pending_page(self, *, limit: int, offset: int = 0) -> list[dict[str, Any]]:
        """跨作用域分页读取待审队列（自动审核按批处理）。"""
        rows = await self._db.query(
            "SELECT * FROM pending_reviews WHERE status='pending'"
            " ORDER BY created_at ASC, id ASC LIMIT ? OFFSET ?",
            (limit, offset),
        )
        return [row_to_dict(row) for row in rows]

    async def count_decided(self, *, decided_by: str = "") -> int:
        """已决记录数；``decided_by`` 非空时只统计该判定者（如 ``auto``）。"""
        if decided_by:
            return int(
                await self._db.scalar(
                    "SELECT COUNT(*) FROM pending_reviews WHERE decided_by=?",
                    (decided_by,),
                    default=0,
                )
            )
        return int(
            await self._db.scalar(
                "SELECT COUNT(*) FROM pending_reviews WHERE status<>'pending'", default=0
            )
        )


# --------------------------------------------------------------------------- #
# 拟人化学习
# --------------------------------------------------------------------------- #


class StyleRepository:
    """``style_patterns`` 表访问（user→bot 邻接对抽出的表达模式）。"""

    def __init__(self, db: Database) -> None:
        self._db = db

    async def add(
        self,
        *,
        scope_type: str,
        scope_id: str,
        situation: str,
        expression: str,
        weight: float,
        source: str,
        created_at: float,
    ) -> int | None:
        """插入一条表达模式；同作用域内完全重复的模式返回 ``None``。"""
        result = await self._db.execute(
            "INSERT OR IGNORE INTO style_patterns(scope_type, scope_id, situation, expression,"
            " weight, hits, source, created_at, updated_at, status)"
            " VALUES (?,?,?,?,?,0,?,?,?, 'active')",
            (
                scope_type,
                scope_id,
                situation,
                expression,
                float(weight),
                source,
                created_at,
                created_at,
            ),
        )
        # OR IGNORE 命中唯一索引时不会写入，此时 lastrowid 不可信，必须看 rowcount。
        if not int(result.rowcount or 0):
            return None
        return int(result.lastrowid or 0) or None

    async def get(self, pattern_id: int) -> dict[str, Any] | None:
        row = await self._db.query_one("SELECT * FROM style_patterns WHERE id=?", (pattern_id,))
        return None if row is None else row_to_dict(row)

    async def list_active(
        self, scopes: Sequence[MemoryScope], *, limit: int = 200
    ) -> list[dict[str, Any]]:
        where, params = _scope_where(scopes)
        rows = await self._db.query(
            f"SELECT * FROM style_patterns WHERE status='active' AND ({where})"
            " ORDER BY weight DESC, id DESC LIMIT ?",
            [*params, limit],
        )
        return [row_to_dict(row) for row in rows]

    async def list_page(
        self, scopes: Sequence[MemoryScope], *, offset: int, limit: int
    ) -> list[dict[str, Any]]:
        where, params = _scope_where(scopes)
        rows = await self._db.query(
            f"SELECT * FROM style_patterns WHERE status='active' AND ({where})"
            " ORDER BY weight DESC, id DESC LIMIT ? OFFSET ?",
            [*params, limit, offset],
        )
        return [row_to_dict(row) for row in rows]

    async def list_all_page(self, *, offset: int, limit: int) -> list[dict[str, Any]]:
        rows = await self._db.query(
            "SELECT * FROM style_patterns WHERE status='active'"
            " ORDER BY weight DESC, id DESC LIMIT ? OFFSET ?",
            (limit, offset),
        )
        return [row_to_dict(row) for row in rows]

    async def update_usage(
        self,
        pattern_ids: Sequence[int],
        *,
        weights: Mapping[int, float] | None = None,
        at: float,
    ) -> None:
        """注入命中后累计 hits；``weights`` 中给出的模式同时刷新权重。"""
        for pattern_id in pattern_ids:
            await self._db.execute(
                "UPDATE style_patterns SET hits=hits+1, weight=COALESCE(?, weight),"
                " updated_at=? WHERE id=?",
                ((weights or {}).get(pattern_id), at, pattern_id),
            )

    async def apply_decay(self, *, factor: float, floor: float, at: float) -> int:
        """整体按 ``factor`` 衰减，返回被归档（权重低于 ``floor``）的条数。"""
        await self._db.execute(
            "UPDATE style_patterns SET weight=weight*?, updated_at=? WHERE status='active'",
            (float(factor), at),
        )
        archived = await self._db.execute(
            "UPDATE style_patterns SET status='archived', updated_at=? WHERE status='active'"
            " AND weight<?",
            (at, float(floor)),
        )
        return int(archived.rowcount or 0)

    async def trim(self, scopes: Sequence[MemoryScope], *, keep: int, at: float) -> int:
        """只保留权重最高的 ``keep`` 条，其余归档（容量控制）。"""
        if keep <= 0:
            return 0
        where, params = _scope_where(scopes)
        result = await self._db.execute(
            f"UPDATE style_patterns SET status='archived', updated_at=? WHERE status='active'"
            f" AND ({where}) AND id NOT IN ("
            f" SELECT id FROM style_patterns WHERE status='active' AND ({where})"
            f" ORDER BY weight DESC, id DESC LIMIT ?)",
            [at, *params, *params, keep],
        )
        return int(getattr(result, "rowcount", 0) or 0)

    async def delete(self, pattern_id: int) -> bool:
        cursor = await self._db.execute("DELETE FROM style_patterns WHERE id=?", (pattern_id,))
        return bool(getattr(cursor, "rowcount", 0))

    async def clear_scopes(self, scopes: Sequence[MemoryScope]) -> int:
        where, params = _scope_where(scopes)
        cursor = await self._db.execute(f"DELETE FROM style_patterns WHERE ({where})", params)
        return int(getattr(cursor, "rowcount", 0) or 0)

    async def count(self, scopes: Sequence[MemoryScope]) -> int:
        where, params = _scope_where(scopes)
        return int(
            await self._db.scalar(
                f"SELECT COUNT(*) FROM style_patterns WHERE status='active' AND ({where})",
                params,
                default=0,
            )
        )

    async def all_scopes(self) -> list[tuple[str, str]]:
        """列出存在表达模式的作用域（每日容量淘汰需要逐作用域处理）。"""
        rows = await self._db.query(
            "SELECT DISTINCT scope_type, scope_id FROM style_patterns WHERE status='active'"
        )
        return [(str(row["scope_type"]), str(row["scope_id"])) for row in rows]

    async def count_all(self) -> int:
        return int(
            await self._db.scalar(
                "SELECT COUNT(*) FROM style_patterns WHERE status='active'", default=0
            )
        )


class JargonRepository:
    """``jargons`` 表访问（群组黑话词条）。"""

    def __init__(self, db: Database) -> None:
        self._db = db

    async def upsert(
        self,
        *,
        scope_type: str,
        scope_id: str,
        term: str,
        meaning: str,
        confidence: float,
        samples: Sequence[str],
        created_at: float,
        last_seen_at: float,
    ) -> int:
        """新增或更新词条：同词重复学习时累加证据数并刷新含义。"""
        cursor = await self._db.execute(
            "INSERT INTO jargons(scope_type, scope_id, term, meaning, confidence, evidence,"
            " samples, created_at, updated_at, last_seen_at, status)"
            " VALUES (?,?,?,?,?,1,?,?,?,?, 'active')"
            " ON CONFLICT(scope_type, scope_id, term) DO UPDATE SET"
            " meaning=excluded.meaning, confidence=excluded.confidence,"
            " evidence=jargons.evidence+1, samples=excluded.samples,"
            " updated_at=excluded.updated_at, last_seen_at=excluded.last_seen_at,"
            " status='active'",
            (
                scope_type,
                scope_id,
                term,
                meaning,
                float(confidence),
                json.dumps(list(samples), ensure_ascii=False),
                created_at,
                created_at,
                last_seen_at,
            ),
        )
        return int(cursor.lastrowid or 0)

    async def list_active(
        self, scopes: Sequence[MemoryScope], *, limit: int = 200
    ) -> list[dict[str, Any]]:
        where, params = _scope_where(scopes)
        rows = await self._db.query(
            f"SELECT * FROM jargons WHERE status='active' AND ({where})"
            " ORDER BY confidence DESC, evidence DESC, id DESC LIMIT ?",
            [*params, limit],
        )
        return [row_to_dict(row) for row in rows]

    async def existing_terms(self, scopes: Sequence[MemoryScope]) -> set[str]:
        where, params = _scope_where(scopes)
        rows = await self._db.query(f"SELECT term FROM jargons WHERE ({where})", params)
        return {str(row["term"]) for row in rows}

    async def delete(self, jargon_id: int) -> bool:
        cursor = await self._db.execute("DELETE FROM jargons WHERE id=?", (jargon_id,))
        return bool(getattr(cursor, "rowcount", 0))

    async def clear_scopes(self, scopes: Sequence[MemoryScope]) -> int:
        where, params = _scope_where(scopes)
        cursor = await self._db.execute(f"DELETE FROM jargons WHERE ({where})", params)
        return int(getattr(cursor, "rowcount", 0) or 0)

    async def list_all_page(self, *, offset: int, limit: int) -> list[dict[str, Any]]:
        rows = await self._db.query(
            "SELECT * FROM jargons WHERE status='active'"
            " ORDER BY confidence DESC, evidence DESC, id DESC LIMIT ? OFFSET ?",
            (limit, offset),
        )
        return [row_to_dict(row) for row in rows]

    async def count(self, scopes: Sequence[MemoryScope]) -> int:
        where, params = _scope_where(scopes)
        return int(
            await self._db.scalar(
                f"SELECT COUNT(*) FROM jargons WHERE status='active' AND ({where})",
                params,
                default=0,
            )
        )

    async def count_all(self) -> int:
        return int(
            await self._db.scalar("SELECT COUNT(*) FROM jargons WHERE status='active'", default=0)
        )


class AffinityRepository:
    """``affinity_state`` 表访问（按会话 + 对象累积的好感度）。"""

    def __init__(self, db: Database) -> None:
        self._db = db

    async def get(self, scope_type: str, scope_id: str, target_id: str) -> dict[str, Any] | None:
        row = await self._db.query_one(
            "SELECT * FROM affinity_state WHERE scope_type=? AND scope_id=? AND target_id=?",
            (scope_type, scope_id, target_id),
        )
        return None if row is None else row_to_dict(row)

    async def upsert(
        self,
        *,
        scope_type: str,
        scope_id: str,
        target_id: str,
        score: float,
        mood: str,
        interactions: int,
        last_interaction: float,
        updated_at: float,
    ) -> None:
        await self._db.execute(
            "INSERT INTO affinity_state(scope_type, scope_id, target_id, score, mood,"
            " interactions, last_interaction, updated_at) VALUES (?,?,?,?,?,?,?,?)"
            " ON CONFLICT(scope_type, scope_id, target_id) DO UPDATE SET"
            " score=excluded.score, mood=excluded.mood, interactions=excluded.interactions,"
            " last_interaction=excluded.last_interaction, updated_at=excluded.updated_at",
            (
                scope_type,
                scope_id,
                target_id,
                float(score),
                mood,
                int(interactions),
                float(last_interaction),
                updated_at,
            ),
        )

    async def list_by_scope(
        self, scope_type: str, scope_id: str, *, limit: int = 50
    ) -> list[dict[str, Any]]:
        rows = await self._db.query(
            "SELECT * FROM affinity_state WHERE scope_type=? AND scope_id=?"
            " ORDER BY score DESC, interactions DESC LIMIT ?",
            (scope_type, scope_id, limit),
        )
        return [row_to_dict(row) for row in rows]

    async def list_all_page(self, *, offset: int, limit: int) -> list[dict[str, Any]]:
        rows = await self._db.query(
            "SELECT * FROM affinity_state ORDER BY updated_at DESC LIMIT ? OFFSET ?",
            (limit, offset),
        )
        return [row_to_dict(row) for row in rows]

    async def delete(self, scope_type: str, scope_id: str, target_id: str) -> bool:
        cursor = await self._db.execute(
            "DELETE FROM affinity_state WHERE scope_type=? AND scope_id=? AND target_id=?",
            (scope_type, scope_id, target_id),
        )
        return bool(getattr(cursor, "rowcount", 0))

    async def clear_scopes(self, scopes: Sequence[MemoryScope]) -> int:
        where, params = _scope_where(scopes)
        cursor = await self._db.execute(f"DELETE FROM affinity_state WHERE ({where})", params)
        return int(getattr(cursor, "rowcount", 0) or 0)

    async def clear_user_scopes(self) -> int:
        """清空全部按人（user 作用域）累积的好感度。

        好感度自改为按人存储后，行不再归属任何会话作用域；``clear_scopes``
        的作用域并集覆盖不到它们，``/sab reset`` 这类显式清空需要单独调用本方法。
        """
        cursor = await self._db.execute("DELETE FROM affinity_state WHERE scope_type='user'")
        return int(getattr(cursor, "rowcount", 0) or 0)

    async def count_all(self) -> int:
        return int(await self._db.scalar("SELECT COUNT(*) FROM affinity_state", default=0))


# --------------------------------------------------------------------------- #
# 知识图谱
# --------------------------------------------------------------------------- #


class GraphRepository:
    """``graph_entities`` / ``graph_relations`` / ``memory_entities`` 三表访问。

    设计要点：实体按「作用域 + 规范化名称」唯一，重复出现只累加证据与权重；
    关系同样按「作用域 + 两端实体 + 关系名」唯一，权重按 EMA 合并——
    这样图不会随写入次数无限膨胀。
    """

    def __init__(self, db: Database) -> None:
        self._db = db

    @property
    def database(self) -> Database:
        """底层数据库（服务层开事务用；仓储自身不持有事务边界）。"""
        return self._db

    # ---------------- 实体 ----------------

    async def upsert_entity(
        self,
        *,
        scope_type: str,
        scope_id: str,
        name: str,
        canonical_name: str,
        entity_type: str,
        source: str,
        confidence: float,
        at: float,
        tx: Any | None = None,
    ) -> int:
        """写入或强化一个实体，返回其 ID。

        ``tx`` 非空时全部语句在调用方事务内执行，让「建图」成为整体原子操作。
        """
        db = tx if tx is not None else self._db
        await db.execute(
            "INSERT INTO graph_entities(scope_type, scope_id, name, canonical_name, entity_type,"
            " weight, confidence, evidence, source, created_at, updated_at, status)"
            " VALUES (?,?,?,?,?, 1.0, ?, 1, ?, ?, ?, 'active')"
            " ON CONFLICT(scope_type, scope_id, canonical_name) DO UPDATE SET"
            " evidence=evidence+1,"
            " weight=MIN(5.0, graph_entities.weight + 0.1),"
            " confidence=MAX(graph_entities.confidence, excluded.confidence),"
            " entity_type=CASE WHEN excluded.entity_type='concept' THEN graph_entities.entity_type"
            "                   ELSE excluded.entity_type END,"
            " name=excluded.name, updated_at=excluded.updated_at, status='active'",
            (scope_type, scope_id, name, canonical_name, entity_type, confidence, source, at, at),
        )
        found = await db.scalar(
            "SELECT id FROM graph_entities WHERE scope_type=? AND scope_id=? AND canonical_name=?",
            (scope_type, scope_id, canonical_name),
            default=0,
        )
        return int(found or 0)

    async def upsert_relation(
        self,
        *,
        scope_type: str,
        scope_id: str,
        src_entity_id: int,
        dst_entity_id: int,
        relation: str,
        source: str,
        confidence: float,
        at: float,
        tx: Any | None = None,
    ) -> None:
        db = tx if tx is not None else self._db
        await db.execute(
            "INSERT INTO graph_relations(scope_type, scope_id, src_entity_id, dst_entity_id,"
            " relation, weight, confidence, evidence, source, created_at, updated_at, status)"
            " VALUES (?,?,?,?,?, 1.0, ?, 1, ?, ?, ?, 'active')"
            " ON CONFLICT(scope_type, scope_id, src_entity_id, dst_entity_id, relation)"
            " DO UPDATE SET evidence=evidence+1,"
            " weight=MIN(5.0, graph_relations.weight + 0.15),"
            " confidence=MAX(graph_relations.confidence, excluded.confidence),"
            " updated_at=excluded.updated_at, status='active'",
            (
                scope_type,
                scope_id,
                src_entity_id,
                dst_entity_id,
                relation,
                confidence,
                source,
                at,
                at,
            ),
        )

    async def link_memory(
        self, memory_id: int, entity_ids: Sequence[int], *, at: float, tx: Any | None = None
    ) -> None:
        """把记忆挂到实体上（同键只保留一次）。"""
        if not entity_ids:
            return
        db = tx if tx is not None else self._db
        await db.executemany(
            "INSERT INTO memory_entities(memory_id, entity_id, weight, created_at)"
            " VALUES (?,?,1.0,?) ON CONFLICT(memory_id, entity_id) DO NOTHING",
            [(memory_id, entity_id, at) for entity_id in entity_ids if entity_id > 0],
        )

    async def unlink_memory(self, memory_id: int, *, tx: Any | None = None) -> int:
        """解除某条记忆与实体的全部关联（保留实体本身，交由剪枝回收）。"""
        db = tx if tx is not None else self._db
        cursor = await db.execute("DELETE FROM memory_entities WHERE memory_id=?", (memory_id,))
        return int(getattr(cursor, "rowcount", 0) or 0)

    async def entity_id(self, scope_type: str, scope_id: str, canonical_name: str) -> int | None:
        value = await self._db.scalar(
            "SELECT id FROM graph_entities WHERE scope_type=? AND scope_id=? AND canonical_name=?"
            " AND status='active'",
            (scope_type, scope_id, canonical_name),
            default=0,
        )
        return int(value) if value else None

    async def search_entities(
        self, scopes: Sequence[MemoryScope], names: Sequence[str], *, limit: int = 20
    ) -> list[dict[str, Any]]:
        """按规范化名称精确匹配实体（查询命中点）。"""
        if not names:
            return []
        where, params = _scope_where(scopes)
        marks = ",".join("?" for _ in names)
        rows = await self._db.query(
            f"SELECT * FROM graph_entities WHERE status='active' AND ({where})"
            f" AND canonical_name IN ({marks}) ORDER BY weight DESC, evidence DESC LIMIT ?",
            [*params, *names, limit],
        )
        return [row_to_dict(row) for row in rows]

    async def entities_for_memories(self, memory_ids: Sequence[int]) -> list[dict[str, Any]]:
        """取这些记忆关联的实体（可视化以记忆为中心取子图时用）。"""
        if not memory_ids:
            return []
        marks = ",".join("?" for _ in memory_ids)
        rows = await self._db.query(
            "SELECT e.* FROM graph_entities e JOIN memory_entities me ON me.entity_id = e.id"
            f" WHERE me.memory_id IN ({marks}) AND e.status='active'",
            list(memory_ids),
        )
        return [row_to_dict(row) for row in rows]

    async def related_entities(
        self, scopes: Sequence[MemoryScope], entity_ids: Sequence[int], *, limit: int = 40
    ) -> list[dict[str, Any]]:
        """取这些实体的一跳邻居（含边权，用于检索扩展与可视化）。

        边是有向的（确定性抽取产出相邻对、模型三元组天然有向），但「相关」本身
        是无向的：命中实体只作为某条边的 ``dst`` 时，其前驱同样应该参与扩展，
        否则那条边对应的记忆永远召不回。因此这里同时查两端，并统一把**另一端**
        作为 ``entity_id`` 返回。
        """
        if not entity_ids:
            return []
        where, params = _scope_where(scopes, alias="r")
        marks = ",".join("?" for _ in entity_ids)
        other_end = (
            "CASE WHEN r.src_entity_id IN ({marks}) THEN r.dst_entity_id"
            " ELSE r.src_entity_id END"
        ).format(marks=marks)
        rows = await self._db.query(
            f"SELECT {other_end} AS entity_id,"
            f" (SELECT e.name FROM graph_entities e WHERE e.id = {other_end}) AS entity_name,"
            " r.relation, r.weight, r.confidence"
            " FROM graph_relations r"
            f" WHERE r.status='active' AND ({where})"
            f" AND (r.src_entity_id IN ({marks}) OR r.dst_entity_id IN ({marks}))"
            " ORDER BY r.weight DESC LIMIT ?",
            [*entity_ids, *entity_ids, *params, *entity_ids, *entity_ids, limit],
        )
        return [row_to_dict(row) for row in rows]

    async def memories_for_entities(
        self,
        scopes: Sequence[MemoryScope],
        entity_ids: Sequence[int],
        *,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """按实体取关联的正式记忆（图谱路的候选来源）。

        额外返回 ``entity_ids``（逗号分隔的命中实体）供调用方标注 ``via``——
        之前统一标成第一个实体，会让 ``/sab why`` 的证据链失真。
        """
        if not entity_ids:
            return []
        where, params = _scope_where(scopes, alias="m")
        marks = ",".join("?" for _ in entity_ids)
        rows = await self._db.query(
            "SELECT m.id AS memory_id, COUNT(me.entity_id) AS hits, MAX(me.weight) AS weight,"
            " GROUP_CONCAT(me.entity_id) AS entity_ids"
            " FROM memory_entities me JOIN memories m ON m.id = me.memory_id"
            f" WHERE m.status='active' AND ({where}) AND me.entity_id IN ({marks})"
            " GROUP BY m.id ORDER BY hits DESC, weight DESC LIMIT ?",
            [*params, *entity_ids, limit],
        )
        return [row_to_dict(row) for row in rows]

    # ---------------- 维护 ----------------

    async def apply_decay(self, *, factor: float, floor: float, at: float) -> int:
        """整体衰减实体与关系权重，低于下限的置为归档。"""
        changed = 0
        for table in ("graph_entities", "graph_relations"):
            cursor = await self._db.execute(
                f"UPDATE {table} SET weight=weight*?, updated_at=? WHERE status='active'",
                (factor, at),
            )
            changed += int(getattr(cursor, "rowcount", 0) or 0)
            await self._db.execute(
                f"UPDATE {table} SET status='archived', updated_at=? WHERE status='active'"
                " AND weight < ?",
                (at, floor),
            )
        return changed

    async def prune(self, *, min_weight: float, at: float, limit: int = 500) -> dict[str, int]:
        """清理孤立实体与失效关系（避免长期运行后图里堆积噪声节点）。"""
        # 一律用 ``id IN (SELECT ... LIMIT ?)`` 而不是 ``DELETE ... LIMIT``：
        # 后者需要 SQLite 编译期开启 UPDATE/DELETE LIMIT 支持，标准构建并不具备。
        orphan = await self._db.execute(
            "DELETE FROM graph_entities WHERE id IN ("
            " SELECT e.id FROM graph_entities e WHERE NOT EXISTS ("
            "   SELECT 1 FROM memory_entities me WHERE me.entity_id = e.id"
            " ) AND NOT EXISTS ("
            "   SELECT 1 FROM graph_relations r WHERE (r.src_entity_id = e.id"
            "     OR r.dst_entity_id = e.id) AND r.status='active'"
            " ) LIMIT ?)",
            (limit,),
        )
        broken = await self._db.execute(
            "DELETE FROM graph_relations WHERE id IN ("
            " SELECT r.id FROM graph_relations r WHERE NOT EXISTS ("
            "   SELECT 1 FROM graph_entities e WHERE e.id = r.src_entity_id AND e.status='active'"
            " ) OR NOT EXISTS ("
            "   SELECT 1 FROM graph_entities e WHERE e.id = r.dst_entity_id AND e.status='active'"
            " ) LIMIT ?)",
            (limit,),
        )
        weak = await self._db.execute(
            "DELETE FROM graph_relations WHERE id IN ("
            " SELECT id FROM graph_relations WHERE status='active' AND weight < ? LIMIT ?)",
            (min_weight, limit),
        )
        return {
            "entities_pruned": int(getattr(orphan, "rowcount", 0) or 0),
            "relations_broken": int(getattr(broken, "rowcount", 0) or 0),
            "relations_weak": int(getattr(weak, "rowcount", 0) or 0),
        }

    async def trim_entities(self, scopes: Sequence[MemoryScope], *, keep: int, at: float) -> int:
        """按权重保留每作用域上限内的实体，其余归档。"""
        where, params = _scope_where(scopes)
        cursor = await self._db.execute(
            f"UPDATE graph_entities SET status='archived', updated_at=? WHERE status='active'"
            f" AND ({where}) AND id NOT IN ("
            f"   SELECT id FROM graph_entities WHERE status='active' AND ({where})"
            "    ORDER BY weight DESC, evidence DESC LIMIT ?)",
            [at, *params, *params, keep],
        )
        return int(getattr(cursor, "rowcount", 0) or 0)

    # ---------------- 可视化与统计 ----------------

    async def snapshot(
        self,
        *,
        scope_type: str = "",
        scope_id: str = "",
        limit_nodes: int = 120,
        limit_edges: int = 240,
    ) -> dict[str, Any]:
        """取可视化用的子图（实体为节点、关系为边）。"""
        params: list[Any] = []
        clause = "status='active'"
        if scope_type and scope_id:
            clause += " AND scope_type=? AND scope_id=?"
            params.extend([scope_type, scope_id])
        nodes = await self._db.query(
            f"SELECT id, name, canonical_name, entity_type, scope_type, scope_id, weight, evidence"
            f" FROM graph_entities WHERE {clause} ORDER BY weight DESC, evidence DESC LIMIT ?",
            [*params, limit_nodes],
        )
        node_ids = [int(row["id"]) for row in nodes]
        if not node_ids:
            return {"nodes": [], "edges": [], "truncated": False}

        marks = ",".join("?" for _ in node_ids)
        links = await self._db.query(
            "SELECT id, src_entity_id, dst_entity_id, relation, weight, confidence"
            f" FROM graph_relations WHERE status='active'"
            f" AND src_entity_id IN ({marks}) AND dst_entity_id IN ({marks})"
            " ORDER BY weight DESC LIMIT ?",
            [*node_ids, *node_ids, limit_edges],
        )
        total_edges = int(
            await self._db.scalar(
                "SELECT COUNT(*) FROM graph_relations WHERE status='active'"
                f" AND src_entity_id IN ({marks}) AND dst_entity_id IN ({marks})",
                [*node_ids, *node_ids],
                default=0,
            )
        )
        return {
            "nodes": [row_to_dict(row) for row in nodes],
            "edges": [row_to_dict(row) for row in links],
            "truncated": total_edges > len(links),
        }

    async def memory_subgraph(
        self, memory_id: int, *, limit_nodes: int = 60, limit_edges: int = 120
    ) -> dict[str, Any]:
        """以某条记忆为中心取子图。"""
        entities = await self.entities_for_memories([memory_id])
        node_ids = [int(row["id"]) for row in entities]
        if not node_ids:
            return {"nodes": [], "edges": [], "memory_id": memory_id, "truncated": False}
        marks = ",".join("?" for _ in node_ids)
        links = await self._db.query(
            "SELECT id, src_entity_id, dst_entity_id, relation, weight, confidence"
            f" FROM graph_relations WHERE status='active'"
            f" AND src_entity_id IN ({marks}) AND dst_entity_id IN ({marks})"
            " ORDER BY weight DESC LIMIT ?",
            [*node_ids, *node_ids, limit_edges],
        )
        return {
            "nodes": entities[:limit_nodes],
            "edges": [row_to_dict(row) for row in links],
            "memory_id": memory_id,
            "truncated": False,
        }

    async def all_scopes(self) -> list[tuple[str, str]]:
        rows = await self._db.query(
            "SELECT DISTINCT scope_type, scope_id FROM graph_entities WHERE status='active'"
        )
        return [(str(row["scope_type"]), str(row["scope_id"])) for row in rows]

    async def clear_scopes(self, scopes: Sequence[MemoryScope]) -> dict[str, int]:
        where, params = _scope_where(scopes)
        relations = await self._db.execute(f"DELETE FROM graph_relations WHERE ({where})", params)
        entities = await self._db.execute(f"DELETE FROM graph_entities WHERE ({where})", params)
        return {
            "relations": int(getattr(relations, "rowcount", 0) or 0),
            "entities": int(getattr(entities, "rowcount", 0) or 0),
        }

    async def migrate_scope(
        self, *, scope_type: str, to_scope_type: str, to_scope_id: str, dry_run: bool = True
    ) -> dict[str, int]:
        """把某个类型下的图谱行整体迁到目标作用域（仅支持整体迁移）。

        图谱行没有发送者字段，无法像记忆那样逐条归属到用户；能安全做的是整体提升
        （例如 session → global），所以这里只提供「按 scope_type 整体迁移」。
        """
        params: list[Any] = [scope_type]
        matched_entities = int(
            await self._db.scalar(
                "SELECT COUNT(*) FROM graph_entities WHERE scope_type=?", params, default=0
            )
        )
        matched_relations = int(
            await self._db.scalar(
                "SELECT COUNT(*) FROM graph_relations WHERE scope_type=?", params, default=0
            )
        )
        if dry_run or (matched_entities == 0 and matched_relations == 0):
            return {
                "entities": 0,
                "relations": 0,
                "matched_entities": matched_entities,
                "matched_relations": matched_relations,
            }
        # 实体与关系必须整体迁移：只改一半会让实体在新作用域、关系留在旧作用域，
        # 按作用域过滤的图查询于是整体失联（节点在、边不在）。
        async with self._db.transaction() as tx:
            entities = await tx.execute(
                "UPDATE graph_entities SET scope_type=?, scope_id=? WHERE scope_type=?",
                (to_scope_type, to_scope_id, scope_type),
            )
            relations = await tx.execute(
                "UPDATE graph_relations SET scope_type=?, scope_id=? WHERE scope_type=?",
                (to_scope_type, to_scope_id, scope_type),
            )
        return {
            "entities": int(getattr(entities, "rowcount", 0) or 0),
            "relations": int(getattr(relations, "rowcount", 0) or 0),
            "matched_entities": matched_entities,
            "matched_relations": matched_relations,
        }

    async def clear_memories(self, memory_ids: Sequence[int]) -> int:
        if not memory_ids:
            return 0
        marks = ",".join("?" for _ in memory_ids)
        cursor = await self._db.execute(
            f"DELETE FROM memory_entities WHERE memory_id IN ({marks})", list(memory_ids)
        )
        return int(getattr(cursor, "rowcount", 0) or 0)

    async def count(self) -> dict[str, int]:
        return {
            "entities": int(
                await self._db.scalar(
                    "SELECT COUNT(*) FROM graph_entities WHERE status='active'", default=0
                )
            ),
            "relations": int(
                await self._db.scalar(
                    "SELECT COUNT(*) FROM graph_relations WHERE status='active'", default=0
                )
            ),
        }


# --------------------------------------------------------------------------- #
# 运行监控
# --------------------------------------------------------------------------- #


class MetricSeriesRepository:
    """``metric_series`` 小时桶时序访问。"""

    def __init__(self, db: Database) -> None:
        self._db = db

    async def bump_many(self, rows: Sequence[Mapping[str, Any]]) -> None:
        """批量累加写入（同一小时桶内 UPSERT 累加，避免写放大）。

        整批放进一个事务：autocommit 下 ``executemany`` 逐行提交，中途失败会留下
        「写了一半」的批次，而监控层在失败时会把整批回填内存桶重试——非原子写
        会导致已写入的行被重复累加。
        """
        if not rows:
            return
        async with self._db.transaction() as tx:
            await tx.executemany(
                "INSERT INTO metric_series(bucket_ts, metric, scope_type, scope_id, count, total,"
                " last_value) VALUES (?,?,?,?,?,?,?)"
                " ON CONFLICT(bucket_ts, metric, scope_type, scope_id) DO UPDATE SET"
                " count=metric_series.count + excluded.count,"
                " total=metric_series.total + excluded.total,"
                " last_value=excluded.last_value",
                [
                    (
                        int(row["bucket_ts"]),
                        str(row["metric"]),
                        str(row.get("scope_type") or ""),
                        str(row.get("scope_id") or ""),
                        int(row.get("count") or 0),
                        float(row.get("total") or 0.0),
                        float(row.get("last_value") or 0.0),
                    )
                    for row in rows
                ],
            )

    async def series(
        self,
        metric: str,
        *,
        since: float,
        bucket_seconds: int = 3600,
        scope_type: str = "",
        scope_id: str = "",
        limit: int = 720,
    ) -> list[dict[str, Any]]:
        """按桶聚合读取某指标的时间序列。"""
        bucket = max(60, int(bucket_seconds))
        clause = "metric=?"
        params: list[Any] = [metric]
        if scope_type:
            clause += " AND scope_type=? AND scope_id=?"
            params.extend([scope_type, scope_id])
        params.extend([float(since), limit])
        rows = await self._db.query(
            f"SELECT (bucket_ts / {bucket}) * {bucket} AS bucket_ts,"
            " SUM(count) AS count, SUM(total) AS total, MAX(last_value) AS last_value"
            f" FROM metric_series WHERE {clause} AND bucket_ts >= ?"
            f" GROUP BY (bucket_ts / {bucket}) ORDER BY bucket_ts ASC LIMIT ?",
            params,
        )
        return [row_to_dict(row) for row in rows]

    async def totals(self, metric: str, *, since: float) -> dict[str, float]:
        """区间累计值（面板卡片用）。"""
        row = await self._db.query_one(
            "SELECT SUM(count) AS count, SUM(total) AS total, MAX(last_value) AS last_value"
            " FROM metric_series WHERE metric=? AND bucket_ts >= ?",
            (metric, float(since)),
        )
        record = row_to_dict(row) if row is not None else {}
        return {
            "count": float(record.get("count") or 0.0),
            "total": float(record.get("total") or 0.0),
            "last_value": float(record.get("last_value") or 0.0),
        }

    async def metrics(self) -> list[str]:
        rows = await self._db.query("SELECT DISTINCT metric FROM metric_series ORDER BY metric ASC")
        return [str(row["metric"]) for row in rows]

    async def purge_before(self, *, before: float) -> int:
        cursor = await self._db.execute(
            "DELETE FROM metric_series WHERE bucket_ts < ?", (float(before),)
        )
        return int(getattr(cursor, "rowcount", 0) or 0)


class MemberUtteranceRepository:
    """``member_utterances`` 表访问：群友原话素材（只服务语感学习，不参与记忆召回）。"""

    def __init__(self, db: Database) -> None:
        self._db = db

    async def add(
        self,
        *,
        scope_type: str,
        scope_id: str,
        sender_id: str,
        sender_name: str,
        text: str,
        msg_type: str = "text",
        reply_to: str = "",
        created_at: float,
    ) -> int:
        result = await self._db.execute(
            "INSERT INTO member_utterances(scope_type, scope_id, sender_id, sender_name,"
            " text, msg_type, reply_to, created_at) VALUES (?,?,?,?,?,?,?,?)",
            (
                scope_type,
                scope_id,
                sender_id,
                sender_name,
                text,
                msg_type,
                reply_to,
                float(created_at),
            ),
        )
        return int(result.lastrowid or 0)

    async def list_for_profile(
        self,
        scope: MemoryScope,
        *,
        sender_id: str | None = None,
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        """取最近的原始发言；``sender_id=None`` 表示本群所有成员。"""
        clause = "scope_type=? AND scope_id=?"
        params: list[Any] = [scope.scope_type.value, scope.scope_id]
        if sender_id is not None:
            clause += " AND sender_id=?"
            params.append(sender_id)
        params.append(max(1, int(limit)))
        rows = await self._db.query(
            f"SELECT * FROM member_utterances WHERE {clause}"
            " ORDER BY created_at DESC, id DESC LIMIT ?",
            params,
        )
        return [row_to_dict(row) for row in rows]

    async def count(self, scope: MemoryScope, *, sender_id: str | None = None) -> int:
        clause = "scope_type=? AND scope_id=?"
        params: list[Any] = [scope.scope_type.value, scope.scope_id]
        if sender_id is not None:
            clause += " AND sender_id=?"
            params.append(sender_id)
        return int(
            await self._db.scalar(
                f"SELECT COUNT(*) FROM member_utterances WHERE {clause}", params, default=0
            )
        )

    async def sender_ids(self, scope: MemoryScope) -> list[str]:
        rows = await self._db.query(
            "SELECT sender_id, COUNT(*) AS n FROM member_utterances"
            " WHERE scope_type=? AND scope_id=? AND sender_id != ''"
            " GROUP BY sender_id ORDER BY n DESC",
            (scope.scope_type.value, scope.scope_id),
        )
        return [str(row["sender_id"]) for row in rows]

    async def prune(self, scope: MemoryScope, *, sender_id: str, keep: int) -> int:
        """按发送者做容量控制：保留最近 ``keep`` 条，其余删除。"""
        if keep <= 0:
            return 0
        result = await self._db.execute(
            "DELETE FROM member_utterances WHERE scope_type=? AND scope_id=? AND sender_id=?"
            " AND id NOT IN ("
            "   SELECT id FROM member_utterances WHERE scope_type=? AND scope_id=?"
            "   AND sender_id=? ORDER BY created_at DESC, id DESC LIMIT ?"
            ")",
            (
                scope.scope_type.value,
                scope.scope_id,
                sender_id,
                scope.scope_type.value,
                scope.scope_id,
                sender_id,
                int(keep),
            ),
        )
        return int(getattr(result, "rowcount", 0) or 0)

    async def purge_sender(self, sender_id: str) -> int:
        result = await self._db.execute(
            "DELETE FROM member_utterances WHERE sender_id=?", (str(sender_id or ""),)
        )
        return int(getattr(result, "rowcount", 0) or 0)

    async def purge_before(self, *, before: float) -> int:
        result = await self._db.execute(
            "DELETE FROM member_utterances WHERE created_at < ?", (float(before),)
        )
        return int(getattr(result, "rowcount", 0) or 0)

    async def count_all(self) -> int:
        return int(await self._db.scalar("SELECT COUNT(*) FROM member_utterances", default=0))


class MemberStyleProfileRepository:
    """``member_style_profiles`` 表访问：群/个人语感档案缓存。"""

    def __init__(self, db: Database) -> None:
        self._db = db

    async def upsert(
        self,
        *,
        scope_type: str,
        scope_id: str,
        sender_id: str,
        profile: str,
        sample_count: int,
        updated_at: float,
    ) -> None:
        await self._db.execute(
            "INSERT INTO member_style_profiles(scope_type, scope_id, sender_id, profile,"
            " sample_count, updated_at) VALUES (?,?,?,?,?,?)"
            " ON CONFLICT(scope_type, scope_id, sender_id) DO UPDATE SET"
            " profile=excluded.profile, sample_count=excluded.sample_count,"
            " updated_at=excluded.updated_at",
            (scope_type, scope_id, sender_id, profile, int(sample_count), float(updated_at)),
        )

    async def get(
        self, scope_type: str, scope_id: str, sender_id: str
    ) -> dict[str, Any] | None:
        row = await self._db.query_one(
            "SELECT * FROM member_style_profiles"
            " WHERE scope_type=? AND scope_id=? AND sender_id=?",
            (scope_type, scope_id, sender_id),
        )
        return None if row is None else row_to_dict(row)

    async def delete_sender(self, sender_id: str) -> int:
        result = await self._db.execute(
            "DELETE FROM member_style_profiles WHERE sender_id=?", (str(sender_id or ""),)
        )
        return int(getattr(result, "rowcount", 0) or 0)

    async def delete_scope(self, scope: MemoryScope) -> int:
        result = await self._db.execute(
            "DELETE FROM member_style_profiles WHERE scope_type=? AND scope_id=?",
            (scope.scope_type.value, scope.scope_id),
        )
        return int(getattr(result, "rowcount", 0) or 0)

    async def delete_all(self) -> int:
        result = await self._db.execute("DELETE FROM member_style_profiles")
        return int(getattr(result, "rowcount", 0) or 0)
