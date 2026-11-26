# тесты через pytest

import asyncio
from backend.repository import WarehouseRepository

# Тест 1: Успешное резервирование товара сразу из двух разных стеллажей + оплата
async def test_create_and_pay_order_multi_cells(client):
    # На складе 5 штук (2 в ячейке А-1 и 3 в ячейке А-2). Покупаем 4 штуки.
    response = await client.post("/api/orders", json={
        "user_id": 1,
        "items": [{"product_id": 1, "quantity": 4}]
    })
    assert response.status_code == 200
    order_id = response.json()["order_id"]

    # Проверяем, что на складе осталась ровно 1 штука
    products_resp = await client.get("/api/products")
    assert products_resp.json()[0]["total_stock"] == 1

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
    response = await client.post("/api/orders", json={
        "user_id": 1,
        "items": [{"product_id": 1, "quantity": 10}]
    })
    assert response.status_code == 400
    assert "Недостаточно товара" in response.json()["detail"]

    # Убеждаемся, что транзакция откатилась и все 5 штук остались на месте
    products_resp = await client.get("/api/products")
    assert products_resp.json()[0]["total_stock"] == 5


# Тест 3: Работа воркера (возврат товара на склад при истечении времени резерва)
async def test_expired_reservation_worker(client, db_pool):
    # Резервируем 3 штуки
    response = await client.post("/api/orders", json={
        "user_id": 1,
        "items": [{"product_id": 1, "quantity": 3}]
    })
    assert response.status_code == 200

    # Вручную «состариваем» резерв в БД, чтобы не ждать 10 секунд в тесте
    async with db_pool.acquire() as conn:
        await conn.execute("UPDATE stock_reservations SET expires_at = NOW() - INTERVAL '1 minute'")
        
        # Запускаем логику воркера напрямую
        repo = WarehouseRepository(conn)
        released = await repo.release_expired_reservations()
        assert released == 1

    # Проверяем, что товар вернулся и снова стало 5 штук
    products_resp = await client.get("/api/products")
    assert products_resp.json()[0]["total_stock"] == 5


# Тест 4: Защита от Race Condition (SELECT FOR UPDATE)
async def test_race_condition_concurrent_orders(client):
    # На складе 5 штук. Два пользователя одновременно в одну миллисекунду пытаются купить по 4 штуки!
    # Благодаря SELECT FOR UPDATE один должен успеть, а второй получить отказ (400).
    payload = {
        "user_id": 1,
        "items": [{"product_id": 1, "quantity": 4}]
    }
    
    # Отправляем два параллельных запроса одновременно
    resp1, resp2 = await asyncio.gather(
        client.post("/api/orders", json=payload),
        client.post("/api/orders", json=payload)
    )
    
    statuses = sorted([resp1.status_code, resp2.status_code])
    
    # Ровно один запрос должен пройти (200), а второй упасть с нехваткой товара (400)
    assert statuses == [200, 400]
    
    # И остаток на складе не должен уйти в минус (остается 1 штука)
    products_resp = await client.get("/api/products")
    assert products_resp.json()[0]["total_stock"] == 1
