"""Expand historical_prices.embedding from vector(8) to vector(11) and add factor columns."""
from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import VECTOR


revision = "20261223_02"
down_revision = "20261223_01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        raise RuntimeError("Historical price vectors require PostgreSQL with pgvector")

    # 1. 新增相似检索因素列（purchase_orders，可空；历史件可后续补录）
    inspector = sa.inspect(bind)
    po_cols = {c["name"] for c in inspector.get_columns("purchase_orders")}
    if "blank_shape" not in po_cols:
        op.add_column("purchase_orders", sa.Column("blank_shape", sa.String(20), nullable=True))
    if "tolerance_grade" not in po_cols:
        op.add_column("purchase_orders", sa.Column("tolerance_grade", sa.String(30), nullable=True))
    if "appearance" not in po_cols:
        op.add_column("purchase_orders", sa.Column("appearance", sa.String(30), nullable=True))
    if "thread" not in po_cols:
        op.add_column("purchase_orders", sa.Column("thread", sa.Boolean(), nullable=True))
    if "laser_mark" not in po_cols:
        op.add_column("purchase_orders", sa.Column("laser_mark", sa.Boolean(), nullable=True))
    if "process_names" not in po_cols:
        op.add_column("purchase_orders", sa.Column("process_names", sa.JSON(), nullable=True))

    # 2. 重建向量列维度 8 → 11（先清空，避免维度不匹配的存量向量）
    hp_cols = {c["name"] for c in inspector.get_columns("historical_prices")}
    if "embedding" not in hp_cols:
        op.add_column("historical_prices", sa.Column("embedding", VECTOR(11), nullable=True))
    else:
        op.execute("DROP INDEX IF EXISTS ix_historical_prices_embedding_hnsw")
        op.execute("UPDATE historical_prices SET embedding = NULL")
        op.execute("ALTER TABLE historical_prices ALTER COLUMN embedding TYPE vector(11) USING NULL")

    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_historical_prices_embedding_hnsw "
        "ON historical_prices USING hnsw (embedding vector_l2_ops) "
        "WHERE embedding IS NOT NULL"
    )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    op.execute("DROP INDEX IF EXISTS ix_historical_prices_embedding_hnsw")
    op.execute("UPDATE historical_prices SET embedding = NULL")
    op.execute("ALTER TABLE historical_prices ALTER COLUMN embedding TYPE vector(8) USING NULL")
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_historical_prices_embedding_hnsw "
        "ON historical_prices USING hnsw (embedding vector_l2_ops) "
        "WHERE embedding IS NOT NULL"
    )
