# -*- coding: utf-8 -*-
# 职责：数据库版本迁移引擎 + 唯一的迁移入口。按 PRAGMA user_version 执行阶梯
#   迁移，迁移前备份，失败回滚。
#
#   **v5.20.0 起分工变了**：主程序与各子模块开库时**只检查、不迁移**——发现旧库
#   就抛 NeedMigration，由入口提示"去哪儿迁移"；真正改结构的只有本包的命令行
#   `python -m pm_workbench.core.db_migrate upgrade <库>`（`status` 只读预估）。
#
# 对外入口：ensure_ready()（Database.__init__ 调它）、migrate()、mark_current()、
#   plan()、describe_pending()、hint()、MigrationError、NeedMigration、
#   CURRENT_VERSION。
# 依赖：仅标准库（sqlite3 / os / shutil / sys / datetime）。
# 约束：只在"真的要迁移"时备份；任何一步失败都抛 MigrationError，调用方不许
#   带病启动；不可回退的情况（库版本比程序新）直接拒绝；**别人传进来的库绝不
#   偷偷升级**（allow_migrate=False 是默认）。

import os
import shutil
import sqlite3
import sys
from datetime import datetime

CURRENT_VERSION = 6


class MigrationError(RuntimeError):
    """迁移失败或库结构不合要求（调用方应拒绝启动）。"""


# 库还是旧结构、但调用方没被允许迁移时抛这个：入口据此提示"去哪儿迁移"。
# 单独一个类是因为它**不是故障**——数据完好，只是需要人（或迁移工具）明确动手。
class NeedMigration(MigrationError):
    def __init__(self, db_path: str, from_version: int, to_version: int,
                 steps: list) -> None:
        self.db_path = db_path
        self.from_version = from_version
        self.to_version = to_version
        self.steps = steps
        super().__init__(
            f"这个库还是旧结构（v{from_version} → v{to_version}，"
            f"需要升 {to_version - from_version} 步）")


# 版本没问题、但库里缺少当前 fields.json 要求的字段列：需要人明确补一次。
# 继承 NeedMigration 是**故意的**——所有入口都只 catch 那一个类型，
# 这样不用去改十几个入口；hint() 按类型给不同的指引。
class NeedSetup(NeedMigration):
    def __init__(self, db_path: str, missing_columns: list,
                 extra_columns: "list | None" = None) -> None:
        super().__init__(db_path, CURRENT_VERSION, CURRENT_VERSION, [])
        self.missing_columns = missing_columns
        self.extra_columns = extra_columns or []
        self.args = (f"这个库缺少 {len(missing_columns)} 个字段列",)


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (name,)).fetchone()
    return row is not None


def _columns(conn: sqlite3.Connection, table: str) -> list[str]:
    return [r[1] for r in conn.execute(f"PRAGMA table_info({table})")]


def _id_type(conn: sqlite3.Connection, table: str) -> str:
    for row in conn.execute(f"PRAGMA table_info({table})"):
        if row[1] == "id":
            return str(row[2]).upper()
    return ""


def _is_legacy(conn: sqlite3.Connection) -> bool:
    if not _table_exists(conn, "projects"):
        return False
    return _id_type(conn, "projects").startswith("INT")


# 库里缺哪些业务列：[(表名, 列名, SQL 类型)]。ctx 里要有 snapshot_fields /
# sql_types / base_columns（db.Database 传进来）
def missing_columns(conn: sqlite3.Connection, ctx: dict) -> list:
    if not _table_exists(conn, "snapshots"):
        return []
    sql_types = ctx.get("sql_types", {})
    out = []
    for table in ("snapshots", "recycled_snapshots"):
        if not _table_exists(conn, table):
            continue                    # 没开回收站的库没有这张表，不算缺
        have = set(_columns(conn, table))
        for field, ftype in ctx["fields_with_types"]:
            if field not in have:
                out.append((table, field, sql_types.get(ftype, "TEXT")))
    return out


# 库里多出来的业务列（配置里已经没有）：字段改名/删字段的痕迹。
# 只报告，不自动迁移——旧数据还在那一列里，得让人自己决定怎么处理。
def extra_columns(conn: sqlite3.Connection, ctx: dict) -> list:
    if not _table_exists(conn, "snapshots"):
        return []
    known = set(ctx.get("base_columns", []))
    known |= {name for name, _t in ctx["fields_with_types"]}
    return sorted(set(_columns(conn, "snapshots")) - known)


def add_columns(conn: sqlite3.Connection, gaps: list) -> list:
    added = []
    with conn:
        for table, field, sqltype in gaps:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {field} {sqltype}")
            if table == "snapshots":
                added.append(field)
    return added


def mark_current(conn: sqlite3.Connection) -> None:
    if conn.execute("PRAGMA user_version").fetchone()[0] != CURRENT_VERSION:
        conn.execute(f"PRAGMA user_version={CURRENT_VERSION}")
        conn.commit()


def _backup(conn: sqlite3.Connection, db_path: str) -> str:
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
    new_id = ctx["new_id"]
    fingerprint = ctx["fingerprint"]
    fields_all = ctx["snapshot_fields"]

    for table in ("projects", "snapshots", "recycled_projects",
                  "recycled_snapshots", "recycled_collection_items",
                  "collections", "collection_items"):
        if _table_exists(conn, table):
            conn.execute(f"ALTER TABLE {table} RENAME TO {table}__old")

    conn.executescript(ctx["schema"])
    # 旧库有回收站数据时，主 schema 里没有那三张表——必须当时就建出来，
    # 否则下面回填 recycled_projects 会 no such table（v5.7.0 修：整数主键 +
    # 回收站非空的库原来根本升不上来）
    if any(_table_exists(conn, f"{t}__old") for t in
           ("recycled_projects", "recycled_snapshots",
            "recycled_collection_items")):
        conn.executescript(ctx["recycled_schema"])
    # 同理：收藏夹两张表也不在主 schema 里（由 _ensure_fav_tables 按配置建），
    # 旧库有收藏夹数据时要先建表才能回填
    if any(_table_exists(conn, f"{t}__old") for t in
           ("collections", "collection_items")):
        conn.executescript(ctx["fav_schema"])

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
    conn.executescript(ctx["deletions_sql"])   # 只建墓碑表，不动其它表
    if _table_exists(conn, "recycled_projects"):
        for row in conn.execute(
                "SELECT id, recycled_at FROM recycled_projects"):
            conn.execute(
                "INSERT OR REPLACE INTO deletions(project_id, deleted_at, "
                "deleted_by, reason) VALUES (?, ?, NULL, '迁移自回收站')",
                (str(row["id"]), row["recycled_at"]))


# 加 parent_id 列并按时间序把每个项目的快照串成一条链。父为 NULL 表示"这是
# 根"（项目第一条），与 git 的根提交同构——这里不写 ROOT 之类哨兵。
#
# 历史库里没有真实的"谁生成谁"信息，只能按 (snapshot_at, rowid) 重建：
# snapshot_at 是微秒级 ISO 文本，字典序即时间序；旧库是秒级精度、同一秒
# 多条时靠 rowid 保持插入顺序。串错的可能只存在于"事后补录了更早时间的
# 快照"，这类库在界面上本来也是按时间排的。
def _step_003_parent(conn: sqlite3.Connection, ctx: dict) -> None:
    idx = ("CREATE INDEX IF NOT EXISTS idx_snap_parent "
           "ON snapshots(project_id, parent_id)")
    for table in ("snapshots", "recycled_snapshots"):
        if not _table_exists(conn, table):
            continue
        if "parent_id" not in _columns(conn, table):
            conn.execute(f"ALTER TABLE {table} ADD COLUMN parent_id TEXT")
        pids = [r[0] for r in conn.execute(
            f"SELECT DISTINCT project_id FROM {table}")]
        for pid in pids:
            prev = None
            rows = conn.execute(
                f"SELECT rowid AS rid, id FROM {table} WHERE project_id=? "
                f"ORDER BY snapshot_at, rowid", (pid,)).fetchall()
            for row in rows:
                conn.execute(
                    f"UPDATE {table} SET parent_id=? WHERE rowid=?",
                    (prev, row["rid"]))
                prev = row["id"]
    conn.execute(idx)


# 建 snapshot_parents（快照的全部父指针）并把现有 parent_id 抄成 seq=0。
# seq=1.. 是合并快照的额外父——v5.8.0 只是把地基铺好，暂时不会有人写第二父。
def _step_004_parents(conn: sqlite3.Connection, ctx: dict) -> None:
    conn.executescript(ctx["parents_sql"])
    conn.execute(
        "INSERT OR REPLACE INTO snapshot_parents(snapshot_id, parent_id, seq) "
        "SELECT id, parent_id, 0 FROM snapshots WHERE parent_id IS NOT NULL")


# v5（v6.5.0）：收藏夹支持"规则"（智能收藏夹）。rule 为空 = 老式静态收藏夹；
# 规则目前只有 due:overdue / due:today / due:week 三种，成员按 due_projects 实时算。
def _step_005_collection_rule(conn: sqlite3.Connection, ctx: dict) -> None:
    if not _table_exists(conn, "collections"):
        return                     # 没开过收藏夹的库：等开关打开时按新 schema 建
    if "rule" not in _columns(conn, "collections"):
        conn.execute("ALTER TABLE collections ADD COLUMN rule TEXT")
    _seed_rule_collections(conn)


# 预置三条规则收藏夹（幂等：按 rule 判重，用户改名/删掉后不会自动复活）
def _seed_rule_collections(conn: sqlite3.Connection) -> None:
    presets = (("due:overdue", "逾期未跟进"),
               ("due:today", "今日待跟进"),
               ("due:week", "本周待跟进"))
    for rule, name in presets:
        row = conn.execute("SELECT 1 FROM collections WHERE rule=?",
                           (rule,)).fetchone()
        if row is None:
            conn.execute(
                "INSERT INTO collections(name, rule, created_at) "
                "VALUES(?, ?, datetime('now','localtime'))", (name, rule))


# 全文索引（v6.14.0）：只索引长文本两列，trigram 分词才能切中文。
# 外部内容表 + 触发器维护，删/改快照自动同步；SQLite 没编 FTS5 时整步跳过（运行期回落 LIKE）。
# 索引哪些列由 fields.json 决定（search.fts_fields，缺省=所有长文本字段）；
# 这里不再写死具体字段名——产品形态是可换的。
def fts_columns() -> list:
    from pm_workbench.core.config import CFG
    return list(getattr(CFG, "fts_fields", None) or [])


# 只给库里真实存在的列建索引（测试/自定义形态可能没有 brief）
def fts_sql(conn: sqlite3.Connection) -> list:
    cols = {r[1] for r in conn.execute("PRAGMA table_info(snapshots)")}
    use = [c for c in fts_columns() if c in cols]
    if not use:
        return []
    collist = ", ".join(use)
    # 不用触发器：快照表会做 DROP/ADD COLUMN（迁移与配置演进），触发器一改列就报错。
    # 写入侧由 db._insert_snapshot 同步；删除留下的孤儿行由查询时的 JOIN 过滤掉，
    # 下次 rebuild 再压实——结果永远正确，索引只是可能略大。
    return [f"""CREATE VIRTUAL TABLE IF NOT EXISTS snapshots_fts USING fts5(
        {collist}, content='snapshots', content_rowid='rowid',
        tokenize='trigram')"""]


def _step_006_fts(conn: sqlite3.Connection, ctx: dict) -> None:
    from pm_workbench.core.config import CFG
    if not getattr(CFG, "fts_enabled", True):
        ctx.setdefault("warnings", []).append(
            "fields.json 里 search.fts = false，跳过全文索引（搜索走逐行 LIKE）")
        return
    sqls = fts_sql(conn)
    if not sqls:
        return
    try:
        for sql in sqls:
            conn.execute(sql)
        conn.execute("INSERT INTO snapshots_fts(snapshots_fts) VALUES('rebuild')")
    except sqlite3.OperationalError:
        ctx.setdefault("warnings", []).append(
            "这个 SQLite 没编 FTS5，全文索引没建；搜索会退回逐行 LIKE（慢但结果一样）")


# 索引列与配置对账（v6.19.0）：虚拟表的列在建表那一刻就固定，改
# search.fts_fields 不会自动生效，migration 也不会补跑——只能显式重建。
# 这是 `db_migrate reindex` 与 `status` / `quick_config check --db` 的共同依据。
def fts_index_columns(conn: sqlite3.Connection) -> "list | None":
    row = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' "
                       "AND name='snapshots_fts'").fetchone()
    if row is None:
        return None                      # 没有索引表（没建 / 被删 / 老库还没升到 v6）
    return [r[1] for r in conn.execute("PRAGMA table_info('snapshots_fts')")]


# 配置要求索引、且快照表里真实存在的列
def fts_wanted_columns(conn: sqlite3.Connection) -> list:
    cols = {r[1] for r in conn.execute("PRAGMA table_info(snapshots)")}
    return [c for c in fts_columns() if c in cols]


def fts_plan(conn: sqlite3.Connection) -> tuple:
    have = fts_index_columns(conn)
    want = fts_wanted_columns(conn)
    return have, want, (have is None or list(have) != want)


# 索引覆盖率（v6.19.2）：索引里到底索引了多少条快照，该有多少条。
# 只看"有可索引内容"的行——trigram 只对 ≥3 字符的串出词，短串本来就不进索引，
# 算进去会误报。count(*) 数 snapshots_fts 数的是内容表，不能用它。
def fts_coverage(conn: sqlite3.Connection) -> dict:
    have = fts_index_columns(conn)
    if have is None:
        return {"indexed": 0, "content": 0, "ok": False, "no_index": True,
                "unsupported": False}
    conds = " OR ".join(
        f'LENGTH(TRIM(COALESCE(CAST("{c}" AS TEXT), \'\'))) >= 3'
        for c in have) or "0"
    content = conn.execute(
        f"SELECT count(*) FROM snapshots WHERE {conds}").fetchone()[0]
    try:
        conn.execute("DROP TABLE IF EXISTS temp.pm_fts_vocab")
        conn.execute("CREATE VIRTUAL TABLE temp.pm_fts_vocab "
                     "USING fts5vocab(main, snapshots_fts, 'instance')")
        indexed = conn.execute(
            "SELECT count(DISTINCT doc) FROM temp.pm_fts_vocab").fetchone()[0]
        conn.execute("DROP TABLE temp.pm_fts_vocab")
    except sqlite3.Error:
        # 没有 fts5vocab（或索引表坏了）：给不出结论，宁可说"不知道"也别误报
        return {"indexed": 0, "content": content, "ok": True,
                "no_index": False, "unsupported": True}
    return {"indexed": indexed, "content": content,
            "ok": indexed == content, "no_index": False,
            "unsupported": False}


# 按配置重建索引：没有表就建、列不对就删了重建，最后整表 rebuild 回填。
# 列对但缺行（历史版本里 copy/append/恢复是裸写快照）也要重建——
# 那种情况以前 `reindex` 会说"不用重建"，把问题留在库里。
# 只动索引（虚拟表），快照数据一个字节都不碰。
def rebuild_fts(conn: sqlite3.Connection) -> dict:
    from pm_workbench.core.config import CFG
    if not getattr(CFG, "fts_enabled", True):
        raise MigrationError(
            "fields.json 里 search.fts = false，本来就不建索引。"
            "要建索引先把 search.fts 改成 true，再跑一次 reindex。")
    have, want, need = fts_plan(conn)
    if not want:
        raise MigrationError(
            "按 fields.json 找不到可索引的列（search.fts_fields 或 text/longtext "
            "字段），没法建索引。")
    cov = fts_coverage(conn) if not need else None
    missing = bool(cov and not cov["unsupported"] and not cov["ok"])
    if not need and not missing:
        return {"have": have, "want": want, "dropped": False,
                "rebuilt": False, "rows": 0, "missing": 0}
    try:
        with conn:
            if have is not None:
                conn.execute("DROP TABLE snapshots_fts")
            for sql in fts_sql(conn):
                conn.execute(sql)
            conn.execute(
                "INSERT INTO snapshots_fts(snapshots_fts) VALUES('rebuild')")
    except sqlite3.OperationalError as e:
        raise MigrationError(
            f"这个 SQLite 没编 FTS5，建不了全文索引（搜索仍会退回逐行 LIKE）：{e}")
    rows = conn.execute("SELECT count(*) FROM snapshots_fts").fetchone()[0]
    return {"have": have, "want": want, "dropped": have is not None,
            "rebuilt": True, "rows": rows,
            "missing": ((cov["content"] - cov["indexed"])
                        if missing and cov else 0)}


MIGRATIONS = [
    (1, "整数主键 -> uuid（项目随机、快照内容寻址）", _step_001_uuid),
    (2, "新增删除墓碑表 deletions，并回填回收站里的历史删除",
     _step_002_deletions),
    (3, "新增 parent_id 父快照指针，按时间序回填历史链", _step_003_parent),
    (4, "新增 snapshot_parents 全量父指针表（seq=0 回填自 parent_id）",
     _step_004_parents),
    (5, "收藏夹支持规则（智能收藏夹）", _step_005_collection_rule),
    (6, "全文索引 snapshots_fts（trigram，中文可搜历史跟进）", _step_006_fts),
]


def _pending(conn: sqlite3.Connection, version: int) -> list[tuple]:
    return [(v, desc, fn) for v, desc, fn in MIGRATIONS if version < v]


# 这个库"现在算第几版"：直接读 user_version；丢版本号的库按结构特征回推。
# 加迁移步骤时要**同时**在这里补一条结构特征——否则 .dump 出来的库会被当成
# 旧版（或误盖成最新），v5.7.0 踩过这个坑。
def detect_version(conn: sqlite3.Connection) -> int:
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version:
        return version
    if not _table_exists(conn, "projects"):
        return 0                       # 空库
    if _is_legacy(conn):
        return 0                       # 整数主键：v1 之前
    if not _table_exists(conn, "deletions"):
        return 1                       # uuid 主键但还没有墓碑表
    cols = _columns(conn, "snapshots")
    if "parent_id" not in cols:
        return 2                       # 有 deletions、没父指针
    if not _table_exists(conn, "snapshot_parents"):
        return 3                       # 有父指针列、没有全量父指针表
    return CURRENT_VERSION             # 结构已是当前（dump 丢了版本号）


# 只读：这个库要跑哪几步（不写库、不备份）
def plan(conn: sqlite3.Connection) -> tuple:
    version = detect_version(conn)
    if version > CURRENT_VERSION:
        raise MigrationError(
            f"这个库的结构版本是 {version}，比当前程序支持的 "
            f"{CURRENT_VERSION} 更新；请升级程序再打开。")
    if not _table_exists(conn, "projects"):
        return version, []
    return version, _pending(conn, version)


def describe_pending(conn: sqlite3.Connection) -> list:
    version, todo = plan(conn)
    return [f"v{v}：{desc}" for v, desc, _fn in todo]


# Database.__init__ 调它：允许迁移就迁移，不允许就抛 NeedMigration 让人去跑工具
def ensure_ready(conn: sqlite3.Connection, db_path: str, ctx: dict,
                 allow_migrate: bool = False,
                 readonly: bool = False) -> list:
    version, todo = plan(conn)
    if todo:
        if not allow_migrate:
            raise NeedMigration(db_path, version, CURRENT_VERSION, todo)
        migrate(conn, db_path, ctx)
    elif not readonly:
        mark_current(conn)             # 已是当前结构：幂等盖章（不写则不变）
    if readonly:
        return []                      # 只读连接不检查列（也不改）
    if not _table_exists(conn, "projects"):
        return []                      # 空库：db.py 接着按配置建表
    gaps = missing_columns(conn, ctx)
    if not gaps:
        return []
    if not allow_migrate:
        # v6.2.0：不再静默补列——缺列就让入口拒绝，指路给迁移工具
        raise NeedSetup(db_path, [f"{table}.{field}" for table, field, _t in gaps],
                        extra_columns(conn, ctx))
    added = add_columns(conn, gaps)
    if added:
        print(f"[db_migrate] 已按当前 fields.json 补 {len(added)} 列："
              f"{'、'.join(added)}", file=sys.stderr)
    return []


def migrate(conn: sqlite3.Connection, db_path: str,
            ctx: dict) -> list[int]:
    version, todo = plan(conn)
    if not _table_exists(conn, "projects"):
        return []                      # 空库：由 db.py 建表后 mark_current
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
            except Exception as e:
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


# 给所有入口共用的一句人话提示：告诉他们"数据没动、去哪儿迁移"
def hint(exc: NeedMigration) -> str:
    if isinstance(exc, NeedSetup):
        tool = f'python -m pm_workbench.core.db_migrate upgrade "{exc.db_path}"'
        lines = [f"这个库缺少当前 fields.json 要求的 {len(exc.missing_columns)} 个"
                 f"字段列，数据没有动。",
                 f"缺的列：{'、'.join(exc.missing_columns)}"]
        if exc.extra_columns:
            lines.append(
                f"另外库里有配置已不再使用的列：{'、'.join(exc.extra_columns)}"
                f"（可能是字段改名——旧数据还在那一列里，本工具不会自动搬）")
        lines += ["请用迁移工具补齐（会先备份）：", f"  {tool}",
                  f"只想先看看会改什么：", f"  {tool} --dry-run"]
        return "\n".join(lines)
    steps = "\n".join(f"  · v{v}：{desc}" for v, desc, _fn in exc.steps)
    tool = f'python -m pm_workbench.core.db_migrate upgrade "{exc.db_path}"'
    return (f"这个库还是旧结构（v{exc.from_version} → v{exc.to_version}），"
            f"数据没有动。\n"
            f"要升级的步骤：\n{steps}\n"
            f"请用迁移工具升级（会先备份）：\n  {tool}\n"
            f"只想先看看会改什么：\n  {tool} --dry-run\n"
            f"（打包版可双击 db_migrate.exe；升级过程中的每一步都会先备份。）")
