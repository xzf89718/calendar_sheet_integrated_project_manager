# -*- coding: utf-8 -*-
# 职责：把邮件解析成指令——纯函数，不联网、不碰数据库，全部单测都打在这里。
#   动词**优先从主题取**（`pm_workbench NEW 甲方报价单`），主题没写才看正文第一行；
#   解析前先剥掉邮件签名与引用块。
# 对外入口：parse(text, subject, tag)、parse_subject(subject, tag)、
#   strip_signature(text)、render_template()。
# 依赖：core.config（CFG 的字段定义与标签）。
# 约束：只认白名单里的动词；认不出的键整条报错，绝不猜；口令在主题里（正文不放）；
#   主题必须以配置里的 remote.subject_tag 开头（不打开邮件也能筛）。
import re

# 动词与 workbench_ui 的子命令对齐：new / follow / list 就是那三条命令的名字；
# template 是邮件专属（要一份可填写的跟进模板）。写的时候一律大写。
VERB_ALIASES = {
    "template": "template", "模板": "template",
    "new": "new", "新建": "new",
    "follow": "follow", "跟进": "follow",
    "list": "list", "查": "list", "查询": "list",
}

# 本期只允许执行这两个（配置还能再关）；follow / list 只留接口
IMPLEMENTED = ("template", "new")

# 口令长度（v6.24.0 起固定 16 位）：唯一的口令来源是主题，长度就是熵。
# 8 位十六进制只有 32 bit，且开源后标记 / 格式全公开，只剩口令是秘密。
TOKEN_LEN = 16

# 签名与引用块的分隔特征（v6.22.5）：常见客户端都会带，
# 混进"跟进记录"里就是脏数据，必须在解析前切掉。
_SIG_LINES = frozenset({
    "--", "-- ", "——", "—", "———",
    "________________________________", "----------",
    "-----原始邮件", "-----Original Message-----",
})
_SIG_REPLY_RE = re.compile(r"^(在\s*\d{4}年.*写道[:：]?$|On\s.+wrote:?$)")
# 整行只有分隔符（2 个以上的 - _ — = *）：各客户端签名分割线写法太多，
# 认字符类别而不是逐条列举（v6.28.9）
_SIG_SEP_RE = re.compile(r"^[-—_=*]{2,}$")


# 切掉邮件签名与引用：只从第一个签名/引用标记起截断，绝不动正文
def strip_signature(text: str) -> str:
    lines = str(text or "").replace("\r\n", "\n").split("\n")
    cut = len(lines)
    for i, line in enumerate(lines):
        bare = line.strip()
        if not bare:
            continue
        if bare in _SIG_LINES or bare.startswith("发自我的") \
                or bare.lower().startswith("sent from my") \
                or _SIG_SEP_RE.match(bare):
            cut = i
            break
        if _SIG_REPLY_RE.match(bare):
            cut = i
            break
    kept = [ln for ln in lines[:cut] if not ln.strip().startswith(">")]
    return "\n".join(kept).strip("\n")


# 主题里去掉标记：支持 `pm_workbench NEW …`、`[pm_workbench] NEW …`、
# `【pm_workbench】NEW …` 三种写法（邮箱过滤器用"包含"就能命中）。
def strip_tag(subject: str, tag: str) -> tuple:
    text = str(subject or "").strip()
    if not tag:
        return (text, True)
    want = str(tag).strip().lower()
    low = text.lower()
    for left, right in (("", ""), ("[", "]"), ("【", "】"), ("(", ")")):
        head = left + want + right
        if low.startswith(head):
            return (text[len(head):].strip(), True)
    return (text, False)


# 主题是否带标记
def matches_tag(subject: str, tag: str) -> bool:
    return strip_tag(subject, tag)[1]


# 主题解析：返回 (verb, key, error)。主题必须以 tag 开头。
# 返回 (verb, token, ident, error)。主题四段（最后一段可省）：
#   pm_workbench 动作 口令 [标识]        —— 标识不带空格
def parse_subject(subject: str, tag: str) -> tuple:
    text = str(subject or "").strip()
    if not tag:
        return ("", "", "", "")          # 没配标记：主题不参与解析，只看正文
    rest, ok = strip_tag(text, tag)
    if not ok:
        return ("", "", "", f"主题必须以 {tag} 开头（例：{tag} NEW 口令 标识）；"
                            f"这样在邮箱里不打开就能筛出来")
    parts = rest.split()
    if not parts:
        return ("", "", "", "主题要写：标记 动作 口令 [标识]，例如 "
                            f"{tag} NEW K7p2Xq9v 甲方报价单")
    word = parts[0]
    verb = VERB_ALIASES.get(word.lower()) or VERB_ALIASES.get(word)
    if not verb:
        return ("", "", "", f"主题里的「{word}」不是指令：可写 "
                            f"TEMPLATE / NEW / FOLLOW / LIST")
    token = parts[1] if len(parts) > 1 else ""
    if not token:
        return ("", "", "",
                f"主题里少了口令：写成 {tag} {word} <{TOKEN_LEN}位口令>")
    if len(token) != TOKEN_LEN:
        return ("", "", "",
                f"口令要正好 {TOKEN_LEN} 位，现在是 {len(token)} 位"
                "（重新生成：mail remote gentoken）")
    if len(parts) > 3:
        return ("", "", "", "主题最多四段：标记 动作 口令 标识；标识里不能有空格")
    ident = parts[2] if len(parts) > 2 else ""
    return (verb, token, ident, "")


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


# 解析正文：动词优先取主题；主题没写才看正文第一行（+选择器）
def parse(text: str, subject: str = "", tag: str = "") -> dict:
    result: dict = {"verb": "", "key": "", "fields": {}, "token": "",
                    "body": "", "errors": []}
    subj_verb, subj_token, subj_ident, subj_err = parse_subject(subject, tag)
    result["token"] = subj_token
    lines = [ln.rstrip() for ln in strip_signature(text).split("\n")]
    while lines and not lines[0].strip():
        lines.pop(0)

    if subj_err:
        result["errors"].append(subj_err)
        return result
    if not lines and not subj_verb:
        result["errors"].append("邮件是空的：主题写指令（pm_workbench NEW 口令）"
                                "或正文第一行写 TEMPLATE / NEW")
        return result

    if subj_verb:
        result["verb"] = subj_verb
        # 项目选择器就是主题第四段（标识，不带空格）
        result["key"] = subj_ident
        if subj_verb == "follow" and subj_ident == "" and lines:
            result["key"] = lines.pop(0).strip()   # 主题没写标识时退回正文首行
    else:
        head = lines.pop(0).strip()
        parts = head.split(None, 1)
        word = parts[0] if parts else ""
        verb = VERB_ALIASES.get(word.lower()) or VERB_ALIASES.get(word)
        if not verb:
            result["errors"].append(
                f"不认识的指令「{word}」：本期只有 TEMPLATE / NEW；"
                "也可以把动词写在主题里（pm_workbench NEW …）")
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
                if sep != "=":
                    # 冒号更像正文/签名里的写法（`手机：138…`、`地址: …`）：
                    # 认不出就当成正文，别整封拒收（v6.28.9）。
                    # `=` 是有意的字段赋值，认不出仍然报错（防字段名写错）。
                    body_lines.append(line.strip())
                    continue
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
# 回信主题（v6.28.2）：在原来的会话里回，不要造一封看起来是新的信。
# 能串起来（原信有 Message-ID）就加 `Re: `——Outlook / QQ / 163 的网页端除了看
# In-Reply-To，也会靠主题的 Re: 归并；同时保留标记，方便你在邮箱里筛。
# 注意：**不把原主题抄回来**——原主题里带着口令。
def reply_subject(tag: str, subject: str, threaded: bool) -> str:
    head = f"{tag} {subject}" if tag else subject
    return f"Re: {head}" if threaded else head


# 原信的引用链：它自己的 References（从根到上一封）+ 它自己
def references_chain(msg: dict) -> str:
    chain = str(msg.get("references") or "").strip()
    mid = str(msg.get("message_id") or "").strip()
    if not mid:
        return chain
    return f"{chain} {mid}".strip()


def render_template(tag: str = "") -> str:
    from pm_workbench.core.config import CFG

    mark = str(tag or "").strip() or "pm_workbench"
    lines = [f"主题：{mark} NEW <你的口令> [标识]",
             "（标识可选：不带空格的一段文字，方便在邮箱里认）",
             "正文：每行一个 键=值（键用中文列名就行）",
             "（FOLLOW 与 LIST 暂不开放；远程只做「新建项目」）",
             ""]
    # 每一行都写 `列名=`（v6.28.1）：没有等号的话，用户得自己猜这行要不要填。
    # 有 default 的字段把默认值填在等号后面——模板与 fields.json 说的话保持一致。
    keys: list = []
    for f in getattr(CFG, "fields", []):
        name = f.get("name")
        if not name:
            continue
        label = f.get("label") or name
        default = f.get("default")
        if default is not None and default != "":
            shown = str(default)
        else:
            shown = {"date": "YYYY-MM-DD", "int": "整数", "float": "数字",
                     "choice": " / ".join(map(str, f.get("choices") or [])),
                     "status": " / ".join(map(str, f.get("choices") or []))
                     }.get(f.get("type"), "")
        keys.append(f"{label}={shown}")
    if keys:
        # 全部列出来（v6.28.4）：回信就是给人照着填的，别再让用户去翻 fields.json
        lines.append("—— 逐字段写时用这些键（中文列名就行）：")
        lines.extend(keys)
    required = [str(CFG.labels.get(n) or n)
                for n in (getattr(CFG, "required_fields", None) or [])]
    if required:
        lines.append("—— 必填：" + "、".join(required))
    return "\n".join(lines)
