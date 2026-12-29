from contextlib import asynccontextmanager

from fastapi import (
    FastAPI,
    HTTPException,
    Request,
)

from fastapi.exceptions import RequestValidationError

from fastapi.middleware.cors import CORSMiddleware

from fastapi.responses import JSONResponse

from app.api.audit_log import router as audit_log_router

from app.api.auth import router as auth_router

from app.api.drivers import router as drivers_router

from app.api.driver_jobs import router as driver_jobs_router

from app.api.notifications import router as notifications_router

from app.api.orders import router as orders_router

from app.api.settings import router as settings_router

from app.api.tracking import router as tracking_router

from app.api.users import router as users_router

from app.api.ws import router as ws_router

from app.core.database import (
    close_database_connection,
    verify_database_connection,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    await close_database_connection()


app = FastAPI(
    title="Swift Logistics OMS API",
    description="Backend API for the Swift Logistics Order Management System",
    version="1.0.0",
    lifespan=lifespan,
)


app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:8080",
        "http://127.0.0.1:8080",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


app.include_router(
    auth_router,
    prefix="/api/v1",
)

app.include_router(
    users_router,
    prefix="/api/v1",
)

app.include_router(
    drivers_router,
    prefix="/api/v1",
)

app.include_router(
    driver_jobs_router,
    prefix="/api/v1",
)

app.include_router(
    settings_router,
    prefix="/api/v1",
)

app.include_router(
    audit_log_router,
    prefix="/api/v1",
)

app.include_router(
    orders_router,
    prefix="/api/v1",
)

app.include_router(
    notifications_router,
    prefix="/api/v1",
)

app.include_router(
    tracking_router,
    prefix="/api/v1",
)

app.include_router(ws_router)


@app.exception_handler(HTTPException)
async def http_exception_handler(
    request: Request,
    exc: HTTPException,
):

    error_codes = {
        400: "bad_request",
        401: "unauthorized",
        403: "forbidden",
        404: "not_found",
        409: "conflict",
        422: "validation_error",
        429: "too_many_requests",
    }

    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": {
                "code": error_codes.get(
                    exc.status_code,
                    "http_error",
                ),
                "message": str(exc.detail),
                "fields": {},
            }
        },
        headers=exc.headers,
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    request: Request,
    exc: RequestValidationError,
):

    fields = {}

    for error in exc.errors():

        location = ".".join(
            str(item)
            for item in error.get("loc", ())
            if item != "body"
        )

        fields[location] = error["msg"]

    return JSONResponse(
        status_code=422,
        content={
            "error": {
                "code": "validation_error",
                "message": "Request validation failed.",
                "fields": fields,
            }
        },
    )


@app.get("/", tags=["Health"])
async def root():

    return {
        "message": "Welcome to the Swift Logistics",
        "status": "running",
    }


@app.get("/health", tags=["Health"])
async def health_check():

    try:
        await verify_database_connection()

    except Exception as exc:

        raise HTTPException(
            status_code=503,
            detail="Database connection failed",
        ) from exc

    return {
        "status": "healthy",
        "service": "Swift Logistics OMS API",
        "database": "connected",
    }