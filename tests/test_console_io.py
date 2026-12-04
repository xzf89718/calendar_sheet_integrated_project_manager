# -*- coding: utf-8 -*-
"""console_io（v5.17.0）：Windows 的 Git Bash / mintty 里让中文不乱码。

背景：Windows 上 Python 默认按**本地代码页**（中文系统是 GBK）往 stdout 写字节。
真实控制台（conhost / Windows Terminal）里 Python 走宽字符 API，没问题；但在
Git Bash / mintty 这类 pty 里，终端按 UTF-8 解释字节，于是"配置校验通过"就成了
"����У��ͨ��"。

判定条件刻意收得很紧，四条齐了才动手：① Windows；② 是终端（tty）；③ 当前编码
不是 UTF-8；④ 有 MSYS/mintty 或 TERM=xterm 的痕迹。管道、重定向、测试捕获
isatty=False，一律不碰。

`needs_utf8()` 的 stream / env / osname 都可传参，测试直接递假对象——不去 patch
全局 sys.stdout（pytest 的 capture 会把它抢回去）。
"""
import pathlib
import sys

import pm_workbench.core.console_io as console_io
ROOT = pathlib.Path(__file__).resolve().parent.parent


class _FakeOut:
    def __init__(self, encoding="cp936", tty=True):
        self.encoding = encoding
        self._tty = tty
        self.calls = []

    def isatty(self):
        return self._tty

    def reconfigure(self, **kw):
        self.calls.append(kw)


def test_mintty_gbk_needs_utf8():
    assert console_io.needs_utf8(_FakeOut(), {"MSYSTEM": "MINGW64"}, "nt")


def test_term_xterm_also_counts():
    assert console_io.needs_utf8(_FakeOut(), {"TERM": "xterm-256color"}, "nt")


def test_already_utf8_is_left_alone():
    """真实控制台里编码本来就是 utf-8，不需要动。"""
    stream = _FakeOut(encoding="utf-8")
    assert not console_io.needs_utf8(stream, {"MSYSTEM": "MINGW64"}, "nt")


def test_pipe_in_git_bash_still_switches():
    """Git Bash 里**管道也是 UTF-8**：被外层捕获（isatty=False）时同样要切，
    否则读侧按 UTF-8 解码就是乱码（这正是用户反馈的第二次乱码）。"""
    assert console_io.needs_utf8(_FakeOut(tty=False),
                                 {"MSYSTEM": "MINGW64"}, "nt")


def test_windows_pipe_without_msys_is_left_alone():
    """纯 Windows 管道（PowerShell 重定向等）按本地代码页，不能动。"""
    assert not console_io.needs_utf8(_FakeOut(tty=False), {}, "nt")


def test_no_terminal_env_is_left_alone():
    assert not console_io.needs_utf8(_FakeOut(), {}, "nt")


def test_non_windows_is_left_alone():
    assert not console_io.needs_utf8(_FakeOut(), {"MSYSTEM": "MINGW64"}, "posix")


def test_enable_utf8_reconfigures_both_streams(monkeypatch):
    """真跑一遍 enable_utf8：两个流都被切成 utf-8 + replace。"""
    out, err = _FakeOut(), _FakeOut()
    monkeypatch.setattr(console_io, "needs_utf8", lambda *a, **k: True)
    assert console_io.enable_utf8((out, err)) is True
    assert out.calls == [{"encoding": "utf-8", "errors": "replace"}]
    assert err.calls == [{"encoding": "utf-8", "errors": "replace"}]


def test_enable_utf8_is_noop_when_not_needed(monkeypatch):
    out = _FakeOut()
    monkeypatch.setattr(console_io, "needs_utf8", lambda *a, **k: False)
    assert console_io.enable_utf8((out,)) is False
    assert out.calls == []


def test_every_cli_entry_calls_it():
    """每个命令行入口都要在 main() 里先调它，否则个别命令还是会乱码。"""
    # 入口可能有多层（v5.24.0 起工具进了 pm_workbench/ 包）；兼容壳不算入口，
    # 它们本身就是转发到实现，实现里已经调过。
    entries = [ROOT / "main.py"] + sorted(ROOT.glob("*/__main__.py"))         + sorted(ROOT.glob("*/*/__main__.py"))         + sorted(ROOT.glob("*/*/*/__main__.py"))
    # 入口 = 自己定义了 main() 的文件；三行壳/main.py 只是转发，不算入口
    entries = [p for p in entries
               if "def main(" in p.read_text(encoding="utf-8")]
    assert len(entries) >= 10, f"入口数量不对：{len(entries)}"
    missing = [str(p.relative_to(ROOT)) for p in entries
               if "console_io.enable_utf8()" not in p.read_text(encoding="utf-8")]
    assert missing == [], "这些入口没调 console_io.enable_utf8()：" + \
        "、".join(missing)
