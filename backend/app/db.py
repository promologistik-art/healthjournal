import asyncpg
from app.config import get_settings

class Database:
    pool: asyncpg.Pool | None = None

    async def connect(self) -> None:
        self.pool = await asyncpg.create_pool(
            dsn=get_settings().database_url, min_size=1, max_size=10, command_timeout=30
        )

    async def close(self) -> None:
        if self.pool is not None:
            await self.pool.close()
            self.pool = None

database = Database()

async def get_connection():
    if database.pool is None:
        raise RuntimeError("Database pool is not initialized")
    async with database.pool.acquire() as connection:
        yield connection
