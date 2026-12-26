"""删除 historical_prices 上从未使用的 part_id / source_quote_id（全 NULL 的关联列）。

- part_id：历史样本与零件档案的关联，107 条全为 NULL（采购单未关联 parts 档案，属旧设计占位）；
- source_quote_id：历史样本与报价单的关联，107 条全为 NULL（supplier_quotes 表为空）。
业务键已由 supplier_code + (source_order_no, part_no) 承担，这两列保留只会误导。
"""
from alembic import op
import sqlalchemy as sa


revision = "20261226_02"
down_revision = "20261226_01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        raise RuntimeError("该迁移依赖 PostgreSQL")

    op.drop_constraint("historical_prices_part_id_fkey", "historical_prices", type_="foreignkey")
    op.drop_constraint("historical_prices_source_quote_id_fkey", "historical_prices", type_="foreignkey")
    op.drop_column("historical_prices", "part_id")
    op.drop_column("historical_prices", "source_quote_id")


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    op.add_column("historical_prices", sa.Column("part_id", sa.Uuid(as_uuid=True), nullable=True))
    op.add_column("historical_prices", sa.Column("source_quote_id", sa.Uuid(as_uuid=True), nullable=True))
    op.create_foreign_key(
        "historical_prices_part_id_fkey",
        "historical_prices",
        "parts",
        ["part_id"],
        ["id"],
    )
    op.create_foreign_key(
        "historical_prices_source_quote_id_fkey",
        "historical_prices",
        "supplier_quotes",
        ["source_quote_id"],
        ["id"],
    )
