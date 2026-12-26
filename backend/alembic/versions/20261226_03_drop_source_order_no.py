"""historical_prices 删除 source_order_no，part_no 作为唯一业务标识。

- 删除 historical_prices.source_order_no 列（采购单号不再维护）
- historical_prices.part_no 改为非空 + 唯一（料号全局唯一，作为业务唯一键）
- UUID 主键 id 保持不变（编辑/删除仍用 id 定位）
"""
from alembic import op
import sqlalchemy as sa


revision = "20261226_03"
down_revision = "20261226_02"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        raise RuntimeError("该迁移依赖 PostgreSQL")

    # 1. 删除 source_order_no 索引与列
    op.drop_index("ix_historical_prices_source_order_no", table_name="historical_prices")
    op.drop_column("historical_prices", "source_order_no")

    # 2. part_no 非空 + 唯一（料号全局唯一）
    op.alter_column("historical_prices", "part_no", nullable=False)
    op.create_unique_constraint(
        "uq_historical_prices_part_no", "historical_prices", ["part_no"]
    )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    op.drop_constraint("uq_historical_prices_part_no", "historical_prices", type_="unique")
    op.alter_column("historical_prices", "part_no", nullable=True)

    op.add_column(
        "historical_prices", sa.Column("source_order_no", sa.String(100), nullable=True)
    )
    op.create_index(
        "ix_historical_prices_source_order_no", "historical_prices", ["source_order_no"]
    )
