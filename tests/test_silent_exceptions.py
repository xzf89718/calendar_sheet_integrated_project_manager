# -*- coding: utf-8 -*-
"""静默吞异常的审计（v6.29.0）：把 `except ...: pass` 变成一份可审计清单。

规矩：吞掉异常必须能说清"为什么可以吞"。写法是在 `pass` 或 `except` 那一行加注释：

    except OSError:                  # 日志目录不可写：记不了账也不能连累主流程
        pass

历史代码里已经有一批没注释的（37 处 / 33 个函数），记在
`tests/silent_exceptions_allow.json` 里——那是**待补注释的清单**，不是永久豁免：
某个函数新增一处静默吞异常，这里就会红。
"""
import ast
import json
import pathlib

ALLOW = pathlib.Path(__file__).with_name("silent_exceptions_allow.json")
ROOT = pathlib.Path(__file__).resolve().parent.parent / "pm_workbench"


def _scan() -> dict:
    counts: dict = {}
    for path in sorted(ROOT.rglob("*.py")):
        src = path.read_text(encoding="utf-8")
        lines = src.splitlines()
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for sub in ast.walk(node):
                if not isinstance(sub, ast.ExceptHandler):
                    continue
                body = [b for b in sub.body if not isinstance(b, ast.Expr)]
                if len(body) != 1 or not isinstance(body[0], ast.Pass):
                    continue
                pline = body[0].lineno
                eline = sub.lineno
                ptext = lines[pline - 1] if pline - 1 < len(lines) else ""
                etext = lines[eline - 1] if eline - 1 < len(lines) else ""
                if "#" in ptext.split("pass", 1)[-1] \
                        or "#" in etext.split(":", 1)[-1]:
                    continue          # 写了理由，不计入
                key = f"{path.relative_to(ROOT.parent).as_posix()}::{node.name}"
                counts[key] = counts.get(key, 0) + 1
    return counts


def test_no_new_silent_exception_swallow():
    current = _scan()
    allow = json.loads(ALLOW.read_text(encoding="utf-8"))
    grown = []
    for key, n in sorted(current.items()):
        if n > int(allow.get(key, 0)):
            grown.append(f"{key}（现在 {n} 处，白名单 {allow.get(key, 0)} 处）")
    assert not grown, (
        "新增了没有注释的静默吞异常。要么在 `pass` / `except` 那一行写清为什么可以吞，"
        "要么把它当作真错误处理：\n  " + "\n  ".join(grown))


def test_allowlist_entries_still_exist():
    """白名单只许缩小：清理掉的地方把条目删掉，别让它变成永久豁免。"""
    current = _scan()
    allow = json.loads(ALLOW.read_text(encoding="utf-8"))
    stale = [k for k in allow if k not in current]
    assert not stale, (
        "这些条目已经修好（或函数改名）了，请从 "
        "tests/silent_exceptions_allow.json 删掉：\n  " + "\n  ".join(stale))
