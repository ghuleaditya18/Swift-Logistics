import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api.ai import router as ai_router
from app.api.audit_logs import router as audit_logs_router
from app.api.auth import router as auth_router
from app.api.campaigns import router as campaigns_router
from app.api.complaints import router as complaints_router
from app.api.customer_imports import router as customer_imports_router
from app.api.customers import router as customers_router
from app.api.follow_ups import router as follow_ups_router
from app.api.leads import router as leads_router
from app.api.notifications import router as notifications_router
from app.api.reports import router as reports_router
from app.api.settings import router as settings_router
from app.api.users import router as users_router
from app.config import settings
from app.database import AsyncSessionLocal, engine
from app.services.complaint_service import check_and_escalate_sla

SLA_CHECK_INTERVAL_SECONDS = 300  # 5 minutes


async def _sla_monitor_loop(stop_event: asyncio.Event) -> None:
    while not stop_event.is_set():
        try:
            async with AsyncSessionLocal() as db:
                await check_and_escalate_sla(db)
        except Exception:
            # Keep scheduler alive across transient DB hiccups
            pass
        try:
            await asyncio.wait_for(
                stop_event.wait(), timeout=SLA_CHECK_INTERVAL_SECONDS
            )
        except TimeoutError:
            continue


@asynccontextmanager
async def lifespan(_: FastAPI):
    stop_event = asyncio.Event()
    task = asyncio.create_task(_sla_monitor_loop(stop_event))
    try:
        yield
    finally:
        stop_event.set()
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


app = FastAPI(title="Swift Logistics API", lifespan=lifespan)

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
app.include_router(notifications_router)
app.include_router(complaints_router)
app.include_router(campaigns_router)
app.include_router(reports_router)
app.include_router(ai_router)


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
