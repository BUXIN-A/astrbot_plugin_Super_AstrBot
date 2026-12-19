"""反思式自我学习：把对话缓冲与周记提炼为长期记忆。

闭环：
``对话缓冲( buffered )`` → 反思模型 → 结构化洞察 → ``待审`` 或 ``正式记忆( active )``
→ 缓冲归档 → 写 ``reflection_logs`` 留痕。

可靠性约定：

- 反思**永远不影响正常对话**：任何异常都被吞掉并记录，只返回结构化结果；
- 触发条件可预测：缓冲条数（单作用域 ≥ ``min_messages``，或全库聚合 ≥ ``trigger_rounds``）
  / 时间间隔 / 冷却三重约束；
- 产出可追溯：每条写入的记忆都能通过 ``reflection_logs.id`` 对应到本次运行。
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Any, Sequence

from ..harness.protocols import LlmGateway
from ..journal import JournalService
from ..memory import (
    KIND_EPISODE,
    KIND_INSIGHT,
    SOURCE_REFLECTION,
    SOURCE_WEEKLY,
    MemoryDraft,
    MemoryItem,
    MemoryService,
)
from ..spec.errors import LlmError, safe_detail
from ..spec.scopes import MemoryScope, retrieval_scopes
from ..storage import ReflectionRepository, ReviewRepository
from ..support import parse_payload, truncate
from .config import (
    MODE_BOTH,
    MODE_INTERVAL,
    MODE_ROUNDS,
    STAGE_DIALECTIC,
    STAGE_REDTEAM,
    ReflectionConfig,
)
from .prompts import (
    REFLECTION_SYSTEM,
    build_dialectic_prompt,
    build_redteam_prompt,
    build_reflection_prompt,
    build_summary_prompt,
    build_weekly_prompt,
    dialectic_system,
    ensure_kind_valid,
    parse_insights,
    parse_reflection,
    redteam_system,
    reflection_system,
    summary_stage_system,
    weekly_system,
)

_TRANSCRIPT_LINE_MAX = 200
_TRANSCRIPT_TOTAL_MAX = 6000

_NARRATIVE_WINDOW_DAYS = 365.0
"""叙事续写窗口：只续写这个天数内创建的旧叙事，更早的另起一条新叙事。

原先为 14 天，导致「一条生命线」每两周被强制切断、重开一条新叙事——
实测同一批用户身上留下 9 条互不知晓的平行叙事。放宽到一年后，
续写是否继续由「叙事是否还在生长」决定，而不是由日历决定。
"""

_PREVIOUS_MAX = 4000
"""传给模型的旧叙事上限：给压缩重写留出足够素材，又不至于撑爆上下文。"""

_COMPRESS_THRESHOLD = 3500
"""旧叙事超过这个长度时，把「续写」换成「压缩重写」。

living memory 的关键不是无限堆字，而是像人一样：骨架长期保留，
细节只留最近的。否则叙事一定撞上正文上限然后被截断/封存。
"""

_GROUP_SOLO_MIN_MATERIAL = 12
"""群聊里完全没有 Bot 发言时，允许写第三人称叙事所需的最少素材行数。

少于这个行数说明只是几句零星独白，第三人称叙事也写不出东西，
降级为事实提炼即可。
"""

_BOT_RATIO_FLOOR = 0.15
"""Bot 发言占比下限：低于此值且素材很短时，判定为「单边独白」而非一场对话。"""

_CAPTURE_USER_PREFIX = "用户("
_CAPTURE_BOT_PREFIX = "我："


def classify_material_sides(material: Sequence[Any]) -> tuple[int, int]:
    """按采集前缀把对话缓冲分成「用户侧 / Bot 侧」两堆。

    返回 ``(用户侧行数, Bot 侧行数)``。采集写入的行恒以「用户(昵称)：」或
    「我：」开头（见 ``app._capture_user_message`` / ``on_after_message_sent``），
    两者都缺说明素材来源异常，按 0 处理。
    """
    user_lines = 0
    bot_lines = 0
    for item in material:
        content = str(getattr(item, "content", "") or "")
        if content.startswith(_CAPTURE_USER_PREFIX):
            user_lines += 1
        elif content.startswith(_CAPTURE_BOT_PREFIX):
            bot_lines += 1
    return user_lines, bot_lines


def is_group_material(material: Sequence[Any]) -> bool:
    """素材是否来自群聊（按 ``origin_umo`` 判定，形如 ``平台:GroupMessage:群号``）。"""
    for item in material:
        umo = str(getattr(item, "origin_umo", "") or "")
        if "GroupMessage" in umo:
            return True
    return False


def group_context_note(material: Sequence[Any]) -> str:
    """群聊素材的上下文附注：明确「其他成员发言不在记录内」。私聊素材返回空串。

    按用户分桶采集后，任何人的转写都只有本人与助手的行——不写明这一点，
    模型会把「TA 回应群里别人的一句话」脑补成「TA 在和我对话」（实测案例：
    记忆 #1189 把群聊方向不明的一句话编成了与 Bot 的一对一对话）。
    """
    if not is_group_material(material):
        return ""
    return (
        "【上下文说明】以下素材来自群聊，只包含这一位成员与助手（「我」）的发言，"
        "群里其他成员说了什么并不在记录内。TA 的某句话可能是在回应其他群友或整个群，"
        "而不是在对你说话；转写里没有依据时，严禁断言 TA 在和你对话。"
    )


def _clip_narrative(text: str, limit: int) -> str:
    """裁剪旧叙事：留头（早期关系）也留尾（最近细节），中间省略。

    直接 ``truncate`` 只保留开头，等于每次续写都把「最近发生了什么」丢掉，
    压缩重写会因此越写越空。头部 35% / 尾部 65% 是「骨架 + 近况」的折中。
    """
    if len(text) <= limit:
        return text
    head = int(limit * 0.35)
    tail = limit - head
    omitted = len(text) - limit
    return f"{text[:head]}\n……（中间省略 {omitted} 字）……\n{text[-tail:]}"


def _build_previous_block(previous: MemoryItem | None) -> str:
    """构造续写上下文块；没有可续写的旧叙事时为空串。

    旧叙事足够长时不再「续写合并」，而是「压缩重写」：保留时间线与关系变化的
    骨架，只留最近一段的细节。这样叙事可以长期生长而不会撞上正文上限，
    也不会因为一次截断丢掉早期的重要关系。
    """
    if previous is None or not str(previous.content or "").strip():
        return ""
    raw = str(previous.content).strip()
    body = _clip_narrative(raw, _PREVIOUS_MAX)
    if len(raw) >= _COMPRESS_THRESHOLD:
        instruction = (
            "这条旧叙事已经很长了。请**压缩重写**：保留时间线与关系变化的骨架"
            "（谁在什么时候、关系怎么变），只保留最近一段时间的细节，"
            "删掉重复、寒暄与没有后续的琐事；再把下面的新对话并入同一条叙事。\n\n"
        )
    else:
        instruction = "请把这条旧叙事与下面的新对话**续写合并**为一条更完整的叙事。\n\n"
    return (
        "你在更早时候为同一对象写下的叙事记忆如下（其中记录的事件发生在这段对话之前）：\n\n"
        f"<previous_summary>\n{body}\n</previous_summary>\n\n" + instruction
    )


@dataclass
class ReflectionOutcome:
    """一次反思的结果快照。"""

    ran: bool
    reason: str = ""
    produced: int = 0
    pending: int = 0
    log_id: int = 0
    error: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    def summary(self) -> str:
        if not self.ran:
            return f"未执行：{self.reason}"
        if self.error:
            return f"执行失败：{self.error}"
        return f"执行完成：写入 {self.produced} 条，待审 {self.pending} 条"


class ReflectionService:
    """反思服务。"""

    def __init__(
        self,
        *,
        config: ReflectionConfig,
        memory_service: MemoryService,
        journals: JournalService,
        reflections: ReflectionRepository,
        reviews: ReviewRepository,
        llm: LlmGateway,
        logger: Any | None = None,
    ) -> None:
        self._config = config
        self._memory = memory_service
        self._journals = journals
        self._reflections = reflections
        self._reviews = reviews
        self._llm = llm
        self._logger = logger

    @property
    def config(self) -> ReflectionConfig:
        return self._config

    # ------------------------------------------------------------------ #
    # 触发判定
    # ------------------------------------------------------------------ #

    async def should_run(self, scope: MemoryScope, *, now: float | None = None) -> tuple[bool, str]:
        """判断当前作用域是否满足反思条件。

        「内容量」有两条**互不取 max** 的判据，任一成立即算达标：

        - **单作用域**：本作用域（含全局兜底）的待反思缓冲 ≥ ``min_messages``；
        - **聚合**：全库待反思缓冲总数 ≥ ``trigger_rounds``。

        这两条必须解耦。``basic.default_scope`` 默认是 ``session``，缓冲按会话分域存储，
        单个会话的峰值往往只有十几条：若把阈值写成 ``buffered >= max(min_messages,
        trigger_rounds)``（历史上正是如此，默认 30），则每个会话都永远不达标，反思静默停摆、
        长期记忆被冻结。聚合判据就是为「内容被切碎在很多小作用域里」准备的兜底。
        """
        if not self._config.enabled:
            return False, "反思未启用"

        moment = now if now is not None else time.time()
        scopes = retrieval_scopes(scope)
        buffered = await self._memory.count_buffer(scope)
        needed = max(2, self._config.min_messages)
        per_scope_ok = buffered >= needed
        total = await self._memory.count_buffer_total()
        aggregate_ok = total >= self._config.trigger_rounds

        if not (per_scope_ok or aggregate_ok):
            return False, (
                f"待反思内容不足（本作用域 {buffered}/{needed}，"
                f"全库 {total}/{self._config.trigger_rounds}）"
            )

        last_finished = await self._reflections.last_finished_at(scopes)
        cooldown = max(0, self._config.cooldown_minutes) * 60.0
        if last_finished > 0 and moment - last_finished < cooldown:
            remain = int(cooldown - (moment - last_finished))
            return False, f"冷却中（剩余 {remain}s）"

        mode = self._config.mode
        rounds_ok = per_scope_ok or aggregate_ok
        interval_ready = (
            last_finished <= 0
            or (moment - last_finished) >= max(1, self._config.interval_minutes) * 60.0
        )

        if mode == MODE_ROUNDS:
            if rounds_ok:
                return True, self._rounds_reason(buffered, needed, total)
            return False, (
                f"轮数/聚合未达标（本作用域 {buffered}/{needed}，"
                f"全库 {total}/{self._config.trigger_rounds}）"
            )
        if mode == MODE_INTERVAL:
            return (True, "时间间隔达标") if interval_ready else (False, "时间间隔未达标")
        if mode == MODE_BOTH:
            if rounds_ok or interval_ready:
                return True, "轮数/聚合/间隔任一达标"
            return False, "轮数与间隔均未达标"
        return False, "触发模式非法"

    def _rounds_reason(self, buffered: int, needed: int, total: int) -> str:
        """写清是哪条判据触发的（落进 ``reflection_logs.detail``，便于事后复盘）。"""
        if buffered >= needed:
            return f"累计内容达标（本作用域 {buffered}/{needed}）"
        return f"聚合达标（全库 {total}/{self._config.trigger_rounds}）"

    # ------------------------------------------------------------------ #
    # 反思执行
    # ------------------------------------------------------------------ #

    async def reflect(
        self, scope: MemoryScope, *, now: float | None = None, reason: str = "auto"
    ) -> ReflectionOutcome:
        """基于对话缓冲执行一次反思。"""
        if not self._config.enabled:
            return ReflectionOutcome(ran=False, reason="反思未启用")

        moment = now if now is not None else time.time()
        limit = max(
            self._config.min_messages,
            self._config.trigger_rounds,
            self._config.max_facts * 4,
            20,
        )
        material = await self._memory.buffer_material(scope, limit=limit)
        if len(material) < 2:
            return ReflectionOutcome(ran=False, reason="对话缓冲不足")
        # 事件实际发生时刻 = 反思素材里最后一条缓冲消息的时间（记忆写入晚于事件可达数小时）
        material_event_time: float | None = None
        for row in material:
            created = float(row.get("created_at") or 0.0) if isinstance(row, dict) else 0.0
            if created and (material_event_time is None or created > material_event_time):
                material_event_time = created

        # 单边素材守卫（实测教训：记忆 #1352 在「只有 Bot 发言」的缓冲上虚构了
        # 对方的言行；#1189 在群聊「只有用户发言」的缓冲上虚构了与 Bot 的对话关系）。
        # - 只有 Bot 发言：整轮跳过（缓冲保留，等有真实用户发言再反思）；
        # - 只有用户发言：私聊中「TA 在和我说话」结构上成立，照常叙事；
        #   群聊中对话对象不可判定——**不再直接关掉叙事**，改为第三人称旁观视角
        #   （实测：群聊 Bot 发言只占 17.5%，按「必须 >0」判定等于永久关闭叙事，
        #   最近 6 次反思 5 次 narrative=disabled，living 叙事因此长不出来）；
        # - 无任何采集前缀（异常来源）：保持旧行为，不干预。
        user_lines, bot_lines = classify_material_sides(material)
        allow_narrative = True
        narrative_mode = "first_person"
        if self._config.one_sided_guard and (user_lines > 0 or bot_lines > 0):
            if user_lines == 0:
                return ReflectionOutcome(
                    ran=False, reason="素材单边（转写中没有用户发言），跳过反思"
                )
            total_lines = user_lines + bot_lines
            bot_ratio = bot_lines / max(1, total_lines)
            # 只有群聊才有「对话对象不可判定」的问题：私聊里 user-only 结构上
            # 就是「TA 在和我说话」，照常写第一人称叙事。
            if is_group_material(material):
                if bot_lines == 0:
                    if len(material) >= _GROUP_SOLO_MIN_MATERIAL:
                        narrative_mode = "third_person"
                    else:
                        allow_narrative = False
                elif bot_ratio < _BOT_RATIO_FLOOR and total_lines < _GROUP_SOLO_MIN_MATERIAL:
                    allow_narrative = False

        log_id = await self._reflections.start(
            scope_type=scope.scope_type.value, scope_id=scope.scope_id, started_at=moment
        )
        transcript = self._render_transcript(material)
        context_note = group_context_note(material)
        if narrative_mode == "third_person":
            context_note += (
                "\n\n【视角约束】本轮素材里没有你的发言，只有群成员之间的对话。"
                "叙事必须以旁观第三人称书写（「我看到…」），只记录素材里确实出现过的言行；"
                "严禁使用「你/我」的一对一对话框架，严禁虚构你对谁说了什么。"
            )
        previous = await self._memory.latest_reflection_episode(
            scope, within_days=_NARRATIVE_WINDOW_DAYS, now=moment
        )
        prompt = build_reflection_prompt(
            transcript,
            max_facts=self._config.max_facts,
            previous_block=_build_previous_block(previous),
            context_note=context_note,
            overrides=self._config.prompts,
        )

        # 动态日期锚点：反思模型只看得到转写时间戳，没有「今天是几号」的概念，
        # 曾把 2026 年的对话写成 2025。锚点紧跟系统提示词，覆盖 override 也生效。
        today = time.strftime("%Y-%m-%d (%A)")
        system_prompt = (
            reflection_system(self._config.prompts)
            + f"\n\n当前真实日期：{today}。转写时间戳只带时分或缺年份时，年份一律按此日期解读；"
            "写进记忆的日期不得早于 2026 年。"
        )
        text, error = await self._invoke(prompt, system=system_prompt)
        stage_notes: list[str] = []
        if not error and self._config.multi_stage:
            text, error, stage_notes = await self._multi_stage_reflect(
                text or "", transcript, context_note=context_note
            )
        if error:
            await self._reflections.finish(
                log_id,
                finished_at=time.time(),
                status="error",
                produced=0,
                error=error,
                detail=";".join(stage_notes) if stage_notes else "",
            )
            return ReflectionOutcome(ran=True, reason=reason, log_id=log_id, error=error)

        narrative = parse_reflection(text or "", max_facts=self._config.max_facts)
        if not allow_narrative and narrative is not None:
            # 用户侧单边素材：丢弃叙事（其「TA 与我一问一答」的框架无记录支撑），
            # 只保留能落到转写原文上的事实条目。
            narrative["summary"] = ""
        if narrative is None or not (str(narrative.get("summary") or "") or narrative.get("facts")):
            # 拿不到可用产出（解析失败或模型没写出叙事与事实）时保留原始输出片段，
            # 否则「模型调用成功但写不进记忆」将无从排查。
            self._warn(
                "反思产出无法解析，原始输出版本片段：%s",
                truncate(str(text).replace("\n", " "), 500),
            )
        detail_parts = [part for part in (stage_notes if stage_notes else [])]
        if not allow_narrative:
            detail_parts.append("one_sided=user_only;narrative=disabled")
        elif narrative_mode == "third_person":
            detail_parts.append("one_sided=user_only;narrative=third_person")
        return await self._store_narrative(
            scope,
            narrative,
            previous,
            log_id=log_id,
            material_ids=[item.id for item in material],
            reason=reason,
            now=moment,
            detail_extra=";".join(detail_parts),
            event_time=material_event_time,
        )

    async def _multi_stage_reflect(
        self, draft: str, transcript: str, *, context_note: str = ""
    ) -> tuple[str, str, list[str]]:
        """多阶段反思编排（红队 → 辩证 → 陈词，迁移方案 §4）。

        每段独立 try/except 降级：任一段失败就用上一段产出（或原草稿）继续，
        绝不让整体失败——反思是记忆质量的增强器，不是对话的拦路虎。
        每段独立超时（总 ``timeout_seconds`` 按启用段数均分，最低 15s）。
        ``context_note`` 传递给红队 / 辩证 / 陈词三段（群聊语境约束贯穿审查全链路）。
        返回 ``(最终文本, 错误, 各段状态注记)``；只有**第一段**就失败才返回错误。
        """
        stages = self._config.stages
        stage_timeout = max(15.0, self._config.timeout_seconds / max(1, len(stages)))
        notes: list[str] = [f"stages={len(stages)}"]
        current = draft

        async def _run(prompt: str, system: str) -> tuple[str | None, str]:
            try:
                result = await self._llm.chat(
                    prompt=prompt,
                    system_prompt=system,
                    provider_id=self._config.provider_id or None,
                    timeout=stage_timeout,
                    purpose="reflection_stage",
                )
                return result.text, ""
            except LlmError as exc:
                return None, safe_detail(exc)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                return None, safe_detail(exc)

        for stage in stages:
            if stage == STAGE_REDTEAM:
                output, stage_error = await _run(
                    build_redteam_prompt(current, transcript, context_note=context_note),
                    redteam_system(),
                )
                if output:
                    current = output
                    notes.append("redteam=ok")
                else:
                    notes.append(f"redteam=skip({stage_error[:40]})" if stage_error else "redteam=skip")
            elif stage == STAGE_DIALECTIC:
                output, stage_error = await _run(
                    build_dialectic_prompt(draft, current, context_note=context_note),
                    dialectic_system(),
                )
                if output:
                    current = output
                    notes.append("dialectic=ok")
                else:
                    notes.append(
                        f"dialectic=skip({stage_error[:40]})" if stage_error else "dialectic=skip"
                    )
            else:
                # summary / 陈词段：产出最终定稿；失败时保留上一段产出继续解析
                output, stage_error = await _run(
                    build_summary_prompt(
                        current,
                        transcript,
                        max_facts=self._config.max_facts,
                        context_note=context_note,
                    ),
                    summary_stage_system(),
                )
                if output:
                    return output, "", notes + ["summary=ok"]
                notes.append(f"summary=skip({stage_error[:40]})" if stage_error else "summary=skip")
                return current, "", notes
        return current, "", notes

    async def weekly_reflect(
        self, scope: MemoryScope, *, now: float | None = None, days: int = 7
    ) -> ReflectionOutcome:
        """基于本周周记执行一次「周度洞察」。"""
        if not self._config.enabled:
            return ReflectionOutcome(ran=False, reason="反思未启用")

        moment = now if now is not None else time.time()
        material = await self._journals.weekly_material(scope, days=days, now=moment)
        if not material.strip():
            return ReflectionOutcome(ran=False, reason="本周没有周记")

        log_id = await self._reflections.start(
            scope_type=scope.scope_type.value, scope_id=scope.scope_id, started_at=moment
        )
        prompt = build_weekly_prompt(
            material, max_facts=self._config.max_facts, overrides=self._config.prompts
        )
        text, error = await self._invoke(prompt, system=weekly_system(self._config.prompts))
        if error:
            await self._reflections.finish(
                log_id, finished_at=time.time(), status="error", produced=0, error=error
            )
            return ReflectionOutcome(ran=True, reason="weekly", log_id=log_id, error=error)

        insights = parse_insights(text or "", max_facts=self._config.max_facts)
        if not insights and (text or "").strip():
            # 解析失败时保留原始输出片段，否则「模型调用成功但写不进记忆」将无从排查。
            self._warn(
                "反思产出无法解析，原始输出版本片段：%s",
                truncate(str(text).replace("\n", " "), 500),
            )
        return await self._store(
            scope,
            insights,
            log_id=log_id,
            material_ids=[],
            source=SOURCE_WEEKLY,
            reason="weekly",
            now=moment,
            default_importance=0.75,
        )

    async def _invoke(self, prompt: str, *, system: str = "") -> tuple[str | None, str]:
        """调用反思模型；返回 ``(文本, 错误)``，二者必有其一为空。"""
        try:
            result = await self._llm.chat(
                prompt=prompt,
                system_prompt=system or REFLECTION_SYSTEM,
                provider_id=self._config.provider_id or None,
                timeout=self._config.timeout_seconds,
                purpose="reflection",
            )
            return result.text, ""
        except LlmError as exc:
            return None, safe_detail(exc)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # 反思失败不得外溢
            return None, safe_detail(exc)

    async def _store(
        self,
        scope: MemoryScope,
        insights: Sequence[dict[str, Any]],
        *,
        log_id: int,
        material_ids: Sequence[int],
        source: str,
        reason: str,
        now: float,
        default_importance: float = 0.65,
        event_time: float | None = None,
    ) -> ReflectionOutcome:
        produced = 0
        pending = 0

        for insight in insights:
            payload = {
                "content": insight["content"],
                "kind": ensure_kind_valid(insight.get("kind", KIND_INSIGHT)),
                "importance": float(insight.get("importance") or default_importance),
                "tags": list(insight.get("tags") or []),
                "source": source,
                "log_id": log_id,
            }
            if self._config.approval_required:
                await self._reviews.add(
                    scope_type=scope.scope_type.value,
                    scope_id=scope.scope_id,
                    origin=source,
                    payload=payload,
                    created_at=now,
                )
                pending += 1
                continue

            await self._memory.remember(
                MemoryDraft(
                    scope_type=scope.scope_type.value,
                    scope_id=scope.scope_id,
                    content=payload["content"],
                    kind=payload["kind"],
                    importance=payload["importance"],
                    confidence=0.75,
                    source=source,
                    tags=payload["tags"],
                    # 事件实际发生时刻 = 反思素材里最后一条缓冲消息的时间：
                    # 记忆写入通常晚于事件数小时，注入「N 天前」标注据此计算。
                    event_time=event_time,
                )
            )
            produced += 1

        # 仅在确有产出（写入或转待审）时才消费缓冲：
        # 0 产出说明模型输出不可解析，此时归档会把原始素材静默丢弃且无法重试。
        if material_ids and (produced + pending) > 0:
            await self._memory.consume_buffer(list(material_ids), now=now)

        await self._reflections.finish(
            log_id,
            finished_at=time.time(),
            status="ok",
            produced=produced + pending,
            detail=f"reason={reason};pending={pending}",
        )
        self._info("反思完成（%s）：写入 %s 条，待审 %s 条", reason, produced, pending)
        return ReflectionOutcome(
            ran=True,
            reason=reason,
            produced=produced,
            pending=pending,
            log_id=log_id,
        )

    async def _store_narrative(
        self,
        scope: MemoryScope,
        narrative: dict[str, Any] | None,
        previous: MemoryItem | None,
        *,
        log_id: int,
        material_ids: Sequence[int],
        reason: str,
        now: float,
        detail_extra: str = "",
        event_time: float | None = None,
    ) -> ReflectionOutcome:
        """落库叙事反思的产出：1 条第一人称叙事（可续写合并）+ 可选事实条目。

        - summary 命中续写窗口内的旧叙事时**就地更新**该条（ID 与创建时间不变，
          索引随正文刷新）——同一对象始终只有一条生长中的叙事；
        - facts 走与事实路径相同的审批/直写流程；
        - 缓冲消费与事实路径同一约定：确有产出才消费。
        """
        produced = 0
        pending = 0
        data = narrative or {}
        summary = str(data.get("summary") or "")
        facts = list(data.get("facts") or [])

        if summary:
            if previous is not None:
                await self._memory.update_content(previous.id, summary, at=now)
            else:
                await self._memory.remember(
                    MemoryDraft(
                        scope_type=scope.scope_type.value,
                        scope_id=scope.scope_id,
                        content=summary,
                        kind=KIND_EPISODE,
                        importance=float(data.get("importance") or 0.6),
                        confidence=0.75,
                        source=SOURCE_REFLECTION,
                        tags=list(data.get("tags") or []),
                        event_time=event_time,
                    )
                )
            produced += 1
            self._info(
                "反思叙事（%s）：%s",
                reason,
                f"续写合并到记忆 #{previous.id}" if previous is not None else "新建叙事记忆",
            )

        for insight in facts:
            payload = {
                "content": insight["content"],
                "kind": ensure_kind_valid(insight.get("kind", KIND_INSIGHT)),
                "importance": float(insight.get("importance") or 0.6),
                "tags": list(insight.get("tags") or []),
                "source": SOURCE_REFLECTION,
                "log_id": log_id,
            }
            if self._config.approval_required:
                await self._reviews.add(
                    scope_type=scope.scope_type.value,
                    scope_id=scope.scope_id,
                    origin=SOURCE_REFLECTION,
                    payload=payload,
                    created_at=now,
                )
                pending += 1
                continue

            await self._memory.remember(
                MemoryDraft(
                    scope_type=scope.scope_type.value,
                    scope_id=scope.scope_id,
                    content=payload["content"],
                    kind=payload["kind"],
                    importance=float(insight.get("importance") or 0.6),
                    confidence=0.75,
                    source=SOURCE_REFLECTION,
                    tags=list(insight.get("tags") or []),
                    event_time=event_time,
                )
            )
            produced += 1

        # 仅在确有产出（写入或转待审）时才消费缓冲；0 产出保留原料等下次重试。
        if material_ids and (produced + pending) > 0:
            await self._memory.consume_buffer(list(material_ids), now=now)

        await self._reflections.finish(
            log_id,
            finished_at=time.time(),
            status="ok",
            produced=produced + pending,
            detail=f"reason={reason};pending={pending};narrative={1 if summary else 0}"
            + (f";{detail_extra}" if detail_extra else ""),
        )
        self._info(
            "反思完成（%s）：叙事 %s，事实 %s 条，待审 %s 条",
            reason,
            "已更新" if summary and previous is not None else ("已写入" if summary else "无"),
            produced - (1 if summary else 0),
            pending,
        )
        return ReflectionOutcome(
            ran=True,
            reason=reason,
            produced=produced,
            pending=pending,
            log_id=log_id,
        )

    def _render_transcript(self, material: Sequence[Any]) -> str:
        lines: list[str] = []
        used = 0
        for item in material:
            date = time.strftime("%m-%d %H:%M", time.localtime(item.created_at or 0))
            body = truncate(str(item.content or "").replace("\n", " "), _TRANSCRIPT_LINE_MAX)
            line = f"[{date}] {body}"
            if used + len(line) > _TRANSCRIPT_TOTAL_MAX:
                break
            lines.append(line)
            used += len(line) + 1
        return "\n".join(lines)

    # ------------------------------------------------------------------ #
    # 审批
    # ------------------------------------------------------------------ #

    async def pending_reviews(self, scope: MemoryScope, *, limit: int = 10) -> list[dict[str, Any]]:
        return await self._reviews.list_pending(retrieval_scopes(scope), limit=limit)

    async def pending_count(self, scope: MemoryScope) -> int:
        return await self._reviews.count_pending(retrieval_scopes(scope))

    async def approve(self, review_id: int, *, now: float | None = None) -> int | None:
        """批准一条待审记忆，返回写入的记忆 ID。"""
        record = await self._reviews.get(review_id)
        if record is None or str(record.get("status")) != "pending":
            return None
        payload = parse_payload(record.get("payload")) or {}
        content = str(payload.get("content") or "").strip()
        if not content:
            await self._reviews.set_status(
                review_id, "rejected", at=now if now is not None else time.time()
            )
            return None

        memory_id = await self._memory.remember(
            MemoryDraft(
                scope_type=str(record.get("scope_type") or ""),
                scope_id=str(record.get("scope_id") or ""),
                content=content,
                kind=ensure_kind_valid(str(payload.get("kind") or KIND_INSIGHT)),
                importance=float(payload.get("importance") or 0.65),
                confidence=0.8,
                source=str(payload.get("source") or SOURCE_REFLECTION),
                tags=list(payload.get("tags") or []),
            )
        )
        moment = now if now is not None else time.time()
        await self._reviews.set_status(review_id, "approved", at=moment)
        return memory_id

    async def reject(self, review_id: int, *, now: float | None = None) -> bool:
        moment = now if now is not None else time.time()
        return await self._reviews.set_status(review_id, "rejected", at=moment)

    # ------------------------------------------------------------------ #
    # 日志
    # ------------------------------------------------------------------ #

    def _info(self, message: str, *args: Any) -> None:
        if self._logger is not None:
            self._logger.info(message, *args)

    def _warn(self, message: str, *args: Any) -> None:
        if self._logger is not None:
            self._logger.warning(message, *args)
