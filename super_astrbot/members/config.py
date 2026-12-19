"""群友识别配置。

默认值取向：默认开启（P0 融合能力），但只有「已建档 / 已蒸馏」的群友才会注入
策略文本——没有任何档案时行为与未安装本域完全一致，属于零影响增强。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..spec.capabilities import as_bool, as_float, as_int, get_path


def _as_id_tuple(value: Any) -> tuple[str, ...]:
    """把逗号分隔的 ID 串转成元组（兼容中英文逗号）。"""
    if isinstance(value, (list, tuple, set)):
        items = [str(item).strip() for item in value]
    else:
        items = [part.strip() for part in str(value or "").replace("，", ",").split(",")]
    return tuple(item for item in items if item)


@dataclass
class MembersConfig:
    """群友识别与差异化策略参数。"""

    enabled: bool = True
    """能力总开关；关闭时本域完全旁路（不建档案、不注入）。"""

    inject_strategy: bool = True
    """是否把群友策略注入提示词；默认开启，仅在存在档案时生效。"""

    max_members: int = 200
    """档案聚合时最多处理多少条身份观测，防止超大群拖慢面板。"""

    max_injected_chars: int = 320
    """策略注入文本的字符上限，避免挤占上下文。"""

    distill_top_memories: int = 5
    """在线蒸馏时取样多少条该群友的高权重记忆作为摘要素材。"""

    distill_auto: bool = True
    """定时为达标群友批量在线蒸馏档案（进程内，零外部依赖）。"""

    distill_interval_minutes: int = 360
    """自动蒸馏的运行间隔（分钟）。"""

    distill_min_interactions: int = 10
    """群友参与自动蒸馏的最低互动次数（身份观测 events 计数）。"""

    profile_ttl_days: float = 60.0
    """档案的「新鲜度」窗口（天）：超过该时长未互动的档案标记为久未联系。"""

    # ------------------------------------------------------------------ #
    # A 目标：群友原话语料 + 语感档案
    # ------------------------------------------------------------------ #
    capture_utterances: bool = True
    """是否采集群友原话作为语感素材（与记忆缓冲分开，默认开）。"""

    utterance_min_chars: int = 1
    """原话最短字符数；短促回应（「嗯」「草」）也是语感素材，默认不拦。"""

    utterance_max_per_sender: int = 500
    """每群每人的原话容量上限，超出后按时间淘汰最旧条目。"""

    utterance_retention_days: float = 90.0
    """原话保留天数；过期条目在维护时清理。"""

    utterance_optout_ids: tuple[str, ...] = ()
    """明确 opt-out 的发送者 ID：不采集原话、不进入语感档案。"""

    style_inject_enabled: bool = True
    """是否注入「本群语感」块；默认开，无样本时零影响。"""

    style_min_samples: int = 3
    """生成语感档案所需的最少原话条数；不足不注入，避免以偏概全。"""

    style_max_examples: int = 8
    """注入的代表性原话条数。"""

    style_max_chars: int = 900
    """语感块字符上限，避免挤占记忆与人格上下文。"""

    style_profile_ttl_minutes: int = 60
    """语感档案缓存时长（分钟）；过期后按新语料重建。"""

    style_group_only: bool = True
    """只在群聊注入语感；私聊沿用原人格。"""

    style_identity_quiet: bool = True
    """不主动谈自己的身份/模型/实现；只把注意力放在对话内容上。"""

    @classmethod
    def from_mapping(cls, config: Mapping[str, Any]) -> "MembersConfig":
        return cls(
            enabled=as_bool(get_path(config, "members.enabled", True), True),
            inject_strategy=as_bool(get_path(config, "members.inject_strategy", True), True),
            max_members=as_int(
                get_path(config, "members.max_members", 200), 200, low=10, high=5000
            ),
            max_injected_chars=as_int(
                get_path(config, "members.max_injected_chars", 320), 320, low=80, high=1200
            ),
            distill_top_memories=as_int(
                get_path(config, "members.distill_top_memories", 5), 5, low=1, high=20
            ),
            distill_auto=as_bool(get_path(config, "members.distill_auto", True), True),
            distill_interval_minutes=as_int(
                get_path(config, "members.distill_interval_minutes", 360),
                360,
                low=30,
                high=10080,
            ),
            distill_min_interactions=as_int(
                get_path(config, "members.distill_min_interactions", 10), 10, low=1, high=1000
            ),
            profile_ttl_days=as_float(
                get_path(config, "members.profile_ttl_days", 60.0),
                60.0,
                low=1.0,
                high=3650.0,
            ),
            capture_utterances=as_bool(
                get_path(config, "members.capture_utterances", True), True
            ),
            utterance_min_chars=as_int(
                get_path(config, "members.utterance_min_chars", 1), 1, low=1, high=50
            ),
            utterance_max_per_sender=as_int(
                get_path(config, "members.utterance_max_per_sender", 500),
                500,
                low=50,
                high=5000,
            ),
            utterance_retention_days=as_float(
                get_path(config, "members.utterance_retention_days", 90.0),
                90.0,
                low=1.0,
                high=3650.0,
            ),
            utterance_optout_ids=_as_id_tuple(
                get_path(config, "members.utterance_optout_ids", "")
            ),
            style_inject_enabled=as_bool(
                get_path(config, "members.style_inject_enabled", True), True
            ),
            style_min_samples=as_int(
                get_path(config, "members.style_min_samples", 3), 3, low=1, high=50
            ),
            style_max_examples=as_int(
                get_path(config, "members.style_max_examples", 8), 8, low=1, high=20
            ),
            style_max_chars=as_int(
                get_path(config, "members.style_max_chars", 900), 900, low=200, high=3000
            ),
            style_profile_ttl_minutes=as_int(
                get_path(config, "members.style_profile_ttl_minutes", 60),
                60,
                low=1,
                high=1440,
            ),
            style_group_only=as_bool(
                get_path(config, "members.style_group_only", True), True
            ),
            style_identity_quiet=as_bool(
                get_path(config, "members.style_identity_quiet", True), True
            ),
        )
