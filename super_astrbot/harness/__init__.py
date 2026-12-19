"""Harness 层的装配入口。

对外只暴露 ``Harness`` 容器与 ``create_harness`` 工厂；业务层通过容器拿到
``host`` / ``llm`` / ``embedding`` / ``injector`` 四个协议实现。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from . import astrbot_compat as compat
from .astrbot_capture import (
    PASSIVE_CAPTURE_AVAILABLE,
    PassiveCaptureFilter,
    capture_sink_ready,
    release_capture_sink,
    set_capture_sink,
)
from .astrbot_event import to_event_view
from .astrbot_group import (
    GROUP_FILTER_AVAILABLE,
    GroupMessageFilter,
    apply_group_decision,
    apply_reply_decision,
    release_group_gate,
    set_group_gate,
    to_group_signals,
)
from .astrbot_host import AstrBotHost
from .astrbot_llm import (
    EMPATHY_BLOCK_END,
    EMPATHY_BLOCK_START,
    FORGE_BLOCK_END,
    FORGE_BLOCK_START,
    GROUP_STYLE_BLOCK_END,
    GROUP_STYLE_BLOCK_START,
    GROUP_VOICE_BLOCK_END,
    GROUP_VOICE_BLOCK_START,
    MEMBERS_BLOCK_END,
    MEMBERS_BLOCK_START,
    MEMORY_BLOCK_END,
    MEMORY_BLOCK_START,
    PERSONA_BLOCK_END,
    PERSONA_BLOCK_START,
    SPEAKER_BLOCK_END,
    SPEAKER_BLOCK_START,
    TIME_ANCHOR_BLOCK_END,
    TIME_ANCHOR_BLOCK_START,
    WORLDBOOK_BLOCK_END,
    WORLDBOOK_BLOCK_START,
    AstrBotEmbeddingGateway,
    AstrBotInjector,
    AstrBotLlmGateway,
)
from .astrbot_rerank import AstrBotRerankGateway
from .astrbot_split import apply_split
from .protocols import (
    BudgetGuard,
    ChatMessage,
    EmbeddingGateway,
    EventView,
    GroupDecision,
    GroupSignals,
    Host,
    Injector,
    InjectResult,
    LlmGateway,
    LlmResult,
    LoggerLike,
    MemoryToolBackend,
    ProviderInfo,
    RerankGateway,
    RerankHit,
    TokenUsage,
)
from .schema_options import clear_options, inject_string_options
from .tools import (
    MEMORY_SEARCH_TOOL,
    MEMORY_TOOL_NAMES,
    MEMORY_WRITE_TOOL,
    create_memory_tools,
    register_memory_tools,
    register_tools,
    unregister_tools,
)

__all__ = [
    "Harness",
    "create_harness",
    "AstrBotHost",
    "AstrBotLlmGateway",
    "AstrBotEmbeddingGateway",
    "AstrBotRerankGateway",
    "AstrBotInjector",
    "MEMORY_BLOCK_START",
    "MEMORY_BLOCK_END",
    "PERSONA_BLOCK_START",
    "PERSONA_BLOCK_END",
    "MEMORY_SEARCH_TOOL",
    "MEMORY_WRITE_TOOL",
    "MEMORY_TOOL_NAMES",
    "create_memory_tools",
    "register_memory_tools",
    "register_tools",
    "unregister_tools",
    "to_event_view",
    "GROUP_FILTER_AVAILABLE",
    "GroupMessageFilter",
    "set_group_gate",
    "release_group_gate",
    "PASSIVE_CAPTURE_AVAILABLE",
    "PassiveCaptureFilter",
    "set_capture_sink",
    "release_capture_sink",
    "capture_sink_ready",
    "to_group_signals",
    "apply_group_decision",
    "apply_split",
    "apply_reply_decision",
    "compat",
    "inject_string_options",
    "clear_options",
    "Host",
    "LlmGateway",
    "EmbeddingGateway",
    "RerankGateway",
    "RerankHit",
    "Injector",
    "BudgetGuard",
    "MemoryToolBackend",
    "LoggerLike",
    "EventView",
    "GroupSignals",
    "GroupDecision",
    "ChatMessage",
    "LlmResult",
    "TokenUsage",
    "ProviderInfo",
    "InjectResult",
]


@dataclass
class Harness:
    """宿主适配容器。"""

    host: AstrBotHost
    llm: AstrBotLlmGateway
    embedding: AstrBotEmbeddingGateway
    rerank: AstrBotRerankGateway
    injector: AstrBotInjector
    persona_injector: AstrBotInjector
    """拟人化学习专用注入器：使用独立边界标记，与记忆注入互不覆盖。"""

    worldbook_injector: AstrBotInjector
    """世界书（事实卡）专用注入器。"""

    empathy_injector: AstrBotInjector
    """共情管线（语气指引）专用注入器。"""

    members_injector: AstrBotInjector
    """群友档案（差异化策略）专用注入器。"""

    forge_injector: AstrBotInjector
    """PersonaForge 三层人格专用注入器：与「学习参考」分开，两者都要注入。"""

    speaker_injector: AstrBotInjector
    """说话人档案（跨群认人）专用注入器：固定写 system_prompt，独立标记。"""

    group_style_injector: AstrBotInjector
    """群聊表达约束 + 时段语气专用注入器：只在群聊注入，独立标记。"""

    group_voice_injector: AstrBotInjector
    """本群语感专用注入器：群友原话统计出的句长/标点/语气词/样例。"""

    time_anchor_injector: AstrBotInjector
    """时间感专用注入器：对话断档时注入「距上次对话多久」，防止旧事当新事。"""

    def describe(self) -> str:
        """一行描述，用于启动日志。"""
        parts = [compat.describe()]
        parts.append(
            f"向量能力：{'可用' if self.embedding.available else '不可用（已降级为关键词检索）'}"
        )
        try:
            parts.append(f"可用对话模型数：{len(self.llm.list_providers())}")
        except Exception:
            parts.append("可用对话模型数：未知")
        return "；".join(parts)


def create_harness(
    star: Any,
    context: Any,
    config: Mapping[str, Any] | None = None,
    *,
    budget: Any | None = None,
    llm_timeout: float = 45.0,
    embedding_provider_id: str = "",
    rerank_provider_id: str = "",
    llm_observer: Any | None = None,
) -> Harness:
    """构建 Harness 容器。"""
    host = AstrBotHost(star, context, config)
    llm = AstrBotLlmGateway(
        context, host, timeout=llm_timeout, budget=budget, observer=llm_observer
    )
    embedding = AstrBotEmbeddingGateway(context, host, provider_id=embedding_provider_id)
    rerank = AstrBotRerankGateway(context, host, provider_id=rerank_provider_id)
    injector = AstrBotInjector(host)
    persona_injector = AstrBotInjector(
        host,
        block_start=PERSONA_BLOCK_START,
        block_end=PERSONA_BLOCK_END,
        label="拟人化学习",
    )
    # 融合域各自独立标记：``inject`` 会先清掉自己的旧块，共用标记会互相擦除
    worldbook_injector = AstrBotInjector(
        host,
        block_start=WORLDBOOK_BLOCK_START,
        block_end=WORLDBOOK_BLOCK_END,
        label="世界书",
    )
    empathy_injector = AstrBotInjector(
        host,
        block_start=EMPATHY_BLOCK_START,
        block_end=EMPATHY_BLOCK_END,
        label="共情管线",
    )
    members_injector = AstrBotInjector(
        host,
        block_start=MEMBERS_BLOCK_START,
        block_end=MEMBERS_BLOCK_END,
        label="群友档案",
    )
    forge_injector = AstrBotInjector(
        host,
        block_start=FORGE_BLOCK_START,
        block_end=FORGE_BLOCK_END,
        label="人格内核",
    )
    speaker_injector = AstrBotInjector(
        host,
        block_start=SPEAKER_BLOCK_START,
        block_end=SPEAKER_BLOCK_END,
        label="说话人档案",
    )
    group_style_injector = AstrBotInjector(
        host,
        block_start=GROUP_STYLE_BLOCK_START,
        block_end=GROUP_STYLE_BLOCK_END,
        label="群聊表达",
    )
    group_voice_injector = AstrBotInjector(
        host,
        block_start=GROUP_VOICE_BLOCK_START,
        block_end=GROUP_VOICE_BLOCK_END,
        label="本群语感",
    )
    time_anchor_injector = AstrBotInjector(
        host,
        block_start=TIME_ANCHOR_BLOCK_START,
        block_end=TIME_ANCHOR_BLOCK_END,
        label="时间感",
    )
    return Harness(
        host=host,
        llm=llm,
        embedding=embedding,
        rerank=rerank,
        injector=injector,
        persona_injector=persona_injector,
        worldbook_injector=worldbook_injector,
        empathy_injector=empathy_injector,
        members_injector=members_injector,
        forge_injector=forge_injector,
        speaker_injector=speaker_injector,
        group_style_injector=group_style_injector,
        group_voice_injector=group_voice_injector,
        time_anchor_injector=time_anchor_injector,
    )
