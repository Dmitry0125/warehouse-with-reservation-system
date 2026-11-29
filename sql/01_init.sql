-- Скрипт создания 9 таблиц

-- 1. Пользователи (Покупатели интернет-магазина)
CREATE TABLE users (
    id SERIAL PRIMARY KEY,
    username VARCHAR(50) NOT NULL,
    email VARCHAR(100) UNIQUE NOT NULL,
    phone VARCHAR(20) UNIQUE NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 2. Категории товаров
CREATE TABLE categories (
    id SERIAL PRIMARY KEY,
    name VARCHAR(100) NOT NULL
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
    proteins NUMERIC(5, 1) DEFAULT 0,
    fats NUMERIC(5, 1) DEFAULT 0,
    carbs NUMERIC(5, 1) DEFAULT 0
);

-- 4. Зоны склада (Адресное хранение)
CREATE TABLE warehouse_zones (
    id SERIAL PRIMARY KEY,
    zone_name VARCHAR(10) NOT NULL, -- А, Б, В
    description TEXT
);

-- 5. Конкретные ячейки на стеллажах
CREATE TABLE cells (
    id SERIAL PRIMARY KEY,
    zone_id INT REFERENCES warehouse_zones(id) ON DELETE CASCADE,
    cell_code VARCHAR(50) UNIQUE NOT NULL -- Например: А-12-3
);

-- 6. Фактические остатки товаров в ячейках склада
CREATE TABLE stock_balances (
    product_id INT REFERENCES products(id) ON DELETE CASCADE,
    cell_id INT REFERENCES cells(id) ON DELETE CASCADE,
    quantity INT NOT NULL CHECK (quantity >= 0),
    PRIMARY KEY (product_id, cell_id)
);

-- 7. Заказы (Привязаны к пользователю)
CREATE TABLE orders (
    id SERIAL PRIMARY KEY,
    user_id INT REFERENCES users(id) ON DELETE CASCADE, -- КТО купил
    status VARCHAR(50) NOT NULL DEFAULT 'pending_payment', -- pending_payment, paid, expired, cancelled : ожидает оплаты, оплачено, срок действия истек, отменено
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 8. Содержимое заказа (Что именно хочет купить)
CREATE TABLE order_items (
    id SERIAL PRIMARY KEY,
    order_id INT REFERENCES orders(id) ON DELETE CASCADE,
    product_id INT REFERENCES products(id) ON DELETE CASCADE,
    quantity INT NOT NULL CHECK (quantity > 0)
);

-- 9. Журнал активных резервов под ячейки (Бронь на 15 минут)
CREATE TABLE stock_reservations (
    id SERIAL PRIMARY KEY,
    order_id INT REFERENCES orders(id) ON DELETE CASCADE,
    product_id INT REFERENCES products(id) ON DELETE CASCADE,
    cell_id INT REFERENCES cells(id) ON DELETE CASCADE, -- ИЗ КАКОЙ ячейки забронировано
    reserved_quantity INT NOT NULL CHECK (reserved_quantity > 0),
    expires_at TIMESTAMP NOT NULL, -- Время сгорания резерва
    status VARCHAR(50) DEFAULT 'active' -- active, released, freed
);
