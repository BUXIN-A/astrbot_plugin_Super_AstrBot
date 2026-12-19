"""对话分段的框架适配：把 LLM 回复拆成多条依次发出。

为什么要在这里做：AstrBot 的 ``on_decorating_result`` 是**发送前最后一站**，
此时消息链已定型、还没交给平台。在这里改链，对上层（记忆采集、人格、群聊门控）
完全透明——它们看到的是"一条回复"，群友看到的是"几条短消息"。

与同类插件的差异（不是抄，是取舍）：

- **只处理纯文本链**：含图片/语音/At/表情时整条跳过。富文本切开很容易把
  「@某人 + 图片 + 文字」拆成断头消息，收益远小于风险；
- **首段带引用**：默认给第一段加 Reply，让"分几条说"仍指向同一条原消息，
  避免群友不知道在回谁；
- **发送失败可回填**：中途任一段发送失败，把剩余文本塞回 ``result.chain``，
  由框架补发一条——宁可少切，不可丢字；
- **不递归**：处理过的结果打标记，二次进入直接返回。
"""

from __future__ import annotations

import asyncio
import json
import random
import time
from pathlib import Path
from typing import Any

from ..expression.segmenter import SegmentPlan, SplitConfig, plan_segments
from . import astrbot_compat as compat

_MARK_ATTR = "_sab_split_done"
"""结果对象上的幂等标记：防止装饰钩子被重复调用时二次切分。"""

_PEER_PLUGIN = "astrbot_plugin_splitter"
"""同生态里另一款分段插件。两家都挂在 on_decorating_result，同时开会切两遍。"""

_PEER_MARKERS = ("__splitter_processed", "_splitter_processed")
"""对方处理过结果对象时留下的标记（不同版本命名不一致，两个都认）。"""

_PEER_WARNED = False
"""只提示一次，避免每条消息刷日志。"""

_PEER_CACHE: tuple[float, bool] | None = None
_PEER_CACHE_TTL = 30.0
"""探测结果缓存 30 秒：每条回复都读一次别人的配置文件没必要。"""


def peer_splitter_active() -> bool:
    """另一款分段插件是否正在生效（已加载且配置里确实开着）。

    判断分两步，宁可误判为「它在跑」：
    1. 注册表里有没有这个插件（没装就直接返回 False，零成本）；
    2. 读它的配置看分段开关。装了但读不到配置 / 配置结构不认识 → 当作在跑，
       因为「重复切分」比「不切分」更破坏体验。

    结果缓存 30 秒：这是每条回复都会走的热路径，不该反复读盘。
    """
    global _PEER_CACHE
    now = time.monotonic()
    if _PEER_CACHE is not None and now - _PEER_CACHE[0] < _PEER_CACHE_TTL:
        return _PEER_CACHE[1]
    active = _detect_peer_splitter()
    _PEER_CACHE = (now, active)
    return active


def _detect_peer_splitter() -> bool:
    try:
        from astrbot.core.star.star import star_map
    except Exception:  # 非框架环境（单测 / 纯逻辑调用）
        return False
    if not _peer_plugin_activated(star_map):
        return False
    data = _load_peer_config()
    if data is None:
        return True
    return _peer_config_enabled(data)


def _peer_plugin_activated(star_map: Any) -> bool:
    """按插件名判断对方是否「已加载且启用」。

    ``star_map`` 的键是模块路径（``data.plugins.<plugin>.main``），不是插件名；
    早先直接用 ``_PEER_PLUGIN in star_map`` 永远为 False，共存守卫形同虚设。
    """
    for metadata in star_map.values():
        if getattr(metadata, "name", "") != _PEER_PLUGIN:
            continue
        return bool(getattr(metadata, "activated", True))
    return False


def _load_peer_config() -> dict[str, Any] | None:
    """读取对方插件的配置；读不到返回 None（调用方按「它在跑」处理）。"""
    try:
        from astrbot.core.utils.astrbot_path import get_astrbot_data_path

        config_path = Path(get_astrbot_data_path()) / "config" / f"{_PEER_PLUGIN}_config.json"
        return json.loads(config_path.read_text(encoding="utf-8-sig"))
    except Exception:
        return None


def _peer_config_enabled(data: dict[str, Any]) -> bool:
    """从对方配置里判断分段是否开启。

    它有三套配置形态（简版 / 基础 / 专业），键名各不相同；只要有一个明确的
    ``True`` 就算在跑。**一个布尔都没有**说明配置结构不认识——保守地当作在跑，
    因为「重复切分」比「不切分」更破坏体验。
    """
    flags = [
        data.get("basic_settings", {}).get("enable_group_split"),
        data.get("simple_settings", {}).get("enable_split"),
        data.get("advanced_settings", {}).get("enable_group_split_adv"),
    ]
    known = [flag for flag in flags if isinstance(flag, bool)]
    if not known:
        return True
    return any(known)


def _peer_already_split(result: Any) -> bool:
    return any(bool(getattr(result, marker, False)) for marker in _PEER_MARKERS)


def _symbols() -> tuple[Any, Any, Any]:
    return (
        compat.SYMBOLS.MessageChain,
        compat.SYMBOLS.Plain,
        compat.SYMBOLS.Reply,
    )


def _is_plain_text_chain(chain: list[Any], *, plain: Any, reply: Any) -> tuple[str, Any]:
    """判断链是否「纯文本（允许开头一个引用）」；是则返回合并文本与首段引用。"""
    texts: list[str] = []
    head_reply: Any = None
    for component in chain:
        if plain is not None and isinstance(component, plain):
            texts.append(str(getattr(component, "text", "") or ""))
            continue
        if reply is not None and isinstance(component, reply) and head_reply is None and not texts:
            head_reply = component
            continue
        return "", None
    return "".join(texts), head_reply


def _build_chain(segment: str, *, first: bool, head_reply: Any, message_id: str) -> Any:
    message_chain, plain, reply = _symbols()
    chain = message_chain()
    if first:
        component = head_reply
        if component is None and message_id and reply is not None:
            try:
                component = reply(id=message_id)
            except Exception:  # 构造失败就不带引用，不影响发送
                component = None
        if component is not None:
            chain.chain.append(component)
    chain.chain.append(plain(segment))
    return chain


async def _send(context: Any, event: Any, chain: Any) -> bool:
    """发送一段；优先走 Context（与框架发送同一条通路），失败退回 event.send。"""
    try:
        if context is not None:
            await context.send_message(event.unified_msg_origin, chain)
            return True
    except Exception:  # noqa: BLE001 - 回退到事件发送
        pass
    try:
        await event.send(chain)
        return True
    except Exception:  # noqa: BLE001
        return False


def _long_tail_delay(base: float) -> float:
    """在基础停顿上叠一层长尾分布：偶尔回得快、偶尔假装在忙，其余按原节奏。

    快分支下限随用户「回复过快」反馈逐步放宽：0.2s → 1.5s → 3.0s
    （2026-10-24 两次反馈）；总预算 30 秒由发送循环钳制。
    """
    roll = random.random()
    if roll < 0.10:
        return 3.0
    if roll < 0.15:
        return random.uniform(8.0, 15.0)
    return base


def human_first_delay(
    profile: Any, segment: str, *, read_chars: int = 0
) -> float:
    """公开的首段延迟计算：app 层在发送前统一调用，分段器复用。"""
    return _first_segment_delay(profile, segment, read_chars=read_chars)


def _first_segment_delay(
    profile: Any, segment: str, *, read_chars: int = 0
) -> float:
    """首段前的「读一下 + 打字起步」延迟。

    之前只有多段回复才走首段延迟，单段回复直接瞬发，所以观感仍然「回得太快」。
    这里把单段也纳入同一公式：读对方消息的时间 + 首段打字时间 + 抖动。
    这是体感节奏，不是安全随机数场景。
    """
    return profile.first_delay(segment, read_chars=read_chars)


async def apply_split(
    event: Any,
    *,
    context: Any,
    config: SplitConfig,
    logger: Any | None = None,
) -> bool:
    """尝试把本次回复分段发出；返回是否发生了分段。"""
    global _PEER_WARNED
    if not config.enabled:
        return False

    result = None
    getter = getattr(event, "get_result", None)
    if callable(getter):
        try:
            result = getter()
        except Exception:  # noqa: BLE001
            result = None
    if result is None or not getattr(result, "chain", None):
        return False
    if getattr(result, _MARK_ATTR, False):
        return False
    if getattr(result, "async_stream", None) is not None:
        # 流式输出下结果链是边生成边发的，切分只会把一句话撕成碎片。
        return False
    if _peer_already_split(result):
        # 对方先跑过：它已经切好了，再切就是二次伤害。
        return False
    if config.stand_down_when_peer and peer_splitter_active():
        if not _PEER_WARNED:
            _PEER_WARNED = True
            if logger is not None:
                logger.info(
                    "检测到 astrbot_plugin_splitter 已启用，本插件分段自动让位"
                    "（如需接管，把 splitter.stand_down_when_peer 关掉）"
                )
        return False

    message_chain, plain, reply = _symbols()
    if message_chain is None or plain is None:
        return False

    chain = list(result.chain)
    text, head_reply = _is_plain_text_chain(chain, plain=plain, reply=reply)
    if not text.strip():
        return False

    group_id = str(getattr(getattr(event, "message_obj", None), "group_id", "") or "")
    umo = str(getattr(event, "unified_msg_origin", "") or "")
    if config.group_only and not group_id:
        return False
    if not config.allows(umo=umo, group_id=group_id):
        return False

    plan: SegmentPlan = plan_segments(text, config)
    profile = config.profile()
    read_chars = len(str(getattr(event, "message_str", "") or ""))
    timing_done = bool(getattr(event, "_sab_timing_applied", False))
    if plan.count < 2:
        # 单段回复也必须等待：否则「短回复瞬发、长回复分段」会让 Bot 显得时快时慢。
        # app 层已经统一等待过（timing_done）时不重复睡。
        first_delay = (
            0.0
            if timing_done
            else _first_segment_delay(profile, plan.segments[0], read_chars=read_chars)
        )
        if first_delay > 0:
            await asyncio.sleep(first_delay)
        if logger is not None:
            logger.debug("单段回复：发送前停顿 %.1fs", first_delay)
        return False

    setattr(result, _MARK_ATTR, True)
    # 分段后全部段由本插件自己发出，结果链清空、事件终止，框架不再发送任何内容
    # （旧设计「留最后一段给框架」在实测中框架仍把全文再发一遍，造成成对重复）。
    # 完整文本挂在事件上，供发送后处理（记忆/风格/演化）读取；框架对空链不会触发
    # after_message_sent，因此由 app 层在分段完成后按 _sab_split_completed 标记手动补一次。
    try:
        setattr(event, "_sab_full_reply", text)
        setattr(event, "_sab_segment_count", plan.count)
    except Exception:  # noqa: BLE001 - 事件对象不允许挂属性时忽略
        pass
    message_id = str(getattr(getattr(event, "message_obj", None), "message_id", "") or "")

    total_delay = 0.0
    for index in range(plan.count):
        segment = plan.segments[index]
        if index == 0:
            # 首段前的「打字起步」：读对方消息 + 首段字数 + 抖动；
            # app 层已统一等待时置 0，避免双层延迟。
            base_delay = (
                0.0
                if timing_done
                else _first_segment_delay(profile, segment, read_chars=read_chars)
            )
        else:
            base_delay = plan.delays[index]
        # 长尾节奏 + 总延迟预算：全部段累计停顿不超过 30 秒（二次放慢后上调，
        # 避免慢节奏被预算截断成前面慢后面连发）。
        delay = max(0.0, min(_long_tail_delay(base_delay), 30.0 - total_delay))
        total_delay += delay
        if delay > 0:
            await asyncio.sleep(delay)
        if logger is not None:
            # 每段出站时刻显性化（INFO）：否则从日志无法区分「两段间隔发送」和
            # 「两段同时发出」，排障只能靠推断。
            shown = segment if len(segment) <= 60 else segment[:60] + "…"
            logger.info(
                "分段发送 %s/%s（本段前停顿 %.1fs）：%s",
                index + 1,
                plan.count,
                delay,
                shown,
            )
        outgoing = _build_chain(
            segment,
            first=(index == 0 and config.quote_first),
            head_reply=head_reply,
            message_id=message_id,
        )
        if await _send(context, event, outgoing):
            continue
        # 发送失败：把「本段 + 后续」合并回结果链，交给框架补发，避免丢字。
        remainder = "".join(plan.segments[index:])
        result.chain.clear()
        result.chain.append(plain(remainder))
        if logger is not None:
            logger.debug("分段发送失败，已回填剩余 %s 字", len(remainder))
        return True

    # 全部段已自行发出：清空链并终止事件，确保框架（respond 阶段）不再发任何东西。
    result.chain.clear()
    try:
        event.stop_event()
    except Exception:  # noqa: BLE001 - 不允许 stop 时依靠空链兜底（respond 对空链直接返回）
        pass
    setattr(event, "_sab_split_completed", True)
    if logger is not None:
        logger.debug("对话分段：%s 段，总停顿 %.1fs", plan.count, plan.total_delay)
    return True
