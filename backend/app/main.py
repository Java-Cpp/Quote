"""主应用入口。"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import ai, auth, drawings, historical_prices, history, materials, parts, pricing, quotes, suppliers

app = FastAPI(title="机加工采购建议价系统", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # 内网部署，后续按需收紧
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router, prefix="/api")
app.include_router(parts.router, prefix="/api")
app.include_router(materials.router, prefix="/api")
app.include_router(pricing.router, prefix="/api")
app.include_router(drawings.router, prefix="/api")
app.include_router(quotes.router, prefix="/api")
app.include_router(ai.router, prefix="/api")
app.include_router(history.router, prefix="/api")
app.include_router(suppliers.router, prefix="/api")
app.include_router(historical_prices.router, prefix="/api")


@app.get("/health")
def health():
    return {"status": "ok"}
