"""拟人化回复门控：让 Bot「有时等别人说几句再回、有时不接茬」。

为什么需要它
------------

``group`` 域的「读空气」只管 Bot **主动**插话（没被 @ 时），靠注意力阈值决定要不要
自己开口；但一旦被 @ / 引用 / 唤醒词点名，``GroupChatService.decide`` 会直接短路成
``reply``，于是「问一句回一句」，毫无真人的「先看对方是不是真在问、等对方把一段话发完、
有时干脆不接茬」的感觉。

本模块把这套「被点名 / 私聊」场景也纳入门控，复用与「读空气」同源的合并窗口：

- **攒话（merge window）**：被点名后等一个极短的自然停顿，把对方连发的几条合并成
  一段再回一次，而不是每条都回；
- **选择性沉默**：纯表情 / 废话一定跳过；含问句的一定回（问句期待回答）；其余非问句
  的闲聊 / 陈述按 ``silence_rate`` 概率不接茬，像真人偶尔没回应。

设计原则（与 ``group`` 域一致）：零模型调用、可解释、可单测；是否攒话 / 是否沉默只依赖
本地信号与可配置概率，不引入额外 LLM 开销。
"""

from __future__ import annotations

import asyncio
import math
import random
import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping

from .group.attention import has_question
from .harness.protocols import EventView, GroupDecision
from .spec.capabilities import as_bool, as_float, as_int, get_path
from .support import truncate

_MERGE_POLL_SECONDS = 0.2
"""合并窗口轮询间隔（秒）。"""

# 仅保留 CJK、字母、数字；其余（标点、emoji、空白）一律视为无实义。
_FILLER_KEEP = re.compile(r"[^\w\u4e00-\u9fff]", flags=re.UNICODE)

_LEADING_MENTION = re.compile(r"^(?:\s|[@＠][^\s@＠]+)+")
"""消息开头的 @ 提及前缀（如「@机器人 」）。

被 @ 唤醒时框架的 ``message_str`` 会保留「@昵称」原文；判定废话 / 问句前必须剥掉，
否则「@机器人 👍」会被当成有效内容（昵称本身是实词），纯表情 @ 也永远拦不住。
"""


@dataclass
class ReplyGateConfig:
    """拟人化回复门控参数。"""

    enabled: bool = True
    """总开关：关闭后群聊被@与私聊都退回框架默认行为（每条必回）。"""

    silence_rate: float = 0.3
    """非问句闲聊 / 陈述「本次不接茬」的概率（0~1）；问句永远回。"""

    skip_filler: bool = True
    """纯表情 / 废话是否一定跳过（不回复）。"""

    merge_window_seconds: float = 1.0
    """攒话窗口（秒）：窗口内到达的同一会话后续消息合并为一次回复；0 表示关闭。"""

    merge_max_messages: int = 4
    """单次最多合并的消息条数。"""

    merge_max_chars: int = 800
    """合并后文本的最大字符数。"""

    @classmethod
    def from_mapping(cls, config: Mapping[str, Any]) -> "ReplyGateConfig":
        return cls(
            enabled=as_bool(get_path(config, "reply_gate.enabled", True), True),
            silence_rate=as_float(
                get_path(config, "reply_gate.silence_rate", 0.3),
                0.3,
                low=0.0,
                high=1.0,
            ),
            skip_filler=as_bool(get_path(config, "reply_gate.skip_filler", True), True),
            merge_window_seconds=as_float(
                get_path(config, "reply_gate.merge_window_seconds", 1.0),
                1.0,
                low=0.0,
                high=10.0,
            ),
            merge_max_messages=as_int(
                get_path(config, "reply_gate.merge_max_messages", 4),
                4,
                low=1,
                high=20,
            ),
            merge_max_chars=as_int(
                get_path(config, "reply_gate.merge_max_chars", 800),
                800,
                low=100,
                high=8000,
            ),
        )


def _is_filler(text: str) -> bool:
    """是否「无实义内容」（纯表情、标点、单字等）。

    保留 CJK / 字母 / 数字后若不足 2 个字符即视为废话，避免对「哈哈」「hi」这类
    真实表达误判，但把「👍」「…」「？」拦下。
    """

    cleaned = _FILLER_KEEP.sub("", text)
    return len(cleaned) < 2


class ReplyGate:
    """被点名 / 私聊场景的回复门控器：攒话 + 选择性沉默。"""

    def __init__(
        self,
        *,
        config: ReplyGateConfig,
        clock: Callable[[], float] | None = None,
        rng: Callable[[], float] | None = None,
    ) -> None:
        self._config = config
        self._clock = clock or time.time
        self._rng = rng if rng is not None else random.random
        # 进行中的合并窗口：umo -> _PendingMerge（仅内存，重启重置）。
        self._pending: dict[str, "_PendingMerge"] = {}
        self._stats: dict[str, int] = {
            "reply": 0,
            "silent_filler": 0,
            "silent_skip": 0,
            "merged": 0,
        }

    @property
    def config(self) -> ReplyGateConfig:
        return self._config

    def snapshot(self) -> dict[str, Any]:
        return {
            "enabled": bool(self._config.enabled),
            "silence_rate": self._config.silence_rate,
            "skip_filler": self._config.skip_filler,
            "merge_window_seconds": self._config.merge_window_seconds,
            "pending_windows": len(self._pending),
            "stats": dict(self._stats),
        }

    # ------------------------------------------------------------------ #
    # 决策
    # ------------------------------------------------------------------ #

    async def decide(self, view: EventView, now: float | None = None) -> GroupDecision:
        """给出本次「被点名 / 私聊」消息的处理决策。

        私聊没有 wake / mentioned 概念，所有私聊消息都视为「被点名」进入本决策；
        群聊中只在 ``on_group_message`` 判定为被点名后才调用本方法。
        """

        if not self._config.enabled:
            return GroupDecision(action="reply", reason="门控未启用")

        now = now if now is not None else self._clock()
        text = _LEADING_MENTION.sub("", (view.text or "").strip())

        # 已有合并窗口：本条并入后静默（同一波消息只回答一次）。
        pending = self._pending.get(view.umo)
        if pending is not None:
            self._offer(pending, text)
            return GroupDecision(action="silent", reason="已合并到本次回复")

        if not text:
            return GroupDecision(action="silent", reason="无文本内容")

        merged_text, merged = await self._merge_window(view, now)
        # 判定用文本：合并结果优先，单条时回落原文；决策携带的改写文本只在
        # 真正发生合并（merged > 1）时才非空——单条消息不应改写事件原文。
        check_text = merged_text or text

        # 纯表情 / 废话：一定不回。
        if self._config.skip_filler and _is_filler(check_text):
            self._stats["silent_filler"] += 1
            return GroupDecision(action="silent", reason="纯表情/废话")

        # 含问句：一定回（问句期待回答）。
        if has_question(check_text):
            self._stats["reply"] += 1
            return GroupDecision(
                action="interject",
                reason="含问句，必回",
                text=merged_text,
                merged=merged,
            )

        # 非问句闲聊 / 陈述：按概率不接茬，模仿真人偶尔没回应。rng 的约定是
        # 「越大越倾向沉默」：rng() 落在 [1 - silence_rate, 1) 区间（测度恰为
        # silence_rate）即本次不接茬，保证沉默概率严格等于配置值。
        if self._rng() >= 1.0 - self._config.silence_rate:
            self._stats["silent_skip"] += 1
            return GroupDecision(action="silent", reason="非问句闲聊，本次不接茬")

        self._stats["reply"] += 1
        return GroupDecision(
            action="interject",
            reason="非问句，正常回",
            text=merged_text,
            merged=merged,
        )

    # ------------------------------------------------------------------ #
    # 合并窗口（攒话）
    # ------------------------------------------------------------------ #

    async def _merge_window(self, view: EventView, now: float) -> tuple[str, int]:
        """认领并等待合并窗口，收集同一会话的后续消息。

        返回 ``(合并后的文本, 合并条数)``：只有一条消息时返回 ``("", 1)``，
        表示无需改写事件文本。窗口的认领在任何 ``await`` 之前完成，因此并发到达的
        消息只会有一条成为 leader，其余在入口处被合并。
        """

        window = self._config.merge_window_seconds
        if window <= 0 or not view.text.strip():
            return "", 1

        pending = _PendingMerge(deadline=now + window, texts=[view.text.strip()])
        self._pending[view.umo] = pending
        try:
            for _ in range(max(1, math.ceil(window / _MERGE_POLL_SECONDS))):
                if len(pending.texts) >= self._config.merge_max_messages:
                    break
                remain = pending.deadline - self._clock()
                if remain <= 0:
                    break
                await asyncio.sleep(min(remain, _MERGE_POLL_SECONDS))
        finally:
            if self._pending.get(view.umo) is pending:
                self._pending.pop(view.umo, None)

        if len(pending.texts) <= 1:
            return "", 1
        self._stats["merged"] += max(0, len(pending.texts) - 1)
        joined = truncate("\n".join(pending.texts), self._config.merge_max_chars)
        return joined, len(pending.texts)

    def _offer(self, pending: "_PendingMerge", text: str) -> None:
        """把后续消息并入合并窗口（超出条数上限即丢弃）。"""

        stripped = text.strip()
        if not stripped or len(pending.texts) >= self._config.merge_max_messages:
            return
        pending.texts.append(stripped)


@dataclass
class _PendingMerge:
    """进行中的合并窗口。"""

    deadline: float
    texts: list[str] = field(default_factory=list)
