"""JSON 容错解析工具。

两类场景共用一个出口：

- **模型输出**：经常把 JSON 包在 Markdown 围栏里，或在前后附带解释性文字，
  需要「剥围栏 + 截取最外层括号」；各业务域原本各写一套，容错口径互不一致。
- **待审记录的 payload**：数据库里存的是 JSON 文本，读取时需要同样的容错。

约定：**任何失败都返回 None / 空值，绝不抛异常**——解析失败由调用方决定降级方式。
"""

from __future__ import annotations

import json
import re
from typing import Any, Literal, Mapping

_FENCE_RE = re.compile(r"```[a-zA-Z0-9_-]*\s*(.*?)```", re.DOTALL)

_THINK_RE = re.compile(r"<think\b[^>]*>.*?</think\s*>", re.DOTALL | re.IGNORECASE)

JsonKind = Literal["object", "array", "any"]

_DELIMITED_OPEN = "「始」"
_DELIMITED_CLOSE = "「末」"


def _strip_tool_delimiters(text: str) -> str:
    """剥掉 VCP「始」「末」工具定界符，只留包裹内容。

    部分接入了 VCP 风格协议的模型会把 JSON 直接包在定界符里输出；
    不剥掉的话「最外层括号」启发式会带上「始」前的正文而解析失败。
    没有定界符时原样返回（零开销快速路径）。
    """
    body = str(text or "")
    if _DELIMITED_OPEN not in body or _DELIMITED_CLOSE not in body:
        return body
    kept: list[str] = []
    remaining = body
    while _DELIMITED_OPEN in remaining:
        before, _, rest = remaining.partition(_DELIMITED_OPEN)
        kept.append(before)
        inner, has_close, rest = rest.partition(_DELIMITED_CLOSE)
        if has_close:
            kept.append(inner)
            remaining = rest
        else:
            # 只有开符没有闭符：视为普通文本，原样保留剩余部分
            kept.append(_DELIMITED_OPEN + rest)
            break
    else:
        kept.append(remaining)
    return "".join(kept)


def strip_fences(text: str) -> str:
    """剥掉 Markdown 代码围栏；没有完整围栏时原样返回（两侧仅去空白）。"""
    body = str(text or "").strip()
    match = _FENCE_RE.search(body)
    if match:
        return match.group(1).strip()
    return body


def _strip_think(text: str) -> str:
    """去掉 <think>...</think> 思考块（部分模型会把思维链一起吐出来）。"""
    return _THINK_RE.sub("", text or "")


def _repair_json(body: str) -> str:
    """常见畸形 JSON 的确定性修复：中文引号、尾随逗号。"""
    s = body or ""
    s = s.replace("\u201c", '"').replace("\u201d", '"')  # 中文双引号 -> "
    s = s.replace("\u2018", "'").replace("\u2019", "'")  # 中文单引号 -> '
    s = re.sub(r",\s*([}\]])", r"\1", s)  # ,} / ,] 去掉尾随逗号
    return s


def extract_json(text: str, *, kind: JsonKind = "object") -> Any:
    """截取最外层括号并解析为 JSON。

    Args:
        text: 模型原始输出。
        kind: ``object`` 只接受 ``{...}``；``array`` 只接受 ``[...]``；
            ``any`` 依次尝试对象与数组。

    Returns:
        解析结果；失败、类型不符或为空时返回 ``None``。
    """
    if not text:
        return None
    body = _repair_json(_strip_think(_strip_tool_delimiters(strip_fences(text))))
    pairs: tuple[tuple[str, str], ...]
    if kind == "array":
        pairs = (("[", "]"),)
    elif kind == "object":
        pairs = (("{", "}"),)
    else:
        pairs = (("{", "}"), ("[", "]"))

    for opener, closer in pairs:
        start = body.find(opener)
        end = body.rfind(closer)
        if start == -1 or end <= start:
            continue
        try:
            parsed = json.loads(body[start : end + 1])
        except (TypeError, ValueError):
            continue
        if kind == "array" and not isinstance(parsed, list):
            continue
        if kind == "object" and not isinstance(parsed, dict):
            continue
        return parsed
    return None


def extract_json_entries(text: str) -> list[dict[str, Any]]:
    """尽力从模型输出里取出一组对象；失败返回空列表，绝不抛异常。

    依次尝试：① JSON 数组或单个 JSON 对象（按正文里**先出现的括号**定序）
    -> ② JSONL（一行一个对象）-> ③ 兜底再试对象。

    反思/周度洞察/整合要求模型输出对象集合，而实际输出常带围栏、思考块、
    中文引号或逐行对象——本入口把这几种形状都收敛成一个出口。

    为什么按「首个括号」定序而不是数组恒优先：反思产出是**单个对象**
    （summary + facts），若正文以 ``{"summary": ...`` 开头而 ``tags`` 字段
    缺失，数组启发式会命中内部的 ``facts`` 数组并把它当成条目集合返回——
    summary 因此被整体丢弃（实测缺陷）。正文先出现 ``{`` 就先试对象，
    先出现 ``[`` 才先试数组；数组分支命中但全非对象时仍继续降级。
    """
    if not text:
        return []

    cleaned = _repair_json(_strip_think(_strip_tool_delimiters(strip_fences(text))))
    first_object = cleaned.find("{")
    first_array = cleaned.find("[")
    object_first = first_object != -1 and (first_array == -1 or first_object < first_array)
    attempts: tuple[JsonKind, ...] = ("object", "array") if object_first else ("array", "object")

    for kind in attempts:
        parsed = extract_json(text, kind=kind)
        if isinstance(parsed, list):
            entries = [item for item in parsed if isinstance(item, dict)]
            if entries:
                return entries
        elif isinstance(parsed, dict):
            return [parsed]

    line_entries: list[dict[str, Any]] = []
    for line in cleaned.splitlines():
        line = line.strip().rstrip(",")
        if not line or line in ("[", "]"):
            continue
        try:
            obj = json.loads(line)
        except (TypeError, ValueError):
            continue
        if isinstance(obj, dict):
            line_entries.append(obj)
    if line_entries:
        return line_entries

    return []


def parse_payload(raw: Any) -> dict[str, Any] | None:
    """把待审记录的 ``payload`` 解析为字典；失败返回 ``None``（不抛异常）。

    已是字典（例如直接从内存传入）时原样复制；空值视为空字典。
    """
    if isinstance(raw, Mapping):
        return dict(raw)
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return parsed if isinstance(parsed, dict) else None


__all__ = ["JsonKind", "extract_json", "extract_json_entries", "parse_payload", "strip_fences"]
