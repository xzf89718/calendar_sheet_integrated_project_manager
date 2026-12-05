# -*- coding: utf-8 -*-
# 职责：把散落各处的手册/README 按 JSON 清单汇编成一份 PDF（只读源文件，只写 PDF）。
#   清单默认 scripts/manual_pdf.json：documents 按顺序各成一章，路径相对仓库根；
#   页面尺寸、页边距、正文字号、目录、封面、页码、图片都在同一份 JSON 里调。
# 对外入口：main()（0 = 已生成；1 = 配置或源文件有问题；2 = 参数错误）。
# 依赖：reportlab（dev 依赖，`uv sync` 就有）+ 标准库；**不读仓库外的任何文件**——
#   中文字体用 PDF 标准 CID 字体 STSong-Light 引用，不嵌入、不加载系统字体文件。
# 约束：只解析本项目实际用到的那一小撮 Markdown（标题/段落/列表/表格/代码块/
#   引用/图片/内联强调/链接）。遇到不认识的语法就按普通文本印出来，绝不吞内容。
import argparse
import importlib.util
import json
import os
import re
import sys
from datetime import date
from typing import Any

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_CONFIG = os.path.join("scripts", "manual_pdf.json")

FONT = "STSong-Light"
MONO = "Courier"
CJK_RE = re.compile(r"[\u3000-\u9fff\uff00-\uffef]")
PAGE_SIZES: dict = {"A4": (595.28, 841.89), "A5": (419.53, 595.28),
              "LETTER": (612.0, 792.0)}


class ConfigError(Exception):
    """清单本身不成立（文件缺失、字段写错）。"""


# ---------------- 配置 ----------------

def load_config(path: str) -> dict:
    if not os.path.exists(path):
        raise ConfigError(f"找不到清单文件：{path}")
    try:
        with open(path, encoding="utf-8") as f:
            cfg = json.load(f)
    except json.JSONDecodeError as e:
        raise ConfigError(f"清单不是合法 JSON：{path}（{e}）") from e
    if not isinstance(cfg.get("documents"), list) or not cfg["documents"]:
        raise ConfigError("清单里 documents 必须是非空列表")
    for i, item in enumerate(cfg["documents"], 1):
        if not isinstance(item, dict) or not item.get("path"):
            raise ConfigError(f"documents 第 {i} 项缺少 path")
    page = str(cfg.get("page", "A4")).upper()
    if page not in PAGE_SIZES:
        raise ConfigError(f"page 只支持 {'/'.join(PAGE_SIZES)}，收到 {page}")
    cfg["page"] = page
    return cfg


def resolve(path: str) -> str:
    return path if os.path.isabs(path) else os.path.join(ROOT, path)


def missing_files(cfg: dict) -> list:
    out = []
    for item in cfg["documents"]:
        p = resolve(item["path"])
        if not os.path.exists(p):
            out.append(item["path"])
    out_path = resolve(cfg.get("output", "docs/manual.pdf"))
    parent = os.path.dirname(out_path)
    if parent and not os.path.isdir(parent):
        out.append(os.path.dirname(cfg.get("output", "")) + "（输出目录不存在）")
    return out


# ---------------- Markdown → 块 ----------------
# 只做到"够本项目用"：块级语法识别成一个 (kind, payload) 列表，交给 reportlab 排版。
# 未识别的行当普通段落，宁可朴素也别丢内容。

def _with_continuation(lines: list, i: int, text: str) -> tuple:
    n = len(lines)
    buf = [text]
    while i < n:
        nxt = lines[i].strip()
        if not nxt:
            break
        if re.match(r"^(#{1,6}\s|```|~~~|\||>|\s*[-*+]\s|\s*\d+[.)]\s|"
                    r"---+|\*\*\*|<img\s|!\[)", nxt):
            break
        buf.append(nxt)
        i += 1
    return " ".join(buf), i


def split_blocks(text: str) -> list:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    blocks: list = []
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        stripped = line.strip()
        if not stripped:
            i += 1
            continue
        m = re.match(r"^(```+|~~~+)\s*(\S*)\s*$", stripped)
        if m:
            fence = m.group(1)[0] * 3
            i += 1
            buf = []
            while i < n and not lines[i].strip().startswith(fence):
                buf.append(lines[i])
                i += 1
            i += 1
            blocks.append(("code", buf))
            continue
        m = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if m:
            blocks.append(("h", (len(m.group(1)), m.group(2).strip())))
            i += 1
            continue
        if re.match(r"^(---+|\*\*\*+|___+)$", stripped):
            blocks.append(("hr", None))
            i += 1
            continue
        m = re.match(r"^<img\s+([^>]*)>?$", stripped)
        if m:
            blocks.append(("img", _img_attrs(m.group(1))))
            i += 1
            continue
        m = re.match(r"^!\[([^\]]*)\]\(([^)\s]+)(?:\s+\"([^\"]*)\")?\)$",
                     stripped)
        if m:
            blocks.append(("img", {"src": m.group(2), "alt": m.group(1)}))
            i += 1
            continue
        if stripped.startswith("|") and i + 1 < n and \
                re.match(r"^\|[\s:|-]+\|$", lines[i + 1].strip()):
            rows = []
            while i < n and lines[i].strip().startswith("|"):
                rows.append(_table_cells(lines[i]))
                i += 1
            body = [r for k, r in enumerate(rows)
                    if k != 1 and any(c.strip() for c in r)]
            blocks.append(("table", body))
            continue
        if stripped.startswith(">"):
            buf = []
            while i < n and lines[i].strip().startswith(">"):
                buf.append(re.sub(r"^\s*>\s?", "", lines[i]))
                i += 1
            blocks.append(("quote", buf))
            continue
        m = re.match(r"^(\s*)([-*+])\s+(.*)$", line)
        if m:
            depth = len(m.group(1)) // 2
            text, i = _with_continuation(lines, i + 1, m.group(3).strip())
            blocks.append(("bullet", (depth, text)))
            continue
        m = re.match(r"^(\s*)(\d+)[.)]\s+(.*)$", line)
        if m:
            depth = len(m.group(1)) // 2
            text, i = _with_continuation(lines, i + 1, m.group(3).strip())
            blocks.append(("number", (depth, m.group(2), text)))
            continue
        buf = [stripped]
        i += 1
        while i < n:
            nxt = lines[i].strip()
            if not nxt or re.match(r"^(#{1,6}\s|```|\||>|\s*[-*+]\s|"
                                  r"\s*\d+[.)]\s|---|\*\*\*|!\[|<img\s)",
                                  nxt):
                break
            buf.append(nxt)
            i += 1
        blocks.append(("p", " ".join(buf)))
    return blocks


def _img_attrs(raw: str) -> dict:
    out = {}
    for m in re.finditer(r'(\w+)\s*=\s*"([^"]*)"', raw):
        out[m.group(1).lower()] = m.group(2)
    return out


def _table_cells(line: str) -> list:
    text = line.strip()
    if text.startswith("|"):
        text = text[1:]
    if text.endswith("|"):
        text = text[:-1]
    return [c.strip() for c in text.split("|")]


# ---------------- 内联 ----------------
# 逃逸 → 强调 → 行内代码 → 链接。顺序要紧：先逃逸，否则标题里的 "<" 会把
# reportlab 的迷你 XML 弄坏；行内代码放在强调之后，避免代码里的 * 被当强调。
def inline(text: str) -> str:
    codes: list = []

    def stash(m: "re.Match") -> str:
        codes.append(m.group(1))
        return "@@C" + str(len(codes) - 1) + "@@"

    out = re.sub(r"`([^`]+)`", stash, text)
    out = out.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    # 表格里用 <br> 换行（人写的 Markdown 习惯）：reportlab 认 <br/>，其它写法会原样印出来
    out = re.sub(r"&lt;br\s*/?&gt;", "<br/>", out)
    out = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", out)
    out = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"<i>\1</i>", out)
    out = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)",
                 r"<link href='\2' color='#1155cc'>\1</link>", out)
    out = re.sub(r"<(?![/]?(b|i|font|link|br)\b)[^>]{1,120}>", "", out)

    def restore(m: "re.Match") -> str:
        raw = codes[int(m.group(1))]
        esc = raw.replace("&", "&amp;").replace("<", "&lt;")
        esc = esc.replace(">", "&gt;")
        face = FONT if CJK_RE.search(raw) else "Courier"
        return "<font face='" + face + "'>" + esc + "</font>"

    return re.sub(r"@@C(\d+)@@", restore, out)

def plain(text: str) -> str:
    txt = re.sub(r"`([^`]+)`", r"\1", text)
    txt = re.sub(r"\*\*([^*]+)\*\*", r"\1", txt)
    txt = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1", txt)
    txt = re.sub(r"<[^>]{1,120}>", "", txt)
    return txt.strip()


# ---------------- 排版 ----------------

def _code_box_class() -> type:
    from reportlab.lib import colors
    from reportlab.platypus import Preformatted

    class CodeBox(Preformatted):
        def draw(self) -> None:
            self.canv.saveState()
            self.canv.setFillColor(colors.HexColor("#f5f5f5"))
            self.canv.roundRect(-3, -3, self.width + 6, self.height + 6, 2,
                                stroke=0, fill=1)
            self.canv.restoreState()
            Preformatted.draw(self)

    return CodeBox


def build_styles(base_pt: float) -> dict:
    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.enums import TA_CENTER, TA_LEFT

    def mk(name: str, **kw: object) -> object:
        kw.setdefault("alignment", TA_LEFT)
        return ParagraphStyle(name=name, fontName=FONT, **kw)

    return {
        "body": mk("BodyCJK", fontSize=base_pt, leading=base_pt * 1.65,
                   spaceAfter=base_pt * 0.5),
        "chapter": mk("ChapterCJK", fontSize=base_pt + 8, leading=34,
                      spaceBefore=6, spaceAfter=16,
                      textColor=colors.HexColor("#12395c")),
        "section": mk("SectionCJK", fontSize=base_pt + 4, leading=24,
                      spaceBefore=14, spaceAfter=6,
                      textColor=colors.HexColor("#1a4f7a")),
        "sub": mk("SubCJK", fontSize=base_pt + 1, leading=19,
                  spaceBefore=10, spaceAfter=4,
                  textColor=colors.HexColor("#1a4f7a")),
        "bullet": mk("BulletCJK", fontSize=base_pt, leading=base_pt * 1.6,
                     leftIndent=16, bulletIndent=4, spaceAfter=2),
        "figlabel": mk("FigLabelCJK", fontSize=base_pt + 1,
                       leading=(base_pt + 1) * 1.8, alignment=TA_CENTER,
                       spaceBefore=8, spaceAfter=2),
        "quote": mk("QuoteCJK", fontSize=base_pt, leading=base_pt * 1.6,
                    leftIndent=14, textColor=colors.HexColor("#555555"),
                    borderPadding=4),
        "code": mk("CodeCJK", fontSize=base_pt - 1.6,
                   leading=(base_pt - 1.6) * 1.45, backColor="#f4f4f4",
                   borderPadding=5, leftIndent=6, rightIndent=6,
                   spaceBefore=4, spaceAfter=8),
        "cell": mk("CellCJK", fontSize=base_pt - 1.4,
                   leading=(base_pt - 1.4) * 1.45, spaceAfter=0),
        "head": mk("HeadCJK", fontSize=base_pt - 1.2,
                   leading=(base_pt - 1.2) * 1.45, spaceAfter=0,
                   textColor=colors.white),
    }


def _wrap_code(lines: list, width_chars: int) -> str:
    out = []
    for line in lines:
        line = line.replace("\t", "    ").replace("&", "&amp;") \
                   .replace("<", "&lt;").replace(">", "&gt;")
        cjk = len(CJK_RE.findall(line))
        width = max(20, width_chars - cjk)
        if len(line) <= width:
            out.append(line)
            continue
        while len(line) > width:
            out.append(line[:width])
            line = " " * 2 + line[width:]
        out.append(line)
    return "\n".join(out) if out else " "


def chapter_story(item: dict, cfg: dict, styles: dict,
                  avail_width: float) -> list:
    from reportlab.lib.units import mm
    from reportlab.platypus import (Image, Paragraph, Preformatted, Spacer,
                                    Table, TableStyle)
    from reportlab.platypus.flowables import PageBreakIfNotEmpty
    from reportlab.lib import colors

    src = resolve(item["path"])
    with open(src, encoding="utf-8") as f:
        text = f.read()
    blocks = split_blocks(text)
    title = item.get("title")
    if not title:
        for idx, (kind, payload) in enumerate(blocks):
            if kind == "h" and payload[0] == 1:
                title = plain(payload[1])
                break
    story: list = [PageBreakIfNotEmpty(), Paragraph(
        f'<a name="ch-{abs(hash(item["path"])) & 0xffffff}"/>'
        + inline(title or item["path"]), styles["chapter"])]

    body_pt = float(cfg.get("body_font_pt", 10.5))
    wrap_chars = max(40, int(avail_width / (body_pt * 0.52)))
    for idx, (kind, payload) in enumerate(blocks):
        if kind == "h":
            level, txt = payload
            if level == 1 and plain(txt) == (title or ""):
                continue                      # 文件自己的标题＝章标题，不重复
            style = styles["section"] if level <= 2 else \
                (styles["sub"] if level <= 4 else styles["body"])
            story.append(Paragraph(inline(txt), style))
        elif kind == "p":
            nxt = blocks[idx + 1] if idx + 1 < len(blocks) else ("", None)
            is_fig_label = (nxt[0] == "img"
                            and re.fullmatch(r"\*\*[^*]+\*\*", payload))
            style = styles["figlabel"] if is_fig_label else styles["body"]
            story.append(Paragraph(inline(payload), style))
        elif kind == "bullet":
            depth, txt = payload
            story.append(Paragraph(
                inline(txt), styles["bullet"],
                bulletText="•" if depth == 0 else "◦"))
        elif kind == "number":
            depth, num, txt = payload
            story.append(Paragraph(inline(txt), styles["bullet"],
                                   bulletText=f"{num}."))
        elif kind == "quote":
            story.append(Paragraph(
                inline(" ".join(_strip_quote(l) for l in payload)),
                styles["quote"]))
        elif kind == "code":
            box = _code_box_class()
            story.append(box(_wrap_code(payload, wrap_chars),
                             styles["code"], maxLineLength=wrap_chars))
        elif kind == "hr":
            story.append(Spacer(1, 6))
        elif kind == "img":
            story.extend(_image_flowable(payload, item["path"], cfg,
                                         avail_width))
        elif kind == "table":
            story.extend(_table_flowable(payload, styles, avail_width))
    return story


def _strip_quote(line: str) -> str:
    return re.sub(r"^\s*>\s?", "", line).strip()


def _image_flowable(attrs: dict, doc_path: str, cfg: dict,
                    avail_width: float) -> list:
    from reportlab.lib.units import mm
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import Image, Paragraph

    if not cfg.get("include_images", True):
        return []
    src = str(attrs.get("src") or "")
    if not src or src.startswith("http"):
        return []
    path = resolve(os.path.join(os.path.dirname(doc_path), src))
    if not os.path.exists(path):
        return []
    try:
        img = Image(path)                 # 不带宽高 = 原始像素尺寸（等比）
    except Exception:
        return []
    ratio = img.drawHeight / img.drawWidth if img.drawWidth else 1.0
    # 只给 width 会让 reportlab 保留原始高度、横向压扁——自己按原图比例算高
    if attrs.get("width"):
        try:
            img.drawWidth = float(str(attrs["width"]).replace("px", ""))
        except ValueError:
            pass
        img.drawHeight = img.drawWidth * ratio
    if img.drawWidth > avail_width:       # 超版心：按宽缩，等比
        img.drawHeight *= avail_width / img.drawWidth
        img.drawWidth = avail_width
    max_h = float(cfg.get("max_image_height_mm", 110)) * mm
    if img.drawHeight > max_h:            # 太高：按高缩，等比
        img.drawWidth *= max_h / img.drawHeight
        img.drawHeight = max_h
    img.hAlign = "CENTER"        # 图与说明都居中，别一个居左一个居中
    out: list = [img]
    caption = attrs.get("alt")
    if caption:
        style = ParagraphStyle(name="Cap", fontName=FONT, fontSize=8.5,
                               leading=12, textColor="#666666",
                               alignment=TA_CENTER, spaceBefore=2,
                               spaceAfter=6)
        out.append(Paragraph(inline(caption), style))
    return out


def _table_flowable(rows: list, styles: dict, avail_width: float) -> list:
    from reportlab.lib import colors
    from reportlab.platypus import Paragraph, Spacer, Table, TableStyle

    if not rows:
        return []
    cols = max(len(r) for r in rows)
    data = []
    for idx, row in enumerate(rows):
        cells = [Paragraph(inline(c), styles["head" if idx == 0 else "cell"])
                 for c in row] + [""] * (cols - len(row))
        data.append(cells)
    width = avail_width / cols
    table = Table(data, colWidths=[width] * cols, repeatRows=1)
    table.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#bbbbbb")),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#2c5f8a")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    return [table, Spacer(1, 8)]


def build_pdf(cfg: dict, out_path: str) -> dict:
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.platypus import (BaseDocTemplate, Frame, PageBreak,
                                    PageTemplate, Paragraph, Spacer)
    from reportlab.platypus.tableofcontents import TableOfContents
    from reportlab.lib.styles import ParagraphStyle

    pdfmetrics.registerFont(UnicodeCIDFont(FONT))
    # <b>/<i> 一律映射回同一套 CID 字体：STSong-Light 没有粗斜体，
    # 让 reportlab 去找 Helvetica-Bold 会在中文处变方块。
    pdfmetrics.registerFontFamily(FONT, normal=FONT, bold=FONT,
                                  italic=FONT, boldItalic=FONT)

    size = PAGE_SIZES[cfg["page"]]
    m = cfg.get("margins_mm", {})
    left = float(m.get("left", 20)) * mm
    right = float(m.get("right", 18)) * mm
    top = float(m.get("top", 18)) * mm
    bottom = float(m.get("bottom", 18)) * mm
    avail = size[0] - left - right
    styles = build_styles(float(cfg.get("body_font_pt", 10.5)))
    title = cfg.get("title", "手册")
    subtitle = cfg.get("subtitle", "")
    show_num = bool(cfg.get("page_numbers", True))

    story: list = []
    if cfg.get("cover", True):
        story = _cover(title, subtitle, styles, size, left, right, top)
    if cfg.get("toc", True):
        toc = TableOfContents()
        toc.levelStyles = [
            ParagraphStyle(name="TOC0", fontName=FONT, fontSize=12,
                           leading=20, leftIndent=0),
            ParagraphStyle(name="TOC1", fontName=FONT, fontSize=10.5,
                           leading=16, leftIndent=16),
        ]
        if int(cfg.get("toc_depth", 2)) < 2:
            toc.levelStyles = toc.levelStyles[:1]
        story.append(Paragraph("目 录", styles["chapter"]))
        story.append(toc)

    for item in cfg["documents"]:
        story.extend(chapter_story(item, cfg, styles, avail))

    def on_page(canv: Any, doc: Any) -> None:
        if cfg.get("cover", True) and canv.getPageNumber() == 1:
            return
        canv.saveState()
        canv.setFont(FONT, 8)
        canv.setFillColorRGB(0.45, 0.45, 0.45)
        canv.drawString(left, size[1] - top + 8 * mm, title)
        if show_num:
            canv.drawRightString(size[0] - right, 12 * mm,
                                 f"第 {canv.getPageNumber()} 页")
        canv.setStrokeColorRGB(0.85, 0.85, 0.85)
        canv.line(left, size[1] - top + 6 * mm, size[0] - right,
                  size[1] - top + 6 * mm)
        canv.restoreState()

    class _Doc(BaseDocTemplate):
        def afterFlowable(self, flowable: object) -> None:
            if not isinstance(flowable, Paragraph):
                return
            name = flowable.style.name
            level = {"ChapterCJK": 0, "SectionCJK": 1}.get(name)
            if level is None or level >= int(cfg.get("toc_depth", 2)):
                return
            self.notify("TOCEntry", (level, _toc_text(flowable), self.page))

    doc = _Doc(out_path, pagesize=size, leftMargin=left, rightMargin=right,
               topMargin=top, bottomMargin=bottom,
               title=title, author="pm_workbench")
    frame = Frame(left, bottom, avail, size[1] - top - bottom, id="body")
    doc.addPageTemplates([PageTemplate(id="main", frames=[frame],
                                       onPage=on_page)])
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    doc.multiBuild(story)
    return {"output": out_path, "pages": doc.page,
            "bytes": os.path.getsize(out_path)}


def _toc_text(flowable: object) -> str:
    raw = str(getattr(flowable, "text", "")).replace("&amp;", "&")
    return plain(raw)


def _cover(title: str, subtitle: str, styles: dict, size: tuple,
           left: float, right: float, top: float) -> list:
    from reportlab.platypus import PageBreak, Paragraph, Spacer
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib import colors
    big = ParagraphStyle(name="Cover", fontName=FONT, fontSize=26, leading=40,
                         textColor=colors.HexColor("#12395c"))
    small = ParagraphStyle(name="CoverSub", fontName=FONT, fontSize=13,
                           leading=24, textColor="#4a5a6a")
    note = ParagraphStyle(name="CoverNote", fontName=FONT, fontSize=9,
                          leading=15, textColor="#888888")
    story = [Spacer(1, size[1] * 0.28),
             Paragraph(title, big), Spacer(1, 10)]
    if subtitle:
        story.append(Paragraph(subtitle, small))
    story.append(Spacer(1, 24))
    story.append(Paragraph(f"生成日期：{date.today().isoformat()}", note))
    story.append(Paragraph("本 PDF 由仓库内 Markdown 自动汇编，"
                           "内容以仓库文档为准。", note))
    story.append(PageBreak())
    return story


def main(argv: "list | None" = None) -> int:
    parser = argparse.ArgumentParser(
        prog="build_manual_pdf",
        description="按 scripts/manual_pdf.json 把手册/README 汇编成一份 PDF")
    parser.add_argument("--config", default=DEFAULT_CONFIG,
                        help=f"清单路径（默认 {DEFAULT_CONFIG}）")
    parser.add_argument("--out", default=None, help="覆盖清单里的 output")
    parser.add_argument("--check", action="store_true",
                        help="只校验清单与源文件，不生成 PDF")
    parser.add_argument("--list", action="store_true",
                        help="按顺序打印要汇编的文档")
    args = parser.parse_args(argv)

    try:
        cfg = load_config(resolve(args.config))
    except ConfigError as e:
        print(f"[错误] {e}", file=sys.stderr)
        return 1
    bad = missing_files(cfg)
    if bad:
        print("[错误] 这些文件对不上：", file=sys.stderr)
        for line in bad:
            print(f"  - {line}", file=sys.stderr)
        return 1
    if args.list:
        for i, item in enumerate(cfg["documents"], 1):
            print(f"{i:2d}. {item['path']}  {item.get('title', '')}")
        return 0
    if args.check:
        print(f"清单可用：{len(cfg['documents'])} 篇 → "
              f"{cfg.get('output', 'docs/manual.pdf')}")
        return 0
    if importlib.util.find_spec("reportlab") is None:
        print("[错误] 缺 reportlab：先在仓库根跑 `uv sync`", file=sys.stderr)
        return 1
    out_path = resolve(args.out or cfg.get("output", "docs/manual.pdf"))
    info = build_pdf(cfg, out_path)
    print(f"已生成：{os.path.relpath(info['output'], ROOT)}"
          f"（{info['pages']} 页 / {info['bytes'] / 1024:.0f} KB）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
