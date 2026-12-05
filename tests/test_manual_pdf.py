# -*- coding: utf-8 -*-
"""手册 PDF 汇编器（scripts/build_manual_pdf.py）的解析与产出测试。

重点不在"PDF 好不好看"（那要人眼看），而在三件容易回归的事：
  1. 清单校验：路径缺失 / 缺 documents / page 写错都要报人话错误；
  2. Markdown 解析：标题、列表续行、表格、代码块、行内代码都得进对槽；
  3. 真的能出 PDF：reportlab 在 dev 依赖里，装了就生成一个小 PDF 验头与页数。
"""
import importlib.util
import json
import pathlib

import pytest

SCRIPT = (pathlib.Path(__file__).resolve().parent.parent
          / "scripts" / "build_manual_pdf.py")


@pytest.fixture(scope="module")
def pdfmod():
    spec = importlib.util.spec_from_file_location("build_manual_pdf", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def _write(p: pathlib.Path, text: str) -> pathlib.Path:
    p.write_text(text, encoding="utf-8")
    return p


def test_config_rejects_empty_documents(pdfmod, tmp_path):
    p = tmp_path / "c.json"
    _write(p, json.dumps({"documents": []}))
    with pytest.raises(pdfmod.ConfigError):
        pdfmod.load_config(str(p))


def test_config_rejects_unknown_page(pdfmod, tmp_path):
    p = tmp_path / "c.json"
    _write(p, json.dumps({"page": "B5", "documents": [{"path": "README.md"}]}))
    with pytest.raises(pdfmod.ConfigError):
        pdfmod.load_config(str(p))


def test_config_rejects_broken_json(pdfmod, tmp_path):
    p = tmp_path / "c.json"
    _write(p, "{不是 json")
    with pytest.raises(pdfmod.ConfigError):
        pdfmod.load_config(str(p))


def test_missing_files_lists_absent_paths(pdfmod, tmp_path, monkeypatch):
    p = tmp_path / "c.json"
    _write(p, json.dumps({"output": str(tmp_path / "out.pdf"),
                          "documents": [{"path": "有/没有/这个文件.md"}]}))
    cfg = pdfmod.load_config(str(p))
    assert pdfmod.missing_files(cfg) == ["有/没有/这个文件.md"]


def test_blocks_split_headings_lists_tables_code(pdfmod):
    md = ("# 标题\n\n正文一行\n\n- 甲\n  续行甲\n- 乙\n\n"
          "| 键 | 值 |\n|---|---|\n| a | 1 |\n\n```json\n{\"k\": 1}\n```\n")
    kinds = [b[0] for b in pdfmod.split_blocks(md)]
    assert kinds == ["h", "p", "bullet", "bullet", "table", "code"]
    bullets = [b[1][1] for b in pdfmod.split_blocks(md) if b[0] == "bullet"]
    assert bullets[0] == "甲 续行甲"        # 缩进续行并进上一条
    assert bullets[1] == "乙"


def test_blocks_keep_numbered_and_quote(pdfmod):
    md = "1. 第一步\n2. 第二步\n\n> 引用一行\n"
    blocks = pdfmod.split_blocks(md)
    assert [b[0] for b in blocks] == ["number", "number", "quote"]
    assert blocks[0][1][1] == "1"


def test_table_cells_drops_outer_pipes(pdfmod):
    assert pdfmod._table_cells("| 甲 | 乙 |") == ["甲", "乙"]


def test_inline_escapes_angle_brackets(pdfmod):
    assert "&lt;b&gt;" in pdfmod.inline("看 <b> 标签")
    assert pdfmod.inline("**粗**") == "<b>粗</b>"
    assert "href='docs/x.md'" in pdfmod.inline("[文档](docs/x.md)")
    assert "[文档](docs/x.md)" not in pdfmod.inline("[文档](docs/x.md)")


def test_inline_code_with_cjk_uses_body_font(pdfmod):
    out = pdfmod.inline("跑 `db_migrate upgrade \"库路径\"` 一次")
    assert pdfmod.FONT in out            # 中文行内代码不能给 Courier（会变黑块）
    assert "Courier" not in out


def test_inline_code_ascii_keeps_monospace(pdfmod):
    out = pdfmod.inline("跑 `db_copy` 一次")
    assert "Courier" in out


def test_wrap_code_breaks_long_lines(pdfmod):
    text = pdfmod._wrap_code(["x" * 200], 40)
    assert "\n" in text                   # 换行而不是 <br/>（Preformatted 不吃 XML）
    assert max(len(line) for line in text.split("\n")) <= 45


def test_build_pdf_end_to_end(pdfmod, tmp_path):
    pytest.importorskip("reportlab", reason="reportlab 未装（uv sync 会装）")
    doc = _write(tmp_path / "a.md", "# 第一章\n\n正文。\n\n- 要点\n")
    cfg = {
        "title": "测试手册", "subtitle": "子标题", "output": str(tmp_path / "o.pdf"),
        "page": "A5", "cover": True, "toc": True, "toc_depth": 2,
        "page_numbers": True, "include_images": False,
        "documents": [{"path": str(doc), "title": "第一章"}],
    }
    info = pdfmod.build_pdf(cfg, cfg["output"])
    data = pathlib.Path(cfg["output"]).read_bytes()
    assert data.startswith(b"%PDF")
    assert info["pages"] >= 2             # 封面 + （目录）+ 正文
    assert info["bytes"] == len(data)


def test_default_config_points_at_real_files(pdfmod):
    cfg = pdfmod.load_config(pdfmod.resolve(pdfmod.DEFAULT_CONFIG))
    assert pdfmod.missing_files(cfg) == []
    assert len(cfg["documents"]) >= 10

def test_image_flowable_keeps_aspect_ratio(pdfmod, tmp_path):
    """带 width 的 <img> 也要保持原图比例（曾经被横向压扁过）。"""
    pytest.importorskip("PIL", reason="Pillow 未装（reportlab 的依赖）")
    from PIL import Image as PILImage

    png = tmp_path / "wide.png"
    PILImage.new("RGB", (200, 100), "white").save(png)
    cfg = {"include_images": True}
    flow = pdfmod._image_flowable({"src": str(png)}, str(tmp_path),
                                  cfg, 487.0)
    img = flow[0]
    assert round(img.drawWidth / img.drawHeight, 2) == 2.0

    flow = pdfmod._image_flowable({"src": str(png), "width": "300"},
                                  str(tmp_path), cfg, 487.0)
    img = flow[0]
    assert round(img.drawWidth, 1) == 300.0
    assert round(img.drawWidth / img.drawHeight, 2) == 2.0


def test_image_flowable_scales_down_to_page(pdfmod, tmp_path):
    """超版心 / 超高都按比例缩，不许单向拉伸。"""
    pytest.importorskip("PIL")
    from PIL import Image as PILImage

    tall = tmp_path / "tall.png"
    PILImage.new("RGB", (400, 4000), "white").save(tall)
    img = pdfmod._image_flowable({"src": str(tall)}, str(tmp_path),
                                 {"include_images": True}, 487.0,
                                 )[0]
    assert img.drawHeight <= 110 * 2.8347 + 0.5      # max_image_height_mm
    assert round(img.drawWidth / img.drawHeight, 2) == 0.1


def test_doc_images_all_exist():
    """文档里引用的图片必须真实存在（截图换名/搬目录时立刻报）。"""
    import pathlib
    import re

    root = pathlib.Path(__file__).resolve().parent.parent
    files = [root / "README.md"]
    files += sorted((root / "docs").glob("*.md"))
    files += sorted((root / "pm_workbench").rglob("README.md"))
    missing = []
    for f in files:
        if not f.exists():
            continue
        text = f.read_text(encoding="utf-8")
        for m in re.finditer(r'<img[^>]*src="([^"]+)"', text):
            src = m.group(1)
            if src.startswith("http"):
                continue
            if not (f.parent / src).resolve().exists():
                missing.append(f"{f.relative_to(root)}: {src}")
        for m in re.finditer(r"!\[[^\]]*\]\(([^)\s]+)\)", text):
            src = m.group(1)
            if src.startswith("http"):
                continue
            if not (f.parent / src).resolve().exists():
                missing.append(f"{f.relative_to(root)}: {src}")
    assert not missing, "这些图片路径找不到：" + "；".join(missing)


# STSong-Light（Adobe-GB1）里没有这些字形：在 PDF 里会变空白或错字（实测渲染过）。
# 文档要表达"三角/圆点/注意"，用 ▼ ● 或直接写字，别用 emoji。
BAD_GLYPHS = {
    "\u25b8": "▸（右向小三角）",
    "\u25b6": "▶（右向三角）",
    "\u2212": "−（减号）",
    "\u26a0": "⚠（警告）",
    "\u00b7": "·（间隔号）",
    "\ufe0f": "变体选择符",
}


def test_manual_docs_use_renderable_glyphs(pdfmod):
    """汇编进 PDF 的文档不许出现 CID 字体没有的字形（否则就是乱码/空白）。"""
    import pathlib

    cfg = pdfmod.load_config(pdfmod.resolve(pdfmod.DEFAULT_CONFIG))
    bad = []
    for item in cfg["documents"]:
        path = pathlib.Path(pdfmod.resolve(item["path"]))
        for lineno, line in enumerate(
                path.read_text(encoding="utf-8").splitlines(), 1):
            for ch, name in BAD_GLYPHS.items():
                if ch in line:
                    bad.append(f"{item['path']}:{lineno} 含 {name}")
            for ch in line:
                if 0x1F000 <= ord(ch) <= 0x1FAFF:
                    bad.append(f"{item['path']}:{lineno} 含 emoji "
                               f"U+{ord(ch):04X}")
    assert not bad, "这些字形 PDF 字体没有，会变空白/错字：" + "；".join(bad[:12])
