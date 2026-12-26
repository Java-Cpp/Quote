"""批量解析报价目录图纸，生成 11 维零件清单。

数据流：
1. STEP（3D）→ 尺寸(bbox)/体积/表面积/面类型(形态)
2. DWG（2D）→ 材料牌号、表面处理（标题栏文字）
3. 历史 JSON → 材料对照（料号→材料，最准确）
4. materials 表 → 密度 density_kg_m3
5. 重量 = 体积(mm³) / 1e9 * 密度(kg/m³)

输出：CSV 清单到 报价/图纸/清单/
"""
from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.parsers.step_adapter import step_adapter
from app.parsers.dwg_adapter import dwg_adapter

ROOT = Path(r"C:/Users/Administrator/Desktop/报价")
OUT_DIR = ROOT / "图纸" / "清单"
HISTORY_JSON = Path(r"C:/Users/Administrator/Desktop/demo/backend/app/data/history_26115195_split.json")

# ---- 材料归一化：自由文本 -> materials code ----
_MATERIAL_ALIAS = {
    "201不锈钢": "201", "201": "201",
    "303不锈钢": "303", "303": "303",
    "304不锈钢": "304", "304": "304",
    "316l不锈钢": "316L", "316l": "316L", "316L": "316L",
    "40cr": "40Cr", "40Cr": "40Cr",
    "45#": "45#", "45": "45#", "45号钢": "45#", "45钢": "45#",
    "5052": "5052",
    "6061-t6": "6061-T6", "6061t6": "6061-T6", "6061": "6061-T6", "铝排": "6061-T6", "铝": "6061-T6",
    "7075-t6": "7075-T6", "7075": "7075-T6",
    "abs": "ABS", "ABS": "ABS",
    "h62": "H62", "H62": "H62",
    "pc": "PC", "PC": "PC", "pc透明板": "PC", "pc板": "PC",
    "pom": "POM", "POM": "POM", "赛钢": "POM",
    "q235": "Q235", "Q235": "Q235", "a3板": "Q235", "a3": "Q235", "冷板": "Q235",
    "t2": "T2", "T2": "T2",
    "电木板": "电木板", "酚醛": "电木板",
    "镀铬棒": "镀铬棒",
    "镀锌板": "镀锌板", "secc": "镀锌板",
    "硅胶板": "硅胶板", "硅胶": "硅胶板",
    "亚克力板": "亚克力板", "亚克力": "亚克力板", "pmma": "亚克力板",
    "优力胶板": "优力胶板", "优力胶": "优力胶板", "pu": "优力胶板",
}

# ---- 面类型 -> 形态判断 ----
_ROUND = {"ROD", "TUBE", "LENGTH"}


def normalize_material(raw: str | None) -> str:
    if not raw:
        return ""
    s = raw.strip()
    # 直接命中
    if s in _MATERIAL_ALIAS:
        return _MATERIAL_ALIAS[s]
    # 忽略大小写/空格
    key = s.lower().replace(" ", "")
    for alias, code in _MATERIAL_ALIAS.items():
        if alias.lower().replace(" ", "") == key:
            return code
    # 包含匹配（"201不锈钢"里找201）
    for alias, code in _MATERIAL_ALIAS.items():
        if alias and alias in s:
            return code
    return s  # 无法归一，保留原文


def infer_shape(summary: dict) -> str:
    """基于几何面类型判断毛坯形态（回转体 vs 方料）。

    读不到几何信息（bbox 为空、无有效三边）时，返回「不规则/未知」。
    """
    bbox = summary.get("bbox_mm", {})
    if not bbox:
        return "不规则/未知"
    ft = summary.get("face_types", {})
    cyl = ft.get("cylinder", 0)
    sizes = sorted([
        abs(bbox.get("size_x", 0)),
        abs(bbox.get("size_y", 0)),
        abs(bbox.get("size_z", 0)),
    ])
    a, b, c = sizes[0], sizes[1], sizes[2]
    if b <= 0:
        return "不规则/未知"
    # 两个小边接近 + 有圆柱面 -> 回转体（圆棒）
    small_ratio = a / b if b > 0 else 0
    if cyl > 0 and small_ratio > 0.8:
        # 细长 -> 圆棒；短粗 -> 可能圆管/圆盘，统一按圆棒记录
        return "ROD"
    return "SQUARE"


def format_dims(shape: str, bbox: dict) -> str:
    """格式化为 长×宽×高 或 Φ直径×长。"""
    if not bbox:
        return ""
    sx = round(abs(bbox.get("size_x", 0)), 2)
    sy = round(abs(bbox.get("size_y", 0)), 2)
    sz = round(abs(bbox.get("size_z", 0)), 2)
    sizes = sorted([sx, sy, sz])
    a, b, c = sizes[0], sizes[1], sizes[2]
    if shape == "不规则/未知":
        return ""  # 读不到三边有效尺寸，留空
    if shape == "ROD":
        # 直径=两个小边的均值，长=最大边
        dia = round((a + b) / 2, 2)
        return f"Φ{dia:g}×{c:g}"
    return f"{c:g}×{b:g}×{a:g}"


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    # 1. 历史材料对照
    hist_material = {}
    hist_data = {}
    if HISTORY_JSON.exists():
        data = json.load(open(HISTORY_JSON, encoding="utf-8"))
        for r in data:
            no = r.get("料号", "")
            if no:
                hist_material[no] = r.get("材料", "")
                hist_data[no] = r

    # 2. materials 密度
    import psycopg2
    conn = psycopg2.connect(host="127.0.0.1", user="postgres", password="postgres", dbname="quoting")
    cur = conn.cursor()
    cur.execute("SELECT code, density_kg_m3 FROM materials")
    density_map = {code: float(d) for code, d in cur.fetchall() if d is not None}
    conn.close()

    # 3. 遍历所有 STEP
    steps = sorted(set(ROOT.rglob("*.step")) | set(ROOT.rglob("*.STEP")))
    rows = []
    for f in steps:
        no = f.stem
        # 类别（只有 S 加工件 / BJ 钣金件两类；电箱 DX 已移除）
        rel = str(f.relative_to(ROOT))
        if "CAD图" in rel:
            cat = "BJ"
        else:
            cat = "S"

        row = {
            "料号": no, "类别": cat,
            "材料": "", "形态": "不规则/未知", "尺寸": "",
            "体积mm3": "", "表面积mm2": "", "重量kg": "",
            "批量": "", "公差": "", "表面处理": "", "螺纹": "",
        }

        # STEP 几何
        r = step_adapter.parse(str(f))
        if r.ok and r.summary:
            s = r.summary
            bbox = s.get("bbox_mm", {})
            vol = s.get("volume_mm3")
            area = s.get("surface_area_mm2")
            shape = infer_shape(s)
            row["形态"] = shape
            row["尺寸"] = format_dims(shape, bbox)
            row["体积mm3"] = round(vol, 2) if vol is not None else ""
            row["表面积mm2"] = round(area, 2) if area is not None else ""

        # BJ 钣金件：几何是折弯/装配体，形态统一归「不规则/未知」，尺寸留空，交人工确认
        if cat == "BJ":
            row["形态"] = "不规则/未知"
            row["尺寸"] = ""

        # 材料：优先历史对照，其次 DWG
        material = hist_material.get(no, "")
        if not material:
            # 从 DWG 提取
            dwg_f = f.with_suffix(".dwg")
            if dwg_f.exists():
                dr = dwg_adapter.parse(str(dwg_f))
                if dr.ok:
                    for a in dr.annotations:
                        if a.annotation_type == "MATERIAL":
                            material = a.raw_text
                            break
        row["材料"] = normalize_material(material)

        # 重量 = 体积 × 密度
        code = row["材料"]
        if row["体积mm3"] != "" and code in density_map:
            vol_m3 = float(row["体积mm3"]) / 1e9  # mm³ -> m³
            weight = vol_m3 * density_map[code]
            row["重量kg"] = round(weight, 4)

        # 历史补充：批量、表面处理
        if no in hist_data:
            hd = hist_data[no]
            if hd.get("采购数") is not None:
                row["批量"] = hd["采购数"]
            if hd.get("表面处理"):
                row["表面处理"] = hd["表面处理"]

        # DWG 表面处理（若历史没有）
        if not row["表面处理"]:
            dwg_f = f.with_suffix(".dwg")
            if dwg_f.exists():
                dr = dwg_adapter.parse(str(dwg_f))
                if dr.ok:
                    texts = [a.raw_text for a in dr.annotations if a.annotation_type == "TEXT"]
                    # 找"表面处理"标签后面的值，或直接找常见表面处理词
                    for a in dr.annotations:
                        if a.annotation_type == "TEXT" and a.raw_text in ("无", "喷漆", "喷砂", "阳极氧化", "镀铬", "烤漆", "拉丝"):
                            row["表面处理"] = a.raw_text
                            break

        rows.append(row)

    # 4. 形态存疑归一 + 待确认标记
    for r in rows:
        notes = []
        shape_doubt = False

        # BJ 钣金件：统一归「不规则/未知」（折弯/装配体，形态由人工确认）
        if r["类别"] == "BJ":
            notes.append("钣金件形态统一归「不规则/未知」，请人工确认")

        # 形态读不到（原本就是不规则/未知）
        if r["形态"] == "不规则/未知":
            shape_doubt = True
            if r["类别"] != "BJ":
                notes.append("毛坯形态读不到，已默认「不规则/未知」，请人工确认")

        # 判断存疑 → 统一归「不规则/未知」
        if shape_doubt or r["类别"] == "BJ":
            r["形态"] = "不规则/未知"
            r["尺寸"] = ""

        if not r["材料"]:
            notes.append("材料未识别，请人工补")
        r["待确认"] = "；".join(notes)

    # 5. 写 CSV
    out_csv = OUT_DIR / "零件11维清单.csv"
    fields = ["料号", "类别", "材料", "形态", "尺寸", "体积mm3", "表面积mm2", "重量kg", "批量", "公差", "表面处理", "螺纹", "待确认"]
    with open(out_csv, "w", newline="", encoding="utf-8-sig") as fp:
        w = csv.DictWriter(fp, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in fields})

    # 6. 写 Excel（更直观）
    try:
        import openpyxl
        from openpyxl.styles import Font, PatternFill, Alignment
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "零件11维清单"
        header = ["料号", "类别", "材料", "形态", "尺寸", "体积mm3", "表面积mm2", "重量kg", "批量", "公差", "表面处理", "螺纹", "待确认"]
        ws.append(header)
        # 表头样式
        hfill = PatternFill("solid", fgColor="4472C4")
        for c in ws[1]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = hfill
            c.alignment = Alignment(horizontal="center")
        # 数据
        warn_fill = PatternFill("solid", fgColor="FFF2CC")
        for r in rows:
            ws.append([r.get(k, "") for k in header])
            if r.get("待确认"):
                for c in ws[ws.max_row]:
                    c.fill = warn_fill
        # 列宽
        widths = [22, 8, 10, 10, 20, 14, 14, 12, 8, 8, 20, 8, 40]
        for i, w in enumerate(widths, 1):
            ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = w
        out_xlsx = OUT_DIR / "零件11维清单.xlsx"
        wb.save(out_xlsx)
    except Exception as e:
        out_xlsx = None
        print("Excel 生成失败:", e)

    print(f"处理完成：共 {len(rows)} 个零件")
    print(f"输出 CSV：{out_csv}")
    if out_xlsx:
        print(f"输出 Excel：{out_xlsx}")

    # 统计
    filled_mat = sum(1 for r in rows if r["材料"])
    filled_wt = sum(1 for r in rows if r["重量kg"] != "")
    warn = sum(1 for r in rows if r["待确认"])
    print(f"材料已填充：{filled_mat}/{len(rows)}")
    print(f"重量已计算：{filled_wt}/{len(rows)}")
    print(f"待人工确认：{warn} 项")
    missing = [r["料号"] for r in rows if not r["材料"]]
    if missing:
        print(f"材料缺失的料号：{missing}")


if __name__ == "__main__":
    main()
