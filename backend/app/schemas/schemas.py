"""Pydantic 请求/响应模型。"""
from datetime import datetime
from typing import Any, Optional
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field


# ---- 认证 ----
class LoginRequest(BaseModel):
    username: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    display_name: str
    roles: list[str]


class UserOut(BaseModel):
    id: UUID
    username: str
    display_name: str
    email: Optional[EmailStr] = None
    is_active: bool
    roles: list[str] = []

    model_config = {"from_attributes": True}


# ---- 加工工序（手动选择 / AI 识图建议） ----
class ProcessPlanItem(BaseModel):
    """加工工序与时长（手动选择或 AI 识图建议；时薪仍取自计价配置的工艺路线，加工费 = 时长 × 时薪，整批一次不乘数量）。"""
    process_name: str = Field(min_length=1, max_length=120)
    hours: float = Field(default=1, ge=0, le=100000)
    setup_minutes: float = Field(default=0, ge=0, le=1440)
    cycle_minutes: float = Field(default=0, ge=0, le=1440)


# 兼容旧命名（AI 识图建议沿用同一结构）
AiProcessPlanItem = ProcessPlanItem


# ---- 零件 ----
class PartCreate(BaseModel):
    part_no: str
    name: str
    category: str  # LATHE/SHEET_METAL/CNC
    material_id: Optional[UUID] = None
    drawing_no: Optional[str] = None
    revision: Optional[str] = None
    length_mm: Optional[float] = None
    width_mm: Optional[float] = None
    height_mm: Optional[float] = None
    weight_kg: Optional[float] = None
    description: Optional[str] = None
    tolerance_grade: Optional[str] = None  # none（无，图纸未标注）/ m（中等级）/ precision（精密级）；null 回退 none
    surface_treatment: str = "NONE"
    surface_color: Optional[str] = None
    surface_gloss: Optional[str] = None
    appearance: Optional[str] = None  # STANDARD / NO_BURR / NO_SCRATCH；null 回退 STANDARD
    thread: bool = False
    laser_mark: bool = False
    quantity: int = 1
    process_plan: Optional[list[ProcessPlanItem]] = None
    # 毛坯形态与多维度规格（方件=长×宽×高 / 圆件=高、直径 / 圆管=高、外径、内径 / 按长度=直径+计费长度）
    blank_shape: Optional[str] = None
    blank_dims: Optional[dict[str, float]] = None
    blank_spec_mm: Optional[float] = None
    blank_length_mm: Optional[float] = None


class PartUpdate(BaseModel):
    """零件信息编辑（全部字段可选，仅更新传入的字段）。"""
    part_no: Optional[str] = Field(default=None, min_length=1, max_length=100)
    name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    category: Optional[str] = None
    material_id: Optional[UUID] = None
    drawing_no: Optional[str] = None
    revision: Optional[str] = None
    length_mm: Optional[float] = Field(default=None, ge=0)
    width_mm: Optional[float] = Field(default=None, ge=0)
    height_mm: Optional[float] = Field(default=None, ge=0)
    weight_kg: Optional[float] = Field(default=None, ge=0)
    description: Optional[str] = None
    tolerance_grade: Optional[str] = None
    surface_treatment: Optional[str] = None
    surface_color: Optional[str] = None
    surface_gloss: Optional[str] = None
    appearance: Optional[str] = None
    thread: Optional[bool] = None
    laser_mark: Optional[bool] = None
    quantity: Optional[int] = Field(default=None, ge=1, le=1000000)
    process_plan: Optional[list[ProcessPlanItem]] = None
    blank_shape: Optional[str] = None
    blank_dims: Optional[dict[str, float]] = None
    blank_spec_mm: Optional[float] = None
    blank_length_mm: Optional[float] = None


class PartOut(PartCreate):
    id: UUID
    created_at: datetime

    model_config = {"from_attributes": True}


# ---- 图纸 ----
class DrawingOut(BaseModel):
    id: UUID
    part_id: UUID
    file_name: str
    file_ext: str
    file_size_bytes: int
    sha256: str
    source_type: str
    parse_status: str
    parser_name: Optional[str] = None
    parser_version: Optional[str] = None
    uploaded_at: datetime

    model_config = {"from_attributes": True}


class ParsedFeatureOut(BaseModel):
    id: Optional[UUID] = None
    feature_type: str
    feature_name: Optional[str] = None
    value_num: Optional[float] = None
    unit: Optional[str] = None
    geometry_ref: Optional[str] = None
    confidence: Optional[float] = None
    evidence: Optional[dict[str, Any]] = None
    is_confirmed: bool = False

    model_config = {"from_attributes": True}


class ParsedAnnotationOut(BaseModel):
    id: Optional[UUID] = None
    annotation_type: str
    raw_text: str
    normalized_value: Optional[float] = None
    normalized_text: Optional[str] = None
    unit: Optional[str] = None
    source_bbox: Optional[dict[str, Any]] = None
    source_ref: Optional[str] = None
    confidence: Optional[float] = None
    review_status: str = "PENDING"

    model_config = {"from_attributes": True}


class ParseResultOut(BaseModel):
    drawing_id: UUID
    parse_status: str
    parser_name: Optional[str] = None
    parser_version: Optional[str] = None
    units: Optional[str] = None
    summary: dict[str, Any] = {}
    features: list[ParsedFeatureOut] = []
    annotations: list[ParsedAnnotationOut] = []
    suggested: dict[str, Any] = {}
    error: Optional[str] = None


class PreviewParseOut(BaseModel):
    """新建零件前上传图纸（STEP / PDF / DWG / DXF）的预览解析结果（不落库）。"""
    ok: bool
    file_name: str
    error: Optional[str] = None
    source_type: str = "STEP"
    parser_name: Optional[str] = None
    parser_version: Optional[str] = None
    units: Optional[str] = None
    summary: dict[str, Any] = {}
    features: list[ParsedFeatureOut] = []
    annotations: list[ParsedAnnotationOut] = []
    suggested: dict[str, Any] = {}


class MaterialBase(BaseModel):
    code: str
    name: str
    material_group: Optional[str] = None
    density_kg_m3: Optional[float] = None
    price_per_kg: Optional[float] = None
    scrap_rate: Optional[float] = None
    unit: str = "kg"
    is_active: bool = True
    notes: Optional[str] = None


class MaterialCreate(MaterialBase):
    pass


class MaterialUpdate(BaseModel):
    code: Optional[str] = None
    name: Optional[str] = None
    material_group: Optional[str] = None
    density_kg_m3: Optional[float] = None
    price_per_kg: Optional[float] = None
    scrap_rate: Optional[float] = None
    unit: Optional[str] = None
    is_active: Optional[bool] = None
    notes: Optional[str] = None


class MaterialSpecTierCreate(BaseModel):
    # SQUARE 方件（长×宽×高）/ ROD 圆件（高、直径）/ TUBE 圆管（高、外径、内径）/ LENGTH 按长度（直径）
    # spec_dims: {"length": [100, 200], "width": [20, 50], "height": [10, 30]}（0~100000 表示不限）
    shape: str
    spec_dims: Optional[dict[str, list[float]]] = None
    # 兼容旧字段：不传 spec_dims 时按旧单维度范围转换为多维度
    spec_min: Optional[float] = Field(default=None, ge=0, le=100000)
    spec_max: Optional[float] = Field(default=None, ge=0, le=100000)
    price: float = Field(gt=0, le=1000000)
    is_active: bool = True
    sort_order: int = 0
    note: Optional[str] = None


class MaterialSpecTierUpdate(BaseModel):
    shape: Optional[str] = None
    spec_dims: Optional[dict[str, list[float]]] = None
    spec_min: Optional[float] = Field(default=None, ge=0, le=100000)
    spec_max: Optional[float] = Field(default=None, ge=0, le=100000)
    price: Optional[float] = Field(default=None, gt=0, le=1000000)
    is_active: Optional[bool] = None
    sort_order: Optional[int] = None
    note: Optional[str] = None


class MaterialSpecTierOut(BaseModel):
    id: UUID
    material_id: UUID
    shape: str
    spec_dims: Optional[dict[str, list[float]]] = None
    spec_min: float
    spec_max: float
    price: float
    is_active: bool
    sort_order: int
    note: Optional[str] = None
    billing: str = "WEIGHT"

    model_config = {"from_attributes": True}


class MaterialOut(MaterialBase):
    id: UUID
    price_updated_at: Optional[datetime] = None
    spec_tiers: list[MaterialSpecTierOut] = []

    model_config = {"from_attributes": True}


# ---- 计价配置（管理费率 / 工艺路线 / 公差 / 外观 / 表面处理） ----
class PricingParamsUpdate(BaseModel):
    overhead_rate: Optional[float] = Field(default=None, ge=0, le=1)
    profit_rate: Optional[float] = Field(default=None, ge=0, le=1)
    tax_rate: Optional[float] = Field(default=None, ge=0, le=1)
    overhead_enabled: Optional[bool] = None
    profit_enabled: Optional[bool] = None
    tax_enabled: Optional[bool] = None
    laser_mark_price: Optional[float] = Field(default=None, ge=0, le=100000)
    laser_mark_enabled: Optional[bool] = None
    thread_factor: Optional[float] = Field(default=None, ge=0, le=100)


class FactorSwitchUpdate(BaseModel):
    is_enabled: bool


class ProcessRouteCreate(BaseModel):
    category: str
    process_name: str
    hourly_rate: float = Field(gt=0, le=100000)
    setup_minutes: float = Field(default=0, ge=0, le=100000)
    cycle_minutes: float = Field(default=0, ge=0, le=100000)
    sort_order: int = 0
    is_active: bool = True
    notes: Optional[str] = None


class ProcessRouteUpdate(BaseModel):
    category: Optional[str] = None
    process_name: Optional[str] = None
    hourly_rate: Optional[float] = Field(default=None, gt=0, le=100000)
    setup_minutes: Optional[float] = Field(default=None, ge=0, le=100000)
    cycle_minutes: Optional[float] = Field(default=None, ge=0, le=100000)
    sort_order: Optional[int] = None
    is_active: Optional[bool] = None
    notes: Optional[str] = None


class ProcessRouteOut(BaseModel):
    id: UUID
    category: str
    process_name: str
    hourly_rate: float
    setup_minutes: float
    cycle_minutes: float
    sort_order: int
    is_active: bool
    notes: Optional[str] = None

    model_config = {"from_attributes": True}


class ToleranceGradeCreate(BaseModel):
    code: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=160)
    factor: float = Field(gt=0, le=100)
    tolerance_range: Optional[str] = None
    roughness: Optional[str] = None
    equipment: Optional[str] = None
    sort_order: int = 0
    is_active: bool = True


class ToleranceGradeUpdate(BaseModel):
    name: Optional[str] = None
    factor: Optional[float] = Field(default=None, gt=0, le=100)
    tolerance_range: Optional[str] = None
    roughness: Optional[str] = None
    equipment: Optional[str] = None
    sort_order: Optional[int] = None
    is_active: Optional[bool] = None


class ToleranceGradeOut(BaseModel):
    code: str
    name: str
    factor: float
    tolerance_range: Optional[str] = None
    roughness: Optional[str] = None
    equipment: Optional[str] = None
    sort_order: int
    is_active: bool

    model_config = {"from_attributes": True}


class AppearanceCreate(BaseModel):
    code: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=160)
    factor: float = Field(gt=0, le=100)
    sort_order: int = 0
    is_active: bool = True


class AppearanceUpdate(BaseModel):
    name: Optional[str] = None
    factor: Optional[float] = Field(default=None, gt=0, le=100)
    sort_order: Optional[int] = None
    is_active: Optional[bool] = None


class AppearanceOut(BaseModel):
    code: str
    name: str
    factor: float
    sort_order: int
    is_active: bool

    model_config = {"from_attributes": True}


class SurfaceTreatmentCreate(BaseModel):
    code: str = Field(min_length=1, max_length=60)
    name: str = Field(min_length=1, max_length=160)
    per_kg: float = Field(ge=0, le=100000)
    min_fee: float = Field(ge=0, le=100000)
    colors: list[str] = []
    glosses: list[str] = []
    color_extra: dict[str, float] = {}
    gloss_extra: dict[str, float] = {}
    default_color: Optional[str] = None
    default_gloss: Optional[str] = None
    note: Optional[str] = None
    sort_order: int = 0
    is_active: bool = True


class SurfaceTreatmentUpdate(BaseModel):
    name: Optional[str] = None
    per_kg: Optional[float] = Field(default=None, ge=0, le=100000)
    min_fee: Optional[float] = Field(default=None, ge=0, le=100000)
    colors: Optional[list[str]] = None
    glosses: Optional[list[str]] = None
    color_extra: Optional[dict[str, float]] = None
    gloss_extra: Optional[dict[str, float]] = None
    default_color: Optional[str] = None
    default_gloss: Optional[str] = None
    note: Optional[str] = None
    sort_order: Optional[int] = None
    is_active: Optional[bool] = None


class SurfaceTreatmentOut(BaseModel):
    code: str
    name: str
    per_kg: float
    min_fee: float
    colors: list[str] = []
    glosses: list[str] = []
    color_extra: dict[str, float] = {}
    gloss_extra: dict[str, float] = {}
    default_color: Optional[str] = None
    default_gloss: Optional[str] = None
    note: Optional[str] = None
    sort_order: int = 0
    is_active: bool = True

    model_config = {"from_attributes": True}


# ---- 供应商档案 ----
class SupplierCreate(BaseModel):
    supplier_code: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=200)
    region: Optional[str] = Field(default=None, max_length=100)
    capabilities: list[str] = []
    notes: Optional[str] = None
    is_active: bool = True


class SupplierUpdate(BaseModel):
    supplier_code: Optional[str] = Field(default=None, min_length=1, max_length=80)
    name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    region: Optional[str] = Field(default=None, max_length=100)
    capabilities: Optional[list[str]] = None
    notes: Optional[str] = None
    is_active: Optional[bool] = None


# ---- 报价 ----
class RouteInput(BaseModel):
    process_name: str
    hourly_rate: float
    hours: float = 1
    setup_minutes: float = 0
    cycle_minutes: float = 0
    pieces: Optional[float] = None


class QuoteCalculateRequest(BaseModel):
    part_id: UUID
    drawing_id: UUID
    quantity: float = Field(gt=0)
    tax_basis: str = "TAX_INCLUDED"  # TAX_INCLUDED / TAX_EXCLUDED
    tax_rate: float = 0.13
    material: Optional[dict[str, Any]] = None
    routes: list[RouteInput] = []
    surface_treatment: Optional[dict[str, Any]] = None
    heat_treatment: Optional[dict[str, Any]] = None
    outsource: Optional[dict[str, Any]] = None
    inspection: Optional[dict[str, Any]] = None
    overhead_rate: float = 0.15
    profit_rate: float = 0.10
    cost_rule_version: str = "V1"


class QuoteOut(BaseModel):
    id: UUID
    quote_no: str
    part_id: UUID
    drawing_id: UUID
    quantity: float
    tax_basis: str
    material_cost: float
    processing_cost: float
    surface_treatment_cost: float
    laser_mark_cost: float = 0
    heat_treatment_cost: float
    outsource_cost: float
    inspection_cost: float
    overhead_cost: float
    profit_amount: float
    tax_amount: float
    baseline_unit_price: float
    suggested_unit_price: Optional[float] = None
    range_low: Optional[float] = None
    range_high: Optional[float] = None
    confidence: Optional[float] = None
    status: str
    cost_rule_version: str
    created_at: datetime

    model_config = {"from_attributes": True}


# ---- 采购员参数化询价（新建零件页：选择加工参数 → 系统预估） ----
class SpecInput(BaseModel):
    material_id: Optional[UUID] = None
    material_code: Optional[str] = None
    quantity: int = Field(default=1, gt=0, le=1000000)
    weight_kg: Optional[float] = None
    volume_mm3: Optional[float] = None
    surface_area_mm2: Optional[float] = None
    category: str = "CNC"  # CNC / LATHE / SHEET_METAL
    tolerance_grade: Optional[str] = None  # none（无，图纸未标注）/ m（中等级）/ precision（精密级）；null 回退 none
    surface_treatment: str = "NONE"
    surface_color: Optional[str] = None
    surface_gloss: Optional[str] = None
    appearance: Optional[str] = None  # STANDARD / NO_BURR / NO_SCRATCH；null 回退 STANDARD
    thread: bool = False
    laser_mark: bool = False
    tax_basis: str = "TAX_INCLUDED"
    remarks: Optional[str] = None
    process_plan: Optional[list[ProcessPlanItem]] = None
    ai_process_plan: Optional[list[AiProcessPlanItem]] = None
    blank_shape: Optional[str] = None
    blank_dims: Optional[dict[str, float]] = None
    blank_spec_mm: Optional[float] = None
    blank_length_mm: Optional[float] = None


class EstimateOut(BaseModel):
    unit_price: float
    total_price: float
    unit_price_low: Optional[float] = None
    unit_price_high: Optional[float] = None
    quantity: int
    weight_kg: Optional[float] = None
    material_code: Optional[str] = None
    material_name: Optional[str] = None
    density_kg_m3: Optional[float] = None
    breakdown: list[dict[str, Any]] = []
    notes: list[str] = []
    formula: Optional[str] = None
    formula_original: Optional[str] = None
    formula_detail: list[str] = []
    disabled_factors: list[str] = []
    cost_input: dict[str, Any] = {}


class InstantQuoteRequest(BaseModel):
    part_id: UUID
    drawing_id: UUID
    spec: SpecInput


# ---- AI 预留 ----
class AiRequest(BaseModel):
    task_type: str
    drawing_id: Optional[UUID] = None
    quote_id: Optional[UUID] = None
    payload: dict[str, Any] = {}


class AiPriceRangeRequest(BaseModel):
    parsed: dict[str, Any] = Field(default_factory=dict, description="3D/2D 图纸解析参数 JSON")
    spec: dict[str, Any] = Field(default_factory=dict, description="当前零件/加工参数")
    estimate: Optional[dict[str, Any]] = None


class AiPromptUpdate(BaseModel):
    system_prompt: str = Field(min_length=1, max_length=30000)
    is_enabled: bool = True


class AiResponse(BaseModel):
    task_type: str
    output: dict[str, Any]
    provider: str
    model_name: str
    confidence: Optional[float] = None
    auto_apply: bool = False
