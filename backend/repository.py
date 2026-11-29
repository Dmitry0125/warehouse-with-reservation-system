# все чистые SQL запросы к БД

import asyncpg
from datetime import datetime, timedelta
import math
from backend.config import settings

class WarehouseRepository:
    def __init__(self, conn: asyncpg.Connection):
        self.conn = conn

    # 1. ПОИСК + ФИЛЬТРАЦИЯ + ПАГИНАЦИЯ (LIMIT / OFFSET)
    async def get_products_filtered(
        self,
        search: str = "",
        category_id: int | None = None,
        zone_name: str | None = None,
        in_stock: bool | None = None,
        page: int = 1,
        limit: int = 10
    ) -> dict:
        offset = (page - 1) * limit
        search_pattern = f"%{search}%"

        # Базовый запрос с фильтрами
        base_query = """
            SELECT 
                p.id, p.sku, p.name, p.price, p.description, p.image_url,
                p.proteins, p.fats, p.carbs,
                COALESCE(SUM(sb.quantity), 0)::int AS total_stock
            FROM products p
            LEFT JOIN stock_balances sb ON p.id = sb.product_id
            LEFT JOIN cells c ON sb.cell_id = c.id
            LEFT JOIN warehouse_zones wz ON c.zone_id = wz.id
            WHERE (
                $1 = '' OR p.name ILIKE $2 OR p.sku ILIKE $2 OR CAST(p.id AS TEXT) = $1
            )
            AND ($3::int IS NULL OR p.category_id = $3)
            AND ($4::varchar IS NULL OR wz.zone_name = $4)
            GROUP BY p.id
            HAVING (
                $5::boolean IS NULL 
                OR ($5 = TRUE AND COALESCE(SUM(sb.quantity), 0) > 0)
                OR ($5 = FALSE AND COALESCE(SUM(sb.quantity), 0) = 0)
            )
        """

        # 1. Считаем общее количество найденных товаров (для расчета числа страниц)
        count_query = f"SELECT COUNT(*) FROM ({base_query}) AS sub;"
        total = await self.conn.fetchval(
            count_query, search, search_pattern, category_id, zone_name, in_stock
        )

        # 2. Забираем конкретную страницу с помощью LIMIT и OFFSET
        data_query = f"{base_query} ORDER BY p.id LIMIT $6 OFFSET $7;"
        rows = await self.conn.fetch(
            data_query, search, search_pattern, category_id, zone_name, in_stock, limit, offset
        )

        return {
            "items": [dict(row) for row in rows],
            "total": total,
            "page": page,
            "limit": limit,
            "pages": math.ceil(total / limit) if total > 0 else 1
        }

    # --- Получение данных для PDF-чека ---
    async def get_order_receipt_data(self, order_id: int) -> dict | None:
        order = await self.conn.fetchrow(
            """
            SELECT o.id, o.status, o.created_at, u.username, u.email
            FROM orders o
            JOIN users u ON o.user_id = u.id
            WHERE o.id = $1
            """,
            order_id
        )
        if not order:
            return None

        items = await self.conn.fetch(
            """
            SELECT p.name, p.price, p.image_url, oi.quantity, (p.price * oi.quantity) AS subtotal
            FROM order_items oi
            JOIN products p ON oi.product_id = p.id
            WHERE oi.order_id = $1
            """,
            order_id
        )
        return {
            "order": dict(order),
            "items": [dict(row) for row in items]
        }

    # --- 3 ОТЧЕТА ---

    # Отчет 1: Дефицит товаров (остаток меньше 10 штук)
    async def get_deficit_report(self, threshold: int = 10) -> list[dict]:
        query = """
            SELECT 
                p.id, 
                p.sku, 
                p.name, 
                COALESCE(SUM(sb.quantity), 0)::int AS total_stock
            FROM products p
            LEFT JOIN stock_balances sb ON p.id = sb.product_id
            GROUP BY p.id, p.sku, p.name
            HAVING COALESCE(SUM(sb.quantity), 0) < $1
            ORDER BY total_stock ASC;
        """
        rows = await self.conn.fetch(query, threshold)
        return [dict(row) for row in rows]

    # Отчет 2: Активные резервы (кто и что забронировал прямо сейчас)
    async def get_active_reservations_report(self) -> list[dict]:
        query = """
            SELECT 
                r.order_id, 
                u.username, 
                p.name AS product_name, 
                SUM(r.reserved_quantity)::int AS total_reserved, 
                r.expires_at
            FROM stock_reservations r
            JOIN products p ON r.product_id = p.id
            JOIN orders o ON r.order_id = o.id
            JOIN users u ON o.user_id = u.id
            WHERE r.status = 'active'
            GROUP BY r.order_id, u.username, p.name, r.expires_at
            ORDER BY r.expires_at ASC;
        """
        rows = await self.conn.fetch(query)
        return [dict(row) for row in rows]

    # Отчет 3: Загруженность ячеек по зонам склада
    async def get_zone_load_report(self) -> list[dict]:
        query = """
            SELECT 
                wz.zone_name,
                COUNT(DISTINCT c.id)::int AS total_cells,
                COUNT(DISTINCT sb.cell_id)::int AS occupied_cells,
                (COUNT(DISTINCT c.id) - COUNT(DISTINCT sb.cell_id))::int AS free_cells
            FROM warehouse_zones wz
            JOIN cells c ON wz.id = c.zone_id
            LEFT JOIN stock_balances sb ON c.id = sb.cell_id AND sb.quantity > 0
            GROUP BY wz.zone_name
            ORDER BY wz.zone_name;
        """
        rows = await self.conn.fetch(query)
        return [dict(row) for row in rows]

    # Отчет 4: Журнал всех заказов
    async def get_orders_history(self) -> list[dict]:
        query = """
            SELECT 
                o.id, 
                u.username, 
                o.status, 
                o.created_at,
                COALESCE(SUM(oi.quantity), 0)::int AS items_count
            FROM orders o
            JOIN users u ON o.user_id = u.id
            LEFT JOIN order_items oi ON o.id = oi.order_id
            GROUP BY o.id, u.username, o.status, o.created_at
            ORDER BY o.id DESC
            LIMIT 20;
        """
        rows = await self.conn.fetch(query)
        return [dict(row) for row in rows]

    async def get_users(self) -> list[dict]:
        rows = await self.conn.fetch("SELECT id, username, email FROM users ORDER BY id;")
        return [dict(row) for row in rows]



    # --- 3 ГРАФИКА ---

    # График 1: Доля категорий на складе (для Pie Chart)
    async def get_chart_categories(self) -> list[dict]:
        query = """
            SELECT 
                c.name AS label, 
                COALESCE(SUM(sb.quantity), 0)::int AS value
            FROM categories c
            LEFT JOIN products p ON c.id = p.category_id
            LEFT JOIN stock_balances sb ON p.id = sb.product_id
            GROUP BY c.name
            ORDER BY value DESC;
        """
        rows = await self.conn.fetch(query)
        return [dict(row) for row in rows]

    # График 2: Топ-5 востребованных товаров за период (день, месяц, год) + выручка
    async def get_chart_top_products(self, period: str = "month") -> list[dict]:
        intervals = {
            "day": "1 day",
            "month": "1 month",
            "year": "1 year",
        }
        sql_interval = intervals.get(period, "1 month")

        query = f"""
            SELECT 
                p.name AS label, 
                COALESCE(SUM(oi.quantity), 0)::int AS value,
                COALESCE(SUM(oi.quantity * p.price), 0)::float AS revenue
            FROM products p
            JOIN order_items oi ON p.id = oi.product_id
            JOIN orders o ON oi.order_id = o.id
            WHERE o.created_at >= NOW() - INTERVAL '{sql_interval}'
            GROUP BY p.id, p.name
            ORDER BY value DESC
            LIMIT 5;
        """
        rows = await self.conn.fetch(query)
        return [dict(row) for row in rows]

    # График 3: Статистика заказов по статусам (для Doughnut / Line Chart)
    async def get_chart_order_statuses(self) -> list[dict]:
        query = """
            SELECT 
                status AS label, 
                COUNT(id)::int AS value
            FROM orders
            GROUP BY status;
        """
        rows = await self.conn.fetch(query)
        return [dict(row) for row in rows]

    # Сложная транзакция: создание заказа и резервирование по ячейкам
    async def create_order_with_reservation(self, user_id: int, items: list[dict]) -> int:
        # Открываем транзакцию! Если где-то упадет ошибка, всё откатится само.
        async with self.conn.transaction():
            # 1. Создаем заказ
            order_id = await self.conn.fetchval(
                "INSERT INTO orders (user_id, status) VALUES ($1, 'pending_payment') RETURNING id",
                user_id
            )

            expires_at = datetime.now() + timedelta(seconds=settings.RESERVATION_SECONDS)

            for item in items:
                prod_id = item["product_id"]
                needed_qty = item["quantity"]

                # 2. Записываем в содержимое заказа
                await self.conn.execute(
                    "INSERT INTO order_items (order_id, product_id, quantity) VALUES ($1, $2, $3)",
                    order_id, prod_id, needed_qty
                )

                # 3. Блокируем строки с остатками товара на стеллажах (защита от Race Condition)
                cells = await self.conn.fetch(
                    """
                    SELECT cell_id, quantity 
                    FROM stock_balances 
                    WHERE product_id = $1 AND quantity > 0 
                    ORDER BY quantity ASC 
                    FOR UPDATE
                    """,
                    prod_id
                )

                # 4. Собираем товар с нескольких ячеек, если нужно
                for cell in cells:
                    if needed_qty <= 0:
                        break
                    
                    cell_id = cell["cell_id"]
                    available = cell["quantity"]
                    take = min(needed_qty, available)

                    # Списываем с полки
                    await self.conn.execute(
                        "UPDATE stock_balances SET quantity = quantity - $1 WHERE product_id = $2 AND cell_id = $3",
                        take, prod_id, cell_id
                    )

                    # Записываем в журнал резервов
                    await self.conn.execute(
                        """
                        INSERT INTO stock_reservations 
                        (order_id, product_id, cell_id, reserved_quantity, expires_at, status)
                        VALUES ($1, $2, $3, $4, NOW() + make_interval(secs => $5), 'active')
                        """,
                        order_id, prod_id, cell_id, take, settings.RESERVATION_SECONDS
                    )
                    needed_qty -= take

                # Если обошли все полки, а товара всё равно не хватило — отменяем всю транзакцию
                if needed_qty > 0:
                    raise ValueError(f"Недостаточно товара с ID {prod_id} на складе")

            return order_id

# --- НОВОЕ: Метод для имитации оплаты заказа ---
    async def pay_order(self, order_id: int) -> bool:
        async with self.conn.transaction():
            # Проверяем, что заказ существует и еще ждет оплаты (блокируем строку заказа)
            status = await self.conn.fetchval(
                "SELECT status FROM orders WHERE id = $1 FOR UPDATE",
                order_id
            )
            if status != 'pending_payment':
                return False

            # Меняем статус заказа и фиксируем продажу резервов
            await self.conn.execute("UPDATE orders SET status = 'paid' WHERE id = $1", order_id)
            await self.conn.execute(
                "UPDATE stock_reservations SET status = 'released' WHERE order_id = $1 AND status = 'active'",
                order_id
            )
            return True

    async def cancel_order(self, order_id: int) -> bool:
        async with self.conn.transaction():
            status = await self.conn.fetchval(
                "SELECT status FROM orders WHERE id = $1 FOR UPDATE",
                order_id
            )
            if status != 'pending_payment':
                return False

            # Находим все активные резервы этого заказа
            reservations = await self.conn.fetch(
                """
                SELECT id, product_id, cell_id, reserved_quantity
                FROM stock_reservations
                WHERE order_id = $1 AND status = 'active'
                FOR UPDATE
                """,
                order_id
            )

            # Возвращаем каждый товар обратно в его ячейку
            for row in reservations:
                await self.conn.execute(
                    """
                    UPDATE stock_balances 
                    SET quantity = quantity + $1 
                    WHERE product_id = $2 AND cell_id = $3
                    """,
                    row["reserved_quantity"], row["product_id"], row["cell_id"]
                )
                await self.conn.execute(
                    "UPDATE stock_reservations SET status = 'freed' WHERE id = $1",
                    row["id"]
                )

            await self.conn.execute("UPDATE orders SET status = 'cancelled' WHERE id = $1", order_id)
            return True


    # --- НОВОЕ: Метод для фонового воркера (возврат просроченных резервов) ---
    async def release_expired_reservations(self) -> int:
        async with self.conn.transaction():
            # Находим все активные резервы, время которых истекло, и блокируем их
            expired_rows = await self.conn.fetch(
                """
                SELECT id, order_id, product_id, cell_id, reserved_quantity
                FROM stock_reservations
                WHERE status = 'active' AND expires_at <= NOW()
                FOR UPDATE SKIP LOCKED
                """
            )

            if not expired_rows:
                return 0

            expired_order_ids = set()

            for row in expired_rows:
                # 1. Возвращаем товар обратно в ту же ячейку склада
                await self.conn.execute(
                    """
                    UPDATE stock_balances 
                    SET quantity = quantity + $1 
                    WHERE product_id = $2 AND cell_id = $3
                    """,
                    row["reserved_quantity"], row["product_id"], row["cell_id"]
                )
                # 2. Помечаем резерв как освобожденный
                await self.conn.execute(
                    "UPDATE stock_reservations SET status = 'freed' WHERE id = $1",
                    row["id"]
                )
                expired_order_ids.add(row["order_id"])

            # 3. Переводим связанные заказы в статус 'expired'
            for order_id in expired_order_ids:
                await self.conn.execute(
                    "UPDATE orders SET status = 'expired' WHERE id = $1 AND status = 'pending_payment'",
                    order_id
                )

            return len(expired_order_ids)