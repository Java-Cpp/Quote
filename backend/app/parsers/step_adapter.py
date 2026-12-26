"""STEP 适配器（Open CASCADE Technology / OCP）。

输出：
- 单位、包围盒、体积、表面积、拓扑计数（实体/壳/面/边/顶点）
- 圆柱面识别（按直径汇总，区分孔候选 / 轴/凸台候选）
- STEP 文本头信息（schema、产品名、文件头单位）

只做几何/拓扑事实提取，不推断材料、粗糙度、公差等图纸上可能缺失的信息。
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from app.parsers.base import ParseResult, ParsedFeature, ParserAdapter
from app.parsers.encrypted import detect_dlp_encryption, dlp_encrypted_message

PARSER_NAME = "OCCT-STEP"
PARSER_VERSION = "OCP 8.0.1 (OCCT)"

_SI_MM_RE = re.compile(r"SI_UNIT\s*\(\s*\.MILLI\.\s*,\s*\.METRE\.\s*\)", re.I)
_SI_M_RE = re.compile(r"SI_UNIT\s*\(\s*\$\s*,\s*\.METRE\.\s*\)", re.I)
_INCH_RE = re.compile(r"CONVERSION_BASED_UNIT\s*\(\s*'([^']*)'\s*,", re.I)
_SCHEMA_RE = re.compile(r"FILE_SCHEMA\s*\(\s*\(\s*'([^']+)'", re.I)
_PRODUCT_RE = re.compile(r"PRODUCT\s*\(\s*'([^']*)'\s*,\s*'([^']*)'", re.I)
_FILE_NAME_RE = re.compile(r"FILE_NAME\s*\(\s*'([^']*)'", re.I)


def _occt_version() -> str:
    try:
        import importlib.metadata as md
        return f"OCP {md.version('cadquery-ocp')}"
    except Exception:
        return PARSER_VERSION


def _detect_units(text: str) -> str:
    """从 STEP 文本头判断长度单位（仅用于展示，几何值统一按 mm 输出）。"""
    if _INCH_RE.search(text):
        unit = _INCH_RE.search(text).group(1).strip().upper()
        return "inch" if "INCH" in unit else unit.lower()
    if _SI_MM_RE.search(text):
        return "mm"
    if _SI_M_RE.search(text):
        return "m"
    return "mm"


def _extract_header_meta(text: str) -> dict[str, Any]:
    products = []
    for pid, pname in _PRODUCT_RE.findall(text):
        name = (pname or pid or "").strip()
        if name:
            products.append(name)
    schema_m = _SCHEMA_RE.search(text)
    fname_m = _FILE_NAME_RE.search(text)
    return {
        "schema": schema_m.group(1) if schema_m else None,
        "file_name_in_header": fname_m.group(1) if fname_m else None,
        "products": products[:50],
        "product_count": len(products),
        "units_in_file": _detect_units(text),
    }


class StepAdapter(ParserAdapter):
    """STEP/STP 解析适配器，基于 OCCT（OCP Python 绑定）。"""

    source_type = "STEP"
    parser_name = PARSER_NAME
    parser_version = _occt_version()

    def __init__(self) -> None:
        self.parser_version = _occt_version()

    def parse(self, file_path: str) -> ParseResult:
        try:
            return self._parse_impl(file_path)
        except Exception as e:  # 适配器不得抛出未处理异常
            return ParseResult(
                ok=False,
                source_type=self.source_type,
                parser_name=self.parser_name,
                parser_version=self.parser_version,
                error=f"STEP 解析异常：{type(e).__name__}: {e}",
            )

    # ------------------------------------------------------------------
    def _parse_impl(self, file_path: str) -> ParseResult:
        from OCP.BRepAdaptor import BRepAdaptor_Surface
        from OCP.BRepBndLib import BRepBndLib
        from OCP.BRepGProp import BRepGProp
        from OCP.Bnd import Bnd_Box
        from OCP.GProp import GProp_GProps
        from OCP.GeomAbs import (
            GeomAbs_Cone,
            GeomAbs_Cylinder,
            GeomAbs_Plane,
            GeomAbs_Sphere,
            GeomAbs_Torus,
        )
        from OCP.IFSelect import IFSelect_RetDone
        from OCP.Interface import Interface_Static
        from OCP.STEPControl import STEPControl_Reader
        from OCP.TopAbs import (
            TopAbs_EDGE,
            TopAbs_FACE,
            TopAbs_REVERSED,
            TopAbs_SHELL,
            TopAbs_SOLID,
            TopAbs_VERTEX,
        )
        from OCP.TopExp import TopExp_Explorer
        from OCP.TopoDS import TopoDS

        path = Path(file_path)
        if not path.exists():
            return ParseResult(
                ok=False, source_type=self.source_type,
                parser_name=self.parser_name, parser_version=self.parser_version,
                error="图纸文件不存在于存储目录",
            )

        # 企业透明加密（DLP）文件识别：首部被加密 + 尾部带 Forworld 标记
        try:
            with path.open("rb") as fh:
                raw_head = fh.read(64)
        except OSError:
            raw_head = b""
        if not raw_head.lstrip(b"\xef\xbb\xbf \t\r\n").upper().startswith(b"ISO-10303"):
            dlp = detect_dlp_encryption(path)
            if dlp:
                return ParseResult(
                    ok=False, source_type=self.source_type,
                    parser_name=self.parser_name, parser_version=self.parser_version,
                    error=dlp_encrypted_message("STEP", dlp),
                    summary={"dlp_encrypted": True, "dlp_product": dlp["product"]},
                )

        # 读文本头信息（用于单位/schema/产品名展示）
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            text = ""
        header_meta = _extract_header_meta(text) if text else {}

        # 统一以毫米读入
        try:
            Interface_Static.SetCVal_s("xstep.cascade.unit", "MM")
        except Exception:
            pass

        reader = STEPControl_Reader()
        status = reader.ReadFile(str(path))
        if status != IFSelect_RetDone:
            return ParseResult(
                ok=False, source_type=self.source_type,
                parser_name=self.parser_name, parser_version=self.parser_version,
                error=f"STEP 文件读取失败（ReadFile 状态={status}），可能格式不支持或文件损坏",
            )

        n_roots = reader.NbRootsForTransfer()
        reader.TransferRoots()
        shape = reader.OneShape()
        if shape is None or shape.IsNull():
            return ParseResult(
                ok=False, source_type=self.source_type,
                parser_name=self.parser_name, parser_version=self.parser_version,
                error="STEP 中未找到可用的几何体（形状为空）",
            )

        # 包围盒
        bbox = Bnd_Box()
        BRepBndLib.AddOptimal_s(shape, bbox, True, False)
        if bbox.IsVoid() or not bbox.HasFinitePart():
            return ParseResult(
                ok=False, source_type=self.source_type,
                parser_name=self.parser_name, parser_version=self.parser_version,
                error="几何体包围盒无效",
            )
        cmin, cmax = bbox.CornerMin(), bbox.CornerMax()
        xmin, ymin, zmin = cmin.X(), cmin.Y(), cmin.Z()
        xmax, ymax, zmax = cmax.X(), cmax.Y(), cmax.Z()
        dx, dy, dz = xmax - xmin, ymax - ymin, zmax - zmin

        # 体积 / 表面积
        vprops = GProp_GProps()
        BRepGProp.VolumeProperties_s(shape, vprops)
        volume_mm3 = max(0.0, float(vprops.Mass()))
        sprops = GProp_GProps()
        BRepGProp.SurfaceProperties_s(shape, sprops)
        area_mm2 = max(0.0, float(sprops.Mass()))

        def count(topo_type) -> int:
            exp = TopExp_Explorer(shape, topo_type)
            n = 0
            while exp.More():
                n += 1
                exp.Next()
            return n

        counts = {
            "solids": count(TopAbs_SOLID),
            "shells": count(TopAbs_SHELL),
            "faces": count(TopAbs_FACE),
            "edges": count(TopAbs_EDGE),
            "vertices": count(TopAbs_VERTEX),
        }

        # 面分类 + 圆柱面聚合
        face_types = {"plane": 0, "cylinder": 0, "cone": 0, "sphere": 0, "torus": 0, "other": 0}
        cyl_groups: dict[tuple, dict[str, Any]] = {}
        face_index = 0
        exp = TopExp_Explorer(shape, TopAbs_FACE)
        while exp.More():
            cur = exp.Current()
            face = TopoDS.Face(cur)
            surf = BRepAdaptor_Surface(face)
            st = surf.GetType()
            if st == GeomAbs_Plane:
                face_types["plane"] += 1
            elif st == GeomAbs_Cylinder:
                face_types["cylinder"] += 1
                cyl = surf.Cylinder()
                radius = float(cyl.Radius())
                diameter = round(radius * 2.0, 4)
                axis = cyl.Axis()
                direction = axis.Direction()
                location = axis.Location()
                is_hole = cur.Orientation() == TopAbs_REVERSED
                kind = "HOLE_CANDIDATE" if is_hole else "SHAFT_CANDIDATE"
                fprops = GProp_GProps()
                BRepGProp.SurfaceProperties_s(face, fprops)
                f_area = max(0.0, float(fprops.Mass()))
                key = (kind, diameter)
                grp = cyl_groups.setdefault(
                    key,
                    {
                        "kind": kind,
                        "diameter_mm": diameter,
                        "face_count": 0,
                        "total_area_mm2": 0.0,
                        "axes": set(),
                        "centers": [],
                        "faces": [],
                    },
                )
                grp["face_count"] += 1
                grp["total_area_mm2"] += f_area
                grp["axes"].add(
                    (round(direction.X(), 3), round(direction.Y(), 3), round(direction.Z(), 3))
                )
                grp["centers"].append(
                    [round(location.X(), 3), round(location.Y(), 3), round(location.Z(), 3)]
                )
                grp["faces"].append(face_index)
            elif st == GeomAbs_Cone:
                face_types["cone"] += 1
            elif st == GeomAbs_Sphere:
                face_types["sphere"] += 1
            elif st == GeomAbs_Torus:
                face_types["torus"] += 1
            else:
                face_types["other"] += 1
            face_index += 1
            exp.Next()

        features: list[ParsedFeature] = []
        for (kind, diameter), grp in sorted(cyl_groups.items(), key=lambda kv: (-kv[0][1], kv[0][0])):
            features.append(
                ParsedFeature(
                    feature_type=kind,
                    feature_name=f"Ø{diameter:g} {'孔位' if kind == 'HOLE_CANDIDATE' else '轴/凸台'}",
                    value_num=diameter,
                    unit="mm",
                    geometry_ref=",".join(f"FACE#{i}" for i in grp["faces"][:30]),
                    confidence=0.8,
                    evidence={
                        "diameter_mm": diameter,
                        "face_count": grp["face_count"],
                        "total_area_mm2": round(grp["total_area_mm2"], 4),
                        "axis_directions": [list(a) for a in list(grp["axes"])[:10]],
                        "axis_locations": grp["centers"][:30],
                        "source": "BRepAdaptor_Surface(GeomAbs_Cylinder)",
                        "note": "几何候选特征，工艺/公差含义需人工确认",
                    },
                )
            )
        if face_types["plane"]:
            features.append(
                ParsedFeature(
                    feature_type="PLANE_FACE",
                    feature_name="平面",
                    value_num=None,
                    unit=None,
                    geometry_ref="multiple",
                    confidence=0.9,
                    evidence={"face_count": face_types["plane"]},
                )
            )

        summary = {
            "bbox_mm": {
                "x_min": round(xmin, 4), "y_min": round(ymin, 4), "z_min": round(zmin, 4),
                "x_max": round(xmax, 4), "y_max": round(ymax, 4), "z_max": round(zmax, 4),
                "size_x": round(dx, 4), "size_y": round(dy, 4), "size_z": round(dz, 4),
            },
            "volume_mm3": round(volume_mm3, 4),
            "volume_cm3": round(volume_mm3 / 1000.0, 4),
            "surface_area_mm2": round(area_mm2, 4),
            "counts": counts,
            "face_types": face_types,
            "transfer_roots": int(n_roots),
            "units_output": "mm",
            **header_meta,
        }

        return ParseResult(
            ok=True,
            source_type=self.source_type,
            parser_name=self.parser_name,
            parser_version=self.parser_version,
            units="mm",
            page_width=round(dx, 4),
            page_height=round(dy, 4),
            features=features,
            summary=summary,
            raw_extract={
                "header": header_meta,
                "bbox": summary["bbox_mm"],
                "volume_mm3": summary["volume_mm3"],
                "surface_area_mm2": summary["surface_area_mm2"],
                "counts": counts,
                "face_types": face_types,
                "parser": {"name": self.parser_name, "version": self.parser_version},
            },
        )


step_adapter = StepAdapter()
