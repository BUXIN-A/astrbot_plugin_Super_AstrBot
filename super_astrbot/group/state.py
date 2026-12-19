"""群会话态势图：把「谁在说、在说什么、冷不冷场、我上一句有没有人接」压成一份滚动状态。

为什么需要：原有打分只看单条消息与 Bot 自己的旧发言，不知道群里正在聊什么，
也不知道自己上一句有没有人接——于是「聊它懂的话题它不开口」「被无视了还硬插」。
本模块只做状态，不做判断；判断在 ``opportunity.py``。
"""

from __future__ import annotations

from collections import Counter, deque
from dataclasses import dataclass, field
from typing import Any, Deque, Sequence

from ..support import jaccard, tokenize

WINDOW_SECONDS = 180.0
"""冷场判定窗口（秒）。"""

THREAD_HALF_LIFE = 90.0
"""话题词频的时间衰减半衰期（秒）：一条消息的「话题权重」90 秒后减半。"""

DYAD_WINDOW = 6
"""判断「两人正聊」时回看的消息条数。"""

DYAD_MIN_TURNS = 4
"""两人交替达到多少条才判定为 dyad。"""

TOPIC_SHIFT_JACCARD = 0.15
"""新旧词袋重合度低于此值即视为话题切换。"""

TOPIC_CARRY = 0.3
"""话题切换后旧词袋保留的比例：不清空，保留一点上下文惯性。"""

_MIN_TOKEN_CHARS = 2
"""短于两个字符的词元不参与话题（「的」「啊」这类噪声）。"""

_ENGAGE_OVERLAP = 0.2
"""「有人接我的话」判定：后续消息与我上次发言的词重合度达到此值。

为什么不用「有没有人发言」判定：群里永远有人在说话，那等于永远 engaged。
真正的信号是「有人在接这个话头」，词重合是最便宜的近似。
"""


def meaningful_tokens(text: str) -> list[str]:
    """切词并去掉过短与纯符号的词元。"""
    tokens: list[str] = []
    for token in tokenize(text or ""):
        stripped = token.strip()
        if len(stripped) < _MIN_TOKEN_CHARS:
            continue
        if not any(ch.isalnum() for ch in stripped):
            continue
        tokens.append(stripped)
    return tokens


@dataclass
class ConversationState:
    """单个群会话的滚动状态（仅内存，重启后重置）。"""

    thread_tokens: dict[str, float] = field(default_factory=dict)
    thread_at: float = 0.0
    topic_shift_at: float = 0.0
    speakers: Deque[tuple[float, str]] = field(default_factory=lambda: deque(maxlen=10))
    last_msg_at: float = 0.0
    my_last_at: float = 0.0
    my_last_text: str = ""
    my_last_turn: int = 0
    my_sender_id: str = ""
    engaged_until_turn: int = 0
    engaged_hit: bool = False
    ignored_streak: int = 0
    hold_until: float = 0.0
    turn: int = 0

    # ------------------------------------------------------------------ #
    # 观测
    # ------------------------------------------------------------------ #

    def observe(
        self,
        *,
        at: float,
        sender_id: str,
        text: str,
        tokens: Sequence[str],
        commitment_rounds: int = 3,
    ) -> None:
        """记录一条群消息并推进状态。"""
        self.turn += 1
        self._track_commitment(tokens, commitment_rounds)
        self._update_thread(at=at, tokens=tokens)
        if sender_id:
            self.speakers.append((at, sender_id))
        self.last_msg_at = at

    def on_bot_reply(self, *, at: float, text: str, commitment_rounds: int = 3) -> None:
        """记录 Bot 的一次发言：开始一段「承诺窗口」。"""
        self.my_last_at = at
        self.my_last_text = str(text or "")
        self.my_last_turn = self.turn
        self.engaged_hit = False
        self.engaged_until_turn = self.turn + max(1, int(commitment_rounds))

    # ------------------------------------------------------------------ #
    # 查询
    # ------------------------------------------------------------------ #

    def decayed_tokens(self, *, now: float) -> dict[str, float]:
        """按半衰期衰减后的词袋副本（不修改自身）。"""
        if not self.thread_tokens:
            return {}
        elapsed = max(0.0, float(now) - float(self.thread_at or now))
        factor = 0.5 ** (elapsed / THREAD_HALF_LIFE)
        return {token: weight * factor for token, weight in self.thread_tokens.items()}

    def is_dyad(self) -> bool:
        """最近几条是否只有两人在交替发言。"""
        recent = [sender for _, sender in list(self.speakers)[-DYAD_WINDOW:] if sender]
        if len(recent) < DYAD_MIN_TURNS:
            return False
        if len(set(recent)) != 2:
            return False
        alternations = sum(1 for prev, cur in zip(recent, recent[1:]) if prev != cur)
        return alternations >= DYAD_MIN_TURNS - 1

    def lull_seconds(self, *, now: float) -> float:
        """距最后一条消息的秒数（无消息时返回 ``inf``）。"""
        if not self.last_msg_at:
            return float("inf")
        return max(0.0, float(now) - float(self.last_msg_at))

    def dominant_speaker(self) -> tuple[str, int]:
        """最近窗口里发言最多的人及其条数。"""
        recent = [sender for _, sender in list(self.speakers)[-DYAD_WINDOW:] if sender]
        if not recent:
            return "", 0
        sender, count = Counter(recent).most_common(1)[0]
        return sender, int(count)

    def snapshot(self) -> dict[str, Any]:
        """面板 / 日志用的态势快照。"""
        top = sorted(self.thread_tokens.items(), key=lambda kv: kv[1], reverse=True)[:5]
        dominant, count = self.dominant_speaker()
        return {
            "topic_top5": [token for token, _ in top],
            "dyad": self.is_dyad(),
            "dominant": dominant,
            "dominant_count": count,
            "ignored_streak": self.ignored_streak,
            "engaged": self.engaged_until_turn > self.turn,
            "turn": self.turn,
        }

    # ------------------------------------------------------------------ #
    # 内部
    # ------------------------------------------------------------------ #

    def _update_thread(self, *, at: float, tokens: Sequence[str]) -> None:
        old = self.decayed_tokens(now=at)
        if old and tokens:
            if jaccard(list(tokens), list(old.keys())) < TOPIC_SHIFT_JACCARD:
                self.topic_shift_at = at
                old = {token: weight * TOPIC_CARRY for token, weight in old.items()}
        for token in tokens:
            old[token] = old.get(token, 0.0) + 1.0
        self.thread_tokens = old
        self.thread_at = at

    def _track_commitment(self, tokens: Sequence[str], commitment_rounds: int) -> None:
        """我发言后：有人接着话头 → engaged；整个窗口无人接 → ignored_streak + 1。"""
        if not self.my_last_turn or self.engaged_hit:
            return
        rounds = max(1, int(commitment_rounds))
        gap = self.turn - self.my_last_turn
        overlap = (
            jaccard(list(tokens), tokenize(self.my_last_text))
            if tokens and self.my_last_text
            else 0.0
        )
        if overlap >= _ENGAGE_OVERLAP:
            self.engaged_hit = True
            self.ignored_streak = 0
            self.engaged_until_turn = self.turn + rounds
        elif gap >= rounds:
            self.engaged_hit = True
            self.ignored_streak += 1
