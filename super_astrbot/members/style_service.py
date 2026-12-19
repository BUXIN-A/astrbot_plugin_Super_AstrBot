"""群友语感服务：原话采集 → 档案构建 → 注入块。

边界：
- 只读写 ``member_utterances`` / ``member_style_profiles``，不碰长期记忆与风格样本；
- 采集是旁路，失败只记 debug 日志，不阻塞对话；
- 档案按 TTL 缓存，过期后按最新语料重建；
- 没有样本 / 样本不足时返回空串，注入端零影响。
"""

from __future__ import annotations

import json
import time
from typing import Any, Callable

from ..harness.protocols import EventView
from ..spec.scopes import MemoryScope
from ..storage import MemberStyleProfileRepository, MemberUtteranceRepository
from .config import MembersConfig
from .style_profile import build_profile, render_style_block

_SKIP_PREFIXES = ("/", "!", "#", ".", "＃")
"""命令类消息不进语料：它们不是群友的自然说话方式。"""


class MemberStyleService:
    """群友原话与语感档案。"""

    def __init__(
        self,
        *,
        config: MembersConfig,
        utterances: MemberUtteranceRepository,
        profiles: MemberStyleProfileRepository,
        clock: Callable[[], float] | None = None,
        logger: Any | None = None,
    ) -> None:
        self._config = config
        self._utterances = utterances
        self._profiles = profiles
        self._clock = clock or time.time
        self._logger = logger
        self._recent: dict[str, float] = {}
        self._last_purge = 0.0

    # ------------------------------------------------------------------ #
    # 开关
    # ------------------------------------------------------------------ #

    def enabled(self) -> bool:
        return bool(self._config.enabled and self._config.capture_utterances)

    def inject_enabled(self) -> bool:
        return bool(self._config.enabled and self._config.style_inject_enabled)

    # ------------------------------------------------------------------ #
    # 采集
    # ------------------------------------------------------------------ #

    async def record_utterance(self, view: EventView) -> bool:
        """把一条群友原话写入语料；重复/命令/opt-out 返回 ``False``。"""
        if not self.enabled():
            return False
        if self._config.style_group_only and not view.is_group:
            return False
        if not view.sender_id:
            return False
        text = str(view.text or "").strip()
        if len(text) < max(1, int(self._config.utterance_min_chars)):
            return False
        if text.startswith(_SKIP_PREFIXES):
            return False
        if self._opted_out(view.sender_id, view.sender_name):
            return False

        scope = MemoryScope.for_session(view.umo)
        moment = float(view.timestamp or self._clock())
        key = f"{scope.key}|{view.sender_id}|{text}"
        last = self._recent.get(key)
        if last is not None and moment - last < 10.0:
            return False
        self._recent[key] = moment
        if len(self._recent) > 2000:
            # 只保留最近的键，避免长跑后内存无限增长。
            cutoff = moment - 60.0
            self._recent = {k: v for k, v in self._recent.items() if v >= cutoff}

        await self._utterances.add(
            scope_type=scope.scope_type.value,
            scope_id=scope.scope_id,
            sender_id=str(view.sender_id),
            sender_name=str(view.sender_name or ""),
            text=text,
            created_at=moment,
        )
        count = await self._utterances.count(scope, sender_id=str(view.sender_id))
        if count > self._config.utterance_max_per_sender:
            await self._utterances.prune(
                scope,
                sender_id=str(view.sender_id),
                keep=self._config.utterance_max_per_sender,
            )
        return True

    def _opted_out(self, sender_id: str, sender_name: str) -> bool:
        for item in self._config.utterance_optout_ids:
            if not item:
                continue
            if sender_id and item == sender_id:
                return True
            if sender_name and item in sender_name:
                return True
        return False

    # ------------------------------------------------------------------ #
    # 档案与注入
    # ------------------------------------------------------------------ #

    async def inject_block(self, view: EventView) -> str:
        """生成当前群的语感注入块；无样本返回空串。"""
        if not self.inject_enabled():
            return ""
        if self._config.style_group_only and not view.is_group:
            return ""

        scope = MemoryScope.for_session(view.umo)
        await self._maybe_purge(scope)
        group_profile = await self._profile(scope, "")
        if not group_profile or int(group_profile.get("sample_count") or 0) < max(
            1, int(self._config.style_min_samples)
        ):
            return ""
        sender_profile = None
        if view.sender_id and not self._opted_out(view.sender_id, view.sender_name):
            sender_profile = await self._profile(scope, str(view.sender_id))
        return render_style_block(
            group_profile,
            sender_profile=sender_profile,
            max_chars=self._config.style_max_chars,
            identity_quiet=self._config.style_identity_quiet,
        )

    async def _profile(self, scope: MemoryScope, sender_id: str) -> dict[str, Any] | None:
        """读缓存档案；过期/缺失时用最新语料重建。"""
        now = self._clock()
        ttl = max(60.0, float(self._config.style_profile_ttl_minutes) * 60.0)
        try:
            cached = await self._profiles.get(scope.scope_type.value, scope.scope_id, sender_id)
        except Exception as exc:  # noqa: BLE001 - 旧库未迁移时只降级
            self._debug("读取语感档案失败：%s", exc)
            return None
        if cached is not None and now - float(cached.get("updated_at") or 0.0) < ttl:
            try:
                return json.loads(str(cached.get("profile") or "{}"))
            except (TypeError, ValueError):
                return None

        rows = await self._utterances.list_for_profile(
            scope,
            sender_id=sender_id if sender_id else None,
            limit=500,
        )
        if not sender_id:
            # opt-out 群友不进入「本群整体」语感聚合；否则删除后仍会从群档案里漏出。
            rows = [
                row
                for row in rows
                if not self._opted_out(
                    str(row.get("sender_id") or ""), str(row.get("sender_name") or "")
                )
            ]
        if len(rows) < max(1, int(self._config.style_min_samples)):
            return None
        profile = build_profile(rows, max_examples=self._config.style_max_examples)
        try:
            await self._profiles.upsert(
                scope_type=scope.scope_type.value,
                scope_id=scope.scope_id,
                sender_id=sender_id,
                profile=json.dumps(profile, ensure_ascii=False),
                sample_count=int(profile.get("sample_count") or 0),
                updated_at=now,
            )
        except Exception as exc:  # noqa: BLE001 - 写缓存失败不影响本次注入
            self._debug("写入语感档案失败：%s", exc)
        return profile

    async def _maybe_purge(self, scope: MemoryScope) -> None:
        """按保留天数清理过期原话；每小时最多执行一次。"""
        now = self._clock()
        if now - self._last_purge < 3600.0:
            return
        self._last_purge = now
        cutoff = now - max(1.0, float(self._config.utterance_retention_days)) * 86400.0
        try:
            await self._utterances.purge_before(before=cutoff)
        except Exception as exc:  # noqa: BLE001
            self._debug("清理过期原话失败：%s", exc)

    # ------------------------------------------------------------------ #
    # 维护与观测
    # ------------------------------------------------------------------ #

    async def forget_sender(self, sender_id: str) -> dict[str, int]:
        """删除某位群友的原话与档案（opt-out / 数据删除用）。"""
        removed_utterances = await self._utterances.purge_sender(sender_id)
        removed_profiles = await self._profiles.delete_sender(sender_id)
        # 群档案里可能还留着该群友的样例；整体失效，等下次注入按新语料重建。
        removed_profiles += await self._profiles.delete_all()
        self._recent = {
            key: value
            for key, value in self._recent.items()
            if f"|{sender_id}|" not in key
        }
        return {"utterances": removed_utterances, "profiles": removed_profiles}

    async def stats(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled(),
            "inject_enabled": self.inject_enabled(),
            "last_purge": self._last_purge,
        }

    def _debug(self, message: str, *args: Any) -> None:
        if self._logger is not None:
            try:
                self._logger.debug(message, *args)
            except Exception:  # noqa: BLE001
                pass
