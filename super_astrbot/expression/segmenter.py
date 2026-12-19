"""对话分段：把一条长回复拆成几条短消息，并给出每段之间的停顿。

设计取舍（与「按标点无脑切」不同）：

- **只切在句末**：逗号、顿号不切，否则会得到「我今天去了超市，」这种断气句；
- **保护不可切区间**：URL、代码块、行内代码、成对引号/书名号内部不切；
- **短段合并**：切完小于 ``min_segment_chars`` 的碎片并回相邻段，
  避免「嗯。」单独发一条；
- **段数上限 + 均衡**：超过 ``max_segments`` 时优先合并最短的相邻对，
  而不是把后半段整体塞进最后一条；
- **停顿按「下一段长度」算**：人打字是按要说的内容估时间的，不是按上一段。

纯函数、无框架依赖：本模块不 import astrbot，便于单测与复用。
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from ..spec.capabilities import (
    as_bool,
    as_char_tuple,
    as_float,
    as_int,
    as_str,
    as_str_tuple,
    get_path,
)

DEFAULT_SPLIT_CHARS: tuple[str, ...] = ("。", "！", "？", "!", "?", "；", ";", "…", "\n")

DEFAULT_PROTECT_PATTERNS: tuple[str, ...] = (
    r"https?://[^\s，。！？；、）】」》]+",
    r"```[\s\S]*?```",
    r"`[^`\n]+`",
    r"「[^」]*」",
    r"“[^”]*”",
    r"《[^》]*》",
)
"""默认保护区间：这些片段内部不切（切开会破坏语义或链接）。

URL 的字符集刻意排除中文标点：否则 ``https?://\\S+`` 会把链接后面的「。」一起吞掉，
整段后半句都变成"不可切"。
"""


@dataclass(frozen=True)
class DelayProfile:
    """发送节奏：固定停顿 / 按打字速度 / 两者叠加。

    - ``pause``：``base + per_char × 字数``（旧行为，适合慢慢说）；
    - ``typing``：按 ``typing_cps`` 估算打字时间，``read_cps`` 估算读消息时间；
    - ``both``：打字时间 + 固定 ``base`` 停顿。
    """

    base: float
    per_char: float
    jitter: float
    cap: float
    mode: str = "pause"
    typing_cps: float = 4.0
    read_cps: float = 8.0
    segment_gap: float = 2.0

    def delay_for(self, text: str, rng: random.Random | None = None) -> float:
        """段间停顿（首段由 ``first_delay`` 处理）。

        typing 模式下不是「下一段字数 ÷ 速度」这么短，而是先加一个
        ``segment_gap`` 基础停顿，再叠该段打字时间；否则 5 字短段只等 1.25 秒，
        观感仍像连发。
        """
        picker = rng or random
        if self.mode == "typing":
            raw = self.segment_gap + len(text) / max(0.5, self.typing_cps)
        elif self.mode == "both":
            raw = self.base + self.segment_gap + len(text) / max(0.5, self.typing_cps)
        else:
            raw = self.base + self.per_char * len(text)
        raw += picker.uniform(-self.jitter, self.jitter)
        return max(0.2, min(self.cap, raw))

    def first_delay(
        self, text: str, *, read_chars: int = 0, rng: random.Random | None = None
    ) -> float:
        """首段前的等待：读消息 + 首段打字 + 可选固定停顿 + 抖动。"""
        picker = rng or random
        if self.mode in {"typing", "both"}:
            read = min(3.0, max(0, int(read_chars)) / max(1.0, self.read_cps))
            typing = len(text) / max(0.5, self.typing_cps)
            pause = self.base if self.mode == "both" else 0.0
            raw = read + typing + pause
        else:
            raw = self.base * 0.8 + self.per_char * len(text)
        raw += picker.uniform(0.0, self.jitter)
        return max(0.2, min(self.cap, raw))


PROFILES: dict[str, DelayProfile] = {
    "fast": DelayProfile(0.25, 0.006, 0.10, 2.0),
    "natural": DelayProfile(0.45, 0.012, 0.25, 3.0),
    "slow": DelayProfile(0.70, 0.018, 0.40, 4.5),
}
DEFAULT_PROFILE = "natural"


@dataclass(frozen=True)
class SplitConfig:
    """分段配置（全部来自 ``splitter.*``，默认关闭）。"""

    enabled: bool = False
    max_segments: int = 3
    min_chars: int = 12
    max_chars: int = 120
    min_segment_chars: int = 6
    split_chars: tuple[str, ...] = DEFAULT_SPLIT_CHARS
    protect_patterns: tuple[str, ...] = DEFAULT_PROTECT_PATTERNS
    balanced: bool = True
    delay_profile: str = DEFAULT_PROFILE
    delay_base: float = -1.0
    delay_per_char: float = -1.0
    delay_jitter: float = -1.0
    delay_cap: float = -1.0
    delay_mode: str = "pause"
    typing_cps: float = 4.0
    read_cps: float = 8.0
    segment_gap_seconds: float = 2.0
    quote_first: bool = True
    group_only: bool = False
    stand_down_when_peer: bool = True
    """装了别的分段插件时是否让位：两家都挂在同一钩子上，同时开会把一句话切两遍。"""
    whitelist: tuple[str, ...] = ()
    blacklist: tuple[str, ...] = ()

    def profile(self) -> DelayProfile:
        """解析最终停顿档位：显式数值优先于档位预设。"""
        preset = PROFILES.get(self.delay_profile, PROFILES[DEFAULT_PROFILE])
        return DelayProfile(
            base=self.delay_base if self.delay_base >= 0 else preset.base,
            per_char=self.delay_per_char if self.delay_per_char >= 0 else preset.per_char,
            jitter=self.delay_jitter if self.delay_jitter >= 0 else preset.jitter,
            cap=self.delay_cap if self.delay_cap > 0 else preset.cap,
            mode=self.delay_mode,
            typing_cps=self.typing_cps,
            read_cps=self.read_cps,
            segment_gap=self.segment_gap_seconds,
        )

    def allows(self, *, umo: str, group_id: str = "") -> bool:
        """会话名单判定（黑名单优先）。"""
        candidates = {umo, group_id, umo.rsplit(":", 1)[-1]}
        candidates.discard("")
        if self.blacklist and candidates & set(self.blacklist):
            return False
        if self.whitelist:
            return bool(candidates & set(self.whitelist))
        return True

    @classmethod
    def from_mapping(cls, config: Mapping[str, Any]) -> "SplitConfig":
        profile = as_str(get_path(config, "splitter.delay_profile", DEFAULT_PROFILE)).strip()
        if profile not in PROFILES:
            profile = DEFAULT_PROFILE
        delay_mode = as_str(get_path(config, "splitter.delay_mode", "pause")).strip().lower()
        if delay_mode not in {"pause", "typing", "both"}:
            delay_mode = "pause"
        return cls(
            enabled=as_bool(get_path(config, "splitter.enabled", False), False),
            max_segments=as_int(get_path(config, "splitter.max_segments", 3), 3, low=1, high=10),
            min_chars=as_int(get_path(config, "splitter.min_chars", 12), 12, low=1, high=200),
            max_chars=as_int(get_path(config, "splitter.max_chars", 120), 120, low=20, high=1000),
            min_segment_chars=as_int(
                get_path(config, "splitter.min_segment_chars", 6), 6, low=1, high=100
            ),
            split_chars=as_char_tuple(
                get_path(config, "splitter.split_chars", list(DEFAULT_SPLIT_CHARS))
            )
            or DEFAULT_SPLIT_CHARS,
            protect_patterns=as_str_tuple(
                get_path(config, "splitter.protect_patterns", list(DEFAULT_PROTECT_PATTERNS))
            ),
            balanced=as_bool(get_path(config, "splitter.balanced", True), True),
            delay_profile=profile,
            delay_base=as_float(get_path(config, "splitter.delay_base", -1.0), -1.0, low=-1.0, high=10.0),
            delay_per_char=as_float(
                get_path(config, "splitter.delay_per_char", -1.0), -1.0, low=-1.0, high=1.0
            ),
            delay_jitter=as_float(
                get_path(config, "splitter.delay_jitter", -1.0), -1.0, low=-1.0, high=5.0
            ),
            delay_cap=as_float(get_path(config, "splitter.delay_cap", -1.0), -1.0, low=-1.0, high=30.0),
            delay_mode=delay_mode,
            typing_cps=as_float(
                get_path(config, "splitter.typing_cps", 4.0), 4.0, low=0.5, high=20.0
            ),
            read_cps=as_float(
                get_path(config, "splitter.read_cps", 8.0), 8.0, low=1.0, high=50.0
            ),
            segment_gap_seconds=as_float(
                get_path(config, "splitter.segment_gap_seconds", 2.0),
                2.0,
                low=0.0,
                high=10.0,
            ),
            quote_first=as_bool(get_path(config, "splitter.quote_first", True), True),
            group_only=as_bool(get_path(config, "splitter.group_only", False), False),
            stand_down_when_peer=as_bool(
                get_path(config, "splitter.stand_down_when_peer", True), True
            ),
            whitelist=as_str_tuple(get_path(config, "splitter.whitelist", [])),
            blacklist=as_str_tuple(get_path(config, "splitter.blacklist", [])),
        )


@dataclass(frozen=True)
class SegmentPlan:
    """一次分段的结果：各段文本 + 每段「发送前」的停顿（首段为 0）。"""

    segments: tuple[str, ...]
    delays: tuple[float, ...] = field(default_factory=tuple)

    @property
    def count(self) -> int:
        return len(self.segments)

    @property
    def total_delay(self) -> float:
        return sum(self.delays)


def _protected_spans(text: str, patterns: Sequence[str]) -> list[tuple[int, int]]:
    """算出不可切分的字符区间（左闭右开）。"""
    spans: list[tuple[int, int]] = []
    for pattern in patterns:
        try:
            for match in re.finditer(pattern, text, flags=re.DOTALL):
                if match.end() > match.start():
                    spans.append((match.start(), match.end()))
        except re.error:
            continue
    spans.sort()
    return spans


def _inside(index: int, spans: Sequence[tuple[int, int]]) -> bool:
    return any(start < index < end for start, end in spans)


def _cut_positions(text: str, config: SplitConfig) -> list[int]:
    """句末切点（字符之后的位置），跳过受保护区间内部。"""
    spans = _protected_spans(text, config.protect_patterns)
    marks = set(config.split_chars) or set(DEFAULT_SPLIT_CHARS)
    positions: list[int] = []
    for index, char in enumerate(text):
        if char not in marks:
            continue
        cut = index + 1
        if cut >= len(text) or _inside(cut, spans):
            continue
        positions.append(cut)
    return positions


def _hard_wrap(piece: str, limit: int) -> list[str]:
    """超长段的兜底切分：优先在逗号/空格处断，否则硬断。"""
    if limit <= 0 or len(piece) <= limit:
        return [piece]
    chunks: list[str] = []
    rest = piece
    while len(rest) > limit:
        window = rest[:limit]
        cut = max(window.rfind("，"), window.rfind(","), window.rfind(" "))
        if cut < limit // 2:
            cut = limit
        else:
            cut += 1
        chunks.append(rest[:cut])
        rest = rest[cut:]
    if rest:
        chunks.append(rest)
    return chunks


def _merge_short(pieces: list[str], min_chars: int) -> list[str]:
    """把过短的碎片并回相邻段（优先并到前一段，首段则并到后一段）。"""
    if len(pieces) <= 1:
        return pieces
    merged: list[str] = []
    for piece in pieces:
        if not piece.strip():
            continue
        if merged and len(piece.strip()) < min_chars:
            merged[-1] = merged[-1] + piece
        else:
            merged.append(piece)
    # 首段过短时并到第二段，避免「嗯。」单独发
    if len(merged) > 1 and len(merged[0].strip()) < min_chars:
        merged[1] = merged[0] + merged[1]
        merged.pop(0)
    return merged


def _rebalance(pieces: list[str], max_segments: int) -> list[str]:
    """段数超限时，反复合并「合并后最短」的相邻对。"""
    while len(pieces) > max(1, max_segments):
        best_index = 0
        best_length = None
        for index in range(len(pieces) - 1):
            length = len(pieces[index]) + len(pieces[index + 1])
            if best_length is None or length < best_length:
                best_length = length
                best_index = index
        pieces[best_index] = pieces[best_index] + pieces[best_index + 1]
        pieces.pop(best_index + 1)
    return pieces


def split_text(text: str, config: SplitConfig) -> list[str]:
    """把一段文本切成若干段；不满足条件时返回原文单段。"""
    body = str(text or "").strip()
    if not body or len(body) < config.min_chars or config.max_segments <= 1:
        return [body] if body else []

    positions = _cut_positions(body, config)
    if not positions:
        return _hard_wrap(body, config.max_chars)

    pieces: list[str] = []
    start = 0
    for cut in positions:
        pieces.append(body[start:cut])
        start = cut
    if start < len(body):
        pieces.append(body[start:])

    expanded: list[str] = []
    for piece in pieces:
        expanded.extend(_hard_wrap(piece, config.max_chars))

    merged = _merge_short(expanded, config.min_segment_chars)
    if config.balanced:
        merged = _rebalance(merged, config.max_segments)
    elif len(merged) > config.max_segments:
        # 非均衡模式：保留前 N-1 段，其余整体并入最后一段，段数仍受上限约束
        keep = max(1, config.max_segments - 1)
        merged = merged[:keep] + ["".join(merged[keep:])]

    cleaned = [piece.strip() for piece in merged if piece.strip()]
    return cleaned if len(cleaned) > 1 else ([body] if body else [])


def plan_segments(
    text: str, config: SplitConfig, *, rng: random.Random | None = None
) -> SegmentPlan:
    """切分并给出停顿表；不足两段时返回单段、零停顿。"""
    segments = split_text(text, config)
    if len(segments) < 2:
        return SegmentPlan(tuple(segments), (0.0,) if segments else ())
    profile = config.profile()
    picker = rng or random
    delays = [0.0]
    for segment in segments[1:]:
        delays.append(round(profile.delay_for(segment, picker), 2))
    return SegmentPlan(tuple(segments), tuple(delays))
