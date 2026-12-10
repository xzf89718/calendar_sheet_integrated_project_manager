# -*- coding: utf-8 -*-
# 待跟进摘要邮件的命令行入口（v6.10.0）。配置在 mail.json，能一次性发、能体检、
# 也能交给系统计划任务每天跑。
#
# 用法（子命令式；不带子命令 = send）：
# python -m pm_workbench.tools.mail init                    生成 mail.json 模板
# python -m pm_workbench.tools.mail config --user ...        把参数写进 mail.json
# python -m pm_workbench.tools.mail check [--connect]        体检配置；--connect 试连不发信
# python -m pm_workbench.tools.mail test [--to ...]          发一封测试邮件（只报配置摘要）
# python -m pm_workbench.tools.mail preview                  只看要发的正文
# python -m pm_workbench.tools.mail send                     发一次
# python -m pm_workbench.tools.mail serve --at 09:00         常驻：每天这个点发一次
# python -m pm_workbench.tools.mail schedule install|status|pause|resume|uninstall
#
# 只读库、只发信；不碰任何业务数据。失败一律「问题 + 怎么办」，不吐 traceback。

import argparse
import json
import os
import sys
import time
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from pm_workbench.core.db import Database

import pm_workbench.core.console_io as console_io
from pm_workbench.core import errors, runlog
from pm_workbench.tools.mail import mail_core as core
from pm_workbench.tools.mail import mail_log

CONFIG_KEYS = ("protocol", "host", "port", "user", "password", "smtp_host",
               "smtp_port", "tls", "to", "sender", "prefix")


def _open_db() -> "Database":
    import os

    from pm_workbench.core.config import BASE_DIR, CFG
    from pm_workbench.core.db import Database
    return Database(os.path.join(BASE_DIR, CFG.db_name))


# 交互输入授权码：不回显、输两次比对；终端不支持隐藏时明确告知会显示
def _ask_secret() -> str:
    import getpass
    import sys
    import warnings

    # 管道/重定向里 getpass 读不到键盘（Git Bash 常见）：先说清楚，别让人白敲
    try:
        interactive = sys.stdin.isatty()
    except Exception:
        interactive = False
    if not interactive:
        print("这个终端不是交互终端（stdin 被重定向，Git Bash 常见），"
              "键盘输入拿不到。")
        print("两条路：① 用 mail gui 的「设置授权码…」（弹窗里输入，最稳）；"
              "② 在 CMD / PowerShell 里重跑本命令。")
        return ""

    print("邮箱第三方授权码（输入时屏幕不显示任何字符，这是正常的；"
          "输完按回车）。")
    for attempt in range(3):
        try:
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                first = getpass.getpass("  授权码：").strip()
            if any(issubclass(w.category, getpass.GetPassWarning)
                   for w in caught):
                print("  提示：这个终端不支持隐藏输入，你打的字会显示出来。")
        except (EOFError, KeyboardInterrupt):
            print("已取消。")
            return ""
        if not first:
            print("  没读到内容（这个终端挡了隐藏输入）。")
            if attempt < 1:
                continue                    # 先再试一次隐藏输入
            print("  改用可见输入：你打的字会显示在屏幕上。")
            try:
                first = input("  授权码（会显示）：").strip()
            except (EOFError, KeyboardInterrupt):
                print("已取消。")
                return ""
            if not first:
                continue
        try:
            second = getpass.getpass("  再输一次确认：").strip()
        except (EOFError, KeyboardInterrupt):
            print("已取消。")
            return ""
        if first == second:
            return first
        print(f"  两次不一致（第 {attempt + 1} 次），请重输。")
    return ""


def _updates(a: argparse.Namespace) -> dict:
    out = {}
    for key in CONFIG_KEYS + ("weekdays_only", "allow_plaintext"):
        value = getattr(a, "cfg_" + key, None)
        if value is None:
            continue
        if key in ("port", "smtp_port"):
            try:
                value = int(value)
            except ValueError:
                raise SystemExit(f"--{key.replace('_', '-')} 要写数字") from None
        if key == "to":
            value = [x.strip() for x in str(value).replace(";", ",").split(",")
                     if x.strip()]
        if key == "sender":
            key = "from"
        out[key] = value
    return out


# 一次摘要邮件（预览 / 真发）；两种都记日志，但只记动作与结果，不记标题正文
def _send_once(dry_run: bool = False) -> int:
    db = _open_db()
    try:
        if dry_run:
            # 预览也按 mail.json 的 digest 段渲染；没有配置文件就用默认区块
            preview_conf: "dict | None"
            try:
                preview_conf = core.load_config()
            except errors.UserError:
                # 凭据还没填全也照样按区块渲染（preview 不联网）
                preview_conf = core.load_digest_conf() or None
            subject, body = core.build_digest(db, preview_conf)
            print(f"标题：{subject}")
            print()
            print(body)
            mail_log.record("preview")
            return 0
        subject, info = core.send_due_digest(db)
    finally:
        db.close()
    runlog.log("发邮件", subject=subject, result=info)
    mail_log.record("digest", result=info)
    print(f"已发送：{subject}（{info}）")
    return 0


# 流水账查询：明细 / 汇总；只读日志文件，不联网、不碰库
def _cmd_log(a: argparse.Namespace) -> int:
    if a.prune:
        removed = mail_log.prune()
        print(f"已清理 {removed} 个过期的流水账文件")
    if a.stats:
        data = mail_log.stats(a.days)
        print(f"最近 {data['days']} 天：{data['total']} 条事件，"
              f"正常 {data['ok']}，异常 {data['fail']}")
        for bucket in data["by_day"]:
            if not bucket["total"]:
                continue
            events = "、".join(f"{k}×{v}" for k, v in
                               sorted(bucket["by_event"].items()))
            print(f"  {bucket['date']}  {bucket['total']:>4} 条"
                  f"（异常 {bucket['fail']}）  {events}")
        return 0
    items = mail_log.read(a.days, a.event, a.level, a.limit)
    if not items:
        print(f"最近 {a.days} 天没有记录（日志在 logs/mail-YYYYMMDD.log）。")
        return 0
    errors = [x for x in items
              if str(x.get("level") or "").upper() in ("ERROR", "WARN")]
    if errors and not a.level:
        # 异常容易被一堆 INFO 淹掉：先给一句汇总 + 怎么看（v6.25.2）
        print(f"最近 {a.days} 天：{len(items)} 条，其中异常 {len(errors)} 条"
              "（只看异常：mail log --level ERROR）")
    for it in items:
        extra = " ".join(f"{k}={v}" for k, v in it.items()
                         if k not in ("ts", "level", "event"))
        print(f"{it.get('ts', '')}  {it.get('level', 'INFO'):<5} "
              f"{it.get('event', '')}".rstrip() + (f"  {extra}" if extra else ""))
    return 0


# 把发出去的报表邮件收回本地：只存正文，不落附件（用户定）
def _cmd_reports(a: argparse.Namespace) -> int:
    import os
    import re
    from pm_workbench.tools.mail import inbox_core
    conf = core.load_config()
    days = 30
    m = re.fullmatch(r"\s*(\d+)\s*d?\s*", str(a.since or ""))
    if m:
        days = max(1, int(m.group(1)))
    from pm_workbench.core.config import BASE_DIR
    out_dir = a.out or os.path.join(BASE_DIR, "exports", "mail-reports")
    try:
        os.makedirs(out_dir, exist_ok=True)
    except OSError as e:
        print(f"建不了目录：{e}", file=sys.stderr)
        return 1
    try:
        mails = inbox_core.fetch_reports(conf, str(conf["prefix"]),
                                         since_days=days, limit=a.limit)
    except errors.UserError as e:
        print(errors.render(e), file=sys.stderr)
        return 1
    if not mails:
        print(f"最近 {days} 天没有找到主题带「{conf['prefix']}」的邮件。")
        return 0
    saved = 0
    for msg in mails:
        stamp = (str(msg.get("date") or "")[:31] or "").strip()
        safe = re.sub(r"[^0-9A-Za-z_.-]+", "_", stamp)[:40] or "report"
        path = os.path.join(out_dir, f"{safe}-{saved + 1:02d}.txt")
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write("主题：" + str(msg.get("subject") or "") + "\n")
                f.write("日期：" + stamp + "\n\n")
                f.write(str(msg.get("body") or ""))
        except OSError as e:
            print(f"写不了文件：{e}", file=sys.stderr)
            return 1
        saved += 1
    mail_log.record("reports", saved=saved, days=days)
    print(f"已收回 {saved} 封报表正文 → {out_dir}")
    return 0


# 这一轮到底写不写库（v6.26.1）：默认听 mail.json 的 remote.mode，
# --dry-run 强制不写、--apply 强制写（只对这一轮生效）。
# 以前默认恒为 dry-run，配置里写 mode=apply 也得每次加 --apply，等于配置白写。
def _round_is_dry(a: argparse.Namespace, conf: dict) -> bool:
    if getattr(a, "force_dry", False):
        return True
    if getattr(a, "apply", False):
        return False
    return str((conf.get("remote") or {}).get("mode") or "dry-run") != "apply"


# 现状（不联网，v6.26.0）：开关 / 口令 / 授权码来源 / 锁 / 上一轮
# 给"watch 怎么没动静"排障用——所有信息都不需要连服务器
def _cmd_status(a: argparse.Namespace) -> int:
    from pm_workbench.tools.mail import mail_log, remote_core

    path = getattr(a, "path", None) or core.config_path()
    print(f"配置：{path}")
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        print("  还没有这个文件：先跑 mail init")
        return 1
    except ValueError as e:
        print(f"  不是合法 JSON：{e}")
        return 1
    if not isinstance(data, dict):
        print("  顶层必须是一个对象")
        return 1
    rm = data.get("remote") or {}
    raw = str(rm.get("token") or "")
    if not raw:
        token = "未生成（mail remote gentoken）"
    elif len(raw) == 16:
        token = f"已设置（{raw[:2]}…{raw[-2:]}，16 位）"
    else:
        token = f"长度不对（{len(raw)} 位，已不再支持 → mail remote gentoken）"
    src = {"keyring": "系统凭据管理器", "env": "环境变量 PW_MAIL_PASSWORD",
           "file": "mail.json 明文（不推荐）"}.get(
               str(data.get("password_source") or "").lower(),
               "自动（keyring 优先）")
    mode = str(rm.get("mode") or "dry-run")
    print("收信：" + ("已开启" if rm.get("enabled")
                      else "关闭（remote.enabled=false，watch 会直接退出）"))
    print(f"模式：{mode}" + ("（只回信，不写库）" if mode == "dry-run"
                            else "（会真写库）"))
    print(f"邮箱：{data.get('user') or '（未填）'}"
          f"　白名单 {len(rm.get('allowed_senders') or [])} 人"
          f"　主题标记 {rm.get('subject_tag') or '（未设）'}")
    print(f"口令：{token}")
    print(f"授权码来源：{src}")
    try:
        from pm_workbench.tools.mail import outbox
        waiting = outbox.count()
    except Exception:
        waiting = 0
    print(f"回执队列：{waiting} 条待发"
          + ("（回信失败过，下一轮会自动补发）" if waiting else ""))
    print(f"频率：每 {rm.get('poll_minutes') or 30} 分钟一轮，"
          f"每轮最多 {rm.get('max_per_run') or 20} 封")
    lp = remote_core._lock_path()
    if lp and os.path.exists(lp):
        try:
            pid = open(lp, encoding="utf-8").read().strip()
        except OSError:
            pid = "?"
        print(f"锁：正在跑（{remote_core.LOCK_NAME}，pid={pid}；"
              f"超 {remote_core.LOCK_STALE_MINUTES} 分钟算残留）")
    else:
        print("锁：空闲")
    wp = remote_core._watch_path()
    if wp and os.path.exists(wp):
        try:
            wpid = open(wp, encoding="utf-8").read().strip()
        except OSError:
            wpid = "?"
        try:
            age = (time.time() - os.path.getmtime(wp)) / 60
        except OSError:
            age = 0
        print(f"常驻：正在跑（pid={wpid}，{age:.0f} 分钟前有心跳）")
    else:
        print("常驻：没在跑")
    rows = mail_log.read(7, event="remote_round", limit=1)
    if not rows:
        print("上一轮：最近 7 天没有记录")
    else:
        r = rows[0]
        print(f"上一轮：{r.get('ts', '')}　处理 {r.get('processed', '?')} 封"
              f" / 剩 {r.get('remaining', '?')}"
              + ("（dry-run）" if str(r.get("dry_run")) == "True" else ""))
    return 0


# 常驻：每 N 分钟一轮，每轮结束报「本次 N / 还有 M」
def _cmd_watch(a: argparse.Namespace) -> int:
    from pm_workbench.tools.mail import remote_core
    conf = core.load_config()
    rc = conf.get("remote") or {}
    if not rc.get("enabled"):
        print("收信是关着的：mail.json 的 remote.enabled 改成 true 再试。",
              file=sys.stderr)
        return 1
    interval = a.interval or int(rc.get("poll_minutes") or 30)
    limit = a.limit or int(rc.get("max_per_run") or 20)
    dry = _round_is_dry(a, conf)
    # 只允许一个 watch（v6.26.1）：两个同时跑会互相抢锁，每轮一半被"busy"挡掉，
    # 两边都不报错、都像没动静。这里直接拒绝第二个。
    slot_minutes = max(2 * interval, 30)
    ok, other = remote_core.acquire_watch_slot(stale_minutes=slot_minutes)
    if not ok:
        print(f"已经有一个 watch 在跑（pid={other}）。\n"
              "要换到这个终端，先到那个窗口按 Ctrl+C 停掉；"
              f"如果是上次异常退出留下的残骸，超过 {slot_minutes} 分钟"
              "没心跳会自动接手。", file=sys.stderr)
        return 1
    print(f"常驻中：每 {interval} 分钟收一轮"
          + ("（dry-run：只回信不写库）" if dry else "（apply：真写库）")
          + "，Ctrl+C 退出")

    def report(result: "dict") -> None:
        if result.get("error"):
            print(f"{time.strftime('%H:%M:%S')}  这一轮没跑成：{result['error']}"
                  "（下一轮自动重试）", file=sys.stderr)
            return
        print(f"{time.strftime('%H:%M:%S')}  本次处理 {result['processed']} 封"
              f" / 还有 {result.get('remaining', 0)} 封指令待处理")

    try:
        remote_core.watch(conf, interval=interval, limit=limit,
                          dry_run=dry, on_round=report,
                          heartbeat=remote_core.touch_watch_slot)
    except KeyboardInterrupt:
        print("\n已退出。")
        return 0
    except errors.UserError as e:
        print(errors.render(e), file=sys.stderr)
        return 1
    finally:
        remote_core.release_watch_slot()
    return 0


# 处理一轮收信：dry-run 默认；--apply 才真写库
def _cmd_remote(a: argparse.Namespace) -> int:
    from pm_workbench.tools.mail import remote_core
    conf = core.load_config()
    if not (conf.get("remote") or {}).get("enabled"):
        print("收信是关着的：mail.json 的 remote.enabled 改成 true 再试。",
              file=sys.stderr)
        return 1
    dry = _round_is_dry(a, conf)
    if a.apply and not dry and             str(conf["remote"].get("mode") or "") != "apply":
        print("提醒：配置里 mode 不是 apply；本轮按 --apply 真写库。")
    limit = a.limit or int(conf["remote"].get("max_per_run") or 20)
    try:
        result = remote_core.run_once(conf, limit=limit, dry_run=dry)
    except errors.UserError as e:
        print(errors.render(e), file=sys.stderr)
        return 1
    if result.get("skipped"):
        if result.get("reason") == "busy":
            # 另一个终端（或正在跑的 watch）占着锁：说清楚，别报成"收信关着"
            print("另一轮正在跑（或刚结束没清锁），这次没执行。"
                  "稍等再试；想看是谁占着：mail remote status", file=sys.stderr)
            return 1
        print("收信是关着的（remote.enabled=false）。")
        return 0
    print(f"本轮处理 {result['processed']} 封"
          f" / 还有 {result.get('remaining', 0)} 封指令待处理"
          + ("（dry-run：没有写库）" if dry else ""))
    for action, reason in result["actions"]:
        print(f"  · {action}：{reason}")
    return 0


def _parse_at(at: str) -> tuple:
    hour, _, minute = str(at).partition(":")
    try:
        h, m = int(hour), int(minute or 0)
    except ValueError:
        raise SystemExit(f"--at 要写成 HH:MM：{at}") from None
    if not (0 <= h < 24 and 0 <= m < 60):
        raise SystemExit(f"--at 超出范围：{at}")
    return h, m


def _serve(at: str) -> int:
    target = _parse_at(at)
    print(f"常驻中：每天 {target[0]:02d}:{target[1]:02d} 发一次，Ctrl+C 退出")
    runlog.log("邮件服务启动", at=at)
    mail_log.record("serve_start", at=at)
    while True:
        now = time.localtime()
        wait = (target[0] - now.tm_hour) * 3600 + \
            (target[1] - now.tm_min) * 60 - now.tm_sec
        if wait <= 0:
            wait += 24 * 3600
        time.sleep(wait)
        try:
            if not core.is_weekday():
                runlog.log("跳过（周末）")
                mail_log.record("skip", reason="weekend")
                print("今天不是工作日，跳过（配置 weekdays_only）")
                continue
            _send_once()
        except errors.UserError as e:
            runlog.log("发邮件失败", level="ERROR", reason=e.message)
            mail_log.record("digest", level="ERROR", reason=e.message)
            print(errors.render(e), file=sys.stderr)


def main(argv: "list | None" = None) -> int:
    console_io.enable_utf8()
    argv = list(sys.argv[1:] if argv is None else argv)
    # 旧写法映射（v6.26.0 重新设计）：不在 argparse 里挂别名子命令——
    # 那样 help 会打出 "==SUPPRESS==" 的噪音。
    #   mail watch            → mail remote watch
    #   mail remote token     → mail remote gentoken
    #   mail remote run ...   → mail remote get ...
    if argv and argv[0] == "watch":
        argv = ["remote", "watch", *argv[1:]]
    elif len(argv) > 1 and argv[0] == "config" and argv[1] == "upgrade":
        # `mail config upgrade` 与 `mail config --upgrade` 等价（v6.27.0）
        argv = ["config", "--upgrade", *argv[2:]]
    elif len(argv) > 1 and argv[0] == "remote" and argv[1] == "token":
        argv[1] = "gentoken"
    elif len(argv) > 1 and argv[0] == "remote" and argv[1] == "run":
        argv[1] = "get"
    ap = argparse.ArgumentParser(
        prog="mail", description="待跟进摘要邮件（配置在 mail.json）")
    sub = ap.add_subparsers(dest="cmd")

    sub.add_parser("init", help="生成 mail.json 模板（不覆盖已有）")
    sub.add_parser("preview", help="只打印要发的正文，不连服务器")
    ck = sub.add_parser("check", help="体检 mail.json（--connect 连一次不发信）")
    ck.add_argument("--connect", action="store_true",
                    help="真连 SMTP 并登录（不发信），验证端口/tls/授权码")
    sd = sub.add_parser("send", help="发一次")
    sd.add_argument("--dry-run", dest="dry_run", action="store_true",
                    help="只打印要发的正文，不连服务器（等价 mail preview）")
    ts = sub.add_parser("test", help="发一封测试邮件，确认配置与网络通")
    ts.add_argument("--to", default=None, help="只发到这个地址（缺省=配置里的收件人）")
    sv = sub.add_parser("serve", help="常驻：每天固定时间发一次")
    sv.add_argument("--at", default="09:00", help="发送时间 HH:MM（默认 09:00）")

    sc = sub.add_parser("schedule", help="挂进系统计划任务（每天自动发）")
    ssc = sc.add_subparsers(dest="sched")
    si = ssc.add_parser("install", help="注册每日任务")
    si.add_argument("--at", default="09:00", help="发送时间 HH:MM（默认 09:00）")
    ssc.add_parser("uninstall", help="删除任务")
    ssc.add_parser("status", help="查看任务状态 / cron 行")
    ssc.add_parser("pause", help="暂停（不想跳过就 resume）")
    ssc.add_parser("resume", help="恢复暂停的任务")

    cf = sub.add_parser("config", help="把参数写进 mail.json")
    cf.add_argument("--force", action="store_true", help="覆盖已有配置")
    for opt, key, hint in (
            ("--protocol", "protocol", "imap（默认）/ pop3 / smtp"),
            ("--host", "host", "收信服务器，如 imap.qq.com"),
            ("--port", "port", "收信端口（缺省按协议预设）"),
            ("--user", "user", "登录账号（邮箱地址）"),
            ("--password", "password", "第三方授权码（不是登录密码）"),
            ("--smtp-host", "smtp_host", "发信服务器（缺省按 host 推）"),
            ("--smtp-port", "smtp_port", "发信端口（缺省 465）"),
            ("--tls", "tls", "ssl / starttls / none"),
            ("--to", "to", "收件人，多个用逗号分隔"),
            ("--from", "sender", "发件人显示地址"),
            ("--subject-prefix", "prefix", "标题前缀")):
        cf.add_argument(opt, dest="cfg_" + key, default=None, help=hint)

    cf.add_argument("--ask-password", dest="ask_password", action="store_true",
                    help="交互式输入授权码，直接存进系统凭据管理器（推荐）")
    cf.add_argument("--migrate", dest="migrate", action="store_true",
                    help="把 mail.json 里的明文授权码搬进系统凭据管理器并清空该字段")
    cf.add_argument("--show", dest="show", action="store_true",
                    help="打印生效配置（密码只报来源，口令打码）")
    cf.add_argument("--explain", dest="explain", default=None, metavar="键",
                    help="解释某个配置键是什么意思、能填什么")
    cf.add_argument("--check", dest="check", action="store_true",
                    help="只校验 mail.json（不连接、不发信）")
    cf.add_argument("--forget-password", dest="forget_password",
                    action="store_true",
                    help="删掉系统凭据管理器里的授权码（换邮箱/怀疑泄漏时用）")
    cf.add_argument("--yes", dest="yes", action="store_true",
                    help="配合 --forget-password：不问确认直接删")
    cf.add_argument("--purge-backups", dest="purge_backups",
                    action="store_true",
                    help="删掉 mail.json.*.bak 历史备份（里面可能留着明文授权码）")
    cf.add_argument("--upgrade", dest="upgrade", action="store_true",
                    help="补齐新版本加的配置键（只补缺、不动已有值，先备份）")
    cf.add_argument("--dry-run", dest="cfg_dry_run", action="store_true",
                    help="配合 --upgrade：只列出要补哪些键，不写盘")
    cf.add_argument("--weekdays-only", dest="cfg_weekdays_only",
                    action="store_true", default=None, help="只在工作日发（默认）")
    cf.add_argument("--any-day", dest="cfg_weekdays_only",
                    action="store_false", help="周末也发")
    cf.add_argument("--allow-plaintext", dest="cfg_allow_plaintext",
                    action="store_true", default=None,
                    help="允许 tls=none 连非本机服务器（会把授权码明文发出去）")
    cf.add_argument("--no-allow-plaintext", dest="cfg_allow_plaintext",
                    action="store_false", help="收回明文许可（默认就是关）")

    # remote 是一组动作（v6.26.0 重新设计）：
    #   mail remote             跑一轮（= get；不写子命令最省事，兼容老写法）
    #   mail remote get         取一轮未读（默认 dry-run）
    #   mail remote watch       常驻：每 N 分钟取一轮
    #   mail remote gentoken    生成 16 位口令
    #   mail remote status      看现状（不联网）：开没开、口令、锁、上一轮
    # 旧写法 `mail remote token` → gentoken、顶级 `mail watch` → remote watch，
    # 都在 main() 里用 argv 预处理映射，不再挂别名子命令（会打出 SUPPRESS 噪音）。
    def add_round_flags(p: Any, suppress: bool = False) -> None:
        p.add_argument("--limit", type=int,
                       default=argparse.SUPPRESS if suppress else None,
                       help="本轮最多处理几封（默认取 remote.max_per_run）")
        p.add_argument("--apply", action="store_true",
                       default=argparse.SUPPRESS if suppress else False,
                       help="无视 remote.mode，本轮真写库（谨慎）")
        p.add_argument("--dry-run", dest="force_dry", action="store_true",
                       default=argparse.SUPPRESS if suppress else False,
                       help="强制只回信不写库")

    rp = sub.add_parser(
        "remote", help="收信动作：get（取一轮）/ watch（常驻）/ gentoken / status")
    add_round_flags(rp)
    rsub = rp.add_subparsers(dest="remote_cmd")
    # 子命令上再挂一份参数（带 SUPPRESS 默认）：`remote get --apply` 与
    # `remote --apply get` 两种写法都认，且不会覆盖父级已解析的值
    add_round_flags(rsub.add_parser("get", help="取一轮未读（默认 dry-run）"),
                    suppress=True)
    rw = rsub.add_parser("watch", help="常驻：每 N 分钟取一轮")
    add_round_flags(rw, suppress=True)
    rw.add_argument("--interval", type=int, default=None,
                    help="多少分钟一轮（默认取 remote.poll_minutes）")
    rsub.add_parser("gentoken", help="生成新的 16 位口令并写进 mail.json")
    st = rsub.add_parser("status", help="看现状（不联网）：开关/口令/锁/上一轮")
    st.add_argument("--path", default=None, help="mail.json 路径（默认程序目录）")

    gu = sub.add_parser("gui", help="打开图形界面：配置编辑器 + 流水账查看器")
    gu.add_argument("--path", default=None, help="mail.json 路径（默认程序目录）")

    rpt = sub.add_parser(
        "reports", help="把发出去的日报/周报邮件收回本地（只存正文，不落附件）")
    rpt.add_argument("--since", default="30d",
                     help="最近多少天，如 30d / 7d（默认 30d）")
    rpt.add_argument("--out", default=None,
                     help="输出目录（默认 exports/mail-reports）")
    rpt.add_argument("--limit", type=int, default=200, help="最多取多少封")

    lg = sub.add_parser(
        "log", help="查询流水账（只记动作与结果，不含邮件内容）")
    lg.add_argument("--days", type=int, default=1, help="看最近几天（默认 1）")
    lg.add_argument("--event", default=None,
                    help="只看某个事件：send / digest / preview / check / "
                         "serve_start / skip / schedule / "
                         "remote_ok / remote_err / remote_reject / remote_skip / "
                         "remote_round / reply_ok / reply_failed / reply_queued / "
                         "reply_flush / reply_retry / reply_retry_ok / "
                         "reply_drop")
    lg.add_argument("--level", default=None, help="只看某个级别：INFO / WARN / ERROR")
    lg.add_argument("--limit", type=int, default=None, help="最多几条")
    lg.add_argument("--stats", action="store_true", help="按天汇总，不看明细")
    lg.add_argument("--prune", action="store_true",
                    help="顺手删掉超过 30 天的流水账")
    a = ap.parse_args(list(sys.argv[1:] if argv is None else argv))
    # v6.19.3：不写子命令只打印用法、退出 2。以前是 `cmd = a.cmd or "send"`——
    # setup 之后顺手敲一个 `mail` 就把邮件发出去了，人根本没想发。
    if not a.cmd:
        ap.print_help()
        print()
        print("只看看要发什么：mail preview")
        print("真发一封：      mail send")
        return 2
    cmd = a.cmd
    if cmd == "init":
        path = core.write_config()
        print(f"已写入邮件配置：{path}")
        print("填好 password（第三方授权码）后：mail preview 看一眼，"
              "mail send 真发")
        return 0
    if cmd == "config":
        from pm_workbench.tools.mail import config_core
        updates = _updates(a)
        if a.explain:
            print(config_core.explain(a.explain))
            return 0
        if getattr(a, "upgrade", False):
            lines, _n = config_core.upgrade_file(
                core.config_path(), dry_run=bool(a.cfg_dry_run))
            for line in lines:
                print(line)
            return 0
        if a.check:
            ok, lines = config_core.check_file(core.config_path())
            for line in lines:
                print(line)
            return 0 if ok else 1
        if a.show or not any([a.migrate, a.ask_password, a.force,
                              a.forget_password, a.purge_backups,
                              getattr(a, "cfg_user", None),
                              getattr(a, "cfg_password", None),
                              getattr(a, "cfg_host", None)]):
            ok, lines = config_core.describe_file(core.config_path())
            for line in lines:
                print(line)
            return 0 if ok else 1
        if a.forget_password:
            user = (updates.get("user") or core.configured_user())
            if not user:
                print("不知道要删哪个账号：先用 --user 指定邮箱地址。",
                      file=sys.stderr)
                return 1
            if not a.yes and sys.stdin.isatty():
                answer = input(f"确认删除 {user} 在系统凭据管理器里的授权码？"
                               "[y/N] ").strip().lower()
                if answer not in ("y", "yes"):
                    print("已取消，凭据没有改动。")
                    return 1
            if not core.forget_password(user):
                print(f"凭据管理器里没有 {user} 的授权码（或后端不可用）。")
                return 1
            print(f"已删除 {user} 的授权码。下次收发信前要重新 "
                  "mail config --ask-password。")
            return 0
        if a.purge_backups:
            _count, msg = core.purge_backups()
            print(msg)
            return 0
        if a.migrate:
            user, msg = core.migrate_to_keyring()
            print(msg)
            if user:
                print("提醒：历史 .bak 备份里可能还有明文授权码，"
                      "建议跑一次 mail config --purge-backups")
            return 0 if user else 1
        if a.ask_password:
            import getpass
            # 输入不回显是故意的（防旁人看到）；但每个人都会问"我到底输了没"——
            # 所以：说明清楚、输两次比对、存完报长度（不报内容）。
            secret = _ask_secret()
            if not secret:
                print("没有输入授权码（或两次不一致），配置未改动。",
                      file=sys.stderr)
                return 1
            conf_user = updates.get("user") or ""
            if not conf_user:
                try:
                    conf_user = core.load_config().get("user", "")
                except errors.UserError:
                    conf_user = ""
            if not conf_user:
                print("先用 --user 指定邮箱地址，再把授权码存进凭据管理器。",
                      file=sys.stderr)
                return 1
            if not core.store_password(conf_user, secret):
                print("写不进系统凭据管理器：装好 keyring 后端再试。",
                      file=sys.stderr)
                return 1
            updates.pop("password", None)
            updates["password_source"] = "keyring"
            path = core.write_config(updates, force=a.force)
            print(f"已写入邮件配置：{path}")
            print(f"授权码已存进系统凭据管理器：账号 {conf_user}，"
                  f"长度 {len(secret)} 位（内容不回显，可用 "
                  f"`mail config --show` 核对来源）")
            return 0
        if updates.get("password"):
            print("提醒：--password 会让授权码留在 shell 历史与进程列表里；"
                  "推荐改用 mail config --ask-password（存进凭据管理器）。")
        path = core.write_config(_updates(a), force=a.force)
        print(f"已写入邮件配置：{path}")
        print("这个文件含凭据，已 gitignore；别提交")
        return 0
    if cmd == "gui":
        try:
            from pm_workbench.tools.mail import mail_gui
        except ImportError as e:
            print(f"打不开图形界面（缺 tkinter）：{e}", file=sys.stderr)
            return 1
        return mail_gui.run_gui(a.path)
    if cmd == "reports":
        return _cmd_reports(a)
    if cmd == "remote":
        rc = getattr(a, "remote_cmd", None)
        if rc == "gentoken":
            token = core.new_remote_token()
            print(f"新口令（已写进 mail.json 的 remote.token）：{token}")
            print("把它存进手机备忘录；主题写成 `pm_workbench 动作 " + token + " [标识]`")
            return 0
        if rc == "watch":
            return _cmd_watch(a)
        if rc == "status":
            return _cmd_status(a)
        return _cmd_remote(a)          # 没写子命令或 get：取一轮
    if cmd == "log":
        return _cmd_log(a)
    if cmd == "test":
        conf = core.load_config()
        if a.to:
            conf["to"] = [x.strip() for x in a.to.split(",") if x.strip()]
        subject, body = core.build_test_message(conf)
        info = core.send(subject, body, conf)
        runlog.log("发测试邮件", result=info)
        print(f"测试邮件已发出：{subject}（{info}）")
        print("没收到就看：垃圾箱 / 授权码是否过期 / 端口与 tls 是否匹配")
        return 0
    if cmd == "check":
        conf = core.load_config()
        src_label = {"keyring": "系统凭据管理器（keyring）✓",
                     "env": "环境变量 PW_MAIL_PASSWORD",
                     "file": "mail.json 明文（不推荐，跑 mail config --migrate）"}
        print("配置没问题：" + f"{conf['protocol']} / "
              f"{conf['smtp_host']}:{conf['smtp_port']} / "
              f"收件人 {len(conf['to'])} 个")
        print("授权码来源：" + src_label.get(conf.get("password_source", ""),
                                            "未知"))
        if not core.keyring_available():
            print("提示：当前环境没有可用的系统凭据管理器后端",
                  file=sys.stderr)
        if a.connect:
            print(core.check_connection(conf))
        else:
            print("（加 --connect 可以顺便试连一次，不发信）")
        return 0
    if cmd == "preview":
        return _send_once(dry_run=True)
    if cmd == "schedule":
        from pm_workbench.tools.mail import schedule_core as sched
        action = a.sched or "status"
        if action == "install":
            print(sched.install(a.at))
        elif action == "uninstall":
            print(sched.uninstall())
        elif action == "pause":
            print(sched.pause())
        elif action == "resume":
            print(sched.resume())
        else:
            print(sched.status())
        return 0
    if cmd == "serve":
        return _serve(a.at)
    return _send_once(dry_run=bool(getattr(a, "dry_run", False)))


if __name__ == "__main__":
    sys.exit(errors.run_main(main))
