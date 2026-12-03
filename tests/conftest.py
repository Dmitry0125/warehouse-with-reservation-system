import asyncpg
import pytest
from httpx import ASGITransport, AsyncClient

from backend.config import settings
from backend.database import get_connection
from backend.main import app

TEST_DB_NAME = "warehouse_test"


async def _ensure_test_database() -> None:
    """Создает тестовую БД, даже если Docker-volume уже был инициализирован ранее."""
    conn = await asyncpg.connect(
        user=settings.DB_USER,
        password=settings.DB_PASS,
        host=settings.DB_HOST,
        port=settings.DB_PORT,
        database="postgres",
    )
    try:
        exists = await conn.fetchval(
            "SELECT 1 FROM pg_database WHERE datname = $1", TEST_DB_NAME
        )
        if not exists:
            await conn.execute(f'CREATE DATABASE "{TEST_DB_NAME}"')
    finally:
        await conn.close()


async def _new_test_pool() -> asyncpg.Pool:
    await _ensure_test_database()
    return await asyncpg.create_pool(
        user=settings.DB_USER,
        password=settings.DB_PASS,
        host=settings.DB_HOST,
        port=settings.DB_PORT,
        database=TEST_DB_NAME,
        min_size=2,
        max_size=10,
    )


@pytest.fixture
async def db_pool():
    pool = await _new_test_pool()

    async with pool.acquire() as conn:
        await conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
        await conn.execute("DROP EXTENSION IF EXISTS pg_trgm CASCADE;")

        with open("sql/01_init.sql", "r", encoding="utf-8") as f:
            init_sql = f.read()
        await conn.execute(init_sql)

        await conn.execute(
            """
            INSERT INTO users (username, email, phone)
            VALUES ('test_user', 'test@mail.ru', '+79990000000');

            INSERT INTO categories (name) VALUES ('Тестовая категория');

            INSERT INTO products (category_id, sku, name, price)
            VALUES (1, 'TEST-SKU', 'Тестовый товар', 100.00);

            INSERT INTO warehouse_zones (zone_name, description)
            VALUES ('А', 'Зона А');

            INSERT INTO cells (zone_id, cell_code)
            VALUES (1, 'А-1'), (1, 'А-2');

            INSERT INTO stock_balances (product_id, cell_id, quantity)
            VALUES (1, 1, 2), (1, 2, 3);
            """
        )

    yield pool
    await pool.close()


@pytest.fixture
async def client(db_pool):
    async def override_get_connection():
        async with db_pool.acquire() as conn:
            yield conn

    app.dependency_overrides[get_connection] = override_get_connection

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac

    app.dependency_overrides.clear()
