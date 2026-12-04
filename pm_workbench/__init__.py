# -*- coding: utf-8 -*-
# 职责：pm_workbench 包的入口层——真正可 import 的产品代码住在这里，
#   根目录只留兼容壳（旧命令、旧 import 路径继续可用）。
# 对外入口：包本身；子包见 core / ui / cli / tools。
# 依赖：无（子包各自声明）。
# 约束：本文件不要写实现；可安装后 `import pm_workbench` 必须成功且无副作用。
