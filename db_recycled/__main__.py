# -*- coding: utf-8 -*-
# 回收站命令行入口。
#
# 用法：
# python -m db_recycled <xxx.db>                列出回收站
# python -m db_recycled <xxx.db> --restore 12   恢复项目
# python -m db_recycled <xxx.db> --restore all  全部恢复
# python -m db_recycled <xxx.db> --purge 12     永久删除单个
# python -m db_recycled <xxx.db> --empty        清空回收站
# python -m db_recycled gui [--show-icon|--no-show-icon] <xxx.db>     图形界面（库路径必给）

import argparse
import sys

import db as _db
import db_migrate
from db import Database
import db_recycled.recycled_core as core


def _resolve(db: Database, prefix: str, recycled: bool = False) -> str:
    """把"id 或其前缀"解析成完整 id（回收站表按需查）。

    v5.2.0：CLI 允许只写前 8 位。前缀必须唯一，命中多个就列候选。

    :param db: 数据库连接。
    :type db: Database
    :param prefix: 完整 id 或前缀。
    :type prefix: str
    :param recycled: True 时在 recycled_projects 里找。
    :type recycled: bool
    :return: 完整 id。
    :rtype: str
    :raises ValueError: 找不到或前缀命中多个。
    """
    table = "recycled_projects" if recycled else "projects"
    text = str(prefix).strip()
    rows = [r["id"] for r in db.conn.execute(
        f"SELECT id FROM {table} WHERE id LIKE ?", (text + "%",))]
    if len(rows) == 1:
        return rows[0]
    if not rows:
        raise ValueError(f"找不到以 {text} 开头的项目")
    cands = "、".join(_db.short_id(r) for r in rows[:5])
    raise ValueError(f"前缀 {text} 命中 {len(rows)} 个，请写长一点：{cands}")


def _cmd_list(db: Database) -> None:
    rows = core.list_recycled(db)
    if not rows:
        print("回收站是空的。")
        return
    print(f"{'id':>4}  {'项目名':<30} {'回收时间':<20} 快照数")
    for pid, title, at, cnt in rows:
        print(f"{pid:>4}  {title:<30} {at:<20} {cnt}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="db_recycled", description="回收站管理（查看/恢复/彻底删除）")
    argv = list(argv) if argv is not None else sys.argv[1:]
    if argv and argv[0] == "gui":
        from show_icon import gui_icon_flags, splash_if_wanted
        _on, _off = gui_icon_flags(argv[1:])
        _db_args = [a for a in argv[1:] if not a.startswith("-")]
        if not _db_args:
            print("错误：gui 需要数据库路径"
                  "（python -m db_recycled gui xxx.db）", file=sys.stderr)
            return 2
        splash_if_wanted(_on, _off)
        db = Database(_db_args[0])
        try:
            import db_recycled.recycled_gui as gui
            return gui.run_gui(db, _db_args[0])
        finally:
            db.close()
    ap.add_argument("db", help="数据库文件路径，如 xxx.db")
    ap.add_argument("--restore", metavar="ID|all", help="恢复项目")
    ap.add_argument("--purge", type=str, metavar="ID", help="永久删除单个")
    ap.add_argument("--empty", action="store_true", help="清空回收站")
    from show_icon import add_icon_flags, tty_if_wanted
    add_icon_flags(ap)
    args = ap.parse_args(argv)
    tty_if_wanted(args.show_icon, args.no_show_icon)

    db = Database(args.db)
    try:
        if args.restore:
            if args.restore == "all":
                rows = core.list_recycled(db)
                for pid, _t, _a, _c in rows:
                    nid, changed = core.restore_project(db, pid)
                    print(f"已恢复 {pid}" +
                          (f"（新 id={nid}）" if changed else ""))
                print(f"共恢复 {len(rows)} 个项目。")
            else:
                nid, changed = core.restore_project(
                    db, _resolve(db, args.restore, recycled=True))
                print(f"已恢复 {nid}" +
                      (f"（原 id={args.restore} 被占用，换了新 id）"
                       if changed else ""))
            return 0
        if args.purge is not None:
            core.purge_project(db, _resolve(db, args.purge, recycled=True))
            print(f"已永久删除回收项目 {args.purge}。")
            return 0
        if args.empty:
            core.empty_recycle(db)
            print("回收站已清空（全部永久删除）。")
            return 0
        _cmd_list(db)
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except db_migrate.MigrationError as e:
        # v5.3.0：库升级失败不许带病运行——打中文原因（含备份路径）后退出码 1
        print(f"数据库升级失败：{e}", file=sys.stderr)
        sys.exit(1)
