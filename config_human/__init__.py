# -*- coding: utf-8 -*-
"""config_human：把 fields.json 读给"人"看（v5.14.0 起）。

纯 JSON 不动、`_` 键注释照旧——这个子包只解决一件事：**改错了知道错在第几行、
该怎么改**。

- 纯逻辑：[parse_core.py](parse_core.py)（位置扫描 + 语法错中文翻译）、
  [lint_core.py](lint_core.py)（规则带上行号 + 片段 + 建议）
"""
