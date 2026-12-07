# -*- coding: utf-8 -*-
# 职责：把邮件正文解析成指令——纯函数，不联网、不碰数据库，全部单测都打在这里。
# 对外入口：parse(text) -> {verb, key, fields, token, errors}；render_template()。
# 依赖：core.config（CFG 的字段定义与标签）。
# 约束：只认白名单里的动词；认不出的键整条报错，绝不猜；口令单独一行 `口令=xxx`。
import re

VERB_ALIASES = {
    "模板": "template", "template": "template",
    "跟进": "followup", "followup": "followup",
    "新建": "create", "create": "create",
    "查": "query", "query": "query",
}

# 本期只允许执行这两个（配置还能再关）；create/query 只留接口
IMPLEMENTED = ("template", "followup")

_TOKEN_RE = re.compile(r"^\s*口令\s*[=:：]\s*(\S+)\s*$")


# 字段键 -> 规范名：认 name / 中文 label / 导入别名表
def field_map() -> dict:
    from pm_workbench.core.config import CFG
    out: dict = {}
    for f in getattr(CFG, "fields", []):
        name = f.get("name")
        if not name:
            continue
        out[str(name).lower()] = name
        label = f.get("label")
        if label:
            out[str(label).strip().lower()] = name
    try:
        from pm_workbench.core.importer import ALIASES
        for alias, name in (ALIASES or {}).items():
            out.setdefault(str(alias).strip().lower(), str(name))
    except Exception:
        pass
    return out


# 解析正文：第一行是动词（+选择器），中间是正文/字段，最后可带一行口令
def parse(text: str) -> dict:
    result: dict = {"verb": "", "key": "", "fields": {}, "token": "",
                    "body": "", "errors": []}
    lines = [ln.rstrip() for ln in str(text or "").replace("\r\n", "\n").split("\n")]
    while lines and not lines[0].strip():
        lines.pop(0)
    if not lines:
        result["errors"].append("邮件是空的：第一行要写动词（模板 / 跟进）")
        return result
    token_line = ""
    while lines:
        m = _TOKEN_RE.match(lines[-1])
        if m:
            token_line = m.group(1)
            lines.pop()
            continue
        if not lines[-1].strip():
            lines.pop()
            continue
        break
    result["token"] = token_line

    head = lines.pop(0).strip()
    parts = head.split(None, 1)
    word = parts[0] if parts else ""
    verb = VERB_ALIASES.get(word.lower()) or VERB_ALIASES.get(word)
    if not verb:
        result["errors"].append(
            f"不认识的指令「{word}」：本期只有 模板（要一份跟进模板）")
        return result
    result["verb"] = verb
    result["key"] = parts[1].strip() if len(parts) > 1 else ""

    fmap = field_map()
    body_lines: list = []
    for line in lines:
        if not line.strip():
            body_lines.append("")
            continue
        if "=" in line or "：" in line or ":" in line:
            sep = "=" if "=" in line else ("：" if "：" in line else ":")
            raw_key, _, value = line.partition(sep)
            key = raw_key.strip().lower()
            target = fmap.get(key)
            if target is None:
                result["errors"].append(
                    f"不认识的字段「{raw_key.strip()}」：用 fields.json 里的"
                    f" name 或中文列名（可用：{'、'.join(sorted(set(fmap.values()))) }）")
                continue
            result["fields"][target] = value.strip()
        else:
            body_lines.append(line.strip())
    result["body"] = "\n".join(body_lines).strip()
    return result


# 跟进模板：字段清单全部来自 fields.json，不写死
def render_template() -> str:
    from pm_workbench.core.config import CFG
    lines = ["跟进 <这里填项目：8 位 id 或标题关键词>",
             "（下面写这次跟进的内容，可以多行）", ""]
    optional = []
    for f in getattr(CFG, "fields", []):
        name = f.get("name")
        label = f.get("label") or name
        kind = f.get("type")
        if not name:
            continue
        hint = {"date": "YYYY-MM-DD", "int": "整数", "float": "数字",
                "choice": " / ".join(map(str, f.get("choices") or [])),
                "status": " / ".join(map(str, f.get("choices") or []))}.get(kind, "")
        optional.append(f"{label}={hint}".rstrip("="))
    if optional:
        lines.append("—— 也可以逐字段写（键用中文列名就行）：")
        lines.extend(optional[:12])
    lines.append("")
    lines.append("口令=<配置里的 remote.token>")
    return "\n".join(lines)
