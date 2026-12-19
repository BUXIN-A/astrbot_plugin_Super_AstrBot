"""配置迁移：让「改了默认值」的改造在已有实例上真正生效。

AstrBot 的 AstrBotConfig 只在**缺键**时补默认值（check_config_integrity），不会覆盖
已经存在的旧值。于是「把某个默认值从 3 调到 6」这类改造，在新装实例上生效，在已经
装过插件的实例上却仍然停在 3 —— 代码与文档都按新值描述，用户看到的是旧值，形成
静默落差（实测：latrace.recall_extra 的 3→6 改造在运行实例上并未生效）。

本模块的迁移是**一次性、可判定**的：

- 只处理「当前值恰好等于旧默认值」的键；用户显式改过的值一律原样保留；
- 迁移进度记录在插件 KV 里（config:migration_version），同一迁移只跑一次；
- 是否落盘由调用方决定（宿主不可写时只改内存并如实报告，不假装成功）。

新增迁移时只需往 MIGRATIONS 追加一条并递增 version；不要修改已发布迁移的语义。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from .capabilities import get_path, set_path

KV_MIGRATION_VERSION = "config:migration_version"


@dataclass(frozen=True)
class ConfigMigration:
    """一条键值级的默认值迁移。"""

    version: int
    path: str
    legacy: Any
    current: Any
    reason: str


MIGRATIONS: tuple[ConfigMigration, ...] = (
    ConfigMigration(
        version=1,
        path="latrace.recall_extra",
        legacy=3,
        current=6,
        reason="LATRACE 图扩展补充条数默认 3→6（VCP 迁移方案 §1.3）",
    ),
)

LATEST_VERSION = max((item.version for item in MIGRATIONS), default=0)


@dataclass
class MigrationOutcome:
    """一次迁移的结果（供日志与状态页展示）。"""

    stored: int = 0
    target: int = LATEST_VERSION
    applied: list[dict[str, Any]] = field(default_factory=list)
    skipped: list[dict[str, Any]] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        return bool(self.applied)

    def to_dict(self) -> dict[str, Any]:
        return {
            "stored": self.stored,
            "target": self.target,
            "applied": list(self.applied),
            "skipped": list(self.skipped),
        }


def _same_value(left: Any, right: Any) -> bool:
    """宽松比较：数字在 int/float 之间视为相等，其余要求类型与取值一致。

    配置来自 JSON，正常是 int；但宿主或人工编辑可能写成 "3" 或 3.0，
    既然迁移的前提是「看起来还是旧默认值」，这里按数值语义判断。
    """
    if isinstance(left, bool) or isinstance(right, bool):
        return bool(left) is bool(right)
    try:
        return float(left) == float(right)
    except (TypeError, ValueError):
        return left == right


def migrate(config: Any, stored_version: int) -> MigrationOutcome:
    """按已记录的版本号执行未完成的迁移；纯函数，不落盘、不记 KV。"""
    try:
        stored = int(stored_version or 0)
    except (TypeError, ValueError):
        stored = 0
    outcome = MigrationOutcome(stored=stored)
    if stored >= LATEST_VERSION:
        return outcome

    for item in MIGRATIONS:
        if item.version <= stored:
            continue
        value = get_path(config, item.path, None)
        if value is None:
            # 键不存在（旧版没有这一项）：交给宿主按 schema 补默认值即可。
            outcome.skipped.append({"path": item.path, "reason": "配置项不存在，交由宿主补默认值"})
            continue
        if not _same_value(value, item.legacy):
            outcome.skipped.append(
                {"path": item.path, "reason": f"当前值 {value!r} 非旧默认值，视为用户自定义，保留"}
            )
            continue
        if not isinstance(config, Mapping) or not set_path(config, item.path, item.current):
            outcome.skipped.append({"path": item.path, "reason": "配置结构不可写，跳过"})
            continue
        outcome.applied.append(
            {
                "path": item.path,
                "from": item.legacy,
                "to": item.current,
                "reason": item.reason,
            }
        )
    return outcome


__all__ = [
    "KV_MIGRATION_VERSION",
    "LATEST_VERSION",
    "MIGRATIONS",
    "ConfigMigration",
    "MigrationOutcome",
    "migrate",
]
