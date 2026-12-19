"""自我学习（反思）配置。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from ..spec.capabilities import as_bool, as_int, as_str, get_path
from ..support import PromptOverrides

MODE_ROUNDS = "rounds"
MODE_INTERVAL = "interval"
MODE_BOTH = "both"
VALID_MODES = (MODE_ROUNDS, MODE_INTERVAL, MODE_BOTH)

STAGE_REDTEAM = "redteam"
STAGE_DIALECTIC = "dialectic"
STAGE_SUMMARY = "summary"
VALID_STAGES = (STAGE_REDTEAM, STAGE_DIALECTIC, STAGE_SUMMARY)
DEFAULT_STAGES = f"{STAGE_REDTEAM},{STAGE_DIALECTIC},{STAGE_SUMMARY}"


def parse_stages(raw: object) -> tuple[str, ...]:
    """解析反思阶段列表；非法阶段名丢弃，全部非法时回退单步（空元组）。"""
    if isinstance(raw, (list, tuple)):
        items = [str(item).strip().lower() for item in raw]
    else:
        items = [part.strip().lower() for part in str(raw or "").replace("，", ",").split(",")]
    stages = tuple(item for item in items if item in VALID_STAGES)
    # 保序去重
    seen: set[str] = set()
    ordered: list[str] = []
    for stage in stages:
        if stage not in seen:
            seen.add(stage)
            ordered.append(stage)
    return tuple(ordered)


@dataclass
class ReflectionConfig:
    """反思参数。

    默认值刻意偏「容易触发」：``mode=both`` 让时间间隔成为兜底，``trigger_rounds=12``
    让缓冲按会话分片时也够得着（默认 ``basic.default_scope=session``，单会话峰值通常十几条）。
    早期默认 ``rounds`` + 30 的组合会让单作用域阈值实际等于 30，反思长期不触发。
    """

    enabled: bool = True
    mode: str = MODE_BOTH
    trigger_rounds: int = 12
    interval_minutes: int = 720
    provider_id: str = ""
    min_messages: int = 8
    approval_required: bool = False
    max_facts_per_run: int = 5
    cooldown_minutes: int = 60
    timeout_seconds: float = 90.0
    stages: tuple[str, ...] = (STAGE_REDTEAM, STAGE_DIALECTIC, STAGE_SUMMARY)
    """反思阶段管线（迁移方案 §4）：redteam（红队找漏洞）→ dialectic（辩证修订）
    → summary（陈词定稿）。任一段失败降级用上一段产出继续，绝不整体失败。
    置为空元组或只留 summary 即回到旧的单步反思。"""
    one_sided_guard: bool = True
    """单边素材守卫：转写里只有 Bot 发言（无任何用户发言）→ 整轮跳过；
    群聊素材只有用户发言 → 只允许事实提炼、禁止产出叙事（对话对象不可判定），
    私聊不受叙事限制。防止反思在单边缓冲上虚构对方的言行与对话关系
    （实测：记忆 #1352/#1189 即此成因）。"""
    prompts: PromptOverrides = field(default_factory=PromptOverrides)
    """用户自定义提示词（留空即用内置默认）。"""

    @property
    def max_facts(self) -> int:
        return max(1, min(20, self.max_facts_per_run))

    @property
    def multi_stage(self) -> bool:
        """是否启用多阶段管线（阶段数 > 1 时才编排，否则走单步老路径）。"""
        return len(self.stages) > 1

    @classmethod
    def from_mapping(cls, config: Mapping[str, Any]) -> "ReflectionConfig":
        mode = as_str(get_path(config, "reflection.mode", MODE_BOTH))
        if mode not in VALID_MODES:
            mode = MODE_BOTH
        base_timeout = as_int(
            get_path(config, "runtime.llm_timeout_seconds", 45), 45, low=5, high=300
        )
        result = cls(
            enabled=as_bool(get_path(config, "reflection.enabled", True), True),
            mode=mode,
            trigger_rounds=as_int(
                get_path(config, "reflection.trigger_rounds", 12), 12, low=2, high=1000
            ),
            interval_minutes=as_int(
                get_path(config, "reflection.interval_minutes", 720), 720, low=1, high=10080
            ),
            provider_id=as_str(get_path(config, "reflection.provider_id", "")),
            min_messages=as_int(get_path(config, "reflection.min_messages", 8), 8, low=2, high=200),
            approval_required=as_bool(
                get_path(config, "reflection.approval_required", False), False
            ),
            max_facts_per_run=as_int(
                get_path(config, "reflection.max_facts_per_run", 5), 5, low=1, high=20
            ),
            cooldown_minutes=as_int(
                get_path(config, "reflection.cooldown_minutes", 60), 60, low=1, high=10080
            ),
            # 反思输出较长，给 2 倍超时并封顶，避免单个任务长期占用预算。
            timeout_seconds=float(min(180, max(20, base_timeout * 2))),
            stages=parse_stages(get_path(config, "reflection.stages", DEFAULT_STAGES)),
            one_sided_guard=as_bool(get_path(config, "reflection.one_sided_guard", True), True),
        )
        result.prompts = PromptOverrides(config)
        return result
