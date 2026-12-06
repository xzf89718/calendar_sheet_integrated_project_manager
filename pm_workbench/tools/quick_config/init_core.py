# -*- coding: utf-8 -*-
# 职责：`quick_config init`——生成一份新的配置模板（template_fields.json），
#   带 `_` 说明键，能直接通过校验，作为"换一个产品"的起点。
# 对外入口：build_template()、write_template()。
# 依赖：quick_config.lint_core（写完前先自检）。
# 约束：默认不覆盖已有文件（要 --force 才覆盖）；生成的模板必须能过校验，
#   过不了就报错并且不落盘。

import json
import os

from pm_workbench.tools.quick_config import lint_core

TEMPLATE_NAME = "template_fields.json"


# 模板内容：最小可用的一份——一个文本列、一个日期列、一个状态列，
# 四个法定日历类别齐全；其余段用 `_` 键写清怎么改。
def build_template() -> dict:
    return {
        "product_name": "我的项目管理",
        "db_name": "my_projects.db",
        "_product_name说明": "窗口标题与通知署名，改成你的产品名。",
        "_db_name说明": "数据库文件名；首启会在程序目录建这个文件。",
        "name_fields": ["customer", "product"],
        "_name_fields说明": "项目名由哪几列按序拼接（空值跳过）。",
        "fields": [
            {"name": "customer", "label": "客户", "type": "text"},
            {"name": "product", "label": "产品", "type": "text"},
            {"name": "amount", "label": "金额", "type": "float"},
            {"name": "start_date", "label": "开始日期", "type": "date",
             "default": "2026-01-01"},
            {"name": "followup_note", "label": "跟进记录", "type": "text"},
            {"name": "status", "label": "状态", "type": "status",
             "choices": ["进行中", "赢单", "输单"]},
            {"name": "note", "label": "备注", "type": "text"},
        ],
        "_fields说明": "每个字段：name（英文标识，建列用，别随便改）、"
                       "label（界面显示名，随便改）、"
                       "type（date/int/float/text/choice/status）。"
                       "注意：说明键要写在对象里，不能塞进 fields 数组当元素。",
        "status_closed": ["赢单", "输单"],
        "_status_closed说明": "哪些状态值算已关闭（归档联动用它）。",
        "calendar_dates": [
            {"key": "start", "field": "start_date", "label": "开始",
             "color": "#2e7d32"},
            {"key": "followup", "field": "start_date", "label": "跟进",
             "color": "#1565c0"},
            {"key": "close", "field": "start_date", "label": "关闭",
             "color": "#c62828"},
            {"key": "append", "label": "追加", "color": "#6a1b9a"},
        ],
        "_calendar_dates说明": "法定四类 start/followup/close/append 不可增删；"
                               "start/followup/close 要绑定一个 date 字段，"
                               "append 是周报追加记录（不写 field）。",
        "ui": {
            "show_icon": False,
            "_show_icon说明": "启动时的品牌闪屏开关；--show-icon 可临时覆盖。",
            "default_view": "aggregate",
            "calendar": {"max_per_day": 1, "max_per_day_view": 3},
            "io": {"import_format": "excel", "export_format": "excel",
                   "weekly_format": "excel"},
        },
        "_ui说明": "界面相关：列宽、字体、启动视图、导入导出格式、每日条数上限。",
    }


# 写文件：先渲染 + 自检，通过才落盘；默认不覆盖
def write_template(path: str, force: bool = False) -> tuple:
    if os.path.exists(path) and not force:
        raise FileExistsError(f"文件已存在，要覆盖请加 --force：{path}")
    data = build_template()
    text = json.dumps(data, ensure_ascii=False, indent=1) + "\n"
    result = lint_core.check_text(text, path)
    if not result["ok"]:                      # 模板自己都不合法就别写出去
        first = result["issues"][0]
        raise ValueError("模板自身没通过校验，已放弃写出：\n"
                         + lint_core.format_issue(first, text.splitlines()))
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    return path, len(text.splitlines())
