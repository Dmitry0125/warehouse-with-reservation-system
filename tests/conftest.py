import asyncio
import asyncpg
import pytest
from httpx import AsyncClient, ASGITransport

from backend.config import settings
from backend.database import get_connection
from backend.main import app

# URL к тестовой базе данных
TEST_DB_URL = f"postgresql://{settings.DB_USER}:{settings.DB_PASS}@{settings.DB_HOST}:{settings.DB_PORT}/warehouse_test"

@pytest.fixture
async def db_pool():
    # Создаем пул соединений к тестовой БД
    pool = await asyncpg.create_pool(dsn=TEST_DB_URL, min_size=2, max_size=10)
    
    async with pool.acquire() as conn:
        # 1. Полностью очищаем схему public перед каждым тестом
        await conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
        
        # 2. Читаем и выполняем ваш реальный скрипт создания таблиц!
        with open("sql/01_init.sql", "r", encoding="utf-8") as f:
            init_sql = f.read()
        await conn.execute(init_sql)
        
        # 3. Заливаем контролируемые данные для тестов:
        # 1 пользователь, 1 категория, 1 товар (в двух ячейках: 2 шт. и 3 шт. = всего 5 шт.)
        await conn.execute("""
            INSERT INTO users (username, email, phone) VALUES ('test_user', 'test@mail.ru', '+79990000000');
            INSERT INTO categories (name) VALUES ('Тестовая категория');
            INSERT INTO products (category_id, sku, name, price) VALUES (1, 'TEST-SKU', 'Тестовый товар', 100.00);
            INSERT INTO warehouse_zones (zone_name, description) VALUES ('А', 'Зона А');
            INSERT INTO cells (zone_id, cell_code) VALUES (1, 'А-1'), (1, 'А-2');
            INSERT INTO stock_balances (product_id, cell_id, quantity) VALUES (1, 1, 2), (1, 2, 3);
        """)
        
    yield pool
    await pool.close()

@pytest.fixture
async def client(db_pool):
    # Подменяем зависимость get_connection в FastAPI, чтобы API ходило в тестовую БД
    async def override_get_connection():
        async with db_pool.acquire() as conn:
            yield conn

    app.dependency_overrides[get_connection] = override_get_connection
    
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
        
    app.dependency_overrides.clear()
