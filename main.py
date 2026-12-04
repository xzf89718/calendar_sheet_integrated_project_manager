# -*- coding: utf-8 -*-
# 职责：老命令 `python main.py` 的入口壳——实现全在 pm_workbench/entry.py
#   （v5.24.0 起整个项目进包，可 `import pm_workbench`）。
# 对外入口：无（直接执行本文件即启动；参数原样交给 pm_workbench.entry.main）。
# 依赖：pm_workbench.entry。
# 约束：本文件只做转发，不许再写逻辑；保留它只为老快捷方式/旧文档继续可用。

from pm_workbench.entry import main

main()
