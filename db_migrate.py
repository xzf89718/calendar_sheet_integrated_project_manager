# -*- coding: utf-8 -*-
# 职责：数据库版本迁移引擎——按 PRAGMA user_version 执行阶梯迁移，迁移前备份，
#   失败回滚并留痕。纯引擎：不认识 GUI，也不 import db（所需能力由调用方注入）。
# 对外入口：migrate()（Database.__init__ 里调用）、mark_current()、MigrationError、
#   CURRENT_VERSION。
# 依赖：仅标准库（sqlite3 / os / shutil / sys / datetime）。
# 约束：只在"真的要迁移"时备份；任何一步失败都抛 MigrationError，调用方不许
#   带病启动；不可回退的情况（库版本比程序新）直接拒绝。

import os
import shutil
import sqlite3
import sys
from datetime import datetime

CURRENT_VERSION = 2


class MigrationError(RuntimeError):
    """迁移失败（库结构没升上来，调用方应拒绝启动）。"""


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    """表是否存在。

    :param conn: SQLite 连接。
    :type conn: sqlite3.Connection
    :param name: 表名。
    :type name: str
    :return: 存在为 True。
    :rtype: bool
    """
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (name,)).fetchone()
    return row is not None


def _columns(conn: sqlite3.Connection, table: str) -> list[str]:
    """表的列名列表（按定义顺序）。

    :param conn: SQLite 连接。
    :type conn: sqlite3.Connection
    :param table: 表名。
    :type table: str
    :return: 列名列表。
    :rtype: list[str]
    """
    return [r[1] for r in conn.execute(f"PRAGMA table_info({table})")]


def _id_type(conn: sqlite3.Connection, table: str) -> str:
    """表的主键列类型（大写）；表不存在时返回空串。

    :param conn: SQLite 连接。
    :type conn: sqlite3.Connection
    :param table: 表名。
    :type table: str
    :return: 形如 ``INTEGER`` / ``TEXT``；没有 id 列返回空串。
    :rtype: str
    """
    for row in conn.execute(f"PRAGMA table_info({table})"):
        if row[1] == "id":
            return str(row[2]).upper()
    return ""


def _is_legacy(conn: sqlite3.Connection) -> bool:
    """是不是"整数主键"的旧结构库（v5.2.0 之前）。

    :param conn: SQLite 连接。
    :type conn: sqlite3.Connection
    :return: 旧结构返回 True。
    :rtype: bool
    """
    if not _table_exists(conn, "projects"):
        return False
    return _id_type(conn, "projects").startswith("INT")


def mark_current(conn: sqlite3.Connection) -> None:
    """把空库/已升级库的 user_version 盖章为当前版本（幂等）。

    :param conn: SQLite 连接。
    :type conn: sqlite3.Connection
    :return: 无返回。
    :rtype: None
    """
    if conn.execute("PRAGMA user_version").fetchone()[0] != CURRENT_VERSION:
        conn.execute(f"PRAGMA user_version={CURRENT_VERSION}")
        conn.commit()


def _backup(conn: sqlite3.Connection, db_path: str) -> str:
    """迁移前的时间戳备份（WAL 先 checkpoint，再 copy2）。

    :param conn: SQLite 连接。
    :type conn: sqlite3.Connection
    :param db_path: 库文件路径。
    :type db_path: str
    :return: 备份文件路径。
    :rtype: str
    :raises MigrationError: 源文件为空或复制后大小不一致。
    """
    try:
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    except sqlite3.DatabaseError:
        pass                       # 非 WAL 模式：checkpoint 无意义
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    target = f"{db_path}.backup_{stamp}.db"
    if os.path.getsize(db_path) == 0:
        raise MigrationError(f"库文件为空，拒绝迁移：{db_path}")
    shutil.copy2(db_path, target)
    if not os.path.exists(target) or \
            os.path.getsize(target) != os.path.getsize(db_path):
        raise MigrationError(f"备份失败（大小不一致）：{target}")
    return target


def _copy_table(conn: sqlite3.Connection, old: str, new: str,
                ctx: dict) -> list[str]:
    """把旧表数据按同名同序列复制到新表，id 由 ctx 生成的映射决定。

    只做"列名交集"复制：旧表有、新表没有的列丢弃；新表有、旧表没有的列留默认值。

    :param conn: SQLite 连接。
    :type conn: sqlite3.Connection
    :param old: 旧表名。
    :type old: str
    :param new: 新表名。
    :type new: str
    :param ctx: 迁移上下文（含 id_map / sid_map / 生成器）。
    :type ctx: dict
    :return: 新表列名与旧表列名的交集列表。
    :rtype: list[str]
    """
    new_cols = _columns(conn, new)
    old_cols = _columns(conn, old)
    common = [c for c in new_cols if c in old_cols]
    sql = (f"INSERT INTO {new}({','.join(common)}) "
           f"VALUES ({','.join('?' * len(common))})")
    for row in conn.execute(f"SELECT {','.join(common)} FROM {old}"):
        conn.execute(sql, [row[c] for c in common])
    return common


# ---------- 迁移步骤：每个函数只做一件事 ----------

def _step_001_uuid(conn: sqlite3.Connection, ctx: dict) -> None:
    """v1：整数主键 -> uuid（项目随机、快照内容寻址）。

    做法：旧表改名 -> 按新 schema 建表 -> 逐行复制并换 id -> 修正
    projects.current_id 与收藏夹索引 -> 删旧表。整体在迁移事务里，
    任一步出错由外层回滚。

    :param conn: SQLite 连接。
    :type conn: sqlite3.Connection
    :param ctx: 迁移上下文（schema / new_id / fingerprint / snapshot_fields）。
    :type ctx: dict
    :return: 无返回。
    :rtype: None
    """
    new_id = ctx["new_id"]
    fingerprint = ctx["fingerprint"]
    fields_all = ctx["snapshot_fields"]

    for table in ("projects", "snapshots", "recycled_projects",
                  "recycled_snapshots", "recycled_collection_items",
                  "collections", "collection_items"):
        if _table_exists(conn, table):
            conn.execute(f"ALTER TABLE {table} RENAME TO {table}__old")

    conn.executescript(ctx["schema"])

    pid_map = {}
    if _table_exists(conn, "projects__old"):
        for row in conn.execute("SELECT * FROM projects__old"):
            nid = new_id()
            pid_map[str(row["id"])] = nid
            conn.execute(
                "INSERT INTO projects(id, title, status, current_id, "
                "created_at) VALUES (?, ?, ?, NULL, ?)",
                (nid, row["title"], row["status"], row["created_at"]))

    sid_map = {}
    if _table_exists(conn, "snapshots__old"):
        cols = ["id", "project_id", "snapshot_at", "changed_by",
                "change_summary"] + fields_all
        sql = (f"INSERT INTO snapshots({','.join(cols)}) "
               f"VALUES ({','.join('?' * len(cols))})")
        for row in conn.execute("SELECT * FROM snapshots__old"):
            npid = pid_map[str(row["project_id"])]
            keys = row.keys()
            fields = {f: (row[f] if f in keys else None)
                      for f in fields_all}
            sid = fingerprint(npid, row["snapshot_at"], fields)
            sid_map[(str(row["project_id"]), str(row["id"]))] = sid
            conn.execute(sql, [sid, npid, row["snapshot_at"],
                               row["changed_by"], row["change_summary"]]
                         + [fields[f] for f in fields_all])

    for row in conn.execute("SELECT * FROM projects__old"):
        if row["current_id"] is None:
            continue
        npid = pid_map[str(row["id"])]
        nsid = sid_map.get((str(row["id"]), str(row["current_id"])))
        conn.execute("UPDATE projects SET current_id=? WHERE id=?",
                     (nsid, npid))

    rp_map = {}
    if _table_exists(conn, "recycled_projects__old"):
        for row in conn.execute("SELECT * FROM recycled_projects__old"):
            nid = new_id()
            rp_map[str(row["id"])] = nid
            conn.execute(
                "INSERT INTO recycled_projects(id, title, status, current_id,"
                " created_at, recycled_at) VALUES (?, ?, ?, NULL, ?, ?)",
                (nid, row["title"], row["status"], row["created_at"],
                 row["recycled_at"]))
    if _table_exists(conn, "recycled_snapshots__old"):
        cols = ["id", "project_id", "snapshot_at", "changed_by",
                "change_summary"] + fields_all
        sql = (f"INSERT INTO recycled_snapshots({','.join(cols)}) "
               f"VALUES ({','.join('?' * len(cols))})")
        for row in conn.execute("SELECT * FROM recycled_snapshots__old"):
            npid = rp_map.get(str(row["project_id"]))
            if npid is None:
                continue
            keys = row.keys()
            fields = {f: (row[f] if f in keys else None)
                      for f in fields_all}
            sid = fingerprint(npid, row["snapshot_at"], fields)
            sid_map[(str(row["project_id"]), str(row["id"]))] = sid
            conn.execute(sql, [sid, npid, row["snapshot_at"],
                               row["changed_by"], row["change_summary"]]
                         + [fields[f] for f in fields_all])
    if _table_exists(conn, "recycled_projects__old"):
        for row in conn.execute("SELECT * FROM recycled_projects__old"):
            if row["current_id"] is None:
                continue
            npid = rp_map.get(str(row["id"]))
            nsid = sid_map.get((str(row["id"]), str(row["current_id"])))
            conn.execute(
                "UPDATE recycled_projects SET current_id=? WHERE id=?",
                (nsid, npid))

    if _table_exists(conn, "collections__old"):
        for row in conn.execute("SELECT * FROM collections__old"):
            conn.execute(
                "INSERT INTO collections(id, name, created_at) "
                "VALUES (?, ?, ?)",
                (row["id"], row["name"], row["created_at"]))
    if _table_exists(conn, "collection_items__old"):
        for row in conn.execute("SELECT * FROM collection_items__old"):
            npid = pid_map.get(str(row["project_id"]))
            if npid is None:
                continue
            conn.execute(
                "INSERT OR IGNORE INTO collection_items"
                "(collection_id, project_id, position) VALUES (?, ?, ?)",
                (row["collection_id"], npid, row["position"]))
    if _table_exists(conn, "recycled_collection_items__old"):
        for row in conn.execute("SELECT * FROM recycled_collection_items__old"):
            npid = rp_map.get(str(row["project_id"]))
            if npid is None:
                continue
            conn.execute(
                "INSERT INTO recycled_collection_items"
                "(collection_id, project_id, position) VALUES (?, ?, ?)",
                (row["collection_id"], npid, row["position"]))

    for table in ("projects__old", "snapshots__old", "recycled_projects__old",
                  "recycled_snapshots__old", "recycled_collection_items__old",
                  "collections__old", "collection_items__old"):
        if _table_exists(conn, table):
            conn.execute(f"DROP TABLE {table}")


def _step_002_deletions(conn: sqlite3.Connection, ctx: dict) -> None:
    """v2：新增删除墓碑表，并把回收站里的历史删除回填成墓碑。

    为什么要墓碑：跨库合并需要知道"这个项目是被删了"而不是"对端没有"。
    回收站行在 purge 之后会消失，所以墓碑要独立成表、只写不删（恢复时才撤）。

    :param conn: SQLite 连接。
    :type conn: sqlite3.Connection
    :param ctx: 迁移上下文（含 schema）。
    :type ctx: dict
    :return: 无返回。
    :rtype: None
    """
    conn.executescript(ctx["deletions_sql"])   # 只建墓碑表，不动其它表
    if _table_exists(conn, "recycled_projects"):
        for row in conn.execute(
                "SELECT id, recycled_at FROM recycled_projects"):
            conn.execute(
                "INSERT OR REPLACE INTO deletions(project_id, deleted_at, "
                "deleted_by, reason) VALUES (?, ?, NULL, '迁移自回收站')",
                (str(row["id"]), row["recycled_at"]))


MIGRATIONS = [
    (1, "整数主键 -> uuid（项目随机、快照内容寻址）", _step_001_uuid),
    (2, "新增删除墓碑表 deletions，并回填回收站里的历史删除",
     _step_002_deletions),
]


def _pending(conn: sqlite3.Connection, version: int) -> list[tuple]:
    """还需要执行的迁移步骤。

    :param conn: SQLite 连接。
    :type conn: sqlite3.Connection
    :param version: 当前 user_version。
    :type version: int
    :return: [(目标版本, 说明, 步骤函数), ...]。
    :rtype: list[tuple]
    """
    legacy = _is_legacy(conn)
    return [(v, desc, fn) for v, desc, fn in MIGRATIONS
            if (legacy and version < v) or (not legacy and version < v)]


def migrate(conn: sqlite3.Connection, db_path: str,
            ctx: dict) -> list[int]:
    """按 user_version 执行迁移；必要时先备份，失败回滚并留痕。

    :param conn: SQLite 连接。
    :type conn: sqlite3.Connection
    :param db_path: 库文件路径（备份放同目录）。
    :type db_path: str
    :param ctx: 迁移上下文（schema / new_id / fingerprint / snapshot_fields）。
    :type ctx: dict
    :return: 执行过的版本号列表（没迁移时为 []）。
    :rtype: list[int]
    :raises MigrationError: 库版本比程序新，或任一步失败。
    """
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version > CURRENT_VERSION:
        raise MigrationError(
            f"这个库的结构版本是 {version}，比当前程序支持的 "
            f"{CURRENT_VERSION} 更新；请升级程序再打开。")
    if not _table_exists(conn, "projects"):
        return []                      # 空库：由 db.py 建表后 mark_current
    if version == 0 and not _is_legacy(conn):
        # v5.3.0：.dump 恢复/手工建的"当前结构"库会丢掉 user_version。
        # 结构特征已是 uuid 主键 -> 直接盖章，不跑迁移（不会误伤数据）
        mark_current(conn)
        return []
    todo = _pending(conn, version)
    if not todo:
        mark_current(conn)             # 已是当前结构：幂等盖章
        return []

    backup = _backup(conn, db_path)
    done = []
    conn.execute("PRAGMA foreign_keys=OFF")     # 建/删表期间不校验外键
    try:
        conn.execute("BEGIN")
        for target, desc, step in todo:
            try:
                step(conn, ctx)
            except Exception as e:                     # noqa: BLE001
                raise MigrationError(
                    f"迁移到版本 {target}（{desc}）失败：{e}\n"
                    f"已回滚，备份在：{backup}") from e
            conn.execute(f"PRAGMA user_version={target}")
            done.append(target)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")
    print(f"[db_migrate] 已从版本 {version} 迁移到 {done[-1]}，"
          f"备份：{backup}", file=sys.stderr)
    return done
