"""回复清洗：把模型误吐进正文的思维链剥掉。

背景（2026-10-30 实机）：部分模型把 ``reasoning_content`` 直接拼进正文，
捕获链路拿到的是「🤔 思考: The user sent ... I'm playing ... persona」。
这类文本一旦进入对话缓冲、风格样本或发送链，会同时造成三个问题：

1. 群友直接看到推理过程（最强 AI 味）；
2. 反思把「我：思考……」当成 Bot 说过的话，污染长期记忆；
3. 风格学习把推理文本当表达样本，越学越偏。

本模块只做纯文本清洗，不依赖框架、不调用模型，便于单测与在发送/采集两侧复用。
"""

from __future__ import annotations

import re

_THINK_BLOCK_RE = re.compile(
    r"<think\b[^>]*>.*?</think\s*>|<thinking\b[^>]*>.*?</thinking\s*>",
    re.IGNORECASE | re.DOTALL,
)
"""成对标签包裹的思维链：整段删除（含标签）。"""

_LINE_MARKER_RE = re.compile(
    r"^\s*(?:🤔\s*)?(?:思考|思维链|Thinking|Reasoning|Thought)\s*[:：]\s*",
    re.IGNORECASE,
)
"""行首推理标记：``🤔 思考:`` / ``思考：`` / ``Thinking:`` 等。"""

_INLINE_MARKER_RE = re.compile(
    r"(?:^|[\s。！？；])(?:🤔\s*)?(?:思考|思维链|Thinking|Reasoning|Thought)\s*[:：]\s*",
    re.IGNORECASE,
)
"""行内推理标记：只删除标记及其后的同行内容，不吞掉下一行正文。"""

_REASONING_TAIL_RE = re.compile(
    r"(?:^|\n)\s*(?:回答|回复|最终回答|Answer|Final answer)\s*[:：]\s*",
    re.IGNORECASE,
)
"""推理后若出现「回答：」，从该处保留正文。"""


def sanitize_reply_text(text: str) -> str:
    """删除正文里的思维链，返回可发送/可入库的纯回复。

    规则刻意保守：
    - 只识别 ``<think>`` 这类成对标签，以及**行首**的「思考/Thinking」标记；
    - 普通句子里出现「我思考了一下」不会被误删；
    - 清洗后为空时返回空串，由调用方跳过发送/采集。
    """
    raw = str(text or "")
    if not raw.strip():
        return ""

    cleaned = _THINK_BLOCK_RE.sub("", raw)

    # 若推理后显式给出「回答：」，保留该行之后的内容，避免把正文一起删掉。
    tail = _REASONING_TAIL_RE.search(cleaned)
    if tail is not None:
        cleaned = cleaned[tail.end() :]

    kept_lines: list[str] = []
    for line in cleaned.splitlines():
        if _LINE_MARKER_RE.match(line):
            # 整行都是推理：丢弃。若同一行后面还有「回答：」，上面的 tail 已处理。
            continue
        inline = _INLINE_MARKER_RE.search(line)
        if inline is not None:
            # 行内出现标记：保留标记前的正文，丢弃标记后的推理。
            line = line[: inline.start()]
        kept_lines.append(line)

    result = "\n".join(kept_lines).strip()
    # 去掉清洗后残留的空标签/孤立符号。
    result = result.strip(" \t\r\n")
    return result
