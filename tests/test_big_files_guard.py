# -*- coding: utf-8 -*-
"""提交前大文件体检（scripts/check_big_files.py）：AGENTS ② 那条"超 1 MiB 停下"的守门人。

这个脚本以前没有任何测试——而它是唯一挡住"把 dist/ 或 30 万条测试库提交进仓库"
的东西。这里钉住四件事：
① 超限判定按"字节 > 阈值"，等号不算超；
② 只挑超限的，按大小降序；
③ 工作树干净时退出码 0（仓库自己的基线）；
④ `--limit` 非法退出码 2，且不吞参数错误。
"""
import importlib.util
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "check_big_files.py"


def _load():
    spec = importlib.util.spec_from_file_location("check_big_files", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture()
def guard(tmp_path, monkeypatch):
    """把脚本的 ROOT 指到临时目录，免得动真仓库。"""
    mod = _load()
    monkeypatch.setattr(mod, "ROOT", str(tmp_path))
    return mod


def _make(tmp_path, name, size):
    p = tmp_path / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"x" * size)
    return name


def test_oversized_uses_strict_greater(guard, tmp_path):
    """正好等于阈值不算超（AGENTS 写的是"大于 1 MiB"）。"""
    small = _make(tmp_path, "small.bin", 10)
    exact = _make(tmp_path, "exact.bin", 1024)
    big = _make(tmp_path, "dir/big.bin", 2048)
    hits = guard.oversized([small, exact, big], 1024)
    assert [h[0] for h in hits] == ["dir/big.bin"]


def test_oversized_sorted_by_size_desc(guard, tmp_path):
    a = _make(tmp_path, "a.bin", 300)
    b = _make(tmp_path, "b.bin", 500)
    c = _make(tmp_path, "c.bin", 400)
    hits = guard.oversized([a, b, c], 100)
    assert [h[0] for h in hits] == ["b.bin", "c.bin", "a.bin"]


def test_oversized_skips_missing_file(guard, tmp_path):
    """列了但文件不在（删了/改名了）就跳过，不许抛。"""
    assert guard.oversized(["nope.bin"], 1) == []


def test_repo_baseline_is_clean(guard):
    """仓库自己：暂存区与已跟踪文件都不该有超限项。"""
    for scan_all in (True, False):
        files = guard.target_files(scan_all)
        assert guard.oversized(files, int(1024 * 1024)) == []


def test_main_rejects_bad_limit(guard, monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["check_big_files", "--limit", "0"])
    assert guard.main() == 2
    assert "大于 0" in capsys.readouterr().err


def test_main_reports_hit_and_exit_1(guard, tmp_path, monkeypatch, capsys):
    _make(tmp_path, "big.bin", 2048)
    monkeypatch.setattr(guard, "target_files", lambda _all: ["big.bin"])
    monkeypatch.setattr("sys.argv", ["check_big_files", "--limit", "0.001"])
    assert guard.main() == 1
    out = capsys.readouterr().out
    assert "big.bin" in out and "交用户审核" in out


def test_main_passes_when_nothing_oversized(guard, tmp_path, monkeypatch,
                                             capsys):
    _make(tmp_path, "ok.bin", 10)
    monkeypatch.setattr(guard, "target_files", lambda _all: ["ok.bin"])
    monkeypatch.setattr("sys.argv", ["check_big_files"])
    assert guard.main() == 0
    assert "通过" in capsys.readouterr().out
