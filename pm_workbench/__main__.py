# -*- coding: utf-8 -*-
# 职责：`python -m pm_workbench` 的入口——等价于 `python main.py`（GUI 主程序）。
# 对外入口：无（执行即启动）。
# 依赖：pm_workbench.entry。
# 约束：只做转调，不写逻辑。

from pm_workbench.entry import main

if __name__ == "__main__":
    main()
