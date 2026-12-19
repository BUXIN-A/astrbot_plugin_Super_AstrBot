"""应用容器：依赖装配、生命周期编排与钩子动作。

职责边界：

- **只做装配与编排**，不实现业务规则（规则在各自领域服务里）；
- 对 ``main.py`` 暴露少量稳定方法（``start`` / ``shutdown`` / ``on_llm_request`` /
  ``on_after_message_sent`` / ``status``），使插件入口保持极薄；
- 所有后台工作都经 ``TaskScope`` / ``Scheduler``，保证 ``shutdown`` 能完全收敛。
"""

from __future__ import annotations

import asyncio
import json
import random
import time
from pathlib import Path
from typing import Any, Mapping

from . import __version__
from .agents.metis import MetaAgent
from .backup import (
    EXCLUDED_TABLES as BACKUP_EXCLUDED_TABLES,
)
from .backup import (
    RESTORE_MERGE,
    RESTORE_REPLACE,
    BackupService,
    normalize_mode,
)
from .context import ContextConfig, ContextGovernor
from .empathy import EmpathyConfig, EmpathyService
from .expression import SplitConfig
from .fusion import FusionStatusService
from .graph import GraphConfig, GraphService
from .graph.extractor import deterministic_extract
from .group import GroupChatService, GroupConfig
from .harness import (
    GROUP_FILTER_AVAILABLE,
    MEMORY_TOOL_NAMES,
    PASSIVE_CAPTURE_AVAILABLE,
    Harness,
    apply_group_decision,
    apply_reply_decision,
    apply_split,
    capture_sink_ready,
    clear_options,
    compat,
    create_harness,
    inject_string_options,
    register_memory_tools,
    release_capture_sink,
    release_group_gate,
    set_capture_sink,
    set_group_gate,
    to_event_view,
    to_group_signals,
    unregister_tools,
)
from .harness.astrbot_split import human_first_delay
from .harness.protocols import EventView
from .journal import (
    DEFAULT_ENTRY_TYPE,
    JournalConfig,
    JournalService,
    normalize_entry_type,
)
from .learning import ConsolidationConfig, ConsolidationService, ReflectionConfig, ReflectionService
from .loop import ConcurrencyGate, LLMBudget, Scheduler, TaskScope
from .loop.flow import FlowTracker
from .maibot import MaiBotConfig, MaiBotService
from .members import MembersConfig, MembersService, MemberStyleService
from .memory import (
    DEFAULT_IDENTITY_STRATEGY,
    SOURCE_WEEKLY,
    AgentMemoryBackend,
    HybridRetriever,
    KeywordRetriever,
    MemoryConfig,
    MemoryIdentity,
    MemoryLifecycle,
    MemoryService,
    Reranker,
    ResolvedIdentity,
    VectorRetriever,
    resolve_identity,
)
from .memory.decay import DecayService
from .memory.retriever import GraphRetriever
from .memory.tiers import TierService
from .memory.tkg import TemporalGraphService
from .monitor import (
    METRIC_GRAPH_ENTITIES,
    METRIC_GRAPH_INDEXED,
    METRIC_GROUP_INTERJECT,
    METRIC_INJECT_BLOCKS,
    METRIC_INJECT_CHARS,
    METRIC_INJECT_FALLBACKS,
    METRIC_LLM_BUDGET_BLOCKED,
    METRIC_LLM_CALLS,
    METRIC_LLM_ERRORS,
    METRIC_LLM_LATENCY_MS,
    METRIC_LLM_TOKENS,
    METRIC_MEMORY_TOTAL,
    METRIC_MEMORY_WRITES,
    METRIC_PERSONA_LEARNED,
    METRIC_PROACTIVE_SENT,
    METRIC_PROACTIVE_SKIPPED,
    METRIC_RERANK_CALLS,
    METRIC_RERANK_CANDIDATES,
    METRIC_RERANK_FAILURES,
    METRIC_RERANK_LATENCY_MS,
    METRIC_RETRIEVAL_CALLS,
    METRIC_RETRIEVAL_HITS,
    METRIC_RETRIEVAL_LATENCY_MS,
    METRIC_REVIEW_AUTO_APPROVED,
    METRIC_REVIEW_AUTO_REJECTED,
    METRIC_REVIEW_PENDING,
    METRIC_SCHEDULER_DURATION_MS,
    METRIC_SCHEDULER_FAILURES,
    METRIC_SCHEDULER_RUNS,
    MonitorService,
    observe,
    record,
)
from .persona import PersonaConfig, PersonaService, summarize_reviews
from .persona.evolution import TraitEvolutionService
from .persona.forge import ForgeService
from .persona.worldbook import WorldbookService
from .proactive import (
    TRACK_DAILY,
    TRACK_IDLE,
    CallbackQueueService,
    MemoryMaterialSource,
    ProactiveConfig,
    ProactiveService,
)
from .reply_gate import ReplyGate, ReplyGateConfig
from .review import AutoReviewService, ReviewConfig
from .spec.capabilities import explain_disabled, resolve_capabilities
from .spec.errors import StorageError, safe_detail
from .spec.scopes import MemoryScope, ScopeType, retrieval_scopes
from .spec.variables import VariableTable
from .storage import (
    CURRENT_VERSION,
    AffinityRepository,
    Database,
    GraphRepository,
    IdentityRepository,
    JargonRepository,
    JournalRepository,
    MemberStyleProfileRepository,
    MemberUtteranceRepository,
    MemoryRepository,
    MetricSeriesRepository,
    ReflectionRepository,
    ReviewRepository,
    SqliteStateStore,
    StyleRepository,
    VectorRepository,
)
from .storage.migrations import self_repair
from .storage.write_queue import WriteRetryQueue
from .support import (
    PromptOverlay,
    PromptOverrides,
    PromptStore,
    missing_placeholders,
    sanitize_reply_text,
    truncate,
)
from .trace import TraceSink, bind_trace, current_trace, reset_trace, trace_ref_for

_DB_FILENAME = "super_astrbot.db"
_SKIP_CAPTURE_PREFIXES = ("/", "!", "#", ".", "＃", "﹟", "／")
"""命令类消息不进缓冲的前缀（含全角变体：群内游戏/工具指令常用「＃一键存款」这类写法）。"""

_FOLLOWUP_LINES = ("啊不对", "算了当我没说", "……你当我没讲", "算了", "当没看见")
"""主回复发出后偶尔补的一句短语（固定池，不调用模型）。"""

_CAPTURE_DEDUP_TTL = 600.0
"""同一条缓冲文本的去重窗口（秒）：覆盖「全量监听 + 对话钩子」双路径重叠期。"""

_HISTORY_GAP_NOTE_SECONDS = 4 * 3600.0
"""距上次消息超过该时长即注入「时间断层」提示：治『你刚才不还聊了会儿 punk』式旧事当新事。"""

_CAPTURE_DEDUP_MAX = 4096
"""去重表的容量上限：超出即淘汰最旧条目，避免长跑后字典无限膨胀。"""

_SETTINGS_ONLY_SECTIONS = frozenset({"runtime"})
"""无独立开关、但要在功能页以「设置组」形式展示的配置分节。

这些分节在 ``CAPABILITIES`` 里没有对应的能力键（如 ``runtime`` 的超时/并发/预算参数），
``feature_setting_specs`` 把它们的字段归到 ``<分节>.settings``，
``feature_catalog`` 据此合成不带开关的目录项。``prompts`` 等纯模板分节刻意不进功能页。
"""
"""命令类消息不进入记忆缓冲，避免把指令当成语料。"""


def _optional_float(value: Any) -> float | None:
    """导入用：能转成数字就转，否则返回 ``None``（语义为「按写入时刻算」）。

    ``0`` 原样返回：``last_access_at=0`` 表示「从未访问过」，必须保留；
    而 ``created_at=0`` 到了生命周期层会被当作「未提供」回退到当前时刻，
    不会写出 1970 年的时间。
    """
    if value is None or value == "":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number


def _optional_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return None


class _TkgExtractor:
    """时序图谱的实体抽取适配器。

    复用图谱域的「确定性抽取」实现与同一套分词参数：两个图（共现图谱 / 时序图谱）
    看到的实体集合因此一致，用户在面板上对比两者时不会因为抽取器不同而困惑。
    """

    __slots__ = ("_min_chars", "_max_chars", "_limit")

    def __init__(self, graph_config: Any) -> None:
        self._min_chars = int(getattr(graph_config, "min_term_chars", 2) or 2)
        self._max_chars = int(getattr(graph_config, "max_term_chars", 12) or 12)
        self._limit = int(getattr(graph_config, "max_entities", 12) or 12)

    def extract(self, content: str) -> list[str]:
        entities, _ = deterministic_extract(
            content,
            min_chars=self._min_chars,
            max_chars=self._max_chars,
            limit=self._limit,
        )
        return list(entities)


SCOPE_MIGRATION_TARGETS: tuple[str, ...] = (
    "user",
    "global",
    "archive",
    "user_else_archive",
)
"""作用域迁移目标（面板下拉与后端校验共用一份）。"""

_REFLECTION_SCAN_INTERVAL = 300.0
"""反思扫描间隔（秒）：只查条件是否满足，满足才真正调用模型。"""

_REFLECTION_SKIP_LOG_INTERVAL = 1800.0
"""「全部跳过」时反思原因日志的最小间隔（秒）。

跳过原因必须能在后台看见（``basic.debug_log`` 默认关闭，debug 级日志等于黑盒），
但每 5 分钟原样输出一次既吵又没用，因此只在「有进展」时逐次记录，
纯粹的「全都跳过」按半小时节流。
"""

_REFLECTION_SKIP_DETAIL_MAX = 5
"""单行日志里最多列出几个跳过的作用域，避免把一行日志写成一张表。"""

_MAINTENANCE_HOUR, _MAINTENANCE_MINUTE = 4, 30

_SCHEMA_SYNC_START_DELAY = 5.0
"""启动后延迟再同步 schema：给 ProviderManager 留出加载提供商的时间。"""

_SCHEMA_SYNC_INTERVAL = 600.0
"""schema 同步间隔（秒）。保存插件配置会触发重载并重建 AstrBotConfig，
因此运行时注入的下拉选项会丢失，必须周期性重新注入。"""

_EMBEDDING_FIELD_PATH = ("memory", "embedding_provider_id")
"""需要动态注入选项的配置字段路径（嵌入模型）。"""

_RERANK_FIELD_PATH = ("memory", "rerank_provider_id")
"""需要动态注入选项的配置字段路径（重排序模型）。"""

_JOB_PROACTIVE_DAILY = "proactive-daily"
_JOB_PROACTIVE_IDLE = "proactive-idle"
_PROACTIVE_JOB_TIMEOUT = 300.0
"""主动交互任务超时（秒）：逐个会话生成 + 发送，给足余量但不无限占用。"""
_JOB_JARGON_SCAN = "persona-jargon-scan"
_JARGON_JOB_TIMEOUT = 300.0
_JOB_MEMBERS_DISTILL = "members-distill"
"""黑话扫描任务超时（秒）：一次批量推断 + 若干次写入。"""

_JOB_REVIEW_AUTO = "review-auto"
_REVIEW_JOB_TIMEOUT = 300.0
"""自动审核任务超时（秒）：一批规则判定 + 可能的模型兜底。"""

_JOB_MONITOR_FLUSH = "monitor-flush"
_MONITOR_FLUSH_INTERVAL = 60.0
"""指标落盘间隔（秒）：内存聚合按小时桶，只需分钟级批量写入。"""

_JOB_MEMORY_CONSOLIDATION = "memory-consolidation"
_CONSOLIDATION_JOB_TIMEOUT = 300.0
"""记忆整合任务超时（秒）：一轮最多若干组，每组一次模型调用。"""


_STYLE_PAIR_TTL = 300.0
"""风格配对的有效期（秒）：用户消息与 Bot 回复超过该间隔就不再配对成样本。"""

_STYLE_PAIR_CACHE = 200
"""风格配对缓存的最大会话数，防止长期运行后无限增长。"""


class SuperAstrBotApp:
    """插件运行时容器。"""

    def __init__(
        self,
        *,
        star: Any,
        context: Any,
        config: Mapping[str, Any] | None = None,
        data_dir: Path | None = None,
    ) -> None:
        self._star = star
        self._context = context
        # 注意不要用 `config or {}`：空但真实的配置实体（如新建插件）会被误换成普通 dict，丢掉 .schema 引用
        self._config: Mapping[str, Any] = config if config is not None else {}
        # 允许显式指定数据目录（测试隔离 / 自定义部署位置）；None 时交由 Host 解析。
        self._data_dir_override = data_dir
        self._logger = getattr(star, "logger", None)

        self._started = False
        self._ready = False
        self._degraded_reasons: list[tuple[str, str]] = []

        # --- 运行时组件（在 start 中装配） ---
        self._db: Database | None = None
        self._state_store: SqliteStateStore | None = None
        self._harness: Harness | None = None
        self._scope: TaskScope | None = None
        self._scheduler: Scheduler | None = None
        self._gate: ConcurrencyGate | None = None
        self._budget: LLMBudget | None = None

        self._memory_config: MemoryConfig | None = None
        self._journal_config: JournalConfig | None = None
        self._reflection_config: ReflectionConfig | None = None
        self._consolidation_config: ConsolidationConfig | None = None
        self._context_config: ContextConfig | None = None
        self._group_config: GroupConfig | None = None
        self._proactive_config: ProactiveConfig | None = None
        self._persona_config: PersonaConfig | None = None
        self._graph_config: GraphConfig | None = None
        self._review_config: ReviewConfig | None = None
        self._maibot_config: MaiBotConfig | None = None
        # --- 融合域配置（群聊拟人化：全部为进程内模块） ---
        self._members_config: MembersConfig | None = None
        self._empathy_config: EmpathyConfig | None = None
        self._forge_settings: dict[str, Any] = {}
        self._fusion_settings: dict[str, Any] = {}

        self._memories: MemoryRepository | None = None
        self._journals_repo: JournalRepository | None = None
        self._identities_repo: IdentityRepository | None = None
        self._backup_service: BackupService | None = None
        self._reflections_repo: ReflectionRepository | None = None
        self._reviews_repo: ReviewRepository | None = None
        self._style_repo: StyleRepository | None = None
        self._jargon_repo: JargonRepository | None = None
        self._affinity_repo: AffinityRepository | None = None
        self._graph_repo: GraphRepository | None = None
        self._metrics_repo: MetricSeriesRepository | None = None
        self._member_utterances: MemberUtteranceRepository | None = None
        self._member_styles: MemberStyleProfileRepository | None = None

        self._memory_service: MemoryService | None = None
        self._journal_service: JournalService | None = None
        self._reflection_service: ReflectionService | None = None
        self._consolidation_service: ConsolidationService | None = None
        self._context_governor: ContextGovernor | None = None
        self._group_service: GroupChatService | None = None
        self._reply_gate: ReplyGate | None = None
        self._proactive_service: ProactiveService | None = None
        self._persona_service: PersonaService | None = None
        self._graph_service: GraphService | None = None
        self._auto_review_service: AutoReviewService | None = None
        self._maibot_service: MaiBotService | None = None
        self._monitor_service: MonitorService | None = None
        self._members_service: MembersService | None = None
        self._member_style_service: MemberStyleService | None = None
        self._forge_service: ForgeService | None = None
        self._evolution_service: TraitEvolutionService | None = None
        self._empathy_service: EmpathyService | None = None
        self._worldbook_service: WorldbookService | None = None
        self._tkg_service: TemporalGraphService | None = None
        self._metis_agent: Any | None = None
        self._flow_tracker: Any | None = None
        self._variable_table: Any | None = None
        self._decay_service: DecayService | None = None
        self._tiers_service: TierService | None = None
        self._queue_service: CallbackQueueService | None = None
        self._fusion_status: FusionStatusService | None = None
        self._group_gate: Any | None = None
        """当前注入给 harness 的门控闭包（卸载时按对象身份清除，避免误清新实例）。"""

        self._style_pairs: dict[str, tuple[str, float]] = {}
        """会话最近一条用户消息（umo → 文本/时间），用于与 Bot 回复配对成风格样本。"""

        self._recent_captures: dict[str, float] = {}
        """最近捕获过的缓冲行（scope|文本 → 时间），用于「全量监听 + 对话钩子」双路径去重。"""

        self._injection_methods: set[str] = set()
        """已经用 info 记录过的注入方式：同一方式只报一次，之后降为 debug。"""

        self._reflection_skip_logged_at = 0.0
        """上次输出「反思全部跳过」日志的时间戳（见 ``_REFLECTION_SKIP_LOG_INTERVAL``）。"""

        self._effective_capabilities: dict[str, bool] = {}
        self._retriever: Any | None = None

        self._prompt_store: PromptStore | None = None
        self._prompt_values: dict[str, str] = {}
        """页面保存的提示词覆盖（``{key: 文本}``，空值不入表即视为用内置默认）。"""
        self._prompt_handles: list[PromptOverrides] = []
        """各域配置里共享的覆盖解析器；热更新时就地换源，保证消费方立刻生效。"""
        self._data_dir: Path | None = None
        self._trace_sink: TraceSink | None = None
        """运行追踪导出（默认关闭；开启后写 plugin_data/trace 下的 JSONL）。"""
        self._trace_log_level: str = "off"
        """日志镜像级别（debug/info/off），见 trace.log_level；仅追踪开启时有意义。"""

        self._config_migration: dict[str, Any] = {}
        """最近一次配置迁移的结果（spec/config_migration.py），供状态页展示。"""

    # ------------------------------------------------------------------ #
    # 属性
    # ------------------------------------------------------------------ #

    @property
    def ready(self) -> bool:
        return self._ready

    @property
    def capabilities(self) -> Mapping[str, bool]:
        return dict(self._effective_capabilities)

    @property
    def memory(self) -> MemoryService | None:
        return self._memory_service

    @property
    def journal(self) -> JournalService | None:
        return self._journal_service

    @property
    def reflection(self) -> ReflectionService | None:
        return self._reflection_service

    @property
    def memory_config(self) -> MemoryConfig | None:
        return self._memory_config

    @property
    def journal_config(self) -> JournalConfig | None:
        return self._journal_config

    @property
    def reflection_config(self) -> ReflectionConfig | None:
        return self._reflection_config

    @property
    def group_config(self) -> GroupConfig | None:
        return self._group_config

    @property
    def proactive_config(self) -> ProactiveConfig | None:
        return self._proactive_config

    @property
    def empathy_config(self) -> EmpathyConfig | None:
        return self._empathy_config

    @property
    def members_config(self) -> MembersConfig | None:
        return self._members_config

    @property
    def db(self) -> Any:
        """持久层句柄（面板聚合层需要直接查询统计，不另设仓储）。"""
        return self._db

    @property
    def affinity_repo(self) -> Any:
        return self._affinity_repo

    @property
    def logger(self) -> Any:
        return self._logger

    @property
    def clock(self) -> Any:
        return self._harness.host.now if self._harness is not None else None

    @property
    def group_service(self) -> GroupChatService | None:
        return self._group_service

    @property
    def proactive_service(self) -> ProactiveService | None:
        return self._proactive_service

    @property
    def persona_service(self) -> PersonaService | None:
        return self._persona_service

    @property
    def graph_service(self) -> GraphService | None:
        return self._graph_service

    @property
    def auto_review_service(self) -> AutoReviewService | None:
        return self._auto_review_service

    @property
    def monitor_service(self) -> MonitorService | None:
        return self._monitor_service

    # --- 融合域服务（群聊拟人化：全部为进程内模块） ---

    @property
    def members_service(self) -> MembersService | None:
        return self._members_service

    @property
    def forge_service(self) -> ForgeService | None:
        return self._forge_service

    @property
    def evolution_service(self) -> TraitEvolutionService | None:
        return self._evolution_service

    @property
    def empathy_service(self) -> EmpathyService | None:
        return self._empathy_service

    @property
    def worldbook_service(self) -> WorldbookService | None:
        return self._worldbook_service

    @property
    def tkg_service(self) -> TemporalGraphService | None:
        return self._tkg_service

    @property
    def decay_service(self) -> DecayService | None:
        return self._decay_service

    @property
    def tiers_service(self) -> TierService | None:
        return self._tiers_service

    @property
    def queue_service(self) -> CallbackQueueService | None:
        return self._queue_service

    @property
    def fusion_status(self) -> FusionStatusService | None:
        return self._fusion_status

    @property
    def host(self) -> Any:
        return self._harness.host if self._harness is not None else None

    def _enabled(self, key: str) -> bool:
        return bool(self._effective_capabilities.get(key, False))

    def _persona_any(self) -> bool:
        return any(
            self._enabled(key) for key in ("persona.style", "persona.jargon", "persona.affinity")
        )

    def _needs_storage(self) -> bool:
        """是否需要初始化持久层。

        运行监控的指标要落盘才有趋势可看，因此只要总开关开着就初始化数据库——
        数据库位于本插件自己的数据目录，未启用其它能力时也只是建一张空表。
        """
        if self._enabled("basic.enabled"):
            return True
        return any(
            self._enabled(key)
            for key in (
                "memory.enabled",
                "journal.enabled",
                "graph.enabled",
                "review.auto",
                "maibot.enabled",
            )
        )

    # ------------------------------------------------------------------ #
    # 生命周期
    # ------------------------------------------------------------------ #

    async def start(self) -> None:
        """装配全部组件并启动调度。任何子系统失败都降级而非抛出。"""
        if self._started:
            return
        self._started = True

        # 配置迁移必须排在 _build_configs 之前：迁移改的是同一个 config 对象，
        # 放在前面才能让本次启动就用上新默认值（详见 spec/config_migration.py）。
        await self._migrate_config()

        self._prepare_prompts()
        self._build_configs()
        if not self._enabled("basic.enabled"):
            self._info("插件总开关为关闭状态，仅注册命令与面板。")
            return

        if not await self._setup_storage():
            return

        self._setup_trace()

        if not await self._setup_harness():
            return

        self._setup_services()
        await self._start_background()
        self._setup_agent_tools()

        self._ready = True
        self._report_startup()

    async def shutdown(self) -> None:
        """收敛全部资源：Agent 工具 → 调度 → 任务 → 数据库。"""
        self._ready = False
        self._started = False

        self._teardown_agent_tools()
        # 摘掉门控闭包：卸载后不得再被框架的唤醒判定回调到本实例
        release_group_gate(self._group_gate)
        self._group_gate = None
        release_capture_sink(self.capture_message)

        if self._trace_sink is not None:
            try:
                await self._trace_sink.stop()
            except Exception as exc:  # noqa: BLE001 - 追踪失败不影响卸载
                self._warn("关闭运行追踪失败：%s", safe_detail(exc))
            self._trace_sink = None

        if self._scheduler is not None:
            try:
                await self._scheduler.shutdown()
            except Exception as exc:
                self._warn("关闭调度器失败：%s", safe_detail(exc))
            self._scheduler = None

        if self._scope is not None:
            try:
                cancelled = await self._scope.cancel_all(timeout=5.0)
                if cancelled:
                    self._info("已收敛 %s 个后台任务", cancelled)
            except Exception as exc:
                self._warn("收敛后台任务失败：%s", safe_detail(exc))
            self._scope = None

        if self._persona_service is not None:
            # 候选词计数保存在内存里，卸载前必须落盘，否则重载即归零。
            try:
                await self._persona_service.flush()
            except Exception as exc:
                self._warn("拟人化学习进度落盘失败：%s", safe_detail(exc))
            self._persona_service = None

        if self._monitor_service is not None:
            # 指标在内存里按小时桶聚合，卸载前落盘，否则最后一个窗口的数据会丢。
            try:
                await self._monitor_service.flush()
            except Exception as exc:
                self._warn("运行指标落盘失败：%s", safe_detail(exc))
            self._monitor_service = None

        # 融合域：画像 / 事件 / 队列都是即写即落盘，这里只摘引用，避免卸载后仍被钩子触达
        for name in (
            "_members_service",
            "_member_style_service",
            "_forge_service",
            "_evolution_service",
            "_empathy_service",
            "_worldbook_service",
            "_tkg_service",
            "_metis_agent",
            "_flow_tracker",
            "_variable_table",
            "_decay_service",
            "_tiers_service",
            "_queue_service",
            "_fusion_status",
        ):
            setattr(self, name, None)

        if self._db is not None:
            try:
                await self._db.close()
            except Exception as exc:
                self._warn("关闭数据库失败：%s", safe_detail(exc))
            self._db = None

    # ------------------------------------------------------------------ #
    # 装配
    # ------------------------------------------------------------------ #

    def _build_configs(self) -> None:
        overrides = self._probe_runtime_overrides()
        self._capability_overrides = overrides
        self._effective_capabilities = resolve_capabilities(self._config, overrides)
        self._degraded_reasons = explain_disabled(self._effective_capabilities, overrides)

        self._memory_config = MemoryConfig.from_mapping(self._config)
        self._journal_config = JournalConfig.from_mapping(self._config)
        self._reflection_config = ReflectionConfig.from_mapping(self._config)
        self._consolidation_config = ConsolidationConfig.from_mapping(self._config)
        self._context_config = ContextConfig.from_mapping(self._config)
        self._group_config = GroupConfig.from_mapping(self._config)
        self._reply_gate_config = ReplyGateConfig.from_mapping(self._config)
        self._proactive_config = ProactiveConfig.from_mapping(self._config)
        self._persona_config = PersonaConfig.from_mapping(self._config)
        self._graph_config = GraphConfig.from_mapping(self._config)
        self._review_config = ReviewConfig.from_mapping(self._config)
        self._maibot_config = MaiBotConfig.from_mapping(self._config)
        self._members_config = MembersConfig.from_mapping(self._config)
        self._empathy_config = EmpathyConfig.from_mapping(self._config)
        self._forge_settings = self._read_forge_settings()
        self._fusion_settings = self._read_fusion_settings()
        self._sync_derived_configs()
        self._bind_prompt_overrides()

    def _read_forge_settings(self) -> dict[str, Any]:
        """读取 PersonaForge 的数值设置（与能力开关分开，便于热更新时重建服务）。"""
        from .spec.capabilities import as_int, get_path

        return {
            "introspection": self._enabled("forge.introspection"),
            "provider_id": str(get_path(self._config, "forge.introspection_provider_id", "") or ""),
            "timeout_seconds": as_int(
                get_path(self._config, "forge.introspection_timeout_seconds", 45),
                45,
                low=5,
                high=300,
            ),
            "max_monologue_chars": as_int(
                get_path(self._config, "forge.max_monologue_chars", 400), 400, low=100, high=2000
            ),
            "max_injected_chars": as_int(
                get_path(self._config, "forge.max_injected_chars", 900), 900, low=200, high=3000
            ),
        }

    def _read_fusion_settings(self) -> dict[str, Any]:
        """融合域数值设置：衰减曲线参数与回访队列容量。"""
        from .spec.capabilities import as_float, as_int, get_path

        return {
            "decay_write_back": bool(get_path(self._config, "fusion.decay_write_back", False)),
            "decay_strength_days": as_float(
                get_path(self._config, "fusion.decay_default_strength_days", 7.0),
                7.0,
                low=0.5,
                high=365.0,
            ),
            "decay_threshold_pct": as_float(
                get_path(self._config, "fusion.decay_threshold_pct", 20.0),
                20.0,
                low=0.0,
                high=100.0,
            ),
            "queue_max_pending": as_int(
                get_path(self._config, "fusion.queue_max_pending", 200), 200, low=10, high=2000
            ),
            "latrace_max_nodes": as_int(
                get_path(self._config, "latrace.max_nodes", 4000), 4000, low=200, high=50000
            ),
            # 默认值与 _conf_schema.json / TemporalGraphService 对齐（VCP 方案 §1.3 定为 6）；
            # 此前这里写 3，一旦 schema 未注入就会静默退回旧值。
            "latrace_recall_extra": as_int(
                get_path(self._config, "latrace.recall_extra", 6), 6, low=0, high=10
            ),
            "latrace_evidence_limit": as_int(
                get_path(self._config, "latrace.evidence_limit", 3), 3, low=1, high=10
            ),
            "latrace_ingest_on_write": bool(
                get_path(self._config, "latrace.ingest_on_write", True)
            ),
            "worldbook_max_entries": as_int(
                get_path(self._config, "worldbook.max_entries", 200), 200, low=10, high=2000
            ),
            "worldbook_max_chars": as_int(
                get_path(self._config, "worldbook.max_injected_chars", 600), 600, low=100, high=3000
            ),
            "evolution_min_confidence": as_float(
                get_path(self._config, "evolution.min_confidence", 0.45),
                0.45,
                low=0.0,
                high=1.0,
            ),
            "evolution_keep": as_int(
                get_path(self._config, "evolution.keep_events", 2000), 2000, low=100, high=20000
            ),
        }

    # ------------------------------------------------------------------ #
    # 提示词定制（面板）
    # ------------------------------------------------------------------ #

    def prompt_catalog(self) -> list[dict[str, Any]]:
        """列出全部可定制提示词及其当前取值，供面板渲染。"""
        from .prompt_catalog import PROMPT_SPECS

        items: list[dict[str, Any]] = []
        for spec in PROMPT_SPECS:
            custom = bool(self._prompt_values.get(spec.key))
            items.append(
                {
                    "key": spec.key,
                    "title": spec.title,
                    "group": spec.group,
                    "hint": spec.hint,
                    "required": list(spec.required),
                    "default": spec.default,
                    # 面板看到的一律是「当前生效值」：未自定义即内置默认。
                    "value": self._prompt_values.get(spec.key) or spec.default,
                    "custom": custom,
                }
            )
        return items

    async def set_prompt(self, key: str, value: str) -> dict[str, Any]:
        """保存一项提示词覆盖；与内置默认一致时等价于重置。"""
        from .prompt_catalog import BY_KEY

        spec = BY_KEY.get(key)
        if spec is None:
            return {"ok": False, "message": f"未知提示词：{key}"}

        text = (value or "").strip()
        if not text or text == spec.default.strip():
            return await self.reset_prompt(key, message=f"「{spec.title}」未修改，已使用内置默认")

        missing = missing_placeholders(text, spec.required)
        if missing:
            names = "、".join(f"{{{name}}}" for name in missing)
            return {"ok": False, "message": f"模板缺少必填占位符：{names}"}

        updated = dict(self._prompt_values)
        updated[key] = text
        if not await self._persist_prompts(updated):
            return {"ok": False, "message": "保存失败：提示词文件不可写"}
        self._prompt_values = updated
        self._bind_prompt_overrides()
        return {
            "ok": True,
            "key": key,
            "value": text,
            "custom": True,
            "message": f"「{spec.title}」已保存",
        }

    async def reset_prompt(self, key: str, *, message: str = "") -> dict[str, Any]:
        """把一项提示词重置为内置默认（删除覆盖）。"""
        from .prompt_catalog import BY_KEY

        spec = BY_KEY.get(key)
        if spec is None:
            return {"ok": False, "message": f"未知提示词：{key}"}

        updated = {k: v for k, v in self._prompt_values.items() if k != key}
        if updated != self._prompt_values and not await self._persist_prompts(updated):
            return {"ok": False, "message": "重置失败：提示词文件不可写"}
        self._prompt_values = updated
        self._bind_prompt_overrides()
        return {
            "ok": True,
            "key": key,
            "value": spec.default,
            "custom": False,
            "message": message or f"「{spec.title}」已重置为内置默认",
        }

    def _prepare_prompts(self) -> None:
        """定位提示词文件并载入覆盖；数据目录不可用时降级为「全部用内置默认」。"""
        self._data_dir = self._resolve_data_dir()
        self._prompt_store = PromptStore(
            None if self._data_dir is None else self._data_dir / PromptStore.FILENAME
        )
        self._prompt_values = self._prompt_store.load()
        if not self._prompt_store.available:
            self._warn("无法解析数据目录，提示词定制将无法保存。")
        elif self._prompt_values:
            self._info("已载入 %s 条自定义提示词。", len(self._prompt_values))

    async def _persist_prompts(self, values: dict[str, str]) -> bool:
        if self._prompt_store is None:
            return False
        try:
            return await asyncio.to_thread(self._prompt_store.save, values)
        except Exception as exc:
            self._warn("保存提示词失败：%s", safe_detail(exc))
            return False

    def _bind_prompt_overrides(self) -> None:
        """把当前覆盖绑定到各域配置的 ``PromptOverrides``（同实例热更新）。"""
        handles: list[PromptOverrides] = []
        for config in (
            self._reflection_config,
            self._context_config,
            self._proactive_config,
            self._persona_config,
            self._graph_config,
            self._review_config,
        ):
            prompts = getattr(config, "prompts", None)
            if isinstance(prompts, PromptOverrides):
                handles.append(prompts)
        self._prompt_handles = handles

        overlay = PromptOverlay(self._config, self._prompt_values)
        for handle in handles:
            handle.bind(overlay)

    async def _migrate_config(self) -> None:
        """执行一次性的配置默认值迁移，并把结果记入 KV 与状态。

        读 KV 需要宿主能力，而此刻 harness 尚未装配，因此与 ``_resolve_data_dir``
        一样临时构造一个 AstrBotHost（只用到 KV，不触碰数据目录）。
        """
        try:
            from .harness.astrbot_host import AstrBotHost as _Host
            from .spec.config_migration import (
                KV_MIGRATION_VERSION,
                LATEST_VERSION,
                migrate,
            )

            host = _Host(self._star, self._context, self._config)
            raw = await host.kv_get(KV_MIGRATION_VERSION, 0)
            try:
                stored = int(raw or 0)
            except (TypeError, ValueError):
                stored = 0

            if stored >= LATEST_VERSION:
                self._config_migration = {
                    "stored": stored,
                    "target": LATEST_VERSION,
                    "applied": [],
                    "skipped": [],
                    "persisted": True,
                }
                return

            outcome = migrate(self._config, stored)
            persisted = True
            if outcome.changed:
                # 复用既有的落盘入口（异步版优先，同步版回退到线程）。
                persisted = await self._persist_config()
                for item in outcome.applied:
                    self._info(
                        "配置迁移：%s 由 %s 改为 %s（%s）",
                        item["path"],
                        item["from"],
                        item["to"],
                        item["reason"],
                    )
            # 落盘失败就不推进版本：下次启动重试，绝不假装迁移成功。
            if persisted:
                await host.kv_put(KV_MIGRATION_VERSION, outcome.target)
            self._config_migration = {**outcome.to_dict(), "persisted": persisted}
        except Exception as exc:  # noqa: BLE001  迁移失败不影响插件启动
            self._debug("配置迁移失败：%s", safe_detail(exc))

    def _resolve_data_dir(self) -> Path | None:
        """解析插件数据目录；失败返回 ``None``（调用方决定降级策略）。"""
        try:
            from .harness.astrbot_host import AstrBotHost

            host = AstrBotHost(
                self._star, self._context, self._config, data_dir=self._data_dir_override
            )
            return Path(host.data_dir())
        except Exception as exc:
            self._debug("解析数据目录失败：%s", safe_detail(exc))
            return None

    def _probe_runtime_overrides(self) -> dict[str, bool]:
        """探测运行环境对能力的支持情况。

        注意时序：AstrBot 的生命周期是「先加载插件、后初始化 ProviderManager」，
        所以插件启动时这里多半探测不到嵌入提供商。因此：

        - 探测结果只是**当次**结论，不缓存到 embedding 网关里（网关失败可重试）；
        - 另注册 ``on_astrbot_loaded`` 钩子在框架完全就绪后重新探测并热应用。
        """
        from .spec.capabilities import get_path

        overrides: dict[str, bool] = {}
        embedding_provider_id = str(
            get_path(self._config, "memory.embedding_provider_id", "") or ""
        )

        if self._context is None:
            overrides["memory.vector_enabled"] = False
            return overrides

        try:
            gateway = self._harness.embedding if self._harness is not None else None
            if gateway is None:
                # 装配早期（_build_configs 阶段）尚无 harness，只能临时构造探测网关。
                from .harness.astrbot_host import AstrBotHost
                from .harness.astrbot_llm import AstrBotEmbeddingGateway

                gateway = AstrBotEmbeddingGateway(
                    self._context,
                    AstrBotHost(self._star, self._context, self._config),
                    provider_id=embedding_provider_id,
                )
            if not gateway.available:
                overrides["memory.vector_enabled"] = False
        except Exception as exc:  # 探测失败按不可用处理
            overrides["memory.vector_enabled"] = False
            self._debug("向量能力探测失败，按不可用处理：%s", safe_detail(exc))
        return overrides

    def _sync_derived_configs(self) -> None:
        """让各领域配置对象与能力解析结果保持一致。"""
        memory = self._memory_config
        if memory is not None:
            memory.vector_enabled = self._enabled("memory.vector_enabled")
            memory.fts_enabled = self._enabled("memory.fts_enabled")
            memory.capture = self._enabled("memory.capture")
            memory.capture_groups = self._enabled("memory.capture_groups")
            memory.capture_private = self._enabled("memory.capture_private")
            memory.rerank_enabled = self._enabled("memory.rerank_enabled")
        if self._journal_config is not None:
            self._journal_config.enabled = self._enabled("journal.enabled")
        if self._reflection_config is not None:
            self._reflection_config.enabled = self._enabled("reflection.enabled")
        if self._consolidation_config is not None:
            self._consolidation_config.enabled = self._enabled("consolidation.enabled")
        if self._context_config is not None:
            self._context_config.enabled = self._enabled("context.enabled")
        if self._group_config is not None:
            fresh = GroupConfig.from_mapping(self._config)
            fresh.enabled = self._enabled("group.enabled")
            self._group_config.__dict__.update(fresh.__dict__)
        if self._reply_gate_config is not None:
            # ReplyGate 实例持有的是装配时的那个配置对象：这里把最新配置整体
            # 拷贝过去（含功能页改的 silence_rate 等），开关与设置改动即可热生效。
            fresh = ReplyGateConfig.from_mapping(self._config)
            fresh.enabled = self._enabled("reply_gate.enabled")
            self._reply_gate_config.__dict__.update(fresh.__dict__)
        if self._proactive_config is not None:
            self._proactive_config.enabled = self._enabled("proactive.enabled")
        if self._persona_config is not None:
            self._persona_config.style.enabled = self._enabled("persona.style")
            self._persona_config.jargon.enabled = self._enabled("persona.jargon")
            self._persona_config.affinity.enabled = self._enabled("persona.affinity")
        if self._graph_config is not None:
            self._graph_config.enabled = self._enabled("graph.enabled")
        if self._review_config is not None:
            self._review_config.enabled = self._enabled("review.auto")
        if self._maibot_config is not None:
            self._maibot_config.enabled = self._enabled("maibot.enabled")
        if self._members_config is not None:
            # 群友域配置由 MembersService / MemberStyleService 持有同一实例：
            # 原地整体刷新（含 A 目标的原话采集与语感参数），功能页保存即热生效。
            fresh = MembersConfig.from_mapping(self._config)
            fresh.enabled = self._enabled("members.enabled")
            self._members_config.__dict__.update(fresh.__dict__)
        self._sync_group_gate()

    def _sync_capture_sink(self) -> None:
        """把全量采集回调注入 harness 的被动 filter。

        采集不注册 handler，只挂在 filter 上：既不参与唤醒判定，也不受其它插件
        priority 抢跑与 stop_event 的影响（见 harness/astrbot_capture.py）。
        """
        set_capture_sink(self.capture_message)

    def _sync_group_gate(self) -> None:
        """把「群聊语义是否生效」注入 harness 的 filter 门控。

        门控必须跟着能力开关走：关闭时群消息 handler 的 filter 不通过，
        插件就完全不参与 AstrBot 的唤醒判定（等价于没装插件）。
        """

        def _gate() -> bool:
            group_active = (
                self._enabled("group.enabled")
                and self._group_service is not None
                and self._group_service.can_activate()
            )
            # reply_gate 也需让群消息 handler 参与唤醒判定，才能拦截被 @ 的回复；
            # 非 @ 消息会在 on_group_message 里被重新静默，不会误回复。
            reply_gate_active = self._reply_gate is not None and self._reply_gate.config.enabled
            return bool(group_active or reply_gate_active)

        self._group_gate = _gate
        set_group_gate(_gate)

    def _sync_retriever_routes(self) -> None:
        """按当前能力开关增删检索路（热切换）。"""
        retriever = self._retriever
        if retriever is None or self._harness is None:
            return
        memories = self._memories
        if memories is None:
            return

        if self._enabled("memory.fts_enabled"):
            retriever.add_route(KeywordRetriever(memories, logger=self._logger))
        else:
            retriever.remove_route(KeywordRetriever.name)

        if self._harness.embedding.available and self._enabled("memory.vector_enabled"):
            assert self._db is not None
            retriever.add_route(
                VectorRetriever(
                    self._harness.embedding,
                    VectorRepository(self._db),
                    max_scan=(self._memory_config.vector_max_scan if self._memory_config else 5000),
                    epa_boost=(
                        self._memory_config.rivermemo_epa_boost
                        if self._memory_config and self._enabled("rivermemo.enabled")
                        else 0.0
                    ),
                    residual_boost=(
                        self._memory_config.rivermemo_residual_boost
                        if self._memory_config and self._enabled("rivermemo.enabled")
                        else 0.0
                    ),
                )
            )
        else:
            retriever.remove_route(VectorRetriever.name)

        if self._graph_service is not None and self._enabled("graph.enabled"):
            retriever.add_route(GraphRetriever(self._graph_service, logger=self._logger))
        else:
            retriever.remove_route(GraphRetriever.name)

    def _sync_rerank(self) -> None:
        """把重排序配置与网关推给检索器（热切换，无需重建检索路）。

        每次都会 ``refresh()`` 网关：ProviderManager 可能在插件启动之后才加载，
        或框架重建了 Provider 实例（旧实例的连接已关闭）。
        """
        retriever = self._retriever
        if retriever is None or self._memory_config is None:
            return
        gateway = self._harness.rerank if self._harness is not None else None
        if gateway is not None:
            try:
                gateway.refresh(self._memory_config.rerank_provider_id)
            except Exception as exc:  # 重新探测失败不影响流程
                self._debug("重排序提供商重新探测失败：%s", safe_detail(exc))
        try:
            retriever.configure_rerank(self._memory_config.retrieval_config(), gateway)
        except Exception as exc:
            self._debug("重排序热切换失败：%s", safe_detail(exc))

    def _sync_scheduler_jobs(self) -> None:
        """按能力开关启停定时任务。"""
        if self._scheduler is None:
            return
        self._scheduler.set_enabled(
            "memory-maintenance",
            self._enabled("memory.enabled")
            or self._enabled("persona.style")
            or self._enabled("graph.enabled")
            or self._enabled("maibot.enabled")
            or self._enabled("latrace.enabled")
            or self._enabled("fusion.decay"),
        )
        self._scheduler.set_enabled("reflection-scan", self._enabled("reflection.enabled"))
        self._scheduler.set_enabled("weekly-insight", self._enabled("journal.weekly_reflection"))
        self._scheduler.set_enabled("callback-queue", self._enabled("basic.enabled"))
        self._sync_proactive_jobs()
        self._sync_persona_jobs()
        self._sync_members_jobs()
        self._sync_review_jobs()
        self._sync_consolidation_jobs()
        self._sync_monitor_jobs()

    def _sync_consolidation_jobs(self) -> None:
        """增删记忆整合任务（支持热切换）。"""
        scheduler = self._scheduler
        config = self._consolidation_config
        if scheduler is None or config is None or self._consolidation_service is None:
            return

        interval = max(600.0, float(config.interval_minutes) * 60.0)
        job = scheduler.get(_JOB_MEMORY_CONSOLIDATION)
        if not self._enabled("consolidation.enabled"):
            scheduler.remove(_JOB_MEMORY_CONSOLIDATION)
        elif job is None or job.interval != interval:
            scheduler.every(
                interval,
                self._job_consolidation,
                key=_JOB_MEMORY_CONSOLIDATION,
                timeout=_CONSOLIDATION_JOB_TIMEOUT,
            )
        else:
            scheduler.set_enabled(_JOB_MEMORY_CONSOLIDATION, True)

    def _sync_review_jobs(self) -> None:
        """增删自动审核任务（支持热切换与周期调整）。"""
        scheduler = self._scheduler
        config = self._review_config
        if scheduler is None or config is None or self._auto_review_service is None:
            return

        interval = max(60.0, float(config.interval_minutes) * 60.0)
        job = scheduler.get(_JOB_REVIEW_AUTO)
        if not self._enabled("review.auto"):
            scheduler.remove(_JOB_REVIEW_AUTO)
        elif job is None or job.interval != interval:
            scheduler.every(
                interval,
                self._job_review_auto,
                key=_JOB_REVIEW_AUTO,
                timeout=_REVIEW_JOB_TIMEOUT,
            )
        else:
            scheduler.set_enabled(_JOB_REVIEW_AUTO, True)

    def _sync_monitor_jobs(self) -> None:
        """指标落盘任务：只要持久层可用就常驻（监控不是可选能力）。

        与其它任务一样保持「已存在则不动」：重新 ``every`` 会新建 JobSpec 并把统计清零。
        末尾无条件 ``set_enabled(True)``：该任务不归能力开关管，任何一次热切换都不该把它关掉
        （曾被误关后表现为「指标内存里在涨、库里却不再新增」，难以自查）。
        """
        scheduler = self._scheduler
        if scheduler is None or self._monitor_service is None:
            return
        if scheduler.get(_JOB_MONITOR_FLUSH) is None:
            scheduler.every(
                _MONITOR_FLUSH_INTERVAL,
                self._job_monitor_flush,
                key=_JOB_MONITOR_FLUSH,
                timeout=60.0,
                run_immediately=False,
            )
        scheduler.set_enabled(_JOB_MONITOR_FLUSH, True)

    def _sync_persona_jobs(self) -> None:
        """增删黑话扫描任务（支持热切换）。"""
        scheduler = self._scheduler
        config = self._persona_config
        if scheduler is None or config is None or self._persona_service is None:
            return

        interval = max(600.0, float(config.jargon.scan_interval_minutes) * 60.0)
        job = scheduler.get(_JOB_JARGON_SCAN)
        if not self._enabled("persona.jargon"):
            scheduler.remove(_JOB_JARGON_SCAN)
        elif job is None or job.interval != interval:
            scheduler.every(
                interval,
                self._job_jargon_scan,
                key=_JOB_JARGON_SCAN,
                timeout=_JARGON_JOB_TIMEOUT,
            )
        else:
            scheduler.set_enabled(_JOB_JARGON_SCAN, True)

    def _sync_members_jobs(self) -> None:
        """增删群友档案自动蒸馏任务（支持热切换）。"""
        scheduler = self._scheduler
        config = self._members_config
        if scheduler is None or config is None or self._members_service is None:
            return

        interval = max(600.0, float(config.distill_interval_minutes) * 60.0)
        job = scheduler.get(_JOB_MEMBERS_DISTILL)
        if not self._enabled("members.enabled") or not config.distill_auto:
            scheduler.remove(_JOB_MEMBERS_DISTILL)
        elif job is None or job.interval != interval:
            scheduler.every(
                interval,
                self._job_members_distill,
                key=_JOB_MEMBERS_DISTILL,
                timeout=_JARGON_JOB_TIMEOUT,
            )
        else:
            scheduler.set_enabled(_JOB_MEMBERS_DISTILL, True)

    async def _job_members_distill(self) -> None:
        """定时为达到互动门槛的群友批量在线蒸馏档案（进程内，零外部依赖）。"""
        service = self._members_service
        if service is None:
            return
        try:
            stats = await service.distill_all()
        except Exception as exc:  # noqa: BLE001 - 定时任务失败不影响对话
            self._warn("群友档案自动蒸馏异常：%s", safe_detail(exc))
            return
        if stats.get("ok"):
            self._debug("群友档案自动蒸馏完成：%s", stats)

    def _sync_proactive_jobs(self) -> None:
        """增删主动交互的两条轨道（支持热切换）。

        只在「轨道开关」或「调度参数」变化时重建任务：``Scheduler`` 重建 ``daily``
        任务会清空 ``last_date``，导致当天重复发送，因此参数未变时保持原任务不动。
        """
        scheduler = self._scheduler
        config = self._proactive_config
        if scheduler is None or config is None or self._proactive_service is None:
            return

        active = self._enabled("proactive.enabled")

        daily = scheduler.get(_JOB_PROACTIVE_DAILY)
        if not active or not config.daily_enabled:
            scheduler.remove(_JOB_PROACTIVE_DAILY)
        elif daily is None or (daily.hour, daily.minute) != (
            config.daily_hour,
            config.daily_minute,
        ):
            scheduler.daily_at(
                config.daily_hour,
                config.daily_minute,
                self._job_proactive_daily,
                key=_JOB_PROACTIVE_DAILY,
                timeout=_PROACTIVE_JOB_TIMEOUT,
            )
        else:
            scheduler.set_enabled(_JOB_PROACTIVE_DAILY, True)

        idle = scheduler.get(_JOB_PROACTIVE_IDLE)
        interval = max(60.0, float(config.idle_check_minutes) * 60.0)
        if not active or not config.idle_enabled:
            scheduler.remove(_JOB_PROACTIVE_IDLE)
        elif idle is None or idle.interval != interval:
            scheduler.every(
                interval,
                self._job_proactive_idle,
                key=_JOB_PROACTIVE_IDLE,
                timeout=_PROACTIVE_JOB_TIMEOUT,
            )
        else:
            scheduler.set_enabled(_JOB_PROACTIVE_IDLE, True)

    def refresh_capabilities(self) -> dict[str, bool]:
        """重新探测运行时能力并热应用到各子系统。

        适用场景：ProviderManager 就绪后向量能力变为可用、用户在控制台切换功能开关。
        返回最新的生效状态。
        """
        previous = dict(self._effective_capabilities)
        if self._harness is not None:
            embedding_id = (
                self._memory_config.embedding_provider_id if self._memory_config else None
            )
            self._harness.embedding.refresh(embedding_id)

        overrides = self._probe_runtime_overrides()
        self._capability_overrides = overrides
        self._effective_capabilities = resolve_capabilities(self._config, overrides)
        self._degraded_reasons = explain_disabled(self._effective_capabilities, overrides)

        self._sync_derived_configs()
        self._sync_retriever_routes()
        self._sync_rerank()
        self._sync_scheduler_jobs()
        # 融合域：开关拨动后重建实例，下一轮对话即刻生效
        self._forge_settings = self._read_forge_settings()
        self._fusion_settings = self._read_fusion_settings()
        self._sync_fusion_services()

        changed = {
            key: value
            for key, value in self._effective_capabilities.items()
            if previous.get(key) != value
        }
        if changed:
            self._info(
                "能力状态已更新：%s",
                "、".join(f"{key}={'开' if value else '关'}" for key, value in changed.items()),
            )
            if self._retriever is not None:
                self._info("当前检索路：%s", "、".join(self._retriever.route_names) or "无")
        return dict(self._effective_capabilities)

    async def on_astrbot_loaded(self) -> None:
        """框架完全加载完成：重新探测能力。

        AstrBot 先加载插件、后初始化 ProviderManager，因此插件启动阶段探测不到
        嵌入提供商；这里补一次探测，让向量检索自动启用。
        """
        if not self._started:
            return
        try:
            self.refresh_capabilities()
            self.sync_schema_options()
        except Exception as exc:  # 复检失败不影响主流程
            self._debug("框架加载后的能力复检失败：%s", safe_detail(exc))

    # ------------------------------------------------------------------ #
    # ------------------------------------------------------------------ #
    # 配置维护（面板）：导出/导入插件配置 JSON，导入后热应用
    # ------------------------------------------------------------------ #

    def _schema_defaults(self) -> dict[str, Any]:
        """从 schema 的 ``default`` 字段构建参考默认配置（供导入校验）。"""
        schema = getattr(self._config, "schema", None)
        if not isinstance(schema, dict):
            return {}

        def defaults_of(node: dict[str, Any]) -> dict[str, Any]:
            out: dict[str, Any] = {}
            for key, field in node.items():
                if not isinstance(field, dict) or "type" not in field:
                    continue
                ftype = field.get("type")
                if ftype == "object":
                    out[key] = defaults_of(field.get("items") or {})
                elif "default" in field:
                    out[key] = field["default"]
                else:
                    out[key] = {
                        "int": 0,
                        "float": 0.0,
                        "bool": False,
                        "string": "",
                        "text": "",
                    }.get(ftype, "")
            return out

        return defaults_of(schema)

    def config_export(self) -> dict[str, Any]:
        """导出当前插件配置（与官方配置页同一份数据）。"""
        return {
            "kind": "super_astrbot.config",
            "exported_at": time.time(),
            "config": dict(self._config),
        }

    @staticmethod
    def _coerce_config_value(value: Any, ftype: str, default: Any, field: dict[str, Any]) -> Any:
        """按 schema 类型收敛单个配置值；无法解析时回退默认值。"""
        from .spec.capabilities import as_bool, as_float, as_int, as_str

        try:
            if ftype == "bool":
                return value if isinstance(value, bool) else as_bool(value, as_bool(default, False))
            if ftype == "int":
                return as_int(value, as_int(default, 0))
            if ftype == "float":
                return as_float(value, as_float(default, 0.0))
            if ftype in ("string", "text"):
                result = as_str(value)
                options = field.get("options")
                if options and result and result not in options:
                    return as_str(default)
                return result
            if ftype == "list":
                if isinstance(value, list):
                    return [str(item) for item in value]
                if isinstance(value, str):
                    return [
                        part.strip() for part in value.replace("，", ",").split(",") if part.strip()
                    ]
                return list(default or [])
            return value  # dict / file / template_list 等保持原样
        except (TypeError, ValueError):
            return default

    def _coerce_by_schema(self, node: dict[str, Any], schema: dict[str, Any]) -> None:
        """递归按 schema 收敛配置值类型（就地修改）。"""
        for key, field in schema.items():
            if not isinstance(field, dict) or "type" not in field or key not in node:
                continue
            ftype = field.get("type")
            if ftype == "object" and isinstance(node[key], dict):
                self._coerce_by_schema(node[key], field.get("items") or {})
            else:
                node[key] = self._coerce_config_value(node[key], ftype, field.get("default"), field)

    async def config_import(self, payload: Any) -> dict[str, Any]:
        """导入插件配置：按 schema 剔除未知键/补齐缺失默认值/收敛类型 → 合并进配置实体 → 落盘 → 热应用。"""
        if not isinstance(payload, dict):
            return {"ok": False, "message": "配置必须是 JSON 对象"}
        if not payload:
            return {"ok": False, "message": "配置为空"}

        incoming = json.loads(json.dumps(payload, ensure_ascii=False))  # 深拷贝，避免污染调用方
        schema = getattr(self._config, "schema", None)
        checker = getattr(self._config, "check_config_integrity", None)
        if callable(checker):
            defaults = self._schema_defaults()
            if defaults:
                # 规范化：未知键剔除、缺失补默认、类型不符回退默认（核心同款逻辑）
                checker(defaults, incoming)
        else:
            defaults = self._schema_defaults()
            incoming = {key: value for key, value in incoming.items() if key in defaults}

        if not incoming:
            return {"ok": False, "message": "没有可识别的配置项"}

        # 类型收敛：check_config_integrity 不处理「"13"→13」这类标量转型
        if isinstance(schema, dict):
            self._coerce_by_schema(incoming, schema)

        known = sum(1 for key in incoming if key in self._config)
        self._config.clear()
        self._config.update(incoming)
        persisted = await self._persist_config()

        # 热应用：重建全部配置包装 + 重解析能力开关 + 重注入嵌入模型选项
        self._build_configs()
        self.refresh_capabilities()
        self.sync_schema_options()
        self._info(
            "导入插件配置：%s 个分节（落盘%s）",
            len(incoming),
            "成功" if persisted else "失败",
        )
        message = "已导入并热应用" + ("" if persisted else "；配置落盘失败，重启后可能回到原值")
        return {
            "ok": True,
            "sections": len(incoming),
            "known": known,
            "persisted": persisted,
            "message": message,
        }

    # ------------------------------------------------------------------ #
    # 记忆编辑 / 导入导出（面板）
    # ------------------------------------------------------------------ #

    async def panel_memory_export(self) -> list[dict[str, Any]]:
        memory = self._memory_or_error()
        return await memory.export_all_memories()

    async def panel_memory_update(
        self, memory_id: int, payload: str | Mapping[str, Any]
    ) -> dict[str, Any]:
        """面板编辑记忆：正文 + 可选属性（状态 / 类型 / 重要度 / 置信度 / 标签）。

        正文变化必须重建关键词与向量索引：编辑过的记忆若沿用旧索引，关键词路会因
        未分词而搜不到它，向量路则会继续按旧语义被召回——两种都是静默的错配。
        兼容旧调用（直接传正文字符串）。
        """
        memory = self._memory_or_error()
        if isinstance(payload, Mapping):
            content = str(payload.get("content") or "")
            tags = payload.get("tags")
            if isinstance(tags, str):
                tags = [part.strip() for part in tags.replace("，", ",").split(",") if part.strip()]
            ok = await memory.update_content(
                int(memory_id),
                content,
                status=payload.get("status"),
                kind=payload.get("kind"),
                importance=payload.get("importance"),
                confidence=payload.get("confidence"),
                tags=tags if isinstance(tags, list) else None,
            )
        else:
            ok = await memory.update_content(int(memory_id), str(payload))
        return {"ok": ok, "message": "已保存" if ok else "记录不存在或内容为空"}

    async def panel_memory_delete(self, memory_id: int) -> dict[str, Any]:
        """面板删除单条记忆（软删除：状态置为已遗忘，索引与图谱关联一并清理）。"""
        memory = self._memory_or_error()
        deleted = await memory.delete([int(memory_id)])
        return {"ok": deleted > 0, "message": "已删除" if deleted else "条目不存在"}

    async def panel_memory_import(self, items: list[dict[str, Any]]) -> dict[str, Any]:
        """导入记忆：保留类型/重要度/来源/标签/状态/作用域；跳过已遗忘与空内容。"""
        from .memory.models import STATUS_FORGOTTEN

        memory = self._memory_or_error()
        imported, skipped = 0, 0
        skipped_items: list[str] = []
        for index, item in enumerate(items[:10_000], start=1):
            if not isinstance(item, dict):
                skipped += 1
                continue
            content = str(item.get("content") or "").strip()
            if not content:
                skipped += 1
                continue
            status = str(item.get("status") or "active")
            if status == STATUS_FORGOTTEN:
                skipped += 1
                continue
            scope = self._parse_scope_key(
                str(
                    item.get("scope")
                    or f"{item.get('scope_type') or 'global'}:{item.get('scope_id') or '*'}"
                )
            )
            tags = item.get("tags")
            if isinstance(tags, str):
                try:
                    tags = json.loads(tags)
                except (TypeError, ValueError):
                    tags = [
                        part.strip() for part in tags.replace("，", ",").split(",") if part.strip()
                    ]
            try:
                importance = float(item.get("importance") or 0.5)
            except (TypeError, ValueError):
                importance = 0.5
            try:
                confidence = float(item.get("confidence") or 0.8)
            except (TypeError, ValueError):
                confidence = 0.8
            try:
                await memory.remember_text(
                    scope,
                    content,
                    kind=str(item.get("kind") or "fact"),
                    importance=max(0.0, min(1.0, importance)),
                    confidence=max(0.0, min(1.0, confidence)),
                    source=str(item.get("source") or "manual"),
                    tags=tags if isinstance(tags, list) else None,
                    status=status,
                    identity=MemoryIdentity(
                        sender_id=str(item.get("sender_id") or ""),
                        sender_name=str(item.get("sender_name") or ""),
                        origin_umo=str(item.get("origin_umo") or ""),
                    ),
                    # 保留原始时间线：不回填的话，导入的历史记忆会全部显示成导入时刻
                    created_at=_optional_float(item.get("created_at")),
                    updated_at=_optional_float(item.get("updated_at")),
                    last_access_at=_optional_float(item.get("last_access_at")),
                    access_count=_optional_int(item.get("access_count")),
                )
            except Exception as exc:  # 单条坏数据不应中断整批导入
                skipped += 1
                if len(skipped_items) < 20:
                    skipped_items.append(f"第 {index} 条：{safe_detail(exc)}")
                continue
            imported += 1
        return {
            "ok": True,
            "imported": imported,
            "skipped": skipped,
            "skipped_items": skipped_items,
        }

    # ------------------------------------------------------------------ #
    # 身份诊断与作用域迁移（跨会话识别用户的两件配套工具）
    # ------------------------------------------------------------------ #

    async def panel_identity_report(self) -> dict[str, Any]:
        """身份观测报告：谁在哪个会话说过话，以及平台标识是否稳定。"""
        memory = self.memory
        if memory is None:
            return {
                "items": [],
                "total": 0,
                "analysis": {"verdict": "empty", "hint": "记忆服务未就绪"},
                "strategy": DEFAULT_IDENTITY_STRATEGY,
                "scope_type": "",
                "tracking": False,
            }
        report = await memory.identity_observations(limit=200)
        config = self._memory_config
        report["strategy"] = config.identity_strategy if config else DEFAULT_IDENTITY_STRATEGY
        report["scope_type"] = config.default_scope.value if config else "session"
        report["tracking"] = self._identity_tracking_enabled()
        return report

    async def panel_identity_clear(self) -> dict[str, Any]:
        """清空身份观测（用户换平台或想重新取样时用）。"""
        memory = self.memory
        if memory is None:
            return {"ok": False, "message": "记忆服务未就绪"}
        removed = await memory.clear_identity_observations()
        return {"ok": True, "removed": removed, "message": f"已清空 {removed} 条身份观测"}

    async def panel_scope_report(self) -> dict[str, Any]:
        """作用域分布 + 当前作用域策略（迁移前必看）。"""
        memory = self.memory
        if memory is None:
            return {"types": {}, "scopes": [], "strategy": DEFAULT_IDENTITY_STRATEGY}
        data = await memory.scope_distribution(limit=50)
        config = self._memory_config
        data["strategy"] = config.identity_strategy if config else DEFAULT_IDENTITY_STRATEGY
        data["scope_type"] = config.default_scope.value if config else "session"
        data["targets"] = list(SCOPE_MIGRATION_TARGETS)
        return data

    async def panel_scope_migrate(self, payload: dict[str, Any]) -> dict[str, Any]:
        """作用域迁移：``dry_run`` 只预览，落库前自动做一次数据库备份。

        支持的目标：``user``（按发送者归属）/ ``global``（整体提升）/
        ``archive``（只归档）/ ``user_else_archive``（能归属的归用户，其余归档）。
        """
        memory = self._memory_or_error()
        to = str(payload.get("to") or "").strip().lower()
        if to not in SCOPE_MIGRATION_TARGETS:
            return {"ok": False, "message": f"不支持的目标：{to or '(空)'}"}
        from_scope = str(payload.get("from_scope_type") or "session").strip()
        dry_run = payload.get("dry_run", True) is not False
        only_attributed = payload.get("only_attributed", True) is not False

        stats = await memory.migrate_scope(
            to=to,
            from_scope_type=from_scope,
            only_attributed=only_attributed,
            dry_run=dry_run,
        )
        result: dict[str, Any] = {
            "ok": True,
            "to": to,
            "from_scope_type": from_scope,
            "dry_run": dry_run,
            **stats,
        }
        if dry_run:
            result["message"] = (
                f"预览：符合条件 {stats.get('matched', 0)} 条（其中带身份 {stats.get('attributed', 0)} 条）——"
                f"将归属用户 {stats.get('moved', 0)} 条、归档 {stats.get('archived', 0)} 条、"
                f"跳过 {stats.get('skipped', 0)} 条；点「执行迁移」后才会真正写入。"
            )
            return result

        # 真实写入前先留一份库备份：作用域迁移是批量 UPDATE，必须可回滚。
        backup_path = await self._backup_database_file()
        result["backup"] = str(backup_path) if backup_path else ""

        # 记忆迁移完成后，配套迁移现实桥记录与图谱。
        # 注意：这两张表都没有发送者字段，无法像记忆那样逐条归属到用户，
        # 因此只在「整体提升为 global」时同步搬迁；其余目标会在结果里说明。
        if to == "global" and from_scope:
            result["journals"] = await memory.migrate_journal_scope(
                scope_type=from_scope, to_scope_type="global", to_scope_id="*", dry_run=False
            )
            if self._graph_repo is not None:
                try:
                    result["graph"] = await self._graph_repo.migrate_scope(
                        scope_type=from_scope,
                        to_scope_type="global",
                        to_scope_id="*",
                        dry_run=False,
                    )
                except Exception as exc:  # 图谱迁移失败不影响记忆迁移结果
                    result["graph"] = {"error": safe_detail(exc)}
            # 时序图与图谱必须同批迁移：只搬图谱不搬 TKG，会让图扩展召回在
            # 新作用域里彻底空转（旧节点还挂在原作用域）。
            if self._tkg_service is not None:
                try:
                    result["tkg"] = await self._tkg_service.migrate_scope(
                        scope_type=from_scope,
                        to_scope_type="global",
                        to_scope_id="*",
                        dry_run=False,
                    )
                except Exception as exc:  # 时序图迁移失败不影响记忆迁移结果
                    result["tkg"] = {"error": safe_detail(exc)}
        elif to in {"user", "user_else_archive"}:
            result["note"] = (
                "现实桥记录、图谱与时序图没有发送者字段，无法按用户归属，本次未改动它们；"
                "如需一并收敛，可先选「整体提升为全局」或单独归档。"
            )

        await self._record_migration(result)
        result["message"] = (
            f"迁移完成：处理 {stats.get('matched', 0)} 条（归属用户 {stats.get('moved', 0)}，"
            f"归档 {stats.get('archived', 0)}）。"
        )
        return result

    async def _backup_database_file(self) -> Path | None:
        """迁移前的库文件备份（走在线快照，WAL 下也一致）。"""
        db = self._db
        if db is None or self._data_dir is None:
            return None

        stamp = time.strftime("%Y%m%d-%H%M%S")
        target = self._data_dir / f"{db.path.name}.pre-scope-migration-{stamp}"
        try:
            return await db.snapshot_to(target)
        except Exception as exc:
            self._warn("迁移前备份失败：%s", safe_detail(exc))
            return None

    async def _record_migration(self, payload: dict[str, Any]) -> None:
        """把迁移动作记进 kv_state，便于事后追溯「什么时候动过作用域」。"""
        if self._db is None:
            return
        try:
            await SqliteStateStore(self._db).set(
                "scope_migration:last",
                {
                    "at": time.time(),
                    "to": payload.get("to"),
                    "matched": payload.get("matched"),
                    "moved": payload.get("moved"),
                    "archived": payload.get("archived"),
                    "backup": payload.get("backup"),
                },
            )
        except Exception as exc:
            self._debug("迁移记录写入失败：%s", safe_detail(exc))

    # ------------------------------------------------------------------ #
    # 周记管理（面板）—— 参照 admin-diary-proxy 模式：面板可直接增/编/删/导入导出
    # ------------------------------------------------------------------ #

    @staticmethod
    def _parse_scope_key(key: str) -> MemoryScope:
        """把 ``global:*`` / ``user:123`` / ``group:456`` / ``session:umo`` 解析成作用域。"""
        from .spec.scopes import GLOBAL_SCOPE_ID, ScopeType

        raw = (key or "").strip()
        scope_type, _, scope_id = raw.partition(":")
        try:
            stype = ScopeType(scope_type.strip().lower())
        except ValueError:
            stype = ScopeType.GLOBAL
        if stype is ScopeType.GLOBAL:
            return MemoryScope(stype, GLOBAL_SCOPE_ID)
        return MemoryScope(stype, scope_id.strip() or GLOBAL_SCOPE_ID)

    def _journal_service_or_error(self) -> JournalService:
        service = self.journal
        if service is None:
            raise RuntimeError("现实桥服务未就绪")
        return service

    @staticmethod
    def _journal_entry_type(payload: dict[str, Any]) -> str | None:
        """从面板/导入载荷里取类型；``type`` 与 ``entry_type`` 两个键都接受。"""
        raw = payload.get("entry_type")
        if raw is None or str(raw).strip() == "":
            raw = payload.get("type")
        if raw is None or str(raw).strip() == "":
            return None
        return normalize_entry_type(raw)

    def _default_entry_type(self) -> str:
        """面板新增未选类型时的默认类型（配置项 ``journal.default_entry_type``）。"""
        config = self._journal_config
        return config.default_entry_type if config is not None else DEFAULT_ENTRY_TYPE

    async def panel_journal_add(self, payload: dict[str, Any]) -> dict[str, Any]:
        """面板写入现实记录（含记忆联动），与聊天 ``/sab journal`` 同一落库路径。

        标题留空时由服务层补「当天日期时间」；类型默认周记。
        """
        service = self._journal_service_or_error()
        content = str(payload.get("content") or "").strip()
        if not content:
            return {"ok": False, "message": "内容不能为空"}
        tags = payload.get("tags")
        if isinstance(tags, str):
            tags = [part.strip() for part in tags.replace("，", ",").split(",") if part.strip()]
        emotion = payload.get("emotion")
        event_time = payload.get("event_time")
        scope = self._parse_scope_key(str(payload.get("scope") or "global:*"))
        result = await service.add(
            scope,
            content,
            title=payload.get("title"),
            entry_type=self._journal_entry_type(payload) or self._default_entry_type(),
            tags=tags if isinstance(tags, list) else None,
            emotion=emotion,
            event_time=float(event_time) if event_time else None,
        )
        if result is None:
            return {"ok": False, "message": "写入失败（内容为空）"}
        return {"ok": True, **result}

    async def panel_journal_update(
        self, journal_id: int, payload: dict[str, Any]
    ) -> dict[str, Any]:
        """面板编辑记录：标题/类型缺省表示保持不变，与导入同构。"""
        service = self._journal_service_or_error()
        tags = payload.get("tags")
        if isinstance(tags, str):
            tags = [part.strip() for part in tags.replace("，", ",").split(",") if part.strip()]
        has_title = "title" in payload
        has_type = payload.get("entry_type") is not None or payload.get("type") is not None
        ok = await service.update(
            int(journal_id),
            content=str(payload.get("content") or ""),
            title=payload.get("title") if has_title else None,
            entry_type=self._journal_entry_type(payload) if has_type else None,
            tags=tags if isinstance(tags, list) else None,
            emotion=payload.get("emotion"),
        )
        return {"ok": bool(ok), "message": "已保存" if ok else "记录不存在或内容为空"}

    async def panel_journal_delete(self, journal_id: int) -> dict[str, Any]:
        service = self._journal_service_or_error()
        ok = await service.delete(int(journal_id))
        return {"ok": bool(ok), "message": "已删除" if ok else "记录不存在"}

    async def panel_journal_export(
        self,
        *,
        ids: list[int] | None = None,
        entry_type: str = "",
        keyword: str = "",
    ) -> list[dict[str, Any]]:
        """导出记录：``ids`` 非空为「导出所选」，否则按类型/关键词筛选导出。"""
        service = self._journal_service_or_error()
        return await service.export_items(ids=ids, entry_type=entry_type, keyword=keyword)

    async def panel_journal_export_selected(self, payload: dict[str, Any]) -> dict[str, Any]:
        """面板勾选导出：解析勾选集合（或「全选当前筛选」）后走同一导出路径。"""
        select_all = bool(payload.get("all"))
        entry_type = self._journal_entry_type(payload) or ""
        keyword = str(payload.get("keyword") or "").strip()
        raw_ids = payload.get("ids")
        ids: list[int] = []
        if not select_all:
            if not isinstance(raw_ids, (list, tuple)):
                return {"ok": False, "message": "缺少勾选列表 ids"}
            for item in raw_ids:
                try:
                    value = int(item)
                except (TypeError, ValueError):
                    continue
                if value > 0:
                    ids.append(value)
            if not ids:
                return {"ok": False, "message": "请先勾选要导出的记录"}
        items = await self.panel_journal_export(
            ids=ids or None,
            entry_type=entry_type,
            keyword=keyword,
        )
        return {
            "ok": True,
            "mode": "filter" if select_all else "ids",
            "count": len(items),
            "items": items,
        }

    async def panel_journal_types(self) -> dict[str, int]:
        """各类型条目数（面板筛选下拉计数）。"""
        service = self._journal_service_or_error()
        return await service.count_by_type()

    # ------------------------------------------------------------------ #
    # 待审批量处理（44 条 pending 只有落地了，学习结果才真正生效）
    # ------------------------------------------------------------------ #

    async def panel_review_batch(self, payload: dict[str, Any]) -> dict[str, Any]:
        """批量批准/驳回待审记录。

        ``ids`` 为空且 ``all=true`` 时按当前筛选（``origin`` / ``umo``）取全部待审，
        逐条复用单条审批逻辑，保证副作用（写入风格/术语、生成记忆）完全一致。
        """
        action = str(payload.get("action") or "").strip().lower()
        if action not in {"approve", "reject"}:
            return {"ok": False, "message": "action 必须是 approve 或 reject"}

        ids: list[int] = []
        raw_ids = payload.get("ids")
        if isinstance(raw_ids, (list, tuple)):
            for item in raw_ids:
                try:
                    value = int(item)
                except (TypeError, ValueError):
                    continue
                if value > 0:
                    ids.append(value)

        if not ids:
            try:
                rows = await self._pending_review_rows(payload)
            except Exception as exc:
                return {"ok": False, "message": f"读取待审队列失败：{safe_detail(exc)}"}
            ids = [int(row["id"]) for row in rows]
        if not ids:
            return {"ok": False, "message": "当前筛选下没有待审记录"}

        done, failed = 0, 0
        for review_id in ids[:1000]:
            try:
                if action == "approve":
                    handled, _ = await self.approve_review(review_id)
                else:
                    handled = await self.reject_review(review_id)
            except Exception as exc:
                self._warn("批量处理待审 #%s 失败：%s", review_id, safe_detail(exc))
                failed += 1
                continue
            if handled:
                done += 1
            else:
                failed += 1
        verb = "批准" if action == "approve" else "驳回"
        return {
            "ok": True,
            "action": action,
            "handled": done,
            "failed": failed,
            "message": f"已{verb} {done} 条" + (f"，{failed} 条未处理" if failed else ""),
        }

    async def _pending_review_rows(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        """按面板筛选条件取待审行（供批量处理用）。"""
        origin = str(payload.get("origin") or "").strip()
        umo = str(payload.get("umo") or "").strip()
        if umo:
            scope = MemoryScope.for_session(umo)
            return await self.pending_reviews(scope, limit=1000, offset=0, origin=origin)
        return await self.pending_reviews_all(limit=1000, offset=0, origin=origin)

    # ------------------------------------------------------------------ #
    # 备份导出（配置 + 数据库 + 各类数据 → zip）
    # ------------------------------------------------------------------ #

    @property
    def backup(self) -> BackupService | None:
        return self._backup_service

    def _backup_or_error(self) -> BackupService:
        service = self._backup_service
        if service is None:
            raise RuntimeError("备份服务未就绪")
        return service

    async def panel_backup_build(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        """生成备份包并返回可下载信息。"""
        service = self._backup_or_error()
        options = payload or {}
        artifact = await service.build(
            include_config=options.get("include_config", True) is not False,
            include_database=options.get("include_database", True) is not False,
            include_data=options.get("include_data", True) is not False,
            notes=str(options.get("notes") or ""),
        )
        return {"ok": True, **artifact.as_dict(), "message": f"已生成备份包：{artifact.filename}"}

    async def panel_backup_list(self) -> dict[str, Any]:
        """列出历史备份包与本次备份会覆盖的范围。"""
        service = self._backup_service
        if service is None:
            return {"items": [], "tables": [], "excluded": {}, "views": [], "dir": ""}
        return {
            "items": service.list_backups(limit=20),
            "tables": list(service.tables),
            "excluded": dict(BACKUP_EXCLUDED_TABLES),
            "views": service.view_names(),
            "dir": str(service.backup_dir),
            "keep": service.keep,
        }

    async def panel_backup_import(
        self, raw: bytes, *, mode: str = RESTORE_MERGE, dry_run: bool = False
    ) -> dict[str, Any]:
        """从全局备份包恢复。

        两种模式：

        - ``merge``（默认）：逐表 ``INSERT OR REPLACE``，备份优先——备份里有的行一定恢复，
          备份之后新产生的数据不受影响；
        - ``replace``：逐表「先清后灌」，恢复后与备份逐表一致（备份里没有的行必然不存在）。

        执行顺序（不可颠倒，见 SPEC 21.6）：**数据库快照 → 逐表写入（单事务，整体原子）
        → 重建关键词索引**。快照先于任何 DELETE 落盘；写入失败整体回滚并向用户报告快照路径；
        索引只重建关键词，向量表随包回灌、不重跑嵌入接口。
        """
        service = self._backup_service
        if service is None:
            return {"ok": False, "message": "备份服务未就绪"}
        selected = normalize_mode(mode)

        try:
            manifest = service.read_manifest(raw)
        except Exception as exc:
            return {"ok": False, "message": f"备份包不可用：{safe_detail(exc)}"}

        try:
            preview = await service.restore(raw, dry_run=True, mode=selected)
        except Exception as exc:
            return {"ok": False, "message": f"备份包不可用：{safe_detail(exc)}"}

        result: dict[str, Any] = {
            "ok": True,
            "mode": selected,
            "manifest": manifest,
            "planned": preview.tables,
            "planned_rows": preview.rows_written,
            "existing": preview.existing,
            "estimated_deleted": preview.estimated_deleted,
            "estimated_deleted_total": sum(preview.estimated_deleted.values()),
            "warnings": list(preview.notes),
        }
        backup_schema = int(manifest.get("schema_version") or 0)
        if backup_schema > CURRENT_VERSION:
            result["warnings"].append(
                f"备份包的 schema 版本(v{backup_schema})高于当前插件(v{CURRENT_VERSION})："
                "本版本不认识的字段无法恢复，建议先升级插件再恢复"
            )

        # 旧格式（format 1）包没有 tables/：走按视图恢复 + 整库恢复引导
        if preview.rows_written == 0 and preview.legacy_views:
            if dry_run:
                result["legacy"] = True
                result["planned_rows"] = sum(len(items) for items in preview.legacy_views.values())
                result["message"] = "旧格式包预览：将按视图恢复记忆 / 现实桥 / 每周总结"
                return result
            return await self._restore_legacy_backup(raw, preview, result)
        if preview.rows_written == 0:
            result["ok"] = False
            result["message"] = (
                "备份包里没有可恢复的数据"
                "（既没有 tables/ 全表导出，也没有可用的 data/ 视图或数据库快照）"
            )
            return result
        if dry_run:
            # 预览与真实执行返回同一套字段（tables / rows_written），
            # 面板才能用同一段渲染逻辑展示「将写入 N 行 / 预计删除 M 行」
            result["tables"] = dict(preview.tables)
            result["rows_written"] = preview.rows_written
            result["message"] = (
                f"{'完全覆盖' if selected == RESTORE_REPLACE else '合并'}预览："
                f"将写入 {preview.rows_written} 行 / {len(preview.tables)} 张表"
                + (
                    f"，预计删除约 {result['estimated_deleted_total']} 行（估计值）"
                    if selected == RESTORE_REPLACE
                    else ""
                )
            )
            return result

        # 1) 快照先于任何 DELETE 落盘
        snapshot = await self._backup_database_file()
        result["backup"] = str(snapshot) if snapshot else ""

        # 2) 逐表写入（单事务，整体原子）
        try:
            outcome = await service.restore(raw, dry_run=False, mode=selected)
        except Exception as exc:
            self._warn("备份恢复失败：%s", safe_detail(exc))
            return {
                "ok": False,
                "mode": selected,
                "message": f"恢复失败：{safe_detail(exc)}",
                "backup": result["backup"],
                "hint": (
                    "本次恢复已整体回滚，数据保持恢复前状态；"
                    f"如需整库回退可用快照：{result['backup'] or '（未生成，请检查数据目录权限）'}"
                ),
            }
        result["tables"] = outcome.tables
        result["rows_written"] = outcome.rows_written
        result["warnings"] = [*result["warnings"], *outcome.notes]

        # 3) 索引：覆盖模式必须先清空 FTS（旧 token 会挂到同 id 的新行上），只重建关键词
        reindex_note = ""
        if self._memory_service is not None:
            try:
                stats = await self._memory_service.reindex_keywords(
                    clear=selected == RESTORE_REPLACE
                )
                cleared = int(stats.get("cleared") or 0)
                reindex_note = f"关键词索引重建 {stats.get('indexed', 0)} 条" + (
                    f"（先清空 {cleared} 条旧索引）" if cleared else ""
                )
            except Exception as exc:
                self._warn("恢复后重建关键词索引失败：%s", safe_detail(exc))
                reindex_note = "关键词索引重建失败（可用「重建检索索引」重试）"
        result["reindex"] = reindex_note

        result["config"] = await self._restore_config_from_backup(raw)
        result["database"] = await self._stash_database_from_backup(raw)
        result["can_replace_database"] = bool(str(result["database"].get("saved_to") or "").strip())

        verb = "完全覆盖" if selected == RESTORE_REPLACE else "逐表合并"
        parts = [f"{verb}恢复 {outcome.rows_written} 行 / {len(outcome.tables)} 张表"]
        if result["config"].get("ok"):
            parts.append("配置已热应用")
        if reindex_note:
            parts.append(reindex_note)
        tail = "备份里没有的行已删除" if selected == RESTORE_REPLACE else "备份之后的新数据未受影响"
        result["message"] = "导入完成：" + "，".join(parts) + f"（{tail}）"
        self._info("全局备份恢复完成：%s", result["message"])
        return result

    async def panel_backup_replace_database(self, source: str) -> dict[str, Any]:
        """整库恢复：用快照文件替换当前数据库（唯一能连 kv_state 等非导出表一起还原的方式）。

        只接受**由本插件自己落在 backups/ 下的快照**（``restored-*.db``），避免把任意路径
        交给接口变成文件覆盖漏洞。流程与失败回滚由 ``Database.replace_file_from`` 保证。
        """
        db = self._db
        service = self._backup_service
        if db is None or service is None or self._data_dir is None:
            return {"ok": False, "message": "数据库或备份服务未就绪"}

        candidate = self._resolve_snapshot_path(source)
        if candidate is None:
            return {"ok": False, "message": "只允许使用备份目录下的快照文件（restored-*.db）"}

        try:
            info = await db.replace_file_from(candidate)
        except Exception as exc:
            self._warn("整库恢复失败：%s", safe_detail(exc))
            return {
                "ok": False,
                "message": f"整库恢复失败：{safe_detail(exc)}",
                "backup": "",
            }
        self._info("整库恢复完成：%s", info)
        # 快照保留在 backups/ 下（用户可能还要再恢复一次）；磁盘增长由
        # _stash_database_from_backup 的「只保留最近 3 份」控制。
        return {
            "ok": True,
            "restored_from": info.get("restored_from", ""),
            "backup": info.get("backup", ""),
            "schema_version": info.get("schema_version"),
            "message": (
                "整库恢复完成：已用快照覆盖当前数据库并重新连接、跑完迁移。"
                "原库已另存为 pre-restore 备份，如发现不对可整库回退。"
            ),
        }

    def _resolve_snapshot_path(self, source: str) -> Path | None:
        """校验快照路径：必须落在 ``backups/`` 目录内且是 ``.db`` 文件。"""
        service = self._backup_service
        if service is None or self._data_dir is None:
            return None
        raw = str(source or "").strip()
        if not raw:
            # 未指定时取最近一次导入落盘的快照
            candidates = sorted(
                service.backup_dir.glob("restored-*.db"),
                key=lambda item: item.stat().st_mtime,
                reverse=True,
            )
            return candidates[0] if candidates else None
        candidate = Path(raw)
        try:
            resolved = candidate.resolve()
            root = service.backup_dir.resolve()
        except OSError:
            return None
        if resolved.parent != root or resolved.suffix != ".db" or not resolved.is_file():
            return None
        return resolved

    async def _restore_legacy_backup(
        self, raw: bytes, preview: Any, result: dict[str, Any]
    ) -> dict[str, Any]:
        """旧格式（format 1）备份包：按 ``data/*.json`` 尽力恢复。

        旧包是按类挑着导的（记忆 / 现实桥 / 每周总结有导入管线，其余只有可读视图），
        因此这里只回灌这三类，并把「剩下的请用包内数据库快照整库恢复」说清楚——
        不假装整包恢复成功。
        """
        snapshot = await self._backup_database_file()
        result["backup"] = str(snapshot) if snapshot else ""
        result["legacy"] = True

        handlers: dict[str, Any] = {
            "memories": self.panel_memory_import,
            "journals": self.panel_journal_import,
            "weeklies": self.panel_weekly_import,
        }
        imported: dict[str, Any] = {}
        rows = 0
        for key, items in preview.legacy_views.items():
            handler = handlers.get(key)
            if handler is None:
                continue
            try:
                outcome = await handler(items)
            except Exception as exc:
                imported[key] = {"ok": False, "message": safe_detail(exc)}
                continue
            imported[key] = {"ok": True, **outcome}
            rows += int(outcome.get("imported") or 0)
        result["tables"] = imported
        result["rows_written"] = rows
        result["warnings"] = [*result["warnings"], *preview.notes]

        reindex_note = ""
        if self._memory_service is not None:
            try:
                stats = await self._memory_service.reindex_keywords()
                reindex_note = f"关键词索引重建 {stats.get('indexed', 0)} 条"
            except Exception as exc:
                self._warn("恢复后重建关键词索引失败：%s", safe_detail(exc))
        result["reindex"] = reindex_note
        result["config"] = await self._restore_config_from_backup(raw)
        result["database"] = await self._stash_database_from_backup(raw)

        head = f"导入完成（旧格式 format 1 包）：按视图恢复 {rows} 条" + (
            "，配置已热应用" if result["config"].get("ok") else ""
        )
        snapshot_ready = bool(str(result["database"].get("saved_to") or "").strip())
        if snapshot_ready:
            # 有库快照：包内数据本身没导出风格/图谱/待审，但整库替换能把它们一起还原
            result["can_replace_database"] = True
            result["message"] = (
                head + "。该备份未导出风格 / 图谱 / 待审等表；包内**有**数据库快照，"
                "完整恢复请用「整库恢复」（用快照替换当前数据库，含这些未导出的表与运行态）"
            )
        else:
            result["can_replace_database"] = False
            result["message"] = (
                head + "。该备份未导出风格 / 图谱 / 待审等表，且包内无数据库快照，"
                "这些数据无法从此备份恢复；请用新版重新导出一份全量备份（format 2）"
            )
        self._info("旧格式备份包恢复完成：%s", result["message"])
        return result

    async def _restore_config_from_backup(self, raw: bytes) -> dict[str, Any]:
        """从包内 ``config/plugin_config.json`` 恢复配置（Schema 校验后热应用）。"""
        import io
        import zipfile

        if self._backup_service is None:
            return {"ok": False, "message": "备份服务未就绪"}
        entry = "config/plugin_config.json"
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                if entry not in set(archive.namelist()):
                    return {"ok": False, "message": "备份包内没有配置"}
                payload = json.loads(archive.read(entry).decode("utf-8"))
        except (ValueError, UnicodeDecodeError, zipfile.BadZipFile) as exc:
            return {"ok": False, "message": f"配置解析失败：{safe_detail(exc)}"}
        if isinstance(payload, dict) and isinstance(payload.get("config"), dict):
            payload = payload["config"]  # 兼容 config_export 的完整信封
        try:
            return await self.config_import(payload)
        except Exception as exc:  # 配置导入失败不应阻断数据恢复
            self._warn("备份包配置导入失败：%s", safe_detail(exc))
            return {"ok": False, "message": f"配置导入失败：{safe_detail(exc)}"}

    async def _stash_database_from_backup(self, raw: bytes) -> dict[str, Any]:
        """把包内数据库另存到 ``backups/``，供停用插件后手动整库替换。"""
        import io
        import zipfile

        service = self._backup_service
        if service is None or self._data_dir is None:
            return {"saved_to": "", "message": "数据目录未知，未保存数据库快照"}
        stamp = time.strftime("%Y%m%d-%H%M%S")
        target = self._data_dir / service.BACKUP_DIR_NAME / f"restored-{stamp}.db"
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                if service.DB_ENTRY not in set(archive.namelist()):
                    return {"saved_to": "", "message": "备份包内没有数据库快照"}
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(archive.read(service.DB_ENTRY))
        except (OSError, zipfile.BadZipFile) as exc:
            return {"saved_to": "", "message": f"数据库快照保存失败：{safe_detail(exc)}"}
        self._prune_restored_snapshots(target.parent)
        live = self._db.path.name if self._db is not None else "super_astrbot.db"
        return {
            "saved_to": str(target),
            "message": f"数据库快照已另存（未覆盖运行中的库）。整库恢复：停用插件 → 用它覆盖 {live} → 启用插件。",
        }

    @staticmethod
    def _prune_restored_snapshots(directory: Path, keep: int = 3) -> None:
        """只保留最近几份 ``restored-*.db``：每次导入都会落一份，不清理会无限涨盘。"""
        try:
            files = sorted(
                directory.glob("restored-*.db"),
                key=lambda item: item.stat().st_mtime,
                reverse=True,
            )
        except OSError:
            return
        for stale in files[max(1, keep) :]:
            try:
                stale.unlink()
            except OSError:
                continue

    async def panel_journal_import(self, items: list[dict[str, Any]]) -> dict[str, Any]:
        """导入记录：走同一写入路径（记录 + 记忆联动），保留标题、类型、时间与标签。"""
        service = self._journal_service_or_error()
        imported, skipped = 0, 0
        skipped_items: list[str] = []
        for index, item in enumerate(items[:10_000], start=1):
            if not isinstance(item, dict):
                skipped += 1
                continue
            content = str(item.get("content") or "").strip()
            if not content:
                skipped += 1
                continue
            scope = self._parse_scope_key(
                str(
                    item.get("scope")
                    or f"{item.get('scope_type') or 'global'}:{item.get('scope_id') or '*'}"
                )
            )
            tags = item.get("tags")
            if isinstance(tags, str):
                try:
                    tags = json.loads(tags)
                except (TypeError, ValueError):
                    tags = [
                        part.strip() for part in tags.replace("，", ",").split(",") if part.strip()
                    ]
            try:
                result = await service.add(
                    scope,
                    content,
                    title=item.get("title"),
                    entry_type=self._journal_entry_type(item),
                    tags=tags if isinstance(tags, list) else None,
                    emotion=item.get("emotion"),
                    event_time=_optional_float(item.get("event_time")),
                    created_at=_optional_float(item.get("created_at")),
                    identity=MemoryIdentity(
                        sender_id=str(item.get("sender_id") or ""),
                        sender_name=str(item.get("sender_name") or ""),
                        origin_umo=str(item.get("origin_umo") or ""),
                    ),
                )
            except Exception as exc:  # 单条坏数据（如 event_time 非数字）不中断整批
                skipped += 1
                if len(skipped_items) < 20:
                    skipped_items.append(f"第 {index} 条：{safe_detail(exc)}")
                continue
            if result is None:
                skipped += 1
            else:
                imported += 1
        return {
            "ok": True,
            "imported": imported,
            "skipped": skipped,
            "skipped_items": skipped_items,
        }

    # ------------------------------------------------------------------ #
    # 每周总结（周度洞察产出，独立于周记管理）
    # ------------------------------------------------------------------ #

    def _memory_or_error(self) -> MemoryService:
        service = self.memory
        if service is None:
            raise RuntimeError("记忆服务未就绪")
        return service

    async def weeklies_page(
        self, *, offset: int = 0, limit: int = 20, keyword: str = ""
    ) -> dict[str, Any]:
        memory = self._memory_or_error()
        items = await memory.list_weeklies(offset=offset, limit=limit, keyword=keyword)
        total = await memory.count_weeklies(keyword=keyword)
        return {
            "items": [
                {
                    "id": item.id,
                    "content": item.content,
                    "kind": item.kind,
                    "importance": item.importance,
                    "scope": f"{item.scope_type}:{item.scope_id}",
                    "created_at": item.created_at,
                }
                for item in items
            ],
            "total": total,
            "offset": offset,
            "limit": limit,
        }

    async def panel_weekly_delete(self, memory_id: int) -> dict[str, Any]:
        memory = self._memory_or_error()
        deleted = await memory.delete([int(memory_id)])
        return {"ok": deleted > 0, "message": "已删除" if deleted else "条目不存在"}

    async def panel_weekly_update(self, memory_id: int, content: str) -> dict[str, Any]:
        """面板编辑每周总结。

        每周总结就是 ``memories`` 里 ``source='weekly_reflection'`` 的行，
        因此与编辑记忆共用同一条写入路径（含索引重建），不另立分支。
        """
        memory = self._memory_or_error()
        ok = await memory.update_content(int(memory_id), content)
        return {"ok": ok, "message": "已保存" if ok else "记录不存在或内容为空"}

    async def panel_weekly_export(self) -> list[dict[str, Any]]:
        memory = self._memory_or_error()
        return await memory.export_weeklies()

    async def panel_weekly_import(self, items: list[dict[str, Any]]) -> dict[str, Any]:
        """导入每周总结：以 ``source=weekly_reflection`` 写回记忆，保留作用域/重要度/标签。"""
        memory = self._memory_or_error()
        imported, skipped = 0, 0
        for item in items[:10_000]:
            if not isinstance(item, dict):
                skipped += 1
                continue
            content = str(item.get("content") or "").strip()
            if not content:
                skipped += 1
                continue
            scope = self._parse_scope_key(str(item.get("scope") or "global:*"))
            tags = item.get("tags")
            if isinstance(tags, str):
                try:
                    tags = json.loads(tags)
                except (TypeError, ValueError):
                    tags = [
                        part.strip() for part in tags.replace("，", ",").split(",") if part.strip()
                    ]
            try:
                importance = float(item.get("importance") or 0.75)
            except (TypeError, ValueError):
                importance = 0.75
            await memory.remember_text(
                scope,
                content,
                kind=str(item.get("kind") or "insight"),
                importance=max(0.0, min(1.0, importance)),
                confidence=0.95,
                source=SOURCE_WEEKLY,
                tags=tags if isinstance(tags, list) else None,
                created_at=_optional_float(item.get("created_at")),
                updated_at=_optional_float(item.get("updated_at")),
            )
            imported += 1
        return {"ok": True, "imported": imported, "skipped": skipped}

    # 功能开关（控制台）
    # ------------------------------------------------------------------ #

    def feature_catalog(self) -> list[dict[str, Any]]:
        """列出全部功能及其状态，供控制台渲染开关。"""
        from .spec.capabilities import CAPABILITIES, as_bool, get_path

        try:
            settings_map = self.feature_setting_specs()
        except Exception as exc:  # noqa: BLE001 - 设置派生失败只降级为纯开关，不能拖垮功能清单
            from .spec.errors import safe_detail

            self._warn("功能设置清单派生失败，已降级为纯开关：%s", safe_detail(exc))
            settings_map = {}
        catalog: list[dict[str, Any]] = []
        for item in CAPABILITIES:
            runtime_blocked = self._capability_overrides.get(item.key) is False
            catalog.append(
                {
                    "key": item.key,
                    "title": item.title,
                    "domain": item.domain,
                    "description": item.description,
                    "enabled": bool(self._effective_capabilities.get(item.key)),
                    "configured": as_bool(
                        get_path(self._config, item.key, item.default), item.default
                    ),
                    "depends_on": list(item.depends_on),
                    "hot_reloadable": item.hot_reloadable,
                    "runtime_dependent": item.runtime_dependent,
                    "runtime_blocked": runtime_blocked,
                    "blocked_by": [
                        dep for dep in item.depends_on if not self._effective_capabilities.get(dep)
                    ],
                    "status": self._capability_status(
                        item.key, runtime_blocked, item.hot_reloadable
                    ),
                    "settings": settings_map.get(item.key, []),
                }
            )
        # 无开关分节（如 runtime）：以「设置组」目录项并入功能页，
        # 前端按 ``switchless`` 渲染——没有开关与状态徽标，只有可折叠设置面板。
        for section, title, section_desc in (
            (
                "runtime",
                "运行时与性能",
                "LLM 超时 / 并发 / 每日预算等运行参数；改动需重载插件后生效。",
            ),
        ):
            catalog.append(
                {
                    "key": f"{section}.settings",
                    "title": title,
                    "domain": section,
                    "description": section_desc,
                    "enabled": True,
                    "configured": True,
                    "depends_on": [],
                    "hot_reloadable": False,
                    "runtime_dependent": False,
                    "runtime_blocked": False,
                    "blocked_by": [],
                    "status": "ok",
                    "switchless": True,
                    "settings": settings_map.get(f"{section}.settings", []),
                }
            )
        return catalog

    def _schema_fields(self) -> dict[str, dict[str, Any]]:
        """摊平运行时 schema（``AstrBotConfig.schema``，含热注入的 options）。

        Returns:
            ``{点号路径: 字段声明}``；schema 不可用时返回空 dict（功能页退化为纯开关）。
        """
        schema = getattr(self._config, "schema", None)
        if not isinstance(schema, dict):
            return {}
        fields: dict[str, dict[str, Any]] = {}

        def walk(node: Any, prefix: str) -> None:
            for key, field in node.items():
                if not isinstance(field, dict) or "type" not in field:
                    continue
                path = f"{prefix}{key}"
                fields[path] = field
                if field.get("type") == "object":
                    walk(field.get("items") or {}, path + ".")

        walk(schema, "")
        return fields

    def feature_setting_specs(self) -> dict[str, list[dict[str, Any]]]:
        """把每个功能开关的「具体设置」归到该开关名下（与插件配置页同一份 schema）。

        归属规则：
        - 路径以 ``开关key + "_"`` 开头 → 归该开关（如 ``persona.style_*`` → ``persona.style``）；
        - 其余同分节的非开关项 → 归该分节的主能力（分节里第一个能力，通常是 ``*.enabled``）；
        - 无能力分节默认不进功能页（如 ``prompts`` 仍由插件配置页管理），
          但 ``_SETTINGS_ONLY_SECTIONS`` 中列出的分节（``runtime``）会以
          「``<分节>.settings`` 设置组」的形式进入功能页，由前端按无开关组渲染。

        每次实时读取配置值，因此官方配置页改动后，下一次拉取即反映（双向同步的读取向）。
        """
        from .spec.capabilities import CAPABILITIES, get_path

        fields = self._schema_fields()
        switches = {item.key for item in CAPABILITIES}
        primary: dict[str, str] = {}
        for item in CAPABILITIES:
            primary.setdefault(item.key.split(".")[0], item.key)

        result: dict[str, list[dict[str, Any]]] = {item.key: [] for item in CAPABILITIES}
        for path, field in fields.items():
            if path in switches or "." not in path:
                continue
            section = path.split(".", 1)[0]
            if section not in primary:
                if section in _SETTINGS_ONLY_SECTIONS:
                    # 无开关分节：归到「<分节>.settings」设置组（feature_catalog
                    # 为其合成目录项，前端渲染为不带开关的设置面板）。
                    result.setdefault(f"{section}.settings", []).append(
                        {
                            "key": path,
                            "type": field.get("type", "string"),
                            "default": field.get("default"),
                            "description": field.get("description", ""),
                            "hint": field.get("hint", ""),
                            "options": field.get("options"),
                            "labels": field.get("labels"),
                            "value": get_path(self._config, path, field.get("default")),
                        }
                    )
                continue
            target = next(
                (item.key for item in CAPABILITIES if path.startswith(item.key + "_")),
                None,
            )
            if target is None:
                target = primary[section]
            value = get_path(self._config, path, field.get("default"))
            result[target].append(
                {
                    "key": path,
                    "type": field.get("type", "string"),
                    "default": field.get("default"),
                    "description": field.get("description", ""),
                    "hint": field.get("hint", ""),
                    "options": field.get("options"),
                    "labels": field.get("labels"),
                    "value": value,
                }
            )
        return result

    async def set_feature_setting(self, key: str, value: Any) -> dict[str, Any]:
        """修改某个功能的具体设置：按 schema 类型收敛取值 → 写配置 → 落盘。

        只允许写入 ``feature_setting_specs`` 派生出来的白名单路径，防止任意路径注入。
        """
        from .spec.capabilities import (
            as_bool,
            as_float,
            as_int,
            as_str,
            set_path,
        )

        spec = next(
            (
                item
                for items in self.feature_setting_specs().values()
                for item in items
                if item["key"] == key
            ),
            None,
        )
        if spec is None:
            return {"ok": False, "message": f"未知配置项：{key}"}

        ftype = spec.get("type")
        if ftype == "bool":
            coerced = as_bool(value, as_bool(spec.get("default"), False))
        elif ftype == "int":
            coerced = as_int(value, as_int(spec.get("default"), 0))
        elif ftype == "float":
            coerced = as_float(value, as_float(spec.get("default"), 0.0))
        elif ftype == "string":
            coerced = as_str(value)
            options = spec.get("options")
            if options and coerced and coerced not in options:
                return {"ok": False, "message": "取值不在可选项中"}
        elif ftype == "list":
            if isinstance(value, str):
                coerced = [
                    part.strip()
                    for part in str(value).replace("，", ",").split(",")
                    if part.strip()
                ]
            elif isinstance(value, list):
                coerced = [str(item) for item in value]
            else:
                return {"ok": False, "message": "列表取值不合法"}
        else:
            return {"ok": False, "message": f"面板暂不支持编辑 {ftype} 类型"}

        if not set_path(self._config, key, coerced):
            return {"ok": False, "message": "写入配置失败（配置结构异常）"}

        persisted = await self._persist_config()
        # 热应用：融合域的数值设置（人格内省开关、衰减强度、共情温度…）在装配时读取，
        # 这里重建一次服务实例，保证「保存即生效」，与页面文案一致。
        try:
            self._forge_settings = self._read_forge_settings()
            self._fusion_settings = self._read_fusion_settings()
            if "empathy." in key and self._empathy_config is not None:
                self._empathy_config = EmpathyConfig.from_mapping(self._config)
            if "reply_gate." in key or "group." in key or "members." in key:
                # 群聊语义、回复门控与群友域（含 A 目标语感参数）都由存活服务持有；
                # 同步新配置使阈值、窗口、语感参数在功能页保存后立即生效。
                self.refresh_capabilities()
            self._sync_fusion_services()
        except Exception as exc:  # noqa: BLE001
            self._warn("设置热应用失败（下次重载后生效）：%s", safe_detail(exc))
        message = "已保存" + ("" if persisted else "；配置落盘失败，重启后可能回到原值")
        return {
            "ok": True,
            "key": key,
            "value": coerced,
            "persisted": persisted,
            "message": message,
        }

    def _capability_status(self, key: str, runtime_blocked: bool, hot: bool) -> str:
        if not hot:
            return "needs_reload"
        if runtime_blocked:
            return "runtime_unsupported"
        return "on" if self._effective_capabilities.get(key) else "off"

    async def set_capability(self, key: str, enabled: bool) -> dict[str, Any]:
        """切换功能开关：写配置 → 落盘 → 热应用。

        返回结构化结果（``ok`` / ``message`` / 最新状态），供控制台提示。
        """
        from .spec.capabilities import capability, set_path

        try:
            cap = capability(key)
        except KeyError:
            return {"ok": False, "message": f"未知功能：{key}"}

        if not cap.hot_reloadable:
            return {
                "ok": False,
                "needs_reload": True,
                "message": f"「{cap.title}」需要重载插件才能生效：请在插件配置页修改后重载。",
            }

        if enabled:
            blocked = [dep for dep in cap.depends_on if not self._effective_capabilities.get(dep)]
            if blocked:
                return {"ok": False, "message": "前置功能未开启：" + "、".join(blocked)}
            if cap.runtime_dependent and self._capability_overrides.get(cap.key) is False:
                return {
                    "ok": False,
                    "message": "运行环境不支持该功能（例如未配置嵌入模型提供商）",
                }

        if not set_path(self._config, key, bool(enabled)):
            return {"ok": False, "message": "写入配置失败（配置结构异常）"}

        persisted = await self._persist_config()
        effective = self.refresh_capabilities()
        actual = bool(effective.get(key))
        message = f"「{cap.title}」已{'开启' if actual else '关闭'}"
        if enabled and not actual:
            message += "（受前置条件或运行环境限制，实际未生效）"
        if not persisted:
            message += "；配置落盘失败，重启后可能回到原值"
        return {
            "ok": True,
            "key": key,
            "enabled": actual,
            "configured": bool(enabled),
            "persisted": persisted,
            "message": message,
        }

    async def _persist_config(self) -> bool:
        """把当前配置写入磁盘；普通 dict（测试 / 降级）时返回 False。"""
        async_saver = getattr(self._config, "save_config_async", None)
        if callable(async_saver):
            try:
                return bool(await async_saver())
            except Exception as exc:
                self._warn("保存配置失败：%s", safe_detail(exc))
                return False
        sync_saver = getattr(self._config, "save_config", None)
        if callable(sync_saver):
            try:
                await asyncio.to_thread(sync_saver)
                return True
            except Exception as exc:
                self._warn("保存配置失败：%s", safe_detail(exc))
                return False
        return False

    async def _setup_storage(self) -> bool:
        if not self._needs_storage():
            self._info("所有依赖持久层的功能均未启用，跳过持久层初始化。")
            return False

        data_dir = self._data_dir or self._resolve_data_dir()
        if data_dir is None:
            self._error("解析数据目录失败，持久化能力不可用。")
            return False
        self._data_dir = data_dir

        db = Database(data_dir / _DB_FILENAME, logger=self._logger)
        try:
            await db.connect()
        except StorageError as exc:
            self._error("数据库初始化失败，持久化能力不可用：%s", safe_detail(exc))
            return False

        self._db = db
        self._state_store = SqliteStateStore(db)
        self._memories = MemoryRepository(db)
        self._journals_repo = JournalRepository(db)
        self._identities_repo = IdentityRepository(db)
        self._reflections_repo = ReflectionRepository(db)
        self._reviews_repo = ReviewRepository(db)
        self._style_repo = StyleRepository(db)
        self._jargon_repo = JargonRepository(db)
        self._affinity_repo = AffinityRepository(db)
        self._graph_repo = GraphRepository(db)
        self._metrics_repo = MetricSeriesRepository(db)
        self._member_utterances = MemberUtteranceRepository(db)
        self._member_styles = MemberStyleProfileRepository(db)
        self._info("数据库就绪（schema v%s，FTS=%s）", CURRENT_VERSION, db.fts_available)
        return True

    def _setup_trace(self) -> None:
        """按配置启动 JSONL 追踪导出；关闭时不产生任何 IO。"""
        from .spec.capabilities import get_path

        if not bool(get_path(self._config, "trace.enabled", False)):
            return
        if self._data_dir is None:
            return
        try:
            raw_dir = str(get_path(self._config, "trace.dir", "") or "").strip()
            directory = Path(raw_dir) if raw_dir else self._data_dir / "trace"
            retention = max(1, int(get_path(self._config, "trace.retention_days", 3) or 3))
            log_level = str(get_path(self._config, "trace.log_level", "debug") or "debug").lower()
            if log_level not in ("debug", "info", "off"):
                log_level = "debug"
            self._trace_log_level = log_level
            self._trace_sink = TraceSink(
                directory,
                retention_days=retention,
                max_payload_chars=int(
                    get_path(self._config, "trace.max_payload_chars", 4000) or 4000
                ),
                redact=bool(get_path(self._config, "trace.redact", True)),
                logger=self._logger,
            )
            self._trace_sink.start()
            self._info("运行追踪已开启：%s（保留 %s 天）", directory, retention)
        except Exception as exc:  # noqa: BLE001 - 追踪是旁路，失败不影响对话
            self._warn("运行追踪初始化失败（不影响对话）：%s", safe_detail(exc))
            self._trace_sink = None

    def _trace(
        self,
        stage: str,
        *,
        status: str = "ok",
        duration_ms: float = 0.0,
        summary: str = "",
        payload: Any = None,
        trace_id: str | None = None,
        umo: str | None = None,
    ) -> None:
        """写一条追踪事件；未开启或异常时静默跳过。"""
        sink = self._trace_sink
        if sink is None:
            return
        try:
            ctx_id, ctx_umo = current_trace()
            sink.emit(
                stage,
                trace_id=trace_id or ctx_id,
                umo=umo or ctx_umo,
                status=status,
                duration_ms=duration_ms,
                summary=summary,
                payload=payload,
            )
        except Exception:  # pragma: no cover - 旁路绝不能打断业务
            pass

    _LOG_LEVEL_ORDER = {"debug": 0, "info": 1, "warn": 2, "error": 3}

    def _trace_log(self, level: str, message: str, *args: Any) -> None:
        """把运行日志镜像进追踪导出（stage=log.*），级别由 trace.log_level 控制。

        debug 档不受 ``basic.debug_log`` 限制：追踪窗口要的是「完全输出」，
        控制台日志的级别策略与此独立。写盘失败静默期内 sink 会自行丢弃 log.*，
        因此这里无需感知失败状态。
        """
        sink = self._trace_sink
        if sink is None:
            return
        if self._LOG_LEVEL_ORDER.get(level, 0) < self._LOG_LEVEL_ORDER.get(
            self._trace_log_level, 0
        ):
            return
        try:
            text = message % args if args else message
        except Exception:  # 参数与占位符不匹配时保底输出原模板
            text = message
        try:
            trace_id, umo = current_trace()
            sink.emit(
                f"log.{level}",
                trace_id=trace_id,
                umo=umo,
                status="error" if level == "error" else ("warn" if level == "warn" else "ok"),
                summary=text[:500],
                payload={"message": text},
            )
        except Exception:  # pragma: no cover - 镜像绝不影响业务
            pass

    async def _setup_harness(self) -> bool:
        from .spec.capabilities import get_path

        timeout = 45.0
        try:
            timeout = float(get_path(self._config, "runtime.llm_timeout_seconds", 45) or 45)
        except (TypeError, ValueError):
            timeout = 45.0

        try:
            self._budget = LLMBudget(
                daily_limit=int(get_path(self._config, "runtime.daily_llm_budget", 0) or 0),
                max_concurrent=int(get_path(self._config, "runtime.max_concurrent_llm", 2) or 2),
                logger=self._logger,
            )
            self._harness = create_harness(
                self._star,
                self._context,
                self._config,
                budget=self._budget,
                llm_timeout=timeout,
                embedding_provider_id=str(
                    get_path(self._config, "memory.embedding_provider_id", "") or ""
                ),
                rerank_provider_id=str(
                    get_path(self._config, "memory.rerank_provider_id", "") or ""
                ),
                llm_observer=self._on_llm_call,
            )
        except Exception as exc:  # Harness 失败则整体不可用
            self._error("Harness 初始化失败：%s", safe_detail(exc))
            return False

        self._info("Harness 就绪：%s", self._harness.describe())
        return True

    def _build_backup_service(self) -> BackupService:
        """装配备份服务：数据走「全表导出」，面板已有的导出视图作为可读副本一并打包。

        职责划分：**表导出**（完整字段，恢复读它）由 ``Database`` 提供；**视图**
        （语义化 JSON，供人看与跨插件同步）复用面板已有的导出方法，避免另写一套 SQL
        造成两处漂移。
        """
        data_dir = self._data_dir
        assert data_dir is not None

        async def _persona() -> dict[str, Any]:
            service = self.persona_service
            if service is None:
                return {}
            snapshot = service.snapshot()
            limit = 500
            return {
                "enabled": snapshot,
                "style": await service.all_style_patterns(limit=limit),
                "jargon": await service.all_jargons(limit=limit),
                "affinity": await service.all_affinity(limit=limit),
            }

        async def _graph() -> dict[str, Any]:
            service = self.graph_service
            if service is None:
                return {}
            data = await service.snapshot(limit_nodes=1000, limit_edges=2000)
            data["stats"] = await service.stats()
            return data

        async def _reviews() -> list[dict[str, Any]]:
            return await self.pending_reviews_all(limit=5000)

        async def _identities() -> dict[str, Any]:
            memory = self.memory
            if memory is None:
                return {}
            return await memory.identity_observations(limit=1000)

        views: dict[str, Any] = {
            "memories": self.panel_memory_export,
            "journals": self.panel_journal_export,
            "weeklies": self.panel_weekly_export,
            "reviews": _reviews,
            "identities": _identities,
            "persona": _persona,
            "graph": _graph,
        }
        return BackupService(
            data_dir=data_dir,
            db=self._db,
            views=views,
            config_provider=self.config_export,
            plugin_version=str(__version__ or ""),
            schema_version=CURRENT_VERSION,
            logger=self._logger,
        )

    def _setup_services(self) -> None:
        assert self._db is not None and self._harness is not None
        assert self._memory_config is not None and self._journal_config is not None
        assert self._reflection_config is not None
        assert self._memories is not None and self._journals_repo is not None
        assert self._reflections_repo is not None and self._reviews_repo is not None

        poll_ms = 50
        try:
            from .spec.capabilities import get_path

            poll_ms = int(get_path(self._config, "runtime.task_stop_poll_ms", 50) or 50)
        except (TypeError, ValueError):
            poll_ms = 50

        self._scope = TaskScope(
            "super-astrbot", poll_interval=max(0.01, poll_ms / 1000.0), logger=self._logger
        )
        assert self._state_store is not None
        self._scheduler = Scheduler(
            self._scope, store=self._state_store, logger=self._logger, observer=self._on_job
        )
        self._gate = ConcurrencyGate(logger=self._logger)

        # --- 检索路（分层自适应） ---
        routes: list[Any] = []
        if self._memory_config.fts_enabled:
            routes.append(KeywordRetriever(self._memories, logger=self._logger))
        if self._memory_config.vector_enabled:
            routes.append(
                VectorRetriever(
                    self._harness.embedding,
                    VectorRepository(self._db),
                    max_scan=self._memory_config.vector_max_scan,
                    epa_boost=(
                        self._memory_config.rivermemo_epa_boost
                        if self._enabled("rivermemo.enabled")
                        else 0.0
                    ),
                    residual_boost=(
                        self._memory_config.rivermemo_residual_boost
                        if self._enabled("rivermemo.enabled")
                        else 0.0
                    ),
                )
            )

        retrieval_config = self._memory_config.retrieval_config()
        retriever = HybridRetriever(
            routes=routes,
            memories=self._memories,
            config=retrieval_config,
            reranker=Reranker(
                config=retrieval_config.rerank,
                gateway=self._harness.rerank,
                observer=self._on_rerank,
                logger=self._logger,
            ),
            logger=self._logger,
        )
        # 保存引用：功能开关热切换时需要增删检索路
        self._retriever = retriever
        # 图谱服务先于记忆生命周期创建：生命周期只依赖 GraphIndexer 协议，
        # 由这里注入具体实现，memory 域因此无需 import graph 域。
        assert self._graph_repo is not None
        assert self._graph_config is not None
        self._graph_service = GraphService(
            config=self._graph_config,
            entities=self._graph_repo,
            llm=self._harness.llm,
            observer=self._on_graph_indexed,
            logger=self._logger,
        )

        lifecycle = MemoryLifecycle(
            db=self._db,
            memories=self._memories,
            vectors=VectorRepository(self._db),
            embedding=self._harness.embedding,
            config=self._memory_config,
            graph_indexer=self._graph_service,
            logger=self._logger,
        )

        self._memory_service = MemoryService(
            config=self._memory_config,
            lifecycle=lifecycle,
            retriever=retriever,
            memories=self._memories,
            journals=self._journals_repo,
            injector=self._harness.injector,
            embedding=self._harness.embedding,
            identities=self._identities_repo,
            logger=self._logger,
        )
        # 写入重试队列：采集/反思写库失败按退避重试并在 write_ops 留痕。
        self._memory_service.write_queue = WriteRetryQueue(self._db, self._logger)
        self._journal_service = JournalService(
            config=self._journal_config,
            journals=self._journals_repo,
            memory_service=self._memory_service,
            logger=self._logger,
        )
        self._backup_service = self._build_backup_service()
        self._reflection_service = ReflectionService(
            config=self._reflection_config,
            memory_service=self._memory_service,
            journals=self._journal_service,
            reflections=self._reflections_repo,
            reviews=self._reviews_repo,
            llm=self._harness.llm,
            logger=self._logger,
        )
        # 记忆整合与反思共用同一个记忆门面与 LLM 网关；默认关闭（见 consolidation.enabled）。
        self._consolidation_service = ConsolidationService(
            config=self._consolidation_config,
            memory_service=self._memory_service,
            llm=self._harness.llm,
            logger=self._logger,
        )
        assert self._context_config is not None
        self._context_governor = ContextGovernor(
            config=self._context_config,
            llm=self._harness.llm,
            store=self._state_store,
            logger=self._logger,
        )

        assert self._group_config is not None
        self._group_service = GroupChatService(config=self._group_config)

        assert self._reply_gate_config is not None
        self._reply_gate = ReplyGate(config=self._reply_gate_config)

        assert self._proactive_config is not None
        self._proactive_service = ProactiveService(
            config=self._proactive_config,
            host=self._harness.host,
            llm=self._harness.llm,
            materials=MemoryMaterialSource(memory=self._memory_service, logger=self._logger),
            store=self._state_store,
            logger=self._logger,
        )

        assert self._persona_config is not None
        assert self._style_repo is not None and self._jargon_repo is not None
        assert self._affinity_repo is not None and self._reviews_repo is not None
        # MaiBot 增强：表达样本的「按发送者个性化」由它提供额外作用域。
        assert self._maibot_config is not None
        self._maibot_service = MaiBotService(
            config=self._maibot_config,
            styles=self._style_repo,
            graph=self._graph_repo,
            clock=self._harness.host.now,
            logger=self._logger,
        )
        self._persona_service = PersonaService(
            config=self._persona_config,
            patterns=self._style_repo,
            jargons=self._jargon_repo,
            affinities=self._affinity_repo,
            reviews=self._reviews_repo,
            llm=self._harness.llm,
            injector=self._harness.persona_injector,
            store=self._state_store,
            extra_scope=self._maibot_service.user_scope,
            clock=self._harness.host.now,
            logger=self._logger,
        )
        assert self._review_config is not None
        self._auto_review_service = AutoReviewService(
            config=self._review_config,
            reviews=self._reviews_repo,
            approve=self._auto_approve,
            reject=self._auto_reject,
            llm=self._harness.llm,
            clock=self._harness.host.now,
            logger=self._logger,
        )
        assert self._metrics_repo is not None
        self._monitor_service = MonitorService(
            metrics=self._metrics_repo,
            logger=self._logger,
        )
        # 检索路在能力解析之后统一增删：图谱路依赖上面刚创建的服务实例。
        self._sync_retriever_routes()
        self._sync_group_gate()
        self._sync_capture_sink()
        # 融合域（群友识别 / 三层人格 / 演化 / 共情 / 世界书 / 时序图谱 / 衰减 / 三级 / 回访队列）
        self._sync_fusion_services()

    def _sync_fusion_services(self) -> None:
        """装配（或热重建）融合域服务。

        设计取舍：**热切换 = 重建实例**。融合服务不持有不可重建的状态
        （画像与事件都在 SQLite），重建代价是一次查询；换来的是
        「开关一拨即刻生效」，不需要为每个子开关写一套就地更新逻辑。
        依赖持久层缺失时整体降级为未装配（面板显示 degraded）。
        """
        if self._db is None or self._harness is None:
            return
        settings = self._fusion_settings or {}
        forge_settings = self._forge_settings or {}

        # 三层人格（PersonaForge）
        if self._enabled("forge.enabled"):
            self._forge_service = ForgeService(
                db=self._db,
                llm=self._harness.llm,
                injector=self._harness.forge_injector,
                introspection=bool(forge_settings.get("introspection")),
                provider_id=str(forge_settings.get("provider_id") or ""),
                timeout_seconds=float(forge_settings.get("timeout_seconds") or 45.0),
                max_monologue_chars=int(forge_settings.get("max_monologue_chars") or 400),
                max_injected_chars=int(forge_settings.get("max_injected_chars") or 900),
                prompts=getattr(self._persona_config, "prompts", None),
                clock=self._harness.host.now,
                logger=self._logger,
            )
        else:
            self._forge_service = None

        # 人格演化（character-sim 影响向量）
        if self._enabled("evolution.enabled") and self._forge_service is not None:
            from .spec.capabilities import as_float, get_path

            self._evolution_service = TraitEvolutionService(
                db=self._db,
                forge=self._forge_service,
                min_confidence=as_float(
                    get_path(self._config, "evolution.min_confidence", 0.45),
                    0.45,
                    low=0.0,
                    high=1.0,
                ),
                clock=self._harness.host.now,
                logger=self._logger,
            )
        else:
            self._evolution_service = None

        # 共情管线（CogEmp 三阶段）
        if self._enabled("empathy.enabled") and self._empathy_config is not None:
            self._empathy_service = EmpathyService(
                config=self._empathy_config,
                db=self._db,
                injector=self._harness.empathy_injector,
                clock=self._harness.host.now,
                logger=self._logger,
            )
        else:
            self._empathy_service = None

        # 群友识别（身份聚合 + 差异化策略）
        if self._enabled("members.enabled") and self._members_config is not None:
            self._members_service = MembersService(
                config=self._members_config,
                db=self._db,
                identities=self._identities_repo,
                data_dir=self._data_dir,
                clock=self._harness.host.now,
                logger=self._logger,
            )
        else:
            self._members_service = None

        # 群友语感（A 目标）：原话采集 + 本群语感档案，仅 members 域启用时生效。
        if (
            self._members_service is not None
            and self._members_config is not None
            and self._member_utterances is not None
            and self._member_styles is not None
        ):
            self._member_style_service = MemberStyleService(
                config=self._members_config,
                utterances=self._member_utterances,
                profiles=self._member_styles,
                clock=self._harness.host.now,
                logger=self._logger,
            )
        else:
            self._member_style_service = None

        # 世界书（AMBRACE Lorebook）
        if self._enabled("worldbook.enabled"):
            self._worldbook_service = WorldbookService(
                db=self._db,
                injector=self._harness.worldbook_injector,
                max_entries=int(settings.get("worldbook_max_entries") or 200),
                max_injected_chars=int(settings.get("worldbook_max_chars") or 600),
                clock=self._harness.host.now,
                logger=self._logger,
            )
        else:
            self._worldbook_service = None

        # 时序图谱（LATRACE 进程内重写）：抽取器复用图谱域的确定性抽取配置
        if self._enabled("latrace.enabled") and self._graph_config is not None:
            from .memory.tkg_aliases import DEFAULT_ALIAS_MAP, parse_alias_config

            alias_table = dict(DEFAULT_ALIAS_MAP)
            alias_table.update(
                parse_alias_config((self._fusion_settings or {}).get("latrace_aliases"))
            )
            self._tkg_service = TemporalGraphService(
                db=self._db,
                memories=self._memories,
                extractor=_TkgExtractor(self._graph_config),
                max_nodes=int(settings.get("latrace_max_nodes") or 4000),
                # 图扩展召回是主链路的一部分（迁移方案 §1.3），补充候选默认 6 条
                recall_extra=int(settings.get("latrace_recall_extra") or 6),
                evidence_limit=int(settings.get("latrace_evidence_limit") or 3),
                aliases=alias_table,
                clock=self._harness.host.now,
                logger=self._logger,
            )
            # TKG 在记忆服务之后创建，走二次注入：主召回的图扩展由它承担
            self._memory_service.set_tkg_service(self._tkg_service)
        else:
            self._tkg_service = None
            self._memory_service.set_tkg_service(None)

        # Flow 对话流（VCP Flow 的进程内实现）：按话题 + 时间窗跨端续接
        if self._enabled("flow.enabled") and self._state_store is not None:
            self._flow_tracker = FlowTracker(
                self._state_store,
                window_seconds=float((self._fusion_settings or {}).get("flow_window_seconds") or 1800.0),
                logger=self._logger,
            )
        else:
            self._flow_tracker = None

        # TVS 变量表（{{var}} 模板复用）：挂在全局作用域，persona 注入时解析
        if self._enabled("basic.enabled") and self._state_store is not None:
            self._variable_table = VariableTable(self._state_store, scope_key="global")
        else:
            self._variable_table = None
        if self._persona_service is not None:
            self._persona_service.set_variable_resolver(
                self._variable_table.resolve if self._variable_table is not None else None
            )

        # 元思考后台 Agent（只读巡检 + 建议，/sab metis-apply 显式执行）
        if self._enabled("metis.enabled"):
            self._metis_agent = MetaAgent(
                db=self._db,
                reviews=self._reviews_repo,
                tkg=self._tkg_service,
                store=self._state_store,
                backlog_days=float((self._fusion_settings or {}).get("metis_backlog_days") or 7.0),
                logger=self._logger,
            )
        else:
            self._metis_agent = None

        # 艾宾浩斯衰减
        if self._enabled("memory.enabled"):
            self._decay_service = DecayService(
                db=self._db,
                base_strength_days=float(settings.get("decay_strength_days") or 7.0),
                threshold_pct=float(settings.get("decay_threshold_pct") or 20.0),
                write_back=bool(settings.get("decay_write_back")) and self._enabled("fusion.decay"),
                clock=self._harness.host.now,
                logger=self._logger,
            )
            self._tiers_service = TierService(
                db=self._db, clock=self._harness.host.now, logger=self._logger
            )
        else:
            self._decay_service = None
            self._tiers_service = None

        # 回访队列（约定回访 + 前瞻关怀）
        self._queue_service = CallbackQueueService(
            db=self._db,
            max_pending=int(settings.get("queue_max_pending") or 200),
            clock=self._harness.host.now,
            logger=self._logger,
        )

        # 融合状态聚合（编排流水线 / 记忆后端 / 模块健康）
        self._fusion_status = FusionStatusService(
            services={
                "members": self._members_service,
                "forge": self._forge_service,
                "evolution": self._evolution_service,
                "empathy": self._empathy_service,
                "worldbook": self._worldbook_service,
                "tkg": self._tkg_service,
                "decay": self._decay_service,
                "tiers": self._tiers_service,
                "queue": self._queue_service,
                "memory": self._memory_service,
                "graph": self._graph_service,
                "auto_review": self._auto_review_service,
                # 元思考巡检没有独立「模块健康」服务面；接入 stats() 后可与能力开关同步展示。
                "metis": self._metis_agent,
            },
            capabilities=lambda: dict(self._effective_capabilities),
            db=self._db,
            clock=self._harness.host.now,
            logger=self._logger,
        )

    async def _start_background(self) -> None:
        assert self._scheduler is not None and self._memory_service is not None

        # 0) 启动自修复：清理孤儿向量/孤儿边 + PRAGMA 完整性检查（§9 韧性运维）
        if self._db is not None:
            try:
                repair = await self_repair(self._db, logger=self._logger)
                if (
                    int(repair.get("orphan_vectors") or 0)
                    or int(repair.get("orphan_tkg_edges") or 0)
                    or int(repair.get("orphan_memory_entities") or 0)
                ):
                    self._info("启动自修复清理了孤立数据：%s", repair)
                if str(repair.get("integrity")) not in ("ok", "unknown"):
                    self._warn("数据库完整性检查异常：%s", repair.get("integrity"))
            except Exception as exc:
                self._warn("启动自修复失败：%s", safe_detail(exc))

        # 1) 修复中断写入（补齐索引/向量）
        try:
            repaired = await self._memory_service.repair()
            if repaired:
                self._info("启动修复完成：%s 条", repaired)
        except Exception as exc:
            self._warn("启动修复失败：%s", safe_detail(exc))

        # 1.4) 向量路预热：提供商刚就绪时首次 embed 可能长时间不返回（实测重启后
        # 第一条 /sab search 会卡住，随后同一查询正常）。先发一次短文本，把连接与
        # 模型初始化摊到启动阶段；超时/失败都不影响启动。
        if (
            self._memory_config is not None
            and self._memory_config.vector_enabled
            and self._harness is not None
        ):
            try:
                warm = asyncio.ensure_future(self._harness.embedding.embed("预热"))
                _, warm_pending = await asyncio.wait({warm}, timeout=8.0)
                if warm_pending:
                    warm.cancel()
                    self._debug("Embedding 预热超时（>8s），跳过")
                else:
                    try:
                        warm.result()
                    except Exception as exc:  # noqa: BLE001
                        self._debug("Embedding 预热失败：%s", safe_detail(exc))
            except Exception as exc:  # noqa: BLE001
                self._debug("Embedding 预热异常：%s", safe_detail(exc))

        # 1.5) 向量回填：补齐历史缺向量的记忆（§1.5，向量路就绪才执行）
        if (
            self._memory_config is not None
            and self._memory_config.vector_enabled
            and self._harness.embedding.available
        ):
            try:
                backfill = await self._memory_service.backfill_vectors()
                if backfill.get("processed"):
                    self._info(
                        "向量回填完成：补齐 %s 条（处理 %s，跳过 %s）",
                        backfill.get("backfilled"),
                        backfill.get("processed"),
                        backfill.get("skipped"),
                    )
            except Exception as exc:
                self._warn("向量回填失败：%s", safe_detail(exc))

        # 2) 每日维护：衰减 + 清理缓冲
        self._scheduler.daily_at(
            _MAINTENANCE_HOUR,
            _MAINTENANCE_MINUTE,
            self._job_maintenance,
            key="memory-maintenance",
            timeout=180.0,
        )

        # 3) 反思扫描
        if self._enabled("reflection.enabled"):
            self._scheduler.every(
                _REFLECTION_SCAN_INTERVAL,
                self._job_reflection_scan,
                key="reflection-scan",
                timeout=300.0,
            )

        # 4) 周度洞察
        if self._enabled("journal.weekly_reflection") and self._journal_config is not None:
            self._scheduler.daily_at(
                self._journal_config.weekly_hour,
                0,
                self._job_weekly_insight,
                key="weekly-insight",
                weekday=self._journal_config.weekly_weekday,
                timeout=300.0,
            )

        # 5) 按能力开关统一启停（主动交互 / 黑话扫描 / 自动审核 / 指标落盘）
        self._sync_scheduler_jobs()

        # 6) 回访队列投递（约定回访 / 前瞻关怀）：每 5 分钟检查到期项
        self._scheduler.every(
            300.0,
            self._job_callback_queue,
            key="callback-queue",
            timeout=180.0,
        )
        self._scheduler.set_enabled("callback-queue", self._enabled("basic.enabled"))

        await self._scheduler.start()
        self._info(
            "后台调度已启动：%s", "、".join(job["key"] for job in self._scheduler.snapshot())
        )

        # 7) 配置页动态下拉：把真实的嵌入模型列表注入到 schema
        if self._enabled("memory.enabled"):
            self._scope.spawn(self._schema_sync_loop(), name="schema-sync")

    # ------------------------------------------------------------------ #
    # Agent 函数工具
    # ------------------------------------------------------------------ #

    def _setup_agent_tools(self) -> int:
        """把记忆函数工具注册到框架；框架不支持时降级为「不注册」。"""
        if not self._enabled("agent.memory_tools"):
            return 0
        if self._memory_service is None:
            self._warn("记忆服务未就绪，跳过 Agent 记忆工具注册。")
            return 0

        backend = AgentMemoryBackend(
            service=self._memory_service, config=self._config, logger=self._logger
        )
        try:
            registered = register_memory_tools(self._context, backend, logger=self._logger)
        except Exception as exc:  # 注册失败不影响核心能力
            self._warn("注册 Agent 记忆工具失败：%s", safe_detail(exc))
            return 0
        if not registered:
            self._warn(
                "Agent 记忆工具未注册（框架未提供 FunctionTool 或注册接口不可用），"
                "记忆功能不受影响。"
            )
            return 0
        self._info("Agent 记忆工具已注册：%s", "、".join(MEMORY_TOOL_NAMES))
        return registered

    def _teardown_agent_tools(self) -> None:
        """注销本插件注册的函数工具，避免插件卸载/重载后残留。"""
        try:
            unregister_tools(self._context, logger=self._logger)
        except Exception as exc:
            self._warn("注销 Agent 记忆工具失败：%s", safe_detail(exc))

    # ------------------------------------------------------------------ #
    # 配置页动态选项
    # ------------------------------------------------------------------ #

    def embedding_providers(self) -> list[Any]:
        """当前可选的嵌入模型提供商。"""
        if self._harness is None:
            return []
        try:
            return list(self._harness.embedding.list_providers())
        except Exception as exc:
            self._debug("枚举嵌入提供商失败：%s", safe_detail(exc))
            return []

    def rerank_providers(self) -> list[Any]:
        """当前可选的重排序模型提供商。"""
        if self._harness is None:
            return []
        try:
            return list(self._harness.rerank.list_providers())
        except Exception as exc:
            self._debug("枚举重排序提供商失败：%s", safe_detail(exc))
            return []

    def chat_providers(self) -> list[Any]:
        """当前可选的对话模型提供商。"""
        if self._harness is None:
            return []
        try:
            return list(self._harness.llm.list_providers())
        except Exception as exc:
            self._debug("枚举对话提供商失败：%s", safe_detail(exc))
            return []

    def auxiliary_models(self) -> list[dict[str, Any]]:
        """列出各「辅助调用」所配置的对话模型。

        面板「模型」分区据此说明「哪个功能用哪一类模型」：这里的每一项都必须是
        对话模型（由 ``AstrBotLlmGateway.valid_provider_id`` 在调用前校验）；
        留空表示跟随会话默认模型。记忆的向量化用嵌入模型、重排序用重排序模型，
        二者不走此表。
        """
        sources: list[tuple[str, str, str, str]] = [
            (
                "reflection",
                "反思学习 / 周度洞察",
                "reflection.provider_id",
                self._reflection_config.provider_id if self._reflection_config else "",
            ),
            (
                "context",
                "上下文摘要",
                "context.summary_provider_id",
                self._context_config.summary_provider_id if self._context_config else "",
            ),
            (
                "graph",
                "知识图谱抽取",
                "graph.provider_id",
                self._graph_config.provider_id if self._graph_config else "",
            ),
            (
                "review",
                "自动审核兜底",
                "review.auto_provider_id",
                self._review_config.provider_id if self._review_config else "",
            ),
            (
                "proactive",
                "主动消息生成",
                "proactive.provider_id",
                self._proactive_config.provider_id if self._proactive_config else "",
            ),
            (
                "jargon",
                "群内用语推断",
                "persona.jargon_provider_id",
                self._persona_config.jargon.provider_id if self._persona_config else "",
            ),
            (
                "affinity",
                "好感度兜底",
                "persona.affinity_provider_id",
                self._persona_config.affinity.provider_id if self._persona_config else "",
            ),
        ]
        return [
            {
                "key": key,
                "title": title,
                "config_key": config_key,
                "provider_id": provider_id,
                "model_type": "chat",
            }
            for key, title, config_key, provider_id in sources
        ]

    def models_overview(self) -> dict[str, Any]:
        """三类模型提供商的选项与当前使用情况（面板「模型」分区）。"""
        embedding = self._harness.embedding if self._harness is not None else None
        return {
            "chat": {
                "providers": [
                    {"id": info.id, "model": info.model} for info in self.chat_providers()
                ],
                "auxiliary": self.auxiliary_models(),
            },
            "embedding": {
                "providers": [
                    {"id": info.id, "model": info.model} for info in self.embedding_providers()
                ],
                "selected": self._memory_config.embedding_provider_id
                if self._memory_config
                else "",
                "available": bool(embedding.available) if embedding is not None else False,
                "dimension": embedding.dimension() if embedding is not None else 0,
            },
            "rerank": {
                "providers": [
                    {"id": info.id, "model": info.model} for info in self.rerank_providers()
                ],
                **self._rerank_status(),
            },
        }

    def sync_schema_options(self) -> bool:
        """把真实的嵌入 / 重排序模型列表注入插件配置 schema 的下拉选项。

        AstrBot 的 ``_special: "select_provider"`` 只列对话模型且无法按类型过滤，
        因此这里改用运行时注入。三种情形：

        - 有提供商 → 注入 ``options``，字段渲染为下拉框；
        - 无提供商 → **移除** ``options``，字段退回文本框，用户可手填 ID；
        - 注入失败（如 schema 结构不符）→ 静默返回 ``False``，不影响功能。

        第 2 条很关键：如果注入一个只有「自动选择」的空列表，字段会变成无法输入的下拉框，
        反而把用户锁死。返回值为「是否至少有一个字段成功注入」。
        """
        embedding_ok = self._sync_provider_options(
            _EMBEDDING_FIELD_PATH,
            self.embedding_providers(),
            config_key="memory.embedding_provider_id",
            auto_label="（自动选择第一个可用的嵌入模型）",
        )
        rerank_ok = self._sync_provider_options(
            _RERANK_FIELD_PATH,
            self.rerank_providers(),
            config_key="memory.rerank_provider_id",
            auto_label="（自动选择第一个可用的重排序模型）",
        )
        return embedding_ok or rerank_ok

    def _sync_provider_options(
        self,
        path: tuple[str, ...],
        providers: list[Any],
        *,
        config_key: str,
        auto_label: str,
    ) -> bool:
        """把某一类提供商列表注入到指定字段的下拉选项。"""
        from .spec.capabilities import get_path

        if not providers:
            clear_options(self._config, path)
            return False

        options = [""]
        labels = [auto_label]
        for info in providers:
            options.append(info.id)
            labels.append(f"{info.id} · {info.model}" if info.model else info.id)

        current = str(get_path(self._config, config_key, "") or "")
        if current and current not in options:
            # 保留「已配置但当前不可用」的值，避免下拉框把用户设置清空
            options.append(current)
            labels.append(f"{current}（当前不可用）")

        try:
            injected = inject_string_options(self._config, path, options, labels)
        except Exception as exc:
            self._debug("注入配置下拉选项失败（%s）：%s", config_key, safe_detail(exc))
            return False
        if injected:
            self._debug("已为 %s 注入 %s 个选项", config_key, len(providers))
        return injected

    async def _schema_sync_loop(self) -> None:
        """周期性重新注入：保存插件配置会触发插件重载并重建 AstrBotConfig。"""
        await asyncio.sleep(_SCHEMA_SYNC_START_DELAY)
        while self._scope is not None and not self._scope.is_stopped():
            try:
                self.sync_schema_options()
            except Exception as exc:
                self._debug("schema 同步异常：%s", safe_detail(exc))
            await asyncio.sleep(_SCHEMA_SYNC_INTERVAL)

    # ------------------------------------------------------------------ #
    # 钩子动作
    # ------------------------------------------------------------------ #

    async def on_llm_request(self, event: Any, request: Any) -> None:
        """LLM 请求钩子入口：绑定追踪上下文后交给主体。"""
        if not self._ready or request is None:
            return
        token = bind_trace(trace_ref_for(event))
        try:
            await self._on_llm_request(event, request)
        finally:
            reset_trace(token)

    async def _on_llm_request(self, event: Any, request: Any) -> None:
        """LLM 请求钩子：注入记忆，再做请求级上下文治理。

        两条链路互相独立：记忆走 ``extra_user_content_parts``，上下文治理走 ``contexts``，
        任一条失败都不影响另一条，也不影响对话本身。
        """
        if not self._ready or request is None:
            return

        view = to_event_view(event)
        if view.stopped or not view.text.strip():
            return

        self._note_activity(view)
        self._remember_user_text(view)
        self._observe_persona(view)
        self._trace(
            "message.in",
            summary=f"{'群聊' if view.is_group else '私聊'} · {view.display_user}",
            payload={
                "text": view.text,
                "sender_id": view.sender_id,
                "sender_name": view.sender_name,
                "is_group": view.is_group,
                "group_id": view.group_id,
                "platform": view.platform,
            },
        )
        # 注入顺序即语义优先级：世界书（事实）→ 记忆（经历）→ 共情（语气）
        # → 既有拟人化（风格/黑话/好感度）→ 群友策略（对谁说话）→ 三层人格（我是谁）。
        # 每段都独立 try/except，任一失败不影响其余段，也不影响对话本身。
        await self._inject_worldbook(view, request)
        await self._inject_memory(view, request)
        await self._inject_history_gap(view, request)
        await self._inject_empathy(view, request)
        # L0 上下文瘦身：历史里的思维链只在发送侧剥离（不写回数据库），
        # 治理器因此按真实对话体量估算，摘要/折叠也更少误触发。
        self._strip_think_parts(request)
        await self._govern_context(view, request)
        # 先注入「本群语感」；命中时跳过 Bot 自风格样本，避免两套 few-shot
        # 同时挤占上下文（既费 token，也可能给出互相矛盾的措辞信号）。
        member_voice_applied = await self._inject_member_voice(view, request)
        await self._inject_persona(view, request, include_style=not member_voice_applied)
        await self._inject_members(view, request)
        await self._inject_forge(view, request)
        await self._inject_group_style(view, request)
        system_prompt = getattr(request, "system_prompt", "") or ""
        contexts = getattr(request, "contexts", None) or []
        extra_parts = getattr(request, "extra_user_content_parts", None) or []
        tool_set = getattr(request, "func_tool", None)
        self._trace(
            "llm.request",
            summary=(
                f"system {len(system_prompt)} 字 · 上下文 {len(contexts)} 条"
                f" · 工具 {'有' if tool_set else '无'}"
            ),
            payload={
                "model": getattr(request, "model", None),
                "system_prompt": system_prompt,
                "system_prompt_chars": len(system_prompt),
                "contexts": len(contexts),
                "extra_parts": len(extra_parts),
                "has_tools": bool(tool_set),
                "prompt": getattr(request, "prompt", None),
            },
        )

    # ------------------------------------------------------------------ #
    # 融合域注入（世界书 / 共情 / 群友策略 / 三层人格）
    # ------------------------------------------------------------------ #

    async def _inject_worldbook(self, view: EventView, request: Any) -> None:
        """世界书：触发词命中才注入；无条目 / 无命中即跳过（正常路径）。"""
        service = self._worldbook_service
        if service is None or not self._enabled("worldbook.enabled"):
            return
        try:
            result = await service.inject(view, request)
        except Exception as exc:  # noqa: BLE001
            self._warn("世界书注入异常：%s", safe_detail(exc))
            return
        if result.get("applied"):
            self._debug(
                "世界书注入：%s 条（%s）", len(result.get("ids") or []), result.get("reason", "")
            )
            record(METRIC_INJECT_BLOCKS)
            record(METRIC_INJECT_CHARS, total=float(result.get("chars") or 0))
            self._trace(
                "prompt.inject",
                summary=f"世界书 {len(result.get('ids') or [])} 条 · {result.get('chars') or 0} 字",
                payload={"block": "worldbook", "ids": result.get("ids"), "chars": result.get("chars"), "reason": result.get("reason")},
            )

    async def _inject_history_gap(self, view: EventView, request: Any) -> None:
        """历史断层提示：距上次对话超过阈值时，明确告诉模型「中间隔了多久」。

        便签在消息采集时写入（capture 先于本方法），这里消费一次即清。
        治『你刚才不还聊了会儿 punk』——框架历史跨停机/跨天时，模型把旧轮次当刚才。
        """
        if self._memory_service is None or self._harness is None:
            return
        scope = self.memory_scope_for(view)
        note_key = f"gap_note:{scope.key}"
        try:
            note = await self._state_store.get(note_key)
        except Exception as exc:  # noqa: BLE001
            self._debug("断层便签读取异常：%s", safe_detail(exc))
            return
        if not isinstance(note, dict) or not note:
            return
        try:
            await self._state_store.delete(note_key)
        except Exception:  # noqa: BLE001
            pass
        gap_seconds = float(note.get("gap_seconds") or 0.0)
        prev_ts = float(note.get("prev_ts") or 0.0)
        if gap_seconds <= 0 or prev_ts <= 0:
            return
        days = int(gap_seconds // 86400)
        hours = int((gap_seconds % 86400) // 3600)
        gap_text = f"{days} 天 {hours} 小时" if days else f"{hours} 小时"
        now_text = time.strftime("%Y-%m-%d %H:%M")
        prev_text = time.strftime("%Y-%m-%d %H:%M", time.localtime(prev_ts))
        body = (
            "【时间感】\n"
            f"- 距上次对话已过去 {gap_text}：上次是 {prev_text}，现在是 {now_text}。\n"
            "- 会话历史与记忆里的「刚才」都可能指上一次对话；提到旧事时带上时间，不要当成刚刚发生。"
        )
        try:
            result = self._harness.time_anchor_injector.inject(request, [body], prefer="auto")
        except Exception as exc:  # noqa: BLE001 - 提示失败不影响对话
            self._debug("时间断层提示注入异常：%s", safe_detail(exc))
            return
        if getattr(result, "applied", False):
            self._debug("历史断层提示已注入（隔了 %s）", gap_text)
            record(METRIC_INJECT_BLOCKS)
            self._trace(
                "prompt.inject",
                summary=f"时间断层提示（隔 {gap_text}）",
                payload={"block": "time_anchor", "gap_seconds": round(gap_seconds)},
            )

    async def _inject_empathy(self, view: EventView, request: Any) -> None:
        """共情三阶段：识别到情绪才注入语气指引。"""
        service = self._empathy_service
        if service is None or not self._enabled("empathy.enabled"):
            return
        try:
            result = await service.inject(view, request)
        except Exception as exc:  # noqa: BLE001
            self._warn("共情注入异常：%s", safe_detail(exc))
            return
        forge = self._forge_service
        if forge is not None and result.get("emotion"):
            try:
                if await forge.apply_emotion(
                    str(result.get("emotion")), float(result.get("intensity") or 0.0)
                ):
                    self._debug("心情已随共情更新：%s", result.get("emotion"))
            except Exception as exc:  # noqa: BLE001 - 心情更新不影响对话
                self._debug("心情更新异常：%s", safe_detail(exc))
        if result.get("applied"):
            self._debug(
                "共情注入：%s（%.2f）", result.get("emotion"), result.get("intensity") or 0.0
            )
            record(METRIC_INJECT_BLOCKS)
            self._trace(
                "prompt.inject",
                summary=f"共情 {result.get('emotion')}（{result.get('intensity') or 0:.2f}）",
                payload={"block": "empathy", "emotion": result.get("emotion"), "intensity": result.get("intensity"), "guidance": result.get("guidance")},
            )

    async def _inject_members(self, view: EventView, request: Any) -> None:
        """群友策略：有档案才注入，只做表层微调。"""
        service = self._members_service
        if service is None or not self._enabled("members.enabled"):
            return
        try:
            body = await service.inject_block(view)
        except Exception as exc:  # noqa: BLE001
            self._warn("群友策略读取异常：%s", safe_detail(exc))
            return
        if not body:
            return
        try:
            result = (
                self._harness.members_injector.inject(request, [body], prefer="auto")
                if self._harness
                else None
            )
        except Exception as exc:  # noqa: BLE001
            self._warn("群友策略注入异常：%s", safe_detail(exc))
            return
        if result is not None and getattr(result, "applied", False):
            self._debug("群友策略已注入（%s 字）", getattr(result, "chars", 0))
            record(METRIC_INJECT_BLOCKS)
            record(METRIC_INJECT_CHARS, total=float(getattr(result, "chars", 0) or 0))
            self._trace(
                "prompt.inject",
                summary=f"群友策略 {getattr(result, 'chars', 0)} 字",
                payload={"block": "members", "chars": getattr(result, "chars", 0)},
            )

    async def _inject_forge(self, view: EventView, request: Any) -> None:
        """三层人格（含可选双过程内省）：单人格内核，随时可注入。"""
        service = self._forge_service
        if service is None or not self._enabled("forge.enabled"):
            return
        try:
            result = await service.inject(view, request)
        except Exception as exc:  # noqa: BLE001
            self._warn("人格注入异常：%s", safe_detail(exc))
            return
        if result.get("applied"):
            self._debug(
                "人格注入（%s 字%s）",
                result.get("chars"),
                "，含内心独白" if result.get("introspected") else "",
            )
            record(METRIC_INJECT_BLOCKS)
            record(METRIC_INJECT_CHARS, total=float(result.get("chars") or 0))
            self._trace(
                "prompt.inject",
                summary=f"三层人格 {result.get('chars') or 0} 字",
                payload={"block": "forge", "chars": result.get("chars"), "introspected": result.get("introspected")},
            )

    async def _inject_group_style(self, view: EventView, request: Any) -> None:
        """群聊表达约束 + 时段语气：只在群聊注入，独立标记，不改人格设定原文。"""
        if not view.is_group or self._harness is None:
            return
        hour = time.localtime().tm_hour
        if 0 <= hour < 6:
            hint = "现在是凌晨，你有点困，话比平时少，会顺口劝对方睡。"
        elif 7 <= hour < 9:
            hint = "现在是早上，你可能在赶时间，回复短。"
        elif 12 <= hour < 14:
            hint = "现在是午饭时间，可以提一句吃饭。"
        elif 23 <= hour < 24:
            hint = "现在很晚了，你困了，别聊太长。"
        else:
            hint = ""
        body = (
            "【群聊表达】\n"
            "- 像群友说话：句长跟本群常见节奏；能一条说完就一条，确实要补充时再分第二条，最多 3 条，宁短勿绕。\n"
            "- 先接住对方刚说的那件具体事：可以用对方用过的词、提对方提过的细节；"
            "接不住就问一句具体的，不要给孤立的表态。\n"
            "- 不主动辱骂、不歧视、不造谣；被冒犯、被调戏或被无理问责时，可以尖锐反击、反问、怼回去，"
            "不用维持客气，但不对无关的人开火。\n"
            "- 不用书面连接词（首先/其次/总的来说），不用排比句，不解释自己的设定。\n"
            "- 不要主动谈自己的身份、模型或实现；把注意力放在对方说的具体事上。"
        )
        if hint:
            body += f"\n【时间感】{hint}"
        try:
            result = self._harness.group_style_injector.inject(request, [body], prefer="auto")
        except Exception as exc:  # noqa: BLE001 - 注入失败不影响对话
            self._debug("群聊表达约束注入异常：%s", safe_detail(exc))
            return
        if getattr(result, "applied", False):
            self._debug("群聊表达约束已注入（%s 字）", getattr(result, "chars", 0))
            record(METRIC_INJECT_BLOCKS)
            record(METRIC_INJECT_CHARS, total=float(getattr(result, "chars", 0) or 0))
            self._trace(
                "prompt.inject",
                summary=f"群聊表达约束 {getattr(result, 'chars', 0)} 字",
                payload={"block": "group_style", "chars": getattr(result, "chars", 0), "hour": hour},
            )

    async def _inject_member_voice(self, view: EventView, request: Any) -> None:
        """本群语感：用群友原话统计出的句长/标点/语气词/样例，只在群聊注入。

        与「群聊表达」的分工：
        - 群聊表达是固定规则（短句、别书面化）；
        - 本群语感是**数据驱动**的本群说话方式，样本来自群友而不是 Bot 自己。
        没有样本时静默跳过，零影响。
        """
        service = self._member_style_service
        if service is None or self._harness is None:
            return False
        if not self._enabled("members.enabled"):
            return False
        try:
            body = await service.inject_block(view)
        except Exception as exc:  # noqa: BLE001 - 注入失败不影响对话
            self._debug("本群语感注入异常：%s", safe_detail(exc))
            return False
        if not body:
            return False
        try:
            result = self._harness.group_voice_injector.inject(request, [body], prefer="auto")
        except Exception as exc:  # noqa: BLE001
            self._debug("本群语感写入异常：%s", safe_detail(exc))
            return False
        applied = bool(getattr(result, "applied", False))
        if applied:
            self._debug("本群语感已注入（%s 字）", getattr(result, "chars", 0))
            record(METRIC_INJECT_BLOCKS)
            record(METRIC_INJECT_CHARS, total=float(getattr(result, "chars", 0) or 0))
            self._trace(
                "prompt.inject",
                summary=f"本群语感 {getattr(result, 'chars', 0)} 字",
                payload={"block": "member_voice", "chars": getattr(result, "chars", 0)},
            )
        return applied

    async def _inject_memory(self, view: EventView, request: Any) -> None:
        """召回并注入长期记忆；失败只降级。"""
        if self._memory_service is None or not self._enabled("memory.enabled"):
            return

        self._record_member_utterance(view)
        if self._enabled("memory.capture"):
            self._capture_user_message(view)

        scope = self.memory_scope_for(view)
        # 跨会话识人（default_scope 切到 session 后的补全）：无论当前作用域是什么，
        # 都解析说话人的 user 作用域并随召回并查——user 域记忆（default_scope=user
        # 时期写入的存量）不再因作用域切换而召不回；说话人档案（认人注入）同步生效。
        user_scope: MemoryScope | None = None
        try:
            identity = self.resolve_user_identity(view)
            if identity.user_key:
                user_scope = MemoryScope.for_user(identity.user_key)
        except Exception as exc:  # 身份解析失败只影响认人，不影响正常召回
            self._debug("说话人身份解析失败：%s", exc)
        speaker_name = view.display_user if user_scope is not None else ""

        # Flow 对话流（§7）：同一话题 + 时间窗内续接情境，跨端按参与者交集。
        # 命中 Flow 话题的记忆在召回层小幅加权，私聊追问群聊话题也能带出语境。
        flow_topic = ""
        if self._flow_tracker is not None and self._enabled("flow.enabled"):
            try:
                flow = await self._flow_tracker.continue_or_new(
                    scope.key,
                    view.text,
                    participants=[view.sender_id] if view.sender_id else (),
                )
                flow_topic = flow.topic
            except Exception as exc:  # Flow 失败不影响召回
                self._debug("Flow 续接失败：%s", safe_detail(exc))

        try:
            result = await self._memory_service.recall(
                scope,
                view.text,
                speaker_name=speaker_name,
                user_scope=user_scope,
                flow_topic=flow_topic,
            )
        except Exception as exc:  # 召回失败不影响对话
            self._warn("记忆召回失败：%s", safe_detail(exc))
            return

        record(METRIC_RETRIEVAL_CALLS)
        observe(METRIC_RETRIEVAL_LATENCY_MS, result.elapsed_ms)
        if result.items:
            record(METRIC_RETRIEVAL_HITS, total=float(len(result.items)))
        self._trace(
            "memory.recall",
            duration_ms=result.elapsed_ms,
            summary=f"召回 {len(result.items)} 条（{result.route_summary}）",
            payload={
                "query": view.text,
                "route_summary": result.route_summary,
                "elapsed_ms": round(float(result.elapsed_ms or 0.0), 2),
                "degraded": result.degraded,
                "rerank": result.rerank_summary,
                "has_speaker_note": bool(result.speaker_note),
                "items": [
                    {
                        "id": item.id,
                        "kind": item.kind,
                        "score": round(float(item.score or 0.0), 4),
                        "importance": item.importance,
                        "content": str(item.content or "")[:500],
                    }
                    for item in result.items[:10]
                ],
                "routes": [
                    {
                        "route": outcome.route,
                        "hits": len(outcome.candidates),
                        "elapsed_ms": round(float(outcome.elapsed_ms or 0.0), 2),
                        "error": outcome.error,
                    }
                    for outcome in result.outcomes
                ],
            },
        )

        # 说话人档案：独立注入域，直接写 system_prompt（主对话）。
        # 必须先于「无召回」短路——哪怕这条消息相似度全军覆没，老熟人也不能被当陌生人。
        if result.speaker_note and self._harness is not None:
            identity = result.speaker_note + (
                f"\n{result.speaker_block}" if result.speaker_block else ""
            )
            try:
                ident = self._harness.speaker_injector.inject(
                    request, [identity], prefer="system_prompt"
                )
            except Exception as exc:
                self._warn("说话人档案注入异常：%s", safe_detail(exc))
            else:
                if ident.applied:
                    self._debug("说话人档案已写入 system_prompt（%s 字）", ident.chars)
                else:
                    self._debug("说话人档案未注入：%s", ident.reason)

        if not result.items:
            self._debug("未召回记忆（%s）", result.route_summary)
            return

        try:
            inject_result = await self._memory_service.inject(request, result)
        except Exception as exc:
            self._warn("记忆注入失败：%s", safe_detail(exc))
            return

        self._trace(
            "memory.inject",
            status="ok" if inject_result.applied else "skip",
            summary=(
                f"注入 {inject_result.chars or 0} 字（{inject_result.method}）"
                if inject_result.applied
                else f"未注入：{inject_result.reason}"
            ),
            payload={
                "method": inject_result.method,
                "chars": inject_result.chars,
                "parts": inject_result.parts,
                "fallback": inject_result.fallback,
                "reason": inject_result.reason,
                "items": len(result.items),
                "route": result.route_summary,
            },
        )

        if inject_result.applied:
            record(METRIC_INJECT_BLOCKS, count=max(1, int(inject_result.parts or 1)))
            record(METRIC_INJECT_CHARS, total=float(inject_result.chars or 0))
            if inject_result.fallback:
                record(METRIC_INJECT_FALLBACKS)
            self._log_injection(
                method=inject_result.method,
                items=len(result.items),
                chars=inject_result.chars,
                route=result.route_summary,
                fallback=inject_result.fallback,
            )
        else:
            self._warn("记忆未注入：%s", inject_result.reason)

    def _log_injection(
        self, *, method: str, items: int, chars: int, route: str, fallback: bool
    ) -> None:
        """记录一次记忆注入；同一方式只报一次（info/warning），之后降为 debug。

        注入是每轮对话都会发生的事，逐次 info 会淹没日志；但完全不报又会让
        「注入有没有生效、走的哪条路」无从核对。折中：方式首次出现时显式记录，
        后续同类降到 debug，持续计数交给 ``inject.*`` 指标。
        """
        if method in self._injection_methods:
            self._debug("注入 %s 条记忆（%s，%s 字符，%s）", items, method, chars, route)
            return
        self._injection_methods.add(method)
        if fallback:
            self._warn(
                "记忆注入（%s，已降级）：%s 条 / %s 字符；检索路 %s。"
                "临时内容块不可用时回退系统提示词，记忆仍生效但会占用系统提示词位。",
                method,
                items,
                chars,
                route,
            )
            return
        self._info("记忆注入（%s）：%s 条 / %s 字符；检索路 %s", method, items, chars, route)

    def _strip_think_parts(self, request: Any) -> None:
        """发送侧剥离会话历史里的思维链（think parts）。

        框架把每轮完整推理存进了 conversations 历史，旧思维链随每次请求重发，
        实测单次请求被抬到 ~40k tokens、对话内容被淹没（2026-10-24 诊断）。
        只改本次请求的 ``contexts``，不写回数据库；非列表 / 非 dict 消息一律不动。
        """
        contexts = getattr(request, "contexts", None)
        if not isinstance(contexts, list):
            return
        for message in contexts:
            if not isinstance(message, dict):
                continue
            content = message.get("content")
            if not isinstance(content, list):
                continue
            kept = [
                part
                for part in content
                if not (isinstance(part, dict) and part.get("type") == "think")
            ]
            if len(kept) != len(content):
                message["content"] = kept or "[此前推理已折叠]"

    async def _govern_context(self, view: EventView, request: Any) -> None:
        """请求级上下文治理：仅在估算超过阈值时动手。"""
        governor = self._context_governor
        if governor is None or not self._enabled("context.enabled"):
            return
        try:
            result = await governor.govern(request, session_key=view.umo, query=view.text)
        except Exception as exc:  # 治理失败不影响对话
            self._warn("上下文治理异常：%s", safe_detail(exc))
            return
        if result.error:
            self._warn("上下文治理降级（%s）：%s", result.reason, result.error)
        elif result.applied:
            self._debug("上下文治理：%s", result.summary())

    # ------------------------------------------------------------------ #
    # 拟人化学习
    # ------------------------------------------------------------------ #

    def _remember_user_text(self, view: EventView) -> None:
        """记住最近一条用户消息，供 Bot 回复送达后配对成风格样本。"""
        if self._persona_service is None or not self._enabled("persona.style"):
            return
        text = view.text.strip()
        if not text:
            return
        self._style_pairs[view.umo] = (text, view.timestamp or time.time())
        if len(self._style_pairs) > _STYLE_PAIR_CACHE:
            self._style_pairs.pop(next(iter(self._style_pairs)), None)

    def _observe_persona(self, view: EventView) -> None:
        """黑话候选统计与好感度更新都放到后台，不阻塞对话主链路。"""
        service = self._persona_service
        if service is None or self._scope is None or not self._persona_any():
            return
        text = view.text
        # 好感度是「读-衰减-写」：同一用户连发两条时两个后台任务可能读到同一个旧值，
        # 后写的覆盖先写的（丢一次交互）。按发送者串行化，代价可忽略。
        gate_key = f"persona:{view.sender_id or view.umo}"

        async def _task() -> None:
            try:
                if self._gate is not None:
                    async with self._gate.write(gate_key):
                        await service.observe_user(view, text)
                else:
                    await service.observe_user(view, text)
            except Exception as exc:  # 学习失败不影响对话
                self._warn("拟人化学习观测失败：%s", safe_detail(exc))

        self._scope.spawn(_task(), name="persona-observe")

    async def _inject_persona(
        self, view: EventView, request: Any, *, include_style: bool = True
    ) -> None:
        """把风格示例 / 黑话含义 / 关系语气写成本次请求的临时内容块。

        ``include_style=False`` 时只跳过 Bot 自风格 few-shot，黑话与好感度照常注入。
        """
        service = self._persona_service
        if service is None or not self._persona_any():
            return
        try:
            detail = await service.inject(request, view, include_style=include_style)
        except Exception as exc:  # 注入失败不影响对话
            self._warn("拟人化学习注入失败：%s", safe_detail(exc))
            return
        if detail:
            record(METRIC_INJECT_BLOCKS)
            self._debug("拟人化学习注入：%s", detail)
            self._trace(
                "prompt.inject",
                summary="拟人化学习注入",
                payload={"block": "persona", "detail": detail, "include_style": include_style},
            )

    async def _learn_style(self, view: EventView, reply_text: str) -> None:
        """把「用户上一条消息 → 本次回复」配对成风格样本。"""
        service = self._persona_service
        if service is None:
            return
        pair = self._style_pairs.pop(view.umo, None)
        if pair is None:
            return
        user_text, recorded_at = pair
        if time.time() - recorded_at > _STYLE_PAIR_TTL:
            return
        try:
            outcome = await service.learn_style(view, user_text=user_text, reply_text=reply_text)
        except Exception as exc:
            self._warn("风格学习失败：%s", safe_detail(exc))
            return
        if outcome.stored or outcome.pending:
            record(METRIC_PERSONA_LEARNED)
            self._debug("风格学习（%s）：%s", view.umo, outcome.reason)

    async def on_group_message(self, event: Any) -> None:
        """群消息钩子：先过「回复门控」（被 @ 时），再走「读空气」（主动插话）。

        门控（见 harness 的 filter）在 ``group.enabled`` 或 ``reply_gate.enabled`` 任一开启时
        即放行，因此本方法可能处理两类消息：

        1. 被 @ / 引用 / 唤醒词点名 → 交给 ``ReplyGate``：攒话 + 选择性沉默，避免「问一句
           回一句」；
        2. 未被点名 → 交给 ``GroupChatService`` 的「读空气」决定是否主动插话。

        若 ``reply_gate`` 开启但本条未 @（且 ``group`` 关闭），filter 已把消息误唤醒，
        这里用 ``stop_event()`` 重新静默，防止「群聊每句话都回」。
        """
        gate = self._reply_gate
        group_enabled = self._enabled("group.enabled")
        if gate is None and not group_enabled:
            return

        view = to_event_view(event)
        text = (view.text or "").strip()
        if text.startswith("/"):
            return  # 指令不纳入门控，交给框架处理

        signals = to_group_signals(event)
        addressed = bool(signals.wake or signals.mentioned)
        trace_id, trace_umo = trace_ref_for(event)
        try:
            if gate is not None and gate.config.enabled and addressed:
                decision = await gate.decide(view)
                await apply_group_decision(event, decision)
                self._debug("回复门控（群@，%s）：%s", view.umo, decision.reason)
                self._trace(
                    "reply.gate",
                    trace_id=trace_id,
                    umo=trace_umo,
                    status="skip" if getattr(decision, "action", "") == "silent" else "ok",
                    summary=f"群@门控：{getattr(decision, 'action', '')} · {decision.reason}",
                    payload={
                        "source": "reply_gate",
                        "action": getattr(decision, "action", ""),
                        "reason": decision.reason,
                        "merged": getattr(decision, "merged", 0),
                        "addressed": addressed,
                    },
                )
                return
            if group_enabled and self._group_service is not None:
                decision = await self._group_service.decide(view, signals)
                await apply_group_decision(event, decision)
                self._trace(
                    "reply.gate",
                    trace_id=trace_id,
                    umo=trace_umo,
                    status="skip" if decision.action == "silent" else "ok",
                    summary=f"读空气：{decision.action} · {decision.reason}",
                    payload={
                        "source": "group",
                        "action": decision.action,
                        "reason": decision.reason,
                        "attention": round(float(decision.attention or 0.0), 4),
                        "merged": decision.merged,
                        "addressed": addressed,
                    },
                )
                if decision.action == "silent":
                    self._info(
                        "群聊静默（%s）：%s，分数 %.3f", view.umo, decision.reason, decision.attention
                    )
                elif decision.action == "backchannel":
                    self._group_service.record_bot_reply(view.umo, decision.text)
                    self._info("群聊短反应（%s）：%s → %s", view.umo, decision.reason, decision.text)
                elif decision.action == "hold":
                    self._info("群聊犹豫（%s）：%s", view.umo, decision.reason)
                elif decision.action in ("interject", "take_turn"):
                    record(METRIC_GROUP_INTERJECT)
                    self._info(
                        "群聊插话（%s）：%s，分数 %.3f，合并 %s 条",
                        view.umo,
                        decision.reason,
                        decision.attention,
                        decision.merged,
                    )
                return
            # reply_gate 开启但本条未 @（且 group 关闭）：重新静默误唤醒的消息。
            if gate is not None and gate.config.enabled and not addressed:
                event.stop_event()
                self._trace(
                    "reply.gate",
                    trace_id=trace_id,
                    umo=trace_umo,
                    status="skip",
                    summary="未点名，重新静默",
                    payload={"source": "reply_gate", "action": "silent", "addressed": False},
                )
                return
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # 决策失败按框架原判定处理
            self._warn("群聊语义决策异常：%s", safe_detail(exc))
            return

    async def on_private_message(self, event: Any) -> None:
        """私聊钩子：让私聊也走「回复门控」（攒话 + 选择性沉默）。

        私聊没有 wake / mentioned 概念，所有私聊消息都视为「被点名」纳入门控。门控关闭时
        本方法直接返回，框架按默认行为每条必回；开启后问句必回、废话必跳、非问句闲聊按
        ``silence_rate`` 概率不接茬。
        """
        gate = self._reply_gate
        if gate is None or not gate.config.enabled:
            return

        view = to_event_view(event)
        text = (view.text or "").strip()
        if text.startswith("/"):
            return  # 指令不纳入门控，交给框架处理

        trace_id, trace_umo = trace_ref_for(event)
        try:
            decision = await gate.decide(view)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # 门控异常不应打断对话
            self._warn("私聊回复门控异常：%s", safe_detail(exc))
            return

        if decision.action == "silent":
            self._debug("回复门控（私聊，%s）：%s", view.umo, decision.reason)
        elif decision.action == "interject":
            self._debug(
                "回复门控（私聊，%s）：%s，合并 %s 条",
                view.umo,
                decision.reason,
                decision.merged,
            )
        self._trace(
            "reply.gate",
            trace_id=trace_id,
            umo=trace_umo,
            status="skip" if decision.action == "silent" else "ok",
            summary=f"私聊门控：{decision.action} · {decision.reason}",
            payload={
                "source": "reply_gate",
                "action": decision.action,
                "reason": decision.reason,
                "merged": getattr(decision, "merged", 0),
            },
        )
        apply_reply_decision(event, decision)

    def capture_message(self, event: Any) -> None:
        """全量消息采集：机器人未参与的对话也进入素材缓冲（纯旁路）。

        设计动机：此前捕获只挂在 ``on_llm_request``——只有机器人被唤醒要回话
        那一轮才记素材，群里的普通闲聊永远进不了缓冲，反思因此长期无米下锅
        （表现为「不像 livingmemory 那样定期产出长记忆」）。本方法对每条消息
        做一次轻量捕获；是否入缓冲仍由 ``memory.capture`` / ``capture_groups``
        / ``capture_private`` 决定。好感度 / 黑话观测仍只在对话链路做：
        未经确认的消息未必是对机器人说的，不据此累积好感。

        调用方是 harness 的 ``PassiveCaptureFilter``（唤醒判定阶段的 filter），
        因此本方法必须是**同步**且**不抛异常**：框架会把 filter 的异常当作插件
        报错并终止事件。
        """
        try:
            if not self._ready:
                return
            view = to_event_view(event)
            if view.stopped or not view.text.strip():
                return
            self._note_activity(view)
            # 语感素材与记忆缓冲独立：即使长期记忆采集关闭，群友原话仍可服务语感。
            self._record_member_utterance(view)
            if self._enabled("memory.capture"):
                self._capture_user_message(view)
        except Exception as exc:  # noqa: BLE001  采集绝不能影响消息链路
            self._debug("全量采集异常：%s", safe_detail(exc))

    async def on_any_message(self, event: Any) -> None:
        """兼容入口：保留给外部调用方与测试，实际逻辑见 ``capture_message``。

        采集已改为 filter 内的同步调用；本方法不再注册为 handler（注册 ALL
        handler 会把每条群消息标记为「已唤醒」，见 harness/astrbot_capture.py）。
        """
        self.capture_message(event)

    async def on_after_message_sent(self, event: Any) -> None:
        """消息发送后钩子：记录会话活动，并把 Bot 回复放入对话缓冲。"""
        if not self._ready:
            return

        view = to_event_view(event)
        from .harness.astrbot_event import extract_result_text

        text = extract_result_text(event)
        # 分段发送后，结果链已被分段器清空；完整回复由分段器挂在事件上，
        # 否则记忆里只会留下半句话。
        reply = (getattr(event, "_sab_full_reply", "") or text).strip()
        # 先剥思维链再进入任何下游（缓冲 / 风格学习 / 人格演化）：
        # 模型把 reasoning 拼进正文时，原样落库会污染长期记忆与语感样本。
        reply = sanitize_reply_text(reply)
        if not reply:
            self._debug("回复清洗后为空，跳过后处理（疑似只有思维链）")
            return
        trace_id, trace_umo = trace_ref_for(event)
        self._trace(
            "message.out",
            trace_id=trace_id,
            umo=trace_umo,
            summary=f"回复 {len(reply)} 字",
            payload={
                "text": reply,
                "chars": len(reply),
                "split": getattr(event, "_sab_split_completed", False),
            },
        )
        # 分段器自行发送时会绕过框架 respond 阶段的 “Prepare to send” 日志，
        # 这里补一条 INFO，保证日志里始终能看到本轮实际发出的机器人回复。
        self._info(
            "机器人回复 - %s: %s",
            view.display_user,
            truncate(reply, 1000),
        )
        self._note_activity(view, reply_text=reply)
        self._maybe_followup(view, reply)
        if self._enabled("persona.style") and reply:
            await self._learn_style(view, reply)
        # 融合域：人格演化 + 动态状态推进（规则判定，零模型调用）
        await self._observe_evolution(view, reply)
        if not self._enabled("memory.capture") or not reply:
            return
        # 与用户消息采集同一套排除规则（对称过滤）：被排除发送者的会话不能出现
        # 「只有 Bot 说话」的单边缓冲——此类素材曾让反思凭空虚构对方的言行
        memory = self._memory_config
        if memory and memory.capture_block and self._capture_blocked(view, memory.capture_block):
            return
        self._queue_buffer(view, f"我：{truncate(reply, 500)}")

    def _maybe_followup(self, view: EventView, reply: str) -> None:
        """主回复发出后，偶尔延迟 2-5 秒补一句短话（像群友的「补充/反悔」）。

        只在群聊、本轮回复超过 30 字时按 ``group.followup_rate`` 掷骰；短语从
        固定池随机取，不调用模型；经宿主直发（不走结果链），因此不会再进
        发送后钩子，也不写记忆——避免递归与重复采集。
        """
        if not view.is_group or len(reply) <= 30:
            return
        from .spec.capabilities import get_path

        try:
            rate = float(get_path(self._config, "group.followup_rate", 0.12))
        except (TypeError, ValueError):
            rate = 0.12
        if rate <= 0.0 or random.random() >= max(0.0, min(rate, 0.3)):
            return
        line = random.choice(_FOLLOWUP_LINES)
        umo = view.umo
        self._spawn(self._delayed_followup(umo, line), name="group-followup")

    async def _delayed_followup(self, umo: str, line: str) -> None:
        await asyncio.sleep(random.uniform(2.0, 5.0))
        if self._harness is None:
            return
        try:
            sent = bool(await self._harness.host.send_message(umo, line))
        except Exception as exc:  # noqa: BLE001 - 补一句失败不影响任何东西
            self._debug("补一句发送失败：%s", safe_detail(exc))
            return
        if sent:
            self._debug("已补一句（%s）：%s", umo, line)

    async def on_decorating_result(self, event: Any) -> None:
        """发送前钩子：按配置把长回复拆成几条短消息依次发出（默认关闭）。

        放在这里而不是发送后：此时消息链已定型、还没交给平台，改动对记忆采集、
        人格与群聊门控完全透明；失败也只影响"切不切"，不影响"发不发"。
        """
        from .spec.capabilities import get_path

        # 发送前先剥思维链：即使分段关闭，也不能把 reasoning 原样发给群友。
        self._sanitize_outbound_result(event)
        if not bool(get_path(self._config, "splitter.enabled", False)):
            return
        # 统一在发送前等待一次。放在分段器之前，保证「单段 / 多段 / 因流式或
        # 非纯文本被分段器跳过」的回复都不会瞬发；分段器看到标记后不再重复首段延迟。
        await self._apply_reply_delay(event)
        try:
            config = SplitConfig.from_mapping(self._config)
        except Exception as exc:  # 配置异常不该影响正常回复
            self._debug("分段配置解析失败：%s", safe_detail(exc))
            return
        try:
            split_done = await apply_split(
                event, context=self._context, config=config, logger=self._logger
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self._debug("对话分段异常（按原样发送）：%s", safe_detail(exc))
            return
        trace_id, trace_umo = trace_ref_for(event)
        self._trace(
            "reply.split",
            trace_id=trace_id,
            umo=trace_umo,
            summary=(
                f"分段 {getattr(event, '_sab_segment_count', 1)} 段"
                if split_done
                else "未分段（单段发送）"
            ),
            payload={
                "split_done": split_done,
                "segments": getattr(event, "_sab_segment_count", 1),
                "chars": len(str(getattr(event, "_sab_full_reply", "") or "")),
            },
        )
        if split_done and getattr(event, "_sab_split_completed", False):
            # 方案 A：全部段已由分段器发出、链已清空并终止事件，框架不会再走发送
            # 阶段（也就不会触发 after_message_sent）——这里手动补一次发送后处理，
            # 保证记忆采集 / 风格学习 / 人格演化不丢这轮回复。
            try:
                await self.on_after_message_sent(event)
            except Exception as exc:  # noqa: BLE001 - 补偿失败不影响已发出的消息
                self._debug("分段后补偿采集失败：%s", safe_detail(exc))

    async def _apply_reply_delay(self, event: Any) -> None:
        """发送前统一等待一次，覆盖单段/多段/被分段器跳过的所有路径。

        以前只有多段回复才等，单段回复直接交给框架，导致「短回复秒回」。
        现在在 ``on_decorating_result`` 的最前面算一次延迟并打标记，分段器
        看到标记后只保留段间停顿，不会重复等待。
        """
        if getattr(event, "_sab_timing_applied", False):
            return
        try:
            config = SplitConfig.from_mapping(self._config)
            if not config.enabled:
                return
            result = event.get_result() if hasattr(event, "get_result") else None
            getter = getattr(result, "get_plain_text", None)
            text = str(getter() or "") if callable(getter) else ""
            if not text.strip():
                return
            read_chars = len(str(getattr(event, "message_str", "") or ""))
            delay = human_first_delay(config.profile(), text, read_chars=read_chars)
            if delay > 0:
                await asyncio.sleep(delay)
            setattr(event, "_sab_timing_applied", True)
            self._info(
                "回复前停顿 %.1fs（读 %s 字 / 回复 %s 字）",
                delay,
                read_chars,
                len(text),
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - 延迟失败按原速发送
            self._debug("回复前延迟失败（按原速发送）：%s", safe_detail(exc))

    def _sanitize_outbound_result(self, event: Any) -> None:
        """把结果链里的思维链剥掉；失败时保持原样（宁可原样发，也不阻断发送）。"""
        try:
            result = event.get_result() if hasattr(event, "get_result") else None
            chain = getattr(result, "chain", None)
            plain = getattr(getattr(compat, "SYMBOLS", None), "Plain", None)
            changed = False
            if plain is not None and isinstance(chain, list):
                for component in chain:
                    if not isinstance(component, plain):
                        continue
                    original = str(getattr(component, "text", "") or "")
                    cleaned = sanitize_reply_text(original)
                    if cleaned != original:
                        component.text = cleaned
                        changed = True
            full = str(getattr(event, "_sab_full_reply", "") or "")
            if full:
                cleaned_full = sanitize_reply_text(full)
                if cleaned_full != full:
                    setattr(event, "_sab_full_reply", cleaned_full)
                    changed = True
            if changed:
                self._debug("发送前已剥离思维链")
        except Exception as exc:  # noqa: BLE001 - 清洗失败不阻断发送
            self._debug("发送前清洗异常（按原样发送）：%s", safe_detail(exc))

    async def _observe_evolution(self, view: EventView, reply: str) -> None:
        """消息发送后推进人格演化与状态；顺带把本轮文本增量入时序图谱。

        三件事都在同一处触发，因为它们的输入相同（用户消息 + Bot 回复）、
        时机相同（回复已发出、不影响本轮对话），失败也都不该影响任何东西。
        """
        if self._evolution_service is not None and self._enabled("evolution.enabled"):
            try:
                await self._evolution_service.observe(view, reply)
            except Exception as exc:  # noqa: BLE001
                self._warn("人格演化推进失败：%s", safe_detail(exc))

        if self._forge_service is not None and self._enabled("forge.enabled"):
            try:
                await self._forge_service.touch(view)
            except Exception as exc:  # noqa: BLE001
                self._debug("动态状态推进失败：%s", safe_detail(exc))

        if (
            self._tkg_service is not None
            and self._enabled("latrace.enabled")
            and (self._fusion_settings or {}).get("latrace_ingest_on_write", True)
        ):
            scope = self.memory_scope_for(view) if self._memory_service is not None else None
            if scope is not None and str(view.text or "").strip():
                moment = float(view.timestamp or time.time())
                self._spawn(
                    self._tkg_service.ingest_memory(
                        memory_id=0,
                        content=str(view.text),
                        scope_type=scope.scope_type,
                        scope_id=scope.scope_id,
                        sender_id=str(view.sender_id or ""),
                        created_at=moment,
                        source="dialog",
                        # 微秒时间戳 + 进程内单调序号：同一秒内连发的消息若只截断到秒，
                        # 第二条会命中「同一证据已入库」分支，实体计数与边权重被静默吞掉。
                        evidence_key=(
                            f"dialog:{view.umo}:{moment:.6f}:{self._next_ingest_seq()}"
                        ),
                    ),
                    name="tkg-ingest",
                )

    def _next_ingest_seq(self) -> int:
        """进程内单调递增的入库序号（只用于消除同一时刻的证据键碰撞）。"""
        self._ingest_seq = int(getattr(self, "_ingest_seq", 0)) + 1
        return self._ingest_seq

    def _spawn(self, coro: Any, *, name: str) -> None:
        """把旁路协程丢到后台任务域；无任务域时静默跳过（测试环境）。"""
        if self._scope is None:
            try:
                coro.close()  # type: ignore[union-attr]
            except Exception:  # noqa: BLE001
                pass
            return
        try:
            self._scope.spawn(coro, name=name)
        except Exception as exc:  # noqa: BLE001
            self._debug("后台任务派发失败（%s）：%s", name, safe_detail(exc))

    def _note_activity(self, view: EventView, *, reply_text: str = "") -> None:
        """记录会话活动（供主动交互判断静默）与 Bot 发言（供群聊话题延续）。"""
        if self._proactive_service is not None:
            self._proactive_service.note_activity(view.umo)
        if reply_text and self._group_service is not None:
            self._group_service.record_bot_reply(view.umo, reply_text)

    # ------------------------------------------------------------------ #
    # 记忆采集
    # ------------------------------------------------------------------ #

    def _capture_user_message(self, view: EventView) -> None:
        text = view.text.strip()
        if not text or len(text) < 2:
            return
        if text.startswith(_SKIP_CAPTURE_PREFIXES):
            return
        memory = self._memory_config
        if view.is_group and not (memory and memory.capture_groups):
            return
        if view.is_private and not (memory and memory.capture_private):
            return
        if memory and memory.capture_block and self._capture_blocked(view, memory.capture_block):
            return
        self._queue_buffer(view, f"用户({view.display_user})：{truncate(text, 500)}")

    def _record_member_utterance(self, view: EventView) -> None:
        """把群友原话旁路写入语料表；短句、语气词也保留。

        与记忆缓冲分开的原因：记忆会经过反思/整合改写，语感需要原始标点与语气。
        这里只负责派发，真正的去重、opt-out、容量控制都在 ``MemberStyleService``。
        """
        service = self._member_style_service
        if service is None or self._scope is None:
            return
        coro = service.record_utterance(view)

        async def _task() -> None:
            try:
                await coro
            except Exception as exc:  # noqa: BLE001 - 语料采集失败不影响对话
                self._debug("群友原话采集失败：%s", safe_detail(exc))

        self._scope.spawn(_task(), name="member-utterance")

    @staticmethod
    def _capture_blocked(view: EventView, block: tuple[str, ...]) -> bool:
        """发送者在采集排除名单内（按 ID 精确匹配 / 按昵称关键词包含匹配）。

        排除名单的用途是把其他机器人账号、播报号挡在反思素材之外：它们的输出
        不是"对话"，进缓冲只会污染记忆（实测：游戏 bot 的「全部存入成功！存入
        335.85 金币」这类播报占捕获量的近六分之一）。名单每项同时按 ID 与昵称
        匹配，配置方只需写认识到的那一个标识。
        """
        sender_id = str(view.sender_id or "")
        sender_name = str(view.sender_name or "")
        for item in block:
            if not item:
                continue
            if sender_id and item == sender_id:
                return True
            if sender_name and item in sender_name:
                return True
        return False

    def _queue_buffer(self, view: EventView, line: str) -> None:
        """把缓冲写入放到后台，避免阻塞对话主链路。

        显式传入事件时间戳，保证即使执行顺序有抖动，缓冲顺序仍然正确。
        顺带记录一次身份观测（同一后台任务，不额外增加主链路耗时）。

        双路径去重：同一条消息可能既被全量监听（``on_any_message``）捕获，
        又被对话链路（``on_llm_request``）捕获，两条路几乎同时到达。这里按
        「作用域 + 文本」做短 TTL 去重；同文本在 TTL 内的重复发言会被吞掉，
        属于可接受的代价（换来的是不重复计素材）。
        """
        if self._scope is None or self._memory_service is None:
            return
        scope = self.memory_scope_for(view)
        moment = time.time()
        key = f"{scope.key}|{line}"
        last = self._recent_captures.get(key)
        if last is not None and moment - last < _CAPTURE_DEDUP_TTL:
            return
        self._recent_captures[key] = moment
        while len(self._recent_captures) > _CAPTURE_DEDUP_MAX:
            self._recent_captures.pop(next(iter(self._recent_captures)), None)
        identity = MemoryIdentity.from_view(view)
        timestamp = view.timestamp or time.time()

        async def _task() -> None:
            # 时间断层检测：与上一次入站消息隔得够久，就给下一轮 LLM 请求留一条断档便签
            try:
                presence_key = f"last_inbound:{scope.key}"
                prev = await self._state_store.get(presence_key)
                if prev:
                    gap = time.time() - float(prev)
                    if gap >= _HISTORY_GAP_NOTE_SECONDS:
                        await self._state_store.set(
                            f"gap_note:{scope.key}",
                            {"gap_seconds": gap, "prev_ts": float(prev)},
                        )
                await self._state_store.set(presence_key, time.time())
            except Exception as exc:  # noqa: BLE001 - 断层检测失败不影响采集
                self._debug("时间断层检测异常：%s", safe_detail(exc))
            try:
                await self._memory_service.buffer_episode(
                    scope, line, now=timestamp, identity=identity
                )
                record(METRIC_MEMORY_WRITES)
            except Exception as exc:
                self._warn("写入对话缓冲失败：%s", safe_detail(exc))
            await self._observe_identity(view, scope)

        self._scope.spawn(_task(), name="buffer")

    async def _observe_identity(self, view: EventView, scope: MemoryScope) -> None:
        """记录「这条会话上出现过哪个发送者」，用于判定平台标识是否稳定。

        观测是纯旁路：失败只记 debug 日志，绝不冒泡到对话链路。
        """
        if self._memory_service is None or not self._enabled("memory.enabled"):
            return
        if not self._identity_tracking_enabled():
            return
        await self._memory_service.observe_identity(
            umo=view.umo,
            platform=view.platform,
            sender_id=view.sender_id,
            sender_name=view.sender_name,
            scope=scope,
            user_key=scope.scope_id,
            now=view.timestamp or time.time(),
        )

    def _identity_tracking_enabled(self) -> bool:
        """身份观测开关（默认开：观测是旁路写入，用于判定平台标识是否稳定）。"""
        from .spec.capabilities import get_path

        return bool(get_path(self._config, "basic.identity_tracking", True))

    def memory_scope_for(self, view: EventView) -> MemoryScope:
        """按配置的作用域类型与身份策略解析作用域。

        这是「跨会话识别用户」的落点：``default_scope=user`` 时，作用域键取自
        ``identity_strategy`` 指定的稳定标识（平台 ID / 昵称 / 自动回退），
        而不是会随连接变化的会话 ``umo``。
        """
        config = self._memory_config
        scope_type = config.default_scope if config else ScopeType.SESSION
        if scope_type is not ScopeType.USER:
            return MemoryScope.from_event(scope_type, umo=view.umo, user_id=view.sender_id or "")
        resolved = self.resolve_user_identity(view)
        return MemoryScope.for_user(resolved.user_key)

    def resolve_user_identity(self, view: EventView) -> ResolvedIdentity:
        """按身份策略解析用户键（诊断与面板共用同一份逻辑）。"""
        config = self._memory_config
        strategy = config.identity_strategy if config else DEFAULT_IDENTITY_STRATEGY
        return resolve_identity(
            sender_id=view.sender_id,
            sender_name=view.sender_name,
            strategy=strategy,
        )

    # ------------------------------------------------------------------ #
    # 调度任务
    # ------------------------------------------------------------------ #

    async def _job_maintenance(self) -> None:
        started = time.time()
        stats: dict[str, Any] = {}
        # MaiBot 增强开启时由它统一承担「风格 + 图谱」的衰减，各域只做容量淘汰，
        # 否则同一份权重会被衰减两次。
        unified_decay = (
            self._maibot_service is not None
            and self._enabled("maibot.enabled")
            and self._maibot_service.decay_enabled()
        )
        if self._memory_service is not None and self._enabled("memory.enabled"):
            async with self._gate.write("__maintenance__") if self._gate else _NullGate():
                stats = await self._memory_service.maintain()
        if self._persona_service is not None and self._enabled("persona.style"):
            stats["persona"] = await self._persona_service.maintain(with_decay=not unified_decay)
        if self._graph_service is not None and self._enabled("graph.enabled"):
            stats["graph"] = await self._graph_service.maintain(with_decay=not unified_decay)
        if unified_decay and self._maibot_service is not None:
            stats["maibot"] = await self._maibot_service.maintain()
        if self._monitor_service is not None:
            stats["metrics_purged"] = await self._monitor_service.purge()
        # 融合域维护：衰减写回（可选）→ 时序图谱增量回填 → 演化事件裁剪
        if self._decay_service is not None and self._enabled("fusion.decay"):
            try:
                if self._decay_service.write_back:
                    stats["decay"] = await self._decay_service.apply_retention()
                else:
                    overview = await self._decay_service.overview(limit=1)
                    stats["decay"] = {
                        "mode": "monitor-only",
                        "below_threshold": overview.get("below_threshold", 0),
                    }
            except Exception as exc:  # noqa: BLE001
                self._warn("衰减维护失败：%s", safe_detail(exc))
        if self._tkg_service is not None and self._enabled("latrace.enabled"):
            try:
                # 边衰减先行（迁移方案 §1.1-A）：旧关系降权/软失效后，增量回填才不会被
                # 单调累积的历史权重压住
                stats["tkg_decay"] = await self._tkg_service.decay_edges(
                    half_life_days=float((self._fusion_settings or {}).get("tkg_half_life_days") or 30.0)
                )
            except Exception as exc:  # noqa: BLE001
                self._warn("TKG 边衰减失败：%s", safe_detail(exc))
            try:
                stats["tkg"] = await self._tkg_service.rebuild(limit=300)
            except Exception as exc:  # noqa: BLE001
                self._warn("时序图谱回填失败：%s", safe_detail(exc))
        if self._metis_agent is not None and self._enabled("metis.enabled"):
            try:
                stats["metis"] = await self._metis_agent.run()
            except Exception as exc:  # noqa: BLE001
                self._warn("元认知巡检失败：%s", safe_detail(exc))
        if self._evolution_service is not None and self._db is not None:
            try:
                keep = int((self._fusion_settings or {}).get("evolution_keep") or 2000)
                await self._db.execute(
                    "DELETE FROM persona_events WHERE id NOT IN"
                    " (SELECT id FROM persona_events ORDER BY created_at DESC LIMIT ?)",
                    (max(100, keep),),
                )
            except Exception as exc:  # noqa: BLE001
                self._warn("演化事件裁剪失败：%s", safe_detail(exc))
        self._info("每日维护完成：%s", stats)
        self._trace(
            "job.maintenance",
            trace_id=f"job:maintenance:{int(started)}",
            duration_ms=(time.time() - started) * 1000,
            summary=f"每日维护完成（{len(stats)} 项）",
            payload=stats,
        )

    async def _job_callback_queue(self) -> None:
        """回访队列投递：取出到期项，经宿主发送；失败退避重试。

        投递是「另一条发送链路」吗？不是——它复用宿主 ``send_message``，
        与 ProactiveService 的发送同源；这里只负责队列语义（到期 / 状态 / 重试）。
        """
        service = self._queue_service
        if service is None or not self._enabled("basic.enabled"):
            return
        try:
            due = await service.due(limit=5)
        except Exception as exc:  # noqa: BLE001
            self._warn("读取回访队列失败：%s", safe_detail(exc))
            return
        if not due:
            return
        for item in due:
            umo = str(item.get("umo") or "")
            if not umo:
                await service.mark(int(item["id"]), "skipped", error="缺少会话 UMO")
                continue
            text = str(item.get("content") or "").strip()
            if not text:
                await service.mark(int(item["id"]), "skipped", error="内容为空")
                continue
            try:
                sent = bool(await self._harness.host.send_message(umo, text))
            except Exception as exc:  # noqa: BLE001
                sent = False
                attempts = int(item.get("attempts") or 0) + 1
                status = "skipped" if attempts >= 3 else "pending"
                await service.mark(
                    int(item["id"]), status, error=safe_detail(exc), bump_attempt=True
                )
                record(METRIC_PROACTIVE_SKIPPED)
                continue
            if sent:
                record(METRIC_PROACTIVE_SENT)
                await service.mark(int(item["id"]), "sent")
                self._info("回访已发送（%s）：%s", umo, truncate(text, 40))
            else:
                attempts = int(item.get("attempts") or 0) + 1
                status = "skipped" if attempts >= 3 else "pending"
                await service.mark(int(item["id"]), status, error="发送失败", bump_attempt=True)
                record(METRIC_PROACTIVE_SKIPPED)

    async def _job_reflection_scan(self) -> None:
        if self._memory_service is None or self._reflection_service is None:
            return
        if self._memories is None:
            return

        try:
            scopes = await self._memories.all_scopes(status="buffered")
        except Exception as exc:
            self._warn("枚举待反思作用域失败：%s", safe_detail(exc))
            return

        if not scopes:
            self._debug("没有待反思的作用域")
            return

        eligible = 0
        skipped: list[str] = []
        for scope_type, scope_id in scopes:
            scope = MemoryScope(ScopeType.parse(scope_type), scope_id)
            try:
                should, reason = await self._reflection_service.should_run(scope)
            except Exception as exc:
                self._warn("反思条件判定失败（%s）：%s", scope.key, safe_detail(exc))
                continue
            if not should:
                skipped.append(f"{scope.key}（{reason}）")
                continue
            eligible += 1
            await self._run_reflection(scope, reason)

        self._log_reflection_scan(eligible, skipped)

    def _log_reflection_scan(self, eligible: int, skipped: list[str]) -> None:
        """输出本次反思扫描的结论（含跳过原因）。

        「为什么没反思」必须是后台可见的事实，而不是只能靠开 ``basic.debug_log`` 猜：
        有作用域达标时逐次记录（反思本身低频），全部跳过时按 ``_REFLECTION_SKIP_LOG_INTERVAL``
        节流，避免每轮扫描都刷同样一行。
        """
        if not skipped:
            self._info("反思扫描：%s 个作用域达标，全部执行", eligible)
            return

        detail = "；".join(skipped[:_REFLECTION_SKIP_DETAIL_MAX])
        if len(skipped) > _REFLECTION_SKIP_DETAIL_MAX:
            detail += f"；…另有 {len(skipped) - _REFLECTION_SKIP_DETAIL_MAX} 个"
        if eligible:
            self._info("反思扫描：%s 个作用域达标、%s 个跳过 → %s", eligible, len(skipped), detail)
            self._reflection_skip_logged_at = time.time()
            return

        now = time.time()
        if now - self._reflection_skip_logged_at < _REFLECTION_SKIP_LOG_INTERVAL:
            self._debug("反思扫描：%s 个作用域全部跳过 → %s", len(skipped), detail)
            return
        self._reflection_skip_logged_at = now
        self._info("反思扫描：%s 个作用域全部跳过 → %s", len(skipped), detail)

    async def _run_reflection(self, scope: MemoryScope, reason: str) -> None:
        assert self._reflection_service is not None
        gate_key = f"reflect:{scope.key}"
        try:
            if self._gate is not None:
                async with self._gate.write(gate_key):
                    outcome = await self._reflection_service.reflect(scope, reason=reason)
            else:
                outcome = await self._reflection_service.reflect(scope, reason=reason)
        except Exception as exc:
            self._warn("反思执行异常（%s）：%s", scope.key, safe_detail(exc))
            return
        if outcome.error:
            self._warn("反思（%s）：%s", scope.key, outcome.summary())
        else:
            self._info("反思（%s）：%s", scope.key, outcome.summary())
        if outcome.produced:
            record(METRIC_MEMORY_WRITES, count=int(outcome.produced))

    async def _job_weekly_insight(self) -> None:
        if self._reflection_service is None or self._journals_repo is None:
            return
        try:
            scopes = await self._journals_repo.all_scopes()
        except Exception as exc:
            self._warn("枚举周记作用域失败：%s", safe_detail(exc))
            return

        for scope_type, scope_id in scopes:
            scope = MemoryScope(ScopeType.parse(scope_type), scope_id)
            try:
                outcome = await self._reflection_service.weekly_reflect(scope)
            except Exception as exc:
                self._warn("周度洞察异常（%s）：%s", scope.key, safe_detail(exc))
                continue
            self._info("周度洞察（%s）：%s", scope.key, outcome.summary())

    async def _job_consolidation(self) -> None:
        """定时记忆整合：把零散的低价值记忆聚合为更精炼的记忆。"""
        service = self._consolidation_service
        if service is None:
            return
        try:
            await service.run_once()
        except Exception as exc:  # 定时任务异常不得外溢
            self._debug("记忆整合任务异常：%s", safe_detail(exc))

    async def _job_proactive_daily(self) -> None:
        """计划轨：每天固定时间尝试发起一次主动消息。"""
        await self._run_proactive(TRACK_DAILY)

    async def _job_proactive_idle(self) -> None:
        """空闲轨：会话静默足够久时尝试发起一次主动消息。"""
        await self._run_proactive(TRACK_IDLE)

    async def _run_proactive(self, kind: str) -> None:
        service = self._proactive_service
        if service is None or not self._enabled("proactive.enabled"):
            return
        attempts = await service.run_track(kind)
        sent = [item for item in attempts if item.sent]
        record(METRIC_PROACTIVE_SENT, count=len(sent))
        record(METRIC_PROACTIVE_SKIPPED, count=max(0, len(attempts) - len(sent)))
        if sent:
            self._info("主动交互（%s）：成功发送 %s 个会话", kind, len(sent))

    async def _job_jargon_scan(self) -> None:
        """黑话扫描：逐个「有候选词统计」的会话推断词义。"""
        service = self._persona_service
        if service is None or not self._enabled("persona.jargon"):
            return
        for scope in service.jargon.tracked_scopes():
            try:
                if self._gate is not None:
                    async with self._gate.write(f"jargon:{scope.key}"):
                        outcome = await service.scan_jargon(scope)
                else:
                    outcome = await service.scan_jargon(scope)
            except Exception as exc:  # 单会话失败不影响其它会话
                self._warn("黑话扫描异常（%s）：%s", scope.key, safe_detail(exc))
                continue
            if outcome.ran:
                self._info("黑话扫描（%s）：%s", scope.key, outcome.summary())

    # ------------------------------------------------------------------ #
    # 运行监控埋点
    # ------------------------------------------------------------------ #

    def _on_llm_call(
        self, purpose: str, ok: bool, duration_ms: float, usage: Any, blocked: bool
    ) -> None:
        """LLM 网关回调：调用次数/耗时/token/错误/预算拒绝。"""
        record(METRIC_LLM_CALLS)
        record(METRIC_LLM_LATENCY_MS, total=duration_ms)
        if blocked:
            record(METRIC_LLM_BUDGET_BLOCKED)
        elif not ok:
            record(METRIC_LLM_ERRORS)
        tokens = int(getattr(usage, "total", 0) or 0) if usage is not None else 0
        if tokens:
            record(METRIC_LLM_TOKENS, total=float(tokens))

    def _on_rerank(self, source: str, ok: bool, duration_ms: float, candidates: int) -> None:
        """重排序回调：调用次数/耗时/候选数/失败（失败后已由检索层回退）。"""
        record(METRIC_RERANK_CALLS)
        record(METRIC_RERANK_LATENCY_MS, total=duration_ms)
        if ok:
            record(METRIC_RERANK_CANDIDATES, total=float(candidates))
        else:
            record(METRIC_RERANK_FAILURES)

    def _on_job(self, key: str, ok: bool, duration_ms: float) -> None:
        """调度器回调：任务运行次数/失败次数/耗时。"""
        record(METRIC_SCHEDULER_RUNS)
        record(METRIC_SCHEDULER_DURATION_MS, total=duration_ms)
        if not ok:
            record(METRIC_SCHEDULER_FAILURES)

    def _on_graph_indexed(self, entities: int) -> None:
        """图谱索引回调。"""
        record(METRIC_GRAPH_INDEXED, count=max(0, int(entities)))

    async def _refresh_gauges(self) -> None:
        """刷新 gauge 型指标（当前值，而非累计值）。"""
        if self._memories is not None:
            try:
                total = await self._memories.count_all(status="active")
                record(METRIC_MEMORY_TOTAL, gauge=float(total))
            except Exception as exc:  # 指标刷新失败不影响主流程
                self._debug("刷新记忆总量指标失败：%s", safe_detail(exc))
        if self._reviews_repo is not None:
            try:
                pending = await self._reviews_repo.count_all_pending()
                record(METRIC_REVIEW_PENDING, gauge=float(pending))
            except Exception as exc:
                self._debug("刷新待审指标失败：%s", safe_detail(exc))
        if self._graph_service is not None and self._enabled("graph.enabled"):
            try:
                stats = await self._graph_service.stats()
                record(METRIC_GRAPH_ENTITIES, gauge=float(stats.get("entities") or 0))
            except Exception as exc:
                self._debug("刷新图谱指标失败：%s", safe_detail(exc))

    async def _job_monitor_flush(self) -> None:
        """把内存指标批量落盘（小时桶，分钟级刷新足够）。"""
        service = self._monitor_service
        if service is None:
            return
        await self._refresh_gauges()
        written = await service.flush()
        if written:
            self._debug("运行指标落盘：%s 行", written)

    async def _job_review_auto(self) -> None:
        """自动审核：规则先审，必要时模型兜底。"""
        service = self._auto_review_service
        if service is None or not self._enabled("review.auto"):
            return
        try:
            outcome = await service.run_once()
        except Exception as exc:  # 审核失败不影响其它任务
            self._warn("自动审核异常：%s", safe_detail(exc))
            return
        if outcome.approved:
            record(METRIC_REVIEW_AUTO_APPROVED, count=outcome.approved)
        if outcome.rejected:
            record(METRIC_REVIEW_AUTO_REJECTED, count=outcome.rejected)
        if outcome.scanned:
            self._info("自动审核：%s", outcome.summary())

    # ------------------------------------------------------------------ #
    # 待审队列（统一入口）
    # ------------------------------------------------------------------ #

    async def pending_reviews(
        self,
        scope: MemoryScope,
        *,
        limit: int = 20,
        offset: int = 0,
        origin: str = "",
    ) -> list[dict[str, Any]]:
        """读取待审队列（含反思与拟人化学习两类来源）。"""
        if self._reviews_repo is None:
            return []
        rows = await self._reviews_repo.list_pending(
            retrieval_scopes(scope), limit=limit, offset=offset, origin=origin
        )
        return summarize_reviews(rows)

    async def pending_reviews_all(
        self, *, limit: int = 50, offset: int = 0, origin: str = ""
    ) -> list[dict[str, Any]]:
        """跨作用域读取待审队列（面板默认视角）。"""
        if self._reviews_repo is None:
            return []
        rows = await self._reviews_repo.list_all_pending(limit=limit, offset=offset, origin=origin)
        return summarize_reviews(rows)

    async def pending_count(self, scope: MemoryScope | None = None, *, origin: str = "") -> int:
        """待审总数（面板分页与统计用）。"""
        if self._reviews_repo is None:
            return 0
        if scope is None:
            return await self._reviews_repo.count_all_pending(origin=origin)
        return await self._reviews_repo.count_pending(retrieval_scopes(scope), origin=origin)

    async def pending_origins(self) -> list[str]:
        """待审队列出现过的来源（供面板筛选）。"""
        if self._reviews_repo is None:
            return []
        return await self._reviews_repo.distinct_origins()

    async def approve_review(self, review_id: int) -> tuple[bool, str]:
        """审批一条待审记录：拟人化学习来源由本域落地，其余交给反思域。"""
        service = self._persona_service
        if service is not None:
            handled, message = await service.approve(review_id)
            if handled:
                return True, message
        reflection = self._reflection_service
        if reflection is None:
            return False, ""
        memory_id = await reflection.approve(review_id)
        if memory_id is None:
            return False, ""
        return True, f"已写入记忆 #{memory_id}"

    async def reject_review(self, review_id: int) -> bool:
        """驳回一条待审记录（来源无关：只改状态，不落地）。"""
        if self._reviews_repo is None:
            return False
        return await self._reviews_repo.set_status(review_id, "rejected", at=time.time())

    async def _auto_approve(self, review_id: int) -> tuple[bool, str]:
        """自动审核的批准回调：复用统一审批入口，并补写判定者留痕。"""
        handled, message = await self.approve_review(review_id)
        if handled:
            await self._mark_decided_by(review_id)
        return handled, message

    async def _auto_reject(self, review_id: int) -> bool:
        """自动审核的驳回回调：复用统一驳回入口，并补写判定者留痕。"""
        rejected = await self.reject_review(review_id)
        if rejected:
            await self._mark_decided_by(review_id)
        return rejected

    async def _mark_decided_by(self, review_id: int) -> None:
        if self._reviews_repo is None:
            return
        try:
            await self._reviews_repo.mark_decided_by(review_id, "auto")
        except Exception as exc:  # 留痕失败不影响审批结果
            self._debug("写入自动审核留痕失败：%s", safe_detail(exc))

    # ------------------------------------------------------------------ #
    # 对外状态
    # ------------------------------------------------------------------ #

    def coexist_report(self) -> dict[str, Any]:
        """列出同样挂 ``on_llm_request`` 的其它插件（只读诊断）。

        多套记忆 / 人设插件同时注入会让提示词线性膨胀，也让行为不可归因。这里把
        事实摆出来，但不做自动裁决：关掉哪一套应由用户决定。
        """
        try:
            from .harness.astrbot_coexist import describe, llm_request_plugins

            plugins = llm_request_plugins(exclude=str(getattr(self._star, "name", "") or ""))
            summary = describe(plugins)
            return {
                "others": plugins,
                "count": len(plugins),
                "summary": summary,
                "hint": (
                    f"以下插件同样注入 LLM 上下文，可能与本插件重复：{summary}。"
                    "如出现提示词过长或记忆互相矛盾，可考虑只保留一套。"
                )
                if plugins
                else "",
            }
        except Exception as exc:  # noqa: BLE001  探测失败绝不影响状态输出
            self._debug("共驻探测失败：%s", safe_detail(exc))
            return {"others": [], "count": 0, "summary": "", "hint": ""}

    def _rerank_status(self) -> dict[str, Any]:
        """重排序能力概览（供命令与面板展示）。"""
        config = self._memory_config
        if config is None:
            return {}
        gateway = self._harness.rerank if self._harness is not None else None
        available = False
        model = ""
        if gateway is not None:
            try:
                available = bool(gateway.available)
                model = gateway.model() if available else ""
            except Exception as exc:  # 状态查询失败不应影响 status
                self._debug("读取重排序状态失败：%s", safe_detail(exc))
        enabled = self._enabled("memory.rerank_enabled")
        state = self._retriever.rerank_note if self._retriever is not None else "未启用"
        # 「配置里开着」和「真的在用」是两回事：没有可用提供商时检索会静默走本地
        # 词法重排。这里把落差显式说出来，避免用户以为精排已生效。
        degraded = ""
        if enabled and not available:
            degraded = (
                "重排序已开启但没有可用的重排序提供商，本次检索走本地词法重排"
                f"（rerank_fallback={config.rerank_fallback}）"
            )
        return {
            "enabled": enabled,
            "available": available,
            "model": model,
            "provider_id": config.rerank_provider_id,
            "fallback": config.rerank_fallback,
            "candidates": config.rerank_candidates,
            "weight": config.rerank_weight,
            "state": state,
            "degraded": degraded,
        }

    async def _identity_status(self) -> dict[str, Any]:
        """身份与作用域的现状摘要（``/sab status`` 与面板共用）。"""
        config = self._memory_config
        summary: dict[str, Any] = {
            "scope_type": config.default_scope.value if config else "session",
            "strategy": config.identity_strategy if config else DEFAULT_IDENTITY_STRATEGY,
            "tracking": self._identity_tracking_enabled(),
            "umo_count": 0,
            "hint": "",
        }
        if self._memory_service is None:
            return summary
        try:
            report = await self._memory_service.identity_observations(limit=200)
        except Exception as exc:
            summary["hint"] = f"身份观测读取失败：{safe_detail(exc)}"
            return summary
        analysis = report.get("analysis") or {}
        summary["umo_count"] = len(report.get("items") or [])
        summary["verdict"] = analysis.get("verdict", "empty")
        summary["hint"] = analysis.get("hint", "")
        return summary

    async def status(self, *, umo: str = "") -> dict[str, Any]:
        """汇总运行状态，供命令与面板使用。

        ``umo`` 非空时附带该会话的群聊冷却/配额与主动交互状态（命令侧使用）。
        """
        memory_stats: dict[str, Any] = {}
        if self._memory_service is not None:
            try:
                # 跨作用域统计（与面板总览同一口径）。此前用 global 作用域，
                # /sab status 显式「正式 111 条」而面板显示 302，容易被误判成丢数据。
                memory_stats = await self._memory_service.stats_all()
            except Exception as exc:
                memory_stats = {"error": safe_detail(exc)}

        scheduler = self._scheduler.snapshot() if self._scheduler is not None else []
        budget = self._budget.snapshot() if self._budget is not None else {}
        group = self._group_service.snapshot() if self._group_service is not None else {}
        proactive = (
            self._proactive_service.snapshot() if self._proactive_service is not None else {}
        )
        persona: dict[str, Any] = {}
        if self._persona_service is not None:
            persona = self._persona_service.snapshot()
            try:
                counts = await self._persona_service.stats()
                persona["counts"] = {
                    "style": counts.style,
                    "jargon": counts.jargon,
                    "affinity": counts.affinity,
                }
            except Exception as exc:
                persona["counts"] = {"error": safe_detail(exc)}
        graph: dict[str, Any] = {}
        if self._graph_service is not None:
            graph = {"enabled": self._enabled("graph.enabled")}
            try:
                graph.update(await self._graph_service.stats())
            except Exception as exc:
                graph["error"] = safe_detail(exc)
        review: dict[str, Any] = {}
        if self._auto_review_service is not None:
            review = {
                "enabled": self._enabled("review.auto"),
                "use_llm": bool(self._review_config and self._review_config.use_llm),
            }
            try:
                review.update(await self._auto_review_service.stats())
            except Exception as exc:
                review["error"] = safe_detail(exc)
        monitor: dict[str, Any] = {}
        if self._monitor_service is not None:
            monitor = await self._monitor_service.snapshot()
        maibot = self._maibot_service.snapshot() if self._maibot_service is not None else {}
        # 融合域状态（群聊拟人化）：各模块自报，读不到就是空 dict，不影响总览
        fusion = await self._fusion_status.health() if self._fusion_status is not None else {}
        members: dict[str, Any] = {}
        if self._members_service is not None:
            try:
                members = await self._members_service.stats()
            except Exception as exc:  # noqa: BLE001
                members = {"error": safe_detail(exc)}
        if self._member_style_service is not None:
            try:
                members["style"] = await self._member_style_service.stats()
            except Exception as exc:  # noqa: BLE001
                members["style"] = {"error": safe_detail(exc)}
        rerank = self._rerank_status()
        identity = await self._identity_status()
        if umo:
            if self._group_service is not None:
                group = {**group, "session": self._group_service.session_snapshot(umo)}
            if self._proactive_service is not None:
                proactive = {
                    **proactive,
                    "session": await self._proactive_service.session_snapshot(umo),
                }
            if self._persona_service is not None:
                persona = {
                    **persona,
                    "session": await self._persona_service.session_counts(umo),
                }
        return {
            "ready": self._ready,
            "plugin_version": __version__,
            "framework": compat.diagnostics(),
            "capabilities": dict(self._effective_capabilities),
            "degraded": [
                {"capability": key, "reason": reason} for key, reason in self._degraded_reasons
            ],
            "memory": memory_stats,
            "scheduler": scheduler,
            "budget": budget,
            "context": (
                self._context_governor.snapshot() if self._context_governor is not None else {}
            ),
            "group": group,
            "proactive": proactive,
            "persona": persona,
            "graph": graph,
            "review": review,
            "monitor": monitor,
            "maibot": maibot,
            "fusion": fusion,
            "members": members,
            "rerank": rerank,
            "identity": identity,
            "config_migration": self._config_migration,
            "coexist": self.coexist_report(),
            "pending_tasks": self._scope.pending_count() if self._scope is not None else 0,
            "database": str(self._db.path) if self._db is not None else "",
            "fts": bool(self._db.fts_available) if self._db is not None else False,
        }

    # ------------------------------------------------------------------ #
    # 日志
    # ------------------------------------------------------------------ #

    def _report_startup(self) -> None:
        enabled = [key for key, value in self._effective_capabilities.items() if value]
        self._info("Super_AstrBot 已就绪；生效能力：%s", "、".join(enabled) or "无")
        for key, reason in self._degraded_reasons:
            self._info("能力未生效：%s（%s）", key, reason)
        if PromptOverrides.REJECTED:
            self._warn(
                "以下自定义提示词因缺少必填占位符被忽略，已回退内置默认：%s",
                "、".join(sorted(PromptOverrides.REJECTED)),
            )
        if self._enabled("group.enabled") and not GROUP_FILTER_AVAILABLE:
            self._warn(
                "群聊语义已开启，但当前 AstrBot 缺少 custom_filter/EventMessageType 符号，"
                "该能力不会生效（其余功能不受影响）。"
            )
        if self._enabled("memory.capture") and not PASSIVE_CAPTURE_AVAILABLE:
            self._warn(
                "全量素材采集已开启，但当前 AstrBot 缺少 CustomFilter 符号，"
                "采集不会生效（只有被唤醒那一轮的消息会进缓冲）。"
            )
        elif self._enabled("memory.capture") and not capture_sink_ready():
            self._warn(
                "全量素材采集已开启，但采集回调未装配：请把这条日志与 /sab status 一并反馈。"
            )

    def _info(self, message: str, *args: Any) -> None:
        self._trace_log("info", message, *args)
        if self._logger is not None:
            self._logger.info(message, *args)

    def _warn(self, message: str, *args: Any) -> None:
        self._trace_log("warn", message, *args)
        if self._logger is not None:
            self._logger.warning(message, *args)

    def _error(self, message: str, *args: Any) -> None:
        self._trace_log("error", message, *args)
        if self._logger is not None:
            self._logger.error(message, *args)

    def _debug(self, message: str, *args: Any) -> None:
        # 镜像先行：trace 档「完全输出」，控制台仍按 debug_log 开关决定是否打印
        self._trace_log("debug", message, *args)
        if self._logger is None:
            return
        from .spec.capabilities import get_path

        if not get_path(self._config, "basic.debug_log", False):
            return
        self._logger.debug(message, *args)


class _NullGate:
    """``async with`` 占位：无门闸时保持调用形状一致。"""

    async def __aenter__(self) -> None:
        return None

    async def __aexit__(self, *exc_info: Any) -> bool:
        return False
