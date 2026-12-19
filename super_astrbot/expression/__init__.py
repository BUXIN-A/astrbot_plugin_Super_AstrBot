"""表达层：把「一句话」拆成「几句人话」。

本包只做纯逻辑（可单测、无框架依赖），发送落地在 ``harness/astrbot_split.py``。
"""

from .segmenter import (
    DEFAULT_SPLIT_CHARS,
    DelayProfile,
    SegmentPlan,
    SplitConfig,
    plan_segments,
    split_text,
)

__all__ = [
    "DEFAULT_SPLIT_CHARS",
    "DelayProfile",
    "SegmentPlan",
    "SplitConfig",
    "plan_segments",
    "split_text",
]
