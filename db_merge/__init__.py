# -*- coding: utf-8 -*-
"""跨库合并（v5.4.0）：target 权威、source 被覆盖，两阶段「计划 -> 审批 -> 执行」。

- 纯逻辑：`merge_core`（plan / review / approve / apply）
- 图形界面：`merge_gui`（python -m db_merge gui）
- 命令行：`python -m db_merge plan|review|approve|apply`
"""

from .merge_core import (MergeError, apply_plan, approve_plan, build_plan,
                         load_plan, render_review, save_plan, write_plan)

__all__ = ["MergeError", "apply_plan", "approve_plan", "build_plan",
           "load_plan", "render_review", "save_plan", "write_plan"]
