# -*- coding: utf-8 -*-
# 职责：SQLite 数据层。建表与按配置补列、项目与快照 CRUD、列表查询引擎、
#   收藏夹、回收站搬运、日历 / 周报取数，以及 GUI 与 CLI 共用的字段校验。
# 对外入口：Database、normalize_date、validate_field_input、
#   validate_snapshot_fields、check_date_bounds、diff_summary。
# 依赖：config.CFG（import 时冻结 SNAPSHOT_FIELDS / _SCHEMA）、sqlite3。
# 约束：不认识 GUI，不 import tkinter；空串 / 零值 / None 三种语义永不相混，
#   写库走 _db_value、比较走 _cmp_value；测试靠 conftest._patch_cfg 替换冻结量。

import os
import sys
import hashlib
import re
from datetime import date, datetime, timedelta as _timedelta
import sqlite3
import uuid
from pathlib import Path

from pm_workbench.core import db_migrate

from pm_workbench.core.config import CFG

# 快照中的业务字段（平铺，便于外部工具阅读和 diff）——由 fields.json 配置驱动
SNAPSHOT_FIELDS = CFG.names
# 兼容旧引用
MILESTONES = CFG.choice_fields.get("milestone", [])
STATUS_OPTIONS = CFG.status_options

# 快照表里与业务字段无关的固定列（id / 父指针 / 谁改的 / 改动说明）。
# 迁移工具判断"库里多出来的列"时要排除它们；与 _copy_snapshot 的列清单保持一致。
BASE_SNAPSHOT_COLUMNS = ["id", "project_id", "snapshot_at", "parent_id",
                         "changed_by", "change_summary"]

# "下一个跟进日期"是哪个字段：取 calendar_dates 里 key=followup 的绑定；
# 没绑就退回约定名 next_followup（老配置兼容）。空串 = 这个产品没有跟进日期概念。
# 跟进正文字段：不写死字段名——先看 templates 里 weekly 映射到哪一列，
# 再退回第一个 text/longtext 字段。没有就返回空串（调用方自己跳过）。
def _note_field_name() -> str:
    return getattr(CFG, "note_field", "") or ""


def followup_field_name() -> str:
    for key, field, _label, _color in CFG.calendar_dates:
        if key == "followup" and field:
            return field
    return "next_followup" if "next_followup" in SNAPSHOT_FIELDS else ""


# 轻量日期解析：非法值返回 None（待跟进查询对脏数据要宽容，不能炸）
def _parse_iso(text: str) -> "date | None":
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


# "今天"：允许注入，便于测试与将来的 --today 参数
def ROOT_DATE(today: "str | None" = None) -> date:
    parsed = _parse_iso(today) if today else None
    return parsed or datetime.now().date()


# 字段类型 → SQLite 列类型：合并前的"库结构校对"也用它，所以是公开名
SQL_TYPES = {"date": "TEXT", "int": "INTEGER", "float": "REAL",
              "text": "TEXT", "choice": "TEXT", "status": "TEXT"}


def new_id() -> str:
    return uuid.uuid4().hex


def short_id(value: str) -> str:
    text = str(value)
    return text[:8] if len(text) > 8 else text


def _typed_repr(value: object) -> str:
    if value is None:
        return "<null>"
    if isinstance(value, bool):
        return "<b>1" if value else "<b>0"
    if isinstance(value, int):
        return f"<n>{value}"
    if isinstance(value, float):
        return f"<f>{value!r}"
    if value == "":
        return "<s>"
    return "<t>" + str(value)


def snapshot_fingerprint(project_id: str, snapshot_at: str,
                         fields: dict) -> str:
    parts = [str(project_id), str(snapshot_at)]
    for name in sorted(fields):
        parts.append(f"{name}={_typed_repr(fields[name])}")
    raw = chr(31).join(parts).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:32]


# 把这条快照的全部父指针写进 snapshot_parents：先清后写，seq 从 0 起。
# 单父场景传一个 id 即可；合并快照传 [第一父, 第二父]。空值（根）直接不写。
def record_parents(conn: sqlite3.Connection, snapshot_id: str,
                   parent_ids: list) -> None:
    conn.execute("DELETE FROM snapshot_parents WHERE snapshot_id=?",
                 (snapshot_id,))
    rows = [(snapshot_id, pid, i)
            for i, pid in enumerate(parent_ids) if pid]
    if rows:
        conn.executemany(
            "INSERT INTO snapshot_parents(snapshot_id, parent_id, seq) "
            "VALUES (?, ?, ?)", rows)


# 全文索引整表重建（v6.19.2）：批量写快照的工具（db_copy / db_append /
# db_recycled 恢复）收尾时调用一次，比逐行写省事。
# 没有索引表（配置关了 / 老库没建 / 没编 FTS5）就什么都不做，返回 False。
def rebuild_fts_index(conn: sqlite3.Connection) -> bool:
    has = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' "
                       "AND name='snapshots_fts'").fetchone()
    if not has:
        return False
    try:
        conn.execute(
            "INSERT INTO snapshots_fts(snapshots_fts) VALUES('rebuild')")
    except sqlite3.OperationalError:
        return False
    return True


# 删快照前清掉它们的父指针行：snapshot_parents 只是"活快照的索引"，
# 回收站里的快照不保留（恢复时会按 recycled_snapshots.parent_id 重建）
def forget_parents(conn: sqlite3.Connection, project_id: str) -> None:
    conn.execute(
        "DELETE FROM snapshot_parents WHERE snapshot_id IN "
        "(SELECT id FROM snapshots WHERE project_id=?)", (project_id,))


def _check_bounds(name: str, value: float) -> str | None:
    spec = next((f for f in CFG.fields if f.get("name") == name), None)
    if not spec:
        return None
    lo = spec.get("min")
    hi = spec.get("max")
    if lo is not None and value < lo:
        return f"不能小于 {lo}"
    if hi is not None and value > hi:
        return f"不能大于 {hi}"
    return None


def validate_field_input(name: str, raw: str) -> tuple[object, str | None]:
    from datetime import date as _date
    raw = "" if raw is None else str(raw).strip()
    if not raw:
        return "", None
    if name in CFG.date_fields:
        v = normalize_date(raw)
        if v is None:
            return raw, "必须是有效日期（如 2026-10-25、2026/10/25、2026年10月25日）"
        try:
            _date.fromisoformat(v)     # 格式对了还要是真实日历日
        except ValueError:
            return raw, f"日期不存在：{v}（请检查年/月/日）"
        return v, None
    if name in CFG.int_fields:
        s = raw.rstrip("%").strip()
        try:
            fv = float(s)
        except ValueError:
            return raw, "必须是整数（如 30）"
        if not fv.is_integer():
            return raw, "必须是整数，不能带小数"
        err = _check_bounds(name, int(fv))
        return (raw, err) if err else (int(fv), None)
    if name in CFG.float_fields:
        try:
            fv = float(raw)
        except ValueError:
            return raw, "必须是数字（如 3.5）"
        err = _check_bounds(name, fv)
        return (raw, err) if err else (fv, None)
    if name in CFG.choice_fields:
        choices = CFG.choice_fields[name]
        if choices and raw not in choices:
            return raw, ("只能是：" + " / ".join(str(c) for c in choices))
        return raw, None
    if name == CFG.status_field:
        options = CFG.status_options
        if options and raw not in options:
            return raw, ("只能是：" + " / ".join(str(c) for c in options))
        return raw, None
    return raw, None          # 纯文本字段：始终合法


def validate_snapshot_fields(fields: dict) -> tuple[dict, list[str]]:
    cleaned, errors = {}, []
    for f in CFG.names:
        v, err = validate_field_input(f, fields.get(f, ""))
        if err:
            errors.append(f"「{CFG.labels.get(f, f)}」{err}")
        cleaned[f] = v
    return cleaned, errors


# 写库前的最后一道防线（v6.29.0）：GUI/CLI/mail 各自都有更早、更具体的提示，
# 但"数据层不校验"意味着任何新调用点都可能绕过（mail 就这么漏过一版）。
# strict=True 时这里再验一遍：类型、选项、日期真实性、date_check 范围。
def strict_fields(fields: dict) -> dict:
    cleaned, errors = validate_snapshot_fields(fields)
    errors += check_date_bounds(cleaned)
    if errors:
        from pm_workbench.core.errors import UserError
        detail = "；".join(f"{i}) {e}" for i, e in enumerate(errors, 1))
        raise UserError(f"这组字段有 {len(errors)} 处不对（没有写库）",
                        detail, code="DB-FIELD")
    return cleaned


# 动库前先复制一份：<库>.backup_YYYYmmdd_HHMMSS.db（v6.29.0）
def backup_file(path: str, tag: str = "backup") -> str:
    import shutil
    from datetime import datetime

    if not path or not os.path.exists(path):
        return ""
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    target = f"{path}.{tag}_{stamp}.db"
    try:
        shutil.copy2(path, target)
    except OSError:
        return ""
    return target


def check_date_bounds(fields: dict) -> list[str]:
    if not CFG.date_check_enabled:
        return []
    start_f, close_f = CFG.date_check_bounds
    start_v = (fields.get(start_f) or "").strip() if start_f else ""
    close_v = (fields.get(close_f) or "").strip() if close_f else ""
    errors = []
    if start_v and close_v and start_v > close_v:
        errors.append(f"「{CFG.labels.get(start_f, start_f)}」{start_v} "
                      f"晚于「{CFG.labels.get(close_f, close_f)}」{close_v}")
    for f in CFG.date_check_fields:
        v = (fields.get(f) or "").strip()
        if not v:
            continue
        label = CFG.labels.get(f, f)
        if start_v and v < start_v:
            errors.append(f"「{label}」{v} 早于开始日期 {start_v}")
        if close_v and v > close_v:
            errors.append(f"「{label}」{v} 晚于关闭日期 {close_v}")
    return errors


# parent_id 的取值只有两种：父快照的 id，或者 NULL。**NULL 表示"这是根"**
# ——项目的第一条快照，它没有父。与 git 的根提交同构：那边干脆不写 parent
# 行，这边是不存值；都不引入 ROOT 之类的哨兵字符串，这样一列只有一种含义
# （要么是 id，要么是"没有"），`WHERE parent_id IS NULL` 即可找根。
def _schema_sql() -> str:
    cols = ",\n    ".join(
        f"{f['name']} {SQL_TYPES[f['type']]}" for f in CFG.fields)
    return f"""
CREATE TABLE IF NOT EXISTS projects (
    id          TEXT PRIMARY KEY,                  -- uuid4().hex（v5.2.0）
    title       TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'open',      -- open / closed
    current_id  TEXT,
    created_at  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS snapshots (
    id              TEXT PRIMARY KEY,               -- 内容寻址（见 snapshot_fingerprint）
    project_id      TEXT NOT NULL REFERENCES projects(id),
    snapshot_at     TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    parent_id       TEXT,                           -- 父快照 id；NULL = 根（首条，v5.7.0）
{cols},
    changed_by      TEXT,
    change_summary  TEXT
);

CREATE INDEX IF NOT EXISTS idx_snap_project
    ON snapshots(project_id, snapshot_at);
CREATE INDEX IF NOT EXISTS idx_snap_parent
    ON snapshots(project_id, parent_id);
"""

# 快照的全部父指针（v5.8.0）。seq=0 与 snapshots.parent_id 同值（冗余，链遍历
# 继续读 parent_id 列，不用改一行），seq=1.. 是额外父——合并快照有两个来路：
# 第一父 = target 原 HEAD，第二父 = source 原 HEAD。现有所有写入路径都只有一个
# 父，所以表里 seq=0 是唯一一行；多父由 db_merge 写入。
_PARENTS_SQL = """
CREATE TABLE IF NOT EXISTS snapshot_parents (
    snapshot_id TEXT NOT NULL,
    parent_id   TEXT NOT NULL,
    seq         INTEGER NOT NULL,                  -- 0 = 第一父，1.. = 额外父
    PRIMARY KEY (snapshot_id, seq)
);

CREATE INDEX IF NOT EXISTS idx_sparent_parent
    ON snapshot_parents(parent_id);
"""

_FAV_SQL = """
CREATE TABLE IF NOT EXISTS collections(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    created_at TEXT NOT NULL
                  DEFAULT (datetime('now', 'localtime')),
    rule TEXT);                      -- v6.5.0：空=静态收藏夹；due:* = 动态规则

CREATE TABLE IF NOT EXISTS collection_items(
    collection_id INTEGER NOT NULL
        REFERENCES collections(id) ON DELETE CASCADE,
    project_id INTEGER NOT NULL
        REFERENCES projects(id) ON DELETE CASCADE,
    position INTEGER NOT NULL DEFAULT 0,
    UNIQUE(collection_id, project_id));
"""

# 智能收藏夹的预置规则（v6.5.0）：前缀 -> 默认名。
# 规则成员每次实时算（db.rule_members），不落 collection_items——
# 这样"今日待跟进"永远跟着今天的日期走，不需要后台刷新。
RULE_PRESETS = (("due:overdue", "逾期未跟进"),
                ("due:today", "今日待跟进"),
                ("due:week", "本周待跟进"))
RULE_NAMES = dict(RULE_PRESETS)

_DELETIONS_SQL = """
CREATE TABLE IF NOT EXISTS deletions (
    project_id  TEXT PRIMARY KEY,
    deleted_at  TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    deleted_by  TEXT,
    reason      TEXT
);
"""

_SCHEMA = _schema_sql()


def _recycled_schema_sql() -> str:
    cols = ",\n    ".join(
        f"{f['name']} {SQL_TYPES[f['type']]}" for f in CFG.fields)
    return f"""
CREATE TABLE IF NOT EXISTS recycled_projects (
    id          TEXT PRIMARY KEY,
    title       TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'open',
    current_id  TEXT,
    created_at  TEXT NOT NULL,
    recycled_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS recycled_snapshots (
    id              TEXT PRIMARY KEY,
    project_id      TEXT NOT NULL,
    snapshot_at     TEXT NOT NULL,
    parent_id       TEXT,
{cols},
    changed_by      TEXT,
    change_summary  TEXT,
    recycled_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS recycled_collection_items (
    collection_id INTEGER NOT NULL,
    project_id    INTEGER NOT NULL,
    position      INTEGER NOT NULL DEFAULT 0,
    recycled_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

"""


_DATE_RE = re.compile(
    r"(\d{4})\s*[年/\-.]\s*(\d{1,2})\s*[月/\-.]\s*(\d{1,2})")
_FW_MAP = {0xFF01 + i: 0x21 + i for i in range(94)}  # 全角->半角（键必须是整数码点）


def normalize_date(s: object) -> str | None:
    if not s:
        return None
    s = str(s).strip().translate(_FW_MAP)
    m = _DATE_RE.match(s)
    if m:
        return (f"{int(m.group(1)):04d}-{int(m.group(2)):02d}"
                f"-{int(m.group(3)):02d}")
    return None


def _db_value(value: object) -> object:
    if value is None or value == "":
        return None
    return value


def _cmp_value(value: object) -> object:
    if value is None or value == "":
        return None
    return value


def diff_summary(old: "sqlite3.Row | dict | None", new: dict) -> str:
    if old is None:
        return "创建项目"
    changes = []
    for f in SNAPSHOT_FIELDS:
        if isinstance(old, dict):
            ov = old.get(f)
        else:                      # sqlite3.Row
            ov = old[f] if f in old.keys() else None
        nv = new.get(f)
        if str(_cmp_value(ov)) != str(_cmp_value(nv)):
            changes.append(f"{f}: {ov} → {nv}")
    return "; ".join(changes) if changes else "无字段变化（仅跟进记录）"


# 数据库连接与全部存取操作的入口。
#
# 持有 sqlite3 连接（Row 工厂），对外提供项目/快照写入、
# 列表查询引擎、收藏夹、回收站搬运、日历与周报取数。
class Database:
    def __init__(self, path: str = "sales_pm.db",
                 *, migrate: bool = False, readonly: bool = False) -> None:
        self.db_path = path                  # v3.3.0：备份等场景要用
        self.readonly = readonly
        # v6.2.0：**开库不再改库**。
        #   · readonly=True：URI mode=ro，连版本都只查不写（合并的 plan 用它）
        #   · 缺字段列 → db_migrate.NeedSetup，由入口拒绝并指路给迁移工具；
        #     不再按配置偷偷 ALTER TABLE（字段改名时那样会让数据"看着像丢了"）
        #   · 只有"文件还不存在"这种全新库，才在这里建表
        fresh = not os.path.exists(path)
        self.conn = sqlite3.connect(
            (Path(path).resolve().as_uri() + "?mode=ro") if readonly else path,
            uri=readonly)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys=ON")
        # v5.20.0：默认**不迁移**——主程序与各子模块只检查版本，发现旧库就抛
        # db_migrate.NeedMigration，由入口提示"去哪儿迁移"；真正改结构的只有
        # `python -m pm_workbench.core.db_migrate upgrade <库>`。
        # v6.2.0 起"缺字段列"同样只检查不补（NeedSetup），补齐也归那个工具。
        db_migrate.ensure_ready(self.conn, path, {
            "schema": _SCHEMA,
            "parents_sql": _PARENTS_SQL,
            "recycled_schema": _recycled_schema_sql(),
            "fav_schema": _FAV_SQL,
            "deletions_sql": _DELETIONS_SQL,
            "new_id": new_id,
            "fingerprint": snapshot_fingerprint,
            "snapshot_fields": SNAPSHOT_FIELDS,
            "fields_with_types": [(f["name"], f["type"]) for f in CFG.fields],
            "sql_types": SQL_TYPES,
            "base_columns": BASE_SNAPSHOT_COLUMNS,
        }, allow_migrate=migrate, readonly=readonly)
        if readonly:
            return
        if fresh or not self._table_exists("projects"):
            self.conn.executescript(_SCHEMA)
            self.conn.executescript(_PARENTS_SQL)   # v5.8.0：父指针全量表
            # v6.14.0：新库也建全文索引（没编 FTS5 就跳过，搜索回落 LIKE）
            if getattr(CFG, "fts_enabled", True):
                try:
                    for _sql in db_migrate.fts_sql(self.conn):
                        self.conn.execute(_sql)
                except Exception:
                    pass
            db_migrate.mark_current(self.conn)      # 新库：盖章
        # 以下两张表按配置开关建空表——不碰业务数据，也不改已有列
        self._ensure_fav_tables()
        self._ensure_recycled_tables()
        self.conn.executescript(_DELETIONS_SQL)   # 墓碑表与回收站开关无关

    def resolve_project_id(self, prefix: str) -> str:
        text = str(prefix).strip()
        if not text:
            raise ValueError("项目 id 不能为空")
        exact = self.conn.execute(
            "SELECT id FROM projects WHERE id=?", (text,)).fetchone()
        if exact is not None:
            return exact["id"]
        if len(text) < 4:
            raise ValueError(f"找不到项目 {text}（id 前缀至少 4 位）")
        rows = [r["id"] for r in self.conn.execute(
            "SELECT id FROM projects WHERE id LIKE ? ORDER BY created_at",
            (text + "%",))]
        if not rows:
            raise ValueError(f"找不到以 {text} 开头的项目")
        if len(rows) > 1:
            cands = "、".join(short_id(r) for r in rows[:5])
            raise ValueError(
                f"前缀 {text} 命中 {len(rows)} 个项目，请写长一点：{cands}")
        return rows[0]

    def _table_exists(self, name: str) -> bool:
        return self.conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (name,)).fetchone() is not None

    # ==================== v1.5.5 起停用（保留代码仅供考古） ====================
    # 停用原因：这套迁移面向 v1.0 时代的旧库债——
    #   ① 补 status/fail_reason 列：新库建表语句已含，永远走不到
    #   ② 重建表去 CHECK：新库建表已不含 CHECK，永远走不到
    #   ③ 自定义标题回填：标题自动命名自 v1.2 起已稳定
    #   ④ 脏日期清洗：所有用户都经 GUI 录入、库随最新版一直在线，
    #      数据天然是干净的
    # 若将来遇到需要从旧格式迁移的真实需求，做成独立的 db_migrate
    # 命令行工具（见 development_project.md 1.5），而不是常驻启动路径。
    # def _migrate(self):
    def _migrate_DEPRECATED(self) -> None:
        for col, decl in (("status", "TEXT"), ("fail_reason", "TEXT")):
            try:
                self.conn.execute(
                    f"ALTER TABLE snapshots ADD COLUMN {col} {decl}")
            except sqlite3.OperationalError:
                pass   # 列已存在
        # 2. 旧表带 CHECK(milestone ...)：重建去掉
        row = self.conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' "
            "AND name='snapshots'").fetchone()
        if row and "CHECK" in row[0]:
            with self.conn:
                self.conn.executescript("""
                    ALTER TABLE snapshots RENAME TO snapshots_old;
                """)
                self.conn.executescript(_SCHEMA)
                want = ["id", "project_id", "snapshot_at"] \
                    + SNAPSHOT_FIELDS + ["changed_by", "change_summary"]
                old_cols = {r[1] for r in self.conn.execute(
                    "PRAGMA table_info(snapshots_old)")}
                common = [c for c in want if c in old_cols]
                # 按名称显式映射，不依赖列顺序；配置新增列自动为 NULL
                self.conn.execute(
                    f"INSERT INTO snapshots({','.join(common)}) "
                    f"SELECT {','.join(common)} FROM snapshots_old")
                self.conn.execute("DROP TABLE snapshots_old")
        # 3. 标题自动命名：厂家-客户-产品，取不到的保留原标题
        #    （仅当这三个字段都存在时执行，自定义字段集的产品跳过）
        cols3 = {r[1] for r in self.conn.execute(
            "PRAGMA table_info(snapshots)")}
        if set(CFG.name_fields) <= cols3 and CFG.name_fields:
            sel = ", ".join(f"s.{n}" for n in CFG.name_fields)
            for p in self.conn.execute("SELECT id, title FROM projects"):
                cur = self.conn.execute(
                    f"""SELECT {sel} FROM snapshots s
                        JOIN projects j ON j.current_id = s.id
                        WHERE j.id=?""", (p["id"],)).fetchone()
                if cur:
                    name = "-".join(x for x in cur if x)
                    if name:
                        self.conn.execute(
                            "UPDATE projects SET title=? WHERE id=?",
                            (name, p["id"]))
        # 4. 历史脏数据修复：快照里的日期统一为 YYYY-MM-DD
        for f in CFG.date_fields:
            for row in self.conn.execute(
                    f"SELECT id, {f} FROM snapshots WHERE {f} IS NOT NULL"):
                v = row[f]
                if isinstance(v, str) and not re.match(
                        r"^\d{4}-\d{2}-\d{2}$", v):
                    nv = normalize_date(v)
                    if nv:
                        self.conn.execute(
                            f"UPDATE snapshots SET {f}=? WHERE id=?",
                            (nv, row["id"]))
        self.conn.commit()

    # ---------- 项目 ----------
    def create_project(self, changed_by: str = "", change_summary: str = "",
                       _strict: bool = True, **fields: object) -> str:
        fields = {**CFG.field_defaults, **fields}
        if _strict:
            fields = strict_fields(fields)
        pid = new_id()
        with self.conn:
            self.conn.execute(
                "INSERT INTO projects(id, title) VALUES (?, '')", (pid,))
            self._insert_snapshot(
                pid, changed_by,
                change_summary or diff_summary(None, fields), fields)
            return pid

    def list_projects(self, include_closed: bool = False) -> list:
        fields = ", ".join(f"s.{f}" for f in SNAPSHOT_FIELDS)
        sql = f"""
        SELECT p.id, p.title, p.created_at, {fields}
        FROM projects p
        LEFT JOIN snapshots s ON s.id = p.current_id
        """
        if not include_closed:
            sql += " WHERE p.status = 'open'"
        sql += " ORDER BY p.created_at DESC, p.title"
        return self.conn.execute(sql).fetchall()

    def get_project(self, project_id: str) -> "sqlite3.Row":
        return self.conn.execute(
            "SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()

    def get_current(self, project_id: str) -> "sqlite3.Row | None":
        return self.conn.execute(
            """SELECT s.* FROM snapshots s
               JOIN projects p ON p.current_id = s.id
               WHERE p.id=?""", (project_id,)).fetchone()

    def set_status(self, project_id: str, status: str) -> None:
        with self.conn:
            self.conn.execute("UPDATE projects SET status=? WHERE id=?",
                              (status, project_id))

    def _mark_deleted(self, project_id: str, deleted_by: str,
                      reason: str) -> None:
        if not self._table_exists("deletions"):
            return
        with self.conn:
            self.conn.execute(
                "INSERT OR REPLACE INTO deletions(project_id, deleted_at, "
                "deleted_by, reason) VALUES (?, ?, ?, ?)",
                (project_id, datetime.now().isoformat(sep=" ",
                                                      timespec="seconds"),
                 deleted_by or None, reason or None))

    def clear_deletion(self, project_id: str) -> None:
        if not self._table_exists("deletions"):
            return
        with self.conn:
            self.conn.execute("DELETE FROM deletions WHERE project_id=?",
                              (project_id,))

    def list_deletions(self) -> list:
        if not self._table_exists("deletions"):
            return []
        return [tuple(r) for r in self.conn.execute(
            "SELECT project_id, deleted_at, deleted_by, reason FROM deletions")]

    def delete_project(self, project_id: str, deleted_by: str = "",
                       reason: str = "手动删除") -> None:
        self._mark_deleted(project_id, deleted_by, reason)
        if CFG.recycle_bin_enabled:
            self._recycle_project(project_id)
            return
        with self.conn:
            forget_parents(self.conn, project_id)
            self.conn.execute("DELETE FROM snapshots WHERE project_id=?",
                              (project_id,))
            self.conn.execute("DELETE FROM projects WHERE id=?",
                              (project_id,))

    # ---------- 回收站（v3.1.0，B 方案：只负责"搬进去"，出去归 db_recycled）
    def _ensure_recycled_tables(self) -> None:
        if not CFG.recycle_bin_enabled:
            return
        self.conn.executescript(_recycled_schema_sql())

    def _recycle_project(self, project_id: str) -> None:
        with self.conn:
            # 收藏夹索引备份（纯索引，跟项目走；恢复时尽力带回）。
            # favorites 关闭的库没有 collection_items 表，跳过
            if self._table_exists("collection_items"):
                self.conn.execute(
                    "INSERT INTO recycled_collection_items"
                    "(collection_id, project_id, position) "
                    "SELECT collection_id, project_id, position "
                    "FROM collection_items WHERE project_id=?", (project_id,))
                self.conn.execute("DELETE FROM collection_items "
                                  "WHERE project_id=?", (project_id,))
            # 快照整行搬运（id 原样保留，恢复时按占用情况决定）。
            # 必须显式列清单：配置变更时两边表追加列的位置可能不一致
            # （回收表尾部多 recycled_at），位置 INSERT 会错位爆 NOT NULL
            snap_cols = (["id", "project_id", "snapshot_at", "parent_id"]
                         + SNAPSHOT_FIELDS
                         + ["changed_by", "change_summary"])
            self.conn.execute(
                f"INSERT INTO recycled_snapshots"
                f"({','.join(snap_cols)}, recycled_at) "
                f"SELECT {','.join(snap_cols)}, datetime('now','localtime') "
                f"FROM snapshots WHERE project_id=?", (project_id,))
            forget_parents(self.conn, project_id)
            self.conn.execute("DELETE FROM snapshots WHERE project_id=?",
                              (project_id,))
            # 项目行搬运
            self.conn.execute(
                "INSERT INTO recycled_projects "
                "(id, title, status, current_id, created_at, recycled_at) "
                "SELECT id, title, status, current_id, created_at, "
                "datetime('now','localtime') FROM projects WHERE id=?",
                (project_id,))
            self.conn.execute("DELETE FROM projects WHERE id=?",
                              (project_id,))

    # ---------- SQL 化列表查询（v2.1：筛选/搜索/排序/分页下沉 SQLite） ----------
    def _build_where(self, filters: dict | None = None,
                     keywords: list[str] | None = None,
                     search_fields: list[str] | None = None) -> tuple[list, list]:
        where: list[str] = []
        args: list[object] = []
        for c, spec in (filters or {}).items():
            if spec is None:
                continue
            if c == "id":
                # v2.7.0：收藏夹模式注入的项目 id 集合（沿用本接口传参，
                # 不新增查询入口）。空集 = 全不显示。
                vals = [str(v) for v in spec]   # v5.2.0：项目 id 是 uuid
                if not vals:
                    where.append("1=0")
                else:
                    where.append(
                        f"p.id IN ({','.join('?' * len(vals))})")
                    args += vals
                continue
            if isinstance(spec, tuple):            # 日期区间 (d1, d2)
                d1, d2 = spec
                cond = [f"cur.{c} <> ''"]
                if d1:
                    cond.append(f"date(cur.{c}) >= ?")
                    args.append(d1)
                if d2:
                    cond.append(f"date(cur.{c}) <= ?")
                    args.append(d2)
                where.append("(" + " AND ".join(cond) + ")")
            else:                                  # 勾选集合
                svals: list[str] = [str(v) for v in spec]
                if not svals:
                    where.append("1=0")            # 空集 = 全不显示
                    continue
                where.append(f"cur.{c} IN ({','.join('?' * len(svals))})")
                args += svals
        for kw in (keywords or []):
            like = "%" + kw.casefold() + "%"
            ors = []
            for f in (search_fields or []):
                if f in SNAPSHOT_FIELDS:
                    ors.append(f"LOWER(CAST(cur.{f} AS TEXT)) LIKE ?")
                    args.append(like)
            if ors:
                where.append("(" + " OR ".join(ors) + ")")
        return where, args

    def query_projects(self, filters: dict | None = None,
                       keywords: list[str] | None = None,
                       search_fields: list[str] | None = None,
                       sort: str | None = None, sort_desc: bool = False,
                       include_closed: bool = False, offset: int = 0,
                       limit: int | None = None,
                       cols: list[str] | None = None
                       ) -> tuple[list, int]:
        cols = cols or SNAPSHOT_FIELDS
        sel = ", ".join(f"cur.{c}" for c in cols)
        where, args = self._build_where(filters, keywords, search_fields)
        if not include_closed:
            where.append("p.status='open'")
        wh = ("WHERE " + " AND ".join(where)) if where else ""
        base = (f"FROM projects p "
                f"JOIN snapshots cur ON cur.id = p.current_id {wh}")
        total = self.conn.execute(
            f"SELECT COUNT(*) {base}", args).fetchone()[0]
        order = ""
        if sort:
            col = "p.id" if sort == "id" else f"cur.{sort}"
            flag = f"(typeof({col}) NOT IN ('integer','real'))"
            num = (f"CASE WHEN typeof({col}) IN ('integer','real') "
                   f"THEN CAST({col} AS REAL) END")
            txt = (f"CASE WHEN typeof({col}) NOT IN ('integer','real') "
                   f"THEN {col} END COLLATE NOCASE")
            d = "DESC" if sort_desc else "ASC"
            order = f"ORDER BY {flag} {d}, {num} {d}, {txt} {d}"
        lim = ""
        if limit is not None:
            lim = f"LIMIT {int(limit)} OFFSET {int(offset)}"
        rows = self.conn.execute(
            f"SELECT p.id, p.title, {sel} {base} {order} {lim}",
            args).fetchall()
        out = []
        for r in rows:
            d_ = {"id": r["id"], "title": r["title"]}
            for c in cols:
                d_[c] = r[c] if r[c] is not None else ""
            out.append(d_)
        return out, total

    def query_project_ids(self, filters: dict | None = None,
                          keywords: list[str] | None = None,
                          search_fields: list[str] | None = None,
                          include_closed: bool = False) -> list[str]:
        where, args = self._build_where(filters, keywords, search_fields)
        if not include_closed:
            where.append("p.status='open'")
        wh = ("WHERE " + " AND ".join(where)) if where else ""
        return [r[0] for r in self.conn.execute(
            f"SELECT p.id FROM projects p "
            f"JOIN snapshots cur ON cur.id = p.current_id {wh}",
            args)]

    # ---------- 收藏夹（v2.7.0：纯索引，指向 projects.id） ----------
    # 收藏夹不是新实体：表里只存项目 id 引用，项目数据始终只有一份。
    # 收藏夹模式只是给现有筛选接口传一组 id（见 _build_where 的 id 分支）。
    def _ensure_fav_tables(self) -> None:
        if not CFG.favorites_enabled:
            return
        self.conn.executescript(_FAV_SQL)
        self._seed_rule_collections()

    # 预置三条规则收藏夹（按 rule 判重：用户改名/删掉后不会自动复活）
    def _seed_rule_collections(self) -> None:
        try:
            cols = {r[1] for r in self.conn.execute(
                "PRAGMA table_info(collections)")}
        except sqlite3.Error:
            return
        if "rule" not in cols:
            return                     # 老库还没迁移：不改库，等 db_migrate
        with self.conn:
            for rule, name in RULE_PRESETS:
                row = self.conn.execute(
                    "SELECT 1 FROM collections WHERE rule=?", (rule,)).fetchone()
                if row is None:
                    self.conn.execute(
                        "INSERT INTO collections(name, rule, created_at) "
                        "VALUES(?, ?, datetime('now','localtime'))",
                        (name, rule))

    def list_collections(self) -> list:
        if not CFG.favorites_enabled:
            return []
        return self.conn.execute(
            "SELECT c.id, c.name, COUNT(i.project_id) FROM collections c "
            "LEFT JOIN collection_items i ON i.collection_id = c.id "
            "GROUP BY c.id ORDER BY c.id").fetchall()

    def create_collection(self, name: str, rule: "str | None" = None) -> int:
        with self.conn:
            cur = self.conn.execute(
                "INSERT INTO collections(name, rule) VALUES(?, ?)",
                (name, rule))
        return int(cur.lastrowid or 0)

    # 一次取全部夹的规则映射（UI 列表要标注"动态"，别每个夹查一次库）
    def collection_rules(self) -> dict:
        return {r[0]: (r[1] or "") for r in self.conn.execute(
            "SELECT id, rule FROM collections")}

    # 这个夹是不是规则夹：返回 rule 串（'' = 静态）或 None（夹不存在）
    def collection_rule(self, cid: int) -> "str | None":
        row = self.conn.execute(
            "SELECT rule FROM collections WHERE id=?", (cid,)).fetchone()
        return (row[0] or "") if row else None

    # 规则夹的成员（实时算）：due:overdue / due:today / due:week
    def rule_members(self, rule: str, today: "str | None" = None) -> list:
        if not rule.startswith("due:"):
            return []
        bucket = {"due:overdue": "overdue", "due:today": "today_items",
                  "due:week": "week_items"}.get(rule)
        if bucket is None:
            return []
        return [it["id"] for it in (self.due_projects(today).get(bucket) or [])]

    # 统一入口：静态夹读索引，规则夹实时算——UI/CLI 都调它
    def collection_members(self, cid: int,
                           today: "str | None" = None) -> list:
        rule = self.collection_rule(cid) or ""
        if rule:
            return self.rule_members(rule, today)
        return self.collection_projects(cid)

    def delete_collection(self, cid: int) -> None:
        with self.conn:
            self.conn.execute(
                "DELETE FROM collection_items WHERE collection_id=?", (cid,))
            self.conn.execute("DELETE FROM collections WHERE id=?", (cid,))

    def collection_name(self, cid: int) -> str | None:
        r = self.conn.execute(
            "SELECT name FROM collections WHERE id=?", (cid,)).fetchone()
        return r[0] if r else None

    def collection_rename(self, cid: int, name: str) -> None:
        with self.conn:
            self.conn.execute("UPDATE collections SET name=? WHERE id=?",
                              (name, cid))

    def collection_projects(self, cid: int) -> list[str]:
        return [r[0] for r in self.conn.execute(
            "SELECT i.project_id FROM collection_items i "
            "JOIN projects p ON p.id = i.project_id "
            "WHERE i.collection_id=? ORDER BY i.position, i.rowid", (cid,))]

    def collection_items_detail(self, cid: int) -> list[tuple]:
        return [(r[0], r[1]) for r in self.conn.execute(
            "SELECT i.project_id, p.title FROM collection_items i "
            "JOIN projects p ON p.id = i.project_id "
            "WHERE i.collection_id=? ORDER BY i.position, i.rowid", (cid,))]

    def collection_add(self, cid: int, project_ids: list[str]) -> None:
        if self.collection_rule(cid):
            raise ValueError("这是动态收藏夹（按规则实时计算），不能手工加入")
        with self.conn:
            for pid in project_ids:
                self.conn.execute(
                    "INSERT OR IGNORE INTO collection_items"
                    "(collection_id, project_id) VALUES(?, ?)", (cid, pid))

    def collection_remove(self, cid: int, project_id: str) -> None:
        if self.collection_rule(cid):
            raise ValueError("这是动态收藏夹（按规则实时计算），不能手工移出")
        with self.conn:
            self.conn.execute(
                "DELETE FROM collection_items WHERE collection_id=? "
                "AND project_id=?", (cid, project_id))

    # ---------- 周报模式（只读视图：数据唯一入口是跟进表） ----------
    def snapshots_between(self, d1: str, d2: str) -> list:
        return self.conn.execute(
            """SELECT s.*, p.title AS ptitle, p.status AS pstatus
               FROM snapshots s JOIN projects p ON p.id = s.project_id
               WHERE date(s.snapshot_at) BETWEEN ? AND ?
               ORDER BY s.snapshot_at, s.id""", (d1, d2)).fetchall()

    # ---------- 待跟进（v6.4.0）：逾期 / 今天 / 本周 / 未排期 ----------
    # 按"下一个跟进日期"分组，供通知、CLI 与后续收藏夹规则复用。
    # 分组口径（互不重叠，避免同一条被数两次）：
    #   overdue    日期 < 今天（按逾期天数降序）
    #   today      日期 = 今天
    #   week       日期在 [明天, 本周日]（周一为一周之始）
    #   unscheduled 该字段为空（没排下次跟进）
    # 返回 {field, today, week_end, overdue, today_items, week_items,
    #       unscheduled}；每项含 id / title / due / days_overdue / last_note。
    def due_projects(self, today: "str | None" = None) -> dict:
        field_name = followup_field_name()
        base = {"field": field_name, "today": "", "week_end": "",
                "overdue": [], "today_items": [], "week_items": [],
                "unscheduled": 0}
        if not field_name:
            return base
        cur = ROOT_DATE(today)
        monday = cur - _timedelta(days=cur.weekday())
        sunday = monday + _timedelta(days=6)
        # 跟进正文列：取 fields.json 里"跟进记录"那个长文本字段
        # （templates 的 weekly 映射优先；没有就退回第一个 text/longtext 字段）
        note_col = _note_field_name()
        note_sel = f", cur.{note_col} AS note" if note_col else ""
        rows = self.conn.execute(
            f"""SELECT p.id AS pid, p.title, cur.{field_name} AS due{note_sel}
                FROM projects p JOIN snapshots cur ON cur.id = p.current_id
                WHERE p.status='open'""").fetchall()
        out: dict = dict(base)
        out["today"] = cur.isoformat()
        out["week_end"] = sunday.isoformat()
        for r in rows:
            raw = (r["due"] or "").strip()
            if not raw:
                out["unscheduled"] += 1
                continue
            due = _parse_iso(raw[:10])
            if due is None:               # 脏数据：当"未排期"算，不炸
                out["unscheduled"] += 1
                continue
            item = {"id": r["pid"], "title": r["title"], "due": due.isoformat(),
                    "days_overdue": (cur - due).days,
                    "last_note": (r["note"] or "") if note_col else ""}
            if due < cur:
                out["overdue"].append(item)
            elif due == cur:
                out["today_items"].append(item)
            elif due <= sunday:
                out["week_items"].append(item)
        out["overdue"].sort(key=lambda x: x["days_overdue"], reverse=True)
        out["week_items"].sort(key=lambda x: x["due"])
        return out

    def calendar_entries_for(self, project_ids: list[str], year: int,
                             month: int) -> list[dict]:
        if not project_ids:
            return []
        return self.calendar_entries_filtered(
            year, month, filters={"id": list(project_ids)},
            include_closed=True)

    def calendar_snapshots(self, year: int, month: int) -> list[dict]:
        prefix = f"{year:04d}-{month:02d}"
        rows = self.conn.execute(
            """SELECT s.id AS sid, s.snapshot_at, s.project_id, p.title
               FROM snapshots s JOIN projects p ON p.id = s.project_id
               WHERE s.snapshot_at LIKE ? || '%'
               ORDER BY s.snapshot_at""", (prefix,)).fetchall()
        return [{"date": r["snapshot_at"][:10], "kind": "append",
                 "text": r["title"], "project_id": r["project_id"],
                 "snapshot_id": r["sid"]} for r in rows]

    def weekly_plan(self, d1: str, d2: str,
                    include_closed: bool = False) -> list:
        wh = "" if include_closed else "AND p.status='open'"
        fields = ", ".join(f"cur.{f}" for f in SNAPSHOT_FIELDS)
        return self.conn.execute(
            f"""SELECT p.id, p.title, {fields},
                       cur.change_summary AS change_summary
                FROM projects p
                LEFT JOIN snapshots cur ON cur.id = p.current_id
                WHERE date(cur.next_followup) BETWEEN ? AND ? {wh}
                ORDER BY cur.next_followup""", (d1, d2)).fetchall()

    def find_project_by_title(self, title: str) -> "sqlite3.Row | None":
        return self.conn.execute(
            "SELECT id FROM projects WHERE title=?",
            (title.strip(),)).fetchone()

    # ---------- 快照 ----------
    def _insert_snapshot(self, project_id: str, changed_by: str,
                         summary: str, fields: dict) -> str:
        old = self.get_current(project_id)   # 联动判定基准（None=新建首快照）
        snapped = [_db_value(fields.get(f)) for f in SNAPSHOT_FIELDS]
        # 快照时间由 Python 生成（微秒精度）：它进哈希，必须可复现
        stamp = datetime.now().isoformat(sep=" ", timespec="microseconds")
        sid = snapshot_fingerprint(
            project_id, stamp,
            {f: v for f, v in zip(SNAPSHOT_FIELDS, snapped)})
        dup = self.conn.execute(
            "SELECT 1 FROM snapshots WHERE id=?", (sid,)).fetchone()
        if dup:
            raise ValueError(
                "这条跟进与已有快照完全相同（内容与时间都一致），没有写入。"
                "若确实是新进展，请改动字段或补一句跟进记录。")
        # 父指针取"写之前 current 指的那条"，不是按时间排的前一条——真正回答
        # "这条是谁生出来的"。首条快照没有父，落 NULL（= 根，见 _schema_sql）
        cols = (["id", "project_id", "snapshot_at", "parent_id", "changed_by",
                 "change_summary"] + SNAPSHOT_FIELDS)
        vals = [sid, project_id, stamp, old["id"] if old else None,
                changed_by, summary] + snapped
        self.conn.execute(
            f"INSERT INTO snapshots({','.join(cols)}) "
            f"VALUES ({','.join('?'*len(cols))})", vals)
        self._fts_index(sid)
        record_parents(self.conn, sid, [old["id"] if old else None])
        # 联动判定只信"有效信息"：快照本体按传入字段原样落库（部分字段
        # 快照的未传列 = NULL，属调用方约定），但项目行的标题/开关不能
        # 凭部分字段判定——未传时从项目当前行继承（v3.3.2 修复的 BUG：
        # 部分字段跟进把已完结项目误标 open、标题被"项目N"兜底覆盖；
        # 若从上一快照继承会断链，因为上一快照也可能是部分的）。
        oldp = self.conn.execute(
            "SELECT status, title FROM projects WHERE id=?",
            (project_id,)).fetchone()
        st = fields.get(CFG.status_field)
        if st is None and old is not None:
            pstatus = oldp["status"]      # 未传状态：继承现开关
        else:
            pstatus = ("closed" if st in CFG.status_closed else "open")
        # 项目名 = 配置字段按序拼接（默认 厂家-客户-产品，JSON 的 name_fields 可改）
        name = "-".join(str(fields.get(f) or "")
                        for f in CFG.name_fields
                        if fields.get(f))
        if not name:
            if old is None:               # 新建且组合字段全空：兜底编号
                name = f"项目{str(project_id)[:8]}"
            else:                         # 跟进无名称信息：保持原标题
                name = oldp["title"]
        self.conn.execute(
            "UPDATE projects SET current_id=?, status=?, title=? "
            "WHERE id=?", (sid, pstatus, name, project_id))
        return sid

    # 全文索引同步（v6.14.0）：没有索引表就什么都不做
    def _fts_index(self, snapshot_id: str) -> None:
        try:
            cols = [r[0] for r in self.conn.execute(
                "SELECT name FROM pragma_table_info('snapshots_fts')")]
        except Exception:
            return
        if not cols:
            return
        sel = ", ".join(cols)
        try:
            self.conn.execute(
                f"INSERT INTO snapshots_fts(rowid, {sel}) "
                f"SELECT rowid, {sel} FROM snapshots WHERE id=?", (snapshot_id,))
        except Exception:
            pass

    def add_snapshot(self, project_id: str, changed_by: str = "",
                     change_summary: str = "",
                     _strict: bool = True, **fields: object) -> str:
        if _strict:
            # 快照是"部分更新"（没给的列沿用当前快照），所以这里只校验**给了的**
            # 字段；日期范围要拿"当前 + 本次"的合并值去比（v6.29.0）
            cleaned, errors = validate_snapshot_fields(fields)
            cur = dict(self.get_current(project_id) or {})
            errors += check_date_bounds({**cur, **cleaned})
            if errors:
                from pm_workbench.core.errors import UserError
                detail = "；".join(f"{i}) {e}" for i, e in enumerate(errors, 1))
                raise UserError(f"这组字段有 {len(errors)} 处不对（没有写库）",
                                detail, code="DB-FIELD")
            # 只保留给过的、且合法的键：不在 fields.json 里的键本来也不会落库
            fields = {k: v for k, v in cleaned.items() if k in fields}
        old = self.get_current(project_id)
        summary = change_summary or diff_summary(old, fields)
        with self.conn:
            return self._insert_snapshot(project_id, changed_by, summary,
                                         fields)

    def get_snapshots(self, project_id: str) -> list:
        return self.conn.execute(
            "SELECT * FROM snapshots WHERE project_id=? ORDER BY snapshot_at",
            (project_id,)).fetchall()

    def get_snapshot(self, snapshot_id: str) -> "sqlite3.Row | None":
        return self.conn.execute(
            "SELECT * FROM snapshots WHERE id=?", (snapshot_id,)).fetchone()

    # 该项目里的"合并快照"id 集合：父指针多于一个的那几条（v5.12.0 起由
    # db_merge 写入）。时间线与详情用它标出"这一版是合并来的"
    def merge_snapshot_ids(self, project_id: str) -> set:
        rows = self.conn.execute(
            "SELECT sp.snapshot_id FROM snapshot_parents sp "
            "JOIN snapshots s ON s.id = sp.snapshot_id "
            "WHERE s.project_id=? GROUP BY sp.snapshot_id "
            "HAVING COUNT(*) > 1", (project_id,))
        return {r[0] for r in rows}

    # 这条快照的全部父指针，按 seq 排（[0] = 第一父，与 parent_id 同值）。
    # 单父快照长度为 1；合并快照长度 2（第一父 target、第二父 source）；根为空
    def parents_of(self, snapshot_id: str) -> list:
        return [r["parent_id"] for r in self.conn.execute(
            "SELECT parent_id FROM snapshot_parents WHERE snapshot_id=? "
            "ORDER BY seq", (snapshot_id,))]

    # 沿 parent_id 从这条快照回溯到首条（含自己，自己在前）。NULL = 根，
    # 走到它为止；迁移前的老库 parent_id 全是 NULL，此时只返回自己这一条。
    # 自带 seen 环保护：坏数据（自指或环）不会死循环
    def snapshot_ancestors(self, snapshot_id: str) -> list:
        chain = []
        seen = set()
        cur = snapshot_id
        while cur and cur not in seen:
            seen.add(cur)
            row = self.get_snapshot(cur)
            if row is None:
                break
            chain.append(row)
            cur = row["parent_id"]
        return chain

    # ---------- 日历供给 ----------
    # ---------- 日历取数（v6.6.0：月份条件下推 SQL） ----------
    # 老实现把"所有在用项目的当前快照"全取回 Python 再按 YYYY-MM 前缀过滤，
    # 项目一多就线性变慢（30000 项目单月 276ms）。现在月份条件直接进 WHERE，
    # 只取当月有日期的行；三档日历（全部 / 筛选后 / 收藏夹）共用同一个入口。
    def _calendar_rows(self, year: int, month: int,
                       filters: "dict | None" = None,
                       keywords: "list | None" = None,
                       search_fields: "list | None" = None,
                       include_closed: bool = False) -> tuple:
        prefix = f"{year:04d}-{month:02d}"
        # 日历类别全配置化（v2.5.0 calendar_dates）：
        # show_calendar=false 的类别不上日历（v2.6.0 显示开关）
        date_items = [(k, f) for k, f, _l, _c in CFG.calendar_dates
                      if f and CFG.calendar_show.get(k, True)]
        if not date_items:
            return [], [], prefix
        # 有关键词但没指定字段时，按配置的搜索字段范围搜（GUI 走的就是这条）；
        # 不兜底会让"只给 keywords"的调用静默不过滤
        if keywords and not search_fields:
            search_fields = [f for f in CFG.search_fields
                             if f in SNAPSHOT_FIELDS]
        where, args = self._build_where(filters, keywords, search_fields)
        if not include_closed:
            where.append("p.status='open'")
        where.append("(" + " OR ".join(
            f"substr(cur.{f}, 1, 7) = ?" for _k, f in date_items) + ")")
        args += [prefix] * len(date_items)
        rows = self.conn.execute(
            f"""SELECT p.id AS pid, p.title,
                       {', '.join(f'cur.{f}' for _k, f in date_items)},
                       {', '.join(f'cur.{c}' for c in
                                  (x for x in CFG.name_fields
                                   if x in SNAPSHOT_FIELDS)) or 'p.id AS _x'}
                FROM projects p
                JOIN snapshots cur ON cur.id = p.current_id
                WHERE {' AND '.join(where)}""", args).fetchall()
        return rows, date_items, prefix

    # 行级月份条件只能保证"这个项目某列落在当月"，所以逐值还要按前缀筛一次：
    # 否则一个项目 2 月的开始日会因为它的 1 月跟进日把整行带进 1 月日历
    def _entries_from_rows(self, rows: list, date_items: list,
                           prefix: str) -> list[dict]:
        label_of = {k: l for k, _f, l, _c in CFG.calendar_dates}
        name_cols = [c for c in CFG.name_fields if c in SNAPSHOT_FIELDS]
        entries = []
        for r in rows:
            name = "-".join(x for x in (r[c] for c in name_cols) if x) \
                or r["title"]
            for kind, col in date_items:
                d = r[col]
                if d and d.startswith(prefix):
                    entries.append({
                        "date": d, "kind": kind,
                        "text": f"[{label_of.get(kind, kind)}] {name}",
                        "project_id": r["pid"],
                    })
        return entries

    def calendar_entries(self, year: int, month: int) -> list[dict]:
        rows, date_items, prefix = self._calendar_rows(year, month)
        return self._entries_from_rows(rows, date_items, prefix)

    # 跟随表格筛选/搜索的日历（GUI 的 filtered 模式与收藏夹模式走这里）：
    # 一条 SQL 同时套用列筛选、搜索词与月份条件，不再"先查 id 再查日历"
    def calendar_entries_filtered(self, year: int, month: int,
                                  filters: "dict | None" = None,
                                  keywords: "list | None" = None,
                                  search_fields: "list | None" = None,
                                  include_closed: bool = False) -> list[dict]:
        rows, date_items, prefix = self._calendar_rows(
            year, month, filters, keywords, search_fields, include_closed)
        return self._entries_from_rows(rows, date_items, prefix)

    def close(self) -> None:
        self.conn.close()
