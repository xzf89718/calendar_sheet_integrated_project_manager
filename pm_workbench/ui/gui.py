# -*- coding: utf-8 -*-
# 职责：`python -m pm_workbench.ui gui [--view ...]` 的转调壳——一行跳到
#   pm_workbench.entry.main()，与根目录 `python main.py` 完全等价。
# 对外入口：run_gui(argv)。
# 依赖：pm_workbench.entry（延迟 import：tkinter 重，CLI 子命令不该碰它）。
# 约束：不要在这里实现界面或参数解析。

import sys


def run_gui(argv: list[str] | None = None) -> None:
    from pm_workbench import entry
    entry.main(argv)


if __name__ == "__main__":
    run_gui(sys.argv[1:])
