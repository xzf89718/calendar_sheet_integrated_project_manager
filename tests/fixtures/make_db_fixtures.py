# -*- coding: utf-8 -*-
"""生成迁移用的 golden 库（tests/fixtures/db_v*.db）。

为什么要这些文件：迁移的坑几乎都在"历史版本的真实结构"上，靠代码临时拼一个
库测不出来（v5.7.0 就这么漏掉了"旧库带回收站/收藏夹数据"直接崩的问题）。这里
把每个历史结构的库**固化成文件**，让"从任意历史版本升到当前"永久可回归。

用法（改了历史结构或想补新版本时手工跑一次，产物入库）：

    uv run python tests/fixtures/make_db_fixtures.py

每个库都带同一批业务数据：3 个项目（2 进行中 / 1 已关闭）+ 6 条快照、
回收站 1 个项目（2 条快照 + 1 条收藏夹索引）、收藏夹 1 个夹子（2 项）。
时间戳与 id 全是写死的固定值，重跑产物逐字节一致（SQLite 版本变化除外）。

新增历史版本时：加一个 `_v<N>_schema()` 与 `build_v<N>()`，在 `BUILDERS` 里
登记；tests/test_db_migrate.py 的参数化用例会自动带上新文件。
"""
import os
import sqlite3
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)

import db as db_mod            # 先 sys.path 就位再 import

FIELDS = list(db_mod.SNAPSHOT_FIELDS)

# 固定 id：v2 起快照是内容寻址，这里直接写死 32 位十六进制
P1, P2, P3, RP = ("p" * 32, "q" * 32, "r" * 32, "s" * 32)
S1, S2, S3 = ("1" * 32, "2" * 32, "3" * 32)      # 项目 1 的三条
S4 = "4" * 32                                    # 项目 2 的一条
S5, S6 = "5" * 32, "6" * 32                      # 项目 3 的两条
RS1, RS2 = "7" * 32, "8" * 32                    # 回收站项目两条


def _legacy(schema: str) -> str:
    """当前 schema 的 TEXT 主键改回 INTEGER AUTOINCREMENT（v5.2.0 之前）。"""
    s = schema
    s = s.replace("id          TEXT PRIMARY KEY,",
                  "id INTEGER PRIMARY KEY AUTOINCREMENT,")
    s = s.replace("id              TEXT PRIMARY KEY,",
                  "id INTEGER PRIMARY KEY AUTOINCREMENT,")
    s = s.replace("current_id  TEXT,", "current_id INTEGER,")
    s = s.replace("project_id      TEXT NOT NULL REFERENCES projects(id),",
                  "project_id INTEGER NOT NULL REFERENCES projects(id),")
    s = s.replace("project_id  TEXT NOT NULL,", "project_id INTEGER NOT NULL,")
    return s


def _drop_parent(schema: str) -> str:
    """去掉 v5.7.0 才有的 parent_id 列与它的索引。"""
    keep = [ln for ln in schema.splitlines()
            if "parent_id" not in ln and "idx_snap_parent" not in ln]
    return "\n".join(keep) + "\n"


def _cols_sql() -> str:
    type_of = {f["name"]: f["type"] for f in db_mod.CFG.fields}
    return ",\n    ".join(
        f"{f} {db_mod._SQL_TYPES[type_of[f]]}" for f in FIELDS)


def _v0_schema() -> str:
    """v5.2.0 之前：整数主键，没有 parent_id、没有 deletions。"""
    return _drop_parent(_legacy(db_mod._SCHEMA))


def _v2_schema() -> str:
    """v5.6.0：uuid 主键、有 deletions，但还没有 parent_id。"""
    return _drop_parent(db_mod._SCHEMA)


def _v3_schema() -> str:
    """v5.7.0：有 parent_id，但还没有 snapshot_parents 全量父指针表。"""
    return db_mod._SCHEMA          # 表 snapshot_parents 在 _PARENTS_SQL 里，不在这里


def _side_sql(text_ids: bool, with_parent: bool = False) -> str:
    """回收站三表 + 收藏夹两表（它们不在主 schema 里，由配置决定是否创建）。"""
    ptype = "TEXT PRIMARY KEY" if text_ids else "INTEGER PRIMARY KEY"
    pid = "TEXT NOT NULL" if text_ids else "INTEGER NOT NULL"
    cur = "TEXT" if text_ids else "INTEGER"
    # 只有 v5.7.0 起的库才有 parent_id；不加时保持与老版本逐字节一致的 DDL
    snap_parent = "    parent_id TEXT," + chr(10) if with_parent else ""
    return f"""
CREATE TABLE recycled_projects (
    id {ptype}, title TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'open',
    current_id {cur}, created_at TEXT NOT NULL,
    recycled_at TEXT NOT NULL DEFAULT (datetime('now','localtime')));
CREATE TABLE recycled_snapshots (
    id {ptype}, project_id {pid}, snapshot_at TEXT NOT NULL,
{snap_parent}    {_cols_sql()}, changed_by TEXT, change_summary TEXT,
    recycled_at TEXT NOT NULL DEFAULT (datetime('now','localtime')));
CREATE TABLE recycled_collection_items (
    collection_id INTEGER NOT NULL, project_id {pid},
    position INTEGER NOT NULL DEFAULT 0,
    recycled_at TEXT NOT NULL DEFAULT (datetime('now','localtime')));
CREATE TABLE collections (
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
    created_at TEXT NOT NULL);
CREATE TABLE collection_items (
    collection_id INTEGER NOT NULL, project_id {pid},
    position INTEGER NOT NULL DEFAULT 0, UNIQUE(collection_id, project_id));
"""


def _insert_common(conn: sqlite3.Connection, text_ids: bool) -> None:
    """两种结构共用的业务数据（id 换成整数或写死的 uuid）。"""
    if text_ids:
        pids = (P1, P2, P3)
        sids = (S1, S2, S3, S4, S5, S6)
        rp, rs = RP, (RS1, RS2)
    else:
        pids = (1, 2, 3)
        sids = (1, 2, 3, 4, 5, 6)
        rp, rs = 9, (7, 8)
    cur = (sids[2], sids[3], sids[5], rs[1])

    def put(table, rid, pid, at, customer, product, status, summary, extra):
        vals = {f: None for f in FIELDS}
        vals.update({"customer": customer, "product": product,
                     "status": status, "start_date": "2026-01-05"})
        cols = ["id", "project_id", "snapshot_at"] + FIELDS \
            + ["changed_by", "change_summary"] + extra[0]
        conn.execute(
            f"INSERT INTO {table}({','.join(cols)}) "
            f"VALUES ({','.join('?' * len(cols))})",
            [rid, pid, at] + [vals[f] for f in FIELDS]
            + ["测试", summary] + extra[1])

    for pid, title, status, cid, created in (
            (pids[0], "甲方-武汉-A型", "open", cur[0], "2026-01-05 09:00:00"),
            (pids[1], "乙方-上海-B型", "open", cur[1], "2026-01-06 09:00:00"),
            (pids[2], "丙方-北京-C型", "closed", cur[2],
             "2026-01-07 09:00:00")):
        conn.execute(
            "INSERT INTO projects(id, title, status, current_id, created_at)"
            " VALUES (?, ?, ?, ?, ?)", (pid, title, status, cid, created))

    for sid, pid, at, cust, prod, st, note in (
            (sids[0], pids[0], "2026-01-05 09:00:00", "甲方", "A型", "进行中",
             "立项"),
            (sids[1], pids[0], "2026-01-20 10:00:00", "甲方", "A型", "进行中",
             "已报价"),
            (sids[2], pids[0], "2026-02-10 10:00:00", "甲方", "A型", "进行中",
             "已送样"),
            (sids[3], pids[1], "2026-01-06 09:00:00", "乙方", "B型", "进行中",
             "立项"),
            (sids[4], pids[2], "2026-01-07 09:00:00", "丙方", "C型", "进行中",
             "立项"),
            (sids[5], pids[2], "2026-03-01 10:00:00", "丙方", "C型", "赢单",
             "结案")):
        put("snapshots", sid, pid, at, cust, prod, st, note, ([], []))

    # 回收站：一个项目 + 两条快照 + 一条收藏夹索引
    conn.execute(
        "INSERT INTO recycled_projects(id, title, status, current_id,"
        " created_at, recycled_at) VALUES (?, '丁方-广州-D型', 'open', ?,"
        " '2026-01-08 09:00:00', '2026-03-05 10:00:00')", (rp, cur[3]))
    for rid, at, note in ((rs[0], "2026-01-08 09:00:00", "立项"),
                          (rs[1], "2026-02-01 10:00:00", "已拜访")):
        put("recycled_snapshots", rid, rp, at, "丁方", "D型", "进行中", note,
            (["recycled_at"], ["2026-03-05 10:00:00"]))
    conn.execute(
        "INSERT INTO recycled_collection_items(collection_id, project_id,"
        " position, recycled_at) VALUES (1, ?, 0, '2026-03-05 10:00:00')",
        (rp,))

    # 收藏夹：一个夹子，两项（都是活着的项目——已删项目的索引由回收站那张
    # 表存，主表里不会留指向回收站的引用，这是 _recycle_project 的搬运规则）
    conn.execute("INSERT INTO collections(id, name, created_at)"
                 " VALUES (1, '重点跟进', '2026-01-10 09:00:00')")
    conn.execute("INSERT INTO collection_items(collection_id, project_id,"
                 " position) VALUES (1, ?, 0)", (pids[0],))
    conn.execute("INSERT INTO collection_items(collection_id, project_id,"
                 " position) VALUES (1, ?, 1)", (pids[1],))


def build_v0(path: str) -> None:
    conn = sqlite3.connect(path)
    try:
        conn.executescript(_v0_schema())
        conn.executescript(_side_sql(text_ids=False))
        _insert_common(conn, text_ids=False)
        conn.execute("PRAGMA user_version=0")
        conn.commit()
    finally:
        conn.close()


def build_v2(path: str) -> None:
    conn = sqlite3.connect(path)
    try:
        conn.executescript(_v2_schema())
        conn.executescript(_side_sql(text_ids=True))
        conn.executescript(db_mod._DELETIONS_SQL)
        _insert_common(conn, text_ids=True)
        conn.execute(
            "INSERT INTO deletions(project_id, deleted_at, deleted_by,"
            " reason) VALUES (?, '2026-03-05 10:00:00', '测试', '回收站')",
            (RP,))
        conn.execute("PRAGMA user_version=2")
        conn.commit()
    finally:
        conn.close()


def build_v3(path: str) -> None:
    conn = sqlite3.connect(path)
    try:
        conn.executescript(_v3_schema())
        conn.executescript(_side_sql(text_ids=True, with_parent=True))
        conn.executescript(db_mod._DELETIONS_SQL)
        _insert_common(conn, text_ids=True)
        # v5.7.0 的形态：每条快照都有 parent_id（首条为 NULL），按时间序串好
        for pid in (P1, P2, P3):
            prev = None
            for row in conn.execute(
                    "SELECT id FROM snapshots WHERE project_id=? "
                    "ORDER BY snapshot_at, rowid", (pid,)).fetchall():
                conn.execute("UPDATE snapshots SET parent_id=? WHERE id=?",
                             (prev, row[0]))
                prev = row[0]
        for pid in (RP,):
            prev = None
            for row in conn.execute(
                    "SELECT id FROM recycled_snapshots WHERE project_id=? "
                    "ORDER BY snapshot_at, rowid", (pid,)).fetchall():
                conn.execute(
                    "UPDATE recycled_snapshots SET parent_id=? WHERE id=?",
                    (prev, row[0]))
                prev = row[0]
        conn.execute(
            "INSERT INTO deletions(project_id, deleted_at, deleted_by,"
            " reason) VALUES (?, '2026-03-05 10:00:00', '测试', '回收站')",
            (RP,))
        conn.execute("PRAGMA user_version=3")
        conn.commit()
    finally:
        conn.close()


BUILDERS = {
    "db_v0_legacy.db": build_v0,
    "db_v2.db": build_v2,
    "db_v3.db": build_v3,
}


def main() -> None:
    for name, build in BUILDERS.items():
        path = os.path.join(HERE, name)
        if os.path.exists(path):
            os.remove(path)
        build(path)
        print(f"{name}: {os.path.getsize(path)} 字节")
    print("完成。db_v1.db 是早期手工产物（uuid 结构 + user_version=1），"
          "不在这里重新生成")


if __name__ == "__main__":
    main()
