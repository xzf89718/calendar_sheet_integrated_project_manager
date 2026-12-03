# -*- coding: utf-8 -*-
# 职责：把 config.validate_config_issues() 的结构化问题落成"给人看的一句话"——
#   第几行 + 出错那一行的片段 + 怎么改。规则本身一条不重写，全在 config.py。
# 对外入口：check_text()、check_file()、format_issue()。
# 依赖：config（规则单一真相）、config_human.parse_core（行号与语法错）。
# 约束：只读——本模块不改配置、不写文件；返回的 issues 里 message 与启动路径
#   打印的文本完全一致（同一份规则产出）。

from config_human import parse_core

# 段级问题（缺段、根节点不是对象）没有具体行号，用这句话代替
_WHOLE_FILE = "（整个文件层面）"


# 规则在 config.py 里，但**必须延迟 import**：配置文件坏了的时候，import config
# 本身就会抛 ValueError（模块级 CFG 实例化失败）——那正是 check 要诊断的场景，
# 不能让它死在 import 上。
def _issues_of(data: object) -> list:
    import config as _config
    return _config.validate_config_issues(data)


# 校验一段文本：先解语法，再跑规则，最后把每条问题补上行号。
# 返回 {"ok": bool, "data": dict|None, "issues": [{path, line, message, hint}]}
def check_text(text: str, path: str = "fields.json") -> dict:
    try:
        data, pos = parse_core.load_text(text, path)
    except parse_core.ConfigSyntaxError as e:
        return {
            "ok": False,
            "data": None,
            "issues": [{"path": "", "line": e.line,
                        "message": str(e), "hint": ""}],
        }
    issues = []
    for item in _issues_of(data):
        line = parse_core.line_of(pos, item["path"]) if item["path"] else None
        issues.append({"path": item["path"], "line": line,
                       "message": item["message"], "hint": item["hint"]})
    return {"ok": not issues, "data": data, "issues": issues}


def check_file(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        return check_text(f.read(), path)


# 把一条问题渲染成给人看的几行；lines 是原文按行切好的列表（用于片段）
def format_issue(issue: dict, lines: "list | None" = None) -> str:
    where = f"第 {issue['line']} 行" if issue.get("line") else _WHOLE_FILE
    out = [f"{where}：{issue['message']}"]
    if issue.get("hint"):
        out.append(f"   ↑ {issue['hint']}")
    if issue.get("line") and lines and 1 <= issue["line"] <= len(lines):
        out.append(f"  >> {issue['line']:>4} | {lines[issue['line'] - 1].strip()}")
    return "\n".join(out)


# 一次性把所有问题渲染成一段文本（CLI 与测试共用）
def render_report(result: dict, text: str = "") -> str:
    if result["ok"]:
        return "配置校验通过：fields.json 无错误"
    lines = text.splitlines() if text else []
    head = f"配置校验未通过：{len(result['issues'])} 处问题"
    body = [format_issue(i, lines) for i in result["issues"]]
    return "\n".join([head] + body)
