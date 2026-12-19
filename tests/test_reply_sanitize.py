"""回复清洗：思维链不能进入发送、缓冲、风格与记忆。"""

from __future__ import annotations

from super_astrbot.support import sanitize_reply_text


def test_strips_think_tag_block() -> None:
    text = "<think>先分析一下</think>那就这样吧"
    assert sanitize_reply_text(text) == "那就这样吧"


def test_strips_reasoning_line_marker() -> None:
    text = "🤔 思考: The user sent a command. I should answer in character."
    assert sanitize_reply_text(text) == ""


def test_keeps_final_answer_after_reasoning() -> None:
    text = "思考：先判断语气\n回答：行，我在。"
    assert sanitize_reply_text(text) == "行，我在。"


def test_does_not_strip_normal_sentence() -> None:
    text = "我思考了一下，还是去吧。"
    assert sanitize_reply_text(text) == text


def test_strips_inline_reasoning_but_keeps_prefix() -> None:
    text = "行 思考：这句是推理，不该发出去"
    assert sanitize_reply_text(text) == "行"
