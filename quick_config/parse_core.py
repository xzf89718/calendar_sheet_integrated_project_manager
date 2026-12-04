# -*- coding: utf-8 -*-
# 职责：兼容壳——真正的实现在 pm_workbench/core/parse_core.py（v5.24.0 起）。
#   读 fields.json 的文本解析与"错在第几行"定位，被 config 与 quick_config 共用。
# 对外入口：与实现同名（load_text / line_of / ConfigSyntaxError）。
# 依赖：pm_workbench.core.parse_core。
# 约束：只做转发，不写逻辑；S4 之后本文件删除。

from pm_workbench.core.parse_core import *   # 公开名全量转发
