# пул при подключении к PostgreSQL (asyncpg)

import asyncpg

from backend.config import settings


class Database:
    pool: asyncpg.Pool | None = None


db = Database()


async def connect_db() -> None:
    db.pool = await asyncpg.create_pool(
        user=settings.DB_USER,
        password=settings.DB_PASS,
        host=settings.DB_HOST,
        port=settings.DB_PORT,
        database=settings.DB_NAME,
        min_size=2,
        max_size=10,
    )


async def disconnect_db() -> None:
    if db.pool:
        await db.pool.close()
        db.pool = None


# Зависимость (Dependency) для получения соединения в эндпоинтах
async def get_connection():
    if db.pool is None:
        raise RuntimeError("Пул подключений к БД не инициализирован")

    async with db.pool.acquire() as connection:
        yield connection
