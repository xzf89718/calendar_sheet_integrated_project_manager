# -*- coding: utf-8 -*-
# 职责：把 `mail.json` 读给人听——体检、逐项说明、打印生效配置。
#   定位与 quick_config 对 fields.json 是同一件事：**配置出问题时给人话，
#   而不是让人去翻 JSON**。
# 对外入口：describe(conf)、explain(key)、check_file(path)、KEY_HELP。
# 依赖：tools.mail.mail_core（validate / load_config / resolve_password）。
# 约束：只读；密码与口令一律打码；说不认识的键就直说，不猜。
from pm_workbench.tools.mail import mail_core

# 每个键一句话：干什么、能填什么
KEY_HELP = {
    "protocol": "收信协议，imap（默认）/ pop3 / smtp。只决定预设端口，发信一律走 SMTP",
    "host": "收信服务器域名，如 imap.qq.com（只写域名，别带 https://）",
    "port": "收信端口，ssl 用 993，starttls 用 143",
    "user": "登录账号，要写完整邮箱地址",
    "password": "第三方授权码。v6.22.0 起不再写这里，用 mail config --ask-password 存进凭据管理器",
    "password_source": "密码从哪儿取：auto（默认，keyring 优先）/ keyring / env / file",
    "allow_env_password": "是否允许用环境变量 PW_MAIL_PASSWORD 提供密码；默认 false",
    "smtp_host": "发信服务器，不填就把 host 里的 imap./pop. 换成 smtp.",
    "smtp_port": "发信端口，ssl 用 465，starttls 用 587",
    "tls": "加密方式：ssl（全程）/ starttls（先连再升级）/ none。"
           "收信（IMAP）一律要求 TLS，none 只可能用于本机 SMTP",
    "to": "收件人列表，日报发给谁",
    "from": "发件人显示地址，缺省用 user",
    "subject_prefix": "主题前缀，如 [项目跟进]；也是 mail reports 检索报表的依据",
    "weekdays_only": "只在工作日发（周六周日跳过）",
    "allow_plaintext": "允许 tls=none 连非本机服务器；默认关（明文会把授权码交出去）",
    "digest.sections": "日报正文包含哪几块：due / health / stats / funnel / trend",
    "digest.max_lines_per_section": "漏斗、趋势这类列表最多显示几行",
    "digest.trend_months": "趋势区块看最近几个月（2~24）",
    "remote.enabled": "是否开启收信处理；默认 false",
    "remote.mode": "dry-run（只回信不写库，默认）/ apply（真写库）",
    "remote.mailbox": "本邮箱地址，用于校验收件人是不是我们",
    "remote.allowed_senders": "发件人白名单（精确地址）；不在名单直接丢弃、不回信",
    "remote.token": "指令口令，**固定 16 位**（mail remote gentoken 生成，64 bit）。"
                    "写在**主题**里：`pm_workbench 动作 口令 [标识]`；正文不放口令。"
                    "旧配置里的 8~15 位口令已不再接受，重新生成一次即可",
    "remote.commands": "逐项开关（唯一来源是代码里的 COMMANDS 表）："
                       "只有 template / new 开放；follow / list 暂不开放，"
                       "配成 true 会直接报错",
    "remote.folder": "读哪个邮件夹，默认 INBOX",
    "remote.processed_folder": "处理完挪到哪个夹，默认 pm_workbench",
    "remote.subject_tag": "主题开头必须带的标记（默认 pm_workbench），"
                          "也是 IMAP 检索条件——厂家来信靠它筛掉",
    "remote.poll_minutes": "mail watch 每轮间隔（分钟）",
    "remote.max_per_run": "每轮最多处理几封",
    "remote.max_mail_kb": "单封超过多少 KB 直接跳过（默认 256；只取 HEADER+TEXT，不拉附件）",
    "remote.max_writes_per_hour": "每小时最多真写库几次（默认 20，超了只回信不写）",
    "remote.max_writes_per_day": "每天最多真写库几次（默认 50）",
    "remote.bad_token_replies_per_hour": "同一发件人每小时最多回几封「口令不对」（默认 1）",
    "remote.max_age_hours": "邮件比这更旧就不执行（默认 72 小时；0 = 不检查）。"
                            "只看 Date 头，挡误操作与旧信重投，不是防伪造",
}


# 口令/密码打码：只留前 2 位
def _mask(text: str) -> str:
    s = str(text or "")
    return "" if not s else s[:2] + "*" * max(0, len(s) - 2)


# 打印生效配置（密码只报来源，口令打码）
def describe(conf: dict) -> list:
    remote = conf.get("remote") or {}
    digest = conf.get("digest") or {}
    src = conf.get("password_source") or "auto"
    src_label = {"keyring": "系统凭据管理器", "env": "环境变量",
                 "file": "mail.json 明文（不推荐）"}.get(src, src)
    enabled = [k for k, v in (remote.get("commands") or {}).items() if v]
    lines = [
        "收信：" + f"{conf.get('host')}:{conf.get('port')}"
                f"（{conf.get('protocol')} / {conf.get('tls')}）",
        "账号：" + str(conf.get("user") or ""),
        "发信：" + f"{conf.get('smtp_host')}:{conf.get('smtp_port')}"
                f"（{conf.get('tls')}）",
        "收件人：" + "、".join(conf.get("to") or []) +
                ("（自动选）" if not conf.get("from") else ""),
        "主题前缀：" + str(conf.get("prefix") or ""),
        "只在工作日发：" + ("是" if conf.get("weekdays_only") else "否"),
        "授权码来源：" + src_label +
                ("（已设置）" if str(conf.get("password") or "") else "（空）"),
        "日报区块：" + " / ".join(digest.get("sections") or []) or "（默认全部）",
        "远程收信：" + ("开" if remote.get("enabled") else "关")
                + f"（mode={remote.get('mode')}）",
        "  本邮箱：" + (str(remote.get("mailbox") or "（未填）")),
        "  白名单：" + ("、".join(remote.get("allowed_senders") or []) or "（空）"),
        "  口令：" + (_mask(remote.get("token") or "") or "（未生成）"),
        "  已开命令：" + ("、".join(enabled) or "（无）"),
    ]
    return lines


# 解释某个键；不认识的直说（并提示可查的键）
def explain(key: str) -> str:
    target = str(key or "").strip()
    if target in KEY_HELP:
        return f"{target}：{KEY_HELP[target]}"
    low = target.lower()
    for k, v in KEY_HELP.items():
        if k.lower() == low:
            return f"{k}：{v}"
    hits = [k for k in KEY_HELP if low and low in k.lower()]
    if hits:
        return "没找到「" + target + "」，相近的有：" + "、".join(hits[:6])
    return ("没找到「" + target + "」。可查的键：" + "、".join(sorted(KEY_HELP)))


# 从文件读原始配置并"尽力"描述：密码没配好也能看（不抛异常）
def describe_file(path: str) -> tuple:
    import json
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except OSError as e:
        return (False, [f"读不到 {path}：{e}"])
    except ValueError as e:
        return (False, [f"{path} 不是合法 JSON：{e}"])
    if not isinstance(data, dict):
        return (False, ["顶层必须是对象（照 mail init 的模板重写）"])
    pw, src = mail_core.resolve_password(data)
    pseudo = {
        "host": data.get("host") or "（未填）",
        "port": data.get("port") or "（按协议预设）",
        "protocol": data.get("protocol") or "imap",
        "tls": data.get("tls") or "ssl",
        "user": data.get("user") or "（未填）",
        "smtp_host": data.get("smtp_host") or "（按 host 推导）",
        "smtp_port": data.get("smtp_port") or "（按协议预设）",
        "to": data.get("to") or [],
        "from": data.get("from") or "",
        "prefix": data.get("subject_prefix") or "",
        "weekdays_only": bool(data.get("weekdays_only", True)),
        "password": pw,
        "password_source": src or data.get("password_source") or "auto",
        "digest": data.get("digest") or {},
        "remote": data.get("remote") or {},
    }
    return (True, describe(pseudo))


# 体检 mail.json：读原始文件、跑 validate，返回 (是否通过, 行列表)
def check_file(path: str) -> tuple:
    import json
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except OSError as e:
        return (False, [f"读不到 {path}：{e}"])
    except ValueError as e:
        return (False, [f"{path} 不是合法 JSON：{e}"])
    if not isinstance(data, dict):
        return (False, ["顶层必须是对象（照 mail init 的模板重写）"])
    problems = mail_core.validate(data)
    if problems:
        return (False, ["· " + p for p in problems])
    lines = ["配置校验通过：没有发现问题"]
    missing = missing_keys(data)
    if missing:
        lines.append(f"提示：有 {len(missing)} 个新版本加的键没配（不影响使用），"
                     "跑 `mail config upgrade` 可补齐")
    warn = mail_core.plaintext_password_warning(data)
    if warn:
        lines.append("提示：" + warn)
    return (True, lines)


# ---------- 升级（v6.27.0）：mail.json 不进 git，就得有"跟上新版本"的路 ----------
# 只补"有真默认值"的键：开关、阈值、区块。**身份与地址类绝不替你填**
# （host/user/to 补一个 me@qq.com 的占位值比缺着更糟）。
IDENTITY_KEYS = frozenset({
    "host", "port", "user", "password", "password_source",
    "smtp_host", "smtp_port", "to", "from",
})


# 返回 (新配置, 补齐的键路径)：已有值一个都不动，空默认值与身份键也不填
def upgrade_plan(data: dict) -> tuple:
    import copy

    out = copy.deepcopy(data)
    added: list = []

    def walk(tmpl: dict, cur: dict, prefix: str) -> None:
        for key, value in tmpl.items():
            if str(key).startswith("_"):
                continue                    # 说明键不进别人的配置
            path = f"{prefix}.{key}" if prefix else str(key)
            if isinstance(value, dict):
                sub = cur.get(key)
                if sub is None:
                    cur[key] = {}
                    sub = cur[key]
                elif not isinstance(sub, dict):
                    continue                # 类型不对：不动，交给 check 报
                walk(value, sub, path)
                continue
            if key in cur:
                continue
            if path in IDENTITY_KEYS or value in ("", [], None):
                continue
            cur[key] = copy.deepcopy(value)
            added.append(path)

    walk(mail_core.TEMPLATE, out, "")
    return out, added


# 只算"能补的"，给 check 的提示用（不判错：默认值本来就能跑）
def missing_keys(data: dict) -> list:
    return upgrade_plan(data)[1]


# 补全 mail.json：先备份、原子写、写完再校验。返回 (给人看的行, 改了几项)
def upgrade_file(path: str, dry_run: bool = False) -> tuple:
    import json
    import os
    import time

    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except OSError as e:
        return ([f"读不到 {path}：{e}"], 0)
    except ValueError as e:
        return ([f"{path} 不是合法 JSON：{e}（先修好再升级）"], 0)
    if not isinstance(data, dict):
        return (["顶层必须是对象"], 0)
    new, added = upgrade_plan(data)
    if not added:
        return ([f"{path} 已经是最新，没有要补的键"], 0)
    shown = added[:8]
    more = "" if len(added) <= 8 else f" 等 {len(added)} 项"
    lines = [f"要补 {len(added)} 项：" + "、".join(shown) + more]
    if dry_run:
        lines.append("（--dry-run：没有写盘）")
        return (lines, len(added))
    backup = path + ".bak_" + time.strftime("%Y%m%d_%H%M%S")
    try:
        with open(path, encoding="utf-8") as f:
            original = f.read()
        with open(backup, "w", encoding="utf-8", newline="\n") as f:
            f.write(original)
    except OSError as e:
        return ([f"备份失败，没敢改：{e}"], 0)
    try:
        mail_core.write_json_atomic(path, new)
    except Exception as e:
        return ([f"写不进去：{e}（原文件没动，备份在 "
                 f"{backup}）"], 0)
    lines.append(f"已写入 {path}（备份 {os.path.basename(backup)}）")
    problems = mail_core.validate(new)
    if problems:
        lines.append("还有这些要自己修（不是升级造成的）：")
        lines.extend("  · " + p for p in problems)
    return (lines, len(added))
