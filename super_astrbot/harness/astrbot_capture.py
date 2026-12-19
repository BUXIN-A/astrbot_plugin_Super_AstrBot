"""全量消息采集的框架适配：被动 CustomFilter。

为什么采集不能用 handler：AstrBot 的 WakingCheckStage 只要发现**任一** handler
的过滤器全通过，就把事件标记为已唤醒（event.is_wake = True）并跳过末尾的
event.stop_event()。用 @filter.event_message_type(ALL) 注册采集 handler，等价于
让每条群消息都算「被唤醒」：事件会继续流过白名单 / 会话状态 / 限流 / 内容安全 /
预处理等阶段（其中限流计数没有 wake 判断），umo 自动命名也会对每条消息调度。
这与「纯旁路采集」的目标相反。

CustomFilter.filter() 在唤醒判定阶段被调用，返回 False 即不参与唤醒。把采集放进
filter 内、恒返回 False，才能在**不影响唤醒**的前提下拿到每条消息；AstrBot 生态里
livingmemory 用的就是这个写法（PassiveGroupCaptureFilter）。

另一个收益：采集发生在唤醒判定阶段，与 handler 是否被执行无关。别的插件用更高
priority 的 handler 提前 stop_event() 时，采集仍然完整（此前会断流）。

硬约束：WakingCheckStage 把 filter 抛出的异常当作「插件报错」——会向会话发送错误
消息并终止事件。因此本模块必须吞掉所有异常，绝不向上抛。
"""

from __future__ import annotations

from typing import Any, Callable

from . import astrbot_compat as compat

_CustomFilter: Any = compat.SYMBOLS.CustomFilter

PASSIVE_CAPTURE_AVAILABLE = _CustomFilter is not None
"""框架是否提供 CustomFilter；缺失时采集整体降级为不可用。"""

CaptureSink = Callable[[Any], None]

_SINK: CaptureSink | None = None
"""当前生效的采集回调（由 SuperAstrBotApp 注入）。"""


def set_capture_sink(sink: CaptureSink | None) -> None:
    """注入采集回调；回调必须是同步函数，且自身承担全部异常处理。"""
    global _SINK
    _SINK = sink


def release_capture_sink(sink: CaptureSink | None) -> None:
    """仅在当前回调确实来自该实例时清除它。

    插件重载时新旧实例可能短暂并存；无条件清空会让新实例的采集失效，
    与 release_group_gate 同一考量。

    注意这里不能只用 is：调用方通常传 ``self.capture_message``，而每次属性访问
    都会生成**新的** bound method 对象，身份比较必然失败。bound method 的 ``==``
    比较的是 ``__self__`` 与 ``__func__``，正是我们要的语义。
    """
    global _SINK
    current = _SINK
    if sink is None or current is None:
        return
    if current is sink:
        _SINK = None
        return
    try:
        if current == sink:
            _SINK = None
    except Exception:  # noqa: BLE001  自定义 __eq__ 可能抛异常，按「不匹配」处理
        pass


def capture_sink_ready() -> bool:
    """当前是否有采集回调（供启动日志与状态页说明）。"""
    return _SINK is not None


def _dispatch(event: Any) -> None:
    """把事件交给采集回调，任何异常都在此吞掉。"""
    sink = _SINK
    if sink is None:
        return
    try:
        sink(event)
    except Exception:  # noqa: BLE001  框架会因异常终止事件，这里必须兜底
        pass


if _CustomFilter is not None:

    class PassiveCaptureFilter(_CustomFilter):  # type: ignore[misc, valid-type]
        """恒不通过的门控：真正的工作在 filter() 内完成。"""

        def filter(self, event: Any, cfg: Any) -> bool:
            _dispatch(event)
            return False

else:  # pragma: no cover - 仅老版本框架会走到

    class PassiveCaptureFilter:  # type: ignore[no-redef]
        """占位实现：框架无自定义 filter 时永远不通过、也不采集。"""

        def __init__(self, raise_error: bool = True) -> None:
            self.raise_error = raise_error

        def filter(self, event: Any, cfg: Any) -> bool:
            return False


__all__ = [
    "PASSIVE_CAPTURE_AVAILABLE",
    "CaptureSink",
    "PassiveCaptureFilter",
    "capture_sink_ready",
    "release_capture_sink",
    "set_capture_sink",
]
