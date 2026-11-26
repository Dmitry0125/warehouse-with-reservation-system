# Роуты FastAPI и запуск приложения

import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, HTTPException
import asyncpg
import uvicorn

from backend.database import db, connect_db, disconnect_db, get_connection
from backend.repository import WarehouseRepository
from backend.schemas import (
    ProductOut, 
    OrderCreateIn, 
    DeficitReportOut, 
    ActiveReservationReportOut, 
    ZoneLoadReportOut, 
    ChartDataOut
)


# Фоновая задача-планировщик
async def reservation_cleanup_worker():
    while True:
        try:
            # Проверяем раз в 2 секунды
            await asyncio.sleep(2)
            if db.pool:
                async with db.pool.acquire() as conn:
                    repo = WarehouseRepository(conn)
                    released_count = await repo.release_expired_reservations()
                    if released_count > 0:
                        print(f"[WORKER] Освобождено просроченных заказов: {released_count}")
        except asyncio.CancelledError:
            # Корректное завершение задачи при остановке сервера
            break
        except Exception as e:
            print(f"[WORKER ERROR] Ошибка при очистке резервов: {e}")

@asynccontextmanager
async def lifespan(app: FastAPI):
    await connect_db()
    # Запускаем воркер в фоне при старте приложения
    worker_task = asyncio.create_task(reservation_cleanup_worker())
    yield
    # Останавливаем воркер при выключении сервера
    worker_task.cancel()
    await disconnect_db()

app = FastAPI(title="Warehouse WMS API", lifespan=lifespan)

# Обновленный эндпоинт с поиском (3 поля) и фильтрацией (3 поля)
@app.get("/api/products", response_model=list[ProductOut])
async def get_products(
    search: str = "",
    category_id: int | None = None,
    zone_name: str | None = None,
    in_stock: bool | None = None,
    conn: asyncpg.Connection = Depends(get_connection)
):
    repo = WarehouseRepository(conn)
    return await repo.get_products_filtered(search, category_id, zone_name, in_stock)

# --- ЭНДПОИНТЫ ДЛЯ 3-Х ОТЧЕТОВ ---

@app.get("/api/reports/deficit", response_model=list[DeficitReportOut])
async def report_deficit(threshold: int = 10, conn: asyncpg.Connection = Depends(get_connection)):
    repo = WarehouseRepository(conn)
    return await repo.get_deficit_report(threshold)

@app.get("/api/reports/reservations", response_model=list[ActiveReservationReportOut])
async def report_reservations(conn: asyncpg.Connection = Depends(get_connection)):
    repo = WarehouseRepository(conn)
    return await repo.get_active_reservations_report()

@app.get("/api/reports/zones", response_model=list[ZoneLoadReportOut])
async def report_zones(conn: asyncpg.Connection = Depends(get_connection)):
    repo = WarehouseRepository(conn)
    return await repo.get_zone_load_report()

# --- ЭНДПОИНТЫ ДЛЯ 3-Х ГРАФИКОВ ---

@app.get("/api/charts/categories", response_model=list[ChartDataOut])
async def chart_categories(conn: asyncpg.Connection = Depends(get_connection)):
    repo = WarehouseRepository(conn)
    return await repo.get_chart_categories()

@app.get("/api/charts/top-products", response_model=list[ChartDataOut])
async def chart_top_products(conn: asyncpg.Connection = Depends(get_connection)):
    repo = WarehouseRepository(conn)
    return await repo.get_chart_top_products()

@app.get("/api/charts/order-statuses", response_model=list[ChartDataOut])
async def chart_order_statuses(conn: asyncpg.Connection = Depends(get_connection)):
    repo = WarehouseRepository(conn)
    return await repo.get_chart_order_statuses()

@app.post("/api/orders")
async def create_order(
    order_data: OrderCreateIn, 
    conn: asyncpg.Connection = Depends(get_connection)
):
    repo = WarehouseRepository(conn)
    try:
        items_dict = [item.model_dump() for item in order_data.items]
        order_id = await repo.create_order_with_reservation(order_data.user_id, items_dict)
        return {"status": "reserved", "order_id": order_id, "expires_in_minutes": 15}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

# --- НОВОЕ: Эндпоинт для оплаты заказа ---
@app.post("/api/orders/{order_id}/pay")
async def pay_for_order(
    order_id: int, 
    conn: asyncpg.Connection = Depends(get_connection)
):
    repo = WarehouseRepository(conn)
    success = await repo.pay_order(order_id)
    if not success:
        raise HTTPException(
            status_code=400, 
            detail="Заказ не найден, уже оплачен или время резерва истекло"
        )
    return {"status": "paid", "order_id": order_id}

if __name__ == "__main__":
    uvicorn.run("backend.main:app", reload=True)
