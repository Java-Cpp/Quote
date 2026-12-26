"""Add pgvector storage and indexes for historical purchase prices."""
from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import VECTOR


revision = "20261223_01"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        raise RuntimeError("Historical price vectors require PostgreSQL with pgvector")

    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    inspector = sa.inspect(bind)
    if "historical_prices" not in inspector.get_table_names():
        raise RuntimeError("Run python -m app.seed before the pgvector migration")

    columns = {col["name"] for col in inspector.get_columns("historical_prices")}
    if "embedding" not in columns:
        op.add_column("historical_prices", sa.Column("embedding", VECTOR(8), nullable=True))

    indexes = {idx["name"] for idx in inspector.get_indexes("historical_prices")}
    if "uq_historical_prices_source_order_id" not in indexes:
        op.create_index(
            "uq_historical_prices_source_order_id",
            "historical_prices",
            ["source_order_id"],
            unique=True,
            postgresql_where=sa.text("source_order_id IS NOT NULL"),
        )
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
    op.drop_index("uq_historical_prices_source_order_id", table_name="historical_prices")
    inspector = sa.inspect(bind)
    if "embedding" in {col["name"] for col in inspector.get_columns("historical_prices")}:
        op.drop_column("historical_prices", "embedding")
