# Роуты FastAPI и запуск приложения

import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
import asyncpg
import uvicorn

from backend.database import db, connect_db, disconnect_db, get_connection
from backend.repository import WarehouseRepository
from backend.schemas import (
    RootHealthOut,
    ProductOut,
    OrderCreateIn,
    OrderReserveOut,
    OrderPayOut,
    DeficitReportOut,
    ActiveReservationReportOut,
    ZoneLoadReportOut,
    ChartDataOut,
    OrderHistoryOut,
    UserOut,
    TopProductChartOut
)
from fastapi.responses import StreamingResponse
from backend.schemas import PaginatedProductsOut
from backend.pdf_generator import build_receipt_pdf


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

app = FastAPI(
    title="Warehouse WMS & Reservation API",
    description="Система управления складом (адресное хранение) с асинхронным резервированием товаров",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- СИСТЕМНЫЕ РУЧКИ ---

@app.get("/", summary="Главная ручка (проверка работы API)", tags=["Системные"])
async def root() -> RootHealthOut:
    return RootHealthOut(
        message="Warehouse WMS API успешно работает",
        docs_url="/docs",
    )

@app.get("/api/users", summary="Список покупателей из БД", tags=["Системные"])
async def get_users(
    conn: asyncpg.Connection = Depends(get_connection),
) -> list[UserOut]:
    repo = WarehouseRepository(conn)
    return await repo.get_users()


# --- СКЛАД И ТОВАРЫ ---

@app.get("/api/products", summary="Поиск, фильтрация и пагинация товаров", tags=["Склад и Товары"])
async def get_products(
    search: str = "",
    category_id: int | None = None,
    zone_name: str | None = None,
    in_stock: bool | None = None,
    page: int = 1,
    limit: int = 10,
    conn: asyncpg.Connection = Depends(get_connection),
) -> PaginatedProductsOut:
    repo = WarehouseRepository(conn)
    return await repo.get_products_filtered(search, category_id, zone_name, in_stock, page, limit)

# --- ЭНДПОИНТЫ ДЛЯ 3-Х ОТЧЕТОВ ---

@app.get("/api/reports/deficit", summary="Отчет 1: Дефицит товаров на складе", tags=["Отчеты"])
async def report_deficit(threshold: int = 10, conn: asyncpg.Connection = Depends(get_connection)) -> list[DeficitReportOut]:
    repo = WarehouseRepository(conn)
    return await repo.get_deficit_report(threshold)

@app.get("/api/reports/reservations", summary="Отчет 2: Активные резервы прямо сейчас", tags=["Отчеты"])
async def report_reservations(conn: asyncpg.Connection = Depends(get_connection)) -> list[ActiveReservationReportOut]:
    repo = WarehouseRepository(conn)
    return await repo.get_active_reservations_report()

@app.get("/api/reports/zones", summary="Отчет 3: Загруженность ячеек по зонам склада", tags=["Отчеты"])
async def report_zones(conn: asyncpg.Connection = Depends(get_connection)) -> list[ZoneLoadReportOut]:
    repo = WarehouseRepository(conn)
    return await repo.get_zone_load_report()

@app.get("/api/orders/history", summary="Журнал последних 20 заказов", tags=["Заказы и Резервы"])
async def orders_history(
    conn: asyncpg.Connection = Depends(get_connection),
) -> list[OrderHistoryOut]:
    repo = WarehouseRepository(conn)
    return await repo.get_orders_history()


# --- ЭНДПОИНТЫ ДЛЯ 3-Х ГРАФИКОВ ---

@app.get("/api/charts/categories", summary="График 1: Доля категорий на складе", tags=["Графики"])
async def chart_categories(conn: asyncpg.Connection = Depends(get_connection)) -> list[ChartDataOut]:
    repo = WarehouseRepository(conn)
    return await repo.get_chart_categories()

@app.get("/api/charts/top-products", summary="График 2: Топ-5 товаров за период (day/month/year)", tags=["Графики"])
async def chart_top_products(
    period: str = "month",
    conn: asyncpg.Connection = Depends(get_connection),
) -> list[TopProductChartOut]:
    repo = WarehouseRepository(conn)
    return await repo.get_chart_top_products(period)

@app.get("/api/charts/order-statuses", summary="График 3: Статистика заказов по статусам", tags=["Графики"])
async def chart_order_statuses(conn: asyncpg.Connection = Depends(get_connection)) -> list[ChartDataOut]:
    repo = WarehouseRepository(conn)
    return await repo.get_chart_order_statuses()

# --- ЗАКАЗЫ И РЕЗЕРВЫ ---

@app.post("/api/orders", summary="Создать заказ и зарезервировать товары", tags=["Заказы и Резервы"])
async def create_order(
    order_data: OrderCreateIn, 
    conn: asyncpg.Connection = Depends(get_connection)
) -> OrderReserveOut:
    repo = WarehouseRepository(conn)
    try:
        items_dict = [item.model_dump() for item in order_data.items]
        order_id = await repo.create_order_with_reservation(order_data.user_id, items_dict)
        return {"status": "reserved", "order_id": order_id, "expires_in_minutes": 15}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

# --- Эндпоинт для оплаты заказа ---
@app.post("/api/orders/{order_id}/pay", summary="Оплатить заказ и подтвердить списание", tags=["Заказы и Резервы"])
async def pay_for_order(
    order_id: int, 
    conn: asyncpg.Connection = Depends(get_connection)
) -> OrderPayOut:
    repo = WarehouseRepository(conn)
    success = await repo.pay_order(order_id)
    if not success:
        raise HTTPException(
            status_code=400, 
            detail="Заказ не найден, уже оплачен или время резерва истекло"
        )
    return {"status": "paid", "order_id": order_id}

@app.post("/api/orders/{order_id}/cancel", summary="Отменить заказ вручную и вернуть товар", tags=["Заказы и Резервы"])
async def cancel_existing_order(
    order_id: int,
    conn: asyncpg.Connection = Depends(get_connection),
) -> OrderPayOut:
    repo = WarehouseRepository(conn)
    success = await repo.cancel_order(order_id)
    if not success:
        raise HTTPException(
            status_code=400,
            detail="Заказ не найден, уже оплачен или время резерва истекло",
        )
    return OrderPayOut(status="cancelled", order_id=order_id)

# Эндпоинт генерации PDF-чека
@app.get("/api/orders/{order_id}/receipt", summary="Скачать PDF-чек по заказу", tags=["Заказы и Резервы"])
async def download_receipt(
    order_id: int,
    conn: asyncpg.Connection = Depends(get_connection),
):
    repo = WarehouseRepository(conn)
    data = await repo.get_order_receipt_data(order_id)
    if not data:
        raise HTTPException(status_code=404, detail="Заказ не найден")

    pdf_buffer = build_receipt_pdf(data)
    return StreamingResponse(
        pdf_buffer,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=receipt_order_{order_id}.pdf"}
    )

if __name__ == "__main__":
    uvicorn.run("backend.main:app", reload=True)
