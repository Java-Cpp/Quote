"""确定性成本引擎 —— 系统价格主干。

原则：所有成本项可追溯到费率、工艺参数、材料价格或人工确认值；
金额使用 Decimal，禁止 float 作为最终计算类型。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP

# 金额统一保留 2 位小数（单价保留 4 位）
MONEY = Decimal("0.01")
PRICE = Decimal("0.0001")


def _q(v: Decimal, quantum: Decimal = MONEY) -> Decimal:
    return v.quantize(quantum, rounding=ROUND_HALF_UP)


@dataclass
class CostBreakdown:
    """成本明细项。"""
    cost_type: str
    description: str
    amount: Decimal
    unit: str = "CNY"
    formula_snapshot: dict | None = None
    rule_version: str | None = None

    def to_dict(self) -> dict:
        return {
            "cost_type": self.cost_type,
            "description": self.description,
            "amount": str(_q(self.amount)),
            "unit": self.unit,
            "formula_snapshot": self.formula_snapshot,
            "rule_version": self.rule_version,
        }


@dataclass
class CostResult:
    baseline_unit_price: Decimal
    items: list[CostBreakdown] = field(default_factory=list)
    total_cost: Decimal = Decimal("0")

    def to_dict(self) -> dict:
        return {
            "baseline_unit_price": str(_q(self.baseline_unit_price, PRICE)),
            "total_cost": str(_q(self.total_cost)),
            "items": [i.to_dict() for i in self.items],
        }


class CostEngine:
    """按规则版本逐项计算成本。

    input 结构（后续与图纸解析 / 人工确认字段对接）：
    {
        "quantity": 数量,
        "material": {"code", "unit_price_per_kg", "weight_kg", "scrap_rate"},
        "routes": [{"process_name", "hourly_rate", "setup_minutes", "cycle_minutes", "pieces"}],
        "surface_treatment": {"unit_price", "base"},
        "laser_mark": {"unit_price", "description"},
        "heat_treatment": {"unit_price", "base"},
        "outsource": {"amount"},
        "inspection": {"amount"},
        "overhead_rate": 0.15,
        "profit_rate": 0.10,
        "tax_rate": 0.13,
        "tax_included": True,
    }
    """

    def calculate(self, inp: dict, rule_version: str) -> CostResult:
        qty = Decimal(str(inp.get("quantity") or 1))
        items: list[CostBreakdown] = []
        total = Decimal("0")

        # 材料成本
        mat = inp.get("material") or {}
        if mat:
            billing = str(mat.get("billing") or "WEIGHT").upper()
            label = mat.get("display_name") or mat.get("code", "")
            if billing == "LENGTH":
                # 按长度计价（元/mm）：材料费 = 计费长度(mm) × 单价(元/mm) × 数量；重量仅作辅助校验
                length_mm = Decimal(str(mat.get("length_mm") or 0))
                unit_price_mm = Decimal(str(mat.get("unit_price_per_mm") or 0))
                material_amount = length_mm * unit_price_mm * qty
                desc = f"材料：{label} {length_mm}mm × {unit_price_mm} 元/mm"
                if qty != 1:
                    desc += f" × {qty} 件"
                aux_w = mat.get("aux_weight_kg")
                if aux_w:
                    desc += f"（辅助校验重量 {aux_w}kg）"
                items.append(
                    CostBreakdown(
                        "MATERIAL",
                        desc,
                        material_amount,
                        formula_snapshot={
                            "billing": "LENGTH",
                            "length_mm": str(length_mm),
                            "unit_price_per_mm": str(unit_price_mm),
                            "quantity": str(qty),
                            "aux_weight_kg": str(aux_w) if aux_w else None,
                        },
                        rule_version=rule_version,
                    )
                )
                total += material_amount
            else:
                weight = Decimal(str(mat.get("weight_kg") or 0))
                unit_price = Decimal(str(mat.get("unit_price_per_kg") or 0))
                scrap_rate = Decimal(str(mat.get("scrap_rate") or 0))
                material_qty = weight * (Decimal("1") + scrap_rate)
                material_amount = material_qty * unit_price * qty
                items.append(
                    CostBreakdown(
                        "MATERIAL",
                        f"材料：{label} {weight}kg × {unit_price} 元/kg × 损耗(1+{scrap_rate})",
                        material_amount,
                        formula_snapshot={
                            "billing": "WEIGHT",
                            "weight_kg": str(weight),
                            "unit_price_per_kg": str(unit_price),
                            "scrap_rate": str(scrap_rate),
                            "quantity": str(qty),
                        },
                        rule_version=rule_version,
                    )
                )
                total += material_amount

        # 加工成本（工艺路线）
        # 每道工序填时长（小时），加工费 = 时长 × 时薪；整批一次，不乘数量。
        for i, r in enumerate(inp.get("routes") or []):
            hourly = Decimal(str(r.get("hourly_rate") or 0))
            hours = Decimal(str(r.get("hours") if r.get("hours") is not None else 1))
            amount = (hours * hourly).quantize(Decimal("0.01"))
            items.append(
                CostBreakdown(
                    "PROCESSING",
                    f"工序：{r.get('process_name', f'工序{i+1}')} ({hours:g} 小时 × {hourly} 元/h)",
                    amount,
                    formula_snapshot={
                        "hours": str(hours),
                        "hourly_rate": str(hourly),
                    },
                    rule_version=rule_version,
                )
            )
            total += amount

        # 表面处理
        st = inp.get("surface_treatment")
        if st:
            amount = Decimal(str(st.get("unit_price") or 0)) * Decimal(str(st.get("base") or 1)) * qty
            items.append(
                CostBreakdown(
                    "SURFACE_TREATMENT",
                    st.get("description") or "表面处理",
                    amount,
                    formula_snapshot={"unit_price": str(st.get("unit_price") or 0), "base": str(st.get("base") or 1), "quantity": str(qty)},
                    rule_version=rule_version,
                )
            )
            total += amount

        # 激光打码（按件计费：单价 × 数量）
        lm = inp.get("laser_mark")
        if lm:
            lm_price = Decimal(str(lm.get("unit_price") or 0))
            amount = lm_price * qty
            items.append(
                CostBreakdown(
                    "LASER_MARK",
                    lm.get("description") or f"激光打码：¥{lm_price}/件 × {qty} 件",
                    amount,
                    formula_snapshot={
                        "unit_price": str(lm_price),
                        "quantity": str(qty),
                    },
                    rule_version=rule_version,
                )
            )
            total += amount

        # 热处理
        ht = inp.get("heat_treatment")
        if ht:
            amount = Decimal(str(ht.get("unit_price") or 0)) * Decimal(str(ht.get("base") or 1)) * qty
            items.append(CostBreakdown("HEAT_TREATMENT", "热处理", amount, rule_version=rule_version))
            total += amount

        # 外协
        out = inp.get("outsource")
        if out:
            amount = Decimal(str(out.get("amount") or 0))
            items.append(CostBreakdown("OUTSOURCE", "外协", amount, rule_version=rule_version))
            total += amount

        # 检验
        insp = inp.get("inspection")
        if insp:
            amount = Decimal(str(insp.get("amount") or 0))
            items.append(CostBreakdown("INSPECTION", "检验", amount, rule_version=rule_version))
            total += amount

        # 管理/制造费用（按比例）
        overhead_rate = Decimal(str(inp.get("overhead_rate") or 0))
        if overhead_rate > 0:
            amount = total * overhead_rate
            items.append(CostBreakdown("OVERHEAD", f"管理费用 {overhead_rate*100}%", amount, rule_version=rule_version))
            total += amount

        # 利润
        profit_rate = Decimal(str(inp.get("profit_rate") or 0))
        if profit_rate > 0:
            amount = total * profit_rate
            items.append(CostBreakdown("PROFIT", f"利润 {profit_rate*100}%", amount, rule_version=rule_version))
            total += amount

        # 税额
        tax_rate = Decimal(str(inp.get("tax_rate") or 0))
        tax_included = inp.get("tax_basis") == "TAX_INCLUDED"
        if tax_included and tax_rate > 0:
            amount = total * tax_rate
            items.append(CostBreakdown("TAX", f"税额 {tax_rate*100}%", amount, rule_version=rule_version))
            total += amount

        unit_price = total / qty if qty > 0 else total
        return CostResult(baseline_unit_price=unit_price, items=items, total_cost=total)


cost_engine = CostEngine()
