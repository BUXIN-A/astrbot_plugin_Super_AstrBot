"""表达层：同一句话，什么时候发、分几条发，比说什么更像人。

本模块只提供纯函数，不碰发送链路——发送由 harness 落地，便于单测与替换。
"""

from __future__ import annotations

import random
import re
from typing import Sequence

BACKCHANNELS: dict[str, tuple[str, ...]] = {
    "cool": ("？", "哦", "行", "懂了"),
    "warm": ("确实", "笑死", "啊这", "懂了", "有道理", "离谱", "好家伙"),
    "lively": ("笑死", "哈哈哈哈", "确实确实", "啊这", "你说得对", "好家伙"),
}
"""短反应词库：按人格档位分组，全部 ≤6 字且不带问句（问句会把话题抢回来）。"""

DEFAULT_STYLE = "warm"

_RECENT_AVOID = 3
"""取词时避开最近用过的几条，避免连着两次「确实」。"""

_DELAY_BASE = 0.4
_DELAY_PER_CHAR = 0.010
_DELAY_CAP = 3.0

_SEGMENT_SPLIT_RE = re.compile(r"(?<=[。！？!?\n])")


def typing_delay(text: str, *, enabled: bool = True) -> float:
    """按输入长度估算「读一下再回」的延迟（秒）。

    注意：这里用**输入**长度而不是回复长度——回复还没生成，无法预知；
    输入越长说明要读的内容越多，这个近似对体感已经足够。
    """
    if not enabled:
        return 0.0
    length = len(str(text or ""))
    return min(_DELAY_CAP, _DELAY_BASE + _DELAY_PER_CHAR * length)


def pick_backchannel(
    *,
    style: str = DEFAULT_STYLE,
    recent: Sequence[str] = (),
    rng: random.Random | None = None,
) -> str:
    """从对应档位取一句短反应，尽量避开最近用过的。"""
    pool = list(BACKCHANNELS.get(style) or BACKCHANNELS[DEFAULT_STYLE])
    if not pool:
        return ""
    avoid = {item for item in list(recent)[-_RECENT_AVOID:]}
    candidates = [item for item in pool if item not in avoid] or pool
    picker = rng or random
    return picker.choice(candidates)


def split_segments(text: str, *, max_chars: int = 70) -> tuple[str, ...]:
    """超长文本按句末标点拆成最多两段；短文本原样返回单段。

    只拆两段是刻意的：三条以上会被群友读成刷屏，两条最像「想到一半又补一句」。
    """
    body = str(text or "").strip()
    if not body:
        return ()
    if len(body) <= max_chars:
        return (body,)
    parts = [part for part in _SEGMENT_SPLIT_RE.split(body) if part.strip()]
    if len(parts) <= 1:
        return (body,)
    head = ""
    index = 0
    while index < len(parts) - 1 and len(head) + len(parts[index]) <= max_chars:
        head += parts[index]
        index += 1
    if not head:
        return (body,)
    tail = "".join(parts[index:]).strip()
    if not tail:
        return (head.strip(),)
    return (head.strip(), tail)
