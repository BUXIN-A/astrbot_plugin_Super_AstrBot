"""部署验收：拟人化改造新增的「分段（方案 A）」与「搭话（读空气）」功能测试。

覆盖生产部署中无法离线观察的行为分支：

1. 方案 A 分段的发送失败回填（丢字保护）与 20 秒总延迟预算；
2. 对端分段插件激活时的让位（``stand_down_when_peer``）与接管（关闭让位后全段自发）；
3. ``on_decorating_result → on_after_message_sent`` 的补偿采集（分段后记忆不丢、
   且记忆里是完整回复而不是某一段）；
4. 补一句（follow-up）的触发条件：群聊 + 长回复 + 概率命中；私聊/短回复/零概率跳过；
5. 搭话判定（批次二）边界：短追问集合、被点名压制修复、非问句接话头。

框架消息类使用真实 ``astrbot.core.message`` 符号（uv 环境可导入），保证与生产一致。
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from astrbot.core.message.components import Plain

from super_astrbot.app import SuperAstrBotApp
from super_astrbot.expression import SplitConfig
from super_astrbot.group.opportunity import score_opportunity
from super_astrbot.group.state import ConversationState, meaningful_tokens
from super_astrbot.harness import astrbot_split as split_mod
from super_astrbot.harness.astrbot_split import apply_split
from super_astrbot.harness.protocols import EventView

from .test_app_integration import FakeContext, FakeStar

UMO = "aiocqhttp:GroupMessage:g1"


# --------------------------------------------------------------------------- #
# 桩件
# --------------------------------------------------------------------------- #


class FakeResult:
    def __init__(self, chain: list[object]) -> None:
        self.chain = chain
        self.async_stream = None


class FakeSplitEvent:
    """apply_split 专用事件替身：可选让 send 抛错以验证回填路径。"""

    def __init__(self, text: str, *, fail_send: bool = False) -> None:
        self.result = FakeResult([Plain(text)])
        self.sent: list[list[object]] = []
        self.stopped = False
        self._fail_send = fail_send
        self.unified_msg_origin = UMO
        self.message_obj = SimpleNamespace(group_id="g1", message_id="m1")

    def get_result(self) -> FakeResult:
        return self.result

    def stop_event(self) -> None:
        self.stopped = True

    async def send(self, chain: object) -> None:
        if self._fail_send:
            raise RuntimeError("模拟发送失败")
        self.sent.append(list(getattr(chain, "chain", [])))


def _cfg(**overrides: object) -> SplitConfig:
    base = dict(
        enabled=True,
        max_segments=4,
        min_chars=1,
        max_chars=120,
        min_segment_chars=1,
        split_chars=("。",),
        protect_patterns=(),
        balanced=True,
        delay_base=0.0,
        delay_per_char=0.0,
        delay_jitter=0.0,
        delay_cap=1.0,
        quote_first=True,
        group_only=False,
        stand_down_when_peer=False,
    )
    base.update(overrides)
    return SplitConfig(**base)  # type: ignore[arg-type]


# --------------------------------------------------------------------------- #
# 1. 方案 A：失败回填与延迟预算
# --------------------------------------------------------------------------- #


def test_split_send_failure_backfills_remainder(monkeypatch) -> None:
    """任一段发送失败：剩余文本合并回结果链交给框架补发，不终止事件、不打完成标记。"""
    monkeypatch.setattr(split_mod, "peer_splitter_active", lambda: False)
    monkeypatch.setattr(split_mod, "_long_tail_delay", lambda base: base)
    ev = FakeSplitEvent("第一句。第二句。第三句。", fail_send=True)

    changed = asyncio.run(apply_split(ev, context=None, config=_cfg()))

    assert changed is True
    assert ev.sent == []
    assert ev.stopped is False
    assert not getattr(ev, "_sab_split_completed", False)
    texts = [comp.text for comp in ev.result.chain]
    assert "".join(texts) == "第一句。第二句。第三句。", "回填应包含本段+后续全部文本"


def test_split_total_delay_budget_30s(monkeypatch) -> None:
    """长尾延迟把每段抬到 30s 时，30 秒总预算应钳住累计停顿，且不丢段。"""
    monkeypatch.setattr(split_mod, "peer_splitter_active", lambda: False)
    sleeps: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    monkeypatch.setattr(split_mod.asyncio, "sleep", fake_sleep)
    monkeypatch.setattr(split_mod, "_long_tail_delay", lambda base: 30.0)
    ev = FakeSplitEvent("甲。乙。丙。丁。")

    changed = asyncio.run(apply_split(ev, context=None, config=_cfg()))

    assert changed is True
    assert len(ev.sent) == 4, "预算钳制不得吞段"
    assert sum(sleeps) == pytest.approx(30.0, abs=1e-6)
    assert all(s >= 0.0 for s in sleeps)


# --------------------------------------------------------------------------- #
# 2. 对端分段插件共存
# --------------------------------------------------------------------------- #


def test_split_stands_down_when_peer_active(monkeypatch) -> None:
    """对端激活 + stand_down_when_peer=True：整体让位，结果链原样保留。"""
    monkeypatch.setattr(split_mod, "peer_splitter_active", lambda: True)
    ev = FakeSplitEvent("第一句。第二句。第三句。")

    changed = asyncio.run(apply_split(ev, context=None, config=_cfg(stand_down_when_peer=True)))

    assert changed is False
    assert ev.sent == []
    assert [comp.text for comp in ev.result.chain] == ["第一句。第二句。第三句。"]
    assert ev.stopped is False


def test_split_takes_over_when_standdown_disabled(monkeypatch) -> None:
    """对端激活但让位关闭：按方案 A 全段自发（对端关掉后的接管路径）。"""
    monkeypatch.setattr(split_mod, "peer_splitter_active", lambda: True)
    monkeypatch.setattr(split_mod, "_long_tail_delay", lambda base: base)
    ev = FakeSplitEvent("第一句。第二句。第三句。")

    changed = asyncio.run(apply_split(ev, context=None, config=_cfg()))

    assert changed is True
    assert [pair[-1].text for pair in ev.sent] == ["第一句。", "第二句。", "第三句。"]
    assert ev.result.chain == []
    assert ev.stopped is True
    assert getattr(ev, "_sab_split_completed") is True


# --------------------------------------------------------------------------- #
# 3. 分段后的补偿采集（app 层 wiring）
# --------------------------------------------------------------------------- #


def test_on_decorating_result_compensates_memory_capture(tmp_path, monkeypatch) -> None:
    """分段全段自发后：框架不会再触发 after_message_sent，app 层必须手动补一次，
    且缓冲里进的是完整回复（_sab_full_reply）而不是某一段。"""

    async def _run() -> list[str]:
        app = SuperAstrBotApp(
            star=FakeStar(),
            context=FakeContext(),
            config={
                "splitter": {
                    "enabled": True,
                    "delay_base": 0.0,
                    "delay_per_char": 0.0,
                    "delay_jitter": 0.0,
                },
                "group": {"followup_rate": 0.0},
            },
            data_dir=tmp_path,
        )
        await app.start()
        captured: list[str] = []
        try:
            monkeypatch.setattr(split_mod, "_long_tail_delay", lambda base: base)
            monkeypatch.setattr(
                app, "_queue_buffer", lambda view, text: captured.append(text)
            )
            ev = _GroupFakeEvent("这是一条足够长的测试回复。第二句在这里。第三句也在这里。")
            await app.on_decorating_result(ev)
            assert getattr(ev, "_sab_split_completed", False) is True
            assert ev.stopped is True
            await asyncio.sleep(0.1)
            return captured
        finally:
            await app.shutdown()

    captured = asyncio.run(_run())
    assert captured == [
        "我：这是一条足够长的测试回复。第二句在这里。第三句也在这里。"
    ], "补偿采集应把完整回复写入对话缓冲"


class _GroupFakeEvent:
    """群聊事件替身：满足 to_event_view / apply_split / 采集的全部取值点。"""

    def __init__(self, text: str) -> None:
        import time

        self.created_at = time.time()
        self.unified_msg_origin = UMO
        self._text = text
        self.result = FakeResult([Plain(text)])
        self.sent: list[list[object]] = []
        self.stopped = False
        self.message_obj = SimpleNamespace(group_id="g1", message_id="m1")

    def is_private_chat(self) -> bool:
        return False

    def get_group_id(self) -> str:
        return "g1"

    def get_platform_name(self) -> str:
        return "aiocqhttp"

    def get_session_id(self) -> str:
        return "g1"

    def get_sender_id(self) -> str:
        return "u-1"

    def get_sender_name(self) -> str:
        return "阿澈"

    def get_message_str(self) -> str:
        return self._text

    def is_admin(self) -> bool:
        return False

    def is_stopped(self) -> bool:
        return self.stopped

    def get_result(self) -> FakeResult:
        return self.result

    def stop_event(self) -> None:
        self.stopped = True

    async def send(self, chain: object) -> None:
        self.sent.append(list(getattr(chain, "chain", [])))


# --------------------------------------------------------------------------- #
# 4. 补一句（follow-up）
# --------------------------------------------------------------------------- #


def _followup_app(tmp_path, config: dict) -> SuperAstrBotApp:
    return SuperAstrBotApp(
        star=FakeStar(), context=FakeContext(), config=config, data_dir=tmp_path
    )


def test_followup_fires_for_long_group_reply(tmp_path, monkeypatch) -> None:
    from super_astrbot import app as app_module

    real_sleep = asyncio.sleep

    async def _run() -> list[tuple[str, str]]:
        app = _followup_app(tmp_path, {"group": {"followup_rate": 0.9}})
        await app.start()
        sent: list[tuple[str, str]] = []
        try:
            async def fake_host_send(umo: str, text: str) -> bool:
                sent.append((umo, text))
                return True

            monkeypatch.setattr(app._harness.host, "send_message", fake_host_send)
            monkeypatch.setattr(app_module.asyncio, "sleep", lambda s: real_sleep(0))
            monkeypatch.setattr(app_module.random, "random", lambda: 0.0)  # 必中
            view = EventView(umo=UMO, is_group=True, text="用户在说话")
            app._maybe_followup(view, "这是一条超过三十个字的长回复，用来触发补一句逻辑。" * 2)
            await real_sleep(0.05)
            return sent
        finally:
            await app.shutdown()

    sent = asyncio.run(_run())
    assert len(sent) == 1, "概率命中时应补一句且只补一句"
    umo, line = sent[0]
    assert umo == UMO
    from super_astrbot.app import _FOLLOWUP_LINES

    assert line in _FOLLOWUP_LINES


def test_followup_skips_private_short_and_zero_rate(tmp_path, monkeypatch) -> None:
    from super_astrbot import app as app_module

    real_sleep = asyncio.sleep

    async def _run() -> int:
        app = _followup_app(tmp_path, {"group": {"followup_rate": 0.0}})
        await app.start()
        sent: list[tuple[str, str]] = []
        try:
            async def fake_host_send(umo: str, text: str) -> bool:
                sent.append((umo, text))
                return True

            monkeypatch.setattr(app._harness.host, "send_message", fake_host_send)
            monkeypatch.setattr(app_module.asyncio, "sleep", lambda s: real_sleep(0))
            monkeypatch.setattr(app_module.random, "random", lambda: 0.0)
            long_text = "这是一条超过三十个字的长回复，用来验证跳过条件。" * 2
            app._maybe_followup(EventView(umo="aiocqhttp:FriendMessage:1"), long_text)  # 私聊
            app._maybe_followup(EventView(umo=UMO, is_group=True), "太短")  # 短回复
            app._maybe_followup(EventView(umo=UMO, is_group=True), long_text)  # 零概率
            await real_sleep(0.05)
            return len(sent)
        finally:
            await app.shutdown()

    assert asyncio.run(_run()) == 0, "私聊/短回复/零概率都不应补一句"


def test_members_settings_hot_apply(tmp_path) -> None:
    """功能页保存 members.* 后，群友域服务持有的配置立即更新，无需重载。"""

    async def _run() -> None:
        app = _followup_app(tmp_path, {"members": {"style_max_examples": 5}})
        await app.start()
        try:
            assert app.members_config.style_max_examples == 5
            # 模拟功能页保存：写配置 → 触发热应用路径
            app._config["members"]["style_max_examples"] = 9
            app._config["members"]["style_max_chars"] = 700
            app._config["members"]["style_inject_enabled"] = False
            app._sync_derived_configs()
            # 服务持有的同一配置实例已被原地刷新
            assert app.members_config.style_max_examples == 9
            assert app.members_config.style_max_chars == 700
            assert app.members_config.style_inject_enabled is False
            style_service = app._member_style_service
            assert style_service is not None
            assert style_service.inject_enabled() is False
        finally:
            await app.shutdown()

    asyncio.run(_run())


# --------------------------------------------------------------------------- #
# 5. 搭话判定（批次二）边界
# --------------------------------------------------------------------------- #


def test_interject_short_prompts_pass_threshold() -> None:
    # 只验证 tokens 为空的成员（短追问分支的前置条件）；「然后呢/真的假的/所以呢」
    # 在 jieba 下有实义词元，走正常评分路径，不进本分支（见下一用例）。
    st = ConversationState()
    for text in ("在吗", "？？", "？", "人呢", "怎么说", "哦？", "啊"):
        op = score_opportunity(text, state=st, now=1000.0, activity=0.7)
        assert op.reasons == ("短追问",), text
        assert op.score == pytest.approx(0.35, abs=1e-6), f"{text} 应恰好过新阈值 0.35"


def test_interject_prompt_like_words_with_tokens_take_normal_path() -> None:
    """「然后呢/真的假的/所以呢」在 jieba 下有实义词元，不再走短追问分支，按正常评分。"""
    st = ConversationState()
    for text in ("然后呢", "真的假的", "所以呢"):
        assert meaningful_tokens(text), text
        op = score_opportunity(text, state=st, now=1000.0, activity=0.7)
        assert op.reasons != ("短追问",), text
        assert op.score >= 0.0


def test_interject_short_prompt_activity_sensitive() -> None:
    """短追问分随活跃度走：activity=0.5 时 0.31 分，低于阈值（保持潜水人设）。"""
    st = ConversationState()
    op = score_opportunity("？", state=st, now=1000.0, activity=0.5)
    assert op.score == pytest.approx(0.35 * 0.6 + 0.20 * 0.5, abs=1e-6)
    assert op.score < 0.35


def test_interject_short_prompt_not_in_set_stays_silent() -> None:
    st = ConversationState()
    op = score_opportunity("嗯", state=st, now=1000.0, activity=0.7)
    assert op.score == 0.0
    assert op.reasons == ("无实义内容",)


def test_interject_addressed_not_suppressed_by_dominant() -> None:
    """被点名时许可乘子取加成 1.25，不被「主导者在连发 0.70」压下去。"""
    st = ConversationState()
    now = 1000.0
    for i, text in enumerate(("第一件事", "第二件事", "第三件事")):
        st.observe(
            at=now + i,
            sender_id="u1",
            text=text,
            tokens=meaningful_tokens(text),
            commitment_rounds=3,
        )
    op = score_opportunity(
        "测试者你怎么不说话",
        state=st,
        now=now + 10,
        aliases=["测试者"],
        group_tokens=st.decayed_tokens(now=now + 10),
        activity=0.7,
    )
    assert "在叫我" in op.reasons
    assert op.permission == pytest.approx(1.25)


def test_interject_followup_window_allows_non_question() -> None:
    """我发言后的追问窗口：非问句回应也给 0.22 时机分（真人接话多为非问句）。"""
    st = ConversationState()
    st.my_last_at = 1000.0
    st.my_last_text = "我先说了这个"
    st.last_msg_at = 998.0  # 刚有人说话，避免「冷场 +0.20」混入时机分
    # 「就这么定了」在 jieba 下有实义词元（['这么']）且不含问号
    op = score_opportunity("就这么定了", state=st, now=1005.0, activity=0.7)
    assert "接着我的话头" in op.reasons
    assert op.timing == pytest.approx(0.22, abs=1e-6)


# --------------------------------------------------------------------------- #
# 6. 拟人化二期（1.4.1）：上下文剥离 / engaged 豁免 / 催促词
# --------------------------------------------------------------------------- #


def test_strip_think_parts_send_side_only(tmp_path) -> None:
    """L0 上下文瘦身：think parts 只从本次请求剥离，text 保留、纯推理消息折叠。"""
    app = SuperAstrBotApp(
        star=FakeStar(), context=FakeContext(), config={}, data_dir=tmp_path
    )
    request = SimpleNamespace(
        contexts=[
            {"role": "user", "content": "旧消息（字符串 content 不动）"},
            {
                "role": "assistant",
                "content": [
                    {"type": "think", "think": "很长的英文推理……"},
                    {"type": "text", "text": "回复正文"},
                ],
            },
            {"role": "assistant", "content": [{"type": "think", "think": "只有推理"}]},
            {"role": "user", "content": [{"type": "text", "text": "最新一条"}]},
        ]
    )
    app._strip_think_parts(request)
    contents = [m["content"] for m in request.contexts]
    assert contents[0] == "旧消息（字符串 content 不动）"
    assert contents[1] == [{"type": "text", "text": "回复正文"}]
    assert contents[2] == "[此前推理已折叠]"
    assert contents[3] == [{"type": "text", "text": "最新一条"}]


def test_interject_engaged_not_suppressed_by_dominant() -> None:
    """对话进行中（承诺期内）不被「主导者在连发」乘子压制（与点名豁免对称）。"""
    st = ConversationState()
    for i, text in enumerate(("甲话题", "乙话题", "丙话题")):
        st.observe(
            at=900.0 + i * 5,
            sender_id="u1",
            text=text,
            tokens=meaningful_tokens(text),
            commitment_rounds=3,
        )
    st.on_bot_reply(at=920.0, text="我接了一句", commitment_rounds=3)  # engaged_until = 3+3
    st.observe(
        at=930.0,
        sender_id="u1",
        text="又来一条",
        tokens=meaningful_tokens("又来一条"),
        commitment_rounds=3,
    )  # u1 连发 4 条 → 主导者惩罚生效
    op = score_opportunity(
        "就这么定了",
        state=st,
        now=940.0,
        group_tokens=st.decayed_tokens(now=940.0),
        activity=0.7,
    )
    assert "主导者在连发" in op.reasons
    assert "对话还在继续" in op.reasons
    assert op.permission == pytest.approx(1.20), "engaged 期许可乘子应取加成 1.20"


def test_interject_engaged_directed_elsewhere_still_penalized() -> None:
    """承诺期内 @ 别人的疑问句：情境惩罚照常生效、疑问时机减半（2026-10-31 失误回归）。

    现场复刻：群友 A @群友 B 「这真的是这样吗」，旧实现豁免后 0.42 过线插话；
    修复后应低于默认插话门槛 0.24。
    """
    st = ConversationState()
    for i, text in enumerate(("甲话题", "乙话题", "丙话题")):
        st.observe(
            at=900.0 + i * 5,
            sender_id="u1",
            text=text,
            tokens=meaningful_tokens(text),
            commitment_rounds=3,
        )
    st.on_bot_reply(at=920.0, text="我接了一句", commitment_rounds=3)
    st.observe(
        at=930.0,
        sender_id="u1",
        text="又来一条",
        tokens=meaningful_tokens("又来一条"),
        commitment_rounds=3,
    )
    op = score_opportunity(
        "[At:10004] 这真的是这样吗",
        state=st,
        now=940.0,
        group_tokens=st.decayed_tokens(now=940.0),
        activity=0.7,
        directed_elsewhere=True,
    )
    assert "在跟别人说话" in op.reasons
    assert "对话还在继续" in op.reasons
    assert op.permission == pytest.approx(0.35), "情境组惩罚不应被承诺期豁免"
    assert "含疑问·他问" in op.reasons
    assert op.score < 0.24, "失误场景应回到门槛之下"


def test_interject_engaged_dyad_still_penalized() -> None:
    """承诺期 + 两人正聊：情境惩罚不再被豁免。"""
    st = ConversationState()
    for i, text in enumerate(("甲话题", "乙话题", "丙话题")):
        st.observe(
            at=900.0 + i * 5,
            sender_id="u1",
            text=text,
            tokens=meaningful_tokens(text),
            commitment_rounds=3,
        )
    for i in range(6):
        sender = "u1" if i % 2 == 0 else "u2"
        text = f"来了{i}句"
        st.observe(
            at=930.0 + i * 3,
            sender_id=sender,
            text=text,
            tokens=meaningful_tokens(text),
            commitment_rounds=3,
        )
    # bot 最后发言放在 dyad 观察之后：承诺期与「两人正聊」同时成立
    st.on_bot_reply(at=950.0, text="我接了一句", commitment_rounds=3)
    op = score_opportunity(
        "就这么定了",
        state=st,
        now=960.0,
        group_tokens=st.decayed_tokens(now=960.0),
        activity=0.7,
    )
    assert "两人正聊" in op.reasons
    assert "对话还在继续" in op.reasons
    assert op.permission == pytest.approx(0.45), "两人正聊的惩罚应照常生效"


def test_interject_question_without_directed_keeps_full_timing() -> None:
    """疑问句没有 @ 别人时，时机分维持原值（0.35 疑问 + 0.25 切换）。"""
    st = ConversationState()
    for i, text in enumerate(("甲话题", "乙话题", "丙话题")):
        st.observe(
            at=900.0 + i * 5,
            sender_id="u1",
            text=text,
            tokens=meaningful_tokens(text),
            commitment_rounds=3,
        )
    st.observe(
        at=930.0,
        sender_id="u1",
        text="又来一条",
        tokens=meaningful_tokens("又来一条"),
        commitment_rounds=3,
    )
    op = score_opportunity(
        "这真的是这样吗",
        state=st,
        now=940.0,
        group_tokens=st.decayed_tokens(now=940.0),
        activity=0.7,
    )
    assert "含疑问" in op.reasons
    assert "含疑问·他问" not in op.reasons
    assert op.timing == pytest.approx(0.60)


def test_interject_nag_phrase_within_followup_window() -> None:
    """追问窗口内被催（「回答我」「人呢 装什么死」）按轻点名加权，过线插话。"""
    st = ConversationState()
    st.my_last_at = 1000.0
    st.my_last_text = "我说了句什么"
    st.last_msg_at = 1001.0

    op = score_opportunity("回答我！", state=st, now=1010.0, activity=0.7)
    assert "在催我" in op.reasons
    assert op.timing == pytest.approx(0.22 + 0.25, abs=1e-6)

    # tokens 为空的催促：不再判无实义，直接给到短追问同级的分
    op2 = score_opportunity("人呢，装什么死", state=st, now=1020.0, activity=0.7)
    assert "在催我" in op2.reasons
    assert op2.score >= 0.35


def test_interject_nag_phrase_ignored_outside_window() -> None:
    """追问窗口外的普通用词（「说话」「理我」出现在闲聊里）不得误判为催促。"""
    st = ConversationState()
    st.my_last_at = 1000.0
    st.my_last_text = "我说了句什么"
    st.last_msg_at = 1001.0

    op = score_opportunity("回答我！", state=st, now=1400.0, activity=0.7)  # 窗口外 400s
    assert "在催我" not in op.reasons
    assert "接着我的话头" not in op.reasons

    op2 = score_opportunity("人呢，装什么死", state=st, now=1400.0, activity=0.7)
    assert "在催我" not in op2.reasons
