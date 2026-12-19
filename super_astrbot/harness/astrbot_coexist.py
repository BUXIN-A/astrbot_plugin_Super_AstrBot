"""共驻插件探测：列出同样挂 LLM 请求钩子的其它插件（只读诊断）。

为什么需要：同环境里 livingmemory / memory_beyond / self_learning / dynamicpersona
等插件都可能同时往同一次请求里注入上下文。多套记忆各自注入会放大提示词体积，也
让「谁记了什么、谁改了什么」变得不可解释；system_prompt 一类的写入还会互相覆盖。

这里只做**只读探测**：从框架的 handler registry 里查出同样注册了 OnLLMRequestEvent
的插件名，摆到状态页上，让用户自己决定关掉哪一套。不改任何行为，也不做自动裁决。

框架内部符号缺失时返回空列表——探测失败绝不影响插件本身。
"""

from __future__ import annotations

from typing import Any


def llm_request_plugins(exclude: str = "") -> list[dict[str, Any]]:
    """列出注册了 on_llm_request 的插件（不含内置插件与 exclude）。

    Returns:
        形如 [{"name": 插件名, "handlers": [方法名, ...]}]，按插件名排序。
    """
    try:
        from astrbot.core.star.star import star_map
        from astrbot.core.star.star_handler import EventType, star_handlers_registry
    except Exception:
        return []

    try:
        handlers = star_handlers_registry.get_handlers_by_event_type(EventType.OnLLMRequestEvent)
    except Exception:
        return []

    grouped: dict[str, dict[str, Any]] = {}
    for handler in handlers or []:
        module_path = str(getattr(handler, "handler_module_path", "") or "")
        if not module_path or module_path.startswith("astrbot.builtin_stars"):
            continue
        metadata = star_map.get(module_path)
        name = str(getattr(metadata, "name", "") or "")
        if not name or name == exclude:
            continue
        item = grouped.setdefault(name, {"name": name, "handlers": []})
        handler_name = str(getattr(handler, "handler_name", "") or "")
        if handler_name and handler_name not in item["handlers"]:
            item["handlers"].append(handler_name)
    return [grouped[key] for key in sorted(grouped)]


def describe(plugins: list[dict[str, Any]]) -> str:
    """把探测结果压成一行可读文本（用于状态命令）。"""
    if not plugins:
        return ""
    return "、".join(str(item.get("name") or "") for item in plugins if item.get("name"))


__all__ = ["describe", "llm_request_plugins"]
