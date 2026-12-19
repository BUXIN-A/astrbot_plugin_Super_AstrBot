"""机会打分：这条消息值不值得我参与，以及以什么力度参与。

与 ``attention.py`` 的区别：

- ``attention`` 看「这条消息本身像不像在跟我说话」；
- ``opportunity`` 看「此刻这段对话里，我有没有位置」——话题归属、发言权、时机、社交许可。

公式（系数固定，便于回归对比）::

    S = (0.45·R + 0.35·T + 0.20·A) × P − C

其中 P 是**乘子**而不是加分项：没有社交许可时，分数再高也不该开口。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Sequence

from ..support import jaccard, tokenize
from .attention import addresses_bot, has_question
from .state import ConversationState, meaningful_tokens

_LULL_SECONDS = 180.0
"""冷场判定：超过这个时长没人说话，开口成本下降。"""

_TOPIC_SHIFT_WINDOW = 30.0
"""话题切换后的「黄金插话窗口」。"""

_FOLLOW_UP_WINDOW = 300.0
"""我发言后多久之内被追问，算「接着我的话头」。"""

_REPEAT_JACCARD = 0.7
"""与我上次发言的重合度超过此值即视为重复。"""

_FOLLOW_UP_PROMPTS = (
    "?", "？", "??", "？？", "在吗", "人呢", "然后呢", "怎么说",
    "真的假的", "啊", "嗯？", "哦？", "所以呢",
)
"""短追问原文：tokens 为空但语义是「我在等你说话」，不再判无实义。"""

_NAG_PHRASES = (
    "回答我", "给我出来", "装死", "装什么死", "理我", "不理我",
    "哑巴了", "怎么不说话", "人呢", "说话",
)
"""催促词：我发言后短时间内被催（「回答我」「人呢」）视作轻点名。
只在我自己刚说过话的追问窗口内生效，避免把群友闲聊里的普通用词误判。"""


@dataclass(frozen=True)
class OpportunityWeights:
    """四维权重与全部乘子/成本常量（集中在此，便于测试与后续调参）。"""

    w_relevance: float = 0.45
    w_timing: float = 0.35
    w_activity: float = 0.20

    p_addressed: float = 1.25
    p_engaged: float = 1.20
    p_lull: float = 1.15
    p_dominant: float = 0.70
    p_dyad: float = 0.45
    p_directed_elsewhere: float = 0.35
    p_ignored: float = 0.50

    c_repeat: float = 0.25
    c_burst: float = 0.15
    c_interrupt: float = 0.10
    cost_cap: float = 0.40


DEFAULT_WEIGHTS = OpportunityWeights()


@dataclass(frozen=True)
class Opportunity:
    """一次机会打分的结果（分数 + 分维 + 可解释原因）。"""

    score: float
    relevance: float = 0.0
    timing: float = 0.0
    activity: float = 0.0
    permission: float = 1.0
    cost: float = 0.0
    reasons: tuple[str, ...] = ()

    def describe(self) -> str:
        base = f"{self.score:.2f}"
        if not self.reasons:
            return base
        return f"{base}（{'、'.join(self.reasons)}）"


def weighted_overlap(tokens: Sequence[str], weights: Mapping[str, float] | None) -> float:
    """消息词元在话题词袋里的加权覆盖率（0~1）。

    分母取「词袋总权重」，因此一条消息把当前话题的高权重词全说了一遍就是 1.0；
    只是擦到一两个边缘词则接近 0。
    """
    if not tokens or not weights:
        return 0.0
    hit = sum(float(weights.get(token, 0.0)) for token in tokens)
    denom = max(sum(float(w) for w in weights.values()), 1e-6)
    return min(1.0, hit / denom)


def _timing(
    text: str,
    state: ConversationState,
    now: float,
    *,
    has_tokens: bool,
    directed_elsewhere: bool = False,
) -> tuple[float, list[str]]:
    """时机分：问句、话题切换、冷场、被追问。"""
    if not has_tokens:
        return 0.0, ["无实义内容"]
    value = 0.0
    reasons: list[str] = []
    if has_question(text):
        if directed_elsewhere:
            # 疑问句 @ 了别人：问题问的不是我，疑问时机减半
            # （2026-10-31 群内失误：问别人的问题照吃满分时机分）。
            value += 0.35 * 0.5
            reasons.append("含疑问·他问")
        else:
            value += 0.35
            reasons.append("含疑问")
    if state.topic_shift_at and 0.0 <= now - state.topic_shift_at <= _TOPIC_SHIFT_WINDOW:
        value += 0.25
        reasons.append("话题刚切换")
    if state.lull_seconds(now=now) > _LULL_SECONDS:
        value += 0.20
        reasons.append("冷场")
    if state.my_last_at and 0.0 <= now - state.my_last_at <= _FOLLOW_UP_WINDOW:
        value += 0.30 if has_question(text) else 0.22
        reasons.append("接着我的话头")
    if (
        state.my_last_at
        and 0.0 <= now - state.my_last_at <= _FOLLOW_UP_WINDOW
        and any(phrase in text for phrase in _NAG_PHRASES)
    ):
        value += 0.25
        reasons.append("在催我")
    return min(1.0, value), reasons


def _permission(
    text: str,
    state: ConversationState,
    now: float,
    *,
    aliases: Sequence[str],
    directed_elsewhere: bool,
    weights: OpportunityWeights,
) -> tuple[float, list[str]]:
    """许可乘子：加成取最大；惩罚分「参与者组 / 情境组」，仅参与者组可被豁免。"""
    boost = 1.0
    reasons: list[str] = []
    addressed = bool(aliases and addresses_bot(text, aliases))
    if addressed:
        boost = max(boost, weights.p_addressed)
        reasons.append("在叫我")
    if state.engaged_until_turn > state.turn:
        boost = max(boost, weights.p_engaged)
        reasons.append("对话还在继续")
    if state.lull_seconds(now=now) > _LULL_SECONDS:
        boost = max(boost, weights.p_lull)

    # 惩罚分两组：
    # - 参与者组（主导者连发 / 上次没人接）：描述「我在不在场」——被点名或
    #   承诺期内豁免，不该把对话参与者压成旁观者（1.2.6 接话修复的本意）；
    # - 情境组（两人正聊 / 在跟别人说话）：描述「其他人在聊什么」——与我是否
    #   在承诺期无关，始终生效。否则承诺期会掩护 @ 别人的消息过线
    #   （2026-10-31 群内失误：回答了问别人的问题，本应 0.12 被豁免抬成 0.42）。
    participant_penalty = 1.0
    dominant, count = state.dominant_speaker()
    if count >= 3 and dominant and dominant != state.my_sender_id:
        participant_penalty = min(participant_penalty, weights.p_dominant)
        reasons.append("主导者在连发")
    if state.ignored_streak >= 1:
        participant_penalty = min(participant_penalty, weights.p_ignored)
        reasons.append("上次没人接")
    context_penalty = 1.0
    if state.is_dyad():
        context_penalty = min(context_penalty, weights.p_dyad)
        reasons.append("两人正聊")
    if directed_elsewhere:
        context_penalty = min(context_penalty, weights.p_directed_elsewhere)
        reasons.append("在跟别人说话")

    engaged = state.engaged_until_turn > state.turn
    if addressed:
        # 直接称呼是最强的参与信号：保持全豁免（与 1.2.6 行为一致）。
        permission = boost
    elif engaged:
        # 承诺期豁免收窄：只豁免参与者组，情境组照常生效。
        permission = min(boost, context_penalty) if context_penalty < 1.0 else boost
    else:
        penalty = min(participant_penalty, context_penalty)
        permission = min(boost, penalty) if penalty < 1.0 else boost
    return permission, reasons


def _cost(
    text: str,
    state: ConversationState,
    *,
    prev_len: int,
    prev_gap: float,
    burst: bool,
    weights: OpportunityWeights,
) -> tuple[float, list[str]]:
    """成本：重复、刷屏、打断长文。"""
    value = 0.0
    reasons: list[str] = []
    tokens = meaningful_tokens(text)
    if state.my_last_text and tokens:
        if jaccard(tokens, tokenize(state.my_last_text)) > _REPEAT_JACCARD:
            value += weights.c_repeat
            reasons.append("重复我刚才说的")
    if burst:
        value += weights.c_burst
        reasons.append("连续刷屏")
    if prev_len > 200 and 0.0 <= prev_gap < 5.0:
        value += weights.c_interrupt
        reasons.append("打断长文")
    return min(weights.cost_cap, value), reasons


def score_opportunity(
    text: str,
    *,
    state: ConversationState,
    now: float,
    aliases: Sequence[str] = (),
    directed_elsewhere: bool = False,
    group_tokens: Mapping[str, float] | None = None,
    memory_hit: float = 0.0,
    activity: float = 0.7,
    prev_len: int = 0,
    prev_gap: float = 0.0,
    burst: bool = False,
    weights: OpportunityWeights | None = None,
) -> Opportunity:
    """计算一条群消息的参与机会，返回 ``[0, 1]`` 的分数与分维。"""
    w = weights or DEFAULT_WEIGHTS
    stripped = (text or "").strip()
    tokens = meaningful_tokens(stripped)
    if not tokens and stripped in _FOLLOW_UP_PROMPTS:
        # 短追问（「？」「在吗」）是最强的「我在等你说话」信号，不再判无实义。
        return Opportunity(
            score=min(1.0, 0.35 * 0.6 + 0.20 * float(activity)),
            timing=0.6,
            activity=float(activity),
            reasons=("短追问",),
        )
    if not tokens and any(phrase in stripped for phrase in _NAG_PHRASES):
        # tokens 为空的催促（「人呢 装什么死」）：与短追问同级，把人晾着比抢话更伤对话。
        # 仅在追问窗口内的判断由 _timing 负责，这里同样要求 my_last_at 在窗口内，
        # 避免群友闲聊里的「说话」「理我」被误判。
        in_window = state.my_last_at and 0.0 <= now - state.my_last_at <= _FOLLOW_UP_WINDOW
        if in_window:
            return Opportunity(
                score=min(1.0, 0.35 * 0.6 + 0.20 * float(activity)),
                timing=0.6,
                activity=float(activity),
                reasons=("在催我",),
            )
    if not tokens:
        return Opportunity(score=0.0, activity=float(activity), reasons=("无实义内容",))

    relevance = max(weighted_overlap(tokens, group_tokens), max(0.0, float(memory_hit)))
    timing, timing_reasons = _timing(
        stripped, state, now, has_tokens=True, directed_elsewhere=directed_elsewhere
    )
    permission, permission_reasons = _permission(
        stripped,
        state,
        now,
        aliases=aliases,
        directed_elsewhere=directed_elsewhere,
        weights=w,
    )
    cost, cost_reasons = _cost(
        stripped,
        state,
        prev_len=prev_len,
        prev_gap=prev_gap,
        burst=burst,
        weights=w,
    )

    raw = (w.w_relevance * relevance + w.w_timing * timing + w.w_activity * float(activity))
    score = max(0.0, min(1.0, raw * permission - cost))

    reasons = list(permission_reasons)
    if relevance > 0:
        reasons.append(f"话题相关 {relevance:.2f}")
    reasons.extend(timing_reasons)
    reasons.extend(cost_reasons)
    return Opportunity(
        score=score,
        relevance=relevance,
        timing=timing,
        activity=float(activity),
        permission=permission,
        cost=cost,
        reasons=tuple(reasons),
    )
