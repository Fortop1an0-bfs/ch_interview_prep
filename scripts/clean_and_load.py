"""
Очистка "грязного" датасета заказов и загрузка в ClickHouse.

Логика специально написана явно и с комментариями, "почему так" —
на собеседовании обычно важнее объяснить решение, чем сам код.

Запуск:
    pip install pandas clickhouse-connect --break-system-packages
    python3 clean_and_load.py
"""
import re
import sys
from pathlib import Path

import pandas as pd

RAW_PATH = Path(__file__).resolve().parent.parent / "data" / "orders_raw.csv"
CLEAN_PATH = Path(__file__).resolve().parent.parent / "data" / "orders_clean.csv"

CH_HOST = "localhost"
CH_PORT = 8123
CH_DATABASE = "analytics"

# --- справочники нормализации категориальных полей ---
CATEGORY_MAP = {
    "electronics": "Electronics", "elektronics": "Electronics",
    "clothing": "Clothing", "clothes": "Clothing",
    "home & garden": "Home & Garden", "home and garden": "Home & Garden",
    "toys": "Toys",
    "books": "Books", "book": "Books",
    "sports": "Sports", "sport": "Sports",
}

COUNTRY_MAP = {
    "russia": "Russia", "ru": "Russia", "russian federation": "Russia", "россия": "Russia",
    "usa": "USA", "us": "USA", "united states": "USA",
    "germany": "Germany", "de": "Germany",
}

PAYMENT_MAP = {
    "card": "Card", "credit_card": "Card", "credit card": "Card",
    "cash": "Cash",
    "paypal": "PayPal",
}

STATUS_MAP = {
    "delivered": "Delivered", "deliverd": "Delivered",
    "cancelled": "Cancelled", "canceled": "Cancelled",
    "processing": "Processing", "in progress": "Processing",
}


def normalize_categorical(value, mapping, default="Unknown"):
    if value is None:
        return default
    key = str(value).strip().lower()
    if key in ("", "n/a", "na", "unknown", "none", "nan"):
        return default
    return mapping.get(key, str(value).strip().title())


def parse_date(value):
    """
    Даты приходят в 5 разных форматах (ISO, ISO с временем, dd/mm/yyyy,
    mm/dd/yyyy, dd.mm.yyyy HH:MM). format='mixed' с dayfirst=True разбирает
    большинство случаев, НО dd/mm и mm/dd в принципе неразличимы для дат
    вида 01/05/2024 без доп. контекста источника — это стоит явно
    проговорить на собеседовании как известное допущение/ограничение.
    """
    return pd.to_datetime(value, errors="coerce", format="mixed", dayfirst=True)


def parse_price(value):
    if pd.isna(value) or value == "":
        return None
    s = str(value).replace("$", "").replace(",", "").strip()
    try:
        return float(s)
    except ValueError:
        return None


def clean(df: pd.DataFrame) -> pd.DataFrame:
    before = len(df)

    # 1. убираем полностью пустые строки
    df = df.dropna(how="all")
    df = df[df["order_id"].astype(str).str.strip() != ""]

    # 2. точные дубликаты строк — просто убираем
    df = df.drop_duplicates()

    # 3. order_id -> число, строки с нечисловым id выбрасываем
    df["order_id"] = pd.to_numeric(df["order_id"], errors="coerce")
    df = df.dropna(subset=["order_id"])
    df["order_id"] = df["order_id"].astype(int)

    # 4. конфликтующие дубли по order_id (разные значения в других полях) —
    #    берём последнюю запись. В реальном источнике для этого также
    #    пригодится ReplacingMergeTree с версией по времени загрузки.
    df = df.drop_duplicates(subset=["order_id"], keep="last")

    # 5. даты
    df["order_date"] = df["order_date"].apply(parse_date)
    df = df.dropna(subset=["order_date"])

    # 6. категориальные поля -> нормализация регистра/пробелов/опечаток
    df["product_category"] = df["product_category"].apply(
        lambda v: normalize_categorical(v, CATEGORY_MAP)
    )
    df["country"] = df["country"].apply(lambda v: normalize_categorical(v, COUNTRY_MAP))
    df["payment_method"] = df["payment_method"].apply(lambda v: normalize_categorical(v, PAYMENT_MAP))
    df["status"] = df["status"].apply(lambda v: normalize_categorical(v, STATUS_MAP))
    df["currency"] = df["currency"].apply(
        lambda v: str(v).strip().upper() if str(v).strip() else "USD"
    )

    # 7. customer_id: пустых/гостевых помечаем явно, а не оставляем NaN
    df["customer_id"] = df["customer_id"].replace("", "GUEST").fillna("GUEST")
    df["customer_id"] = df["customer_id"].apply(lambda v: "GUEST" if str(v).lower() == "guest" else v)

    # 8. quantity: приводим к числу, убираем пропуски/выбросы
    df["quantity"] = pd.to_numeric(df["quantity"], errors="coerce")
    df = df.dropna(subset=["quantity"])
    df["quantity"] = df["quantity"].astype(int)
    # отрицательное количество считаем ошибкой ввода -> берём модуль
    df["quantity"] = df["quantity"].abs()
    # явные выбросы (например, 9999) отсекаем по разумной верхней границе
    df = df[df["quantity"] <= 50]

    # 9. unit_price: убираем символы валют, приводим к float, чистим пропуски/отрицательные
    df["unit_price"] = df["unit_price"].apply(parse_price)
    df = df.dropna(subset=["unit_price"])
    df["unit_price"] = df["unit_price"].abs()

    after = len(df)
    print(f"Очистка: {before} -> {after} строк (отброшено {before - after})")
    return df.reset_index(drop=True)


def load_to_clickhouse(df: pd.DataFrame):
    try:
        import clickhouse_connect
    except ImportError:
        print("clickhouse-connect не установлен — пропускаю загрузку в БД "
              "(pip install clickhouse-connect --break-system-packages)")
        return

    try:
        client = clickhouse_connect.get_client(host=CH_HOST, port=CH_PORT, database=CH_DATABASE)
        client.insert_df("orders_clean", df)
        print(f"Загружено в ClickHouse: analytics.orders_clean, {len(df)} строк")
    except Exception as e:
        print(f"Не удалось подключиться к ClickHouse ({e}). "
              f"Проверьте, что docker compose up выполнен и порт 8123 доступен.")


def main():
    raw = pd.read_csv(RAW_PATH, dtype=str, keep_default_na=False)
    print(f"Прочитано сырых строк: {len(raw)}")

    cleaned = clean(raw)
    cleaned.to_csv(CLEAN_PATH, index=False)
    print(f"Чистый датасет сохранён: {CLEAN_PATH}")

    load_to_clickhouse(cleaned)


if __name__ == "__main__":
    sys.exit(main())
