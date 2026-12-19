"""TVS 风格的变量模板表（``{{var}}`` 批量定义与复用，见迁移方案 §6）。

VCP 用 ``{{var}}`` 在 Agent 文件里引用集中定义的变量；本插件把同一机制
移植到 persona 注入模板：``{{user_name}}``、``{{bot_mood}}`` 这类占位符
由变量表统一解析，改一处全局生效。

存储：复用既有 ``kv_state`` 表（StateStore 协议），键为 ``variables:<scope>``，
值为 ``{变量名: 值}`` 的 JSON。变量名与值都做清洗（长度上限、去空白）。
"""

from __future__ import annotations

import re
from typing import Any, Mapping

MAX_VAR_KEY = 32
MAX_VAR_VALUE = 200

_VAR_RE = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]{0," + str(MAX_VAR_KEY - 1) + r"})\s*\}\}")

_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def sanitize_key(key: str) -> str | None:
    """变量名清洗：仅字母/数字/下划线且不以数字开头；非法返回 None。"""
    text = str(key or "").strip()
    if not text or len(text) > MAX_VAR_KEY or not _KEY_RE.match(text):
        return None
    return text


def sanitize_value(value: str) -> str:
    """变量值清洗：去首尾空白并截断。"""
    return str(value or "").strip()[:MAX_VAR_VALUE]


def resolve_template(template: str, variables: Mapping[str, str]) -> str:
    """把模板里的 ``{{key}}`` 替换为变量值；未定义的占位符原样保留。

    纯函数（便于单测与无 IO 场景复用）： personas 注入前对每个注入块调用。
    """
    text = str(template or "")
    if "{{" not in text:
        return text

    def _sub(match: re.Match[str]) -> str:
        key = match.group(1)
        value = variables.get(key)
        return str(value) if value is not None else match.group(0)

    return _VAR_RE.sub(_sub, text)


class VariableTable:
    """按作用域持久化的变量表（``/sab var set|list`` 与 persona 注入共用）。"""

    KEY_PREFIX = "variables:"

    def __init__(self, store: Any, *, scope_key: str = "global") -> None:
        self._store = store
        self._scope_key = str(scope_key or "global")
        self._cache: dict[str, str] | None = None

    @property
    def state_key(self) -> str:
        return self.KEY_PREFIX + self._scope_key

    async def load(self) -> dict[str, str]:
        """读取当前作用域的变量表（进程内缓存，写后失效）。"""
        if self._cache is not None:
            return dict(self._cache)
        try:
            raw = await self._store.get(self.state_key, {})
        except Exception:
            raw = {}
        if not isinstance(raw, Mapping):
            raw = {}
        self._cache = {
            sanitize_key(str(key)) or str(key): sanitize_value(str(value))
            for key, value in raw.items()
        }
        return dict(self._cache)

    async def set(self, key: str, value: str) -> bool:
        """设置一个变量；变量名非法返回 False。"""
        clean = sanitize_key(key)
        if clean is None:
            return False
        table = await self.load()
        table[clean] = sanitize_value(value)
        await self._save(table)
        return True

    async def delete(self, key: str) -> bool:
        table = await self.load()
        if key not in table:
            return False
        del table[key]
        await self._save(table)
        return True

    async def _save(self, table: Mapping[str, str]) -> None:
        await self._store.set(self.state_key, dict(table))
        self._cache = dict(table)

    async def resolve(self, template: str) -> str:
        """用当前作用域变量解析模板（先加载再替换）。"""
        return resolve_template(template, await self.load())


__all__ = [
    "MAX_VAR_KEY",
    "MAX_VAR_VALUE",
    "VariableTable",
    "resolve_template",
    "sanitize_key",
    "sanitize_value",
]
