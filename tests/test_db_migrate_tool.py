# -*- coding: utf-8 -*-
"""迁移工具（v5.20.0）：主程序只提示、`python -m pm_workbench.core.db_migrate` 才是唯一迁移入口。

钉住三件事：
① `Database(path)` **默认不迁移**，旧库抛 NeedMigration 且文件一个字节不动；
② `status` / `--dry-run` 只读；`upgrade` 才动手，且先备份；
③ 各历史结构的库能被 `detect_version()` 认出来。
"""
import hashlib
import sqlite3

import pytest

import pm_workbench.core.db as db_mod
import pm_workbench.core.db_migrate as db_migrate
from pm_workbench.core.db_migrate import __main__ as cli

ROOT_FIXTURES = db_mod.os.path.join("tests", "fixtures")


def _sha(path) -> str:
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def _copy(tmp_path, name):
    import shutil
    src = f"{ROOT_FIXTURES}/{name}"
    dst = tmp_path / name
    shutil.copy2(src, dst)
    return dst


@pytest.mark.parametrize("name,expect", [
    ("db_v0_legacy.db", 0),
    ("db_v1.db", 1),
    ("db_v2.db", 2),
    ("db_v3.db", 3),
])
def test_detect_version_on_golden_fixtures(tmp_path, name, expect):
    """每类历史结构都能被认出版本（版本号丢了也要认得出）。"""
    p = _copy(tmp_path, name)
    conn = sqlite3.connect(str(p))
    conn.execute("PRAGMA user_version=0")       # 再狠一点：版本号也抹掉
    conn.commit()
    try:
        assert db_migrate.detect_version(conn) == expect
    finally:
        conn.close()


def test_database_defaults_to_no_migration(tmp_path):
    """主程序/子模块开库：只提示，不动库。"""
    p = _copy(tmp_path, "db_v3.db")
    before = _sha(str(p))
    with pytest.raises(db_migrate.NeedMigration) as ei:
        db_mod.Database(str(p))
    exc = ei.value
    assert exc.from_version == 3
    assert exc.to_version == db_migrate.CURRENT_VERSION
    assert [v for v, _d, _f in exc.steps] ==         list(range(4, db_migrate.CURRENT_VERSION + 1))
    assert _sha(str(p)) == before               # 一个字节没动
    assert not list(tmp_path.glob("*.backup_*.db"))


def test_database_can_migrate_when_explicitly_allowed(tmp_path):
    p = _copy(tmp_path, "db_v3.db")
    d = db_mod.Database(str(p), migrate=True)
    try:
        assert d.conn.execute("PRAGMA user_version").fetchone()[0] == \
            db_migrate.CURRENT_VERSION
        assert d.conn.execute(
            "SELECT COUNT(*) FROM snapshot_parents").fetchone()[0] >= 0
    finally:
        d.close()
    assert len(list(tmp_path.glob("*.backup_*.db"))) == 1


def test_hint_tells_where_to_migrate():
    exc = db_migrate.NeedMigration("D:/x/sales_pm.db", 2, 4,
                                   [(3, "加父指针", None), (4, "加父指针表", None)])
    text = db_migrate.hint(exc)
    assert "还是旧结构（v2 → v4）" in text
    assert "数据没有动" in text
    assert "db_migrate upgrade" in text
    assert "sales_pm.db" in text
    assert "v3：加父指针" in text and "v4：加父指针表" in text
    assert "--dry-run" in text


def test_plan_is_readonly(tmp_path):
    p = _copy(tmp_path, "db_v2.db")
    before = _sha(str(p))
    conn = sqlite3.connect(str(p))
    try:
        version, todo = db_migrate.plan(conn)
        assert version == 2
        assert [v for v, _d, _f in todo] ==             list(range(3, db_migrate.CURRENT_VERSION + 1))
        pending = db_migrate.describe_pending(conn)
        assert pending[0] == "v3：新增 parent_id 父快照指针，按时间序回填历史链"
        assert len(pending) == db_migrate.CURRENT_VERSION - 2
    finally:
        conn.close()
    assert _sha(str(p)) == before


def test_newer_db_is_refused(tmp_path):
    p = _copy(tmp_path, "db_v3.db")
    conn = sqlite3.connect(str(p))
    conn.execute(f"PRAGMA user_version={db_migrate.CURRENT_VERSION + 1}")
    conn.commit()
    conn.close()
    with pytest.raises(db_migrate.MigrationError) as ei:
        db_mod.Database(str(p))
    assert "比当前程序支持的" in str(ei.value)


# ---------- CLI：status / upgrade ----------

def test_cli_status_is_readonly(tmp_path, capsys):
    p = _copy(tmp_path, "db_v3.db")
    before = _sha(str(p))
    assert cli.main(["status", str(p)]) == 0
    out = capsys.readouterr().out
    assert "当前结构版本：v3" in out
    assert f"需要升 {db_migrate.CURRENT_VERSION - 3} 步" in out
    assert "db_migrate upgrade" in out
    assert _sha(str(p)) == before


def test_cli_upgrade_dry_run_does_nothing(tmp_path, capsys):
    p = _copy(tmp_path, "db_v3.db")
    before = _sha(str(p))
    assert cli.main(["upgrade", str(p), "--dry-run"]) == 0
    assert "库文件没有改动" in capsys.readouterr().out
    assert _sha(str(p)) == before
    assert not list(tmp_path.glob("*.backup_*.db"))


def test_cli_upgrade_runs_and_backs_up(tmp_path, capsys):
    p = _copy(tmp_path, "db_v3.db")
    assert cli.main(["upgrade", str(p), "--yes"]) == 0
    out = capsys.readouterr().out
    assert "迁移完成" in out
    assert len(list(tmp_path.glob("*.backup_*.db"))) == 1
    conn = sqlite3.connect(str(p))
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == \
            db_migrate.CURRENT_VERSION
    finally:
        conn.close()


def test_cli_upgrade_on_current_db_is_noop(tmp_path, capsys):
    p = _copy(tmp_path, "db_v3.db")
    assert cli.main(["upgrade", str(p), "--yes"]) == 0
    capsys.readouterr()
    assert cli.main(["upgrade", str(p), "--yes"]) == 0
    assert "不需要迁移" in capsys.readouterr().out
    assert len(list(tmp_path.glob("*.backup_*.db"))) == 1     # 不重复备份


def test_cli_missing_file(tmp_path, capsys):
    missing = str(tmp_path / "没有.db")
    assert cli.main(["status", missing]) == 1
    assert "库文件不存在" in capsys.readouterr().err
    assert cli.main(["upgrade", missing, "--yes"]) == 1
    assert "库文件不存在" in capsys.readouterr().err


def test_cli_status_on_newer_db(tmp_path, capsys):
    p = _copy(tmp_path, "db_v3.db")
    conn = sqlite3.connect(str(p))
    conn.execute(f"PRAGMA user_version={db_migrate.CURRENT_VERSION + 1}")
    conn.commit()
    conn.close()
    assert cli.main(["status", str(p)]) == 1
    assert "比当前程序新" in capsys.readouterr().err


# ---------- 交互确认：只问一次，答 n 就不动库 ----------
class _FakeTty:
    def isatty(self):
        return True


def test_cli_upgrade_asks_exactly_once(tmp_path, capsys, monkeypatch):
    p = _copy(tmp_path, "db_v3.db")
    monkeypatch.setattr(cli.sys, "stdin", _FakeTty())
    prompts = []

    def fake_input(prompt=""):
        prompts.append(prompt)
        return "y"

    monkeypatch.setattr("builtins.input", fake_input)
    assert cli.main(["upgrade", str(p)]) == 0
    assert len(prompts) == 1                 # 不能先空吃一次回车再问 Y/N
    assert "确认执行" in prompts[0]
    assert "迁移完成" in capsys.readouterr().out


def test_cli_upgrade_declining_keeps_db(tmp_path, capsys, monkeypatch):
    p = _copy(tmp_path, "db_v3.db")
    before = _sha(str(p))
    monkeypatch.setattr(cli.sys, "stdin", _FakeTty())
    monkeypatch.setattr("builtins.input", lambda prompt="": "n")
    assert cli.main(["upgrade", str(p)]) == 1
    assert "已取消" in capsys.readouterr().out
    assert _sha(str(p)) == before
    assert not list(tmp_path.glob("*.backup_*.db"))
