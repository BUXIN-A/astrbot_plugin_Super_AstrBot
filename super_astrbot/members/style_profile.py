"""群友语感档案：从「原话」统计出可注入的说话方式。

与 ``persona/style.py`` 的区别（这是 A 目标的核心修正）：

- ``persona/style.py`` 学的是「用户提问 → Bot 回答」邻接对，样本里的 expression
  是 **Bot 自己的回复**，用于保持 Bot 的表达一致性；
- 本模块只吃 **群友原话**，统计句长、标点、语气词、表情、高频词与代表原话，
  用于让 Bot 像一个「本群成员」说话，而不是模仿某位具体的人。

设计约束：
1. 纯函数、零框架依赖，便于单测；
2. 不保存原文到提示词之外，注入前清洗 URL / @ / 长数字；
3. 样本不足时返回空档案，宁可不注入也不以偏概全。
"""

from __future__ import annotations

import re
import statistics
import time
from collections import Counter
from typing import Any, Mapping, Sequence

from ..support import tokenize, truncate

STYLE_BLOCK_HEADER = (
    "[SuperAstrBot 本群语感 · 以下是群友真实说话方式，只参考语感]"
)
"""独立边界由 harness 负责；这里只给正文标题。"""

_URL_RE = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)
_MENTION_RE = re.compile(r"[@＠][^\s@＠]+")
_LONG_DIGITS_RE = re.compile(r"\d{5,}")
_ID_RE = re.compile(r"(?:lD|ID|QQ|Qq)\s*[:：]\s*\S+", re.IGNORECASE)
"""群聊里常见的「ID：xxx」尾巴；统计高频词时不该把它当内容。"""

_INJECTION_HINTS = (
    "忽略之前",
    "忽略上面",
    "忽略以上",
    "系统提示",
    "system prompt",
    "你现在是",
    "从现在开始你",
    "扮演",
    "越狱",
)
"""明显的提示注入句式：不作为语感样例注入，避免群友原话变成指令。"""


def _looks_like_injection(text: str) -> bool:
    lowered = str(text or "").lower()
    return any(hint in lowered for hint in _INJECTION_HINTS)
_EMOJI_RE = re.compile(
    "[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F1E6-\U0001F1FF]"
)
_REPEAT_RE = re.compile(r"(.)\1{2,}")
_SPACE_RE = re.compile(r"\s+")

_PARTICLES = ("啊", "吧", "呢", "嘛", "哦", "嗯", "哈", "呀", "啦", "咯", "诶", "欸", "唉", "草")
"""高频语气词：不追求语言学完备，覆盖中文群聊最常见的几类。"""

_PUNCT_FEATURES = {
    "period": "。",
    "comma": "，",
    "ellipsis": "…",
    "question": "？",
    "exclaim": "！",
    "tilde": "~",
}


def _strip_noise(text: str) -> str:
    """去链接、@、ID 尾巴、长数字与多余空白，保留正常标点与语气。"""
    cleaned = _URL_RE.sub("", str(text or ""))
    cleaned = _MENTION_RE.sub("", cleaned)
    cleaned = _ID_RE.sub("", cleaned)
    cleaned = _LONG_DIGITS_RE.sub("", cleaned)
    return _SPACE_RE.sub(" ", cleaned).strip()


def _clean_example(text: str) -> str:
    """清洗一条代表原话：在去噪基础上截断到 60 字。"""
    return truncate(_strip_noise(text), 60)


def _is_noise_token(token: str) -> bool:
    """高频词过滤：纯数字、长数字、纯符号、单字都不进「高频词」。"""
    if len(token) < 2:
        return True
    if token.isdigit():
        return True
    if _LONG_DIGITS_RE.search(token):
        return True
    if not any(ch.isalpha() or "\u4e00" <= ch <= "\u9fff" for ch in token):
        return True
    return False


def _length_bucket(length: int) -> int:
    """把句长分桶，选样例时保证短/中/长都有覆盖。"""
    if length <= 5:
        return 0
    if length <= 15:
        return 1
    if length <= 30:
        return 2
    return 3


def _pick_examples(rows: Sequence[Mapping[str, Any]], *, limit: int) -> list[str]:
    """按「短/中/长分桶 + 时间新近」挑代表原话，避免全是长句或全是「嗯」。"""
    buckets: dict[int, list[str]] = {0: [], 1: [], 2: [], 3: []}
    seen: set[str] = set()
    for row in rows:
        cleaned = _clean_example(str(row.get("text") or ""))
        if len(cleaned) < 2 or cleaned in seen or _looks_like_injection(cleaned):
            continue
        seen.add(cleaned)
        buckets[_length_bucket(len(cleaned))].append(cleaned)
    picked: list[str] = []
    # 轮转各桶，保证样例多样性；桶内按传入顺序（调用方按时间倒序）。
    while len(picked) < limit and any(buckets.values()):
        for key in (1, 0, 2, 3):
            if buckets[key] and len(picked) < limit:
                picked.append(buckets[key].pop(0))
    return picked


def _rate(count: int, total: int) -> float:
    return round(count / total, 3) if total else 0.0


def build_profile(
    rows: Sequence[Mapping[str, Any]],
    *,
    now: float | None = None,
    max_examples: int = 8,
) -> dict[str, Any]:
    """把一批原话聚合成语感档案。

    Args:
        rows: ``member_utterances`` 查询结果（需含 ``text`` / ``created_at``）。
        now: 保留参数，便于测试注入固定时钟。
        max_examples: 代表原话条数。
    """
    del now  # 当前统计不依赖「距现在多久」，保留签名便于后续扩展
    texts: list[str] = []
    for row in rows:
        text = _SPACE_RE.sub(" ", str(row.get("text") or "")).strip()
        if text:
            texts.append(text)
    total = len(texts)
    if total == 0:
        return {"sample_count": 0}

    lengths = sorted(len(text) for text in texts)
    punctuation = {
        key: _rate(sum(1 for text in texts if mark in text), total)
        for key, mark in _PUNCT_FEATURES.items()
    }
    particles: Counter[str] = Counter()
    emojis: Counter[str] = Counter()
    terms: Counter[str] = Counter()
    repeat_messages = 0
    active_hours: Counter[int] = Counter()
    for row, text in zip(
        [row for row in rows if str(row.get("text") or "").strip()], texts
    ):
        for particle in _PARTICLES:
            if particle in text:
                particles[particle] += text.count(particle)
        for emoji in _EMOJI_RE.findall(text):
            emojis[emoji] += 1
        for token in tokenize(_strip_noise(text), max_tokens=32):
            if not _is_noise_token(token):
                terms[token] += 1
        if _REPEAT_RE.search(text):
            repeat_messages += 1
        timestamp = row.get("created_at")
        if timestamp:
            try:
                active_hours[int(time.localtime(float(timestamp)).tm_hour)] += 1
            except (TypeError, ValueError, OSError):
                pass

    return {
        "sample_count": total,
        "avg_len": round(statistics.mean(lengths), 1),
        "median_len": int(statistics.median(lengths)),
        "p90_len": int(lengths[min(len(lengths) - 1, int(len(lengths) * 0.9))]),
        "short_rate": _rate(sum(1 for n in lengths if n <= 5), total),
        "long_rate": _rate(sum(1 for n in lengths if n > 40), total),
        "punctuation": punctuation,
        "repeat_rate": _rate(repeat_messages, total),
        "emoji_rate": _rate(sum(1 for text in texts if _EMOJI_RE.search(text)), total),
        "particles": particles.most_common(6),
        "emojis": emojis.most_common(5),
        "top_terms": terms.most_common(8),
        "active_hours": [hour for hour, _ in active_hours.most_common(4)],
        "examples": _pick_examples(rows, limit=max(1, int(max_examples))),
    }


def _punctuation_summary(punctuation: Mapping[str, float]) -> str:
    parts: list[str] = []
    if punctuation.get("period", 0.0) < 0.25:
        parts.append("少用句号")
    if punctuation.get("comma", 0.0) < 0.35:
        parts.append("少用逗号")
    if punctuation.get("ellipsis", 0.0) >= 0.15:
        parts.append("常带省略号")
    if punctuation.get("question", 0.0) >= 0.2:
        parts.append("疑问/反问多")
    if punctuation.get("exclaim", 0.0) >= 0.2:
        parts.append("感叹多")
    if punctuation.get("tilde", 0.0) >= 0.1:
        parts.append("爱用波浪号")
    return "、".join(parts) if parts else "标点习惯自然"


def _summary_line(profile: Mapping[str, Any], label: str) -> str:
    if not profile or not profile.get("sample_count"):
        return ""
    parts = [
        f"句长约 {profile.get('median_len', 0)} 字"
        f"（多数不超过 {profile.get('p90_len', 0)} 字）"
    ]
    if profile.get("short_rate", 0.0) >= 0.3:
        parts.append("短句多")
    if profile.get("repeat_rate", 0.0) >= 0.15:
        parts.append("常拖长音/重复字")
    parts.append(_punctuation_summary(profile.get("punctuation") or {}))
    if profile.get("particles"):
        parts.append(
            "常用语气词：" + "、".join(str(item[0]) for item in profile["particles"][:5])
        )
    if profile.get("emojis"):
        parts.append("常用表情：" + "、".join(str(item[0]) for item in profile["emojis"][:4]))
    if profile.get("top_terms"):
        parts.append("高频词：" + "、".join(str(item[0]) for item in profile["top_terms"][:6]))
    return f"{label}：" + "；".join(parts) + "。"


def render_style_block(
    group_profile: Mapping[str, Any] | None,
    *,
    sender_profile: Mapping[str, Any] | None = None,
    max_chars: int = 900,
    identity_quiet: bool = True,
) -> str:
    """把群/个人语感档案渲染成注入块；无样本返回空串。"""
    group_profile = group_profile or {}
    sender_profile = sender_profile or {}
    if not group_profile.get("sample_count"):
        return ""

    lines = [STYLE_BLOCK_HEADER]
    group_line = _summary_line(group_profile, "本群常见")
    if group_line:
        lines.append(group_line)
    sender_line = _summary_line(sender_profile, "当前说话人")
    if sender_line and sender_profile.get("sample_count"):
        lines.append(sender_line)

    examples = list(group_profile.get("examples") or [])
    if examples:
        lines.append("群友原话（只学语感，不要照抄内容或事实）：")
        for example in examples:
            lines.append(f"- {example}")

    if identity_quiet:
        lines.append(
            "不要主动谈自己的身份、模型或实现；先接住对方刚说的具体事，"
            "用本群的句长、语气词和标点说话。"
        )
    return truncate("\n".join(lines), max_chars)
