# -*- coding: utf-8 -*-
"""测试共享设施：最小 fields.json 配置 + 模块级全局量补丁。

背景（改测试前必读）：config.py 在 import 时即实例化 CFG 并读取
BASE_DIR/fields.json；db.py / importer.py / exporter.py 都用
"from config import CFG" 在 import 时绑定模块级引用，db.py 还用
CFG.names 冻结了 SNAPSHOT_FIELDS 与 _SCHEMA。因此每个测试在构造
Database 之前，必须把这些模块级全局量替换成本测试自己的最小配置
——这正是本文件两个 fixture 做的事。直接改源码目录里的 fields.json
来跑测试是绝对禁止的。
"""
import json
import os
import shutil
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# 短名 -> 包内模块路径（v6.0.0 起：工具在 pm_workbench.tools，配置在 core，界面在 ui）。
# 测试里跑子进程一律走 mod_path("db_copy")，别再写平铺路径。
MODULE_PATH = {
    "main": "pm_workbench",
    "workbench_ui": "pm_workbench.ui",
    "quick_config": "pm_workbench.tools.quick_config",
    "db_migrate": "pm_workbench.core.db_migrate",
}
for _name in ("db_analysis", "db_append", "db_assign", "db_copy", "db_merge",
              "db_recycled", "db_split", "weekreport_clean"):
    MODULE_PATH[_name] = "pm_workbench.tools." + _name


def mod_path(name: str) -> str:
    """短名换成 -m 用的模块路径；不认识的（已经写全的）原样返回。"""
    return MODULE_PATH.get(name, name)

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import pm_workbench.core.config as config
import pm_workbench.core.db as db
import pm_workbench.core.exporter as exporter
import pm_workbench.core.importer as importer
def minimal_config_data(**over):
    """一份能通过 validate_config_data 的最小配置。

    覆盖全部字段类型：text / int / float / date / choice / status，
    name_fields 用默认的 厂家-客户-产品。
    任何测试要变体（如 favorites 开关）用关键字覆盖顶层段。
    """
    data = {
        "product_name": "测试工作台",
        "db_name": "test.db",
        "fields": [
            {"name": "manufacturer", "label": "厂家", "type": "text"},
            {"name": "customer", "label": "客户", "type": "text"},
            {"name": "product", "label": "产品", "type": "text"},
            {"name": "amount", "label": "金额", "type": "float"},
            {"name": "qty", "label": "数量", "type": "int"},
            {"name": "start_date", "label": "开始日期", "type": "date",
             "default": "2026-01-01"},
            {"name": "next_followup", "label": "下次跟进", "type": "date"},
            {"name": "close_date", "label": "关闭日期", "type": "date"},
            # followup_note：GUI 层（main.py 周报列 / reader.py 最新跟进）
            # 有硬编码引用，最小配置必须带上这个名字
            {"name": "followup_note", "label": "跟进记录", "type": "text"},
            {"name": "stage", "label": "阶段", "type": "choice",
             "choices": ["线索", "报价", "赢单", "输单"]},
            {"name": "status", "label": "状态", "type": "status",
             "choices": ["进行中", "赢单", "输单"]},
            {"name": "note", "label": "备注", "type": "text"},
        ],
        "status_closed": ["赢单", "输单"],
        "calendar_dates": [
            {"key": "start", "field": "start_date", "label": "开始",
             "color": "#2e7d32"},
            {"key": "followup", "field": "next_followup", "label": "跟进",
             "color": "#1565c0"},
            {"key": "close", "field": "close_date", "label": "关闭",
             "color": "#c62828"},
            {"key": "append", "label": "追加", "color": "#6a1b9a"},
        ],
    }
    data.update(over)
    return data


# 子进程的统一环境：强制子进程按 UTF-8 输出，父进程也按 UTF-8 解码。
#
# 为什么必须显式指定：项目现在会在 Git Bash / MSYS 上下文里把 stdout 切成 UTF-8
# （见 console_io），而 Windows 上默认是本地代码页。两端各按各的来就会乱码或
# UnicodeDecodeError，所以测试里把两边钉死成 utf-8。
def sub_env():
    import os
    return {**os.environ, "PYTHONIOENCODING": "utf-8"}


def _patch_cfg(monkeypatch, cfg_obj):
    """把 config/db/importer/exporter 四个模块里绑死的 CFG 引用
    及相关冻结量全部指向测试配置。"""
    for mod in (db, importer, exporter):
        monkeypatch.setattr(mod, "CFG", cfg_obj)
    # reader 也在模块级绑定了 CFG / SNAPSHOT_FIELDS / LABELS
    # （from db/config import 在 import 时冻结，不补会拿到真实配置的量）
    try:
        import pm_workbench.ui.reader as reader
        monkeypatch.setattr(reader, "CFG", cfg_obj)
        monkeypatch.setattr(reader, "SNAPSHOT_FIELDS", cfg_obj.names)
        monkeypatch.setattr(reader, "LABELS", cfg_obj.labels)
    except ImportError:
        pass
    monkeypatch.setattr(config, "CFG", cfg_obj)
    monkeypatch.setattr(db, "SNAPSHOT_FIELDS", cfg_obj.names)
    monkeypatch.setattr(db, "STATUS_OPTIONS", cfg_obj.status_options)
    monkeypatch.setattr(db, "MILESTONES",
                        cfg_obj.choice_fields.get("milestone", []))
    monkeypatch.setattr(db, "_SCHEMA", db._schema_sql())
    # exporter 模块级列缓存（COLS/HEADS 在 import 时冻结，一并刷新）
    monkeypatch.setattr(exporter, "COLS", cfg_obj.names)
    monkeypatch.setattr(
        exporter, "HEADS", [cfg_obj.labels[c] for c in cfg_obj.names])
    # importer 模块级缓存（DATE/INT/FLOAT/ALIASES 同样在 import 时冻结）
    monkeypatch.setattr(importer, "DATE_FIELDS", set(cfg_obj.date_fields))
    monkeypatch.setattr(importer, "INT_FIELDS", set(cfg_obj.int_fields))
    monkeypatch.setattr(importer, "FLOAT_FIELDS", set(cfg_obj.float_fields))
    monkeypatch.setattr(importer, "ALIASES", cfg_obj.header_map)
    # main / workbench_ui.app 同样在 import 时绑死了 CFG（from config import CFG）
    try:
        import pm_workbench.entry as main
        monkeypatch.setattr(main, "CFG", cfg_obj)
    except ImportError:
        pass
    try:
        from pm_workbench.ui import app as _gui_mod
        monkeypatch.setattr(_gui_mod, "CFG", cfg_obj)
    except ImportError:
        pass
    # db_merge.merge_core 也在模块级绑定了 CFG（列校对用它算期望类型）
    try:
        from pm_workbench.tools.db_merge import merge_core as _merge_core
        monkeypatch.setattr(_merge_core, "CFG", cfg_obj)
    except ImportError:
        pass


@pytest.fixture()
def cfg(tmp_path, monkeypatch):
    """最小配置（favorites 关闭）。返回 Config 对象。"""
    p = tmp_path / "fields.json"
    p.write_text(json.dumps(minimal_config_data(), ensure_ascii=False),
                 encoding="utf-8")
    c = config.Config(path=str(p))
    _patch_cfg(monkeypatch, c)
    return c


@pytest.fixture()
def cfg_fav(tmp_path, monkeypatch):
    """收藏夹开启的变体配置。"""
    p = tmp_path / "fields.json"
    p.write_text(json.dumps(
        minimal_config_data(favorites={"enabled": True, "label": "收藏夹"}),
        ensure_ascii=False), encoding="utf-8")
    c = config.Config(path=str(p))
    _patch_cfg(monkeypatch, c)
    return c


@pytest.fixture()
def cfg_rec(tmp_path, monkeypatch):
    """回收站开启的变体配置。"""
    p = tmp_path / "fields.json"
    p.write_text(json.dumps(
        minimal_config_data(recycle_bin={"enabled": True}),
        ensure_ascii=False), encoding="utf-8")
    c = config.Config(path=str(p))
    _patch_cfg(monkeypatch, c)
    return c


@pytest.fixture()
def cfg_rec_fav(tmp_path, monkeypatch):
    """回收站 + 收藏夹双开变体。"""
    p = tmp_path / "fields.json"
    p.write_text(json.dumps(minimal_config_data(
        recycle_bin={"enabled": True},
        favorites={"enabled": True, "label": "收藏夹"}),
        ensure_ascii=False), encoding="utf-8")
    c = config.Config(path=str(p))
    _patch_cfg(monkeypatch, c)
    return c


@pytest.fixture()
def dbs(cfg, tmp_path):
    """已建 schema 的空库（最小配置）。"""
    database = db.Database(str(tmp_path / "test.db"))
    yield database
    database.close()


@pytest.fixture()
def db_fav(cfg_fav, tmp_path):
    """收藏夹开启的空库。"""
    database = db.Database(str(tmp_path / "fav.db"))
    yield database
    database.close()


@pytest.fixture()
def db_rec(cfg_rec, tmp_path):
    """回收站开启的空库。"""
    database = db.Database(str(tmp_path / "rec.db"))
    yield database
    database.close()


@pytest.fixture()
def db_rec_fav(cfg_rec_fav, tmp_path):
    """回收站 + 收藏夹双开的空库。"""
    database = db.Database(str(tmp_path / "recfav.db"))
    yield database
    database.close()


@pytest.fixture()
def seeded(dbs):
    """造好 5 个项目的库，覆盖筛选/排序/搜索的各种类型。

    项目1 厂家A 客户X 产品P1 金额10.5 数量2 进行中 开始2026-01-05
    项目2 厂家B 客户Y 产品P2 金额9    数量10 进行中 开始2026-02-01
    项目3 厂家C 客户Z 产品P3 金额100  数量1  赢单   开始2026-01-20（closed）
    项目4 厂家a 客户X 产品P4 金额9    数量3  进行中 开始2026-03-15 备注含"急"
    项目5 厂家E 客户W 产品P5 金额7    数量7  输单   开始2026-01-31（closed）
    """
    dbs.create_project(manufacturer="厂家A", customer="客户X",
                       product="产品P1", amount=10.5, qty=2, note="常规",
                       status="进行中", start_date="2026-01-05")
    dbs.create_project(manufacturer="厂家B", customer="客户Y",
                       product="产品P2", amount=9, qty=10,
                       status="进行中", start_date="2026-02-01")
    dbs.create_project(manufacturer="厂家C", customer="客户Z",
                       product="产品P3", amount=100, qty=1,
                       status="赢单", start_date="2026-01-20")
    dbs.create_project(manufacturer="厂家a", customer="客户X",
                       product="产品P4", amount=9, qty=3, note="加急项目",
                       status="进行中", start_date="2026-03-15")
    dbs.create_project(manufacturer="厂家E", customer="客户W",
                       product="产品P5", amount=7, qty=7,
                       status="输单", start_date="2026-01-31")
    return dbs


def pid_by_row(pkg, n=1):
    """按创建顺序取第 n 个项目 id（等价于改造前的自增 1、2、3…）。

    v5.2.0 起主键是 uuid，测试不能再写死 "1"；SQLite 仍保留隐式 rowid，
    用它按创建顺序取。

    :param pkg: 源码树副本目录（其下有 sales_pm.db）。
    :type pkg: pathlib.Path
    :param n: 第几个（1 起）。
    :type n: int
    :return: 项目 id（uuid 字符串）。
    :rtype: str
    """
    import sqlite3 as _s
    conn = _s.connect(str(pkg / "sales_pm.db"))
    try:
        rows = [r[0] for r in conn.execute(
            "SELECT id FROM projects ORDER BY rowid")]
        return rows[n - 1]
    finally:
        conn.close()


# ---- 源码树副本（子进程沙箱）----
# 子进程按 cwd 找 fields.json 与库（v6.3.1），所以 CLI 用例要在"整棵源码树的副本"
# 里跑。排除项对齐 .gitignore：**必须排除 .git / .venv / dist / build** 这些大目录，
# 整棵拷贝会把门禁从秒级拖成分钟级——test_main_cli 的坏配置用例曾因顺手拷了 .git，
# 单条跑 17.8s（v6.26.0 收进 conftest，各文件不再各写一份）。
COPY_SKIP = frozenset({
    ".fslckout", "_FOSSIL_", "__pycache__", ".pytest_cache", ".git",
    ".venv", ".docs-venv", ".tmp",
    "backups", "bin", "exports", "build", "dist", "logs", "shortcuts",
    "mail.json",                     # 本机凭据，绝不进测试沙箱
})


def copy_pkg(dst):
    """把源码树（除掉版本控制 / 缓存 / 库文件 / 构建产物 / 运行期输出）拷到 dst。"""
    for name in os.listdir(str(PROJECT_ROOT)):
        if name in COPY_SKIP or name.endswith(".db"):
            continue
        src = os.path.join(str(PROJECT_ROOT), name)
        target = os.path.join(str(dst), name)
        if os.path.isdir(src):
            shutil.copytree(src, target,
                            ignore=shutil.ignore_patterns(
                                "__pycache__", "pie", "timeline", "chi2"))
        else:
            shutil.copy2(src, target)
    # 沙箱里的 fields.json 一律用冻结的测试配置（v6.29.1）：
    # 开发者本机的 fields.json 可能是他自己业务的形态（字段名都不一样），
    # 拷进去会让"按字段名造数据"的 CLI 用例成片失败。产品配置的合法性由
    # test_config / test_quick_config_parse 直接读仓库文件保证，不靠这里。
    shutil.copy2(os.path.join(str(PROJECT_ROOT), "tests", "fixtures",
                              "test_fields.json"),
                 os.path.join(str(dst), "fields.json"))


@pytest.fixture()
def pkg(tmp_path):
    """源码树副本：CLI 子进程用例的沙箱目录（其下的库与 fields.json 可随意改）。"""
    d = tmp_path / "pkg"
    d.mkdir()
    copy_pkg(d)
    return d


def run_ui(pkg, *argv):
    """在副本里跑 `python -m pm_workbench.ui ...`（CLI 全链路用例共用）。"""
    import subprocess
    return subprocess.run(
        [sys.executable, "-m", mod_path("workbench_ui"), *argv],
        cwd=str(pkg), capture_output=True, encoding="utf-8",
        errors="replace", env=sub_env(), timeout=120)
