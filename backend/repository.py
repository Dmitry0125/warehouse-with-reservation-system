# все чистые SQL запросы к БД

import math

import asyncpg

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
        limit: int = 10,
    ) -> dict:
        page = max(1, page)
        limit = min(max(1, limit), 100)
        offset = (page - 1) * limit

        escaped_search = (
            search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        )
        search_pattern = f"%{escaped_search}%"

        base_query = """
            SELECT
                p.id, p.sku, p.name, p.price, p.description, p.image_url,
                p.proteins, p.fats, p.carbs,
                COALESCE(SUM(
                    CASE WHEN $4::varchar IS NULL OR wz.zone_name = $4::varchar
                         THEN sb.quantity ELSE 0 END
                ), 0)::int AS total_stock
            FROM products p
            LEFT JOIN stock_balances sb ON p.id = sb.product_id
            LEFT JOIN cells c ON sb.cell_id = c.id
            LEFT JOIN warehouse_zones wz ON c.zone_id = wz.id
            WHERE (
                $1 = '' OR p.name ILIKE $2 ESCAPE '\\' OR p.sku ILIKE $2 ESCAPE '\\'
                OR CAST(p.id AS TEXT) = $1
            )
            AND ($3::int IS NULL OR p.category_id = $3)
            AND ($4::varchar IS NULL OR wz.zone_name = $4::varchar)
            GROUP BY p.id
            HAVING (
                $5::boolean IS NULL
                OR ($5 = TRUE AND COALESCE(SUM(
                    CASE WHEN $4::varchar IS NULL OR wz.zone_name = $4::varchar
                         THEN sb.quantity ELSE 0 END
                ), 0) > 0)
                OR ($5 = FALSE AND COALESCE(SUM(
                    CASE WHEN $4::varchar IS NULL OR wz.zone_name = $4::varchar
                         THEN sb.quantity ELSE 0 END
                ), 0) = 0)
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
            "pages": math.ceil(total / limit) if total > 0 else 1,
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
            order_id,
        )
        if not order:
            return None

        items = await self.conn.fetch(
            """
            SELECT
                p.name,
                p.image_url,
                oi.quantity,
                oi.unit_price,
                (oi.unit_price * oi.quantity) AS subtotal
            FROM order_items oi
            JOIN products p ON oi.product_id = p.id
            WHERE oi.order_id = $1
            ORDER BY oi.id
            """,
            order_id,
        )
        return {
            "order": dict(order),
            "items": [dict(row) for row in items],
        }

    # --- 3 ОТЧЕТА ---

    # Отчет 1: Дефицит товаров (доступный остаток меньше порога)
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

    # Отчет 3: Загруженность ячеек по зонам склада.
    async def get_zone_load_report(self) -> list[dict]:
        query = """
            SELECT
                wz.zone_name,
                COUNT(DISTINCT c.id)::int AS total_cells,
                COUNT(DISTINCT CASE
                    WHEN COALESCE(sb.quantity, 0) > 0 OR sr.id IS NOT NULL THEN c.id
                END)::int AS occupied_cells,
                (COUNT(DISTINCT c.id) - COUNT(DISTINCT CASE
                    WHEN COALESCE(sb.quantity, 0) > 0 OR sr.id IS NOT NULL THEN c.id
                END))::int AS free_cells
            FROM warehouse_zones wz
            JOIN cells c ON wz.id = c.zone_id
            LEFT JOIN stock_balances sb ON c.id = sb.cell_id AND sb.quantity > 0
            LEFT JOIN stock_reservations sr ON c.id = sr.cell_id AND sr.status = 'active'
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

    async def get_categories(self) -> list[dict]:
        rows = await self.conn.fetch("SELECT id, name FROM categories ORDER BY name;")
        return [dict(row) for row in rows]

    async def get_zones(self) -> list[dict]:
        rows = await self.conn.fetch(
            "SELECT id, zone_name, description FROM warehouse_zones ORDER BY zone_name;"
        )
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

    # График 2: Топ-5 востребованных товаров за период (день, месяц, год) + выручка.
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
                COALESCE(SUM(oi.quantity * oi.unit_price), 0) AS revenue
            FROM products p
            JOIN order_items oi ON p.id = oi.product_id
            JOIN orders o ON oi.order_id = o.id
            WHERE o.status = 'paid'
              AND o.created_at >= NOW() - INTERVAL '{sql_interval}'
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
        merged_items: dict[int, int] = {}
        for item in items:
            product_id = int(item["product_id"])
            quantity = int(item["quantity"])
            if quantity <= 0:
                raise ValueError("Количество товара должно быть больше 0")
            merged_items[product_id] = merged_items.get(product_id, 0) + quantity

        if not merged_items:
            raise ValueError("Заказ не содержит товаров")

        product_ids = sorted(merged_items)

        async with self.conn.transaction():
            user_exists = await self.conn.fetchval(
                "SELECT 1 FROM users WHERE id = $1", user_id
            )
            if not user_exists:
                raise ValueError("Пользователь не найден")

            products = await self.conn.fetch(
                "SELECT id, price FROM products WHERE id = ANY($1::int[])",
                product_ids,
            )
            price_map = {row["id"]: row["price"] for row in products}
            missing = [product_id for product_id in product_ids if product_id not in price_map]
            if missing:
                raise ValueError(f"Товар с ID {missing[0]} не найден")

            # 1. Создаем заказ
            order_id = await self.conn.fetchval(
                "INSERT INTO orders (user_id, status) VALUES ($1, 'pending_payment') RETURNING id",
                user_id,
            )

            for product_id in product_ids:
                needed_qty = merged_items[product_id]

                # 2. Записываем в содержимое заказа цену на момент покупки
                await self.conn.execute(
                    """
                    INSERT INTO order_items (order_id, product_id, quantity, unit_price)
                    VALUES ($1, $2, $3, $4)
                    """,
                    order_id, product_id, needed_qty, price_map[product_id],
                )

                # 3. Блокируем строки с остатками товара на стеллажах (защита от Race Condition)
                cells = await self.conn.fetch(
                    """
                    SELECT cell_id, quantity
                    FROM stock_balances
                    WHERE product_id = $1 AND quantity > 0
                    ORDER BY cell_id
                    FOR UPDATE
                    """,
                    product_id,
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
                        """
                        UPDATE stock_balances
                        SET quantity = quantity - $1
                        WHERE product_id = $2 AND cell_id = $3
                        """,
                        take, product_id, cell_id,
                    )

                    # Записываем в журнал резервов
                    await self.conn.execute(
                        """
                        INSERT INTO stock_reservations
                        (order_id, product_id, cell_id, reserved_quantity, expires_at, status)
                        VALUES ($1, $2, $3, $4, NOW() + make_interval(secs => $5), 'active')
                        """,
                        order_id, product_id, cell_id, take, settings.RESERVATION_SECONDS,
                    )
                    needed_qty -= take

                # Если обошли все полки, а товара всё равно не хватило — отменяем всю транзакцию
                if needed_qty > 0:
                    raise ValueError(f"Недостаточно товара с ID {product_id} на складе")

            return order_id

    # Метод для имитации оплаты заказа
    async def pay_order(self, order_id: int) -> bool:
        async with self.conn.transaction():
            status = await self.conn.fetchval(
                "SELECT status FROM orders WHERE id = $1 FOR UPDATE",
                order_id,
            )
            if status != "pending_payment":
                return False

            reservation_state = await self.conn.fetchrow(
                """
                SELECT
                    COUNT(*)::int AS active_count,
                    COUNT(*) FILTER (WHERE expires_at <= NOW())::int AS expired_count
                FROM stock_reservations
                WHERE order_id = $1 AND status = 'active'
                """,
                order_id,
            )
            if not reservation_state or reservation_state["active_count"] == 0:
                return False
            if reservation_state["expired_count"] > 0:
                return False

            # Меняем статус заказа и фиксируем продажу резервов
            await self.conn.execute(
                "UPDATE orders SET status = 'paid' WHERE id = $1", order_id
            )
            await self.conn.execute(
                """
                UPDATE stock_reservations
                SET status = 'committed'
                WHERE order_id = $1 AND status = 'active'
                """,
                order_id,
            )
            return True

    async def cancel_order(self, order_id: int) -> bool:
        async with self.conn.transaction():
            status = await self.conn.fetchval(
                "SELECT status FROM orders WHERE id = $1 FOR UPDATE",
                order_id,
            )
            if status != "pending_payment":
                return False

            # Находим все активные резервы этого заказа
            reservations = await self.conn.fetch(
                """
                SELECT id, product_id, cell_id, reserved_quantity
                FROM stock_reservations
                WHERE order_id = $1 AND status = 'active'
                FOR UPDATE
                """,
                order_id,
            )

            # Возвращаем каждый товар обратно в его ячейку
            for row in reservations:
                await self.conn.execute(
                    """
                    UPDATE stock_balances
                    SET quantity = quantity + $1
                    WHERE product_id = $2 AND cell_id = $3
                    """,
                    row["reserved_quantity"], row["product_id"], row["cell_id"],
                )
                await self.conn.execute(
                    "UPDATE stock_reservations SET status = 'freed' WHERE id = $1",
                    row["id"],
                )

            await self.conn.execute(
                "UPDATE orders SET status = 'cancelled' WHERE id = $1", order_id
            )
            return True

    # Метод для фонового воркера (возврат просроченных резервов)
    async def release_expired_reservations(self) -> int:
        released_orders = 0

        while True:
            async with self.conn.transaction():
                order = await self.conn.fetchrow(
                    """
                    SELECT o.id
                    FROM orders o
                    WHERE o.status = 'pending_payment'
                      AND EXISTS (
                          SELECT 1
                          FROM stock_reservations r
                          WHERE r.order_id = o.id
                            AND r.status = 'active'
                            AND r.expires_at <= NOW()
                      )
                    ORDER BY o.id
                    FOR UPDATE SKIP LOCKED
                    LIMIT 1
                    """
                )
                if not order:
                    break

                expired_rows = await self.conn.fetch(
                    """
                    SELECT id, product_id, cell_id, reserved_quantity
                    FROM stock_reservations
                    WHERE order_id = $1
                      AND status = 'active'
                      AND expires_at <= NOW()
                    FOR UPDATE
                    """,
                    order["id"],
                )

                for row in expired_rows:
                    # 1. Возвращаем товар обратно в ту же ячейку склада
                    await self.conn.execute(
                        """
                        UPDATE stock_balances
                        SET quantity = quantity + $1
                        WHERE product_id = $2 AND cell_id = $3
                        """,
                        row["reserved_quantity"], row["product_id"], row["cell_id"],
                    )

                if expired_rows:
                    # 2. Помечаем резервы как освобожденные
                    reservation_ids = [row["id"] for row in expired_rows]
                    await self.conn.execute(
                        "UPDATE stock_reservations SET status = 'freed' WHERE id = ANY($1::int[])",
                        reservation_ids,
                    )

                # 3. Переводим заказ в статус 'expired'
                await self.conn.execute(
                    "UPDATE orders SET status = 'expired' WHERE id = $1",
                    order["id"],
                )
                released_orders += 1

        return released_orders
