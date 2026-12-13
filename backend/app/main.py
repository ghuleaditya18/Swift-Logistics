from fastapi import FastAPI, HTTPException
from sqlalchemy import text

from app.database import engine

app = FastAPI(title="Swift Logistics API")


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
