"""运行追踪导出（JSONL sink）。

只做旁路观测：把插件内部的召回、注入、门控、分段等中间态写成 JSONL，
供外部「运行追踪控制台」实时读取。任何异常都在本模块内吞掉，绝不影响对话。
"""

from .sink import (
    TRACE_VERSION,
    TraceSink,
    bind_trace,
    current_trace,
    reset_trace,
    trace_ref_for,
)

__all__ = [
    "TRACE_VERSION",
    "TraceSink",
    "bind_trace",
    "current_trace",
    "reset_trace",
    "trace_ref_for",
]
