# -*- coding: utf-8 -*-
# 职责：核心层——配置（config / config_rules / parse_core）、数据（db /
#   db_migrate）、进出（importer / exporter）、通知（notifier）、终端编码
#   （console_io）。这一层不 import tkinter。
# 对外入口：各模块本身；调用方按 `from pm_workbench.core import db` 这种绝对路径引。
# 依赖：openpyxl（只有 exporter 用）。
# 约束：核心层不许反向依赖 ui / cli / tools。
