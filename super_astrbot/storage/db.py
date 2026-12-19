"""SQLite 持久化核心（基于标准库 ``sqlite3``，零第三方依赖）。

为什么不用 ``aiosqlite``：

- 宿主环境未必安装、且本地沙箱/精简环境的安装权限不可控；
- 标准库 ``sqlite3`` + ``asyncio.to_thread`` 已足够，且**只有一条代码路径**，
  避免「有 aiosqlite 走一套、没有走另一套」带来的行为分叉；
- 语音机器人场景下 SQLite 的吞吐远不是瓶颈。

并发模型：

- 单个连接（``check_same_thread=False``），**所有**数据库操作经一把 ``asyncio.Lock``
  串行化，杜绝事务交错；个人机器人场景下这是「简单且正确」的取舍。
- 每个操作通过 ``asyncio.to_thread`` 卸载到线程，不阻塞事件循环。

其它要点：

- 连接置为 ``isolation_level=None``（autocommit），跨语句原子性走 ``transaction()``；
- 迁移前自动备份，最多保留若干份；
- 跨表写入前登记 ``write_ops``，启动时可识别并重放未完成项；
- FTS5 不可用时 ``fts_available`` 为 False，检索层自动降级为 LIKE。
"""

from __future__ import annotations

import asyncio
import json
import re
import shutil
import sqlite3
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, AsyncIterator, Iterable, Mapping, Sequence

from ..spec.errors import StorageError, safe_detail
from .migrations import CURRENT_VERSION, FTS_STATEMENTS, MIGRATIONS

_BACKUP_KEEP = 3


@dataclass(frozen=True)
class ExecuteResult:
    """写入结果，替代裸 cursor（跨线程传递更安全）。"""

    lastrowid: int = 0
    rowcount: int = 0


class Transaction:
    """事务句柄：只暴露参数化执行方法，自动把调用卸载到线程。"""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    async def execute(self, sql: str, params: Sequence[Any] = ()) -> ExecuteResult:
        return await asyncio.to_thread(self._execute_sync, sql, params)

    def _execute_sync(self, sql: str, params: Sequence[Any]) -> ExecuteResult:
        cursor = self._conn.execute(sql, params)
        try:
            return ExecuteResult(int(cursor.lastrowid or 0), int(cursor.rowcount or 0))
        finally:
            cursor.close()

    async def executemany(self, sql: str, seq: Iterable[Sequence[Any]]) -> ExecuteResult:
        return await asyncio.to_thread(self._executemany_sync, sql, seq)

    def _executemany_sync(self, sql: str, seq: Iterable[Sequence[Any]]) -> ExecuteResult:
        cursor = self._conn.executemany(sql, seq)
        try:
            return ExecuteResult(0, int(cursor.rowcount or 0))
        finally:
            cursor.close()

    async def query(self, sql: str, params: Sequence[Any] = ()) -> list[sqlite3.Row]:
        return await asyncio.to_thread(self._query_sync, sql, params)

    def _query_sync(self, sql: str, params: Sequence[Any]) -> list[sqlite3.Row]:
        cursor = self._conn.execute(sql, params)
        try:
            return list(cursor.fetchall())
        finally:
            cursor.close()

    async def query_one(self, sql: str, params: Sequence[Any] = ()) -> sqlite3.Row | None:
        rows = await self.query(sql, params)
        return rows[0] if rows else None

    async def scalar(self, sql: str, params: Sequence[Any] = (), default: Any = None) -> Any:
        row = await self.query_one(sql, params)
        if row is None:
            return default
        value = row[0]
        return default if value is None else value


class Database:
    """异步 SQLite 数据库封装。"""

    def __init__(self, path: str | Path, *, logger: Any | None = None) -> None:
        self._path = Path(path)
        self._logger = logger
        self._conn: sqlite3.Connection | None = None
        self._lock = asyncio.Lock()
        self._fts_available = False
        self._conn_broken = False
        """连接是否已不可信（事务提交/回滚失败后置位）：置位后一律显式报错而不是静默丢写。"""

    # ------------------------------------------------------------------ #
    # 属性
    # ------------------------------------------------------------------ #

    @property
    def path(self) -> Path:
        return self._path

    @property
    def fts_available(self) -> bool:
        return self._fts_available

    # ------------------------------------------------------------------ #
    # 生命周期
    # ------------------------------------------------------------------ #

    async def connect(self) -> None:
        if self._conn is not None and not self._conn_broken:
            return
        if self._conn is not None:
            # 上次事务提交/回滚失败，连接状态不可信：先关掉再重开，不要复用。
            try:
                await asyncio.to_thread(self._conn.close)
            except sqlite3.Error as exc:
                self._warn("重建连接前关闭旧连接失败：%s", safe_detail(exc))
            self._conn = None
        self._conn_broken = False
        self._path.parent.mkdir(parents=True, exist_ok=True)
        try:
            conn = await asyncio.to_thread(self._open_sync)
        except sqlite3.Error as exc:
            raise StorageError(f"打开数据库失败：{safe_detail(exc)}") from exc
        self._conn = conn
        try:
            await self.migrate()
        except StorageError:
            raise
        except Exception as exc:
            # 迁移抛裸 sqlite3.Error 会穿透「只捕 StorageError」的调用方；失败后连接也不能留着。
            try:
                await asyncio.to_thread(conn.close)
            except sqlite3.Error:
                pass
            self._conn = None
            raise StorageError(f"数据库迁移失败：{safe_detail(exc)}") from exc

    def _open_sync(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self._path), check_same_thread=False, timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.isolation_level = None  # autocommit；显式事务由 transaction() 负责
        for pragma in (
            "PRAGMA journal_mode=WAL",
            "PRAGMA synchronous=NORMAL",
            "PRAGMA busy_timeout=5000",
            "PRAGMA foreign_keys=ON",
        ):
            try:
                conn.execute(pragma)
            except sqlite3.Error as exc:
                self._warn("设置 %s 失败：%s", pragma, safe_detail(exc))
        return conn

    async def close(self) -> None:
        conn, self._conn = self._conn, None
        if conn is None:
            return
        try:
            await asyncio.to_thread(conn.close)
        except sqlite3.Error as exc:
            self._warn("关闭数据库失败：%s", safe_detail(exc))

    # ------------------------------------------------------------------ #
    # 基础执行
    # ------------------------------------------------------------------ #

    def _require_conn(self) -> sqlite3.Connection:
        if self._conn is None:
            raise StorageError("数据库尚未连接")
        if self._conn_broken:
            raise StorageError("数据库连接已不可用（上次事务提交/回滚失败），请重载插件重建连接")
        return self._conn

    async def execute(self, sql: str, params: Sequence[Any] = ()) -> ExecuteResult:
        async with self._lock:
            return await Transaction(self._require_conn()).execute(sql, params)

    async def executemany(self, sql: str, seq: Iterable[Sequence[Any]]) -> ExecuteResult:
        async with self._lock:
            return await Transaction(self._require_conn()).executemany(sql, seq)

    async def query(self, sql: str, params: Sequence[Any] = ()) -> list[sqlite3.Row]:
        async with self._lock:
            return await Transaction(self._require_conn()).query(sql, params)

    async def query_one(self, sql: str, params: Sequence[Any] = ()) -> sqlite3.Row | None:
        async with self._lock:
            return await Transaction(self._require_conn()).query_one(sql, params)

    async def scalar(self, sql: str, params: Sequence[Any] = (), default: Any = None) -> Any:
        async with self._lock:
            return await Transaction(self._require_conn()).scalar(sql, params, default)

    # ------------------------------------------------------------------ #
    # 全表导出 / 回灌（全局备份用）
    # ------------------------------------------------------------------ #

    _TABLE_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

    async def table_names(self) -> list[str]:
        """当前库里的普通表（不含 FTS 虚拟表及其影子表、SQLite 内部表）。"""
        rows = await self.query("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
        return [
            str(row["name"])
            for row in rows
            if not str(row["name"]).startswith("sqlite_")
            and str(row["name"]) not in {"schema_version", "write_ops"}
            and not str(row["name"]).startswith("memory_index")
        ]

    async def table_columns(self, table: str) -> list[str]:
        """列出表的列名（用于回灌时过滤掉本版本不存在的字段）。"""
        self._require_table_name(table)
        rows = await self.query(f"PRAGMA table_info({table})")
        return [str(row["name"]) for row in rows]

    async def dump_table(self, table: str, *, batch: int = 5000) -> list[dict[str, Any]]:
        """整表导出为普通字典列表（字段一字不改，恢复时按原样写回）。

        按 ``rowid`` keyset 分批读完整表：既避免大表单条 ``SELECT`` 撑爆内存，
        也避免 ``LIMIT`` 造成的静默截断（截断后配合 replace 恢复会丢失数据）。
        """
        self._require_table_name(table)
        step = max(1, int(batch))
        exported: list[dict[str, Any]] = []
        last_rowid = 0
        while True:
            rows = await self.query(
                f"SELECT rowid AS __rowid, * FROM {table} WHERE rowid > ? ORDER BY rowid LIMIT ?",
                (last_rowid, step),
            )
            if not rows:
                break
            for row in rows:
                exported.append({key: row[key] for key in row.keys() if key != "__rowid"})
            last_rowid = int(rows[-1]["__rowid"])
            if len(rows) < step:
                break
        return exported

    async def count_rows(self, table: str) -> int:
        """表内行数（恢复前估算「将删除多少行」用）。"""
        self._require_table_name(table)
        return int(await self.scalar(f"SELECT COUNT(*) FROM {table}", default=0))

    async def restore_tables(
        self,
        payloads: Mapping[str, Sequence[Mapping[str, Any]]],
        *,
        replace: bool = False,
    ) -> dict[str, int]:
        """在**同一个事务**里逐表回灌，返回 ``表名 → 实际写入行数``。

        - ``replace=False``（merge）：``INSERT OR REPLACE``，备份优先，不动备份之外的行；
        - ``replace=True``（完全覆盖）：先 ``DELETE FROM 表`` 再灌，恢复后该表内容与备份一致
          （备份里没有的行必然不存在）。**空列表同样会清空该表**，这正是「覆盖」的语义。

        整体原子性：任何一张表失败（约束冲突、字段缺失、磁盘错误…）都会让本次事务回滚，
        不会出现「清了没灌上」或「一半表已覆盖、一半没动」的中间状态。调用方必须在
        调用前留好数据库快照——回滚只针对本次事务，覆盖掉的旧数据只能靠快照找回。
        """
        written: dict[str, int] = {}
        pending: list[tuple[str, tuple[str, ...], list[list[Any]]]] = []
        for table, rows in payloads.items():
            self._require_table_name(table)
            columns = await self.table_columns(table)
            if not columns:
                continue
            # 按「实际可用列」分组后批量写入：整表导出的一批行列表一致，天然走 executemany；
            # 手工构造/跨版本的 JSON 里列可能不齐，分组可避免为每行单独准备 SQL。
            groups: dict[tuple[str, ...], list[list[Any]]] = {}
            for row in rows or ():
                if not isinstance(row, Mapping):
                    continue
                usable = tuple(name for name in columns if name in row)
                if usable:
                    groups.setdefault(usable, []).append([row[name] for name in usable])
            if rows and not groups:
                # 行与当前表列完全对不上（跨大版本 schema）：覆盖模式下不能「先清后零写入」。
                self._warn("恢复跳过表 %s：备份行与当前表列完全不匹配", table)
                continue
            if not replace and any(
                usable != tuple(columns) and "id" in usable for usable in groups
            ):
                # 部分列恢复：先按 id 合并现值，避免缺失列落回默认值（forgotten 复活）。
                groups = await self._merge_partial_groups(table, columns, groups)
            for usable, values in groups.items():
                pending.append((table, usable, values))
            written.setdefault(table, 0)

        if not written:
            return written

        async with self.transaction() as tx:
            if replace:
                for table in written:
                    await tx.execute(f"DELETE FROM {table}")
            for table, usable, values in pending:
                column_sql = ", ".join(usable)
                placeholders = ", ".join("?" for _ in usable)
                await tx.executemany(
                    f"INSERT OR REPLACE INTO {table} ({column_sql}) VALUES ({placeholders})",
                    values,
                )
                written[table] += len(values)
        return written

    async def _merge_partial_groups(
        self,
        table: str,
        columns: Sequence[str],
        groups: dict[tuple[str, ...], list[list[Any]]],
    ) -> dict[tuple[str, ...], list[list[Any]]]:
        """把「部分列」分组按主键合并成整行（合并模式专用）。

        直接 ``INSERT OR REPLACE`` 部分列会让未提供的列落回表默认值——
        ``forgotten`` 的记忆会因此「复活」成 ``active``。这里先用既有导出方法
        读出现值（不新增 SQL 文本），与备份行合并后再整行写回；库里不存在的新行
        仍按可用列插入（沿用默认值）。
        """
        full = tuple(columns)
        partial = [usable for usable in groups if usable != full and "id" in usable]
        if not partial:
            return groups
        current_rows = await self.dump_table(table)
        by_id = {
            int(row["id"]): row for row in current_rows if isinstance(row.get("id"), int)
        }
        for usable in partial:
            id_index = usable.index("id")
            leftovers: list[list[Any]] = []
            for row_values in groups[usable]:
                raw_id = row_values[id_index]
                current = by_id.get(raw_id) if isinstance(raw_id, int) else None
                if current is None:
                    leftovers.append(list(row_values))
                    continue
                merged = {**current, **dict(zip(usable, row_values))}
                groups.setdefault(full, []).append([merged.get(name) for name in columns])
            groups.pop(usable, None)
            if leftovers:
                groups[usable] = leftovers
        return groups

    def _require_table_name(self, table: str) -> None:
        """表名只允许 ``[A-Za-z_][A-Za-z0-9_]*``：PRAGMA 无法参数化，必须自行校验。"""
        if not self._TABLE_NAME_RE.match(str(table or "")):
            raise StorageError(f"非法的表名：{table!r}")

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[Transaction]:
        """互斥事务；异常自动回滚。"""
        async with self._lock:
            conn = self._require_conn()
            tx = Transaction(conn)
            await tx.execute("BEGIN IMMEDIATE")
            try:
                yield tx
            except BaseException:
                try:
                    await tx.execute("ROLLBACK")
                except Exception as exc:
                    self._conn_broken = True
                    self._warn("事务回滚失败，连接已标记不可用：%s", safe_detail(exc))
                raise
            else:
                try:
                    await tx.execute("COMMIT")
                except Exception as exc:
                    # COMMIT 失败后 SQLite 会让事务保持活跃：不强制回滚的话，后续
                    # autocommit 写入会悄悄并入这个僵事务，close() 时整体回滚——
                    # 全程没有任何报错，表现为「写入静默丢失」。
                    try:
                        await tx.execute("ROLLBACK")
                    except Exception as rollback_exc:
                        self._conn_broken = True
                        self._warn(
                            "事务提交失败且回滚亦失败，连接已标记不可用：%s",
                            safe_detail(rollback_exc),
                        )
                    raise StorageError(f"事务提交失败：{safe_detail(exc)}") from exc

    # ------------------------------------------------------------------ #
    # 迁移
    # ------------------------------------------------------------------ #

    async def migrate(self) -> None:
        """执行待应用迁移；迁移前自动备份。"""
        conn = self._require_conn()
        await Transaction(conn).execute(
            "CREATE TABLE IF NOT EXISTS schema_version ("
            "version INTEGER PRIMARY KEY, applied_at REAL NOT NULL,"
            "description TEXT NOT NULL DEFAULT '')"
        )
        current = int(
            await Transaction(conn).scalar(
                "SELECT COALESCE(MAX(version), 0) FROM schema_version", default=0
            )
        )

        pending = [item for item in MIGRATIONS if item.version > current]
        if pending:
            backed = await self.backup()
            if backed is None and self._path.exists():
                # 结构变更前必须有一份可用备份，否则失败后无法回退。
                raise StorageError("迁移前数据库备份失败，已中止迁移（避免不可回滚的结构变更）")
            for item in pending:
                await self._apply_migration(item)
            self._info("数据库迁移完成：%s → %s", current, CURRENT_VERSION)

        await self._ensure_fts()

    async def _apply_migration(self, migration: Any) -> None:
        async with self.transaction() as tx:
            for statement in migration.statements:
                await tx.execute(statement)
            await tx.execute(
                "INSERT OR REPLACE INTO schema_version(version, applied_at, description) VALUES (?,?,?)",
                (migration.version, time.time(), migration.description),
            )

    async def _ensure_fts(self) -> None:
        """尝试建立 FTS5 索引表；不支持时置降级标记。"""
        conn = self._require_conn()
        try:
            for statement in FTS_STATEMENTS:
                await Transaction(conn).execute(statement)
            self._fts_available = True
        except sqlite3.Error as exc:
            self._fts_available = False
            self._warn("FTS5 不可用，关键词检索将降级为 LIKE：%s", safe_detail(exc))

    async def backup(self) -> Path | None:
        """备份数据库文件，返回备份路径（失败返回 None，由调用方决定是否中止）。

        走 SQLite 在线备份 API（``snapshot_to``）而不是 ``shutil.copy2``：WAL 模式下
        直接拷主文件会拷到「已提交内容还留在 WAL」的中间态，恢复出来是旧快照。
        """
        if self._conn is None or not self._path.exists():
            return None
        stamp = time.strftime("%Y%m%d-%H%M%S")
        target = self._path.with_name(f"{self._path.name}.bak-{stamp}")
        saved = await self.snapshot_to(target)
        if saved is None:
            self._warn("数据库备份失败（快照 API 返回空）")
            return None
        await self._prune_backups()
        self._info("数据库已备份：%s", target.name)
        return target

    async def snapshot_to(self, target: str | Path) -> Path | None:
        """把当前库**一致性快照**写到 ``target``（导出备份包用）。

        与 ``backup()`` 的区别：``backup()`` 直接拷文件，在 WAL 模式下可能拷到
        「主文件还没落盘」的中间态；``snapshot_to`` 走 SQLite 的在线备份 API，
        会把 WAL 中已提交的内容一并写进目标库，导出的备份包因此可直接打开。
        """
        conn = self._conn
        if conn is None:
            return None
        dest = Path(target)
        dest.parent.mkdir(parents=True, exist_ok=True)

        def _run() -> None:
            out = sqlite3.connect(str(dest))
            try:
                with out:
                    conn.backup(out)
            finally:
                out.close()

        async with self._lock:
            try:
                await asyncio.to_thread(_run)
            except sqlite3.Error as exc:
                self._warn("数据库快照失败：%s", safe_detail(exc))
                return None
        self._info("数据库快照已写出：%s", dest.name)
        return dest

    async def replace_file_from(self, source: str | Path) -> dict[str, Any]:
        """用 ``source`` 整库替换当前库文件（等价「停用插件 → 覆盖库 → 启用插件」）。

        为什么提供它：备份包里的 ``database/*.db`` 是唯一能连 ``kv_state``、FTS 等
        非导出表一起还原的东西，而运行中直接覆盖库文件会让连接指向被替换的 inode
        （表现为「替换成功但数据没变」）。因此这里显式按序做：

        1. 断开连接（SQLite 会把 WAL 收进主文件后关闭）；
        2. 把当前库复制成 ``<库名>.pre-restore-<时间戳>``（回滚凭据，失败时自动放回）；
        3. 清掉 ``-wal`` / ``-shm`` 残留（避免旧 WAL 回放到新库上）；
        4. 用 ``source`` 覆盖主库文件；
        5. 重新连接并跑迁移。

        任何一步失败都会把原库放回并重连后再抛错，不会留下半套文件。
        """
        src = Path(source)
        if not src.is_file():
            raise StorageError(f"整库替换源不存在：{src}")

        wal = self._path.with_name(f"{self._path.name}-wal")
        shm = self._path.with_name(f"{self._path.name}-shm")
        stamp = time.strftime("%Y%m%d-%H%M%S")
        backup = self._path.with_name(f"{self._path.name}.pre-restore-{stamp}")

        replace_error: OSError | None = None
        async with self._lock:
            conn, self._conn = self._conn, None
            self._conn_broken = False
            if conn is not None:
                try:
                    await asyncio.to_thread(conn.close)
                except sqlite3.Error as exc:
                    self._warn("整库替换前关闭连接失败：%s", safe_detail(exc))
            try:
                if self._path.exists():
                    await asyncio.to_thread(shutil.copy2, self._path, backup)
                for side in (wal, shm):
                    if side.exists():
                        await asyncio.to_thread(side.unlink)
                await asyncio.to_thread(shutil.copy2, src, self._path)
            except OSError as exc:
                await self._restore_file(backup)
                replace_error = exc

        if replace_error is not None:
            # 必须在锁外重连：connect() → migrate() → backup()/transaction() 都会再取这把锁，
            # 持锁重连会直接死锁。重连是必须的——否则 _conn 停在 None，插件全面瘫痪。
            try:
                await self.connect()
            except Exception as reconnect_exc:  # noqa: BLE001
                self._warn("整库替换失败后重连失败：%s", safe_detail(reconnect_exc))
            raise StorageError(
                f"整库替换失败（已回滚原库）：{safe_detail(replace_error)}"
            ) from replace_error

        try:
            await self.connect()
            await self._ensure_snapshot_version_ok()
        except Exception as exc:
            # 快照打不开（损坏 / schema 高于当前代码）：放回原库，保证插件还能用
            async with self._lock:
                await self._restore_file(backup)
            try:
                await self.connect()
            except Exception as reconnect_exc:  # noqa: BLE001
                self._warn("回滚后重连失败：%s", safe_detail(reconnect_exc))
            raise StorageError(f"整库替换后无法打开快照（已回滚原库）：{safe_detail(exc)}") from exc

        self._info("整库替换完成：%s → %s（原库备份 %s）", src.name, self._path.name, backup.name)
        return {
            "restored_from": str(src),
            "backup": str(backup) if backup.exists() else "",
            "schema_version": CURRENT_VERSION,
        }

    async def _restore_file(self, backup: Path) -> bool:
        """把 ``backup`` 放回主库位置（替换失败时的回滚动作）。"""
        if not backup.exists():
            return False
        try:
            await asyncio.to_thread(shutil.copy2, backup, self._path)
            return True
        except OSError as exc:
            self._warn("回滚原库失败（原库仍保留在 %s）：%s", backup, safe_detail(exc))
            return False

    async def _ensure_snapshot_version_ok(self) -> None:
        """快照 schema 高于当前代码时拒绝使用。

        迁移链只能向前：高版本库里多出来的列本版本不会用，但 ``migrate()`` 也不会回退，
        后续所有按列名读写的查询都会炸。在「刚打开、还没写任何东西」的窗口内拒绝，
        才是唯一能干净回滚的时机。
        """
        try:
            row = await self.query_one("SELECT COALESCE(MAX(version), 0) AS v FROM schema_version")
        except StorageError:
            raise
        except Exception as exc:  # noqa: BLE001  快照不是本插件库时没有这张表
            self._warn("无法读取快照 schema 版本：%s", safe_detail(exc))
            return
        version = int(row["v"] or 0) if row is not None else 0
        if version > CURRENT_VERSION:
            raise StorageError(
                f"备份包 schema 版本（{version}）高于当前插件（{CURRENT_VERSION}），请先升级插件"
            )

    async def _prune_backups(self) -> None:
        candidates: list[Path] = []
        for pattern in (f"{self._path.name}.bak-*", f"{self._path.name}.pre-restore-*"):
            try:
                candidates.extend(self._path.parent.glob(pattern))
            except OSError:
                continue
        try:
            backups = sorted(candidates, key=lambda item: item.stat().st_mtime, reverse=True)
        except OSError:
            return
        for stale in backups[_BACKUP_KEEP:]:
            try:
                await asyncio.to_thread(stale.unlink)
            except OSError:
                continue

    # ------------------------------------------------------------------ #
    # 可恢复写日志
    # ------------------------------------------------------------------ #

    async def begin_write_op(
        self, op_id: str, op_type: str, step: str, payload: dict[str, Any] | None = None
    ) -> None:
        now = time.time()
        await self.execute(
            "INSERT INTO write_ops(op_id, op_type, step, payload, status, retries,"
            " created_at, updated_at) VALUES (?,?,?,?, 'running', 0, ?, ?)"
            " ON CONFLICT(op_id) DO UPDATE SET step=excluded.step,"
            " payload=excluded.payload, status='running', updated_at=excluded.updated_at",
            (op_id, op_type, step, json.dumps(payload or {}, ensure_ascii=False), now, now),
        )

    async def advance_write_op(
        self,
        op_id: str,
        step: str,
        payload: dict[str, Any] | None = None,
        *,
        status: str = "running",
    ) -> None:
        await self.execute(
            "UPDATE write_ops SET step=?, payload=?, status=?, updated_at=? WHERE op_id=?",
            (step, json.dumps(payload or {}, ensure_ascii=False), status, time.time(), op_id),
        )

    async def finish_write_op(self, op_id: str) -> None:
        await self.execute("DELETE FROM write_ops WHERE op_id=?", (op_id,))

    async def load_open_write_ops(self) -> list[sqlite3.Row]:
        return await self.query(
            "SELECT op_id, op_type, step, payload, status, retries, created_at, updated_at"
            " FROM write_ops WHERE status='running' ORDER BY created_at ASC"
        )

    async def bump_write_op_retry(self, op_id: str, *, limit: int = 3) -> bool:
        """重试计数 +1；达到上限置为 ``failed`` 并返回 False。"""
        row = await self.query_one("SELECT retries FROM write_ops WHERE op_id=?", (op_id,))
        if row is None:
            return False
        retries = int(row["retries"]) + 1
        status = "running" if retries < limit else "failed"
        await self.execute(
            "UPDATE write_ops SET retries=?, status=?, updated_at=? WHERE op_id=?",
            (retries, status, time.time(), op_id),
        )
        return status == "running"

    # ------------------------------------------------------------------ #
    # 日志
    # ------------------------------------------------------------------ #

    def _info(self, message: str, *args: Any) -> None:
        if self._logger is not None:
            self._logger.info(message, *args)

    def _warn(self, message: str, *args: Any) -> None:
        if self._logger is not None:
            self._logger.warning(message, *args)


class SqliteStateStore:
    """``loop.StateStore`` 的 SQLite 实现（供调度器做当日幂等）。"""

    def __init__(self, db: Database) -> None:
        self._db = db

    async def get(self, key: str, default: Any = None) -> Any:
        row = await self._db.query_one("SELECT value FROM kv_state WHERE key=?", (key,))
        if row is None:
            return default
        try:
            return json.loads(row["value"])
        except (TypeError, ValueError):
            return default

    async def set(self, key: str, value: Any) -> None:
        await self._db.execute(
            "INSERT INTO kv_state(key, value, updated_at) VALUES (?,?,?)"
            " ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
            (key, json.dumps(value, ensure_ascii=False), time.time()),
        )

    async def delete(self, key: str) -> None:
        await self._db.execute("DELETE FROM kv_state WHERE key=?", (key,))

    async def keys(self, prefix: str = "") -> list[str]:
        if prefix:
            escaped = prefix.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            rows = await self._db.query(
                "SELECT key FROM kv_state WHERE key LIKE ? ESCAPE '\\'", (escaped + "%",)
            )
        else:
            rows = await self._db.query("SELECT key FROM kv_state")
        return [str(row["key"]) for row in rows]
