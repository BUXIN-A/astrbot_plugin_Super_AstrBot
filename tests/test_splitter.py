"""分段（splitter）纯函数与发送侧行为测试。

纯函数部分不依赖 AstrBot；发送侧用假符号替换 ``compat.SYMBOLS``，只验证
「切分 → 全部段自行发出 → 结果链清空并终止事件（框架零发送）」的契约。
"""

from __future__ import annotations

import asyncio
import random
from dataclasses import replace
from types import SimpleNamespace

import pytest

from super_astrbot.expression import SplitConfig, plan_segments, split_text
from super_astrbot.expression.segmenter import DEFAULT_PROTECT_PATTERNS
from super_astrbot.harness import astrbot_split as split_mod
from super_astrbot.harness.astrbot_compat import SYMBOLS

UMO = "aiocqhttp:GroupMessage:g1"


def _config(**overrides: object) -> SplitConfig:
    base = dict(
        enabled=True,
        max_segments=3,
        min_chars=1,
        max_chars=120,
        min_segment_chars=1,
        split_chars=("。",),
        protect_patterns=(),
        balanced=True,
    )
    base.update(overrides)
    return SplitConfig(**base)  # type: ignore[arg-type]


# --------------------------------------------------------------------------- #
# 纯函数切分
# --------------------------------------------------------------------------- #


def test_short_text_stays_single() -> None:
    assert split_text("你好。", _config(min_chars=12)) == ["你好。"]


def test_splits_at_sentence_end() -> None:
    assert split_text("今天下雨。明天放晴。", _config()) == ["今天下雨。", "明天放晴。"]


def test_keeps_comma_unsplit() -> None:
    assert split_text("今天下雨，明天放晴。", _config()) == ["今天下雨，明天放晴。"]


def test_protects_inline_code() -> None:
    text = "`a。b` 之后。"
    assert split_text(text, _config(protect_patterns=DEFAULT_PROTECT_PATTERNS)) == [text]


def test_protects_quoted_text() -> None:
    text = "「甲。乙」之后。"
    assert split_text(text, _config(protect_patterns=DEFAULT_PROTECT_PATTERNS)) == [text]


def test_merges_short_fragments() -> None:
    pieces = split_text("嗯。好。今天天气真不错。", _config(min_segment_chars=4))
    assert pieces == ["嗯。好。", "今天天气真不错。"]


def test_balanced_rebalance_respects_cap() -> None:
    text = "甲甲甲甲。乙乙乙乙。丙丙丙丙。丁丁丁丁。"
    pieces = split_text(text, _config(max_segments=2))
    assert len(pieces) == 2
    assert "".join(pieces) == text


def test_unbalanced_merges_tail() -> None:
    text = "甲甲甲甲。乙乙乙乙。丙丙丙丙。丁丁丁丁。"
    pieces = split_text(text, _config(max_segments=2, balanced=False))
    assert pieces == ["甲甲甲甲。", "乙乙乙乙。丙丙丙丙。丁丁丁丁。"]


def test_hard_wrap_without_punctuation() -> None:
    assert split_text("abcdefghij", _config(max_chars=4)) == ["abcd", "efgh", "ij"]


def test_hard_wrap_prefers_comma() -> None:
    assert split_text("abc，defgh", _config(max_chars=5)) == ["abc，", "defgh"]


def test_newline_can_be_split_char() -> None:
    pieces = split_text("第一行\n第二行", _config(split_chars=("\n",), max_segments=5))
    assert pieces == ["第一行", "第二行"]


# --------------------------------------------------------------------------- #
# 配置解析
# --------------------------------------------------------------------------- #


def test_config_defaults() -> None:
    config = SplitConfig.from_mapping({})
    assert config.enabled is False
    assert config.max_segments == 3
    assert config.min_chars == 12
    assert config.max_chars == 120
    assert config.min_segment_chars == 6
    assert config.split_chars[0] == "。"
    assert config.protect_patterns
    assert config.balanced is True
    assert config.delay_profile == "natural"
    assert config.quote_first is True
    assert config.stand_down_when_peer is True


def test_config_parses_escaped_split_chars() -> None:
    config = SplitConfig.from_mapping({"splitter": {"split_chars": "\\n,。"}})
    assert config.split_chars == ("\n", "。")


def test_config_clamps_numeric_ranges() -> None:
    config = SplitConfig.from_mapping(
        {"splitter": {"max_segments": 99, "min_chars": 0, "max_chars": 1}}
    )
    assert config.max_segments == 10
    assert config.min_chars == 1
    assert config.max_chars == 20


def test_config_scope_lists_blacklist_first() -> None:
    blocked = SplitConfig.from_mapping(
        {"splitter": {"whitelist": ["g1"], "blacklist": ["g1"]}}
    )
    assert blocked.allows(umo=UMO, group_id="g1") is False

    only_g1 = SplitConfig.from_mapping({"splitter": {"whitelist": ["g1"]}})
    assert only_g1.allows(umo=UMO, group_id="g1") is True
    assert only_g1.allows(umo="aiocqhttp:GroupMessage:g2", group_id="g2") is False


def test_delay_profile_override_and_fallback() -> None:
    profile = SplitConfig(delay_profile="fast", delay_base=1.5, delay_cap=5.0).profile()
    assert profile.base == 1.5
    assert profile.cap == 5.0
    assert profile.per_char == 0.006

    fallback = SplitConfig(delay_profile="unknown").profile()
    assert fallback.base == SplitConfig().profile().base


def test_typing_mode_uses_character_speed() -> None:
    profile = SplitConfig(
        delay_mode="typing",
        typing_cps=4.0,
        read_cps=8.0,
        delay_jitter=0.0,
        delay_cap=20.0,
    ).profile()
    # 读 8 字 = 1 秒，打 8 字 = 2 秒
    assert profile.first_delay("12345678", read_chars=8) == pytest.approx(3.0)
    # 段间 = 基础间隔 2 秒 + 打字 2 秒
    assert profile.delay_for("12345678") == pytest.approx(4.0)

    both = SplitConfig(
        delay_mode="both",
        delay_base=1.0,
        typing_cps=4.0,
        read_cps=8.0,
        delay_jitter=0.0,
        delay_cap=20.0,
    ).profile()
    assert both.first_delay("12345678", read_chars=8) == pytest.approx(4.0)


# --------------------------------------------------------------------------- #
# 停顿计划
# --------------------------------------------------------------------------- #


def test_plan_delays_start_at_zero() -> None:
    plan = plan_segments(
        "第一句。第二句。第三句。",
        _config(delay_base=0.2, delay_per_char=0.0, delay_jitter=0.0, delay_cap=0.5),
        rng=random.Random(7),
    )
    assert plan.count == 3
    assert plan.delays[0] == 0.0
    assert all(delay > 0 for delay in plan.delays[1:])


# --------------------------------------------------------------------------- #
# 发送侧
# --------------------------------------------------------------------------- #


class FakePlain:
    def __init__(self, text: str) -> None:
        self.text = text


class FakeReply:
    def __init__(self, id: str = "") -> None:
        self.id = id


class FakeChain:
    def __init__(self) -> None:
        self.chain: list[object] = []


class FakeEvent:
    def __init__(self, chain: list[object]) -> None:
        self.result = SimpleNamespace(chain=chain, async_stream=None)
        self.sent: list[list[object]] = []
        self.stopped = False
        self.unified_msg_origin = UMO
        self.message_obj = SimpleNamespace(group_id="g1", message_id="m1")

    def get_result(self) -> object:
        return self.result

    def stop_event(self) -> None:
        self.stopped = True

    async def send(self, chain: FakeChain) -> None:
        self.sent.append(list(chain.chain))


def _install_fakes(monkeypatch) -> None:
    monkeypatch.setattr(
        split_mod.compat,
        "SYMBOLS",
        replace(
            SYMBOLS, MessageChain=FakeChain, Plain=FakePlain, Reply=FakeReply
        ),
    )
    monkeypatch.setattr(split_mod, "peer_splitter_active", lambda: False)
    monkeypatch.setattr(split_mod, "_PEER_WARNED", False)
    # 长尾节奏会引入随机停顿（最长 15 秒），测试里压平为基础延迟。
    monkeypatch.setattr(split_mod, "_long_tail_delay", lambda base: base)


def test_long_tail_delay_distribution(monkeypatch) -> None:
    monkeypatch.setattr(split_mod.random, "random", lambda: 0.05)
    assert split_mod._long_tail_delay(4.0) == 3.0  # 10%：回得快（不瞬发，下限 3 秒）
    monkeypatch.setattr(split_mod.random, "random", lambda: 0.12)
    monkeypatch.setattr(split_mod.random, "uniform", lambda a, b: (a + b) / 2)
    assert split_mod._long_tail_delay(4.0) == 11.5  # 5%：假装在忙（8~15 中点）
    monkeypatch.setattr(split_mod.random, "random", lambda: 0.9)
    assert split_mod._long_tail_delay(4.0) == 4.0  # 其余：保持基础节奏


def test_split_total_delay_budget_30s(monkeypatch) -> None:
    """长尾延迟把每段抬到 30s 时，30 秒总预算应钳住累计停顿，且不丢段。"""
    _install_fakes(monkeypatch)
    sleeps: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    monkeypatch.setattr(split_mod.asyncio, "sleep", fake_sleep)
    monkeypatch.setattr(split_mod, "_long_tail_delay", lambda base: 30.0)
    ev = FakeEvent([FakePlain("甲。乙。丙。丁。")])

    changed = asyncio.run(
        split_mod.apply_split(ev, context=None, config=_config(max_segments=4))
    )

    assert changed is True
    assert len(ev.sent) == 4, "预算钳制不得吞段"
    assert sum(sleeps) == pytest.approx(30.0, abs=1e-6)
    assert all(s >= 0.0 for s in sleeps)


def test_split_initial_typing_delay_before_first_segment(monkeypatch) -> None:
    """首段前的「打字起步」延迟：按 base 八折推导，显式零延迟配置下为 0。"""
    _install_fakes(monkeypatch)  # 内含 _long_tail_delay→identity，与下方显式补丁一致
    sleeps: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    monkeypatch.setattr(split_mod.asyncio, "sleep", fake_sleep)
    ev = FakeEvent([FakePlain("甲甲甲。乙乙乙。")])

    asyncio.run(
        split_mod.apply_split(
            ev,
            context=None,
            config=_config(delay_base=4.0, delay_per_char=0.0, delay_jitter=0.0, delay_cap=10.0),
        )
    )

    assert len(ev.sent) == 2
    assert sleeps[0] == pytest.approx(4.0 * 0.8, abs=1e-6), "首段前应有 base 八折的起步延迟"
    assert sleeps[1] == pytest.approx(4.0, abs=1e-6), "后续段延迟来自 plan.delays（base=4）"


def test_single_segment_gets_first_delay(monkeypatch) -> None:
    """单段回复也要等「读一下 + 打字起步」，不能瞬发。"""
    _install_fakes(monkeypatch)
    sleeps: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    monkeypatch.setattr(split_mod.asyncio, "sleep", fake_sleep)
    ev = FakeEvent([FakePlain("短回复。")])

    changed = asyncio.run(
        split_mod.apply_split(
            ev,
            context=None,
            config=_config(delay_base=4.0, delay_per_char=0.0, delay_jitter=0.0, delay_cap=10.0),
        )
    )

    assert changed is False
    assert sleeps and sleeps[0] == pytest.approx(4.0 * 0.8, abs=1e-6)


def test_apply_split_sends_all_segments_and_stops_event(monkeypatch) -> None:
    _install_fakes(monkeypatch)
    event = FakeEvent([FakePlain("第一句。第二句。第三句。")])

    changed = asyncio.run(
        split_mod.apply_split(
            event,
            context=None,
            config=_config(max_segments=3, delay_base=0.0, delay_per_char=0.0, delay_jitter=0.0),
        )
    )

    assert changed is True
    # 方案 A：全部段由分段器自己发出（首段带引用），框架侧不再发送任何内容。
    assert [pair[-1].text for pair in event.sent] == ["第一句。", "第二句。", "第三句。"]
    assert isinstance(event.sent[0][0], FakeReply)
    assert all(len(pair) == 1 for pair in event.sent[1:])
    assert event.result.chain == []
    assert event.stopped is True
    assert getattr(event, "_sab_split_completed") is True
    assert getattr(event.result, "_sab_split_done") is True
    assert getattr(event, "_sab_full_reply") == "第一句。第二句。第三句。"


def test_apply_split_is_idempotent(monkeypatch) -> None:
    _install_fakes(monkeypatch)
    event = FakeEvent([FakePlain("第一句。第二句。")])
    event.result._sab_split_done = True

    assert asyncio.run(split_mod.apply_split(event, context=None, config=_config())) is False
    assert event.sent == []


def test_apply_split_skips_non_text_chain(monkeypatch) -> None:
    _install_fakes(monkeypatch)
    event = FakeEvent([object()])

    assert asyncio.run(split_mod.apply_split(event, context=None, config=_config())) is False
    assert event.sent == []
