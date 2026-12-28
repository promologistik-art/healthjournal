from contextlib import asynccontextmanager
from fastapi import FastAPI
from app.db import database
from app.routers import auth, health

@asynccontextmanager
async def lifespan(_: FastAPI):
    await database.connect()
    yield
    await database.close()

app = FastAPI(title="HealthJournal API", version="1.0.0", lifespan=lifespan)
app.include_router(health.router, prefix="/v1")
app.include_router(auth.router, prefix="/v1")
