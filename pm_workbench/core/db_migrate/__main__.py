# -*- coding: utf-8 -*-
"""db_migrate 命令行入口（v5.20.0）：唯一的迁移入口。

用法：
    python -m pm_workbench.core.db_migrate status  <库>            只读：现在第几版、要升哪几步
    python -m pm_workbench.core.db_migrate upgrade <库> [--dry-run] [--keep N] [--yes]

设计（用户定）：主程序与各子模块开库时**只提示不迁移**，真正改结构只在这里。
`status` 与 `--dry-run` 都只读——库文件一个字节都不动；`upgrade` 先备份再动手。

退出码：0 成功 / 1 业务错误（库不存在、版本比程序新、迁移失败） / 2 参数错误。
"""

import argparse
import os
import sqlite3
import sys

from pm_workbench.core import console_io
from pm_workbench.core import db_migrate
import pm_workbench.core.errors as errors


def _open_readonly(path: str) -> sqlite3.Connection:
    if not os.path.exists(path):
        raise db_migrate.MigrationError(f"库文件不存在：{path}")
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


# 列级差异（缺列/多余列）：status 与 upgrade 都要看，所以单独抽出来。
# db 模块是懒导入——它在 import 时就要 db_migrate，顶层互相导入会成环。
def _column_state(path: str, conn: sqlite3.Connection) -> tuple:
    from pm_workbench.core import config
    from pm_workbench.core import db as db_mod
    ctx = {
        "fields_with_types": [(f["name"], f["type"])
                              for f in config.CFG.fields],
        "sql_types": db_mod.SQL_TYPES,
        "base_columns": db_mod.BASE_SNAPSHOT_COLUMNS,
    }
    return (db_migrate.missing_columns(conn, ctx),
            db_migrate.extra_columns(conn, ctx))


def cmd_status(args: argparse.Namespace) -> int:
    conn = _open_readonly(args.db)
    try:
        version = db_migrate.detect_version(conn)
        todo = (db_migrate.describe_pending(conn)
                if version <= db_migrate.CURRENT_VERSION else [])
        gaps, extras = _column_state(args.db, conn)
        # 全文索引列与配置对账：索引列在建表那刻固定，改配置不会自动生效。
        # 必须在关连接之前读（连接一关 PRAGMA 就抛 ProgrammingError）。
        try:
            fts_have, fts_want, fts_need = db_migrate.fts_plan(conn)
            fts_cov = db_migrate.fts_coverage(conn)
        except sqlite3.DatabaseError:
            fts_have, fts_want, fts_need = None, [], False
            fts_cov = None
    finally:
        conn.close()
    print(f"库：{args.db}")
    print(f"当前结构版本：v{version}（程序支持到 v{db_migrate.CURRENT_VERSION}）")
    if version > db_migrate.CURRENT_VERSION:
        print(f"这个库比当前程序新（v{version} > v{db_migrate.CURRENT_VERSION}），"
              f"请升级程序再打开。", file=sys.stderr)
        return 1
    if fts_want and fts_need:
        print("全文索引列与配置不一致："
              + ("库里 " + "、".join(fts_have) if fts_have
                 else "库里没有索引表")
              + "，配置要 " + "、".join(fts_want)
              + f"（重建：python -m pm_workbench.core.db_migrate "
                f'reindex "{args.db}"）')
    elif fts_have and not fts_want:
        print("配置关掉了全文索引（search.fts = false），但库里还留着索引表"
              "（只占体积，搜索不再用它）。")
    # 列对了还不够：索引里可能缺行（历史版本里 db_copy / db_append / 恢复
    # 是裸写快照、不写索引；v6.19.2 起已在收尾补 rebuild）
    if (fts_cov and not fts_cov["no_index"] and not fts_cov["unsupported"]
            and not fts_cov["ok"]):
        print(f"全文索引缺行：索引 {fts_cov['indexed']} 条 / 应有 "
              f"{fts_cov['content']} 条（补：python -m "
              f"pm_workbench.core.db_migrate reindex \"{args.db}\"）")
    if gaps:
        print(f"缺 {len(gaps)} 个字段列（当前 fields.json 要求）："
              f"{'、'.join(f for _t, f, _s in gaps)}")
    if extras:
        print(f"有配置已不再使用的列（可能是字段改名，旧数据还在里面）："
              f"{'、'.join(extras)}")
    if not todo and not gaps:
        print("已经是最新结构，不需要迁移。")
        return 0
    if not todo:
        print("")
        print("补齐这些列：")
        print(f'  python -m pm_workbench.core.db_migrate upgrade "{args.db}"')
        return 0
    print(f"需要升 {len(todo)} 步（会先备份原库）：")
    for line in todo:
        print(f"  · {line}")
    print("")
    print(f'执行迁移：python -m pm_workbench.core.db_migrate upgrade "{args.db}"')
    return 0


def cmd_reindex(args: argparse.Namespace) -> int:
    if not os.path.exists(args.db):
        print(f"库文件不存在：{args.db}", file=sys.stderr)
        return 1
    conn = sqlite3.connect(args.db)
    try:
        from pm_workbench.core.config import CFG
        if not getattr(CFG, "fts_enabled", True):
            print("fields.json 里 search.fts = false，本来就不建索引；"
                  "要建索引先把 search.fts 改成 true。", file=sys.stderr)
            return 1
        try:
            have, want, need = db_migrate.fts_plan(conn)
            cov = db_migrate.fts_coverage(conn)
        except sqlite3.DatabaseError as e:
            print(f"读不了这个库：{e}", file=sys.stderr)
            return 1
        print(f"库：{args.db}")
        print("当前索引列：" + ("、".join(have) if have else "（没有索引表）"))
        print("配置要建的列：" + ("、".join(want) if want else "（一个也没有）"))
        if not want:
            print("按 fields.json 找不到可索引的列（search.fts_fields 或 "
                  "text/longtext 字段），先改配置。", file=sys.stderr)
            return 1
        missing = 0
        if not need and not cov["unsupported"] and not cov["ok"]:
            missing = cov["content"] - cov["indexed"]
            print(f"索引缺行：索引 {cov['indexed']} 条 / 应有 "
                  f"{cov['content']} 条（复制 / 追加 / 恢复进来的项目搜不到）")
        if not need and not missing:
            if cov["unsupported"]:
                print("索引列与配置一致（这个 SQLite 没编 fts5vocab，"
                      "查不了行数覆盖率）。")
            else:
                print(f"索引列与配置一致，覆盖 {cov['indexed']}/"
                      f"{cov['content']} 行，不用重建。")
            return 0
        if args.dry_run:
            print("")
            print("（--dry-run：只看不跑，索引没有改动）")
            return 0
        print("")
        print("重建会先删掉旧索引表，再按配置建回来并回填（快照数据不动）。")
        if not args.yes and sys.stdin.isatty():
            answer = input("确认重建？[y/N] ").strip().lower()
            if answer not in ("y", "yes"):
                print("已取消，索引没有改动。")
                return 1
        result = db_migrate.rebuild_fts(conn)
        print(f"索引已重建：{result['rows']} 行，列 = "
              f"{'、'.join(result['want'])}")
        return 0
    finally:
        conn.close()


def cmd_upgrade(args: argparse.Namespace) -> int:
    if not os.path.exists(args.db):
        print(f"库文件不存在：{args.db}", file=sys.stderr)
        return 1
    # 先只读探一遍：要么报"不需要"，要么让人看到要升哪几步 / 补哪些列
    conn = _open_readonly(args.db)
    try:
        version = db_migrate.detect_version(conn)
        todo = db_migrate.describe_pending(conn)
        gaps, extras = _column_state(args.db, conn)
    finally:
        conn.close()
    if version > db_migrate.CURRENT_VERSION:
        print(f"这个库的结构版本是 {version}，比当前程序支持的 "
              f"{db_migrate.CURRENT_VERSION} 更新；请升级程序再打开。",
              file=sys.stderr)
        return 1
    if gaps:
        print(f"缺 {len(gaps)} 个字段列（当前 fields.json 要求）："
              f"{'、'.join(f for _t, f, _s in gaps)}")
    if extras:
        print(f"有配置已不再使用的列（可能是字段改名，旧数据还在里面）："
              f"{'、'.join(extras)}（本工具不自动搬数据）")
    if not todo and not gaps:
        print("已经是最新结构，不需要迁移。")
        return 0
    if todo:
        print(f"将要升级：v{version} → v{db_migrate.CURRENT_VERSION}")
        for line in todo:
            print(f"  · {line}")
    if args.dry_run:
        print("")
        print("（--dry-run：只看不跑，库文件没有改动）")
        return 0
    if not args.yes and sys.stdin.isatty():
        answer = input("确认执行？会先自动备份原库。[y/N] ").strip().lower()
        if answer not in ("y", "yes"):
            print("已取消，库文件没有改动。")
            return 1
    # 建库连接时允许迁移：这是唯一合法入口
    from pm_workbench.core import db as _db
    database = _db.Database(args.db, migrate=True)
    try:
        database.close()
    except Exception as e:                       # 迁移失败：引擎已回滚并报备份路径
        print(f"迁移失败：{e}", file=sys.stderr)
        return 1
    print(f"迁移完成：现在结构版本 v{db_migrate.CURRENT_VERSION}")
    if args.keep:
        print(f"（备份保留份数：{args.keep}；其余旧备份请手工清理）")
    return 0

def _build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="db_migrate",
        description="数据库结构迁移工具（唯一会改结构的地方；其余入口只提示）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("status", help="只读查看当前版本与待迁移步骤")
    p.add_argument("db", help="库文件路径")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("upgrade", help="执行迁移（先备份；失败自动回滚）")
    p.add_argument("db", help="库文件路径")
    p.add_argument("--dry-run", dest="dry_run", action="store_true",
                   help="只看会跑哪几步，不动库")
    p.add_argument("--yes", action="store_true",
                   help="不问确认直接执行（脚本/批处理用）")
    p.add_argument("--keep", type=int, default=0,
                   help="提示保留多少份备份（暂不自动删除，仅提示）")
    p.set_defaults(func=cmd_upgrade)

    p = sub.add_parser("reindex",
                       help="按 fields.json 重建全文索引（改了 search.fts_fields 才需要）")
    p.add_argument("db", help="库文件路径")
    p.add_argument("--dry-run", dest="dry_run", action="store_true",
                   help="只看索引列对不对得上，不动索引")
    p.add_argument("--yes", action="store_true",
                   help="不问确认直接重建（脚本/批处理用）")
    p.set_defaults(func=cmd_reindex)
    return ap


def main(argv: "list[str] | None" = None) -> int:
    console_io.enable_utf8()    # Windows 的 Git Bash 里让中文别乱码
    args = _build_parser().parse_args(argv)
    try:
        return args.func(args)
    except db_migrate.MigrationError as e:
        print(f"迁移失败：{e}", file=sys.stderr)
        return 1
    except sqlite3.DatabaseError as e:
        print(f"读不了这个库：{e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(errors.run_main(main))
