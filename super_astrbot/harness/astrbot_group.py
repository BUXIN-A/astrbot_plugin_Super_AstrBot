"""群聊语义的框架适配：filter 门控、信号提取、决策落地。

为什么必须用自定义 filter 而不是直接注册群消息 handler：
AstrBot 的 ``WakingCheckStage`` 在**插件的 event_filter 通过时会把事件标记为已唤醒**，
而「未被 @ 的消息」只有先被唤醒，才可能走到调用 LLM 的那一步。反过来，如果我们
无条件通过 filter，能力关闭时也会把本该被框架 ``stop_event()`` 的群消息唤醒，
产生额外副作用。因此 filter 必须跟随能力开关：关闭即返回 ``False``，完全不参与唤醒判定。

能力开启后，是否真的要回复仍由 ``group`` 域决策，本模块只负责：

1. 把消息段里的「被 @ / 被引用」解析成纯数据（``GroupSignals``）；
2. 把决策落地到事件对象（改写文本 / 标记唤醒 / 终止事件）。
"""

from __future__ import annotations

import inspect
from typing import Any, Callable

from . import astrbot_compat as compat
from .astrbot_event import _call
from .protocols import GroupDecision, GroupSignals

_CustomFilter: Any = compat.SYMBOLS.CustomFilter

GROUP_FILTER_AVAILABLE = _CustomFilter is not None and compat.SYMBOLS.EventMessageType is not None
"""框架是否具备注册群消息 handler 所需的符号（缺失时该能力整体降级为不可用）。"""

_GATE: Callable[[], bool] | None = None


def set_group_gate(gate: Callable[[], bool] | None) -> None:
    """注入「群聊语义是否生效」的判定函数，由 ``app`` 在装配与热切换时调用。"""
    global _GATE
    _GATE = gate


def release_group_gate(gate: Callable[[], bool] | None) -> None:
    """仅在当前门控正是该对象时清除它。

    插件重载时新旧实例可能短暂并存，无条件清空会让新实例的门控失效
    （表现为群聊语义静默失效，直到下一次能力刷新）。
    """
    global _GATE
    if gate is not None and _GATE is gate:
        _GATE = None


def group_gate_open() -> bool:
    """当前是否允许群消息 handler 参与唤醒判定。门控异常一律按关闭处理。"""
    if _GATE is None:
        return False
    try:
        return bool(_GATE())
    except Exception:  # 门控异常不能影响消息链路
        return False


if _CustomFilter is not None:

    class GroupMessageFilter(_CustomFilter):  # type: ignore[misc, valid-type]
        """群消息 handler 的门控 filter。"""

        def filter(self, event: Any, cfg: Any) -> bool:
            return group_gate_open()

else:  # pragma: no cover - 仅老版本框架会走到

    class GroupMessageFilter:  # type: ignore[no-redef]
        """占位实现：框架无自定义 filter 时永远不通过。"""

        def __init__(self, raise_error: bool = True) -> None:
            self.raise_error = raise_error

        def filter(self, event: Any, cfg: Any) -> bool:
            return False


def to_group_signals(event: Any) -> GroupSignals:
    """提取群消息的额外信号（被 @ / 被引用 / 框架唤醒标记）。"""
    self_id = str(_call(event, "get_self_id", "") or "")
    messages = _call(event, "get_messages", None)
    mentioned = _mentions_bot(messages, self_id)
    directed_elsewhere = _directed_elsewhere(messages, self_id)
    return GroupSignals(
        self_id=self_id,
        mentioned=mentioned,
        directed_elsewhere=directed_elsewhere,
        wake=bool(getattr(event, "is_at_or_wake_command", False))
        and (mentioned or not _mentions_all(messages)),
    )


async def apply_group_decision(event: Any, decision: GroupDecision) -> None:
    """把决策落地到框架事件对象。

    - ``silent`` / ``hold``：``stop_event()``。hold 的「下一次再加权」由业务域记录，
      这里不做延迟发送——延迟任务持有旧事件，容易造成重复回复或脏状态；
    - ``backchannel``：直接发一句 1–6 字的短反应，不走 LLM；发送失败才回退成
      「让模型回一句短话」的提示，保证不哑火；
    - ``interject`` / ``take_turn`` / ``reply``：标记唤醒（可选改写文本），
      使框架继续走 LLM 链路；
    - 其余未知动作：不干预，沿用框架既有判定。
    """
    if decision.action in ("silent", "hold"):
        event.stop_event()
        return
    if decision.action == "backchannel":
        if await _send_short_reaction(event, decision.text):
            event.stop_event()
        return
    if decision.action not in ("interject", "take_turn", "reply"):
        return

    if decision.text:
        try:
            event.message_str = decision.text
        except Exception:  # 只读属性等异常场景保持原文
            pass
    try:
        event.is_at_or_wake_command = True
        event.is_wake = True
    except Exception:  # 标记失败即退回框架原判定
        pass


async def _send_short_reaction(event: Any, text: str) -> bool:
    """发送一句短反应；返回是否成功（失败时调用方不终止事件）。

    优先走框架的 ``send``：短反应必须即时、廉价，不能为了「确实」两个字再调一次模型。
    只有在框架不支持或发送抛错时，才退回「提示模型回一句短的」——那会多一次 LLM 调用，
    但总比该出声时完全哑掉好。
    """
    body = str(text or "").strip()
    if not body:
        return False
    sender = getattr(event, "send", None)
    if callable(sender):
        try:
            result = sender(body)
            if inspect.isawaitable(result):
                await result
            return True
        except Exception:  # noqa: BLE001 - 发送失败走回退路径
            pass
    try:
        event.message_str = f"（只回一句 1-6 字的短反应，不要提问、不要展开）{body}"
        event.is_at_or_wake_command = True
        event.is_wake = True
        return True
    except Exception:  # noqa: BLE001
        return False


def apply_reply_decision(event: Any, decision: GroupDecision) -> None:
    """把「被点名 / 私聊」回复门控的决策落地到事件对象。

    与 ``apply_group_decision`` 的区别：不为私聊补打唤醒标记（私聊本就走 LLM 链路），
    只在需要时改写文本、在沉默时终止事件。

    - ``silent``：``stop_event()``，不回复；
    - 其余：若携带合并文本则写回 ``message_str``，让框架用整段攒话内容生成一次回复。
    """

    if decision.action == "silent":
        event.stop_event()
        return
    if decision.text:
        try:
            event.message_str = decision.text
        except Exception:  # 只读属性等异常场景保持原文
            pass


def _mentions_bot(messages: Any, self_id: str) -> bool:
    """消息段中是否存在指向 Bot 的 ``At`` 或引用。"""
    if not self_id or not isinstance(messages, (list, tuple)):
        return False
    at_cls = compat.SYMBOLS.At
    reply_cls = compat.SYMBOLS.Reply
    for component in messages:
        if at_cls is not None and isinstance(component, at_cls):
            if str(getattr(component, "qq", "") or "") == self_id:
                return True
        elif reply_cls is not None and isinstance(component, reply_cls):
            if str(getattr(component, "sender_id", "") or "") == self_id:
                return True
    return False


def _directed_elsewhere(messages: Any, self_id: str) -> bool:
    """消息显式指向其他用户时，不把它当作对 Bot 的提问。"""
    if not isinstance(messages, (list, tuple)):
        return False
    at_cls = compat.SYMBOLS.At
    reply_cls = compat.SYMBOLS.Reply
    for component in messages:
        if at_cls is not None and isinstance(component, at_cls):
            target_id = str(getattr(component, "qq", "") or "")
            if target_id and target_id != self_id:
                return True
        elif reply_cls is not None and isinstance(component, reply_cls):
            target_id = str(getattr(component, "sender_id", "") or "")
            if target_id and target_id not in {"0", self_id}:
                return True
    return False


def _mentions_all(messages: Any) -> bool:
    """@全体不算对 Bot 的直接点名，即使框架将其标为唤醒消息。"""
    at_cls = compat.SYMBOLS.At
    if at_cls is None or not isinstance(messages, (list, tuple)):
        return False
    return any(
        isinstance(component, at_cls)
        and str(getattr(component, "qq", "") or "").lower() == "all"
        for component in messages
    )
