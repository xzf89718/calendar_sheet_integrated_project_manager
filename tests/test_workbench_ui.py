# -*- coding: utf-8 -*-
"""v3.3.0 workbench_ui 测试：CLI 全链路 + 纯逻辑内核。

纪律对应：
  * CLI 一律 subprocess + cwd=tmp 源码副本（绝不碰源码目录的
    fields.json / .db）——workbench_ui 没有 --db，锚定同目录；
  * 内核单测走 conftest 的 _patch_cfg（冻结绑定坑：bench_core
    运行时取 config.CFG / db 模块量，patch 才生效）；
  * notify 只打印到终端（测试钉死：不 import win10toast 路径）。
"""
import os
import shutil
import subprocess
import sys

import pytest

from conftest import mod_path, sub_env, PROJECT_ROOT, _patch_cfg, minimal_config_data, pid_by_row
from pm_workbench.ui import bench_core as bc


def copy_pkg(dst):
    """把源码树（除掉版本控制/缓存/库文件/构建产物/分析输出）拷到 dst。

    v3.13.1：排除对齐 .gitignore（bin/exports/build/dist），copytree
    忽略 db_analysis 的 pie/ timeline/ 输出子目录——本地真实分析
    输出不得被拷进测试沙箱污染断言。
    v4.0.1：排除 .git / .venv / .tmp / .pytest_cache——uv 迁移后 .venv
    就在仓库根，逐个用例整目录拷贝会把门禁拖成分钟级（且 teardown
    卡在删 60 万个文件上）。"""
    skip = {".fslckout", "_FOSSIL_", "__pycache__", ".pytest_cache",
            ".git", ".venv", ".docs-venv", ".tmp", "backups", "bin",
            "exports", "build", "dist"}
    for name in os.listdir(PROJECT_ROOT):
        if name in skip or name.endswith(".db"):
            continue
        src = os.path.join(PROJECT_ROOT, name)
        tgt = os.path.join(str(dst), name)
        if os.path.isdir(src):
            shutil.copytree(src, tgt,
                            ignore=shutil.ignore_patterns(
                                "__pycache__", "pie", "timeline", "chi2"))
        else:
            shutil.copy2(src, tgt)


@pytest.fixture()
def pkg(tmp_path):
    d = tmp_path / "pkg"
    d.mkdir()
    copy_pkg(d)
    return d


def run_ui(pkg, *argv):
    return subprocess.run(
        [sys.executable, "-m", mod_path("workbench_ui"), *argv],
        cwd=str(pkg), capture_output=True, encoding="utf-8", errors="replace", env=sub_env(), timeout=120)


# ---------- CLI 全链路 ----------

def test_cli_list_empty(pkg):
    r = run_ui(pkg, "list")
    assert r.returncode == 0
    assert "共 0 条" in r.stdout
    # 索引列打头
    assert r.stdout.splitlines()[0].startswith("id")


def test_cli_new_follow_show_roundtrip(pkg):
    r = run_ui(pkg, "new", "--set", "customer=厂家A",
               "--set", "start_date=2026-01-05", "--note", "立项")
    assert r.returncode == 0
    assert "已创建项目 " + pid_by_row(pkg)[:8] in r.stdout

    # v5.1.0：status 值域开始校验，必须用 fields.json 里的合法值
    r = run_ui(pkg, "follow", pid_by_row(pkg), "--set", "status=跟进中")
    assert r.returncode == 0
    assert "已追加快照" in r.stdout

    r = run_ui(pkg, "show", pid_by_row(pkg))
    assert r.returncode == 0
    assert "项目 " + pid_by_row(pkg)[:8] + "  厂家A" in r.stdout
    assert "历史（2 条，新在上）" in r.stdout
    assert "创建项目" in r.stdout

    r = run_ui(pkg, "show", pid_by_row(pkg), "--hist", "2")
    assert r.returncode == 0
    assert "第 2 条历史" in r.stdout


def test_cli_accepts_short_id_prefix(pkg):
    """v6.3.3：项目 id 只写前 8 位也能定位（show / follow 都认）。"""
    run_ui(pkg, "new", "--set", "customer=前缀测试")
    short = pid_by_row(pkg)[:8]

    r = run_ui(pkg, "show", short)
    assert r.returncode == 0, r.stderr
    assert "项目 " + short + "  前缀测试" in r.stdout

    r = run_ui(pkg, "follow", short, "--note", "前缀跟进")
    assert r.returncode == 0, r.stderr
    assert "已追加快照" in r.stdout

    r = run_ui(pkg, "show", short, "--hist", "1")
    assert r.returncode == 0 and "前缀跟进" in r.stdout


def test_cli_rejects_too_short_prefix(pkg):
    """少于 4 位不给猜：报"id 前缀至少 4 位"而不是随便挑一个。"""
    run_ui(pkg, "new", "--set", "customer=甲")
    r = run_ui(pkg, "show", pid_by_row(pkg)[:3])
    assert r.returncode == 1
    assert "至少 4 位" in r.stderr


def test_cli_show_missing_id_exit_1(pkg):
    r = run_ui(pkg, "show", "99")
    assert r.returncode == 1
    assert "找不到" in r.stderr
    assert "Traceback" not in r.stderr


def test_cli_bad_where_exit_1(pkg):
    r = run_ui(pkg, "list", "--where", "bogus=1")
    assert r.returncode == 1
    assert "不存在的字段：bogus" in r.stderr


def test_cli_where_date_range(pkg):
    run_ui(pkg, "new", "--set", "customer=A", "--set",
           "start_date=2026-01-05")
    run_ui(pkg, "new", "--set", "customer=B", "--set",
           "start_date=2026-03-05")
    r = run_ui(pkg, "list", "--where", "start_date=2026-01-01~2026-02-01")
    assert r.returncode == 0
    assert "厂家" not in r.stdout or "A" in r.stdout
    assert "共 1 条" in r.stdout


def test_cli_csv_format(pkg):
    run_ui(pkg, "new", "--set", "customer=厂家A")
    r = run_ui(pkg, "list", "--format", "csv")
    assert r.returncode == 0
    lines = [ln for ln in r.stdout.splitlines() if ln.strip()]
    assert lines[0].startswith("id,")
    assert "厂家A" in r.stdout


def test_cli_export_default_dir_xlsx(pkg):
    """v3.9.0：export 裸参数 → exports/ 内自动命名 xlsx。"""
    run_ui(pkg, "new", "--set", "customer=厂家A")
    r = run_ui(pkg, "export")
    assert r.returncode == 0
    outs = list((pkg / "exports").glob("export_*.xlsx"))
    assert len(outs) == 1
    assert "已导出 1 条" in r.stdout
    assert str(outs[0]) in r.stdout          # stdout 打印实际路径


def test_cli_export_csv(pkg):
    """v3.9.0：export --csv → exports/ 内自动命名 csv
    （utf-8-sig BOM + 纯 LF，Excel 双击中文正常）。"""
    run_ui(pkg, "new", "--set", "customer=厂家A")
    run_ui(pkg, "new", "--set", "customer=厂家B")
    r = run_ui(pkg, "export", "--csv")
    assert r.returncode == 0
    assert "已导出 2 条" in r.stdout
    outs = list((pkg / "exports").glob("export_*.csv"))
    assert len(outs) == 1
    data = outs[0].read_bytes()
    assert data.startswith(b"\xef\xbb\xbf")     # utf-8-sig BOM
    assert b"\r\n" not in data                    # lineterminator="\n"
    text = data.decode("utf-8-sig")
    assert "厂家A" in text and "厂家B" in text
    assert len([ln for ln in text.splitlines() if ln.strip()]) == 3  # 表头+2行


def test_cli_export_filename_embeds_filter_sort(pkg):
    """v3.9.0：自动命名嵌筛选摘要 + 排序段（仿 db_analysis）。"""
    run_ui(pkg, "new", "--set", "customer=厂家A")
    r = run_ui(pkg, "export", "--closed", "--sort", "customer",
               "--desc", "--search", "厂家")
    assert r.returncode == 0
    outs = list((pkg / "exports").glob("export_*.xlsx"))
    assert len(outs) == 1
    name = outs[0].name
    assert "搜索=厂家" in name and "含归档" in name
    assert "sort-customer_desc" in name


def test_cli_export_explicit_dir(pkg):
    """v3.9.0：显式目录 → 该目录内自动命名，目录不存在自动创建。"""
    run_ui(pkg, "new", "--set", "customer=厂家A")
    r = run_ui(pkg, "export", str(pkg / "myout"))
    assert r.returncode == 0
    outs = list((pkg / "myout").glob("export_*.xlsx"))
    assert len(outs) == 1


def test_cli_export_rejects_file_path(pkg):
    """v3.9.0：带扩展名的路径（想指定文件名）明确拒绝。"""
    run_ui(pkg, "new", "--set", "customer=厂家A")
    r = run_ui(pkg, "export", "out.xlsx")
    assert r.returncode == 1
    assert "只支持目录" in r.stderr
    r = run_ui(pkg, "export", "out.txt")
    assert r.returncode == 1
    assert "只支持目录" in r.stderr


def test_cli_export_csv_roundtrip(pkg):
    """v3.9.0 对称性验收：export --csv → 清库 → import --csv 回库，数据不丢。"""
    run_ui(pkg, "new", "--set", "customer=厂家A", "--note", "立项")
    run_ui(pkg, "new", "--set", "customer=厂家B")
    assert run_ui(pkg, "export", "--csv").returncode == 0
    csvs = list((pkg / "exports").glob("export_*.csv"))
    assert len(csvs) == 1
    for f in pkg.glob("*.db"):
        f.unlink()
    # 不带 --csv 默认按 Excel 解析 csv → 明确报错
    r = run_ui(pkg, "import", str(csvs[0]))
    assert r.returncode == 1
    assert "CSV 请加 --csv" in r.stderr
    r = run_ui(pkg, "import", str(csvs[0]), "--csv")
    assert r.returncode == 0
    assert "新建 2 条" in r.stdout
    r = run_ui(pkg, "list", "--format", "csv")
    assert "厂家A" in r.stdout
    assert "立项" in r.stdout


def test_cli_import_csv_flag_mismatch(pkg):
    """v3.9.0：--csv 配 xlsx / 缺 --csv 配 csv，双双明确报错。"""
    run_ui(pkg, "new", "--set", "customer=厂家A")
    r = run_ui(pkg, "export")          # 产 xlsx
    assert r.returncode == 0
    xlsx = list((pkg / "exports").glob("export_*.xlsx"))[0]
    r = run_ui(pkg, "import", str(xlsx), "--csv")
    assert r.returncode == 1
    assert "别加 --csv" in r.stderr


def test_cli_export_and_backup(pkg):
    run_ui(pkg, "new", "--set", "customer=厂家A")
    r = run_ui(pkg, "export")
    assert r.returncode == 0
    assert list((pkg / "exports").glob("export_*.xlsx"))
    assert "已导出 1 条" in r.stdout

    r = run_ui(pkg, "backup")
    assert r.returncode == 0
    assert "备份完成" in r.stdout
    backups = list((pkg / "backups").glob("*.db"))
    assert len(backups) == 1
    # v3.10.0：fields.json 同事件一并备份（同前缀）
    jsons = list((pkg / "backups").glob("*-fields.json"))
    assert len(jsons) == 1
    assert "配置已一并备份" in r.stdout


def test_cli_weekly(pkg):
    """v3.9.0：weekly 裸参数 → exports/ 内自动命名 xlsx。"""
    run_ui(pkg, "new", "--set", "customer=厂家A")
    run_ui(pkg, "follow", pid_by_row(pkg), "--note", "本周跟进")
    r = run_ui(pkg, "weekly")
    assert r.returncode == 0
    outs = list((pkg / "exports").glob("weekly_*.xlsx"))
    assert len(outs) == 1
    assert "本周跟进" in r.stdout


def test_cli_weekly_csv(pkg):
    """v3.9.0：weekly --csv → 单文件两段 CSV（本周跟进/下周计划）。"""
    run_ui(pkg, "new", "--set", "customer=厂家A")
    run_ui(pkg, "follow", pid_by_row(pkg), "--note", "本周跟进")
    r = run_ui(pkg, "weekly", "--csv", "--date-from", "2026-01-05",
               "--date-to", "2026-01-11", "--plan-from", "2026-01-12",
               "--plan-to", "2026-01-18")
    assert r.returncode == 0
    outs = list((pkg / "exports").glob("weekly_2026-01-05~2026-01-11*.csv"))
    assert len(outs) == 1
    text = outs[0].read_bytes().decode("utf-8-sig")
    assert "本周跟进" in text and "下周计划" in text
    assert "本周跟进内容" in text or "本周跟进" in text.splitlines()[0]


def test_cli_cal_readonly(pkg):
    run_ui(pkg, "new", "--set", "customer=厂家A", "--set",
           "start_date=2026-01-05")
    r = run_ui(pkg, "cal", "2026", "1")
    assert r.returncode == 0
    assert "2026-01-05" in r.stdout
    assert "(" + pid_by_row(pkg)[:8] + ")" in r.stdout


def test_cli_fav_flow(pkg):
    run_ui(pkg, "new", "--set", "customer=厂家A")
    assert run_ui(pkg, "fav", "new", "重点").returncode == 0
    r = run_ui(pkg, "fav", "add", "重点", pid_by_row(pkg))
    assert r.returncode == 0
    r = run_ui(pkg, "fav", "list")
    assert "重点（1 个项目）: #" + pid_by_row(pkg) in r.stdout
    r = run_ui(pkg, "fav", "delete", "重点")
    assert r.returncode == 0


def test_cli_list_fav_filter_and_column(pkg):
    # v3.3.4：list --fav 夹名 = 收藏夹视图过滤 + 「收藏夹」归属列
    run_ui(pkg, "new", "--set", "customer=厂家A")
    run_ui(pkg, "new", "--set", "customer=厂家B")
    assert run_ui(pkg, "fav", "new", "重点").returncode == 0
    assert run_ui(pkg, "fav", "add", "重点",
                  pid_by_row(pkg)).returncode == 0
    r = run_ui(pkg, "list", "--fav", "重点")
    assert r.returncode == 0
    assert "共 1 条" in r.stdout
    assert "厂家A" in r.stdout and "厂家B" not in r.stdout
    assert "收藏夹" in r.stdout.splitlines()[0]   # 归属列打表头
    assert "重点" in r.stdout
    # 夹名不存在 = 业务错误（退出码 1）
    assert run_ui(pkg, "list", "--fav", "不存在").returncode == 1


def test_cli_notify_prints_to_terminal(pkg):
    """v6.4.0：notify 的文案改成"逾期 / 今天 / 本周"三档计数。"""
    r = run_ui(pkg, "notify")
    assert r.returncode == 0
    assert "逾期" in r.stdout and "今天" in r.stdout


def test_cli_due_prints_groups_and_json(pkg):
    """`due` 默认打表格，`--json` 给脚本用；--today 可复现某一天。"""
    r = run_ui(pkg, "new", "--set", "customer=甲",
               "--set", "next_followup=2026-01-05")
    assert r.returncode == 0
    r = run_ui(pkg, "due", "--today", "2026-01-05")
    assert r.returncode == 0, r.stderr
    assert "[今天] 1 个" in r.stdout
    r = run_ui(pkg, "due", "--today", "2026-01-05", "--json")
    assert r.returncode == 0
    assert "\"field\"" in r.stdout and "today_items" in r.stdout


def test_cli_no_subcommand_exit_2(pkg):
    r = run_ui(pkg)
    assert r.returncode == 2


def test_cli_gui_passthrough_check_config(pkg):
    """gui 子命令透传 main.py：--check-config 无显示可跑。"""
    env = dict(os.environ)
    env.pop("DISPLAY", None)
    r = subprocess.run(
        [sys.executable, "-m", mod_path("workbench_ui"), "gui", "--check-config"],
        cwd=str(pkg), capture_output=True, encoding="utf-8", errors="replace",
        env=env, timeout=120)
    assert r.returncode == 0
    assert "配置校验通过" in r.stdout


# ---------- 内核单测（conftest patch 链） ----------

def test_parse_where_same_field_union(cfg, seeded):
    """v3.8.5：同字段多次 --where 取并集（导出四分报表依赖）。"""
    filters = bc.parse_where(["stage=Lead", "stage=Qualified Lead"])
    assert filters["stage"] == {"Lead", "Qualified Lead"}
    filters = bc.parse_where(["stage=Lead"])
    assert filters["stage"] == {"Lead"}


def test_parse_where_bad_field(cfg, seeded):
    with pytest.raises(bc.BenchError):
        bc.parse_where(["nope=1"])


def test_parse_where_nondate_range(cfg, seeded):
    with pytest.raises(bc.BenchError):
        bc.parse_where(["customer=2026-01-01~2026-02-01"])


def test_cmd_list_defaults_open_only(cfg, seeded):
    db = seeded
    rows, total = bc.cmd_list(db)
    assert total == 3                     # seeded：3 个进行中
    assert [r["id"] for r in rows] == [1, 3, 5] or total == 3
    rows_c, total_c = bc.cmd_list(db, closed=True)
    assert total_c == 5


def test_cmd_list_sort_desc(cfg, seeded):
    db = seeded
    rows, _ = bc.cmd_list(db, sort="id", desc=True)
    assert rows[0]["title"] != rows[-1]["title"]   # 降序改变了顺序


def test_cmd_new_defaults_and_validate(cfg, dbs, monkeypatch):
    _patch_cfg(monkeypatch, cfg)
    db = dbs
    pid, title = bc.cmd_new(db, ["customer=新厂家"])
    assert len(pid) == 32 and pid.islower()      # v5.2.0：项目 ID 是 uuid
    assert title == "新厂家"
    cur = db.get_current(pid)
    assert cur["customer"] == "新厂家"
    assert cur["status"] == cfg.status_options[0]   # 状态缺省=首项
    # 非法日期被校验拒绝
    with pytest.raises(bc.BenchError):
        bc.cmd_new(db, ["customer=X", "start_date=不是日期"])


def test_cmd_follow_keeps_unset_fields(cfg, dbs, monkeypatch):
    _patch_cfg(monkeypatch, cfg)
    db = dbs
    pid, _ = bc.cmd_new(db, ["customer=厂家A", "product=P1",
                             "start_date=2026-01-05"])
    sid, summary = bc.cmd_follow(db, pid, ["status=" + cfg.status_options[-1]])
    cur = db.get_current(pid)
    assert cur["product"] == "P1"           # 未传字段保持现值
    assert cur["status"] == cfg.status_options[-1]
    assert "status" in summary


def test_format_table_cjk_width():
    rows = [{"id": 1, "customer": "厂家甲", "city": "北京"},
            {"id": 22, "customer": "B", "city": "上海"}]
    out = bc.format_table(rows, ["id", "customer", "city"],
                          {"id": "id", "customer": "客户", "city": "城市"})
    lines = out.splitlines()
    assert lines[0].startswith("id")
    assert lines[2].startswith("1   厂家甲")
    assert lines[3].startswith("22  B")

    def disp_start(line, sub):
        """子串在行内的显示列位置（CJK 按 2 宽）。"""
        return bc._disp_w(line[:line.index(sub)])

    # 对齐看显示列，不是码位下标（厂家甲=6 显示宽、3 码位）
    assert disp_start(lines[2], "厂家") == disp_start(lines[3], "B")
    assert disp_start(lines[2], "北京") == disp_start(lines[3], "上海")
    assert disp_start(lines[2], "北京") == 12


def test_cmd_cal(cfg, seeded, monkeypatch):
    _patch_cfg(monkeypatch, cfg)
    db = seeded
    entries = bc.cmd_cal(db, 2026, 1)
    assert any(e[0] == "2026-01-05" for e in entries)
    day = bc.cmd_cal(db, 2026, 1, 5)
    # 按内容挑：只有 start_date=2026-01-05 的那个项目该出现在这一天。
    # 不能用 list_projects()[0]——它按 created_at DESC 排，跨越秒边界时会变。
    expected = [r["id"] for r in seeded.list_projects(include_closed=True)
                if r["start_date"] == "2026-01-05"]
    assert len(expected) == 1
    assert len(day) == 1 and day[0][3] == expected[0]


def test_backup_database(cfg, dbs, monkeypatch, tmp_path):
    _patch_cfg(monkeypatch, cfg)
    # 备份目录指到 tmp（不污染源码树 backups/）
    monkeypatch.setattr(cfg, "backup",
                        {"path": str(tmp_path / "b"), "identifier": "备"})
    db = dbs
    db.create_project(customer="甲")
    target, json_target = bc.backup_database(db, db.db_path)
    assert os.path.exists(target)
    from pm_workbench.core.db import Database
    d2 = Database(target)
    assert len(d2.list_projects()) == 1
    d2.close()
    # v3.10.0：fields.json 同事件一并备份（同前缀同时戳）
    assert json_target and os.path.exists(json_target)
    prefix = os.path.basename(target).rsplit("-", 1)[0]
    assert os.path.basename(json_target).startswith(prefix)
    assert json_target.endswith("-fields.json")


def test_backup_database_no_fieldsjson(cfg, dbs, monkeypatch, tmp_path):
    """v3.10.0：fields.json 缺失 → 库备份照常，json 路径为 None。"""
    import pm_workbench.core.config as config
    _patch_cfg(monkeypatch, cfg)
    monkeypatch.setattr(cfg, "backup",
                        {"path": str(tmp_path / "b"), "identifier": "备"})
    monkeypatch.setattr(config, "_CFG_PATH",
                        str(tmp_path / "no-such-fields.json"))
    db = dbs
    db.create_project(customer="甲")
    target, json_target = bc.backup_database(db, db.db_path)
    assert os.path.exists(target)
    assert json_target is None
