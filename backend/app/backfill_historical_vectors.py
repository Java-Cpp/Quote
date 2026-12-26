"""Idempotently build pgvector rows from purchase_orders."""
from app.db.session import SessionLocal
from app.services.historical_vector_store import sync_historical_price_vectors


def main() -> None:
    db = SessionLocal()
    try:
        updated = sync_historical_price_vectors(db)
        db.commit()
        print(f"历史采购向量回填完成：新增或更新 {updated} 条")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
