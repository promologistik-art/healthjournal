import asyncpg
from fastapi import APIRouter, Depends
from app.db import get_connection

router = APIRouter(tags=["system"])

@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}

@router.get("/health/ready")
async def readiness(connection: asyncpg.Connection = Depends(get_connection)) -> dict[str, str]:
    await connection.fetchval("SELECT 1")
    return {"status": "ready", "database": "connected"}
