"""群聊语义配置。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from ..spec.capabilities import as_bool, as_float, as_int, as_str, as_str_tuple, get_path
from .attention import (
    DEFAULT_ALIAS_BONUS,
    DEFAULT_BASE_SCORE,
    DEFAULT_LENGTH_BONUS,
    DEFAULT_QUESTION_BONUS,
    DEFAULT_TOPIC_WEIGHT,
    AttentionWeights,
)

DEFAULT_ATTENTION_THRESHOLD = 0.35
DEFAULT_COOLDOWN_SECONDS = 90
DEFAULT_MAX_PER_HOUR = 6
DEFAULT_MERGE_WINDOW_SECONDS = 1.2
DEFAULT_RESPONSE_WAIT_SECONDS = 1.2
DEFAULT_MERGE_MAX_MESSAGES = 4
DEFAULT_MERGE_MAX_CHARS = 800

ENGINE_LEGACY = "legacy"
ENGINE_LIGHT = "light"
ENGINE_FULL = "full"
VALID_ENGINES = (ENGINE_LEGACY, ENGINE_LIGHT, ENGINE_FULL)
DEFAULT_ENGINE = ENGINE_LEGACY
"""默认沿用旧引擎：升级不改变既有行为，新引擎由开发者显式切换后对比测试。"""

DEFAULT_ACTIVITY = 0.7
DEFAULT_INTERJECT_THRESHOLD = 0.50
DEFAULT_BACKCHANNEL_THRESHOLD = 0.36
DEFAULT_BACKCHANNEL_STYLE = "warm"
DEFAULT_HOLD_SECONDS = 4.0
DEFAULT_COMMITMENT_ROUNDS = 3


@dataclass
class GroupConfig:
    """群聊「读空气」参数。"""

    enabled: bool = False
    attention_threshold: float = DEFAULT_ATTENTION_THRESHOLD
    """插话所需的注意力得分下限（0~1）。越高越「沉默」。"""

    attention_weights: AttentionWeights = field(default_factory=AttentionWeights)
    """正向加分权重；与阈值共同决定积极性（调高更主动，调低更克制）。"""

    cooldown_seconds: int = DEFAULT_COOLDOWN_SECONDS
    """两次主动插话之间的最短间隔（秒）。"""

    max_per_hour: int = DEFAULT_MAX_PER_HOUR
    """同一会话每小时最多主动插话次数。"""

    merge_window_seconds: float = DEFAULT_MERGE_WINDOW_SECONDS
    """并发合并窗口（秒）：窗口内到达的同一会话消息合并为一次请求；0 表示关闭。"""

    response_wait_seconds: float = DEFAULT_RESPONSE_WAIT_SECONDS
    """群友互相提问时等待其他人先接话的窗口（秒）；期间有其他发言则不抢答。"""

    merge_max_messages: int = DEFAULT_MERGE_MAX_MESSAGES
    merge_max_chars: int = DEFAULT_MERGE_MAX_CHARS

    whitelist: tuple[str, ...] = ()
    """只在这些群生效（空表示不限）；填群号或完整会话 UMO。"""

    blacklist: tuple[str, ...] = ()
    """这些群不主动插话（优先级高于白名单）。"""

    bot_aliases: tuple[str, ...] = ()
    """Bot 的称呼词；出现即视为点名（仅在未被 @ 时作为加分信号）。"""

    engine: str = DEFAULT_ENGINE
    """决策引擎：``legacy``（旧问句检测）/ ``light``（方案 A）/ ``full``（方案 B）。"""

    activity: float = DEFAULT_ACTIVITY
    """群活跃度（0.3 潜水 ~ 1.0 活跃），参与机会分的 A 维度。"""

    interject_threshold: float = DEFAULT_INTERJECT_THRESHOLD
    """新引擎的插话线；``attention_threshold`` 仅 legacy 引擎使用。"""

    backchannel_enabled: bool = False
    backchannel_threshold: float = DEFAULT_BACKCHANNEL_THRESHOLD
    backchannel_style: str = DEFAULT_BACKCHANNEL_STYLE

    hold_enabled: bool = False
    hold_seconds: float = DEFAULT_HOLD_SECONDS
    """犹豫窗口：本次静默，窗口内的下一条消息获得小幅加分。"""

    commitment_rounds: int = DEFAULT_COMMITMENT_ROUNDS
    """我发言后多少轮内有人接算 engaged。"""

    typing_delay_enabled: bool = True

    def allows(self, *, umo: str, group_id: str) -> bool:
        """名单判定：只约束「主动插话」，不影响被直接提及时的回复。"""
        candidates = {umo, group_id, umo.rsplit(":", 1)[-1]}
        candidates.discard("")
        if self.blacklist and candidates & set(self.blacklist):
            return False
        if self.whitelist:
            return bool(candidates & set(self.whitelist))
        return True

    @classmethod
    def from_mapping(cls, config: Mapping[str, Any]) -> "GroupConfig":
        engine = as_str(get_path(config, "group.engine", DEFAULT_ENGINE)).strip().lower()
        if engine not in VALID_ENGINES:
            engine = DEFAULT_ENGINE
        attention_threshold = as_float(
            get_path(config, "group.attention_threshold", DEFAULT_ATTENTION_THRESHOLD),
            DEFAULT_ATTENTION_THRESHOLD,
            low=0.05,
            high=1.0,
        )
        # 兼容：只配了旧阈值时，新阈值沿用它，避免升级后行为突变。
        raw_interject = get_path(config, "group.interject_threshold", None)
        interject_threshold = (
            attention_threshold
            if raw_interject in (None, "")
            else as_float(raw_interject, DEFAULT_INTERJECT_THRESHOLD, low=0.05, high=1.0)
        )
        style = as_str(
            get_path(config, "group.backchannel_style", DEFAULT_BACKCHANNEL_STYLE)
        ).strip().lower()
        if style not in ("cool", "warm", "lively"):
            style = DEFAULT_BACKCHANNEL_STYLE
        return cls(
            enabled=as_bool(get_path(config, "group.enabled", False), False),
            attention_threshold=attention_threshold,
            attention_weights=AttentionWeights(
                base=as_float(
                    get_path(config, "group.base_score", DEFAULT_BASE_SCORE),
                    DEFAULT_BASE_SCORE,
                    low=0.0,
                    high=1.0,
                ),
                question=as_float(
                    get_path(config, "group.question_bonus", DEFAULT_QUESTION_BONUS),
                    DEFAULT_QUESTION_BONUS,
                    low=0.0,
                    high=1.0,
                ),
                alias=as_float(
                    get_path(config, "group.alias_bonus", DEFAULT_ALIAS_BONUS),
                    DEFAULT_ALIAS_BONUS,
                    low=0.0,
                    high=1.0,
                ),
                topic=as_float(
                    get_path(config, "group.topic_weight", DEFAULT_TOPIC_WEIGHT),
                    DEFAULT_TOPIC_WEIGHT,
                    low=0.0,
                    high=1.0,
                ),
                length=as_float(
                    get_path(config, "group.length_bonus", DEFAULT_LENGTH_BONUS),
                    DEFAULT_LENGTH_BONUS,
                    low=0.0,
                    high=1.0,
                ),
            ),
            cooldown_seconds=as_int(
                get_path(config, "group.cooldown_seconds", DEFAULT_COOLDOWN_SECONDS),
                DEFAULT_COOLDOWN_SECONDS,
                low=0,
                high=7200,
            ),
            max_per_hour=as_int(
                get_path(config, "group.max_per_hour", DEFAULT_MAX_PER_HOUR),
                DEFAULT_MAX_PER_HOUR,
                low=1,
                high=120,
            ),
            merge_window_seconds=as_float(
                get_path(config, "group.merge_window_seconds", DEFAULT_MERGE_WINDOW_SECONDS),
                DEFAULT_MERGE_WINDOW_SECONDS,
                low=0.0,
                high=10.0,
            ),
            response_wait_seconds=as_float(
                get_path(config, "group.response_wait_seconds", DEFAULT_RESPONSE_WAIT_SECONDS),
                DEFAULT_RESPONSE_WAIT_SECONDS,
                low=0.0,
                high=10.0,
            ),
            merge_max_messages=as_int(
                get_path(config, "group.merge_max_messages", DEFAULT_MERGE_MAX_MESSAGES),
                DEFAULT_MERGE_MAX_MESSAGES,
                low=1,
                high=20,
            ),
            merge_max_chars=as_int(
                get_path(config, "group.merge_max_chars", DEFAULT_MERGE_MAX_CHARS),
                DEFAULT_MERGE_MAX_CHARS,
                low=100,
                high=8000,
            ),
            whitelist=as_str_tuple(get_path(config, "group.whitelist", [])),
            blacklist=as_str_tuple(get_path(config, "group.blacklist", [])),
            bot_aliases=as_str_tuple(get_path(config, "group.bot_aliases", [])),
            engine=engine,
            activity=as_float(
                get_path(config, "group.activity", DEFAULT_ACTIVITY),
                DEFAULT_ACTIVITY,
                low=0.1,
                high=1.0,
            ),
            interject_threshold=interject_threshold,
            backchannel_enabled=as_bool(
                get_path(config, "group.backchannel_enabled", False), False
            ),
            backchannel_threshold=as_float(
                get_path(config, "group.backchannel_threshold", DEFAULT_BACKCHANNEL_THRESHOLD),
                DEFAULT_BACKCHANNEL_THRESHOLD,
                low=0.0,
                high=1.0,
            ),
            backchannel_style=style,
            hold_enabled=as_bool(get_path(config, "group.hold_enabled", False), False),
            hold_seconds=as_float(
                get_path(config, "group.hold_seconds", DEFAULT_HOLD_SECONDS),
                DEFAULT_HOLD_SECONDS,
                low=0.5,
                high=30.0,
            ),
            commitment_rounds=as_int(
                get_path(config, "group.commitment_rounds", DEFAULT_COMMITMENT_ROUNDS),
                DEFAULT_COMMITMENT_ROUNDS,
                low=1,
                high=20,
            ),
            typing_delay_enabled=as_bool(
                get_path(config, "group.typing_delay_enabled", True), True
            ),
        )
