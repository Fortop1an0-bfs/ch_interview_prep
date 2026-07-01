-- Выполняется автоматически при первом старте контейнера ClickHouse.

CREATE DATABASE IF NOT EXISTS analytics;

-- "Сырая" таблица: всё как есть (строки почти везде, чтобы не терять данные при загрузке)
CREATE TABLE IF NOT EXISTS analytics.orders_raw
(
    order_id         String,
    customer_id      String,
    order_date       String,
    product_category String,
    product_name     String,
    quantity         String,
    unit_price       String,
    currency         String,
    country          String,
    payment_method    String,
    status           String,
    _loaded_at       DateTime DEFAULT now()
)
ENGINE = MergeTree
ORDER BY order_id;

-- "Чистая" таблица: нормализованные типы и значения.
-- ReplacingMergeTree по order_id + версия по _loaded_at решает проблему
-- конфликтующих дублей (тот же order_id, разные данные -> берём последнюю версию).
CREATE TABLE IF NOT EXISTS analytics.orders_clean
(
    order_id         UInt32,
    customer_id      String,
    order_date       DateTime,
    product_category LowCardinality(String),
    product_name     String,
    quantity         Int32,
    unit_price       Decimal(10, 2),
    currency         LowCardinality(String),
    country          LowCardinality(String),
    payment_method   LowCardinality(String),
    status           LowCardinality(String),
    revenue          Decimal(12, 2) MATERIALIZED quantity * unit_price,
    _loaded_at       DateTime DEFAULT now()
)
ENGINE = ReplacingMergeTree(_loaded_at)
ORDER BY order_id;
