"""TKG 关系类型推断（零模型、纯规则，独立成模块便于单测）。

动机（对齐 VCP 迁移方案 §1.1-B）：一条记忆内的实体两两连 ``co_occur`` 会把
图变成一张无语义的同权网——13786 条边里 98% 是同一个 ``co_occur``。借 VCP 的
关系语义，用轻量形态规则把常见组合标成可读的关系类型：

- ``belongs_to``：一个实体名是另一个的限定/后缀（「碳酸锂」⊂「锂盐价格」类）；
- ``works_on``：person 与 topic/event 组合（人做事情）；
- ``mentions``：person 与 person（提到某人）；
- ``co_occur``：其余情况保守回落。

规则只做「可解释」的形态判断，不调用模型；任何不确定的情况一律 ``co_occur``。
"""

from __future__ import annotations

RELATION_BELONGS_TO = "belongs_to"
RELATION_WORKS_ON = "works_on"
RELATION_MENTIONS = "mentions"
RELATION_CO_OCCUR = "co_occur"

_KNOWN_RELATIONS: tuple[str, ...] = (
    RELATION_BELONGS_TO,
    RELATION_WORKS_ON,
    RELATION_MENTIONS,
    RELATION_CO_OCCUR,
)

_PERSON_TYPES = frozenset({"person"})
_THING_TYPES = frozenset({"topic", "event", "thing", "place"})


def is_known_relation(relation: str) -> bool:
    return str(relation or "") in _KNOWN_RELATIONS


def _is_cjk(text: str) -> bool:
    return bool(text) and all("\u4e00" <= ch <= "\u9fff" for ch in text)


def _containment(left: str, right: str) -> bool:
    """短名是长名的连续子串（限定关系，如「考研」⊂「考研政治」）。"""
    short, long = (left, right) if len(left) <= len(right) else (right, left)
    return len(short) >= 2 and short in long and short != long


def relation_of(
    src_name: str,
    dst_name: str,
    src_type: str = "",
    dst_type: str = "",
) -> str:
    """按实体名与类型推断两个实体之间的关系标签。"""
    src = str(src_name or "").strip()
    dst = str(dst_name or "").strip()
    if not src or not dst or src == dst:
        return RELATION_CO_OCCUR

    if _containment(src, dst) or _containment(dst, src):
        # 「考研政治」包含「考研」：短的是主题，长的是其下属概念
        return RELATION_BELONGS_TO

    left = str(src_type or "").strip().lower()
    right = str(dst_type or "").strip().lower()
    src_person = left in _PERSON_TYPES or (not left and _looks_like_person(src))
    dst_person = right in _PERSON_TYPES or (not right and _looks_like_person(dst))

    if src_person and dst_person:
        return RELATION_MENTIONS
    if src_person and (right in _THING_TYPES or not right):
        return RELATION_WORKS_ON
    if dst_person and (left in _THING_TYPES or not left):
        # 无向存储（src_id<dst_id），person 在另一侧时语义仍是「人参与此事」
        return RELATION_WORKS_ON
    return RELATION_CO_OCCUR


def _looks_like_person(name: str) -> bool:
    """与 tkg._guess_type 同源的保守猜测：2~4 字 CJK 且无数字视为人名。"""
    text = str(name or "").strip()
    if not text or len(text) > 4:
        return False
    if any(ch.isdigit() for ch in text):
        return False
    return _is_cjk(text)


__all__ = [
    "RELATION_BELONGS_TO",
    "RELATION_CO_OCCUR",
    "RELATION_MENTIONS",
    "RELATION_WORKS_ON",
    "is_known_relation",
    "relation_of",
]
