# -*- coding: utf-8 -*-
# 职责：把"每天发一次待跟进摘要"挂进系统的计划任务——Windows 用 schtasks，
#   macOS/Linux 给一行 crontab（不擅自改用户的 crontab）。
# 对外入口：TASK_NAME、command()、cron_line()、install()、uninstall()、
#   status()、pause()、resume()。
# 依赖：标准库 subprocess/sys/os；Windows 的 schtasks 命令。
# 约束：只增删/启停**自己那一条**任务（名字固定 pm_workbench_mail），不碰别人的；
#   失败翻成 UserError（带"怎么办"），不抛 traceback。
import os
import subprocess
import sys

from pm_workbench.core.errors import UserError

TASK_NAME = "pm_workbench_mail"


# 计划任务要跑的那条命令：用当前解释器直接跑模块，不依赖 PATH 上的 mail 短命令
def command() -> str:
    exe = sys.executable or "python"
    return f'"{exe}" -m pm_workbench.tools.mail send'


def _weekdays_only() -> bool:
    from pm_workbench.tools.mail import mail_core
    try:
        return bool(mail_core.load_config().get("weekdays_only", True))
    except Exception:
        return True


def cron_line(at: str = "09:00", weekdays_only: bool = True) -> str:
    hour, _, minute = at.partition(":")
    exe = sys.executable or "python"
    dow = "1-5" if weekdays_only else "*"
    return (f"{int(minute or 0)} {int(hour)} * * {dow} {exe} "
            f"-m pm_workbench.tools.mail send  # pm_workbench 待跟进摘要")


def _run(args: list) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")


def install(at: str = "09:00") -> str:
    if os.name != "nt":
        return cron_line(at)
    hour, _, minute = at.partition(":")
    try:
        h, m = int(hour), int(minute or 0)
    except ValueError:
        raise UserError(f"时间写成 HH:MM 才认：{at}",
                        "例如 --at 09:00 或 --at 18:30", code="MAIL-SCHEDULE") from None
    if _weekdays_only():
        args = ["schtasks", "/Create", "/SC", "WEEKLY", "/D",
                "MON,TUE,WED,THU,FRI", "/ST", f"{h:02d}:{m:02d}",
                "/TN", TASK_NAME, "/TR", command(), "/F"]
    else:
        args = ["schtasks", "/Create", "/SC", "DAILY", "/ST",
                f"{h:02d}:{m:02d}", "/TN", TASK_NAME, "/TR", command(), "/F"]
    r = _run(args)
    if r.returncode != 0:
        raise UserError(
            f"注册计划任务失败（schtasks 退出码 {r.returncode}）",
            "用管理员身份重开终端再试；或看 schtasks /Query 里是否已有同名任务",
            detail=(r.stdout or "") + (r.stderr or ""), code="MAIL-SCHEDULE")
    when = "工作日" if _weekdays_only() else "每天"
    return f"已注册：{when} {h:02d}:{m:02d} 执行 mail send（任务名 {TASK_NAME}）"


def uninstall() -> str:
    if os.name != "nt":
        return "非 Windows：把 crontab 里那条 pm_workbench 行删掉即可"
    r = _run(["schtasks", "/Delete", "/TN", TASK_NAME, "/F"])
    if r.returncode != 0:
        raise UserError(
            "没有找到这个计划任务（可能本来就没装）",
            f"用 schtasks /Query /TN {TASK_NAME} 确认一下",
            detail=(r.stdout or "") + (r.stderr or ""), code="MAIL-SCHEDULE")
    return f"已删除计划任务：{TASK_NAME}"


def status() -> str:
    if os.name != "nt":
        return ("非 Windows：把下面这行加进 crontab -e：\n"
                + cron_line() + "\n（本工具不会自动改你的 crontab）")
    r = _run(["schtasks", "/Query", "/TN", TASK_NAME, "/FO", "LIST"])
    if r.returncode != 0:
        return f"还没注册（任务名 {TASK_NAME}）——用 mail schedule install 装上"
    return (r.stdout or "").strip()


# 暂停 = 禁用任务（随时 resume）；"只想跳过今天"就今天 pause、明天 resume
def pause() -> str:
    if os.name != "nt":
        return "非 Windows：把 crontab 那行前面加 # 注释掉即可（等于暂停）"
    r = _run(["schtasks", "/Change", "/TN", TASK_NAME, "/DISABLE"])
    if r.returncode != 0:
        raise UserError("暂停失败（任务可能没装）",
                        f"先 mail schedule status 看看，或 mail schedule install 装一次",
                        detail=(r.stdout or "") + (r.stderr or ""), code="MAIL-SCHEDULE")
    return f"已暂停：{TASK_NAME}（要恢复用 mail schedule resume）"


def resume() -> str:
    if os.name != "nt":
        return "非 Windows：把 crontab 那行的 # 去掉即可"
    r = _run(["schtasks", "/Change", "/TN", TASK_NAME, "/ENABLE"])
    if r.returncode != 0:
        raise UserError("恢复失败（任务可能没装）",
                        "先 mail schedule status 看看，必要时重装",
                        detail=(r.stdout or "") + (r.stderr or ""), code="MAIL-SCHEDULE")
    return f"已恢复：{TASK_NAME}"
