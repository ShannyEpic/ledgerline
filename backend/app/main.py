import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.routers import companies, documents, kpis

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

settings = get_settings()
app = FastAPI(
    title="Ledgerline API",
    description="Portfolio-company reports in, standardized source-cited KPIs out.",
    version="0.1.0",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(companies.router)
app.include_router(documents.router)
app.include_router(kpis.router)


@app.get("/health", tags=["meta"])
def health():
    return {"status": "ok", "extractor": settings.extractor, "queue": settings.queue_backend}
