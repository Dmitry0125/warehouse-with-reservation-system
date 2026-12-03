# Интеграционные тесты API и транзакционной логики

import asyncio
from decimal import Decimal

from backend.repository import WarehouseRepository


def first_product(response) -> dict:
    return response.json()["items"][0]


async def get_product_stock(client) -> int:
    response = await client.get("/api/products")
    assert response.status_code == 200
    return first_product(response)["total_stock"]


# Тест 1: Успешное резервирование товара сразу из двух разных стеллажей + оплата
async def test_create_and_pay_order_multi_cells(client):
    # На складе 5 штук (2 в ячейке А-1 и 3 в ячейке А-2). Покупаем 4 штуки.
    response = await client.post(
        "/api/orders",
        json={"user_id": 1, "items": [{"product_id": 1, "quantity": 4}]},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "reserved"
    assert body["expires_in_seconds"] > 0
    order_id = body["order_id"]

    # Проверяем, что на складе осталась ровно 1 штука
    assert await get_product_stock(client) == 1

    # Оплачиваем заказ
    pay_resp = await client.post(f"/api/orders/{order_id}/pay")
    assert pay_resp.status_code == 200
    assert pay_resp.json()["status"] == "paid"

    # Повторная оплата того же заказа должна вернуть ошибку 400
    pay_again_resp = await client.post(f"/api/orders/{order_id}/pay")
    assert pay_again_resp.status_code == 400


# Тест 2: Попытка заказать больше товара, чем есть на складе (откат транзакции)
async def test_order_insufficient_stock(client):
    # На складе всего 5 штук, пытаемся заказать 10
    response = await client.post(
        "/api/orders",
        json={"user_id": 1, "items": [{"product_id": 1, "quantity": 10}]},
    )
    assert response.status_code == 400
    assert "Недостаточно товара" in response.json()["detail"]

    # Убеждаемся, что транзакция откатилась и все 5 штук остались на месте
    assert await get_product_stock(client) == 5


# Тест 3: Работа воркера (возврат товара на склад при истечении времени резерва)
async def test_expired_reservation_worker(client, db_pool):
    # Резервируем 3 штуки
    response = await client.post(
        "/api/orders",
        json={"user_id": 1, "items": [{"product_id": 1, "quantity": 3}]},
    )
    assert response.status_code == 200
    order_id = response.json()["order_id"]

    # Вручную «состариваем» резерв в БД, чтобы не ждать 10 секунд в тесте
    async with db_pool.acquire() as conn:
        await conn.execute(
            "UPDATE stock_reservations SET expires_at = NOW() - INTERVAL '1 minute' WHERE order_id = $1",
            order_id,
        )

        # Запускаем логику воркера напрямую
        repo = WarehouseRepository(conn)
        released = await repo.release_expired_reservations()
        assert released == 1

        status = await conn.fetchval("SELECT status FROM orders WHERE id = $1", order_id)
        assert status == "expired"

    # Проверяем, что товар вернулся и снова стало 5 штук
    assert await get_product_stock(client) == 5


# Тест 4: Защита от Race Condition (SELECT FOR UPDATE)
async def test_race_condition_concurrent_orders(client):
    payload = {
        "user_id": 1,
        "items": [{"product_id": 1, "quantity": 4}],
    }

    barrier = asyncio.Barrier(2)

    async def make_order():
        await barrier.wait()
        return await client.post("/api/orders", json=payload)

    resp1, resp2 = await asyncio.gather(make_order(), make_order())

    statuses = sorted([resp1.status_code, resp2.status_code])
    assert statuses == [200, 400]

    assert await get_product_stock(client) == 1


# Тест 5: Ручная отмена заказа возвращает товар на склад
async def test_cancel_order_returns_stock(client, db_pool):
    response = await client.post(
        "/api/orders",
        json={"user_id": 1, "items": [{"product_id": 1, "quantity": 3}]},
    )
    assert response.status_code == 200
    order_id = response.json()["order_id"]
    assert await get_product_stock(client) == 2

    cancel_resp = await client.post(f"/api/orders/{order_id}/cancel")
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["status"] == "cancelled"
    assert await get_product_stock(client) == 5

    async with db_pool.acquire() as conn:
        status = await conn.fetchval("SELECT status FROM orders WHERE id = $1", order_id)
        assert status == "cancelled"


# Тест 6: Просроченный заказ нельзя оплатить, воркер возвращает товар
async def test_cannot_pay_expired_order(client, db_pool):
    response = await client.post(
        "/api/orders",
        json={"user_id": 1, "items": [{"product_id": 1, "quantity": 3}]},
    )
    assert response.status_code == 200
    order_id = response.json()["order_id"]

    async with db_pool.acquire() as conn:
        await conn.execute(
            "UPDATE stock_reservations SET expires_at = NOW() - INTERVAL '1 minute' WHERE order_id = $1",
            order_id,
        )

    pay_resp = await client.post(f"/api/orders/{order_id}/pay")
    assert pay_resp.status_code == 400
    assert await get_product_stock(client) == 2

    async with db_pool.acquire() as conn:
        repo = WarehouseRepository(conn)
        assert await repo.release_expired_reservations() == 1

    assert await get_product_stock(client) == 5


# Тест 7: Воркер не должен трогать уже оплаченный заказ
async def test_worker_does_not_release_paid_order(client, db_pool):
    response = await client.post(
        "/api/orders",
        json={"user_id": 1, "items": [{"product_id": 1, "quantity": 3}]},
    )
    assert response.status_code == 200
    order_id = response.json()["order_id"]

    pay_resp = await client.post(f"/api/orders/{order_id}/pay")
    assert pay_resp.status_code == 200
    assert await get_product_stock(client) == 2

    async with db_pool.acquire() as conn:
        await conn.execute(
            "UPDATE stock_reservations SET expires_at = NOW() - INTERVAL '1 minute' WHERE order_id = $1",
            order_id,
        )
        repo = WarehouseRepository(conn)
        assert await repo.release_expired_reservations() == 0

        status = await conn.fetchval("SELECT status FROM orders WHERE id = $1", order_id)
        assert status == "paid"

    assert await get_product_stock(client) == 2


# Тест 8: PDF-чек доступен только после оплаты
async def test_receipt_only_for_paid_order(client):
    response = await client.post(
        "/api/orders",
        json={"user_id": 1, "items": [{"product_id": 1, "quantity": 2}]},
    )
    assert response.status_code == 200
    order_id = response.json()["order_id"]

    unpaid_receipt = await client.get(f"/api/orders/{order_id}/receipt")
    assert unpaid_receipt.status_code == 400

    pay_resp = await client.post(f"/api/orders/{order_id}/pay")
    assert pay_resp.status_code == 200

    receipt = await client.get(f"/api/orders/{order_id}/receipt")
    assert receipt.status_code == 200
    assert receipt.headers["content-type"].startswith("application/pdf")
    assert receipt.content.startswith(b"%PDF")


# Тест 9: Цена фиксируется на момент заказа и не меняется вместе с прайсом товара
async def test_order_price_snapshot(client, db_pool):
    response = await client.post(
        "/api/orders",
        json={"user_id": 1, "items": [{"product_id": 1, "quantity": 4}]},
    )
    assert response.status_code == 200
    order_id = response.json()["order_id"]

    async with db_pool.acquire() as conn:
        await conn.execute("UPDATE products SET price = 200.00 WHERE id = 1")
        repo = WarehouseRepository(conn)
        data = await repo.get_order_receipt_data(order_id)

    assert data is not None
    assert data["items"][0]["unit_price"] == Decimal("100.00")
    assert data["items"][0]["subtotal"] == Decimal("400.00")

    pay_resp = await client.post(f"/api/orders/{order_id}/pay")
    assert pay_resp.status_code == 200

    chart = await client.get("/api/charts/top-products?period=year")
    assert chart.status_code == 200
    assert chart.json()[0]["revenue"] == 400.0


# Тест 10: Валидация входных данных и параметров запроса
async def test_validation_errors(client):
    empty_items = await client.post("/api/orders", json={"user_id": 1, "items": []})
    assert empty_items.status_code == 422

    unknown_user = await client.post(
        "/api/orders",
        json={"user_id": 999999, "items": [{"product_id": 1, "quantity": 1}]},
    )
    assert unknown_user.status_code == 400
    assert "Пользователь" in unknown_user.json()["detail"]

    unknown_product = await client.post(
        "/api/orders",
        json={"user_id": 1, "items": [{"product_id": 999999, "quantity": 1}]},
    )
    assert unknown_product.status_code == 400
    assert "Товар" in unknown_product.json()["detail"]

    assert (await client.get("/api/products?page=0")).status_code == 422
    assert (await client.get("/api/products?limit=1000")).status_code == 422
    assert (await client.get("/api/products?category_id=0")).status_code == 422
    assert (await client.get("/api/charts/top-products?period=week")).status_code == 422


# Тест 11: Фильтры, поиск и справочники
async def test_catalogs_filters_and_search(client):
    categories = await client.get("/api/categories")
    assert categories.status_code == 200
    assert categories.json() == [{"id": 1, "name": "Тестовая категория"}]

    zones = await client.get("/api/zones")
    assert zones.status_code == 200
    assert zones.json()[0]["zone_name"] == "А"

    by_name = await client.get("/api/products", params={"search": "Тестов"})
    assert by_name.status_code == 200
    assert by_name.json()["total"] == 1

    # % не должен работать как wildcard
    percent_search = await client.get("/api/products", params={"search": "%"})
    assert percent_search.status_code == 200
    assert percent_search.json()["total"] == 0

    in_zone = await client.get("/api/products", params={"zone_name": "А"})
    assert in_zone.json()["items"][0]["total_stock"] == 5

    other_zone = await client.get("/api/products", params={"zone_name": "Б"})
    assert other_zone.json()["items"] == []

    in_stock = await client.get("/api/products", params={"in_stock": "true"})
    assert in_stock.json()["total"] == 1

    out_of_stock = await client.get("/api/products", params={"in_stock": "false"})
    assert out_of_stock.json()["total"] == 0


# Тест 12: Дубли одного товара в запросе объединяются в одну позицию заказа
async def test_duplicate_items_are_merged(client, db_pool):
    response = await client.post(
        "/api/orders",
        json={
            "user_id": 1,
            "items": [
                {"product_id": 1, "quantity": 2},
                {"product_id": 1, "quantity": 3},
            ],
        },
    )
    assert response.status_code == 200
    order_id = response.json()["order_id"]

    assert await get_product_stock(client) == 0

    async with db_pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT quantity FROM order_items WHERE order_id = $1",
            order_id,
        )
        count = await conn.fetchval(
            "SELECT COUNT(*) FROM order_items WHERE order_id = $1",
            order_id,
        )
    assert row["quantity"] == 5
    assert count == 1


# Тест 13: Отчеты и графики отвечают и учитывают активный резерв
async def test_reports_and_charts_smoke(client):
    response = await client.post(
        "/api/orders",
        json={"user_id": 1, "items": [{"product_id": 1, "quantity": 2}]},
    )
    assert response.status_code == 200

    deficit = await client.get("/api/reports/deficit?threshold=10")
    assert deficit.status_code == 200
    assert deficit.json()[0]["total_stock"] == 3

    reservations = await client.get("/api/reports/reservations")
    assert reservations.status_code == 200
    assert reservations.json()[0]["total_reserved"] == 2

    zones = await client.get("/api/reports/zones")
    assert zones.status_code == 200
    zone = zones.json()[0]
    assert zone["total_cells"] == 2
    assert zone["occupied_cells"] == 2
    assert zone["free_cells"] == 0

    history = await client.get("/api/orders/history")
    assert history.status_code == 200
    assert history.json()[0]["status"] == "pending_payment"

    assert (await client.get("/api/charts/categories")).status_code == 200
    assert (await client.get("/api/charts/top-products?period=month")).status_code == 200
    assert (await client.get("/api/charts/order-statuses")).status_code == 200
