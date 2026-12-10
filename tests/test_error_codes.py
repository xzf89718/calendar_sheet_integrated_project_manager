# -*- coding: utf-8 -*-
"""错误码纪律（v6.29.0）：每条 UserError 都带码，码必须登记在表里。

三件事：
① 源码里每一处 `raise UserError(...)` 都有 `code=`，且符合 `模块-含义` 格式；
② `docs/tasks/error-codes.md` 的表格覆盖源码里用到的所有码；
③ 表格里不留没人用的码（避免文档腐烂）。
"""
import ast
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
DOC = ROOT / "docs" / "tasks" / "error-codes.md"
CODE_RE = re.compile(r"^[A-Z][A-Z0-9]*-[A-Z0-9-]+$")
ROW_RE = re.compile(r"^\|\s*`([A-Z][A-Z0-9-]*)`\s*\|", re.M)


def _source_codes() -> dict:
    found: dict = {}
    for path in sorted((ROOT / "pm_workbench").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):          # 含 raise 与 return UserError(...)
            if not isinstance(node, ast.Call):
                continue
            call = node
            name = getattr(call.func, "id", None) or getattr(
                call.func, "attr", None)
            if name != "UserError":
                continue
            code = ""
            for kw in call.keywords:
                if kw.arg == "code" and isinstance(kw.value, ast.Constant):
                    code = str(kw.value.value)
            found.setdefault(code, []).append(
                f"{path.relative_to(ROOT).as_posix()}:{node.lineno}")
    return found


def test_every_usererror_has_code():
    found = _source_codes()
    missing = found.get("", [])
    assert not missing, "这些 UserError 没带 code=：" + "、".join(missing)


def test_codes_have_valid_format():
    bad = [c for c in _source_codes() if c and not CODE_RE.match(c)]
    assert not bad, "错误码格式应为 模块-含义（全大写）：" + "、".join(bad)


def test_doc_table_matches_source():
    documented = set(ROW_RE.findall(DOC.read_text(encoding="utf-8")))
    used = {c for c in _source_codes() if c}
    assert used - documented == set(), (
        "这些码在源码里用了但没登记："
        + "、".join(sorted(used - documented)))
    assert documented - used == set(), (
        "这些码登记了但源码里没再用（删掉或补上用途）："
        + "、".join(sorted(documented - used)))
