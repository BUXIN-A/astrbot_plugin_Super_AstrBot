"""JSONL 追踪导出：内存队列 + 按天滚动文件。

设计约束（与插件其余部分一致）：

- **旁路**：调用方 ``emit`` 只入队，不等待磁盘；写盘失败只记日志，不抛异常。
- **不阻塞事件循环**：写盘在后台任务里串行完成，单行体积由 ``max_payload_chars`` 截断。
- **可丢弃**：队列满时丢最旧的记录并计数，宁可少一条追踪也不能拖慢对话。
- **可关**：默认关闭；关闭时 ``TraceSink`` 不创建任务、不产生任何 IO。

文件格式：每行一个 JSON 对象，字段见 ``TraceSink._record``。读取方按
``(trace_id, ts)`` 关联框架层事件。
"""

from __future__ import annotations

import asyncio
import contextvars
import json
import re
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

TRACE_VERSION = 1
"""JSONL 结构版本：字段变更时递增，读取方按版本兼容。"""

_FILE_PREFIX = "trace-"
_FILE_SUFFIX = ".jsonl"

_MOBILE_RE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")

_current_trace: contextvars.ContextVar[tuple[str, str] | None] = contextvars.ContextVar(
    "sab_trace_ref", default=None
)
"""当前异步上下文里的 ``(trace_id, umo)``，由钩子入口设置、出口复位。"""


def trace_ref_for(event: Any) -> tuple[str, str]:
    """从 AstrBot 事件推导稳定的追踪键。

    优先用 ``umo#message_id``：同一条消息在门控、LLM 请求、发送后等阶段
    会拿到同一个键，便于外部控制台把多个阶段串成一条时间线。
    """
    try:
        umo = str(getattr(event, "unified_msg_origin", "") or "")
    except Exception:
        umo = ""
    try:
        message_obj = getattr(event, "message_obj", None)
        message_id = str(getattr(message_obj, "message_id", "") or "")
    except Exception:
        message_id = ""
    if message_id:
        return f"{umo}#{message_id}", umo
    return f"{umo}@{int(time.time() * 1000)}", umo


def bind_trace(ref: tuple[str, str]) -> contextvars.Token:
    return _current_trace.set(ref)


def reset_trace(token: contextvars.Token) -> None:
    try:
        _current_trace.reset(token)
    except Exception:  # pragma: no cover - 上下文已被丢弃时忽略
        pass


def current_trace() -> tuple[str, str]:
    return _current_trace.get() or ("", "")


def _sanitize(value: Any, max_chars: int, *, redact: bool, depth: int = 0) -> Any:
    """截断 + 脱敏；返回可 JSON 序列化的结构。"""
    if depth > 6:
        return "…"
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        text = value
        if redact:
            text = _EMAIL_RE.sub("***@***", text)
            text = _MOBILE_RE.sub("1**********", text)
        if len(text) > max_chars:
            return text[:max_chars] + f"…(+{len(text) - max_chars} 字)"
        return text
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        for index, (key, item) in enumerate(value.items()):
            if index >= 40:
                result["…"] = f"+{len(value) - 40} 个键"
                break
            result[str(key)[:64]] = _sanitize(
                item, max_chars, redact=redact, depth=depth + 1
            )
        return result
    if isinstance(value, (list, tuple, set)):
        items = list(value)
        result = [
            _sanitize(item, max_chars, redact=redact, depth=depth + 1)
            for item in items[:50]
        ]
        if len(items) > 50:
            result.append(f"…(+{len(items) - 50} 项)")
        return result
    try:
        return _sanitize(str(value), max_chars, redact=redact, depth=depth + 1)
    except Exception:
        return "…"


class TraceSink:
    """把插件事件写成按天滚动的 JSONL。"""

    def __init__(
        self,
        directory: Path | str,
        *,
        retention_days: int = 3,
        max_payload_chars: int = 4000,
        redact: bool = True,
        logger: Any | None = None,
        max_queue: int = 2000,
    ) -> None:
        self._directory = Path(directory)
        self._retention_days = max(1, int(retention_days))
        self._max_payload_chars = max(200, int(max_payload_chars))
        self._redact = bool(redact)
        self._logger = logger
        self._queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=max(100, int(max_queue)))
        self._task: asyncio.Task[None] | None = None
        self._closing = False
        self._handle: Any | None = None
        self._day = ""
        self._dropped = 0
        self._written = 0
        self._last_write_error_at = 0.0
        """写盘失败后的静默起点：期间丢弃 log.* 镜像，防止「写盘失败 → 告警日志
        → 再次入队 → 再次失败」自反馈循环。"""

    def _log_muted(self) -> bool:
        return (time.time() - self._last_write_error_at) < 30.0

    # ------------------------------------------------------------------ #
    # 生命周期
    # ------------------------------------------------------------------ #

    def start(self) -> None:
        """在当前事件循环里启动后台写盘任务（重复调用无副作用）。"""
        if self._task is not None and not self._task.done():
            return
        self._closing = False
        try:
            self._directory.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            self._warn("追踪目录不可用（%s）：%s", self._directory, exc)
            return
        self._prune()
        self._task = asyncio.create_task(self._run(), name="sab-trace-sink")

    async def stop(self) -> None:
        """停止写盘：尽量把队列里的事件写完，超时则放弃。"""
        self._closing = True
        task = self._task
        if task is None:
            self._close_handle()
            return
        try:
            await asyncio.wait_for(task, timeout=3.0)
        except (asyncio.TimeoutError, asyncio.CancelledError):
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass
        finally:
            self._task = None
            self._close_handle()

    # ------------------------------------------------------------------ #
    # 写入
    # ------------------------------------------------------------------ #

    def emit(
        self,
        stage: str,
        *,
        trace_id: str = "",
        umo: str = "",
        status: str = "ok",
        duration_ms: float = 0.0,
        summary: str = "",
        payload: Any = None,
    ) -> None:
        """入队一条事件；永不抛异常。"""
        if self._task is None or self._closing:
            return
        # 写盘失败静默期：日志镜像本身就是事件的来源之一，若继续入队，
        # 「失败→告警→入队→失败」会自持循环；业务事件不在此列（失败时反正丢）。
        if str(stage).startswith("log.") and self._log_muted():
            return
        try:
            record = {
                "v": TRACE_VERSION,
                "ts": round(time.time(), 3),
                "source": "super",
                "stage": str(stage)[:64],
                "trace_id": str(trace_id)[:200],
                "umo": str(umo)[:200],
                "status": str(status)[:16],
                "duration_ms": round(float(duration_ms or 0.0), 2),
                "summary": _sanitize(
                    str(summary or ""),
                    min(self._max_payload_chars, 500),
                    redact=self._redact,
                ),
                "payload": _sanitize(
                    payload or {}, self._max_payload_chars, redact=self._redact
                ),
            }
            self._queue.put_nowait(record)
        except asyncio.QueueFull:
            # 丢最旧的一条，保留最新现场
            self._dropped += 1
            try:
                self._queue.get_nowait()
                self._queue.task_done()
            except Exception:
                pass
            try:
                self._queue.put_nowait(record)
            except Exception:
                pass
        except Exception as exc:  # pragma: no cover - 绝不影响业务
            self._warn("追踪事件入队失败：%s", exc)

    async def _run(self) -> None:
        while True:
            if self._closing and self._queue.empty():
                break
            try:
                first = await asyncio.wait_for(self._queue.get(), timeout=0.5)
            except asyncio.TimeoutError:
                continue
            except asyncio.CancelledError:
                raise
            batch = [first]
            while len(batch) < 200:
                try:
                    batch.append(self._queue.get_nowait())
                except asyncio.QueueEmpty:
                    break
            try:
                self._write(batch)
            except Exception as exc:  # 写盘失败：丢弃本批，不影响后续
                # 先静默再告警：告警经 _warn 镜像回队列，必须落在静默期之后
                self._last_write_error_at = time.time()
                self._warn("追踪写盘失败：%s", exc)
            finally:
                for _ in batch:
                    try:
                        self._queue.task_done()
                    except Exception:
                        pass

    def _write(self, records: list[dict[str, Any]]) -> None:
        day = datetime.now().strftime("%Y%m%d")
        if self._handle is None or day != self._day:
            self._close_handle()
            self._directory.mkdir(parents=True, exist_ok=True)
            path = self._directory / f"{_FILE_PREFIX}{day}{_FILE_SUFFIX}"
            self._handle = path.open("a", encoding="utf-8", buffering=1)
            self._day = day
            self._prune()
        for record in records:
            self._handle.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
        self._written += len(records)

    def _close_handle(self) -> None:
        handle = self._handle
        self._handle = None
        if handle is not None:
            try:
                handle.close()
            except Exception:
                pass

    def _prune(self) -> None:
        """删除超过保留天数的按天文件。"""
        cutoff = datetime.now() - timedelta(days=self._retention_days)
        try:
            for path in self._directory.glob(f"{_FILE_PREFIX}*{_FILE_SUFFIX}"):
                stem = path.stem[len(_FILE_PREFIX) :]
                try:
                    day = datetime.strptime(stem, "%Y%m%d")
                except ValueError:
                    continue
                if day < cutoff:
                    try:
                        path.unlink()
                    except OSError:
                        continue
        except OSError:
            pass

    # ------------------------------------------------------------------ #
    # 状态
    # ------------------------------------------------------------------ #

    def state(self) -> dict[str, Any]:
        return {
            "enabled": self._task is not None,
            "directory": str(self._directory),
            "retention_days": self._retention_days,
            "written": self._written,
            "pending": self._queue.qsize(),
            "dropped": self._dropped,
        }

    def _warn(self, message: str, *args: Any) -> None:
        logger = self._logger
        if logger is None:
            return
        try:
            logger.warning("[trace] " + message, *args)
        except Exception:
            pass
