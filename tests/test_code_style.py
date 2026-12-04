# -*- coding: utf-8 -*-
"""代码风格守门（v5.6.0 起；v6.0.1 把 scripts/ 也纳入）：函数级不写 docstring、
源码不写 `# noqa`。

AGENTS ①-6 定的规矩：注释只有三层——文件头、class 上方、函数内的坑/决策行内注释。
函数 docstring 在 v5.0.0 已全量清除；v6.0.1 起 `scripts/` 也按同一标准（脚本照样
是给人读的，但用法与职责写在文件头，不写进每个函数）。**只有 `tests/` 保留
docstring**——那是用例意图，pytest 的 -v 会显示它。
`# noqa` 在 v5.6.0 全量清除：项目没有 flake8 / ruff，写了也没人读。
"""
import ast
import io
import pathlib
import tokenize

PROJECT_ROOT = pathlib.Path(__file__).resolve().parent.parent
SKIP_TOP = {".venv", ".git", ".tmp", "__pycache__", "build", "dist",
            "docs", "tests"}


def _function_docstrings(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if ast.get_docstring(node):
                yield node.lineno, node.name


def test_no_function_docstrings_in_source():
    """源码目录（含 scripts/，只有 tests/ 除外）不允许出现函数 docstring。"""
    bad = []
    for path in sorted(PROJECT_ROOT.rglob("*.py")):
        if path.parts[len(PROJECT_ROOT.parts)] in SKIP_TOP:
            continue
        for lineno, name in _function_docstrings(path):
            bad.append(f"{path.relative_to(PROJECT_ROOT)}:{lineno} {name}")
    assert bad == [], "函数级 docstring 应改为文件头/class 注释或行内 #：" + \
        "；".join(bad)


def test_scripts_have_file_header_and_tests_keep_docstrings():
    """scripts/ 用文件头 `#` 注释写职责（与源码同标准）；tests/ 保留 docstring。"""
    scripts = list((PROJECT_ROOT / "scripts").rglob("*.py"))
    assert scripts, "scripts 目录应存在脚本"
    missing = []
    for p in scripts:
        head = p.read_text(encoding="utf-8").split("\n")[:6]
        if not any(line.startswith("# 职责") for line in head):
            missing.append(str(p.relative_to(PROJECT_ROOT)))
    assert missing == [], "脚本开头缺 `# 职责：...` 文件头注释：" + "、".join(missing)

    tests = list((PROJECT_ROOT / "tests").glob("test_*.py"))
    assert tests, "tests 目录应用例"
    no_doc = [p.name for p in tests
              if not ast.get_docstring(ast.parse(p.read_text(encoding="utf-8")))]
    assert no_doc == [], "测试函数外应保留模块 docstring（用例意图）：" + \
        "、".join(no_doc)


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

    v6.0.0 起整个项目在 `pm_workbench/` 包里，所以扫的是包内：同时有
    `__init__.py` 与 `__main__.py` 的目录就是"可执行子包"，AGENTS ③ 必须用
    点路径（`pm_workbench.ui` 这种）逐个列出来。
    """
    agents = (PROJECT_ROOT / "AGENTS.md").read_text(encoding="utf-8")
    section = agents.split("## ③ 项目框架")[1].split("## ④")[0]
    pkg = PROJECT_ROOT / "pm_workbench"
    real = []
    for path in pkg.rglob("*"):
        if not path.is_dir() or "__pycache__" in path.parts:
            continue
        if (path / "__init__.py").exists() and (path / "__main__.py").exists():
            real.append(".".join(path.relative_to(PROJECT_ROOT).parts))
    real = sorted(real)
    assert real, "应该至少有一个可执行子包"
    missing = [n for n in real if f"`{n}`" not in section]
    assert missing == [], "AGENTS ③ 的子包清单漏了：" + "、".join(missing)
    # 反向：还写着"根目录平铺核心模块"就说明文档没跟上 v6.0.0 的包结构
    assert "根目录平铺核心模块" not in section,         "AGENTS ③ 还写着平铺目录，v6.0.0 起代码在 pm_workbench/ 包里"
