"""群聊语义服务：读空气决策、冷却与配额、并发合并。

决策链（自上而下短路，前者优先级更高）：

1. 能力关闭 → 不参与（门控 filter 已保证，这里只做兜底）；
2. 被 @ / 引用 Bot → 沿用框架既有链路正常回复，**不干预**；
3. 进行中的合并窗口收集同一会话的后续消息，避免同一波消息被回答多次；
4. @ 其他群友 / 引用其他群友 → 静默，避免把群友间的提问误认成在问 Bot；
5. 无文本 / 名单外 / 冷却中 / 已达配额 → 静默（这几步零成本，先做）；
6. 未点名 Bot 的疑问先观察近期发言并等待群友接话；有人回应就礼让；
7. 对合并后的整段文本评分
   （用户常把一句话拆成几条发，逐条评分会让它们全部落空）；
8. 注意力得分低于阈值 → 静默；否则插话。

并发安全：合并窗口的「认领」发生在任何 ``await`` 之前，因此在单线程事件循环里只有
第一条消息能成为 leader；从「检查配额」到「登记已回复」同样没有 ``await``，
不会出现同一会话两条并发插话。
"""

from __future__ import annotations

import asyncio
import math
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Callable, Deque

from ..harness.protocols import EventView, GroupDecision, GroupSignals
from ..support import truncate
from .attention import AttentionScore, addresses_bot, has_question, score_message
from .config import (
    ENGINE_FULL,
    ENGINE_LEGACY,
    GroupConfig,
)
from .expression import pick_backchannel, typing_delay
from .opportunity import Opportunity, score_opportunity
from .state import ConversationState, meaningful_tokens

_HOUR = 3600.0
_RECENT_BOT_TEXTS = 3
_MERGE_POLL_SECONDS = 0.2
_BURST_WINDOW_SECONDS = 20.0
_BURST_COUNT = 3
_RECENT_MESSAGES = 12
_BACKCHANNEL_COOLDOWN = 90.0
"""短反应的最小间隔：它不占插话配额，但也不能连着「确实」「确实」。"""


@dataclass
class _SessionState:
    """单个群会话的运行态（仅内存，重启后重置）。"""

    last_reply_at: float = 0.0
    reply_times: Deque[float] = field(default_factory=deque)
    recent_bot_texts: Deque[str] = field(default_factory=lambda: deque(maxlen=_RECENT_BOT_TEXTS))
    recent_messages: Deque["_RecentMessage"] = field(
        default_factory=lambda: deque(maxlen=_RECENT_MESSAGES)
    )
    conversation: ConversationState = field(default_factory=ConversationState)
    recent_backchannels: Deque[str] = field(default_factory=lambda: deque(maxlen=5))
    last_backchannel_at: float = 0.0
    last_msg_len: int = 0
    last_msg_at: float = 0.0
    prev_len: int = 0
    prev_gap: float = 0.0


@dataclass(frozen=True)
class _RecentMessage:
    at: float
    sender_id: str


@dataclass
class _PendingMerge:
    """进行中的合并窗口。"""

    deadline: float
    texts: list[str] = field(default_factory=list)
    senders: set[str] = field(default_factory=set)
    bot_addressed: bool = False
    cancelled: bool = False


class GroupChatService:
    """群聊「读空气」决策器。"""

    def __init__(
        self,
        *,
        config: GroupConfig,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self._config = config
        self._clock = clock or time.time
        self._sessions: dict[str, _SessionState] = {}
        self._pending: dict[str, _PendingMerge] = {}
        self._stats: dict[str, int] = {
            "interjects": 0,
            "silent": 0,
            "merged": 0,
            "peer_replies": 0,
            "backchannels": 0,
            "holds": 0,
        }
        self._last: dict[str, Any] = {}

    @property
    def config(self) -> GroupConfig:
        return self._config

    def can_activate(self) -> bool:
        """能力是否生效（供 harness 门控使用）。"""
        return bool(self._config.enabled)

    # ------------------------------------------------------------------ #
    # 决策
    # ------------------------------------------------------------------ #

    async def decide(self, view: EventView, signals: GroupSignals) -> GroupDecision:
        """给出本次群消息的处理决策。"""
        if not self._config.enabled:
            return GroupDecision(action="reply", reason="未启用")
        if signals.wake or signals.mentioned:
            pending = self._pending.get(view.umo)
            if pending is not None:
                pending.cancelled = True
            return GroupDecision(action="reply", reason="被直接提及")
        if not view.is_group:
            return GroupDecision(action="reply", reason="非群聊")

        now = self._clock()
        state = self._sessions.setdefault(view.umo, _SessionState())
        if signals.self_id:
            state.conversation.my_sender_id = signals.self_id
        # 话题词袋必须在「本条消息入库前」取快照：否则这条消息自己会出现在词袋里，
        # 相关性恒接近 1，等于没有相关性判断。
        prior_tokens = state.conversation.decayed_tokens(now=now)
        burst = self._observe(state, view, now)

        # 进行中的窗口先接收同会话的新消息，包括 @ 其他人或直接叫 Bot 的跟进。
        # 这样不会丢掉「群友已接话」信号，也不会把一波连续发言触发成两次回复。
        pending = self._pending.get(view.umo)
        if pending is not None:
            self._offer(
                pending,
                view.text,
                view.sender_id,
                directed_to_bot=addresses_bot(view.text, self._config.bot_aliases),
            )
            return self._silent("已合并到上一条消息", umo=view.umo, now=now)

        legacy = self._config.engine == ENGINE_LEGACY
        if signals.directed_elsewhere and legacy:
            # legacy 引擎保留「@别人就彻底闭嘴」；light/full 改由许可乘子 P=0.35 表达，
            # 因为人类在别人对谈时也会偶尔插一句，只是不会每次都接。
            return self._silent("该消息明确指向其他群友，不抢答", umo=view.umo, now=now)

        if addresses_bot(view.text, self._config.bot_aliases):
            self._last = {
                "action": "interject",
                "umo": view.umo,
                "attention": 1.0,
                "reason": "通过称呼直接点名",
                "merged": 1,
                "at": now,
            }
            return GroupDecision(action="interject", reason="通过称呼直接点名", attention=1.0)

        # 零成本前置检查：为注定静默的消息白等一个合并窗口没有意义。
        if not view.text.strip():
            return self._silent("无文本内容", umo=view.umo, now=now)
        if not self._config.allows(umo=view.umo, group_id=view.group_id):
            return self._silent("会话不在允许名单内", umo=view.umo, now=now)
        if now - state.last_reply_at < self._config.cooldown_seconds:
            return self._silent("冷却中", umo=view.umo, now=now)
        if self._hourly_count(state, now) >= self._config.max_per_hour:
            return self._silent("已达每小时上限", umo=view.umo, now=now)

        if (
            legacy
            and self._config.response_wait_seconds > 0
            and has_question(view.text)
            and self._has_recent_peer_turn(state, view, now)
        ):
            self._stats["peer_replies"] += 1
            return self._silent(
                "最近群聊上下文显示群友正在对话，不抢答",
                umo=view.umo,
                now=now,
            )

        text, merged, peer_spoke, bot_addressed, cancelled = await self._merge_window(
            view, now
        )
        if cancelled:
            return self._silent(
                "后续消息已直接点名 Bot，交由框架回复",
                umo=view.umo,
                now=self._clock(),
            )
        if (
            legacy
            and peer_spoke
            and not bot_addressed
            and has_question(view.text)
            and not addresses_bot(view.text, self._config.bot_aliases)
        ):
            self._stats["peer_replies"] += 1
            return self._silent(
                "等待期间已有群友接话，不抢答",
                umo=view.umo,
                now=self._clock(),
            )
        if legacy:
            score = (
                AttentionScore(1.0, ("通过称呼直接点名",))
                if bot_addressed
                else score_message(
                    text or view.text,
                    aliases=self._config.bot_aliases,
                    recent_texts=state.recent_bot_texts,
                    burst=burst,
                    weights=self._config.attention_weights,
                )
            )
            value = score.value
            detail = score.describe()
            relevance = 0.0
            threshold = self._config.attention_threshold
        elif bot_addressed:
            value, detail, relevance = 1.0, "通过称呼直接点名", 1.0
            threshold = self._config.interject_threshold
        else:
            opportunity: Opportunity = score_opportunity(
                text or view.text,
                state=state.conversation,
                now=now,
                aliases=self._config.bot_aliases,
                directed_elsewhere=signals.directed_elsewhere,
                group_tokens=prior_tokens,
                activity=self._config.activity,
                prev_len=state.prev_len,
                prev_gap=state.prev_gap,
                burst=burst,
            )
            value = opportunity.score
            detail = opportunity.describe()
            relevance = opportunity.relevance
            threshold = self._config.interject_threshold
            # 犹豫窗口：上一轮「想接没接」，这一条给一点补偿，模拟「刚才就想说」。
            if now < state.conversation.hold_until:
                value = min(1.0, value + 0.08)
                detail = f"{detail}+犹豫加成"

        if value < threshold:
            return self._silent(
                f"注意力不足（{detail}）",
                umo=view.umo,
                now=now,
                attention=value,
            )

        action = "interject"
        if self._config.engine == ENGINE_FULL and not bot_addressed:
            action = self._pick_action(value=value, relevance=relevance, state=state, now=now)
        if action == "silent":
            return self._silent(
                f"机会不足（{detail}）",
                umo=view.umo,
                now=now,
                attention=value,
            )
        if action == "hold":
            state.conversation.hold_until = now + self._config.hold_seconds
            self._stats["holds"] += 1
            self._last = {
                "action": "hold",
                "umo": view.umo,
                "attention": round(value, 3),
                "reason": detail,
                "at": now,
            }
            return GroupDecision(
                action="hold",
                reason=f"犹豫（{detail}）",
                attention=value,
                delay=self._config.hold_seconds,
            )
        if action == "backchannel":
            line = pick_backchannel(
                style=self._config.backchannel_style,
                recent=list(state.recent_backchannels),
            )
            if not line:
                return self._silent("短反应词库为空", umo=view.umo, now=now, attention=value)
            state.recent_backchannels.append(line)
            state.last_backchannel_at = now
            self._stats["backchannels"] += 1
            self._last = {
                "action": "backchannel",
                "umo": view.umo,
                "attention": round(value, 3),
                "reason": detail,
                "text": line,
                "at": now,
            }
            return GroupDecision(
                action="backchannel",
                reason=f"短反应（{detail}）",
                attention=value,
                text=line,
                delay=0.3,
            )

        # 登记已回复（同步、无 await）→ 同会话后续消息要么被窗口合并、要么撞上冷却。
        self._mark_replied(state, now)
        self._stats["interjects"] += 1
        self._stats["merged"] += max(0, merged - 1)
        self._last = {
            "action": "interject",
            "umo": view.umo,
            "attention": round(value, 3),
            "reason": detail,
            "merged": merged,
            "at": now,
        }
        return GroupDecision(
            action="interject",
            reason=f"注意力 {detail}",
            attention=value,
            text=text,
            merged=merged,
            delay=(
                typing_delay(view.text, enabled=self._config.typing_delay_enabled)
                if self._config.engine == ENGINE_FULL
                else 0.0
            ),
        )

    def _pick_action(
        self, *, value: float, relevance: float, state: _SessionState, now: float
    ) -> str:
        """六档动作映射（仅 ``engine=full`` 使用）。

        - 插话线以上 → interject
        - 短反应线以上且话题相关 → backchannel（不占插话配额，但 90 秒限一次）
        - 再低一档 → hold（本次静默，窗口内下一条获得加分）
        - 其余 → silent
        - **retreat**：上次发言没人接，本轮整体降一档
        """
        interject_line = self._config.interject_threshold
        backchannel_line = self._config.backchannel_threshold
        if value >= interject_line:
            action = "interject"
        elif (
            self._config.backchannel_enabled
            and value >= backchannel_line
            and relevance >= 0.35
        ):
            action = "backchannel"
        elif self._config.hold_enabled and value >= max(0.0, backchannel_line - 0.06):
            action = "hold"
        else:
            action = "silent"

        if state.conversation.ignored_streak >= 1:
            if action == "interject":
                action = "backchannel" if self._config.backchannel_enabled else "silent"
            elif action == "backchannel":
                action = "silent"

        if action == "backchannel" and now - state.last_backchannel_at < _BACKCHANNEL_COOLDOWN:
            action = "silent"
        return action

    def record_bot_reply(self, umo: str, text: str) -> None:
        """记录 Bot 在本群的发言（用于话题延续度与承诺状态）。"""
        if not text:
            return
        state = self._sessions.setdefault(umo, _SessionState())
        state.recent_bot_texts.append(text)
        state.conversation.on_bot_reply(
            at=self._clock(),
            text=text,
            commitment_rounds=self._config.commitment_rounds,
        )

    def conversation_snapshot(self, umo: str) -> dict[str, Any]:
        """该群的态势快照（面板 / 日志排查用）。"""
        state = self._sessions.get(umo)
        if state is None:
            return {}
        snapshot = state.conversation.snapshot()
        snapshot.update(
            {
                "umo": umo,
                "engine": self._config.engine,
                "last_reply_at": state.last_reply_at,
                "last_backchannel_at": state.last_backchannel_at,
            }
        )
        return snapshot

    # ------------------------------------------------------------------ #
    # 观测
    # ------------------------------------------------------------------ #

    def snapshot(self) -> dict[str, Any]:
        return {
            "enabled": bool(self._config.enabled),
            "attention_threshold": self._config.attention_threshold,
            "cooldown_seconds": self._config.cooldown_seconds,
            "max_per_hour": self._config.max_per_hour,
            "merge_window_seconds": self._config.merge_window_seconds,
            "response_wait_seconds": self._config.response_wait_seconds,
            "sessions": len(self._sessions),
            "stats": dict(self._stats),
            "last": dict(self._last),
        }

    def session_snapshot(self, umo: str) -> dict[str, Any]:
        """当前会话的冷却与配额余量。"""
        state = self._sessions.get(umo)
        if state is None:
            hourly = 0
            remaining = 0.0
        else:
            now = self._clock()
            hourly = self._hourly_count(state, now)
            remaining = max(0.0, self._config.cooldown_seconds - (now - state.last_reply_at))
        return {
            "umo": umo,
            "hourly": hourly,
            "hourly_limit": self._config.max_per_hour,
            "cooldown_remaining": round(remaining, 1),
        }

    # ------------------------------------------------------------------ #
    # 内部
    # ------------------------------------------------------------------ #

    async def _merge_window(
        self, view: EventView, now: float
    ) -> tuple[str, int, bool, bool, bool]:
        """认领并等待合并窗口，收集同会话的后续消息。

        对未点名的疑问句，窗口至少覆盖「等群友先接话」时长；若其他发送者先回应，
        调用方将保持静默。返回合并文本、条数、是否有其他发送者发言、
        是否有人按称呼点名 Bot、以及候选是否已被后续的显式 @ 取消。
        窗口的认领在任何 ``await`` 之前完成，因此每个会话只有一条消息成为 leader。
        """
        window = self._config.merge_window_seconds
        if has_question(view.text) and not addresses_bot(view.text, self._config.bot_aliases):
            window = max(window, self._config.response_wait_seconds)
        if window <= 0 or not view.text.strip():
            return "", 1, False, False, False

        pending = _PendingMerge(
            deadline=now + window,
            texts=[view.text.strip()],
            senders={view.sender_id} if view.sender_id else set(),
            bot_addressed=addresses_bot(view.text, self._config.bot_aliases),
        )
        self._pending[view.umo] = pending
        try:
            # 轮询次数按窗口长度封顶：既保证按时结束，也不依赖时钟一定单调递增。
            for _ in range(max(1, math.ceil(window / _MERGE_POLL_SECONDS))):
                if pending.cancelled:
                    break
                if (
                    len(pending.texts) >= self._config.merge_max_messages
                    and not has_question(view.text)
                ):
                    break
                remain = pending.deadline - self._clock()
                if remain <= 0:
                    break
                await asyncio.sleep(min(remain, _MERGE_POLL_SECONDS))
        finally:
            # 必须无条件摘除：任务被取消（插件卸载/超时）时不能留下悬挂窗口
            if self._pending.get(view.umo) is pending:
                self._pending.pop(view.umo, None)

        if len(pending.texts) <= 1:
            return (
                "",
                1,
                len(pending.senders) > 1,
                pending.bot_addressed,
                pending.cancelled,
            )
        joined = truncate("\n".join(pending.texts), self._config.merge_max_chars)
        return (
            joined,
            len(pending.texts),
            len(pending.senders) > 1,
            pending.bot_addressed,
            pending.cancelled,
        )

    def _offer(
        self,
        pending: _PendingMerge,
        text: str,
        sender_id: str = "",
        *,
        directed_to_bot: bool = False,
    ) -> None:
        """把后续消息并入合并窗口（超出条数上限即丢弃）。"""
        stripped = text.strip()
        if sender_id:
            pending.senders.add(sender_id)
        pending.bot_addressed = pending.bot_addressed or directed_to_bot
        if not stripped or len(pending.texts) >= self._config.merge_max_messages:
            return
        pending.texts.append(stripped)

    def _observe(self, state: _SessionState, view: EventView, now: float) -> bool:
        """记录本条消息、推进会话态势，并判断是否属于「连续刷屏」。"""
        text = str(view.text or "")
        state.prev_len = state.last_msg_len
        state.prev_gap = now - state.last_msg_at if state.last_msg_at else 0.0
        state.last_msg_len = len(text)
        state.last_msg_at = now
        state.recent_messages.append(
            _RecentMessage(at=now, sender_id=view.sender_id)
        )
        same_sender = [
            message.at
            for message in state.recent_messages
            if message.sender_id
            and message.sender_id == view.sender_id
            and now - message.at <= _BURST_WINDOW_SECONDS
        ]
        state.conversation.observe(
            at=now,
            sender_id=str(view.sender_id or ""),
            text=text,
            tokens=meaningful_tokens(text),
            commitment_rounds=self._config.commitment_rounds,
        )
        return len(same_sender) >= _BURST_COUNT

    def _has_recent_peer_turn(
        self, state: _SessionState, view: EventView, now: float
    ) -> bool:
        window = self._config.response_wait_seconds
        return any(
            message.sender_id
            and message.sender_id != view.sender_id
            and 0 <= now - message.at <= window
            for message in state.recent_messages
        )

    def _hourly_count(self, state: _SessionState, now: float) -> int:
        while state.reply_times and now - state.reply_times[0] > _HOUR:
            state.reply_times.popleft()
        return len(state.reply_times)

    def _mark_replied(self, state: _SessionState, now: float) -> None:
        state.last_reply_at = now
        state.reply_times.append(now)

    def _silent(
        self,
        reason: str,
        *,
        umo: str = "",
        now: float = 0.0,
        attention: float = 0.0,
    ) -> GroupDecision:
        self._stats["silent"] += 1
        self._last = {
            "action": "silent",
            "umo": umo,
            "attention": round(attention, 3),
            "reason": reason,
            "at": now,
        }
        return GroupDecision(action="silent", reason=reason, attention=attention)
