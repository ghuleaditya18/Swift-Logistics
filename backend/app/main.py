from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api.audit_logs import router as audit_logs_router
from app.api.auth import router as auth_router
from app.api.customer_imports import router as customer_imports_router
from app.api.customers import router as customers_router
from app.api.follow_ups import router as follow_ups_router
from app.api.leads import router as leads_router
from app.api.settings import router as settings_router
from app.api.users import router as users_router
from app.config import settings
from app.database import engine

app = FastAPI(title="Swift Logistics API")

cors_origins = [
    origin.strip()
    for origin in settings.CORS_ORIGINS.split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(users_router)
app.include_router(settings_router)
app.include_router(audit_logs_router)
app.include_router(customer_imports_router)
app.include_router(customers_router)
app.include_router(follow_ups_router)
app.include_router(leads_router)

@app.get("/")
async def root():
    return {"message": "Welcome to Swift Logistics"}


@app.get("/api/health")
async def health():
    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))

        return {"status": "ok", "database": "connected"}

    except Exception:
        raise HTTPException(status_code=503, detail="Database connection failed")
