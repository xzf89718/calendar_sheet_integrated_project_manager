# -*- coding: utf-8 -*-
# 按键分拆器命令行入口。
#
# 用法：
# python -m pm_workbench.tools.db_split <src.db> --key <键列> [--dest DIR]   执行分拆
# python -m pm_workbench.tools.db_split <src.db> --key <键列> --preview      只预览
# python -m pm_workbench.tools.db_split gui [--show-icon|--no-show-icon]                          图形界面
#
# 键列可以是字段名（city）或显示名（城市）。全量分拆（含归档）、
# 空值进"未分配.db"、目标文件已存在则拒绝执行。

import argparse
from typing import Any
import sys

import pm_workbench.core.db_migrate as db_migrate
from pm_workbench.core.db import Database
import pm_workbench.tools.db_split.split_core as core
import pm_workbench.core.console_io as console_io
def _resolve_field(name_or_label: str) -> Any:
    from pm_workbench.core.config import CFG
    cols = [c for c, _h in CFG.display_cols if c != "id"]
    if name_or_label in cols:
        return name_or_label
    for c in cols:
        if CFG.labels.get(c, c) == name_or_label:
            return c
    return None


def _cmd_preview(db: Database, field: str, label: str) -> int:
    counts = core.preview(db, field)
    if not counts:
        print("源库里没有项目。")
        return 0
    print(f"按「{label}」将拆成 {len(counts)} 个文件：")
    for k, n in counts.items():
        print(f"  {(k or '未分配')}：{n} 个项目")
    return 0


def main(argv: list[str] | None = None) -> int:
    console_io.enable_utf8()   # Windows 的 Git Bash 里让中文别乱码
    ap = argparse.ArgumentParser(
        prog="db_split", description="按某列取值把源库拆成多个库文件")
    ap.add_argument("db", nargs="?", help="源库路径，如 xxx.db")
    ap.add_argument("--key", help="键列（字段名或显示名，如 city / 城市）")
    ap.add_argument("--dest", help="输出目录")
    ap.add_argument("--preview", action="store_true", help="只预览不执行")
    argv = list(argv) if argv is not None else sys.argv[1:]
    if argv and argv[0] == "gui":
        from pm_workbench.ui.show_icon import gui_icon_flags, splash_if_wanted
        _on, _off = gui_icon_flags(argv[1:])
        splash_if_wanted(_on, _off)
        import pm_workbench.tools.db_split.split_gui as gui
        return gui.run_gui()
    from pm_workbench.ui.show_icon import add_icon_flags, tty_if_wanted
    add_icon_flags(ap)
    args = ap.parse_args(argv)
    tty_if_wanted(args.show_icon, args.no_show_icon)
    if not args.db or not args.key:
        ap.error("需要提供源库和 --key（或用 gui）")
    field = _resolve_field(args.key)
    if field is None:
        print(f"错误：库里没有「{args.key}」这一列", file=sys.stderr)
        return 1
    if args.preview:
        db = Database(args.db)
        try:
            return _cmd_preview(db, field, args.key)
        finally:
            db.close()
    if not args.dest:
        ap.error("需要 --dest 输出目录（或 --preview 只预览）")

    db = Database(args.db)
    try:
        try:
            result = core.split_by_key(db, args.dest, field)
        except FileExistsError as e:
            print(f"已存在，拒绝执行：{e}", file=sys.stderr)
            return 1
    finally:
        db.close()
    for fname, (n_p, n_s) in result.items():
        print(f"{fname}：{n_p} 项目 / {n_s} 快照")
    print(f"完成：{len(result)} 个文件 → {args.dest}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except db_migrate.NeedMigration as e:
        # v5.20.0：本模块只提示、不迁移——告诉用户去哪儿升级，库一个字节不动
        print(db_migrate.hint(e), file=sys.stderr)
        sys.exit(1)
    except db_migrate.MigrationError as e:
        print(f"数据库升级失败：{e}", file=sys.stderr)
        sys.exit(1)
