"""汇总所有模型，供 Alembic 与 create_all 使用。"""
from app.db.session import Base
from app.models.user import User, Role, UserRole
from app.models.part import Part, Drawing
from app.models.drawing import DrawingPage, DrawingFeature, DrawingAnnotation
from app.models.cost_base import Material, MaterialSpecTier, Process, MachineRate, CostRule
from app.models.pricing_config import (
    PricingParam,
    ProcessRoutePreset,
    ToleranceGradeConfig,
    AppearanceConfig,
    SurfaceTreatmentConfig,
    PricingFactorSwitch,
)
from app.models.supplier import Supplier, SupplierQuote, PurchaseOrder, HistoricalPrice
from app.models.ai_config import AiPromptConfig
from app.models.quote import (
    QuoteRecord,
    ProcessRoute,
    ProcessCost,
    AiAnalysis,
    AuditLog,
)

__all__ = [
    "Base",
    "User",
    "Role",
    "UserRole",
    "Part",
    "Drawing",
    "DrawingPage",
    "DrawingFeature",
    "DrawingAnnotation",
    "Material",
    "MaterialSpecTier",
    "Process",
    "MachineRate",
    "CostRule",
    "PricingParam",
    "ProcessRoutePreset",
    "ToleranceGradeConfig",
    "AppearanceConfig",
    "SurfaceTreatmentConfig",
    "PricingFactorSwitch",
    "Supplier",
    "SupplierQuote",
    "PurchaseOrder",
    "HistoricalPrice",
    "QuoteRecord",
    "ProcessRoute",
    "ProcessCost",
    "AiAnalysis",
    "AiPromptConfig",
    "AuditLog",
]
