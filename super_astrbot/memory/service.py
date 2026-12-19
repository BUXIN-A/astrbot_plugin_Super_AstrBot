"""记忆服务：对上层（commands / learning / context 钩子）暴露的稳定门面。

分层意图：

- ``commands`` / ``learning`` 只调用本服务，不直接碰仓储与检索器；
- 本服务负责「作用域解析 → 检索 → 格式化 → 注入 → 访问计数」的完整动作，
  使钩子代码保持极薄。
"""

from __future__ import annotations

import asyncio
import re
import time
from typing import Any, Sequence

from ..harness.protocols import InjectResult
from ..spec.errors import safe_detail
from ..spec.scopes import (
    MemoryScope,
    RecallFilter,
    ScopeType,
    parse_recall_dsl,
    retrieval_scopes,
)
from ..storage import (
    DEFAULT_JOURNAL_SORT,
    DEFAULT_MEMORY_SORT,
    IdentityRepository,
    JournalRepository,
    MemoryRepository,
)
from ..support import normalize_text, tokenize
from .config import INJECTION_DISABLED, INJECTION_SYSTEM, MemoryConfig
from .formatter import build_memory_body, format_search_results
from .identity import MemoryIdentity, describe_observation
from .lifecycle import MemoryLifecycle
from .models import (
    ALL_KINDS,
    KIND_EPISODE,
    KIND_FACT,
    SOURCE_CAPTURE,
    SOURCE_MANUAL,
    SOURCE_WEEKLY,
    STATUS_ACTIVE,
    STATUS_ARCHIVED,
    STATUS_BUFFERED,
    STATUS_FORGOTTEN,
    STATUS_PENDING,
    MemoryDraft,
    MemoryItem,
)
from .retriever import HybridRetriever, RetrievalResult
from .retriever.base import Candidate, RouteOutcome

_FLOW_BOOST = 0.05
"""Flow 话题命中的加分（RiverMemo「重塑」阶段的轻量实现，量级与 journal_boost 相当）。"""

_TKG_EXTRA_WEIGHT = 0.35
"""TKG 图扩展记忆的权重上限系数。

扩展条目不能靠 0 分永远排在主路之后（那样一旦 top_k 截断就完全失效），也不能
压过强相关的主路结果——取 0.35 让它只在中低分区参与竞争。
"""

_RECALL_TIMEOUT_SECONDS = 20.0
"""整次召回的外层超时（秒）。

检索路内部已有 6s 超时，但向量调用若卡在不可取消的 HTTP 请求上，「取消」可能
迟迟不生效；这层兜底保证命令/对话一定拿到结果，而不是无限等待。
"""

_BUFFER_CLEANUP_EVERY = 20
"""每写入 N 条缓冲才执行一次「裁剪 + 过期清理」。

每条消息都清理会造成写放大（两条 DELETE，其中一条还带子查询）；
按条数节流后由每日维护任务兜底，缓冲不会失控。
"""

_MAX_TRACKED_SCOPES = 512
"""缓冲写入计数器的作用域上限，超出即整体重置，避免长跑后字典无限膨胀。"""

_EVENT_DATE_RE = re.compile(r"(?:\d{1,2}月\d{1,2}日|\d{4}[-/年]\d{1,2}[-/月]\d{1,2})")
_EVENT_TIME_PREFIX_RE = re.compile(
    r"^(?:今天|昨天|前天|昨晚|今早|今晨|上午|下午|晚上|早上|中午|凌晨|刚刚|刚才)"
)
"""识别「事件流水」型事实：正文含日期、或以时间词开头。

说话人档案的 A+B 档只放稳定信息（称呼 / 身份 / 关系 / 偏好 / 约定），事件流水
交给「相关才召回」通道——把事件事实注进档案，模型就会拿它当谈资（实测：档案里
放了「10月4日晚，他来问醒着吗」，模型张口就是「上次你问完我醒没醒」）。
"""


def _scope_of_row(row: Any) -> MemoryScope | None:
    """从记忆行还原作用域；字段缺失时返回 ``None``（跳过依赖作用域的索引）。"""
    item = MemoryItem.from_row(row)
    if not item.scope_type:
        return None
    return MemoryScope(ScopeType.parse(item.scope_type), item.scope_id)


def _consume_task_exception(task: asyncio.Task) -> None:
    """消化被放弃任务的异常，避免 "Task exception was never retrieved" 噪声。"""
    if task.cancelled():
        return
    try:
        task.exception()
    except Exception:  # noqa: BLE001
        pass


def _looks_like_event_record(content: str) -> bool:
    """判断一条事实是否属于「事件流水」（带日期 / 时间词的事件记录）。"""
    text = (content or "").strip()
    if not text:
        return True
    return bool(_EVENT_DATE_RE.search(text) or _EVENT_TIME_PREFIX_RE.match(text))


class MemoryService:
    """记忆领域唯一对外入口。"""

    def __init__(
        self,
        *,
        config: MemoryConfig,
        lifecycle: MemoryLifecycle,
        retriever: HybridRetriever,
        memories: MemoryRepository,
        journals: JournalRepository,
        injector: Any | None = None,
        embedding: Any | None = None,
        identities: IdentityRepository | None = None,
        tkg: Any | None = None,
        logger: Any | None = None,
    ) -> None:
        self._config = config
        self._lifecycle = lifecycle
        self._retriever = retriever
        self._memories = memories
        self._journals = journals
        self._injector = injector
        self._embedding = embedding
        self._identities = identities
        self._tkg = tkg
        self._logger = logger
        self._buffer_writes: dict[str, int] = {}
        # 写入重试队列（app 装配后注入；None = 直写，测试与旧路径不受影响）
        self.write_queue: Any | None = None

    async def _queued_write(
        self, op_type: str, payload: dict[str, Any], fn: Any
    ) -> Any:
        """经重试队列执行写库（未接队列时直写；失败语义由队列保持——耗尽后照常抛出）。"""
        queue = self.write_queue
        if queue is None:
            return await fn()
        return await queue.run(op_type, payload, fn)

    @property
    def config(self) -> MemoryConfig:
        return self._config

    def set_tkg_service(self, tkg: Any | None) -> None:
        """装配完成后注入时序图谱服务（TKG 在记忆服务之后创建，走二次注入）。"""
        self._tkg = tkg
        cleaner = getattr(tkg, "clear_memories", None) if tkg is not None else None
        self._lifecycle.set_tkg_cleaner(cleaner)

    @property
    def route_names(self) -> list[str]:
        return self._retriever.route_names

    # ------------------------------------------------------------------ #
    # 写入
    # ------------------------------------------------------------------ #

    async def remember(self, draft: MemoryDraft) -> int:
        """写入一条正式记忆。"""
        return await self._queued_write(
            "remember",
            {
                "scope": f"{draft.scope_type}:{draft.scope_id}",
                "kind": draft.kind,
                "chars": len(draft.content),
            },
            lambda: self._lifecycle.add(draft),
        )

    async def remember_text(
        self,
        scope: MemoryScope,
        content: str,
        *,
        kind: str = KIND_FACT,
        importance: float = 0.5,
        confidence: float = 0.8,
        source: str = SOURCE_MANUAL,
        tags: Sequence[str] | None = None,
        status: str = STATUS_ACTIVE,
        identity: MemoryIdentity | None = None,
        created_at: float | None = None,
        updated_at: float | None = None,
        last_access_at: float | None = None,
        access_count: int | None = None,
    ) -> int:
        """便捷写入：直接给作用域与文本。

        ``identity`` 记录说话者（平台 ID / 昵称 / 来源会话），是「跨会话识别用户」
        与历史归因的依据；不传则留空（例如反思产出这类派生记忆）。

        ``created_at`` / ``updated_at`` / ``last_access_at`` / ``access_count`` 仅在
        导入历史数据时传入——不传就按写入时刻算。**导入备份必须传**，否则恢复出来的
        记忆会全部盖上导入时间，时间线与衰减判断随之失真。
        """
        who = identity or MemoryIdentity()
        return await self._lifecycle.add(
            MemoryDraft(
                scope_type=scope.scope_type.value,
                scope_id=scope.scope_id,
                content=content.strip(),
                kind=kind,
                importance=importance,
                confidence=confidence,
                source=source,
                tags=list(tags or []),
                status=status,
                sender_id=who.sender_id,
                sender_name=who.sender_name,
                origin_umo=who.origin_umo or scope.scope_id,
                created_at=created_at,
                updated_at=updated_at,
                last_access_at=last_access_at,
                access_count=access_count,
            )
        )

    async def buffer_episode(
        self,
        scope: MemoryScope,
        text: str,
        *,
        source: str = SOURCE_CAPTURE,
        tags: Sequence[str] | None = None,
        now: float | None = None,
        identity: MemoryIdentity | None = None,
    ) -> int | None:
        """把一段对话放入缓冲（不建索引、不参与检索），作为反思原料。"""
        content = (text or "").strip()
        if not content:
            return None
        moment = now if now is not None else time.time()
        who = identity or MemoryIdentity()
        draft = MemoryDraft(
            scope_type=scope.scope_type.value,
            scope_id=scope.scope_id,
            content=content,
            kind=KIND_EPISODE,
            importance=0.1,
            confidence=0.6,
            source=source,
            tags=list(tags or []),
            status=STATUS_BUFFERED,
            sender_id=who.sender_id,
            sender_name=who.sender_name,
            origin_umo=who.origin_umo or scope.scope_id,
        )
        memory_id = await self._queued_write(
            "capture_buffered",
            {"scope": scope.scope_id, "sender": who.sender_id, "chars": len(content)},
            lambda: self._lifecycle.add(draft, index=False, with_vector=False),
        )
        await self._maybe_cleanup_buffer(scope, now=moment)
        return memory_id

    async def _maybe_cleanup_buffer(self, scope: MemoryScope, *, now: float) -> None:
        """按写入条数节流地裁剪与清理缓冲（见 ``_BUFFER_CLEANUP_EVERY``）。"""
        if len(self._buffer_writes) > _MAX_TRACKED_SCOPES:
            self._buffer_writes.clear()
        key = scope.key
        writes = self._buffer_writes.get(key, 0) + 1
        if writes < _BUFFER_CLEANUP_EVERY:
            self._buffer_writes[key] = writes
            return
        self._buffer_writes[key] = 0
        await self._lifecycle.trim_buffer([scope])
        await self._lifecycle.purge_buffer([scope], now=now)

    async def buffer_material(self, scope: MemoryScope, *, limit: int = 50) -> list[MemoryItem]:
        """取出待反思的对话缓冲（跨「当前作用域 + 全局」）。"""
        scopes = retrieval_scopes(scope)
        rows = await self._memories.list_by_status(
            scopes, status=STATUS_BUFFERED, limit=limit, ascending=True
        )
        return [MemoryItem.from_row(row) for row in rows]

    async def consume_buffer(self, ids: Sequence[int], *, now: float | None = None) -> int:
        """标记缓冲已被反思消费（归档，不再重复参与反思）。"""
        return await self._lifecycle.archive(ids, now=now)

    async def count_buffer(self, scope: MemoryScope) -> int:
        """待反思的缓冲条数（当前作用域 + 全局并集）。

        注意：这不是「该用户的全部缓冲」。``default_scope=session`` 时每个会话各自成域，
        本方法只看得到调用方所在的那个域（外加全局），跨会话的缓冲总量见
        ``count_buffer_total``。
        """
        return await self._memories.count_by_status(retrieval_scopes(scope), STATUS_BUFFERED)

    async def count_buffer_total(self) -> int:
        """全库待反思缓冲总数（跨所有作用域与用户）。

        供反思触发判定做「聚合兜底」：缓冲按会话分片时，单个会话可能长期达不到轮数阈值，
        但总量其实早已足够。
        """
        return await self._memories.count_by_status_all(STATUS_BUFFERED)

    async def delete(self, ids: Sequence[int]) -> int:
        return await self._lifecycle.forget(ids)

    async def archive(self, ids: Sequence[int]) -> int:
        """把若干条记忆归档（不参与检索）。整合后用。

        与 ``consume_buffer`` 的区别：那是「消费反思缓冲」的语义入口，本方法是
        通用归档；内部同样走 ``MemoryLifecycle.archive``。
        """
        if not ids:
            return 0
        return await self._lifecycle.archive(list(ids))

    async def consolidation_candidates(
        self, *, max_importance: float, created_before: float, limit: int = 500
    ) -> list[MemoryItem]:
        """整合候选（供 ConsolidationService 使用）。"""
        rows = await self._memories.list_consolidation_candidates(
            max_importance=max_importance, created_before=created_before, limit=limit
        )
        return [MemoryItem.from_row(row) for row in rows]

    async def latest_reflection_episode(
        self, scope: MemoryScope, *, within_days: float, now: float | None = None
    ) -> MemoryItem | None:
        """取当前作用域（含全局并集）内最近一条反思产出的叙事记忆。

        供反思服务做「叙事续写」：找到就传给模型合并，找不到则新起一条。
        """
        moment = now if now is not None else time.time()
        row = await self._memories.latest_reflection_episode(
            retrieval_scopes(scope), created_after=moment - max(0.0, within_days) * 86400.0
        )
        return None if row is None else MemoryItem.from_row(row)

    # ------------------------------------------------------------------ #
    # 检索与注入
    # ------------------------------------------------------------------ #

    async def recall(
        self,
        scope: MemoryScope,
        query: str,
        *,
        limit: int | None = None,
        now: float | None = None,
        speaker_name: str = "",
        user_scope: MemoryScope | None = None,
        flow_topic: str = "",
    ) -> RetrievalResult:
        """召回相关记忆（跨「当前作用域 + 说话人 user 域 + 全局」）。

        ``user_scope`` 是当前说话人的用户作用域（跨会话识人）：对话链路传入后，
        user 域记忆并入召回并集——``default_scope`` 切到 session/global 后，
        ``default_scope=user`` 时期写入的存量记忆不再召不回。
        命令检索 / 面板试召回不传该参数，行为不变。

        ``speaker_name`` 与 ``user_scope`` 同时非空时（仅对话链路传入），额外做两件事：

        1. 带出说话人本人的**档案**（A+B 档：身份/关系层 + 一段叙事兜底，
           不含带日期的事件流水），保证换群、换话题时「此人是谁」不依赖
           文本相似度碰运气，同时不让模型拿到"昨天发生了什么"式的翻账素材；
        2. 写入 ``speaker_note``，明确告知模型当前说话人是谁、怎么用这份档案。

        查询里的 ``[[topic::锂盐]]`` 式标记（VCP diarybook DSL 的兼容写法）会被
        解析为作用域过滤：先照常召回，再按标记过滤（tags / 正文 / 发送者命中）。
        没有标记时行为与原来完全一致（向后兼容）。

        ``flow_topic`` 非空时（Flow 对话流传入），命中话题词元的记忆获得小幅加分，
        让「同一情境」的记忆在融合排序里排到前面。
        """
        text, dsl_filters = parse_recall_dsl(query)
        result = await self._recall_with_timeout(
            scope,
            text,
            dsl_filters=dsl_filters,
            flow_topic=flow_topic,
            limit=limit,
            now=now,
            user_scope=user_scope,
        )
        if speaker_name and user_scope is not None:
            result.speaker_note = (
                f"【当前说话人】{speaker_name}（ID {user_scope.scope_id}）。"
                "你认识对方：用自然的称呼与语气体现即可，不要主动提起过去发生的"
                "具体事件（对方问起时再回忆），也不要出现「你是谁」「初次见面」这类话。"
            )
            try:
                profile = await self._speaker_profile(user_scope, speaker_name)
            except Exception as exc:  # 档案保底失败不影响正常召回
                self._warn("说话人档案召回失败：%s", exc)
                profile = []
            if profile:
                # 档案不并入记忆列表：它走独立的 system_prompt 注入域（说话人档案），
                # 与「背景参考、可忽略」的记忆块分开，保证认人信息以一等身份进入主对话。
                result.speaker_block = build_memory_body(
                    profile, max_chars=self._config.max_injected_chars // 3
                )
        return result

    async def _recall_with_timeout(
        self,
        scope: MemoryScope,
        text: str,
        *,
        dsl_filters: Sequence[RecallFilter],
        flow_topic: str,
        limit: int | None,
        now: float | None,
        user_scope: MemoryScope | None = None,
    ) -> RetrievalResult:
        """给**整条召回流水线**套外层超时（检索 + DSL + Flow + TKG 扩展）。

        与检索路自己的 6s 超时互补：若某一步卡在不可取消的调用上（实测向量
        Embedding 与 TKG 扩展段都可能偶发挂起），``asyncio.wait_for`` 可能一直
        等取消完成；这里用 ``asyncio.wait``，到点取消并**不再等待**，保证调用方
        一定拿到降级结果。
        """
        task = asyncio.ensure_future(
            self._recall_core(
                scope,
                text,
                dsl_filters=dsl_filters,
                flow_topic=flow_topic,
                limit=limit,
                now=now,
                user_scope=user_scope,
            )
        )
        done, pending = await asyncio.wait({task}, timeout=_RECALL_TIMEOUT_SECONDS)
        if pending:
            task.cancel()
            task.add_done_callback(_consume_task_exception)
            self._warn("记忆召回超时（>%.0fs），本次返回空结果", _RECALL_TIMEOUT_SECONDS)
            return RetrievalResult(
                query=text,
                degraded=f"检索超时（>{_RECALL_TIMEOUT_SECONDS:.0f}s），已返回空结果",
            )
        try:
            return task.result()
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # 检索失败降级为空，不把异常抛给对话链路
            self._warn("记忆召回异常：%s", safe_detail(exc))
            return RetrievalResult(query=text, degraded=f"检索失败：{safe_detail(exc)}")

    async def _recall_core(
        self,
        scope: MemoryScope,
        text: str,
        *,
        dsl_filters: Sequence[RecallFilter],
        flow_topic: str,
        limit: int | None,
        now: float | None,
        user_scope: MemoryScope | None = None,
    ) -> RetrievalResult:
        result = await self._retriever.search(
            retrieval_scopes(scope, user=user_scope), text, limit=limit, now=now
        )
        self._debug("召回阶段：检索完成（%d 条）", len(result.items))
        if dsl_filters:
            self._apply_dsl_filters(result, dsl_filters)
        if flow_topic:
            self._apply_flow_bias(result, flow_topic)
            # 偏置改了分数就必须重排：否则注入顺序与分数脱节（面板/why 看起来自相矛盾）。
            result.items.sort(key=lambda item: item.score, reverse=True)
        self._debug("召回阶段：DSL/Flow 完成，进入 TKG 扩展")
        await self._expand_via_tkg(
            result,
            scope,
            filters=dsl_filters,
            top_k=max(1, int(limit or self._retriever.top_k)),
            user_scope=user_scope,
        )
        self._debug("召回阶段：TKG 扩展完成（%d 条）", len(result.items))
        if flow_topic:
            result.items.sort(key=lambda item: item.score, reverse=True)
        return result

    # ------------------------------------------------------------------ #
    # RiverMemo 嫁接：DSL 过滤 / Flow 偏置 / TKG 图扩展
    # ------------------------------------------------------------------ #

    @staticmethod
    def _matches_filter(item: MemoryItem, tag: str, filter_type: str) -> bool:
        """单条记忆是否命中一个 DSL 过滤条件。

        - ``topic`` / ``diary`` / ``tag``：命中 tags 或正文包含；
        - ``person``：命中发送者（ID / 昵称）或正文包含。
        """
        text = (item.content or "").strip()
        tags = {str(entry or "").strip().lower() for entry in (item.tags or [])}
        if filter_type == "person":
            if tag in {str(item.sender_id or "").lower(), str(item.sender_name or "").lower()}:
                return True
        return tag in tags or (bool(tag) and tag in text)

    def _apply_dsl_filters(self, result: RetrievalResult, filters: Sequence[RecallFilter]) -> None:
        """召回后按 DSL 过滤（§5：只回忆某日记本 / 某主题 / 某人）。

        任一条件命中即保留（条件之间是「或」）；全部过滤掉时如实清空并在
        ``degraded`` 里说明原因，不静默回退成未过滤结果——那会让用户以为
        ``[[topic::锂盐]]`` 失效了其实是没过滤。
        """
        kept = [
            item
            for item in result.items
            if any(
                self._matches_filter(item, entry.tag, entry.scope_type) for entry in filters
            )
        ]
        if len(kept) != len(result.items):
            note = "、".join(f"{entry.scope_type}::{entry.tag}" for entry in filters)
            if kept:
                result.degraded = (result.degraded + "；" if result.degraded else "") + (
                    f"DSL 过滤（{note}）保留 {len(kept)}/{len(result.items)} 条"
                )
            else:
                result.degraded = (result.degraded + "；" if result.degraded else "") + (
                    f"DSL 过滤（{note}）后无命中"
                )
            result.items = kept

    @staticmethod
    def _apply_flow_bias(result: RetrievalResult, flow_topic: str) -> None:
        """Flow 话题偏置（§7）：命中话题词元的记忆小幅加分。"""
        topic_tokens = [token for token in tokenize(flow_topic) if token]
        if not topic_tokens or not result.items:
            return
        for item in result.items:
            content_tokens = set(tokenize(item.content or ""))
            if not content_tokens:
                continue
            overlap = sum(1 for token in topic_tokens if token in content_tokens)
            if overlap > 0:
                boost = _FLOW_BOOST * (overlap / len(topic_tokens))
                item.score = round(item.score + boost, 6)
                item.score_breakdown["flow_boost"] = round(boost, 6)

    async def _expand_via_tkg(
        self,
        result: RetrievalResult,
        scope: MemoryScope,
        *,
        filters: Sequence[RecallFilter] = (),
        top_k: int = 0,
        user_scope: MemoryScope | None = None,
    ) -> None:
        """TKG 图扩展召回（§1.3 / RiverMemo「扩张」阶段）。

        主路召回的是「正文相似」的记忆：与查询强相关的旧记忆若正文不含查询词，
        就永远召不回。TKG 边记录了实体共现关系，把已召回记忆的图上邻居补进结果，
        并在 ``score_breakdown`` 标注 ``source=tkg`` 与 ``via=经哪个实体召回``，
        同时追加一个合成的 ``tkg`` RouteOutcome，让 ``/sab why`` 的路线汇总可见。

        三条硬约束（之前都缺失）：

        1. **任何失败不得影响主召回**：``expand`` 与 ``get_many`` 都在同一个 try 内；
        2. **DSL 过滤同样作用于扩展结果**：``[[topic::锂盐]]`` 之后不能再混入别的记忆；
        3. **总量受 top_k 约束**：扩展不是「无限追加」，最终注入条数不超过 top_k，
           扩展记忆按图权重参与排序竞争（权重归一到 [0,1] 后乘以保守系数）。
        """
        tkg = self._tkg
        if tkg is None or not result.items:
            return
        try:
            self._debug("TKG 扩展：开始（种子 %d 条）", len(result.items))
            extra = await tkg.expand(
                memory_ids=[item.id for item in result.items],
                scope=scope,
                user_scope=user_scope,
            )
            extra_ids = [int(mid) for mid in (extra.get("extra_ids") or []) if int(mid) > 0]
            self._debug("TKG 扩展：expand 返回 %d 条", len(extra_ids))
            if not extra_ids:
                return
            via: dict[int, str] = {}
            for key, value in (extra.get("via") or {}).items():
                try:
                    via[int(key)] = str(value or "")
                except (TypeError, ValueError):
                    continue
            weights: dict[int, float] = {}
            for key, value in (extra.get("weights") or {}).items():
                try:
                    weights[int(key)] = float(value)
                except (TypeError, ValueError):
                    continue
            existing = {item.id for item in result.items}
            wanted = [mid for mid in extra_ids if mid not in existing]
            if not wanted:
                return
            rows = await self._memories.get_many(wanted)
            self._debug("TKG 扩展：get_many 返回 %d 行", len(rows))
            allowed_scopes = {
                (item.scope_type.value, item.scope_id)
                for item in retrieval_scopes(scope, user=user_scope)
            }
            peak = max(weights.values(), default=0.0) or 1.0
            appended: list[MemoryItem] = []
            for row in rows:
                item = MemoryItem.from_row(row)
                if item.status != STATUS_ACTIVE or item.id in existing:
                    continue
                # 作用域再校验一次：TKG 里可能残留迁移前的旧证据（跨用户泄漏路径）。
                if (item.scope_type, item.scope_id) not in allowed_scopes:
                    continue
                # DSL 过滤同样作用于扩展记忆：过滤后的召回不能混入无关条目。
                if filters and not any(
                    self._matches_filter(item, entry.tag, entry.scope_type) for entry in filters
                ):
                    continue
                item.score = round(_TKG_EXTRA_WEIGHT * (weights.get(item.id, 0.0) / peak), 6)
                item.score_breakdown = {
                    "source": "tkg",
                    "via": via.get(item.id, ""),
                    "relevance": item.score,
                    "importance": round(min(1.0, max(0.0, float(item.importance))), 6),
                }
                appended.append(item)
                existing.add(item.id)
            if not appended:
                return
            result.items.extend(appended)
            result.items.sort(key=lambda item: item.score, reverse=True)
            if top_k > 0:
                # 扩展不得突破 top_k：超出的条目直接丢弃，而不是全塞给模型。
                result.items = result.items[:top_k]
            result.outcomes.append(
                RouteOutcome(
                    route="tkg",
                    candidates=[
                        Candidate(memory_id=item.id, rank=index, route="tkg")
                        for index, item in enumerate(appended)
                    ],
                )
            )
        except Exception as exc:  # 图扩展是增强，任何失败都只记日志
            self._warn("TKG 图扩展召回失败：%s", exc)

    async def _speaker_profile(
        self, scope: MemoryScope, speaker_name: str = "", *, limit: int = 3
    ) -> list[MemoryItem]:
        """说话人档案（A+B 档）：身份/关系层 + 一段叙事兜底，**不含事件流水**。

        只查说话人自己的作用域（不并集全局），只取正式记忆（``status=active``）。

        挑选规则：

        - **A 身份/关系层**：只保留「稳定信息」类事实（称呼、身份、关系、偏好、
          约定），剔除带日期 / 时刻的**事件型事实**（见
          ``_EVENT_DATE_RE`` / ``_EVENT_TIME_PREFIX_RE``）——事件流水一旦注入，
          模型就会拿它当谈资；且必须与眼前这个人有关（正文归一化后包含其
          名字 / ID），避免「档案说是 A 的事、注语说是眼前人」的自相矛盾
          （灰度实测：bot 对聊过的老熟人回「你是谁」；事件档案实测：模型回
          「上次你问完我醒没醒」）。
        - **B 叙事兜底**：此人若有一段成型叙事（≥50 字），附上作为「相处连续性」
          的底料——叙事是"印象"而非"流水账"，被逐条引用的风险低得多。优先取
          提到其名字 / ID 的那段。

        事件细节仍可经「相关召回」通道进入对话：对方聊到某话题时按相似度召回，
        属于「谈到才想起」，而不是每句都翻账。
        """
        rows = await self._memories.list_recent((scope,), limit=24, status=STATUS_ACTIVE)
        items = [MemoryItem.from_row(row) for row in rows]
        keys = [normalize_text(k) for k in (speaker_name, scope.scope_id) if k]

        def _mentions(item: MemoryItem) -> bool:
            if not keys:
                return False
            text = normalize_text(item.content or "")
            return any(key and key in text for key in keys)

        stable = [
            item
            for item in items
            if item.kind != KIND_EPISODE
            and not _looks_like_event_record(item.content)
            and _mentions(item)
        ]
        picked = stable[: max(1, limit - 1)]

        episodes = [
            item for item in items if item.kind == KIND_EPISODE and len(item.content.strip()) >= 50
        ]
        named_episodes = [item for item in episodes if _mentions(item)]
        if named_episodes:
            picked.append(named_episodes[0])
        elif episodes:
            picked.append(episodes[0])
        return picked

    def build_body(self, result: RetrievalResult, *, max_chars: int | None = None) -> str:
        """把检索结果格式化为注入正文（不含边界标记）。"""
        budget = max_chars if max_chars is not None else self._config.max_injected_chars
        return build_memory_body(result.items, max_chars=budget)

    async def inject(self, request: Any, result: RetrievalResult) -> InjectResult:
        """把记忆注入到 LLM 请求对象中，并更新访问计数。"""
        method = self._config.injection_method
        if method == INJECTION_DISABLED:
            return InjectResult(applied=False, reason="配置为仅检索不注入")
        if not result.items:
            return InjectResult(applied=False, reason="无可用记忆")

        body = self.build_body(result)
        if not body:
            return InjectResult(applied=False, reason="记忆正文为空")

        if self._injector is None:
            return InjectResult(applied=False, reason="注入器不可用")

        # extra_user_content 使用 auto 模式：优先临时内容块，宿主不支持时回退系统提示词，
        # 避免因框架版本差异导致「配了却不生效」。
        prefer = "system_prompt" if method == INJECTION_SYSTEM else "auto"
        inject_result = self._injector.inject(request, [body], prefer=prefer)
        if inject_result.applied:
            await self.touch(result.items)
        return inject_result

    async def touch(self, items: Sequence[MemoryItem], *, now: float | None = None) -> None:
        """更新访问计数（用于强化常被使用的记忆）。"""
        ids = [item.id for item in items if item.id > 0]
        if not ids:
            return
        moment = now if now is not None else time.time()
        try:
            await self._memories.touch_access(ids, moment)
        except Exception as exc:  # 计数失败不影响对话
            self._warn("更新记忆访问计数失败：%s", exc)

    # ------------------------------------------------------------------ #
    # 查询与统计
    # ------------------------------------------------------------------ #

    async def get_memory(self, memory_id: int) -> MemoryItem | None:
        """按 ID 取一条记忆（面板详情用）。"""
        record = await self._memories.get(memory_id)
        return None if record is None else MemoryItem.from_row(record)

    async def list_memories(
        self,
        scope: MemoryScope,
        *,
        offset: int = 0,
        limit: int = 20,
        keyword: str = "",
    ) -> list[MemoryItem]:
        rows = await self._memories.list_page(
            retrieval_scopes(scope), offset=offset, limit=limit, keyword=keyword
        )
        return [MemoryItem.from_row(row) for row in rows]

    async def list_journals(
        self, scope: MemoryScope, *, offset: int = 0, limit: int = 20
    ) -> list[dict[str, Any]]:
        return await self._journals.list_page(retrieval_scopes(scope), offset=offset, limit=limit)

    async def stats(self, scope: MemoryScope) -> dict[str, Any]:
        scopes = retrieval_scopes(scope)
        active = await self._memories.count(scopes, status=STATUS_ACTIVE)
        buffered = await self._memories.count_by_status(scopes, STATUS_BUFFERED)
        journals = await self._journals.count(scopes)
        return {
            "scope": scope.key,
            "scopes": [item.key for item in scopes],
            "active": active,
            "buffered": buffered,
            "journals": journals,
            "routes": self.route_names,
            "vector_available": bool(
                self._embedding is not None and getattr(self._embedding, "available", False)
            ),
            "injection_method": self._config.injection_method,
        }

    async def list_all(
        self,
        *,
        offset: int = 0,
        limit: int = 20,
        keyword: str = "",
        status: str = STATUS_ACTIVE,
        exclude_status: str = "",
        kind: str = "",
        source: str = "",
        sender_id: str = "",
        tier: str = "",
        sort: str = DEFAULT_MEMORY_SORT,
    ) -> list[MemoryItem]:
        """跨作用域列出记忆（面板总览用）。``exclude_status`` 用于反向排除。"""
        rows = await self._memories.list_all_page(
            offset=offset,
            limit=limit,
            keyword=keyword,
            status=status,
            exclude_status=exclude_status,
            kind=kind,
            source=source,
            sender_id=sender_id,
            tier=tier,
            sort=sort,
        )
        return [MemoryItem.from_row(row) for row in rows]

    async def count_filtered(
        self,
        *,
        status: str = STATUS_ACTIVE,
        exclude_status: str = "",
        kind: str = "",
        source: str = "",
        keyword: str = "",
        sender_id: str = "",
        tier: str = "",
    ) -> int:
        """与 ``list_all`` 同条件的总数。"""
        return await self._memories.count_filtered(
            status=status,
            exclude_status=exclude_status,
            kind=kind,
            source=source,
            keyword=keyword,
            sender_id=sender_id,
            tier=tier,
        )

    async def list_weeklies(
        self, *, offset: int = 0, limit: int = 20, keyword: str = ""
    ) -> list[MemoryItem]:
        """列出每周总结（周度洞察产出，``source=weekly_reflection``）。"""
        return await self.list_all(
            offset=offset, limit=limit, keyword=keyword, source=SOURCE_WEEKLY
        )

    async def count_weeklies(self, *, keyword: str = "") -> int:
        return await self.count_filtered(keyword=keyword, source=SOURCE_WEEKLY)

    async def export_weeklies(self) -> list[dict[str, Any]]:
        """导出全部每周总结（面板导出 JSON 用）。"""
        return await self._memories.export_by_source(SOURCE_WEEKLY)

    async def export_all_memories(self) -> list[dict[str, Any]]:
        """导出全部有效记忆（排除已遗忘与对话缓冲，备份用）。"""
        return await self._memories.export_visible()

    async def update_content(
        self,
        memory_id: int,
        content: str,
        *,
        at: float | None = None,
        kind: str | None = None,
        status: str | None = None,
        importance: float | None = None,
        confidence: float | None = None,
        tags: Sequence[str] | None = None,
    ) -> bool:
        """更新记忆正文（及可选属性）并重建索引。

        面板的结构化编辑会一次提交正文 / 类型 / 状态 / 重要度 / 置信度 / 标签：
        正文变化必须重建关键词与向量索引，其余字段只做原位更新。
        行不存在或内容为空时返回 ``False``，面板据此提示而不是假装成功。
        """
        text = (content or "").strip()
        if not text:
            return False
        try:
            target = int(memory_id)
        except (TypeError, ValueError):
            return False
        moment = at if at is not None else time.time()
        row = await self._memories.get(target)
        if row is None:
            return False

        fields: dict[str, Any] = {"content": text, "updated_at": moment}
        if kind is not None:
            token = str(kind).strip()
            if token in ALL_KINDS:
                fields["kind"] = token
        if status is not None:
            token = str(status).strip()
            if token in {
                STATUS_ACTIVE,
                STATUS_BUFFERED,
                STATUS_PENDING,
                STATUS_ARCHIVED,
                STATUS_FORGOTTEN,
            }:
                fields["status"] = token
        for key, value in (("importance", importance), ("confidence", confidence)):
            if value is None:
                continue
            try:
                fields[key] = round(max(0.0, min(1.0, float(value))), 4)
            except (TypeError, ValueError):
                continue
        if tags is not None:
            fields["tags"] = [str(item).strip() for item in tags if str(item).strip()][:32]

        await self._memories.update_fields(target, **fields)
        if text != str(row.get("content") or ""):
            await self._lifecycle.refresh_indexes(
                target, text, now=moment, scope=_scope_of_row(row)
            )
        return True

    async def list_all_journals(
        self,
        *,
        offset: int = 0,
        limit: int = 20,
        keyword: str = "",
        sort: str = DEFAULT_JOURNAL_SORT,
        entry_type: str = "",
    ) -> list[dict[str, Any]]:
        return await self._journals.list_all_page(
            offset=offset, limit=limit, keyword=keyword, sort=sort, entry_type=entry_type
        )

    async def count_all_journals(self, *, keyword: str = "", entry_type: str = "") -> int:
        """现实桥记录总数（跨作用域，面板统计用）。"""
        return await self._journals.count_all(keyword=keyword, entry_type=entry_type)

    # ------------------------------------------------------------------ #
    # 身份与作用域维护
    # ------------------------------------------------------------------ #

    async def observe_identity(
        self,
        *,
        umo: str,
        platform: str = "",
        sender_id: str = "",
        sender_name: str = "",
        scope: MemoryScope | None = None,
        user_key: str = "",
        now: float | None = None,
    ) -> None:
        """记录一次身份观测；仓储缺失时静默跳过（不影响主链路）。"""
        if self._identities is None or not umo:
            return
        moment = now if now is not None else time.time()
        try:
            await self._identities.observe(
                umo=umo,
                platform=platform,
                sender_id=sender_id,
                sender_name=sender_name,
                scope_type=scope.scope_type.value if scope else "",
                scope_id=scope.scope_id if scope else "",
                user_key=user_key,
                now=moment,
            )
        except Exception as exc:  # 观测失败绝不能影响对话
            if self._logger is not None:
                self._logger.debug("身份观测写入失败：%s", exc)

    async def identity_observations(self, *, limit: int = 200) -> dict[str, Any]:
        """身份观测明细 + 稳定性判定（面板「身份诊断」用）。"""
        if self._identities is None:
            return {"items": [], "total": 0, "analysis": describe_observation([])}
        rows = await self._identities.list_all(limit=limit)
        return {
            "items": rows,
            "total": await self._identities.count(),
            "analysis": describe_observation(rows),
        }

    async def clear_identity_observations(self) -> int:
        if self._identities is None:
            return 0
        return await self._identities.clear()

    async def scope_distribution(self, *, limit: int = 50) -> dict[str, Any]:
        """记忆作用域分布（迁移前必须先看这张表）。"""
        return await self._memories.scope_distribution(limit=limit)

    async def migrate_scope(
        self,
        *,
        to: str,
        from_scope_type: str = "",
        ids: Sequence[int] | None = None,
        only_attributed: bool = True,
        dry_run: bool = True,
    ) -> dict[str, int]:
        """按策略迁移记忆作用域（详见 ``MemoryRepository.migrate_scope``）。"""
        return await self._memories.migrate_scope(
            to=to,
            from_scope_type=from_scope_type,
            ids=ids,
            only_attributed=only_attributed,
            dry_run=dry_run,
        )

    async def migrate_journal_scope(
        self, *, scope_type: str, to_scope_type: str, to_scope_id: str, dry_run: bool = True
    ) -> dict[str, int]:
        """现实桥记录的同步迁移（与记忆迁移配套调用）。"""
        return await self._journals.migrate_scope(
            scope_type=scope_type,
            to_scope_type=to_scope_type,
            to_scope_id=to_scope_id,
            dry_run=dry_run,
        )

    async def stats_all(self) -> dict[str, Any]:
        """全局统计（面板总览用）。"""
        return {
            "active": await self._memories.count_all(status=STATUS_ACTIVE),
            "buffered": await self._memories.count_all(status=STATUS_BUFFERED),
            "pending": await self._memories.count_all(status=STATUS_PENDING),
            "archived": await self._memories.count_all(status=STATUS_ARCHIVED),
            "journals": await self._journals.count_all(),
            "routes": self.route_names,
            "vector_available": bool(
                self._embedding is not None and getattr(self._embedding, "available", False)
            ),
            "injection_method": self._config.injection_method,
        }

    def format_results(self, result: RetrievalResult, *, with_score: bool = False) -> str:
        """命令回显格式化。"""
        return format_search_results(result.items, with_score=with_score)

    # ------------------------------------------------------------------ #
    # 维护
    # ------------------------------------------------------------------ #

    async def maintain(self, *, now: float | None = None) -> dict[str, Any]:
        return await self._lifecycle.maintain(now=now)

    async def backfill_vectors(self, *, now: float | None = None, batch: int = 200) -> dict[str, int]:
        """为历史缺向量的记忆补建向量（``/sab reindex --vectors`` 与启动回填共用）。"""
        return await self._lifecycle.backfill_vectors(now=now, batch=batch)

    async def repair(self) -> int:
        return await self._lifecycle.repair_incomplete_writes()

    async def reindex(self, scope: MemoryScope | None = None) -> dict[str, Any]:
        """重建索引，并把「为什么没建向量」一并说清楚。

        向量路不可用时 ``vectorized`` 恒为 0；不解释原因的话，运维只会看到
        「重建完成、向量 0 条」而误以为插件坏了——实际是没配嵌入提供商。
        """
        scopes = retrieval_scopes(scope) if scope is not None else None
        stats: dict[str, Any] = dict(await self._lifecycle.reindex(scopes))
        vector_ready = bool(
            self._embedding is not None and getattr(self._embedding, "available", False)
        )
        stats["vector_ready"] = vector_ready
        if vector_ready:
            stats["note"] = ""
        else:
            stats["note"] = (
                "向量路未启用：未检测到可用的嵌入提供商，本次只重建了关键词索引。"
                "在插件配置的「记忆与检索」里指定嵌入模型后重试即可。"
            )
        return stats

    async def reindex_keywords(self, *, clear: bool = False) -> dict[str, int]:
        """只重建关键词索引（恢复后的索引补偿，不调用嵌入接口）。

        ``clear=True`` 对应覆盖恢复：先清空 FTS 再按新正文重建。
        """
        return await self._lifecycle.reindex_keywords(clear=clear)

    async def reset_scope(self, scope: MemoryScope) -> dict[str, int]:
        """清空某作用域的记忆（含正式记忆与对话缓冲）。

        只作用于传入的这一个作用域：全局作用域必须在显式传入
        ``MemoryScope.global_scope()`` 时才会被清空。
        注意不能用 ``retrieval_scopes(scope)`` —— 它的语义是「检索时并集」，
        总会附带全局作用域，会让一次会话级重置连带删掉全局共享记忆。
        """
        scopes = (scope,)
        forgotten = 0
        buffered = 0

        while True:
            rows = await self._memories.list_recent(scopes, limit=200)
            if not rows:
                break
            ids = [int(row["id"]) for row in rows]
            forgotten += await self._lifecycle.forget(ids)
            if len(ids) < 200:
                break

        while True:
            rows = await self._memories.list_by_status(scopes, status=STATUS_BUFFERED, limit=200)
            if not rows:
                break
            ids = [int(row["id"]) for row in rows]
            buffered += await self._lifecycle.forget(ids)
            if len(ids) < 200:
                break

        return {"active": forgotten, "buffered": buffered}

    def _debug(self, message: str, *args: Any) -> None:
        if self._logger is not None and hasattr(self._logger, "debug"):
            self._logger.debug(message, *args)

    def _warn(self, message: str, *args: Any) -> None:
        if self._logger is not None:
            self._logger.warning(message, *args)
