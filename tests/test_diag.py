# -*- coding: utf-8 -*-
"""诊断与自检（v6.1.0）：错误日志落盘、`--selfcheck` 的健康检查。

客户脱离开发者自己用时，报障最容易丢信息——这里保证两件事：
① 界面/启动期崩溃都写 `logs/error-*.log`（带版本、系统、解释器、库路径）；
② 一条命令能自检目录可写、库版本、可选依赖。
"""
import sqlite3

import pytest

import pm_workbench.core.db as db_mod
from pm_workbench.core import diag


@pytest.fixture()
def workdir(tmp_path, monkeypatch):
    """把日志目录挪到 tmp（BASE_DIR 是模块级名字，得打补丁）。"""
    monkeypatch.setattr(diag.config, "BASE_DIR", str(tmp_path))
    return tmp_path


def test_exception_log_is_written_with_env_info(workdir):
    try:
        raise ValueError("模拟崩溃")
    except ValueError as e:
        path = diag.write_exception_log(type(e), e, e.__traceback__,
                                        {"数据库": "A.db"})
    assert path is not None and path.endswith(".log")
    text = open(path, encoding="utf-8").read()
    assert "ValueError" in text and "模拟崩溃" in text
    assert "版本：" in text and "系统：" in text and "解释器：" in text
    assert "数据库：A.db" in text
    assert (workdir / "logs").is_dir()


def test_exception_log_falls_back_when_dir_is_a_file(cfg, tmp_path,
                                                     monkeypatch):
    """logs 位置被同名文件占住：写不出去要返回 None，不许把原异常盖掉。"""
    (tmp_path / "logs").write_text("x", encoding="utf-8")
    monkeypatch.setattr(diag.config, "BASE_DIR", str(tmp_path))
    try:
        raise RuntimeError("boom")
    except RuntimeError as e:
        assert diag.write_exception_log(type(e), e, e.__traceback__) is None


def test_selfcheck_ok_on_fresh_dir(workdir, cfg):
    problems, notes = diag.selfcheck()
    assert problems == []
    assert any("基础目录可写" in n for n in notes)
    assert any("数据库还没建" in n for n in notes)


def test_selfcheck_reports_old_schema(workdir, cfg, monkeypatch):
    """旧结构的库必须点名"先跑 db_migrate upgrade"，而不是让人去猜。"""
    path = workdir / cfg.db_name
    db_mod.Database(str(path)).close()          # 先有个空的当前版库
    monkeypatch.setattr(diag.db_migrate, "plan",
                        lambda conn: (3, [(3, "加父指针表")]))
    problems, _notes = diag.selfcheck()
    assert any("旧结构" in p and "db_migrate upgrade" in p for p in problems)

def test_selfcheck_reports_missing_and_extra_columns(workdir, cfg):
    """库缺列 → 自检点名 + 指路；多出来的列 → 提示可能是改名。"""
    import sqlite3

    path = workdir / cfg.db_name
    db_mod.Database(str(path)).close()
    conn = sqlite3.connect(str(path))
    with conn:
        conn.execute("ALTER TABLE snapshots DROP COLUMN note")
        conn.execute("ALTER TABLE snapshots ADD COLUMN 旧列 TEXT")
    conn.close()

    problems, _notes = diag.selfcheck()
    joined = chr(10).join(problems)
    assert "note" in joined and "db_migrate upgrade" in joined
    assert "旧列" in joined



def test_fmt_size_and_fts_status(monkeypatch, tmp_path):
    """索引体积人话：<1MB 用 KB；fts_status 报条数+体积+关掉能省多少。"""
    from pm_workbench.core import diag

    assert diag.fmt_size(512) == "1 KB"
    assert diag.fmt_size(300 * 1024) == "300 KB"
    assert diag.fmt_size(5 * 1048576) == "5.0 MB"
    monkeypatch.setattr(diag.config, "BASE_DIR", str(tmp_path))
    assert "库还没建" in diag.fts_status("nope.db")


def test_fts_status_reports_missing_rows(monkeypatch, tmp_path):
    """自检要能看出"索引缺行"：条数对不代表索引对（v6.19.2）。"""
    import sqlite3
    from pm_workbench.core import diag
    import pm_workbench.core.db as db_mod
    import conftest

    p = tmp_path / "fields.json"
    data = conftest.minimal_config_data(
        search={"fts": True, "fts_fields": ["followup_note"]})
    p.write_text(__import__("json").dumps(data, ensure_ascii=False),
                 encoding="utf-8")
    import pm_workbench.core.config as config
    c = config.Config(path=str(p))
    conftest._patch_cfg(monkeypatch, c)
    monkeypatch.setattr(diag.config, "BASE_DIR", str(tmp_path))
    monkeypatch.setattr(diag.config, "CFG", c)

    database = db_mod.Database(str(tmp_path / "d.db"))
    try:
        database.create_project(manufacturer="甲",
                                followup_note="上周已发报价单")
    finally:
        database.close()
    assert "缺" not in diag.fts_status("d.db")       # 刚建库：覆盖对得上

    conn = sqlite3.connect(str(tmp_path / "d.db"))
    conn.execute("INSERT INTO snapshots_fts(snapshots_fts) VALUES('delete-all')")
    conn.commit()
    conn.close()
    out = diag.fts_status("d.db")
    assert "缺 1 行" in out and "db_migrate reindex" in out


def test_sanitize_argv_masks_secrets(monkeypatch):
    """v6.29.0：错误日志里的命令行要脱敏，`--password xxx` 不能原样落盘。"""
    from pm_workbench.core import errors
    masked = errors.sanitize_argv(
        ["config", "--password", "s3cret", "--token=abc123", "--user", "me@x.com"])
    assert "s3cret" not in masked and "abc123" not in masked
    assert "me@x.com" in masked
    assert masked.count("***") == 2


def test_doctor_bundle_has_last_failure(tmp_path, monkeypatch):
    """诊断包里带最近一次失败（含脱敏命令行与怎么办）。"""
    from pm_workbench.core import diag

    logs = tmp_path / "logs"
    logs.mkdir()
    (logs / "error-20261210_101010-1-unexpected.log").write_text(
        "类型：未预期\n命令行：main.py --password ***\n怎么办：看这里\n",
        encoding="utf-8")
    monkeypatch.setattr(diag, "log_dir", lambda: str(logs))
    out = logs / "doctor.zip"
    path = diag.write_doctor_bundle(out=str(out))
    assert path
    import zipfile
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        assert "last-failure.txt" in names
        text = z.read("last-failure.txt").decode("utf-8")
        assert "--password ***" in text
