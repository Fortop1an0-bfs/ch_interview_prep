# Тренировочное тестовое задание: Data Engineer (ClickHouse)

Имитация типового тестового задания на собеседование дата-инженера:
репозиторий с `docker-compose`, ClickHouse и "грязным" файлом с данными,
который нужно очистить и завести в БД, а затем построить визуализацию.

## Условие (сформулировано в стиле реального тестового)

1. В `docker-compose.yml` поднимается ClickHouse и Grafana.
2. В `data/orders_raw.csv` лежит выгрузка заказов интернет-магазина —
   в ней есть проблемы качества данных (дубли, пропуски, разные форматы
   дат, опечатки в категориях, выбросы, отрицательные значения и т.п.).
3. Нужно: поднять окружение, изучить сырые данные, написать пайплайн
   очистки, загрузить чистые данные в ClickHouse, построить 2-4 графика/
   дашборд с ключевыми метриками (выручка, количество заказов, разбивка
   по категориям/странам/статусам заказа).
4. Плюсом — обосновать решения по каждой проблеме в данных (что и почему
   сделано: drop, impute, нормализация и т.д.).

## Структура

```
ch_interview_prep/
├── docker-compose.yml          # ClickHouse + Grafana
├── clickhouse/init.sql         # схемы orders_raw / orders_clean
├── data/
│   ├── orders_raw.csv          # исходный "грязный" датасет (сгенерирован)
│   └── orders_clean.csv        # результат работы скрипта очистки
└── scripts/
    ├── generate_dirty_data.py  # генератор датасета (для повторной тренировки)
    └── clean_and_load.py       # очистка pandas + загрузка в ClickHouse
```

## Шаги запуска

### 1. Поднять окружение

```bash
cd ch_interview_prep
docker compose up -d
```

Проверить, что ClickHouse отвечает:

```bash
curl http://localhost:8123/ping
```

Если хотите зайти в консоль ClickHouse:

```bash
docker exec -it ch_interview_clickhouse clickhouse-client
```

### 2. Изучить сырые данные

```bash
head -20 data/orders_raw.csv
```

Посмотрите на: `order_date` (разные форматы), `product_category`
(регистр/пробелы/опечатки), `quantity` и `unit_price` (пропуски,
отрицательные значения, выбросы), `country`/`payment_method`/`status`
(несогласованные значения).

Также можно сначала загрузить raw как есть (все поля String) в
`analytics.orders_raw` — это отдельная таблица в `init.sql`, специально
без типизации, чтобы ничего не терялось при загрузке.

### 3. Запустить очистку и загрузку

```bash
pip install pandas clickhouse-connect --break-system-packages
python3 scripts/clean_and_load.py
```

Скрипт:
- читает `data/orders_raw.csv`;
- чистит данные (см. комментарии в коде — там расписано "что и почему");
- сохраняет `data/orders_clean.csv` для проверки глазами;
- заливает чистый датасет в `analytics.orders_clean` через HTTP-порт 8123.

Проверить результат в ClickHouse:

```sql
SELECT count() FROM analytics.orders_clean;
SELECT product_category, count(), sum(revenue) AS revenue
FROM analytics.orders_clean
GROUP BY product_category
ORDER BY revenue DESC;
```

### 4. Визуализация в Grafana

1. Открыть http://localhost:3000 (admin / admin, попросит сменить пароль
   — можно пропустить).
2. Connections → Data sources → Add data source → **ClickHouse**
   (плагин `grafana-clickhouse-datasource` уже установлен через
   `GF_INSTALL_PLUGINS` в docker-compose).
3. Настройки подключения:
   - Server address: `clickhouse` (имя сервиса в docker-compose, не `localhost`)
   - Port: `9000` (native) или `8123` (HTTP) — в плагине выбирается протокол
   - Database: `analytics`
   - User: `default`, без пароля
4. Save & Test — должно быть "Data source is working".
5. Создать дашборд (New → Dashboard → Add visualization → выбрать наш
   ClickHouse datasource), примеры панелей:
   - **Time series**: выручка по дням —
     `SELECT toDate(order_date) AS day, sum(revenue) AS revenue FROM analytics.orders_clean GROUP BY day ORDER BY day`
   - **Bar chart**: выручка по категориям —
     `SELECT product_category, sum(revenue) AS revenue FROM analytics.orders_clean GROUP BY product_category ORDER BY revenue DESC`
   - **Pie/Bar**: заказы по статусам —
     `SELECT status, count() AS orders FROM analytics.orders_clean GROUP BY status`
   - **Stat**: общее число заказов и общая выручка —
     `SELECT count() AS orders, sum(revenue) AS revenue FROM analytics.orders_clean`
   - **Table/Bar**: топ стран по выручке —
     `SELECT country, sum(revenue) AS revenue FROM analytics.orders_clean GROUP BY country ORDER BY revenue DESC LIMIT 10`

### 5. Что рассказать на защите решения

- Какие проблемы в данных нашли и как их классифицировали (структурные /
  семантические / выбросы / дубли).
- Почему выбрали конкретную стратегию для каждой (drop vs impute vs
  нормализация через справочник) — это обычно интереснее интервьюеру,
  чем сам факт, что скрипт запустился.
- Какие допущения сделали неявно (например: неразличимость dd/mm vs
  mm/dd в датах, отрицательное количество = ошибка ввода, а не возврат
  товара).
- Как бы обрабатывали такой пайплайн на реальных объёмах (батчами? стрим?
  Materialized View в ClickHouse на инкрементальную агрегацию?).

## Если хочется сложнее (доп. тренировка)

- Заменить `ReplacingMergeTree` на `AggregatingMergeTree` с
  `SimpleAggregateFunction` для агрегатов "на лету".
- Добавить `MATERIALIZED VIEW`, которая сразу считает дневные агрегаты
  из `orders_clean` в отдельную таблицу — типичный вопрос про
  производительность дашбордов на больших таблицах.
- Пересобрать `generate_dirty_data.py` с другими параметрами
  (`N_ROWS`, вероятности инъекций) и прогнать очистку заново, чтобы
  проверить, что пайплайн не захардкожен под конкретные значения.
