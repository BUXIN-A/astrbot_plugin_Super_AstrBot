"""文本处理：分词、FTS 查询构造、相似度。

分词策略（分层自适应的一部分）：

- 若 ``jieba`` 可用（AstrBot 宿主已内置），使用其精确模式切分（``cut``），中文效果更好；
- 否则降级为「ASCII 词 + 中文字符 bigram」，保证在没有 jieba 的环境下 FTS 仍可用。
- 两种路径都惰性产出词元，达到 ``max_tokens`` 上限后即停止处理长文本。

索引与查询**必须使用同一套分词**，否则 FTS 命中率会显著下降。
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable, Iterator
from itertools import chain

# 极简停用词表：只去掉高频虚词，减少噪声召回，不追求完整性。
_STOPWORDS = frozenset(
    {
        "的",
        "了",
        "是",
        "在",
        "我",
        "你",
        "他",
        "她",
        "它",
        "们",
        "和",
        "与",
        "就",
        "都",
        "也",
        "还",
        "而",
        "但",
        "或",
        "及",
        "对",
        "把",
        "被",
        "让",
        "给",
        "着",
        "过",
        "呢",
        "吗",
        "吧",
        "啊",
        "呀",
        "嗯",
        "哦",
        "这个",
        "那个",
        "什么",
        "怎么",
        "the",
        "a",
        "an",
        "is",
        "are",
        "was",
        "were",
        "of",
        "to",
        "in",
        "on",
        "and",
        "or",
        "for",
        "with",
        "at",
        "by",
        "it",
        "this",
        "that",
    }
)

_ASCII_WORD_RE = re.compile(r"[A-Za-z0-9_]+")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_TOKEN_RUN_RE = re.compile(r"[\u4e00-\u9fff]+|[A-Za-z0-9_]+")

_jieba_module: object | None = None
_jieba_ready = False


def _get_jieba() -> object | None:
    """惰性加载 jieba，并把其日志压到 WARNING 以下（避免刷屏）。"""
    global _jieba_module, _jieba_ready
    if _jieba_ready:
        return _jieba_module
    _jieba_ready = True
    try:
        import jieba  # type: ignore

        try:
            jieba.setLogLevel(logging.WARNING)
        except Exception:  # 日志级别设置失败无关紧要
            pass
        _jieba_module = jieba
    except Exception:  # 无 jieba 时走 bigram 降级
        _jieba_module = None
    return _jieba_module


def normalize_text(text: str) -> str:
    """统一空白、去掉零宽字符（防注入与检索噪声）。"""
    if not text:
        return ""
    cleaned = (
        text.replace("\u200b", "").replace("\u200c", "").replace("\u200d", "").replace("\ufeff", "")
    )
    return re.sub(r"\s+", " ", cleaned).strip()


def _is_meaningful(token: str) -> bool:
    if not token:
        return False
    if token in _STOPWORDS:
        return False
    # 纯标点/空白丢弃
    return bool(_CJK_RE.search(token) or _ASCII_WORD_RE.search(token))


def _tokenize_with_jieba(text: str) -> Iterator[str]:
    module = _get_jieba()
    if module is None:
        return iter(())
    try:
        pieces = module.cut(text, cut_all=False)  # type: ignore[attr-defined]
        return (piece.strip().lower() for piece in pieces)
    except Exception:  # 分词失败即降级
        return iter(())


def _tokenize_fallback(text: str) -> Iterator[str]:
    for match in _TOKEN_RUN_RE.finditer(text):
        run = match.group()
        if _ASCII_WORD_RE.fullmatch(run):
            yield run.lower()
            continue
        if len(run) == 1:
            yield run
            continue
        # 中文 bigram，保证无词典时也能命中子串
        for index in range(len(run) - 1):
            yield run[index : index + 2]


def _collect_tokens(candidates: Iterable[str], max_tokens: int) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for token in candidates:
        if not _is_meaningful(token) or token in seen:
            continue
        seen.add(token)
        result.append(token)
        if len(result) >= max_tokens:
            break
    return result


def tokenize(text: str, *, max_tokens: int = 128) -> list[str]:
    """分词并去重，保持原有顺序。

    Args:
        text: 原文。
        max_tokens: 单条文本最多保留的词数，防止超长文本撑大索引。
    """
    normalized = normalize_text(text)
    if not normalized:
        return []

    candidates = _tokenize_with_jieba(normalized)
    try:
        first = next(candidates)
        return _collect_tokens(chain((first,), candidates), max_tokens)
    except StopIteration:
        return _collect_tokens(_tokenize_fallback(normalized), max_tokens)
    except Exception:
        # jieba 在迭代过程中失败时，丢弃部分结果并完整切换到稳定的降级分词。
        return _collect_tokens(_tokenize_fallback(normalized), max_tokens)


def build_match_query(tokens: Iterable[str]) -> str:
    """把词元列表构造成 FTS5 MATCH 表达式（OR 连接，逐词加引号转义）。"""
    parts: list[str] = []
    for token in tokens:
        if not token:
            continue
        escaped = token.replace('"', '""')
        parts.append(f'"{escaped}"')
    return " OR ".join(parts)


def jaccard(left: Iterable[str], right: Iterable[str]) -> float:
    """词袋 Jaccard 相似度，用于召回结果去重。"""
    left_set = set(left)
    right_set = set(right)
    if not left_set or not right_set:
        return 0.0
    union = left_set | right_set
    if not union:
        return 0.0
    return len(left_set & right_set) / len(union)


_HOSTILE_PHRASES: tuple[str, ...] = (
    # 命令 / 驱赶 / 责备 / 反问指责 / 翻旧账的口吻（命中即视为「不适合被模仿」）。
    "别跟我",
    "别绕",
    "别老跟我",
    "别拐弯",
    "少拿",
    "少跟我",
    "少问",
    "用不着你",
    "是不是一直",
    "想好了再",
    "先想好",
    "轮到你",
    "看不懂你",
    "你先说清楚",
    "有话直接问",
    "你要找我就",
    "谁让你",
    "关你什么",
    "你当我是",
    "问这么多",
    "打听什么",
    "别找我",
    "别以为",
    "你别",
    "少来",
    "啰嗦",
    "废话",
    "幼稚",
    "可笑",
    "自作多情",
)

_BENIGN_IMPERATIVE_PREFIXES: tuple[str, ...] = (
    # 同样以祈使动词开头、但语义是关心/安抚的表达，不应被误伤。
    "别担心",
    "别急",
    "别客气",
    "别在意",
    "别怕",
    "别难过",
    "别勉强",
    "别太",
    "别忘",
    "别熬夜",
    "别累",
    "少喝",
    "少吃",
    "少熬",
)

_IMPERATIVE_STARTS: tuple[str, ...] = ("别", "少", "你先", "你要", "给我", "要想")


def looks_hostile_expression(text: str) -> bool:
    """判断一句「Bot 说过的话」是否带着发号施令 / 责备 / 反问问责的口吻。

    用途：风格样本的准入检查（学习侧与审核侧共用）。风格模仿的样本会作为
    few-shot「表达参考」注入后续对话——一旦把呛人的口吻学进去，同类场景就会
    反复复现同款语气，并生成更过火的新变体（实测：一句「有话直接问，别绕着」
    入库后，同场景开始产出「有话就说，别跟我绕」；对方说「单纯想和你聊天」时
    甚至回出「别绕回昨天那些话」）。

    因此样本准入宁可从严：命中具体短语，或以祈使动词开头且紧接着出现「我/你」
    这类对人指向，即判定不适合作为表达范例。
    """
    content = (text or "").strip()
    if not content:
        return False
    if any(phrase in content for phrase in _HOSTILE_PHRASES):
        return True
    if content.startswith(_BENIGN_IMPERATIVE_PREFIXES):
        return False
    for start in _IMPERATIVE_STARTS:
        if not content.startswith(start):
            continue
        head = content[len(start) : len(start) + 8]
        if "我" in head or "你" in head:
            return True
    return False


def truncate(text: str, limit: int, suffix: str = "…") -> str:
    """按字符截断（不含 emoji 宽度修正，够用即可）。"""
    if limit <= 0 or len(text) <= limit:
        return text
    if limit <= len(suffix):
        return text[:limit]
    return text[: limit - len(suffix)] + suffix
