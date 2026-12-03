# -*- coding: utf-8 -*-
# 职责：读 fields.json 并记下每个键在第几行——给"配置校验"报错定位用。
#   解析本身完全交给标准库 json；这里只做两件事：① 文本扫描出 键路径 → 行号；
#   ② 把 json 的英文语法错翻成"中文 + 行号 + 片段 + 怎么改"。
# 对外入口：ConfigSyntaxError、scan_positions()、load_text()、load_file()、
#   describe_error()、line_of()。
# 依赖：仅标准库（json / os）。
# 约束：**不改配置格式**——纯 JSON、`_` 开头键仍是注释（本模块不解释它们，
#   只按原样交出去）；扫描器不承担取值语义，解析结果永远以 json.loads 为准。

import json

# 语法错翻译表：json 的英文消息 -> (中文说明, 怎么改)
_HINTS = {
    "Expecting property name enclosed in double quotes":
        ("这里应该是一个键名（双引号包起来）",
         "常见原因：上一行末尾多了个逗号，或者键名没加双引号"),
    # Python 3.12+ 的新措辞：对象/数组末尾多了一个逗号
    "Illegal trailing comma before end of object":
        ("对象末尾多了一个逗号", "删掉最后一个键值对后面的逗号"),
    "Illegal trailing comma before end of array":
        ("数组末尾多了一个逗号", "删掉最后一项后面的逗号"),
    "Expecting ',' delimiter":
        ("两个值之间少了逗号，或者多了一个双引号",
         "在上一项末尾补一个英文逗号"),
    "Expecting ':' delimiter":
        ("键名后面少了冒号",
         "在键名后补一个英文冒号再写值"),
    "Expecting value":
        ("这里应该有一个值",
         "常见原因：这一行末尾多了个逗号，或值写成了空"),
    "Unterminated string starting at":
        ("有个字符串没有闭合",
         "检查是不是漏了结尾的双引号，或者用了中文引号 “ ”"),
    "Invalid control character at":
        ("字符串里出现了换行或制表符",
         "JSON 的字符串不能跨行；用 \\n 表示换行"),
    "Extra data":
        ("JSON 已经结束了，后面还有内容",
         "一个文件只能有一个 JSON 对象；把多余的内容删掉"),
}

# 客户最常踩的中文标点：出现就单独提示（json 报的错看不懂，但这才是真因）
_CN_PUNCT = {"，": "，", "：": "：", "“": "“", "”": "”", "‘": "‘", "’": "’"}


class ConfigSyntaxError(ValueError):
    """配置文件的 JSON 语法错；消息已翻成中文并带上行号与片段。"""

    def __init__(self, path: str, line: int, col: int, message: str,
                 hint: str = "", snippet: str = "") -> None:
        self.path = path
        self.line = line
        self.col = col
        self.zh = message                     # 中文那一句（不含片段）
        self.raw_message = message
        self.hint = hint
        self.snippet = snippet
        parts = [f"配置第 {line} 行第 {col} 列：{message}"]
        if hint:
            parts.append(f"  ↑ {hint}")
        if snippet:
            parts.append(snippet)
        super().__init__("\n".join(parts))


# 把文本切成行，供片段展示（保留行号，1 起）
def _snippet(text: str, line: int, context: int = 1) -> str:
    lines = text.splitlines()
    lo = max(0, line - 1 - context)
    hi = min(len(lines), line + context)
    out = []
    for i in range(lo, hi):
        mark = ">>" if i == line - 1 else "  "
        out.append(f"  {mark} {i + 1:>4} | {lines[i]}")
    return "\n".join(out)


def _looks_like_cn_punct(text: str) -> "str | None":
    for ch in _CN_PUNCT:
        if ch in text:
            return ch
    return None


# 文本 -> (data, pos)；pos[键路径] = 行号（1 起）。语法错抛 ConfigSyntaxError。
def scan_positions(text: str, path: str = "fields.json") -> dict:
    pos: dict = {}
    n = len(text)
    i = 0
    line = 1
    # 栈帧：["obj"/"arr", 本容器的路径, 最近的键或下标]
    stack: list = []

    def container_path() -> str:
        return stack[-1][1] if stack else ""

    def child_path() -> str:
        if not stack:
            return ""
        kind, base, key = stack[-1]
        if kind == "obj":
            return f"{base}.{key}" if base else str(key)
        return f"{base}[{key}]"

    key_pending = False          # 在对象里：下一个字符串是键
    while i < n:
        c = text[i]
        if c == "\n":
            line += 1
            i += 1
            continue
        if c in " \t\r":
            i += 1
            continue
        if c == "{":
            stack.append(["obj", child_path(), None])
            key_pending = True
            i += 1
            continue
        if c == "[":
            stack.append(["arr", child_path(), 0])
            key_pending = False
            i += 1
            continue
        if c in "}]":
            if stack:
                stack.pop()
            key_pending = False
            i += 1
            continue
        if c == ",":
            if stack and stack[-1][0] == "obj":
                key_pending = True
            elif stack and stack[-1][0] == "arr":
                stack[-1][2] += 1
            i += 1
            continue
        if c == ":":
            key_pending = False
            i += 1
            continue
        if c == '"':
            start_line = line
            j = i + 1
            buf = []
            while j < n:
                ch = text[j]
                if ch == "\\":
                    buf.append(text[j:j + 2])
                    j += 2
                    continue
                if ch == '"':
                    break
                if ch == "\n":
                    line += 1
                buf.append(ch)
                j += 1
            # 转义要还原（"a\"b" -> a"b），否则键路径跟 data 里的键对不上
            try:
                word = json.loads(f'"{"" .join(buf)}"')
            except ValueError:          # 语法错由 json.loads 那边报，这里不抢
                word = "".join(buf)
            if stack and stack[-1][0] == "obj" and key_pending:
                base = stack[-1][1]
                pos[f"{base}.{word}" if base else word] = start_line
                stack[-1][2] = word
                key_pending = False
            i = j + 1
            continue
        # 数字 / true / false / null：整段跳过
        while i < n and text[i] not in ',}] \t\r\n':
            i += 1
    return pos


# 读文本：语法错翻译成中文，成功则返回 (data, pos)
def load_text(text: str, path: str = "fields.json") -> tuple:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise describe_error(e, text, path) from None
    return data, scan_positions(text, path)


def load_file(path: str) -> tuple:
    with open(path, encoding="utf-8") as f:
        return load_text(f.read(), path)


# 把 JSONDecodeError 翻成 ConfigSyntaxError（中文 + 片段 + 建议）
def describe_error(err: json.JSONDecodeError, text: str,
                   path: str = "fields.json") -> ConfigSyntaxError:
    # 没收录的措辞也要中文打头，英文原文放括号里给人搜
    message, hint = _HINTS.get(
        err.msg, (f"这一处的 JSON 写法不对（原文：{err.msg}）",
                  "对照上一行的逗号、引号、冒号：JSON 只认英文标点，"
                  "每项之间必须有逗号，最后一项后面不能有逗号"))
    cn = _looks_like_cn_punct(text.splitlines()[err.lineno - 1]
                              if err.lineno - 1 < len(text.splitlines())
                              else "")
    if cn:
        hint = (f"这一行里有中文标点「{cn}」，JSON 只认英文标点（, : \"）")
    return ConfigSyntaxError(path, err.lineno, err.colno, message, hint,
                             _snippet(text, err.lineno))


# 某个键路径的行号；找不到返回 None（调用方决定怎么提示）
def line_of(pos: dict, key_path: str) -> "int | None":
    return pos.get(key_path)
