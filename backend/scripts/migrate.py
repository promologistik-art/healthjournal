import asyncio
import hashlib
import sys
from pathlib import Path

import asyncpg

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPOSITORY_ROOT = BACKEND_ROOT.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.config import get_settings

MIGRATIONS = REPOSITORY_ROOT / "database" / "migrations"


async def migrate() -> None:
    connection = await asyncpg.connect(get_settings().database_url)
    try:
        await connection.execute("""
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version TEXT PRIMARY KEY,
                checksum TEXT NOT NULL,
                applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )
        """)
        for path in sorted(MIGRATIONS.glob("*.sql")):
            sql = path.read_text(encoding="utf-8")
            checksum = hashlib.sha256(sql.encode("utf-8")).hexdigest()
            async with connection.transaction():
                existing = await connection.fetchrow(
                    "SELECT checksum FROM schema_migrations WHERE version = $1", path.name
                )
                if existing:
                    if existing["checksum"] != checksum:
                        raise RuntimeError(f"Migration checksum changed: {path.name}")
                    continue
                await connection.execute(sql)
                await connection.execute(
                    "INSERT INTO schema_migrations(version, checksum) VALUES($1, $2)",
                    path.name, checksum,
                )
                print(f"Applied {path.name}")
    finally:
        await connection.close()


if __name__ == "__main__":
    asyncio.run(migrate())
