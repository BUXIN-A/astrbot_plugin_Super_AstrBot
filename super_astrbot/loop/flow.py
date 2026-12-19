"""Flow：连续对话流（VCP Flow 概念的进程内实现，见迁移方案 §7）。

一个 Flow 表示「一段连续情境」：同一话题、相近时间、可跨会话（群 ↔ 私聊）延续。
此前插件只有「会话」概念，群聊里聊开的话题，用户转私聊追问时召回完全不带
原来的语境。FlowTracker 按「话题词元重叠 + 时间窗 + 参与者交集」判定续接：

- 同一作用域、时间窗（默认 30 分钟）内且话题词元有重叠 → 续接当前 Flow；
- 跨作用域（私聊）但参与者有交集且话题重叠 → 续接（需身份追踪开启才有参与者）；
- 其余情况 → 新建 Flow。

状态存 ``kv_state``（StateStore 协议），键 ``flow:<scope_key>`` 与
``flow:cross:<flow_id>``，零模型成本。命中 Flow 话题的记忆在召回层获得小幅加分
（见 ``MemoryService._apply_flow_bias``）。
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence
from uuid import uuid4

from ..support import tokenize

FLOW_WINDOW_SECONDS = 1800.0
"""话题续接的时间窗：超过即视为新情境。"""

FLOW_KEY_PREFIX = "flow:"
FLOW_CROSS_PREFIX = "flow:cross:"

_MAX_TOPIC_TOKENS = 5
"""话题词元保留数（取首条消息的前几个实词）。"""

_MIN_TOPIC_OVERLAP = 1
"""判定「同一话题」所需的最小词元重叠数。"""


@dataclass
class Flow:
    """一段连续情境。"""

    flow_id: str
    topic: str
    topic_tokens: list[str] = field(default_factory=list)
    participants: set[str] = field(default_factory=set)
    updated_at: float = 0.0
    scope_key: str = ""

    def to_payload(self) -> dict[str, Any]:
        return {
            "flow_id": self.flow_id,
            "topic": self.topic,
            "topic_tokens": list(self.topic_tokens),
            "participants": sorted(self.participants),
            "updated_at": self.updated_at,
            "scope_key": self.scope_key,
        }

    @classmethod
    def from_payload(cls, payload: Mapping[str, Any] | None) -> "Flow | None":
        if not isinstance(payload, Mapping):
            return None
        flow_id = str(payload.get("flow_id") or "")
        if not flow_id:
            return None
        tokens = [str(token) for token in (payload.get("topic_tokens") or []) if token]
        participants = {str(item) for item in (payload.get("participants") or []) if item}
        return cls(
            flow_id=flow_id,
            topic=str(payload.get("topic") or " ".join(tokens[:_MAX_TOPIC_TOKENS])),
            topic_tokens=tokens[:_MAX_TOPIC_TOKENS],
            participants=participants,
            updated_at=float(payload.get("updated_at") or 0.0),
            scope_key=str(payload.get("scope_key") or ""),
        )


def _topic_tokens(text: str) -> list[str]:
    """取一条消息的话题词元：实词优先，去重，上限 5 个。"""
    tokens: list[str] = []
    for token in tokenize(text or ""):
        if len(token) < 2:
            continue
        if token not in tokens:
            tokens.append(token)
        if len(tokens) >= _MAX_TOPIC_TOKENS:
            break
    return tokens


class FlowTracker:
    """按作用域维护「当前 Flow」，支持跨端（参与者交集）续接。"""

    def __init__(
        self,
        store: Any,
        *,
        window_seconds: float = FLOW_WINDOW_SECONDS,
        logger: Any | None = None,
    ) -> None:
        self._store = store
        self._window = max(60.0, float(window_seconds or FLOW_WINDOW_SECONDS))
        self._logger = logger

    async def continue_or_new(
        self,
        scope_key: str,
        text: str,
        *,
        participants: Sequence[str] = (),
        now: float | None = None,
    ) -> Flow:
        """续接或新建当前作用域的 Flow，并持久化。"""
        moment = now if now is not None else time.time()
        tokens = _topic_tokens(text)
        current = await self._load(scope_key)
        incoming = {str(item) for item in participants if item}

        if current is not None and self._continuable(current, tokens, incoming, moment):
            current.topic_tokens = [
                token for token in tokens if token in set(current.topic_tokens)
            ] or current.topic_tokens
            current.participants |= incoming
            current.updated_at = moment
            flow = current
        else:
            flow = Flow(
                flow_id=uuid4().hex[:12],
                topic=" ".join(tokens[:_MAX_TOPIC_TOKENS]),
                topic_tokens=tokens,
                participants=incoming,
                updated_at=moment,
                scope_key=scope_key,
            )
            # 跨端续接：私聊里找不到本地 Flow 时，按参与者交集找最近的活跃 Flow
            if not tokens and current is None:
                await self._save(scope_key, flow)
                return flow
            cross = await self._find_cross(flow, incoming, moment) if incoming else None
            if cross is not None:
                flow.flow_id = cross.flow_id
                flow.topic_tokens = cross.topic_tokens or tokens
                flow.topic = cross.topic or flow.topic
                flow.participants = cross.participants | incoming
        await self._save(scope_key, flow)
        await self._save_cross(flow)
        return flow

    def _continuable(
        self, flow: Flow, tokens: Sequence[str], incoming: set[str], moment: float
    ) -> bool:
        if moment - flow.updated_at > self._window:
            return False
        overlap = len(set(tokens) & set(flow.topic_tokens)) if tokens and flow.topic_tokens else 0
        if overlap >= _MIN_TOPIC_OVERLAP:
            return True
        if not tokens:
            # 短消息（「然后呢？」）：时间窗内 + 参与者一致即续接
            return not incoming or bool(incoming & flow.participants)
        # 有话题但与当前 Flow 不重叠：参与者有交集也算延续（同一群人换了个说法）
        return bool(incoming) and bool(incoming & flow.participants)

    async def _find_cross(
        self, flow: Flow, incoming: set[str], moment: float
    ) -> Flow | None:
        """按参与者交集找最近的活跃跨端 Flow（群 ↔ 私聊延续）。

        ``keys`` 超出 StateStore 最小协议：内存降级实现没有它时跳过跨端续接
        （只在 SQLite 全量实现下生效）。
        """
        list_keys = getattr(self._store, "keys", None)
        if not callable(list_keys):
            return None
        try:
            keys = await list_keys(FLOW_CROSS_PREFIX)
        except Exception as exc:
            self._debug("Flow 跨端索引读取失败：%s", exc)
            return None
        best: Flow | None = None
        for key in keys:
            try:
                raw = await self._store.get(key)
            except Exception:
                continue
            candidate = Flow.from_payload(raw if isinstance(raw, Mapping) else None)
            if candidate is None or candidate.flow_id == flow.flow_id:
                continue
            if moment - candidate.updated_at > self._window:
                continue
            if not (incoming & candidate.participants):
                continue
            overlap = len(set(flow.topic_tokens) & set(candidate.topic_tokens))
            if overlap < _MIN_TOPIC_OVERLAP:
                continue
            if best is None or candidate.updated_at > best.updated_at:
                best = candidate
        return best

    async def _load(self, scope_key: str) -> Flow | None:
        try:
            raw = await self._store.get(FLOW_KEY_PREFIX + scope_key)
        except Exception as exc:
            self._debug("Flow 状态读取失败：%s", exc)
            return None
        return Flow.from_payload(raw if isinstance(raw, Mapping) else None)

    async def _save(self, scope_key: str, flow: Flow) -> None:
        try:
            await self._store.set(FLOW_KEY_PREFIX + scope_key, flow.to_payload())
        except Exception as exc:
            self._debug("Flow 状态写入失败：%s", exc)

    async def _save_cross(self, flow: Flow) -> None:
        try:
            await self._store.set(FLOW_CROSS_PREFIX + flow.flow_id, flow.to_payload())
        except Exception as exc:
            self._debug("Flow 跨端索引写入失败：%s", exc)

    def _debug(self, message: str, *args: Any) -> None:
        if self._logger is not None:
            self._logger.debug(message, *args)


__all__ = ["FLOW_KEY_PREFIX", "FLOW_WINDOW_SECONDS", "Flow", "FlowTracker"]
