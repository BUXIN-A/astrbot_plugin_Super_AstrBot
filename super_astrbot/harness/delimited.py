"""VCP「始」「末」工具协议解析（迁移方案 §10）。

VCP 用自研中文定界符 ``「始」...「末」`` 包裹工具段，抗模型输出格式抖动：
模型有时无视原生 ``tool_calls`` 通道，把工具调用直接写进正文。这里提供
**双通道**解析——标准 ``tool_calls`` 缺失时，从正文里识别定界符包裹的 JSON。

约定：

- ``「始」{"name": "工具名", "arguments": {...}}「末」``（完整形式）；
- ``「始」{"name": "工具名", "args": {...}}「末」``（arguments 别名）；
- 一段正文里可出现多对定界符，按出现顺序返回；
- 解析失败一律返回空列表，绝不抛异常（与 ``safe_detail`` 约定一致）。

使用方：``extract_json_entries`` 已兼容「正文含定界符」的 JSON 提取
（graph / reflection 等所有结构化输出因此免疫定界符包裹）；
本模块额外暴露 ``parse_delimited_tool`` 供工具链路按需调用。
"""

from __future__ import annotations

import json
from typing import Any

OPEN_MARK = "「始」"
CLOSE_MARK = "「末」"


def _strip_outer(text: str) -> str:
    return text.strip().strip("，。；,; ")


def parse_delimited_tool(text: str) -> list[dict[str, Any]]:
    """从模型正文里解析 ``「始」...「末」`` 包裹的工具调用。

    返回 ``[{"name": ..., "arguments": {...}}, ...]``；无定界符或内容
    不可解析时返回空列表。arguments 不是对象时替换为空 dict（保守降级）。
    """
    raw = str(text or "")
    if OPEN_MARK not in raw or CLOSE_MARK not in raw:
        return []
    calls: list[dict[str, Any]] = []
    remaining = raw
    while OPEN_MARK in remaining and CLOSE_MARK in remaining:
        _, _, after_open = remaining.partition(OPEN_MARK)
        payload, _, remaining = after_open.partition(CLOSE_MARK)
        payload = _strip_outer(payload)
        if not payload:
            continue
        try:
            parsed = json.loads(payload)
        except (TypeError, ValueError):
            continue
        if not isinstance(parsed, dict):
            continue
        name = str(parsed.get("name") or parsed.get("tool") or "").strip()
        if not name:
            continue
        arguments = parsed.get("arguments", parsed.get("args"))
        if not isinstance(arguments, dict):
            arguments = {}
        calls.append({"name": name, "arguments": arguments})
    return calls


def contains_delimiters(text: str) -> bool:
    """快速判断正文里是否出现定界符（供日志/遥测）。"""
    raw = str(text or "")
    return OPEN_MARK in raw and CLOSE_MARK in raw


__all__ = ["CLOSE_MARK", "OPEN_MARK", "contains_delimiters", "parse_delimited_tool"]
