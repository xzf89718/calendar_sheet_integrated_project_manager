# -*- coding: utf-8 -*-
"""错误出口（core/errors.py + core/diag 的异常退出标记）的守门测试。

这一层是"客户看不到 traceback"的保障，回归代价最高，所以每条都钉死：
  · UserError 只印"问题 / 怎么办"两行；
  · 可预期的异常（坏路径、没权限、旧库、磁盘满）都翻成人话，不抛 traceback；
  · 真正没预料到的异常才写日志，而且照样给"怎么办"；
  · 崩溃标记：正常退出盖戳，异常退出后启动能查到那条日志。
"""
import errno

import pytest


def test_user_error_renders_two_lines():
    from pm_workbench.core import errors

    err = errors.UserError("找不到库文件 a.db", "检查路径")
    text = errors.render(err)
    assert text.splitlines() == ["问题：找不到库文件 a.db", "怎么办：检查路径"]


def test_user_error_without_hint_renders_one_line():
    from pm_workbench.core import errors

    assert errors.render(errors.UserError("就一句话")) == "问题：就一句话"


def test_translate_common_errors():
    from pm_workbench.core import errors

    e = errors.translate(FileNotFoundError(2, "No such file", "x.db"))
    assert "找不到文件" in e.message and e.hint
    e = errors.translate(PermissionError(13, "denied", "x.db"))
    assert "没有权限" in e.message and e.hint
    e = errors.translate(OSError(errno.ENOSPC, "no space"))
    assert "磁盘满" in e.message and e.hint


def test_translate_need_migration_points_at_tool():
    from pm_workbench.core import db_migrate, errors

    exc = db_migrate.NeedMigration("a.db", 3, db_migrate.CURRENT_VERSION, [])
    e = errors.translate(exc)
    assert "先升级" in e.message
    assert "db_migrate" in e.hint


def test_translate_unknown_returns_none():
    from pm_workbench.core import errors

    assert errors.translate(RuntimeError("怪东西")) is None


def test_run_main_returns_zero(capsys):
    from pm_workbench.core import errors

    assert errors.run_main(lambda argv: None) == 0
    assert errors.run_main(lambda argv: 0) == 0
    assert capsys.readouterr().err == ""


def test_run_main_prints_user_error_only(capsys, tmp_path, monkeypatch):
    from pm_workbench.core import diag, errors

    monkeypatch.setattr(diag, "log_dir", lambda: str(tmp_path))

    def boom(argv):
        raise errors.UserError("库文件读不了", "换个有权限的目录")

    assert errors.run_main(boom) == 1
    err = capsys.readouterr().err
    assert "问题：库文件读不了" in err
    assert "怎么办：换个有权限的目录" in err
    assert "Traceback" not in err           # 客户永远看不到 traceback
    # 可预期错误也落日志，但文件名带 -expected，便于检索
    logs = list(tmp_path.glob("error-*-expected.log"))
    assert len(logs) == 1
    text = logs[0].read_text(encoding="utf-8")
    assert "类型：可预期" in text
    assert "换个有权限的目录" in text        # 怎么办也记下来


def test_run_main_logs_unexpected_exception(capsys, tmp_path, monkeypatch):
    from pm_workbench.core import diag, errors

    monkeypatch.setattr(diag, "log_dir", lambda: str(tmp_path))

    def boom(argv):
        raise ZeroDivisionError("division by zero")

    assert errors.run_main(boom) == 1
    err = capsys.readouterr().err
    assert "问题：程序内部出错了" in err
    assert "怎么办：" in err
    assert "Traceback" not in err
    logs = list(tmp_path.glob("error-*-unexpected.log"))
    assert len(logs) == 1
    text = logs[0].read_text(encoding="utf-8")
    assert "类型：未预期" in text
    assert "ZeroDivisionError" in text


def test_run_main_passes_system_exit_through():
    import pytest as _pytest

    from pm_workbench.core import errors

    with _pytest.raises(SystemExit) as ei:
        errors.run_main(lambda argv: (_ for _ in ()).throw(SystemExit(2)))
    assert ei.value.code == 2


def test_run_main_keyboard_interrupt_is_cancel(capsys):
    from pm_workbench.core import errors

    def boom(argv):
        raise KeyboardInterrupt

    assert errors.run_main(boom) == 130
    assert "已取消" in capsys.readouterr().err


def test_crash_marker_roundtrip(tmp_path, monkeypatch):
    from pm_workbench.core import diag

    monkeypatch.setattr(diag, "log_dir", lambda: str(tmp_path))
    assert diag.crash_since_last_exit() is None      # 没有日志 = 没崩过

    log = tmp_path / "error-20260101_000000.log"
    log.write_text("崩了", encoding="utf-8")
    assert diag.crash_since_last_exit() == str(log)

    diag.mark_clean_exit()                            # 之后正常退出过
    assert diag.crash_since_last_exit() is None

    newer = tmp_path / "error-20260102_000000.log"
    newer.write_text("又崩了", encoding="utf-8")
    import os
    import time
    time.sleep(0.01)
    os.utime(newer, None)
    assert diag.crash_since_last_exit() == str(newer)


def test_write_exception_log_tags_filename_and_header(tmp_path, monkeypatch):
    """两类错误共用日志目录：文件名后缀 + 首行"类型"都要能区分。"""
    from pm_workbench.core import diag

    monkeypatch.setattr(diag, "log_dir", lambda: str(tmp_path))
    try:
        raise ValueError("坏配置")
    except ValueError as exc:
        p1 = diag.write_exception_log(type(exc), exc, exc.__traceback__,
                                      kind="expected")
    try:
        raise RuntimeError("程序缺陷")
    except RuntimeError as exc:
        p2 = diag.write_exception_log(type(exc), exc, exc.__traceback__,
                                      kind="unexpected")
    assert p1 and p2
    assert p1.endswith("-expected.log")
    assert p2.endswith("-unexpected.log")
    assert "类型：可预期" in open(p1, encoding="utf-8").read()
    assert "类型：未预期" in open(p2, encoding="utf-8").read()
    # 传错 kind 一律按未预期算，不能丢日志
    try:
        raise RuntimeError("x")
    except RuntimeError as exc:
        p3 = diag.write_exception_log(type(exc), exc, exc.__traceback__,
                                      kind="乱写")
    assert p3.endswith("-unexpected.log")


def test_usererror_code_shows_in_render():
    """v6.29.0：错误码在问题行尾标出，方便报障时一句话定位。"""
    from pm_workbench.core import errors

    text = errors.render(errors.UserError("缺必填字段", "补上",
                                          code="MAIL-REQUIRED"))
    assert "[MAIL-REQUIRED]" in text.split("怎么办")[0]
    assert "[MAIL-REQUIRED]" not in errors.render(
        errors.UserError("x", "y"))


def test_code_written_into_error_log(tmp_path, monkeypatch):
    from pm_workbench.core import diag

    monkeypatch.setattr(diag, "log_dir", lambda: str(tmp_path))
    from pm_workbench.core import errors as E

    def boom(_argv=None):
        raise E.UserError("炸了", "怎么办", code="DB-SETUP")

    assert E.run_main(boom, []) == 1
    logs = list(tmp_path.glob("error-*.log"))
    assert logs and "DB-SETUP" in logs[0].read_text(encoding="utf-8")


def test_dialog_throttle_blocks_repeats():
    """v6.29.0：同一个错误 5 分钟内不重复弹窗（循环里抛会刷屏）。"""
    from pm_workbench.ui import dialogs

    dialogs._LAST_SHOWN.clear()
    assert dialogs.should_show("错误", "同一个", now=1000.0) is True
    assert dialogs.should_show("错误", "同一个", now=1010.0) is False
    assert dialogs.should_show("错误", "另一个", now=1011.0) is True
    assert dialogs.should_show("错误", "同一个", now=1400.0) is True
    dialogs._LAST_SHOWN.clear()
