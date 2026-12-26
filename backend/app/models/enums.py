"""通用枚举。"""
import enum


class PartCategory(str, enum.Enum):
    LATHE = "LATHE"
    SHEET_METAL = "SHEET_METAL"
    CNC = "CNC"


class SourceType(str, enum.Enum):
    DWG = "DWG"
    STEP = "STEP"
    PDF = "PDF"


class ParseStatus(str, enum.Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    REVIEW = "REVIEW"


class QuoteStatus(str, enum.Enum):
    DRAFT = "DRAFT"              # 待补充
    PENDING_PROCESS = "PENDING_PROCESS"    # 待工艺审核
    PENDING_COST = "PENDING_COST"          # 待成本审核
    CONFIRMED = "CONFIRMED"      # 已确认
    PUBLISHED = "PUBLISHED"      # 已发布
    VOID = "VOID"                # 已作废


class TaxBasis(str, enum.Enum):
    TAX_INCLUDED = "TAX_INCLUDED"
    TAX_EXCLUDED = "TAX_EXCLUDED"


class RoleCode(str, enum.Enum):
    ADMIN = "ADMIN"                       # 系统管理员
    BUYER = "BUYER"                       # 采购员
    PROCESS_REVIEWER = "PROCESS_REVIEWER"  # 工艺审核员
    COST_ADMIN = "COST_ADMIN"             # 成本管理员
    AUDITOR = "AUDITOR"                   # 审计/只读
