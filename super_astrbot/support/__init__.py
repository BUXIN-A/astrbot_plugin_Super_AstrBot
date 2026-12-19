"""跨层共享的纯工具包（零依赖、无副作用）。

放在独立包是为了避免「storage 依赖 memory」这类反向依赖：
分词与相似度既被索引层（storage）使用，也被检索层（memory）使用。
"""

from .decay import half_life_factor
from .json_utils import extract_json, extract_json_entries, parse_payload, strip_fences
from .prompts import (
    PROMPT_PREFIX,
    PromptOverlay,
    PromptOverrides,
    PromptSpec,
    PromptStore,
    missing_placeholders,
    render,
)
from .reply_sanitize import sanitize_reply_text
from .text import (
    build_match_query,
    jaccard,
    looks_hostile_expression,
    normalize_text,
    tokenize,
    truncate,
)
from .tokens import (
    MESSAGE_OVERHEAD,
    estimate_message_tokens,
    estimate_messages_tokens,
    estimate_tokens,
)

__all__ = [
    "tokenize",
    "build_match_query",
    "jaccard",
    "looks_hostile_expression",
    "normalize_text",
    "sanitize_reply_text",
    "truncate",
    "MESSAGE_OVERHEAD",
    "estimate_tokens",
    "estimate_message_tokens",
    "estimate_messages_tokens",
    "PROMPT_PREFIX",
    "PromptOverlay",
    "PromptOverrides",
    "PromptSpec",
    "PromptStore",
    "missing_placeholders",
    "render",
    "extract_json",
    "extract_json_entries",
    "strip_fences",
    "parse_payload",
    "half_life_factor",
]
