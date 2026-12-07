# -*- coding: utf-8 -*-
# 职责：在 dist/ 里生成"双击即开对应工具"的启动器（Windows .cmd；POSIX .sh）。
#   打包后不必记参数，双击某个 .cmd 就是对应的图形界面。
# 对外入口：main()（`python scripts/make_launchers.py [dist目录]`）。
# 依赖：标准库；只写文件，不执行。
# 约束：.cmd 内容保持纯 ASCII（中文只出现在文件名与说明里，避免控制台编码坑）。
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 文件名 -> (工具参数, 中文说明)
TARGETS = [
    ("0-Workbench", "gui", "主窗口"),
    ("1-CopyDB", "db_copy gui", "复制库（A/B 对照）"),
    ("2-AppendDB", "db_append gui", "多库追加"),
    ("3-SplitDB", "db_split gui", "按键分拆"),
    ("4-AssignDB", "db_assign gui", "批量赋值"),
    ("5-MergeDB", "db_merge gui", "跨库合并"),
    ("6-Recycled", "db_recycled gui", "回收站"),
    ("7-WeekReport", "weekreport_clean gui", "周报清洗"),
    ("8-QuickConfig", "quick_config gui", "配置编辑器"),
    ("9-Mail", "mail gui", "邮件设置与流水账"),
]

CMD = """@echo off
rem pm_workbench launcher: {args}
cd /d "%~dp0"
start "" "%~dp0pm_workbench.exe" {args}
"""

SH = """#!/bin/sh
# pm_workbench launcher: {args}
cd "$(dirname "$0")" || exit 1
if [ -x ./pm_workbench ]; then exec ./pm_workbench {args} "$@"; fi
exec ./pm_workbench.exe {args} "$@"
"""

README = """pm_workbench v{ver} —— 双击即用

{lines}

说明：
- 每个启动器对应一个工具，双击即开图形界面，不用记参数。
- 同名工具也可以从命令行调：pm_workbench.exe db_copy --help
- 数据（sales_pm.db）与 fields.json 放在同一个目录；首次启动自动建库。
"""


def _version() -> str:
    import re
    with open(os.path.join(ROOT, "pyproject.toml"), encoding="utf-8") as f:
        m = re.search(r'^version = "([0-9.]+)"', f.read(), re.M)
    return m.group(1) if m else "?"


def main(argv: "list | None" = None) -> int:
    args = list(argv) if argv is not None else sys.argv[1:]
    dist = args[0] if args else os.path.join(ROOT, "dist")
    if not os.path.isdir(dist):
        print(f"dist 不存在，先跑 build_exe：{dist}")
        return 1
    win = os.name == "nt"
    lines = []
    for name, tool, desc in TARGETS:
        path = os.path.join(dist, name + (".cmd" if win else ".sh"))
        body = (CMD if win else SH).format(args=tool)
        with open(path, "w", encoding="ascii", newline="\r\n" if win else "\n") as f:
            f.write(body)
        if not win:
            os.chmod(path, 0o755)
        lines.append(f"  {name:<16} {desc}")
    note = os.path.join(dist, "启动说明.txt")
    with open(note, "w", encoding="utf-8", newline="\r\n") as f:
        f.write(README.format(ver=_version(), lines="\n".join(lines)))
    print(f"已在 {dist} 生成 {len(TARGETS)} 个启动器 + 启动说明.txt")
    return 0


if __name__ == "__main__":
    sys.exit(main())
