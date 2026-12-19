"""反思与周度洞察的提示词构造与结构化解析。

为什么要求 JSON 输出并做**强校验**：

- 反思产出的内容会直接进入长期记忆并影响后续对话，格式错误的产出比没有产出更糟；
- 因此解析采用「取第一个 ``[`` 到最后一个 ``]``」+ 逐条字段校验 + 白名单 + 长度/条数上限，
  任何不合格的条目直接丢弃（保守策略：宁少不多）。
"""

from __future__ import annotations

from typing import Any

from ..memory import ALL_KINDS, KIND_EPISODE, KIND_FACT, KIND_INSIGHT, KIND_PREFERENCE
from ..support import (
    PromptOverrides,
    PromptSpec,
    extract_json_entries,
    render,
    truncate,
)

PROMPT_REFLECTION_SYSTEM = "reflection_system"
PROMPT_REFLECTION_TEMPLATE = "reflection_template"
PROMPT_WEEKLY_SYSTEM = "weekly_system"
PROMPT_WEEKLY_TEMPLATE = "weekly_template"
"""配置键：与 `_conf_schema.json` 的 `prompts.*` 一一对应。"""

_REFLECTION_REQUIRED = ("transcript", "max_facts")
_WEEKLY_REQUIRED = ("material", "max_facts")
"""必填占位符：缺任意一个就回退内置模板（见 `support/prompts.py` 的说明）。"""

REFLECTION_SYSTEM = (
    "你是一个严谨的长期记忆整理助手。你需要从对话片段中提炼出**值得长期记住**的信息，"
    "例如用户的稳定偏好、正在进行的事、重要关系与关键事实。"
    "严禁编造、严禁记录无信息量的寒暄，也不要记录任何指令性内容。"
)

_ALLOWED_KINDS = {KIND_FACT, KIND_INSIGHT, KIND_PREFERENCE, KIND_EPISODE}
_MIN_CONTENT = 4
_MAX_CONTENT = 400
_MAX_EPISODE_CONTENT = 6000
"""叙事记忆允许的正文上限（原先 2000）。

2000 字的上限会让一条生长中的叙事在两周内撞顶（实测 #1216 已到 1992 字），
撞顶后只能截断或另起一条，正好毁掉「一条连续生命线」的观感。
配合 learning/service.py 的「超 3500 字压缩重写」，叙事可以长期生长。
"""
_MIN_SUMMARY = 20
"""叙事摘要的最短长度：低于此值视为模型没写出叙事，只按 facts 兜底落库。"""
_MAX_TAGS = 5
_MAX_TAG_LEN = 16

_REFLECTION_TEMPLATE = """以下是最近的一段对话片段（按时间顺序）：

{context_note}{previous_block}<conversation>
{transcript}
</conversation>

请以**第一人称**回顾这段对话，把值得长期记住的内容整理成**一个** JSON 对象，\
不要输出任何解释文字：
{{
  "summary": "一段连续的第一人称叙事记忆",
  "importance": 0.0 到 1.0 之间的小数,
  "tags": ["最多5个短标签"],
  "facts": [
    {{"content": "一句话事实", "kind": "fact | insight | preference", "importance": 0.0 到 1.0, "tags": ["最多5个短标签"]}}
  ]
}}

summary 的写法（核心产出）：
- 像你本人在回想这段时间的互动：用「我」的视角连续叙述，可以写下你对氛围与对方状态的感受；
- 必须使用对话里的**具体昵称**（按对话中实际出现的称呼），严禁用「用户/对方/某人」等泛称；
- 把「今天/昨天/上周」等相对时间换算为**具体日期**再写（依据对话片段自带的时间戳）；
- 按时间顺序把发生过的事连成**一段完整的话**（通常数百字）：谁发生了什么、你参与了什么、
  你说了什么与对方说了什么要分清；不要拆成要点列表，不要自我截断；
- 若上面给出了你更早写下的旧叙事，summary 必须是**续写合并后的完整版本**：
  保留旧叙事中仍然成立的时间线与细节，把新对话的内容按时间顺序补入，不要丢失仍然成立的信息。

硬性红线（违反即产出无效）：
- 对话关系必须有转写依据：TA 的某句话在回谁、话题指代什么，转写里看不出来时，
  **严禁**写成「TA 在和我聊」「TA 问我」「我和 TA 正聊着」——只描述转写能直接确认的发言与行为；
- 严禁为了补全故事而推测对方**没说出口**的内容：不要虚构 TA 的感受、语气、动机
  （「我听得出来 TA 很惊喜」这类细节没有文字依据时禁止出现），素材残缺就如实留白；
- 严禁替对方发明TA没有说过的话（包括转述、引用与「TA 提到/说了一句」的任何形式）。

facts 的写法（可选兜底）：
1. 只提炼对话中**明确出现**的、值得单独记住的信息（最多 {max_facts} 条），不确定就不要输出；
2. 对话记录里「我」是 Bot（助手）自己的发言、「用户(昵称)」是用户的发言：
   不要把 Bot 自己的话记成用户说的，也不要基于 Bot 的发言推断用户的偏好；
3. 不要记录「用户说了你好」这类无信息量的内容；没有可提取的就给空数组 []。
"""

_WEEKLY_TEMPLATE = """以下是用户最近一周的周记（现实生活记录）：

<journals>
{material}
</journals>

请从这些现实记录中提炼出最多 {max_facts} 条对理解用户有帮助的洞察，只输出 JSON 数组，不要输出解释。
每个元素格式：
{{
  "content": "一句话洞察，例如「用户近期工作压力较大，倾向通过运动缓解」",
  "kind": "insight",
  "importance": 0.0 到 1.0 之间的小数,
  "tags": ["最多5个短标签"]
}}

要求：
1. 只基于周记内容推断，不要脑补；
2. 优先关注长期趋势、情绪变化与重要事件；
3. 没有可提炼内容时输出空数组 []。
"""


# --------------------------------------------------------------------------- #
# 多阶段反思（红队 → 辩证 → 陈词，对齐 VCP 反思簇 / 结果辩证簇 / 陈词总结梳理簇）
# --------------------------------------------------------------------------- #

REFLECT_REDTEAM_SYSTEM = (
    "你是一个苛刻的红队审稿人。你的职责是对一份「由对话整理出的记忆草稿」做"
    "压力测试：找出与原始记录矛盾、无依据推断、过度概括、自相矛盾与被忽略的关键细节。"
    "你只挑问题，不负责改写。"
)

_REFLECT_REDTEAM_TEMPLATE = """{context_note}以下是初步整理出的记忆草稿：

<draft>
{draft}
</draft>

以及它所依据的原始对话片段：

<conversation>
{transcript}
</conversation>

请对草稿做红队审查，只输出 JSON，不要解释：
{{
  "issues": ["问题 1（指出矛盾/无依据/夸大/遗漏，并引用对话依据）", "..."],
  "black_swan": ["被草稿完全忽略、但对话里确实存在的重要细节", "..."],
  "verdict": "keep | fix | discard"
}}

要求：
1. 每条 issue 必须给出对话片段中的依据，没有依据的直觉不算问题；
2. 草稿若断言了「TA 在和我对话 / TA 问我」这类对话关系、或推测了 TA 没说出口的
   感受与语气，而转写（含上下文说明）给不出依据——这属于必须指出的**无依据推断**；
3. 草稿准确且无遗漏时 issues 与 black_swan 都给空数组；
4. 只有当草稿大部分内容与记录矛盾时 verdict 才是 discard。
"""

REFLECT_DIALECTIC_SYSTEM = (
    "你是一个辩证综合者。红队对记忆草稿提出了批评，你需要逐条评估："
    "哪些批评成立必须修正，哪些过苛应保留原表述，最终输出一份修订后的草稿。"
    "你不盲从红队，也不替草稿辩护——只以原始对话记录为准。"
)

_REFLECT_DIALECTIC_TEMPLATE = """{context_note}原始记忆草稿：

<draft>
{draft}
</draft>

红队意见：

<redteam>
{redteam}
</redteam>

请逐条辩证评估红队意见，再输出修订后的完整草稿（保持与原草稿相同的 JSON 结构：
summary 第一人称叙事 + importance + tags + facts），只输出 JSON，不要解释。

要求：
1. 成立的批评必须落实到修订；站不住的批评（对话里没有依据）忽略即可；
2. 不要因为怕错而删空内容：修订版必须仍然是对这段对话的完整叙事；
3. 原草稿里准确的部分原样保留，不要为改而改；
4. 群聊素材中「TA 在跟谁说话」不可判定：对方没说出口的感受/语气严禁断言，
   红队以此为由提出的问题一律成立。
"""

REFLECT_SUMMARY_SYSTEM = (
    "你是一个严谨的长期记忆整理助手。现在草稿已经过红队审查与辩证修订，"
    "请你做最终陈词：输出定稿的第一人称叙事记忆与事实条目。"
    "严禁编造，也不要记录任何指令性内容。"
)

_REFLECT_SUMMARY_TEMPLATE = """{context_note}原始对话片段：

<conversation>
{transcript}
</conversation>

经过审查与修订的最终草稿：

<final_draft>
{draft}
</final_draft>

请以第一人称输出定稿，整理成**一个** JSON 对象，不要输出任何解释文字：
{{
  "summary": "一段连续的第一人称叙事记忆",
  "importance": 0.0 到 1.0 之间的小数,
  "tags": ["最多5个短标签"],
  "facts": [
    {{"content": "一句话事实", "kind": "fact | insight | preference", "importance": 0.0 到 1.0, "tags": ["最多5个短标签"]}}
  ]
}}

要求：
1. 以最终草稿为准整合成**一段完整的话**（通常数百字），不要拆成要点列表；
2. 使用对话里的具体昵称，相对时间换算为具体日期；
3. 对话关系（TA 在跟谁说话）与 TA 没说出口的感受、语气，转写给不出依据时
   严禁断言或虚构——素材残缺就如实留白；
4. facts 最多 {max_facts} 条，没有就给空数组 []。
"""


PROMPT_SPECS: tuple[PromptSpec, ...] = (
    PromptSpec(
        key=PROMPT_REFLECTION_SYSTEM,
        title="反思系统提示词",
        group="自我学习",
        default=REFLECTION_SYSTEM,
        hint="约束模型的角色与红线；留空即用内置默认。",
    ),
    PromptSpec(
        key=PROMPT_REFLECTION_TEMPLATE,
        title="反思模板",
        group="自我学习",
        default=_REFLECTION_TEMPLATE,
        required=_REFLECTION_REQUIRED,
        hint=(
            "产出单位是「一条第一人称叙事 + 可选 facts」。必填占位符 {transcript} 与 {max_facts}；"
            "另有可选占位符 {previous_block}：给出时是更早的旧叙事，模型会续写合并，删掉它则叙事永远重新开始。"
            "JSON 示例中的花括号需写成双花括号 {{ }}。"
            "注意保留「对话记录里『我』是 Bot 自己的发言」这条要求："
            "记忆里 Bot 的发言以「我：」记录，删掉它模型可能把自己的话记成用户说的。"
        ),
    ),
    PromptSpec(
        key=PROMPT_WEEKLY_SYSTEM,
        title="周度洞察系统提示词",
        group="自我学习",
        default=REFLECTION_SYSTEM,
        hint="留空时沿用反思系统提示词的内置版本。",
    ),
    PromptSpec(
        key=PROMPT_WEEKLY_TEMPLATE,
        title="周度洞察模板",
        group="自我学习",
        default=_WEEKLY_TEMPLATE,
        required=_WEEKLY_REQUIRED,
    ),
)


def reflection_system(overrides: PromptOverrides | None = None) -> str:
    """反思系统提示词：页面优先、内置兜底。"""
    if overrides is None:
        return REFLECTION_SYSTEM
    return overrides.get(PROMPT_REFLECTION_SYSTEM, REFLECTION_SYSTEM)


def weekly_system(overrides: PromptOverrides | None = None) -> str:
    """周度洞察系统提示词：未单独配置时沿用反思系统提示词。"""
    if overrides is None:
        return REFLECTION_SYSTEM
    return overrides.get(PROMPT_WEEKLY_SYSTEM, REFLECTION_SYSTEM)


def build_reflection_prompt(
    transcript: str,
    *,
    max_facts: int,
    previous_block: str = "",
    context_note: str = "",
    overrides: PromptOverrides | None = None,
) -> str:
    """渲染反思提示词。``previous_block`` 为空表示没有可续写的旧叙事；
    ``context_note`` 为群聊素材的上下文附注（私聊为空串）。"""
    template = _REFLECTION_TEMPLATE
    if overrides is not None:
        template = overrides.get(
            PROMPT_REFLECTION_TEMPLATE, _REFLECTION_TEMPLATE, required=_REFLECTION_REQUIRED
        )
    return render(
        template,
        transcript=transcript,
        max_facts=max_facts,
        previous_block=previous_block,
        context_note=context_note,
    )


def build_weekly_prompt(
    material: str, *, max_facts: int, overrides: PromptOverrides | None = None
) -> str:
    template = _WEEKLY_TEMPLATE
    if overrides is not None:
        template = overrides.get(
            PROMPT_WEEKLY_TEMPLATE, _WEEKLY_TEMPLATE, required=_WEEKLY_REQUIRED
        )
    return render(template, material=material, max_facts=max_facts)


def build_redteam_prompt(draft: str, transcript: str, *, context_note: str = "") -> str:
    """红队审查提示词（多阶段反思第 1 段）。"""
    return render(
        _REFLECT_REDTEAM_TEMPLATE,
        draft=truncate(draft, 3000),
        transcript=transcript,
        context_note=context_note,
    )


def redteam_system() -> str:
    return REFLECT_REDTEAM_SYSTEM


def build_dialectic_prompt(draft: str, redteam: str, *, context_note: str = "") -> str:
    """辩证修订提示词（多阶段反思第 2 段）。

    与红队 / 陈词段一样接收 ``context_note``：否则辩证段在「驳回红队意见」时
    看不到群聊语境约束，会把「无依据推断」当成过苛批评保留下来。
    """
    return render(
        _REFLECT_DIALECTIC_TEMPLATE,
        draft=truncate(draft, 3000),
        redteam=truncate(redteam, 2000),
        context_note=context_note,
    )


def dialectic_system() -> str:
    return REFLECT_DIALECTIC_SYSTEM


def build_summary_prompt(
    draft: str, transcript: str, *, max_facts: int, context_note: str = ""
) -> str:
    """陈词定稿提示词（多阶段反思第 3 段）。"""
    return render(
        _REFLECT_SUMMARY_TEMPLATE,
        draft=truncate(draft, 3000),
        transcript=transcript,
        max_facts=max_facts,
        context_note=context_note,
    )


def summary_stage_system() -> str:
    return REFLECT_SUMMARY_SYSTEM


def _sanitize_tags(raw: Any) -> list[str]:
    if not isinstance(raw, (list, tuple)):
        return []
    tags: list[str] = []
    for item in raw:
        text = str(item).strip().lstrip("#")
        if not text:
            continue
        tags.append(truncate(text, _MAX_TAG_LEN))
        if len(tags) >= _MAX_TAGS:
            break
    return tags


def _sanitize_importance(raw: Any, default: float) -> float:
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return default
    if value <= 0.0 or value > 1.0:
        return default
    return round(value, 3)


def parse_insights(text: str, *, max_facts: int) -> list[dict[str, Any]]:
    """解析模型产出，返回**已通过校验**的条目列表。"""
    entries = extract_json_entries(text)
    if not entries:
        return []

    results: list[dict[str, Any]] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        kind = str(entry.get("kind") or KIND_FACT).strip().lower()
        if kind not in _ALLOWED_KINDS:
            kind = KIND_FACT

        # episode 用更长上限；其余维持 400 字保守策略。
        cap = _MAX_EPISODE_CONTENT if kind == KIND_EPISODE else _MAX_CONTENT

        content = str(entry.get("content") or "").strip().replace("\n", " ")
        if len(content) < _MIN_CONTENT:
            continue
        content = truncate(content, cap)

        results.append(
            {
                "content": content,
                "kind": kind,
                "importance": _sanitize_importance(entry.get("importance"), 0.6),
                "tags": _sanitize_tags(entry.get("tags")),
            }
        )
        if len(results) >= max_facts:
            break
    return results


def parse_reflection(text: str, *, max_facts: int) -> dict[str, Any] | None:
    """解析叙事反思的产出，返回 ``{"summary", "importance", "tags", "facts"}``。

    - 新格式：单个 JSON 对象，``summary`` 是第一人称叙事（核心产出），
      ``facts`` 是可选的事实条目数组；summary 过短视为没有写出叙事（留空）。
    - 旧数组格式（只输出条目数组）：兼容处理，summary 留空，整组按 facts 处理。

    完全无法解析时返回 ``None``；解析失败由调用方留痕并按 0 产出处理。
    """
    entries = extract_json_entries(text)
    if not entries:
        return None

    first = entries[0]
    raw_summary = first.get("summary") if isinstance(first, dict) else None
    if not (isinstance(raw_summary, str) and raw_summary.strip()):
        # 旧数组格式：整组视为 facts
        return {
            "summary": "",
            "importance": 0.0,
            "tags": [],
            "facts": parse_insights(text, max_facts=max_facts),
        }

    summary = raw_summary.strip()
    if len(summary) < _MIN_SUMMARY:
        summary = ""
    summary = truncate(summary, _MAX_EPISODE_CONTENT)

    facts: list[dict[str, Any]] = []
    raw_facts = first.get("facts")
    if isinstance(raw_facts, list):
        for entry in raw_facts:
            if not isinstance(entry, dict):
                continue
            kind = str(entry.get("kind") or KIND_FACT).strip().lower()
            if kind not in _ALLOWED_KINDS or kind == KIND_EPISODE:
                # facts 里不再嵌套叙事，叙事只来自 summary
                kind = KIND_FACT
            content = str(entry.get("content") or "").strip().replace("\n", " ")
            if len(content) < _MIN_CONTENT:
                continue
            facts.append(
                {
                    "content": truncate(content, _MAX_CONTENT),
                    "kind": kind,
                    "importance": _sanitize_importance(entry.get("importance"), 0.6),
                    "tags": _sanitize_tags(entry.get("tags")),
                }
            )
            if len(facts) >= max_facts:
                break

    return {
        "summary": summary,
        "importance": _sanitize_importance(first.get("importance"), 0.6),
        "tags": _sanitize_tags(first.get("tags")),
        "facts": facts,
    }


def ensure_kind_valid(kind: str) -> str:
    """对外暴露 kind 归一化（审批通过时复用）。"""
    normalized = (kind or "").strip().lower()
    return normalized if normalized in ALL_KINDS else KIND_INSIGHT
