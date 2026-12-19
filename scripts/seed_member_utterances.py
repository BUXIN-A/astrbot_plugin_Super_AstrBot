#!/usr/bin/env python3
"""把历史 capture 记忆里的群友原话回填到 ``member_utterances``。

用途：新语感层上线时语料表是空的，而历史 ``memories.source='capture'`` 里
仍保留着「用户(昵称)：原文」。本脚本按 ``origin_umo`` 还原到对应群会话，
只回填群聊、只取用户发言（``我：`` 跳过），让本群语感立刻有样本。

安全约束：
- 默认 dry-run，只统计不写库；
- 只读 ``origin_umo LIKE '%:GroupMessage:%'`` 的记录，不碰私聊；
- 按 (scope, sender, text, created_at) 去重，可重复执行；
- 不修改 memories 表，只追加 member_utterances。

用法：
  python scripts/seed_member_utterances.py --db <...>/super_astrbot.db
  python scripts/seed_member_utterances.py --db <...>/super_astrbot.db --apply
"""

from __future__ import annotations

import argparse
import re
import sqlite3
import sys

_UTTERANCE_RE = re.compile(r"^用户\((?P<name>.*?)\)：(?P<text>.*)$", re.DOTALL)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True, help="super_astrbot.db 路径")
    parser.add_argument("--apply", action="store_true", help="真正写入（默认 dry-run）")
    parser.add_argument("--limit", type=int, default=2000, help="单次最多处理多少条")
    args = parser.parse_args()

    conn = sqlite3.connect(args.db)
    conn.row_factory = sqlite3.Row
    try:
        table = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='member_utterances'"
        ).fetchone()
        if table is None:
            print("[错误] member_utterances 表不存在，请先启动一次插件完成 schema v8 迁移")
            return 1

        rows = conn.execute(
            "SELECT origin_umo, sender_id, sender_name, content, created_at"
            " FROM memories WHERE source='capture'"
            " AND origin_umo LIKE '%:GroupMessage:%'"
            " AND content LIKE '用户(%：%'"
            " ORDER BY id ASC LIMIT ?",
            (max(1, args.limit),),
        ).fetchall()

        planned: list[tuple[str, str, str, str, str, float]] = []
        skipped = 0
        for row in rows:
            match = _UTTERANCE_RE.match(str(row["content"] or ""))
            if match is None:
                skipped += 1
                continue
            text = match.group("text").strip()
            scope_id = str(row["origin_umo"] or "").strip()
            sender_id = str(row["sender_id"] or "").strip()
            sender_name = str(row["sender_name"] or match.group("name") or "").strip()
            if not text or not scope_id or not sender_id:
                skipped += 1
                continue
            planned.append(
                (
                    "session",
                    scope_id,
                    sender_id,
                    sender_name,
                    text[:500],
                    float(row["created_at"] or 0.0),
                )
            )

        existing = {
            (
                str(row["scope_id"]),
                str(row["sender_id"]),
                str(row["text"]),
                float(row["created_at"]),
            )
            for row in conn.execute(
                "SELECT scope_id, sender_id, text, created_at FROM member_utterances"
            )
        }
        fresh = [
            item
            for item in planned
            if (item[1], item[2], item[4], item[5]) not in existing
        ]
        print(f"候选 {len(rows)} 条，可解析 {len(planned)} 条，跳过 {skipped} 条，新增 {len(fresh)} 条")
        by_scope: dict[str, int] = {}
        for item in fresh:
            by_scope[item[1]] = by_scope.get(item[1], 0) + 1
        for scope, count in sorted(by_scope.items(), key=lambda pair: pair[1], reverse=True):
            print(f"  {scope}: {count}")

        if not args.apply:
            print("[dry-run] 未写入；确认后加 --apply")
            return 0
        with conn:
            conn.executemany(
                "INSERT INTO member_utterances"
                "(scope_type, scope_id, sender_id, sender_name, text, msg_type, reply_to, created_at)"
                " VALUES (?,?,?,?,?,'text','',?)",
                fresh,
            )
        total = conn.execute("SELECT COUNT(*) FROM member_utterances").fetchone()[0]
        print(f"写入完成，member_utterances 现有 {total} 条")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
