# -*- coding: utf-8 -*-
"""quick_config 命令行入口（v5.16.0）。

用法：
    python -m pm_workbench.tools.quick_config check [--path 文件] [--db 库]
    python -m pm_workbench.tools.quick_config explain <键或字段名>
    python -m pm_workbench.tools.quick_config gui   [--path 文件]      图形界面（只改值）
    python -m pm_workbench.tools.quick_config init  [--out 文件] [--force]

`check`：校验 fields.json；报错一律"中文 + 第几行 + 出错片段 + 怎么改"。
`check --db`：顺带做库列兼容性预检——把 fields.json 的字段与库里已有的列对一遍，
    提示"新增 N 个字段，首次启动会自动补列"这类信息（**只读，不建库不迁移**）。
`explain`：某个键 / 字段是干什么的、能填什么。

退出码：0 成功 / 1 业务错误（校验没过、找不到键）/ 2 参数错误。
"""

import argparse
import os
import sqlite3
import sys

from pm_workbench.tools.quick_config import edit_core, init_core, lint_core
import pm_workbench.core.console_io as console_io
import pm_workbench.core.errors as errors
# 库里的快照表除了业务字段还有这些自有列，不参与"字段 vs 列"的比对
_SYS_COLS = {"id", "project_id", "snapshot_at", "parent_id", "changed_by",
             "change_summary"}


# 默认配置走统一锚定（config.resolve_base_dir）：PW_HOME → 当前目录有
# fields.json 就用它 → 冻结 = exe 目录 / 源码 = 仓库根。
# v6.3.1 之前这里是"包往上两级"，于是单字命令在数据目录里跑会去读
# pm_workbench/cli/fields.json——那是错的。
def _default_config() -> str:
    from pm_workbench.core.config import resolve_base_dir
    return os.path.join(resolve_base_dir(), "fields.json")


# 读库结构：只读打开，绝不建表、绝不迁移
def _db_columns(path: str) -> list:
    if not os.path.exists(path):
        raise ValueError(f"库文件不存在：{path}")
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        has = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' "
                           "AND name='snapshots'").fetchone()
        if not has:
            raise ValueError(f"这个库还没有 snapshots 表（空库？）：{path}")
        return [r[1] for r in conn.execute("PRAGMA table_info(snapshots)")]
    finally:
        conn.close()


# 全文索引表实际索引了哪些列；None = 库里没有索引表
def _fts_columns(path: str) -> "list | None":
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        row = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' "
                           "AND name='snapshots_fts'").fetchone()
        if row is None:
            return None
        return [r[1] for r in conn.execute("PRAGMA table_info('snapshots_fts')")]
    finally:
        conn.close()


# 字段 vs 列：告诉客户首次启动会发生什么，不做任何修改
def _precheck(data: dict, db_path: str) -> list:
    names = [f["name"] for f in data.get("fields", [])
             if isinstance(f, dict) and f.get("name")]
    cols = _db_columns(db_path)
    missing = [n for n in names if n not in cols]
    extra = [c for c in cols if c not in _SYS_COLS and c not in names]
    out = []
    if missing:
        out.append(f"库里的 snapshots 表缺 {len(missing)} 个字段对应的列："
                   f"{'、'.join(missing)}")
        out.append("  这些列会在下次启动时自动补上（旧数据保持原样，新列为空）")
    if extra:
        out.append(f"库里有 {len(extra)} 个列在 fields.json 里已不存在："
                   f"{'、'.join(extra)}")
        out.append("  SQLite 不支持删列：这些列会留着但不再被使用，不影响读写")
    if not out:
        out.append("库结构与 fields.json 一致：字段全部有对应列")
    return out


# 全文索引列与配置对账（v6.19.0）：索引列在建表那刻固定，改
# search.fts_fields 不会自动生效——只能 db_migrate reindex。
def _precheck_fts(data: dict, db_path: str) -> list:
    sec = data.get("search") or {}
    fts_on = bool(sec.get("fts", True))
    long_fields = [f["name"] for f in data.get("fields", [])
                   if isinstance(f, dict)
                   and f.get("type") in ("text", "longtext")]
    want = [str(x) for x in (sec.get("fts_fields") or long_fields)]
    have = _fts_columns(db_path)
    if not fts_on:
        if have is not None:
            return ["配置里 search.fts = false，但库里还留着全文索引表（"
                    + "、".join(have) + "）：搜索不再用它，只是占体积"]
        return []
    if have is None:
        return ["库里还没有全文索引表（配置 search.fts = true）："
                "db_migrate upgrade 建不了（已是最新结构），用 "
                "db_migrate reindex 建索引"]
    if list(have) != want:
        return ["全文索引列与配置不一致：库里 " + "、".join(have)
                + "，配置要 " + "、".join(want),
                "  改配置不会自动重建索引；跑 db_migrate reindex 对账"]
    return ["全文索引列与配置一致：" + "、".join(want)]


# v6.17.0：configcheck 的一部分——开关项是否还是最新默认值（只提示，不擅自改）
def _report_outdated(args: argparse.Namespace) -> None:
    from pm_workbench.tools.quick_config import upgrade_core
    import json as _json
    path = getattr(args, "path", None)
    from pm_workbench.core.config import BASE_DIR
    import os
    target = path or os.path.join(BASE_DIR, "fields.json")
    from pm_workbench.tools.quick_config import lint_core as _lint
    data, loaded = _lint.load(target)          # 统一读取入口
    if data is None:
        return
    stale = upgrade_core.audit(data)
    if not stale:
        return
    print()
    print(f"提示：{len(stale)} 项开关配置不是最新默认值（不影响运行，"
          "想统一就 quick_config upgrade）")
    for line in stale[:8]:
        print("  · " + line)


def cmd_check(args: argparse.Namespace) -> int:
    path = args.path or _default_config()
    if not os.path.exists(path):
        print(f"配置校验未通过：读不到文件\n  {path}", file=sys.stderr)
        return 1
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError as e:
        print(f"配置校验未通过：读不到文件\n  {path}\n  {e}", file=sys.stderr)
        return 1
    result = lint_core.check_text(text, path)
    print(lint_core.render_report(result, text))
    if not result["ok"]:
        return 1
    if args.db:
        try:
            for line in _precheck(result["data"], args.db):
                print(f"库预检：{line}")
            for line in _precheck_fts(result["data"], args.db):
                print(f"库预检：{line}")
        except (ValueError, sqlite3.DatabaseError) as e:
            print(f"库预检失败：{e}", file=sys.stderr)
            return 1
    return 0


def cmd_explain(args: argparse.Namespace) -> int:
    path = args.path or _default_config()
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError as e:
        print(f"读不到配置文件：{path}\n  {e}", file=sys.stderr)
        return 1
    result = lint_core.check_text(text, path)
    if result["data"] is None:
        print("配置文件本身有语法错，先跑 check 修好再看 explain：",
              file=sys.stderr)
        print(str(result["issues"][0]["message"]), file=sys.stderr)
        return 1
    data = result["data"]
    key = args.key
    lines = text.splitlines()

    for i, f in enumerate(data.get("fields", [])):
        if isinstance(f, dict) and f.get("name") == key:
            line = lint_core.parse_core.line_of(
                lint_core.parse_core.scan_positions(text), f"fields[{i}].name")
            print(f"字段 {key}（{f.get('label', key)}）"
                  + (f"，第 {line} 行" if line else ""))
            print(f"  type：{f.get('type')}")
            for extra in ("choices", "default", "min", "max", "max_lines"):
                if extra in f:
                    print(f"  {extra}：{f[extra]}")
            note = data.get(f"_{key}说明")
            if note:
                print(f"  说明：{note}")
            return 0

    if key in data:
        line = lint_core.parse_core.line_of(
            lint_core.parse_core.scan_positions(text), key)
        print(f"顶层键 {key}" + (f"，第 {line} 行" if line else ""))
        print(f"  当前值：{data[key]!r}")
        note = data.get(f"_{key}说明")
        if note:
            print(f"  说明：{note}")
        else:
            print("  说明：（这一项没有写 _%s说明，需要的话可以在 JSON 里补一条）"
                  % key)
        return 0

    # 支持 "ui.io" 这种点号路径
    node: object = data
    for part in key.split("."):
        if isinstance(node, dict) and part in node:
            node = node[part]
        else:
            node = None
            break
    if node is not None:
        print(f"{key} 当前值：{node!r}")
        return 0

    print(f"配置里找不到「{key}」。可查的对象：", file=sys.stderr)
    print("  字段名：" + "、".join(
        f["name"] for f in data.get("fields", [])
        if isinstance(f, dict) and f.get("name")), file=sys.stderr)
    print("  顶层键：" + "、".join(k for k in data if not k.startswith("_")),
          file=sys.stderr)
    return 1


def cmd_gui(args: argparse.Namespace) -> int:
    path = args.path or _default_config()
    if not os.path.exists(path):
        print(f"读不到配置文件：{path}", file=sys.stderr)
        return 1
    try:
        from pm_workbench.tools.quick_config import edit_gui
    except ImportError as e:              # 无 tkinter 的精简环境
        print(f"打不开图形界面（缺 tkinter）：{e}", file=sys.stderr)
        return 1
    try:
        return edit_gui.run_editor(path)
    except Exception as e:                # TclError 等：别把 traceback 甩给客户
        print(f"图形界面打不开：{e}", file=sys.stderr)
        print("（没有桌面环境时只能用 check / explain 两条命令）", file=sys.stderr)
        return 1


def cmd_init(args: argparse.Namespace) -> int:
    from pm_workbench.core.config import resolve_base_dir
    out = args.out or os.path.join(resolve_base_dir(),
                                   init_core.TEMPLATE_NAME)
    try:
        path, lines = init_core.write_template(out, force=args.force)
    except FileExistsError as e:
        print(str(e), file=sys.stderr)
        return 1
    except (OSError, ValueError) as e:
        print(f"生成模板失败：{e}", file=sys.stderr)
        return 1
    print(f"已生成配置模板：{path}（{lines} 行）")
    print("下一步：改成你的产品名与字段，然后跑 "
          "`python -m pm_workbench.tools.quick_config check --path %s` 自检。" % path)
    return 0


def _build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="quick_config",
        description="把 fields.json 读给人听：校验报错带行号、字段能查说明")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("check", help="校验配置（可顺带做库列预检）")
    p.add_argument("--path", help="要校验的配置文件（默认程序目录下的 fields.json）")
    p.add_argument("--db", help="顺带预检这个库：字段与列是否对得上（只读）")
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("explain", help="解释某个字段或顶层键")
    p.add_argument("key", help="字段名（如 city）或顶层键（如 ui.io）")
    p.add_argument("--path", help="配置文件（默认程序目录下的 fields.json）")
    p.set_defaults(func=cmd_explain)

    p = sub.add_parser("gui", help="图形界面：只改值，保存前校验并备份")
    p.add_argument("--path", help="配置文件（默认程序目录下的 fields.json）")
    p.set_defaults(func=cmd_gui)

    p = sub.add_parser("init", help="生成一份新的配置模板（template_fields.json）")
    p.add_argument("--out", help="输出路径（默认程序目录下 template_fields.json）")
    p.add_argument("--force", action="store_true", help="覆盖已存在的文件")
    p.set_defaults(func=cmd_init)

    up = sub.add_parser("upgrade",
                        help="给已有配置补全缺的段落（只加不改，先备份）")
    up.add_argument("--path", help="配置文件（默认程序目录下的 fields.json）")
    up.add_argument("--dry-run", dest="dry_run", action="store_true",
                    help="只打印会补哪些段落，不写盘")
    up.add_argument("--note-field", dest="note_field", default=None,
                    help='指定「跟进记录」用哪一列（认不出时用它，别让工具乱猜）')
    up.add_argument("--diff", dest="diff", action="store_true",
                    help="打印逐键对比报告（升级前后差异），不写盘")
    up.set_defaults(func=cmd_upgrade)
    return ap


def cmd_upgrade(args: argparse.Namespace) -> int:
    from pm_workbench.tools.quick_config import upgrade_core
    if getattr(args, "diff", False):
        import json as _json
        import os as _os
        from pm_workbench.core.config import BASE_DIR
        src = args.path or _os.path.join(BASE_DIR, "fields.json")
        with open(src, encoding="utf-8") as f:
            old = _json.load(f)
        new_data, lines = upgrade_core.plan(old, getattr(args, "note_field", None))
        print(f"配置：{src}")
        for line in lines:
            print("  " + line)
        print()
        print(upgrade_core.render_diff(upgrade_core.diff(old, new_data)))
        return 0
    target, lines = upgrade_core.upgrade_file(
        args.path, args.dry_run, getattr(args, "note_field", None))
    print(f"配置：{target}")
    for line in lines:
        print("  " + line)
    return 0


def main(argv: "list[str] | None" = None) -> int:
    console_io.enable_utf8()   # Windows 的 Git Bash 里让中文别乱码
    raw = list(sys.argv[1:] if argv is None else argv)
    ap = _build_parser()
    # 没写子命令就打印用法并退出 2：终端里敲 `quick_config` 不该毫无交代地弹个窗口。
    # 要图形界面得自己写 gui（双击启动器 .cmd/.lnk 里已经带了这个参数）。
    if not raw:
        ap.print_help()
        print()
        print("图形界面：quick_config gui")
        return 2
    args = ap.parse_args(raw)
    try:
        return args.func(args)
    except BrokenPipeError:            # 管道被提前关闭，不算错
        return 0


if __name__ == "__main__":
    sys.exit(errors.run_main(main))
