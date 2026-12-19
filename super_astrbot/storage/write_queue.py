"""写入重试队列（借鉴 livingmemory 的 memory_write_ops 思路）。

热路径（消息采集 / 反思落库）的写库失败不再静默丢失：

1. 写入前先在 ``write_ops`` 记账（status=pending）；
2. 失败按退避重试（默认 3 次，0.6s×attempt）；
3. 最终失败标记 status=failed 保留现场（retries/step 留痕），供人工排查或启动修复重放；
4. 记账本身的失败绝不阻断写入本体。

队列不做异步缓冲——``run`` 是同步等待语义，调用方行为与直写完全一致，
只是多了重试与留痕。这保证接线不会改变任何既有返回值语义。
"""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any, Awaitable, Callable
from uuid import uuid4


def _detail(exc: Exception | None) -> str:
    return str(exc or "")[:300]


class WriteRetryQueue:
    """带记账与退避重试的写入执行器。"""

    def __init__(
        self,
        db: Any,
        logger: Any = None,
        *,
        max_attempts: int = 3,
        backoff_seconds: float = 0.6,
    ) -> None:
        self._db = db
        self._logger = logger
        self._max_attempts = max(1, int(max_attempts))
        self._backoff = max(0.1, float(backoff_seconds))

    async def run(
        self, op_type: str, payload: dict[str, Any], fn: Callable[[], Awaitable[Any]]
    ) -> Any:
        """执行 ``fn``：成功返回其结果；重试耗尽后抛出最后一次异常。"""
        op_id = uuid4().hex
        now = time.time()
        try:
            await self._db.execute(
                "INSERT INTO write_ops(op_id, op_type, step, payload, status, retries,"
                " created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
                (
                    op_id,
                    str(op_type),
                    0,
                    json.dumps(payload, ensure_ascii=False, default=str)[:2000],
                    "pending",
                    0,
                    now,
                    now,
                ),
            )
        except Exception:  # noqa: BLE001 - 记账失败不阻断写入本体
            pass

        last_exc: Exception | None = None
        for attempt in range(1, self._max_attempts + 1):
            try:
                result = await fn()
            except Exception as exc:  # noqa: BLE001 - 记录后重试
                last_exc = exc
                await self._mark(op_id, status="pending", step=attempt)
                if attempt < self._max_attempts:
                    await asyncio.sleep(self._backoff * attempt)
                continue
            await self._mark(op_id, status="done", step=attempt)
            return result
        await self._mark(op_id, status="failed", step=self._max_attempts)
        self._warn(
            "写入重试耗尽：%s（%d 次尝试）：%s",
            op_type,
            self._max_attempts,
            _detail(last_exc),
        )
        assert last_exc is not None
        raise last_exc

    async def _mark(self, op_id: str, *, status: str, step: int) -> None:
        try:
            await self._db.execute(
                "UPDATE write_ops SET status=?, step=?, retries=?, updated_at=? WHERE op_id=?",
                (status, step, max(0, step - 1), time.time(), op_id),
            )
        except Exception:  # noqa: BLE001
            pass

    def _warn(self, message: str, *args: Any) -> None:
        if self._logger is None:
            return
        try:
            self._logger.warning("[write-queue] " + message, *args)
        except Exception:  # noqa: BLE001
            pass
