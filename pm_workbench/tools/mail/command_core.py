# -*- coding: utf-8 -*-
# 职责：把邮件正文解析成指令——纯函数，不联网、不碰数据库，全部单测都打在这里。
# 对外入口：parse(text)、strip_signature(text)、render_template()。
# 依赖：core.config（CFG 的字段定义与标签）。
# 约束：只认白名单里的动词；认不出的键整条报错，绝不猜；口令单独一行 `口令=xxx`；
#   解析前先剥掉邮件签名与引用块（否则签名会混进"跟进记录"）。
import re

# 动词与 workbench_ui 的子命令对齐：new / follow / list 就是那三条命令的名字；
# template 是邮件专属（要一份可填写的跟进模板）。中文只作别名，文档一律用英文。
VERB_ALIASES = {
    "template": "template", "模板": "template",
    "new": "new", "新建": "new",
    "follow": "follow", "跟进": "follow",
    "list": "list", "查": "list", "查询": "list",
}

# 本期只允许执行这两个（配置还能再关）；follow / list 只留接口
IMPLEMENTED = ("template", "new")

_TOKEN_RE = re.compile(r"^\s*口令\s*[=:：]\s*(\S+)\s*$")

# 签名与引用块的分隔特征（v6.22.5）：常见客户端都会带，
# 混进"跟进记录"里就是脏数据，必须在解析前切掉。
_SIG_LINES = frozenset({
    "--", "-- ", "——", "—", "———",
    "________________________________", "----------",
    "-----原始邮件", "-----Original Message-----",
})
_SIG_REPLY_RE = re.compile(r"^(在\s*\d{4}年.*写道[:：]?$|On\s.+wrote:?$)")


# 切掉邮件签名与引用：只从第一个签名/引用标记起截断，绝不动正文
def strip_signature(text: str) -> str:
    lines = str(text or "").replace("\r\n", "\n").split("\n")
    cut = len(lines)
    for i, line in enumerate(lines):
        bare = line.strip()
        if not bare:
            continue
        if bare in _SIG_LINES or bare.startswith("发自我的") \
                or bare.lower().startswith("sent from my"):
            cut = i
            break
        if _SIG_REPLY_RE.match(bare):
            cut = i
            break
    kept = [ln for ln in lines[:cut] if not ln.strip().startswith(">")]
    return "\n".join(kept).strip("\n")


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
    lines = [ln.rstrip() for ln in strip_signature(text).split("\n")]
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
            f"不认识的指令「{word}」：本期只有 TEMPLATE / NEW")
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
                    f" name 或中文列名"
                    f"（可用：{'、'.join(sorted(set(fmap.values())))}）")
                continue
            result["fields"][target] = value.strip()
        else:
            body_lines.append(line.strip())
    result["body"] = "\n".join(body_lines).strip()
    return result


# 跟进模板：字段清单全部来自 fields.json，不写死
def render_template() -> str:
    from pm_workbench.core.config import CFG
    lines = ["FOLLOW <项目：8 位 id 或标题关键词>",
             "（下面写这次跟进的内容，可以多行）",
             "（要新建项目就第一行写 NEW，然后逐字段写）", ""]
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
