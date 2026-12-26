"""供应商与采购单改用可读业务键：supplier_code、source_order_no + part_no。

- purchase_orders.supplier_id(uuid) → supplier_code(varchar，FK suppliers.supplier_code)
- supplier_quotes.supplier_id(uuid) → supplier_code(varchar，FK suppliers.supplier_code)
- historical_prices.supplier_id(uuid) → supplier_code(varchar，FK suppliers.supplier_code)
- historical_prices.source_order_id(uuid) → source_order_no(order_no) + part_no（可读组合键）
- purchase_orders 增加 (order_no, part_no) 唯一约束（历史每行一条料号，唯一可读业务键）
"""
from alembic import op
import sqlalchemy as sa


revision = "20261226_01"
down_revision = "20261223_02"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        raise RuntimeError("该迁移依赖 PostgreSQL（uuid 列转换与 UPDATE ... FROM）")

    # 1. 新增可读业务键列
    op.add_column("purchase_orders", sa.Column("supplier_code", sa.String(80), nullable=True))
    op.add_column("supplier_quotes", sa.Column("supplier_code", sa.String(80), nullable=True))
    op.add_column("historical_prices", sa.Column("supplier_code", sa.String(80), nullable=True))
    op.add_column("historical_prices", sa.Column("source_order_no", sa.String(100), nullable=True))
    op.add_column("historical_prices", sa.Column("part_no", sa.String(100), nullable=True))

    # 2. 回填：uuid 外键 → 业务编码
    op.execute(
        "UPDATE purchase_orders po SET supplier_code = s.supplier_code "
        "FROM suppliers s WHERE po.supplier_id = s.id"
    )
    op.execute(
        "UPDATE supplier_quotes sq SET supplier_code = s.supplier_code "
        "FROM suppliers s WHERE sq.supplier_id = s.id"
    )
    op.execute(
        "UPDATE historical_prices hp SET supplier_code = s.supplier_code "
        "FROM suppliers s WHERE hp.supplier_id = s.id"
    )
    op.execute(
        "UPDATE historical_prices hp SET source_order_no = po.order_no, part_no = po.part_no "
        "FROM purchase_orders po WHERE hp.source_order_id = po.id"
    )

    # 3. 采购单 (order_no, part_no) 唯一（一条采购记录 = 单号 + 料号）
    op.create_unique_constraint(
        "uq_purchase_orders_order_part", "purchase_orders", ["order_no", "part_no"]
    )

    # 4. 约束：supplier_code 外键（供应商改编码时级联） + 非空
    op.alter_column("purchase_orders", "supplier_code", nullable=False)
    op.alter_column("supplier_quotes", "supplier_code", nullable=False)
    op.create_foreign_key(
        "purchase_orders_supplier_code_fkey",
        "purchase_orders",
        "suppliers",
        ["supplier_code"],
        ["supplier_code"],
        onupdate="CASCADE",
    )
    op.create_foreign_key(
        "supplier_quotes_supplier_code_fkey",
        "supplier_quotes",
        "suppliers",
        ["supplier_code"],
        ["supplier_code"],
        onupdate="CASCADE",
    )
    op.create_foreign_key(
        "historical_prices_supplier_code_fkey",
        "historical_prices",
        "suppliers",
        ["supplier_code"],
        ["supplier_code"],
        onupdate="CASCADE",
    )

    # 5. 历史价索引（按 单号+料号 定位来源采购记录）
    op.create_index("ix_historical_prices_source_order_no", "historical_prices", ["source_order_no"])
    op.create_index("ix_historical_prices_part_no", "historical_prices", ["part_no"])

    # 6. 删除旧的 uuid 外键与列
    op.drop_constraint("purchase_orders_supplier_id_fkey", "purchase_orders", type_="foreignkey")
    op.drop_column("purchase_orders", "supplier_id")
    op.drop_constraint("supplier_quotes_supplier_id_fkey", "supplier_quotes", type_="foreignkey")
    op.drop_column("supplier_quotes", "supplier_id")
    op.drop_constraint("historical_prices_supplier_id_fkey", "historical_prices", type_="foreignkey")
    op.drop_column("historical_prices", "supplier_id")
    op.drop_constraint("historical_prices_source_order_id_fkey", "historical_prices", type_="foreignkey")
    op.drop_column("historical_prices", "source_order_id")


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    # 反向：恢复 uuid 列并回填
    op.add_column("purchase_orders", sa.Column("supplier_id", sa.Uuid(as_uuid=True), nullable=True))
    op.add_column("supplier_quotes", sa.Column("supplier_id", sa.Uuid(as_uuid=True), nullable=True))
    op.add_column("historical_prices", sa.Column("supplier_id", sa.Uuid(as_uuid=True), nullable=True))
    op.add_column("historical_prices", sa.Column("source_order_id", sa.Uuid(as_uuid=True), nullable=True))

    op.execute(
        "UPDATE purchase_orders po SET supplier_id = s.id "
        "FROM suppliers s WHERE po.supplier_code = s.supplier_code"
    )
    op.execute(
        "UPDATE supplier_quotes sq SET supplier_id = s.id "
        "FROM suppliers s WHERE sq.supplier_code = s.supplier_code"
    )
    op.execute(
        "UPDATE historical_prices hp SET supplier_id = s.id "
        "FROM suppliers s WHERE hp.supplier_code = s.supplier_code"
    )
    op.execute(
        "UPDATE historical_prices hp SET source_order_id = po.id "
        "FROM purchase_orders po "
        "WHERE hp.source_order_no = po.order_no AND hp.part_no = po.part_no"
    )

    op.alter_column("purchase_orders", "supplier_id", nullable=False)
    op.alter_column("supplier_quotes", "supplier_id", nullable=False)
    op.create_foreign_key(
        "purchase_orders_supplier_id_fkey", "purchase_orders", "suppliers", ["supplier_id"], ["id"]
    )
    op.create_foreign_key(
        "supplier_quotes_supplier_id_fkey", "supplier_quotes", "suppliers", ["supplier_id"], ["id"]
    )
    op.create_foreign_key(
        "historical_prices_supplier_id_fkey", "historical_prices", "suppliers", ["supplier_id"], ["id"]
    )
    op.create_foreign_key(
        "historical_prices_source_order_id_fkey",
        "historical_prices",
        "purchase_orders",
        ["source_order_id"],
        ["id"],
    )

    op.drop_index("ix_historical_prices_part_no", table_name="historical_prices")
    op.drop_index("ix_historical_prices_source_order_no", table_name="historical_prices")
    op.drop_constraint("historical_prices_supplier_code_fkey", "historical_prices", type_="foreignkey")
    op.drop_constraint("supplier_quotes_supplier_code_fkey", "supplier_quotes", type_="foreignkey")
    op.drop_constraint("purchase_orders_supplier_code_fkey", "purchase_orders", type_="foreignkey")
    op.drop_constraint("uq_purchase_orders_order_part", "purchase_orders", type_="unique")

    op.drop_column("historical_prices", "part_no")
    op.drop_column("historical_prices", "source_order_no")
    op.drop_column("historical_prices", "supplier_code")
    op.drop_column("supplier_quotes", "supplier_code")
    op.drop_column("purchase_orders", "supplier_code")
