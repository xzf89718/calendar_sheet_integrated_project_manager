# -*- coding: utf-8 -*-
"""代码风格守门（v5.6.0）：函数级不写 docstring、源码不写 `# noqa`。

AGENTS ①-6 定的规矩：注释只有三层——文件头、class 上方、函数内的坑/决策行内注释。
函数 docstring 在 v5.0.0 已全量清除，之后新写的函数不许再加回来；
`scripts/` 与 `tests/` 例外（脚本是人机接口、测试 docstring 是意图说明）。
`# noqa` 在 v5.6.0 全量清除：项目没有 flake8 / ruff，写了也没人读。
"""
import ast
import io
import pathlib
import tokenize

PROJECT_ROOT = pathlib.Path(__file__).resolve().parent.parent
SKIP_TOP = {".venv", ".git", ".tmp", "__pycache__", "build", "dist",
            "docs", "tests", "scripts"}


def _function_docstrings(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if ast.get_docstring(node):
                yield node.lineno, node.name


def test_no_function_docstrings_in_source():
    """源码目录（tests/ scripts/ 除外）不允许出现函数 docstring。"""
    bad = []
    for path in sorted(PROJECT_ROOT.rglob("*.py")):
        if path.parts[len(PROJECT_ROOT.parts)] in SKIP_TOP:
            continue
        for lineno, name in _function_docstrings(path):
            bad.append(f"{path.relative_to(PROJECT_ROOT)}:{lineno} {name}")
    assert bad == [], "函数级 docstring 应改为文件头/class 注释或行内 #：" + \
        "；".join(bad)


def test_scripts_and_tests_keep_docstrings():
    """scripts/ 与 tests/ 例外——脚本是给人读的接口，测试要写清意图。"""
    scripts = list((PROJECT_ROOT / "scripts").rglob("*.py"))
    assert scripts, "scripts 目录应存在脚本"
    has_doc = [p for p in scripts if ast.get_docstring(ast.parse(
        p.read_text(encoding="utf-8")))]
    assert has_doc, "scripts 下的脚本应保留模块 docstring"


def test_no_lint_suppressions_in_source():
    """全仓库都不许出现 ``# noqa``（v5.6.0，用户定）。

    项目不启用 flake8 / ruff，也没有 lint CI，任何 lint 抑制标注都不会被
    读到，属纯噪音。老代码里 78 处残留（源码 65 + `tests/` 8 + `scripts/` 5）
    已全部删除，不许再加回来——所以这条比 docstring 那条严，`tests/` 与
    `scripts/` 也在扫描范围内。
    ``# type: ignore`` 不在此列——mypy 会读它，``warn_unused_ignores`` 会把
    写错的那条报出来。
    """
    skip = SKIP_TOP - {"tests", "scripts"}
    bad = []
    for path in sorted(PROJECT_ROOT.rglob("*.py")):
        if path.parts[len(PROJECT_ROOT.parts)] in skip:
            continue
        text = path.read_text(encoding="utf-8")
        # 只看真正的注释 token：文档字符串里提到这几个字不算违规
        for tok in tokenize.generate_tokens(io.StringIO(text).readline):
            if tok.type == tokenize.COMMENT and "noqa" in tok.string:
                bad.append(f"{path.relative_to(PROJECT_ROOT)}:{tok.start[0]}")
    assert bad == [], "仓库里不应有 # noqa（项目无 lint 工具）：" + \
        "；".join(bad)


def test_agents_framework_lists_all_subpackages():
    """AGENTS ③ 的子包清单必须与真实目录一一对应（加子包要一起改文档）。

    判定"子包"的标准：根目录下同时有 `__init__.py` 与 `__main__.py` 的目录
    ——这正是 AGENTS ③ 约定的 `<name>/{__init__.py, *_core.py, __main__.py, README.md}`
    形态。
    """
    agents = (PROJECT_ROOT / "AGENTS.md").read_text(encoding="utf-8")
    section = agents.split("## ③ 项目框架")[1].split("## ④")[0]
    real = sorted(
        p.name for p in PROJECT_ROOT.iterdir()
        if p.is_dir() and (p / "__init__.py").exists()
        and (p / "__main__.py").exists()
        and p.name not in SKIP_TOP)
    assert real, "应该至少有一个子包"
    missing = [n for n in real if f"`{n}`" not in section]
    stale = [n for n in ("workbench_ui", "db_merge", "quick_config")
             if f"`{n}`" in section and n not in real]
    assert missing == [], "AGENTS ③ 的子包清单漏了：" + "、".join(missing)
    assert stale == [], "AGENTS ③ 列了不存在的子包：" + "、".join(stale)
