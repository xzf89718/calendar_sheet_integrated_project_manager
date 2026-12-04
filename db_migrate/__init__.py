# -*- coding: utf-8 -*-
# 职责：兼容壳——真正的实现在 pm_workbench/core/db_migrate/（v5.24.0 起）。
# 对外入口：与实现同名（NeedMigration / MigrationError / CURRENT_VERSION /
#   detect_version / ensure_ready / mark_current / describe_pending / hint / plan）。
# 依赖：pm_workbench.core.db_migrate。
# 约束：只做转发，不写逻辑；S4 之后本文件删除。

from pm_workbench.core.db_migrate import *   # 公开名全量转发
