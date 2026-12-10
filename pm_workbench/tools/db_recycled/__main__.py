# -*- coding: utf-8 -*-
# 回收站命令行入口。
#
# 用法：
# python -m pm_workbench.tools.db_recycled <xxx.db>                列出回收站
# python -m pm_workbench.tools.db_recycled <xxx.db> --restore 12   恢复项目
# python -m pm_workbench.tools.db_recycled <xxx.db> --restore all  全部恢复
# python -m pm_workbench.tools.db_recycled <xxx.db> --purge 12     永久删除单个
# python -m pm_workbench.tools.db_recycled <xxx.db> --empty        清空回收站
# python -m pm_workbench.tools.db_recycled gui [--show-icon|--no-show-icon] <xxx.db>     图形界面（库路径必给）

import argparse
import sys

import pm_workbench.core.db as _db
import pm_workbench.core.db_migrate as db_migrate
from pm_workbench.core.db import Database
import pm_workbench.tools.db_recycled.recycled_core as core
import pm_workbench.core.console_io as console_io
import pm_workbench.core.errors as errors
def _resolve(db: Database, prefix: str, recycled: bool = False) -> str:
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
    console_io.enable_utf8()   # Windows 的 Git Bash 里让中文别乱码
    ap = argparse.ArgumentParser(
        prog="db_recycled", description="回收站管理（查看/恢复/彻底删除）")
    argv = list(argv) if argv is not None else sys.argv[1:]
    if argv and argv[0] == "gui":
        from pm_workbench.ui.show_icon import gui_icon_flags, splash_if_wanted
        _on, _off = gui_icon_flags(argv[1:])
        _db_args = [a for a in argv[1:] if not a.startswith("-")]
        if not _db_args:
            # v6.15.0：**打包版**（双击启动器）没带路径时用默认库——那里没人会
            # 手写 xxx.db，原来直接报错退出，看着像"打不开"。
            # 源码/命令行仍要求显式给路径：避免脚本里误操作到"当前目录那个库"。
            if getattr(sys, "frozen", False):
                import os

                from pm_workbench.core.config import BASE_DIR, CFG
                _db_args = [os.path.join(BASE_DIR, CFG.db_name)]
            else:
                print("错误：gui 需要数据库路径"
                      "（python -m pm_workbench.tools.db_recycled gui xxx.db）",
                      file=sys.stderr)
                return 2
        splash_if_wanted(_on, _off)
        db = Database(_db_args[0])
        try:
            import pm_workbench.tools.db_recycled.recycled_gui as gui
            return gui.run_gui(db, _db_args[0])
        finally:
            db.close()
    ap.add_argument("db", help="数据库文件路径，如 xxx.db")
    ap.add_argument("--restore", metavar="ID|all", help="恢复项目")
    ap.add_argument("--purge", type=str, metavar="ID", help="永久删除单个")
    ap.add_argument("--empty", action="store_true", help="清空回收站")
    ap.add_argument("--yes", action="store_true",
                    help="确认永久删除（默认只问一次；非交互必须加它）")
    from pm_workbench.ui.show_icon import add_icon_flags, tty_if_wanted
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
        # 永久删除 = 物理销毁、不可恢复（v6.29.0）：交互问一次，非交互必须 --yes。
        # 与 db_assign 的"默认只预览"同一个口径：危险动作不能靠手滑完成。
        if (args.purge is not None or args.empty) and not args.yes:
            if not sys.stdin.isatty():
                print("这是不可恢复的操作：确认请加 --yes。", file=sys.stderr)
                return 1
            what = (f"回收项目 {args.purge}" if args.purge is not None
                    else "整个回收站")
            answer = input(f"确认永久删除{what}？不可恢复 [y/N] ").strip().lower()
            if answer not in ("y", "yes"):
                print("已取消，什么都没删。")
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
    sys.exit(errors.run_main(main))
