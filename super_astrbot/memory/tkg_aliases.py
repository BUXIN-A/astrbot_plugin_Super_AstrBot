"""TKG 实体别名归并（零模型，纯函数模块，便于单测与配置注入）。

动机（对齐 VCP 迁移方案 §1.2）：``_upsert_node`` 以 ``canonical = name.lower()``
做键，「碳酸锂」「锂盐」「Li2CO3」各成一个节点，权重与证据链被稀释。
这里提供：

- ``DEFAULT_ALIAS_MAP``：内置的最小同义词条（小写归一后）；
- ``resolve_alias(name, aliases)``：把别名解析为规范名（链式，最多 3 跳，
  如 ``li2co3 → 碳酸锂 → 锂盐``）；达到跳数上限时返回当前已解析到的目标，
  检测到环或空目标则就地停止。

别名表来源优先级：配置（``latrace.aliases``，形如 ``"锂盐=碳酸锂,Li2CO3"``）
> 内置默认。表只影响**新写入**的节点；已存在的重复节点用
``TemporalGraphService.merge_alias_nodes`` 一次性归并。
"""

from __future__ import annotations

from typing import Mapping

_MAX_ALIAS_HOPS = 3

DEFAULT_ALIAS_MAP: dict[str, str] = {
    # 化学物/药物常用简称（演示条目，运行时可被配置覆盖或清空）
    "li2co3": "碳酸锂",
    "碳酸锂": "锂盐",
    "锂盐": "锂盐",
}


def normalize_alias(name: str) -> str:
    """节点键控用的小写归一（与 ``_upsert_node`` 的 canonical 同一口径）。"""
    return str(name or "").strip().lower()


def resolve_alias(name: str, aliases: Mapping[str, str] | None = None) -> str:
    """把实体名解析为规范名：查别名表（链式，最多 3 跳），未命中原样返回。"""
    canonical = normalize_alias(name)
    if not canonical or not aliases:
        return canonical
    seen: set[str] = {canonical}
    current = canonical
    for _ in range(_MAX_ALIAS_HOPS):
        target = normalize_alias(aliases.get(current, ""))
        if not target or target == current or target in seen:
            break
        current = target
        seen.add(current)
    return current


def parse_alias_config(raw: object) -> dict[str, str]:
    """解析配置里的别名词表。

    接受两种形状：

    - dict：``{"碳酸锂": "锂盐", "Li2CO3": "锂盐"}``（键值都做小写归一）；
    - 字符串：每行/分号一条 ``别名=规范名`` 或 ``别名=别名2=规范名``（多别名链）。
    """
    table: dict[str, str] = {}
    if isinstance(raw, Mapping):
        for key, value in raw.items():
            alias = normalize_alias(str(key))
            target = normalize_alias(str(value))
            if alias and target and alias != target:
                table[alias] = target
        return table
    text = str(raw or "").strip()
    if not text:
        return table
    for line in text.replace("；", ";").replace("\r", "").split("\n"):
        line = line.strip().lstrip("-").strip()
        if not line:
            continue
        parts = [normalize_alias(part) for part in line.replace("=", "=").split("=")]
        parts = [part for part in parts if part]
        for alias in parts[:-1]:
            if alias != parts[-1]:
                table[alias] = parts[-1]
    return table


__all__ = ["DEFAULT_ALIAS_MAP", "normalize_alias", "parse_alias_config", "resolve_alias"]
