"""
Генератор "грязного" датасета для тренировки тестового задания дата-инженера.

Идея: имитировать выгрузку заказов интернет-магазина с типичными
проблемами качества данных, которые нужно найти и исправить перед
загрузкой в ClickHouse и визуализацией.

Запуск:
    python3 generate_dirty_data.py
Результат:
    ../data/orders_raw.csv
"""
import csv
import random
from datetime import datetime, timedelta
from pathlib import Path

random.seed(42)

OUT_PATH = Path(__file__).resolve().parent.parent / "data" / "orders_raw.csv"

CATEGORIES_CLEAN = ["Electronics", "Clothing", "Home & Garden", "Toys", "Books", "Sports"]
# варианты с "грязью": регистр, пробелы, опечатки
CATEGORIES_DIRTY = [
    "Electronics", "electronics", " Electronics ", "ELECTRONICS", "Elektronics",
    "Clothing", "clothing ", "CLOTHING", "Clothes",
    "Home & Garden", "home & garden", "Home and Garden",
    "Toys", " toys", "TOYS",
    "Books", "books", "Book",
    "Sports", "sports ", "SPORTS", "Sport",
]

COUNTRIES_DIRTY = [
    "Russia", "RU", "russia", "RUSSIAN FEDERATION", "Россия",  # намеренная кириллица/латиница вперемешку
    "USA", "US", "United States", "usa",
    "Germany", "DE", "germany",
    "", "N/A", "unknown",
]

PAYMENT_METHODS_DIRTY = [
    "card", "Card", "CARD", "credit_card", "Credit Card",
    "cash", "Cash", "CASH",
    "paypal", "PayPal", "", "N/A", "unknown", None,
]

STATUS_DIRTY = [
    "delivered", "Delivered", "DELIVERED", "deliverd",  # опечатка
    "cancelled", "Cancelled", "canceled",
    "processing", "Processing", "in progress",
    "", None,
]

DATE_FORMATS = [
    lambda d: d.strftime("%Y-%m-%d"),
    lambda d: d.strftime("%Y-%m-%dT%H:%M:%S"),
    lambda d: d.strftime("%d/%m/%Y"),
    lambda d: d.strftime("%m/%d/%Y"),
    lambda d: d.strftime("%d.%m.%Y %H:%M"),
]

PRODUCT_NAMES = {
    "Electronics": ["Wireless Mouse", "USB-C Cable", "Bluetooth Speaker", "Power Bank 10000mAh", "HDMI Adapter"],
    "Clothing": ["Cotton T-Shirt", "Denim Jacket", "Running Shoes", "Wool Scarf", "Leather Belt"],
    "Home & Garden": ["Ceramic Mug Set", "Garden Hose 15m", "LED Desk Lamp", "Throw Pillow", "Plant Pot"],
    "Toys": ["Building Blocks Set", "RC Car", "Puzzle 1000pcs", "Plush Bear", "Board Game"],
    "Books": ["Python Crash Course", "Atomic Habits", "Sapiens", "Clean Code", "1984"],
    "Sports": ["Yoga Mat", "Dumbbell 5kg", "Football", "Tennis Racket", "Cycling Gloves"],
}

N_ROWS = 4000
START_DATE = datetime(2024, 1, 1)
END_DATE = datetime(2024, 12, 31)


def random_date():
    delta = END_DATE - START_DATE
    d = START_DATE + timedelta(seconds=random.randint(0, int(delta.total_seconds())))
    fmt = random.choice(DATE_FORMATS)
    return fmt(d)


def make_row(order_id, force_duplicate_of=None):
    clean_cat = random.choice(CATEGORIES_CLEAN)
    product = random.choice(PRODUCT_NAMES[clean_cat])

    quantity = random.randint(1, 5)
    unit_price = round(random.uniform(5, 300), 2)

    row = {
        "order_id": order_id,
        "customer_id": f"C{random.randint(1000, 1999)}",
        "order_date": random_date(),
        "product_category": random.choice(CATEGORIES_DIRTY) if random.random() < 0.6 else clean_cat,
        "product_name": product,
        "quantity": quantity,
        "unit_price": unit_price,
        "currency": random.choice(["USD", "usd", "RUB", "EUR", "", "eur"]),
        "country": random.choice(COUNTRIES_DIRTY),
        "payment_method": random.choice(PAYMENT_METHODS_DIRTY),
        "status": random.choice(STATUS_DIRTY),
    }

    # --- инъекции проблем качества данных ---
    r = random.random()
    if r < 0.05:
        row["quantity"] = -row["quantity"]  # отрицательное количество (возврат? ошибка?)
    elif r < 0.08:
        row["quantity"] = 9999  # явный выброс
    elif r < 0.11:
        row["quantity"] = ""  # пропуск

    r2 = random.random()
    if r2 < 0.04:
        row["unit_price"] = -row["unit_price"]
    elif r2 < 0.07:
        row["unit_price"] = f"${row['unit_price']}"  # цена строкой с символом валюты
    elif r2 < 0.10:
        row["unit_price"] = ""

    if random.random() < 0.05:
        row["customer_id"] = ""  # гостевой заказ без id
    if random.random() < 0.03:
        row["customer_id"] = "guest"

    return row


def main():
    rows = []
    for i in range(1, N_ROWS + 1):
        rows.append(make_row(order_id=i))

    # добавляем точные дубликаты (одна и та же строка встречается дважды)
    dup_sample = random.sample(rows, k=int(N_ROWS * 0.03))
    rows.extend([dict(r) for r in dup_sample])

    # добавляем "конфликтующие" дубли: тот же order_id, но другие значения
    # (типичная ситуация update-события в источнике -> нужен ReplacingMergeTree/argMax)
    conflict_sample = random.sample(rows[:N_ROWS], k=int(N_ROWS * 0.02))
    for r in conflict_sample:
        new_row = dict(r)
        new_row["status"] = "delivered"
        new_row["quantity"] = r["quantity"] if isinstance(r["quantity"], int) else 1
        rows.append(new_row)

    # несколько полностью пустых/битых строк
    for _ in range(5):
        rows.append({k: "" for k in rows[0].keys()})

    random.shuffle(rows)

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_PATH, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    print(f"Written {len(rows)} rows to {OUT_PATH}")


if __name__ == "__main__":
    main()
