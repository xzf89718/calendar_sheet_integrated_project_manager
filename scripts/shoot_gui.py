# -*- coding: utf-8 -*-
# 职责：给各子包 README 重拍 GUI 截图——造合成库 → 进程内开窗口、填好数据 →
#   PrintWindow 抓窗口自身像素 → 写 figure/gui/<模块>.png。
# 对外入口：main()（默认全拍；给模块名只拍那几个，如 `db_split db_merge`）。
# 依赖：Windows + 有桌面会话（ctypes/PrintWindow）、reportlab 那套 dev 依赖里的
#   Pillow、以及本仓库的 tkinter 界面。
# 约束：只在仓库内工作——合成库与临时配置全在 .tmp/gui/，截图只写 figure/gui/；
#   不读仓库外任何文件（窗口像素由 Windows 当场绘制，不涉及磁盘读取）。
#   截图用的临时 fields.json 会关掉多余显示列、去掉 ui 字号覆盖，免得窗口装不下界面。
import ctypes
import os
import shutil
import sys
import time
import tkinter as tk
from ctypes import wintypes

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, ROOT)

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
user32.SetProcessDPIAware()          # 先声明 DPI，窗口尺寸与位图才一致

from PIL import Image

WORK = r".tmp\gui"
OUT = r"figure\gui"


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG),
                ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
                ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD),
                ("biXPelsPerMeter", wintypes.LONG),
                ("biYPelsPerMeter", wintypes.LONG),
                ("biClrUsed", wintypes.DWORD),
                ("biClrImportant", wintypes.DWORD)]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER),
                ("bmiColors", wintypes.DWORD * 3)]


def grab_window(hwnd: int) -> Image.Image:
    r = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    w, h = r.right - r.left, r.bottom - r.top
    hdc = user32.GetWindowDC(hwnd)
    mem = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
    gdi32.SelectObject(mem, bmp)
    user32.PrintWindow(hwnd, mem, 2)          # PW_RENDERFULLCONTENT
    bi = BITMAPINFO()
    bi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bi.bmiHeader.biWidth = w
    bi.bmiHeader.biHeight = -h
    bi.bmiHeader.biPlanes = 1
    bi.bmiHeader.biBitCount = 32
    buf = ctypes.create_string_buffer(w * h * 4)
    gdi32.GetDIBits(mem, bmp, 0, h, buf, ctypes.byref(bi), 0)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(mem)
    user32.ReleaseDC(hwnd, hdc)
    return Image.frombuffer("RGBA", (w, h), buf, "raw", "BGRA", 0, 1
                            ).convert("RGB")


def capture_root(root: tk.Tk, name: str, size: tuple | None = None) -> None:
    for _ in range(3):
        root.update()
        time.sleep(0.2)
    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    if size:
        # 高 DPI 下窗口按物理像素算，截图尺寸同样按 DPI 放大
        scale = float(root.winfo_fpixels("1i")) / 96.0
        w, h = int(round(size[0] * scale)), int(round(size[1] * scale))
    else:
        # 默认窗口可能比内容窄（用户 fields.json 里配的尺寸），截图别被裁掉
        w = min(max(root.winfo_reqwidth(), root.winfo_width()), sw - 160)
        h = min(max(root.winfo_height(), 700), sh - 200)
    root.maxsize(10000, 10000)
    # 超过屏幕的区域 PrintWindow 抓出来是黑块：截图窗口限制在屏幕内并显式定位
    w = min(w, sw - 40)
    h = min(h, sh - 80)
    root.geometry(f"{w}x{h}+40+40")
    for _ in range(4):
        root.update()
        time.sleep(0.25)
    # Windows 下把窗口放大后新露出的区域偶发不重绘（PrintWindow 抓到黑块）：
    # 收起再展开一次强制全窗口重画
    root.withdraw()
    root.update_idletasks()
    root.deiconify()
    root.update()
    time.sleep(0.2)
    root.update()
    img = grab_window(int(root.wm_frame(), 16))
    path = os.path.join(OUT, name + ".png")
    img.save(path, optimize=True)
    print(f"{name}: {img.size[0]}x{img.size[1]} -> {path}")


def shot(name: str, build, size: tuple | None = None) -> None:
    root = build()
    try:
        capture_root(root, name, size)
    finally:
        root.destroy()
        time.sleep(0.4)


# 有些子模块把 root 包在 run_gui() 里并直接 mainloop：把 mainloop 变空转，
# 拿回 root 之后我们自己抓像素，最后 destroy。
def run_without_mainloop(fn) -> tk.Tk:
    orig = tk.Tk.mainloop
    tk.Tk.mainloop = lambda self, n=0: None
    try:
        fn()
    finally:
        tk.Tk.mainloop = orig
    return tk._default_root


# ---------------- 各工具：建窗口 + 填数据 ----------------

def _mk(app_cls, setup):
    def build() -> tk.Tk:
        app = app_cls()
        app.update()
        setup(app)
        return app
    return build


def s_assign(app) -> None:
    from pm_workbench.core.config import CFG
    app.path_var.set(os.path.join(WORK, "sales_pm.db"))
    app._load()
    app.col_var.set(CFG.labels.get("city", "city"))   # 这里要的是显示名
    app.val_var.set("北京")
    app._fill_current()
    app._preview()


def s_copy(app) -> None:
    app.path_a.set(os.path.join(WORK, "sales_pm.db"))
    app.path_b.set(os.path.join(WORK, "sales_pm_b.db"))
    app._load()


def s_append(app) -> None:
    app.path_t.set(os.path.join(WORK, "sales_pm.db"))
    app.src_list.insert("end", os.path.join(WORK, "sales_pm_b.db"))
    app._preview()


def s_split(app) -> None:
    app.src_var.set(os.path.join(WORK, "sales_pm.db"))
    app._load()
    out = os.path.join(WORK, "split_out")
    os.makedirs(out, exist_ok=True)
    from pm_workbench.core.config import CFG
    app.key_var.set(CFG.labels.get("city", "city"))   # 这里要显示名
    app.dir_var.set(out)
    app._preview()


def s_clean(app) -> None:
    app.path_var.set(os.path.join(WORK, "weekly.xlsx"))
    app._load()
    app._clean()


def s_merge(app) -> None:
    app.target_var.set(os.path.join(WORK, "sales_pm.db"))
    app.source_var.set(os.path.join(WORK, "sales_pm_b.db"))
    app._make_plan()


def build_recycled() -> tk.Tk:
    from pm_workbench.core.db import Database
    from pm_workbench.tools.db_recycled import recycled_gui as g
    path = os.path.join(WORK, "sales_pm.db")
    return run_without_mainloop(lambda: g.run_gui(Database(path), path))


def build_quick_config() -> tk.Tk:
    from pm_workbench.tools.quick_config import edit_gui as g
    from pm_workbench.tools.quick_config.__main__ import main as qc_main
    path = os.path.join(WORK, "fields.json")

    def go() -> None:
        qc_main(["gui", "--path", path])
    return run_without_mainloop(go)


def build_data() -> None:
    from openpyxl import Workbook

    shutil.rmtree(WORK, ignore_errors=True)
    os.makedirs(WORK, exist_ok=True)
    # 截图用的临时配置：列少一点、字号用代码默认值，免得窗口装不下界面
    import json
    spec = json.load(open("fields.json", encoding="utf-8"))
    keep = set(os.environ.get("SHOT_COLS",
                              "start_date,customer,city").split(","))
    for e in spec.get("display_mainsheet", []):
        if e.get("name") not in keep:
            e["on"] = False
    spec.pop("ui", None)
    with open(os.path.join(WORK, "fields.json"), "w",
              encoding="utf-8") as f:
        json.dump(spec, f, ensure_ascii=False, indent=2)

    # fields.json 先写好再 import db/config：PW_HOME 指向 WORK，太早导入会找不到配置
    from pm_workbench.core.db import Database
    dbp = os.path.join(WORK, "sales_pm.db")
    db = Database(dbp)
    rows = [
        ("合成客户甲", "北京", "合成产品A", "方案确认", 60, 120000.0,
         "2025-06-03", "2025-06-20", "客户要一版报价，下周跟进"),
        ("合成客户乙", "上海", "合成产品B", "试用中", 40, 80000.0,
         "2025-05-18", "2025-06-18", "试用到第 3 周，反馈良好"),
        ("合成客户丙", "北京", "合成产品A", "已成交", 100, 260000.0,
         "2025-04-02", "2025-06-25", "已签约，等待首笔回款"),
        ("合成客户丁", "深圳", "合成产品C", "初步沟通", 20, 30000.0,
         "2025-06-10", "2025-06-28", "刚接触，需求还在确认"),
        ("合成客户戊", "上海", "合成产品D", "已放弃", 0, 15000.0,
         "2025-03-11", "2025-06-30", "预算砍掉，暂停"),
        ("合成客户己", "北京", "合成产品B", "方案确认", 55, 99000.0,
         "2025-05-29", "2025-07-02", "等采购流程"),
    ]
    pids = []
    for (cust, city, prod, status, prob, amt, start, nxt, note) in rows:
        pids.append(db.create_project(
            _strict=False, changed_by="示例", start_date=start, customer=cust, city=city,
            product=prod, brief=f"{cust}的{prod}", status=status,
            probability=prob, amount=amt, followup_note=note,
            next_followup=nxt, close_date="", fail_reason=""))
    db.add_snapshot(pids[0], _strict=False, changed_by="示例", status="方案确认",
                    probability=70,
                    followup_note="客户要一版报价，下周跟进；已发报价单")
    db.delete_project(pids[4], deleted_by="示例", reason="预算取消")
    db.close()

    shutil.copy(dbp, os.path.join(WORK, "sales_pm_b.db"))
    db2 = Database(os.path.join(WORK, "sales_pm_b.db"))
    db2.create_project(_strict=False, changed_by="示例", start_date="2025-06-15",
                       customer="合成客户庚", city="杭州", product="合成产品A",
                       brief="另一台机器上记的项目", status="初步沟通",
                       probability=30, amount=50000.0,
                       followup_note="同事那边新建的", next_followup="2025-07-05")
    db2.close()

    wb = Workbook()
    ws = wb.active
    ws.title = "跟进"
    ws.append(["修改日期", "项目名称", "跟进记录", "负责人"])
    ws.append(["2025-06-03", "合成客户甲", "2025-06-03 发了报价单", "示例"])
    ws.append(["2025-06-04", "合成客户乙", "2025-06-04 试用反馈", "示例"])
    ws.append(["2025-06-05", "合成客户丙", "上周汇总，非当日", "示例"])
    wb.save(os.path.join(WORK, "weekly.xlsx"))


def main() -> None:
    os.makedirs(OUT, exist_ok=True)
    os.environ["PW_HOME"] = os.path.abspath(WORK)
    if "--data-only" not in sys.argv:
        build_data()

    from pm_workbench.tools.db_assign.assign_gui import AssignApp
    from pm_workbench.tools.db_copy.copy_gui import CopierApp
    from pm_workbench.tools.db_append.append_gui import AppendApp
    from pm_workbench.tools.db_split.split_gui import SplitApp
    from pm_workbench.tools.weekreport_clean.clean_gui import CleanApp
    from pm_workbench.tools.db_merge.merge_gui import MergeApp

    jobs = [
        ("db_assign", _mk(AssignApp, s_assign), (940, 820)),
        ("db_copy", _mk(CopierApp, s_copy), (1760, 800)),
        ("db_append", _mk(AppendApp, s_append), (860, 760)),
        ("db_split", _mk(SplitApp, s_split), (760, 700)),
        ("weekreport_clean", _mk(CleanApp, s_clean), (1000, 860)),
        ("db_merge", _mk(MergeApp, s_merge), (1420, 800)),
        ("db_recycled", build_recycled, (860, 620)),
        ("quick_config", build_quick_config, (1060, 780)),
    ]
    only = [a for a in sys.argv[1:] if not a.startswith("--")]
    for name, build, size in jobs:
        if only and name not in only:
            continue
        try:
            shot(name, build, size)
        except Exception as e:
            print(f"{name}: FAILED {type(e).__name__}: {e}")


if __name__ == "__main__":
    main()
