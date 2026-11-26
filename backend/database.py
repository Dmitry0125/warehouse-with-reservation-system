# пул при подключении к PostgreSQL (asyncpg)

import asyncpg
from backend.config import settings

class Database:
    pool: asyncpg.Pool | None = None

db = Database()

async def connect_db():
    db.pool = await asyncpg.create_pool(
        dsn=settings.database_url,
        min_size=2,
        max_size=10
    )

async def disconnect_db():
    if db.pool:
        await db.pool.close()

# Зависимость (Dependency) для получения соединения в эндпоинтах
async def get_connection():
    async with db.pool.acquire() as connection:
        yield connection
