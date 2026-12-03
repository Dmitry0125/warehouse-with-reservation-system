-- Скрипт создания 9 таблиц

CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- 1. Пользователи (Покупатели интернет-магазина)
CREATE TABLE users (
    id SERIAL PRIMARY KEY,
    username VARCHAR(50) NOT NULL,
    email VARCHAR(100) UNIQUE NOT NULL,
    phone VARCHAR(20) UNIQUE NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 2. Категории товаров
CREATE TABLE categories (
    id SERIAL PRIMARY KEY,
    name VARCHAR(100) NOT NULL UNIQUE
);

-- 3. Справочник товаров
CREATE TABLE products (
    id SERIAL PRIMARY KEY,
    category_id INT REFERENCES categories(id) ON DELETE SET NULL,
    sku VARCHAR(50) UNIQUE NOT NULL, -- Штрихкод/Артикул
    name VARCHAR(255) NOT NULL,
    price NUMERIC(10, 2) NOT NULL CHECK (price >= 0),
    description TEXT,
    image_url TEXT,
    proteins NUMERIC(5, 1) NOT NULL DEFAULT 0 CHECK (proteins >= 0),
    fats NUMERIC(5, 1) NOT NULL DEFAULT 0 CHECK (fats >= 0),
    carbs NUMERIC(5, 1) NOT NULL DEFAULT 0 CHECK (carbs >= 0)
);

-- 4. Зоны склада (Адресное хранение)
CREATE TABLE warehouse_zones (
    id SERIAL PRIMARY KEY,
    zone_name VARCHAR(10) NOT NULL UNIQUE, -- А, Б, В
    description TEXT
);

-- 5. Конкретные ячейки на стеллажах
CREATE TABLE cells (
    id SERIAL PRIMARY KEY,
    zone_id INT NOT NULL REFERENCES warehouse_zones(id) ON DELETE CASCADE,
    cell_code VARCHAR(50) UNIQUE NOT NULL -- Например: А-12-3
);

-- 6. Фактические остатки товаров в ячейках склада
CREATE TABLE stock_balances (
    product_id INT NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    cell_id INT NOT NULL REFERENCES cells(id) ON DELETE CASCADE,
    quantity INT NOT NULL CHECK (quantity >= 0),
    PRIMARY KEY (product_id, cell_id)
);

-- 7. Заказы (Привязаны к пользователю)
CREATE TABLE orders (
    id SERIAL PRIMARY KEY,
    user_id INT NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    status VARCHAR(50) NOT NULL DEFAULT 'pending_payment'
        CHECK (status IN ('pending_payment', 'paid', 'expired', 'cancelled')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 8. Содержимое заказа (Что именно хочет купить).
CREATE TABLE order_items (
    id SERIAL PRIMARY KEY,
    order_id INT NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    product_id INT NOT NULL REFERENCES products(id) ON DELETE RESTRICT,
    quantity INT NOT NULL CHECK (quantity > 0),
    unit_price NUMERIC(10, 2) NOT NULL CHECK (unit_price >= 0),
    UNIQUE (order_id, product_id)
);

-- 9. Журнал активных резервов под ячейки
CREATE TABLE stock_reservations (
    id SERIAL PRIMARY KEY,
    order_id INT NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    product_id INT NOT NULL REFERENCES products(id) ON DELETE RESTRICT,
    cell_id INT NOT NULL REFERENCES cells(id) ON DELETE CASCADE,
    reserved_quantity INT NOT NULL CHECK (reserved_quantity > 0),
    expires_at TIMESTAMPTZ NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'committed', 'freed'))
);

CREATE INDEX idx_products_category_id ON products(category_id);
CREATE INDEX idx_cells_zone_id ON cells(zone_id);
CREATE INDEX idx_stock_balances_cell_id ON stock_balances(cell_id);
CREATE INDEX idx_order_items_order_id ON order_items(order_id);
CREATE INDEX idx_orders_status_created_at ON orders(status, created_at DESC);
CREATE INDEX idx_orders_user_id_created_at ON orders(user_id, created_at DESC);
CREATE INDEX idx_stock_reservations_order_status ON stock_reservations(order_id, status);
CREATE INDEX idx_stock_reservations_active_expires
    ON stock_reservations(status, expires_at) WHERE status = 'active';
CREATE INDEX idx_products_name_trgm ON products USING gin (name gin_trgm_ops);
CREATE INDEX idx_products_sku_trgm ON products USING gin (sku gin_trgm_ops);
