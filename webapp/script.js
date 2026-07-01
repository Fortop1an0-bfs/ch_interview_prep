const CH_URL = "http://localhost:8123/";

const PALETTE = {
  accent: "#6366f1",
  accent2: "#22d3ee",
  accent3: "#f472b6",
  accent4: "#34d399",
  amber: "#fbbf24",
  text: "#e8ecf6",
  textDim: "#8b93a7",
  gridLine: "rgba(255,255,255,0.06)",
};

const CATEGORY_COLORS = ["#6366f1", "#22d3ee", "#f472b6", "#34d399", "#fbbf24", "#a78bfa", "#fb7185"];

Chart.defaults.color = PALETTE.textDim;
Chart.defaults.font.family = "Segoe UI, Inter, system-ui, sans-serif";
Chart.defaults.font.size = 12;

// Draws a dashed vertical crosshair at the hovered point, so the value is
// readable while sweeping the mouse across the line without needing to
// land exactly on a data point.
const crosshairPlugin = {
  id: "crosshair",
  afterDraw(chart) {
    const active = chart.tooltip?._active;
    if (!active || !active.length) return;
    const { ctx, chartArea } = chart;
    const x = active[0].element.x;
    ctx.save();
    ctx.beginPath();
    ctx.setLineDash([4, 4]);
    ctx.moveTo(x, chartArea.top);
    ctx.lineTo(x, chartArea.bottom);
    ctx.lineWidth = 1;
    ctx.strokeStyle = "rgba(255,255,255,0.25)";
    ctx.stroke();
    ctx.restore();
  },
};

const state = {
  allCategories: [],
  allCountries: [],
  allStatuses: [],
  categories: new Set(),
  countries: new Set(),
  statuses: new Set(),
};

async function chQuery(sql) {
  const url = `${CH_URL}?add_http_cors_header=1&query=${encodeURIComponent(sql + " FORMAT JSON")}`;
  const res = await fetch(url);
  if (!res.ok) throw new Error(`ClickHouse ${res.status}: ${await res.text()}`);
  const json = await res.json();
  return json.data;
}

function fmtMoney(n) {
  return "$" + Number(n).toLocaleString("en-US", { maximumFractionDigits: 0 });
}

function fmtInt(n) {
  return Number(n).toLocaleString("en-US");
}

function setStatus(ok, msg) {
  const el = document.getElementById("status");
  el.textContent = msg;
  el.className = "status " + (ok ? "ok" : "err");
}

function quoteList(values) {
  return values.map((v) => `'${String(v).replace(/'/g, "''")}'`).join(", ");
}

function buildWhere() {
  const conditions = [];
  const from = document.getElementById("filter-date-from").value;
  const to = document.getElementById("filter-date-to").value;
  if (from) conditions.push(`order_date >= '${from} 00:00:00'`);
  if (to) conditions.push(`order_date <= '${to} 23:59:59'`);

  const groups = [
    ["product_category", state.categories, state.allCategories],
    ["country", state.countries, state.allCountries],
    ["status", state.statuses, state.allStatuses],
  ];
  for (const [column, selected, all] of groups) {
    if (selected.size === 0) {
      conditions.push("1 = 0");
    } else if (selected.size < all.length) {
      conditions.push(`${column} IN (${quoteList([...selected])})`);
    }
  }
  return conditions.length ? "WHERE " + conditions.join(" AND ") : "";
}

function renderChips(containerId, values, selectedSet) {
  const container = document.getElementById(containerId);
  container.innerHTML = "";
  values.forEach((v) => {
    const chip = document.createElement("button");
    chip.type = "button";
    chip.className = "chip" + (selectedSet.has(v) ? " active" : "");
    chip.textContent = v;
    chip.addEventListener("click", () => {
      if (selectedSet.has(v)) selectedSet.delete(v);
      else selectedSet.add(v);
      chip.classList.toggle("active");
      loadDashboard();
    });
    container.appendChild(chip);
  });
}

async function loadFilterOptions() {
  const [categories, countries, statuses, range] = await Promise.all([
    chQuery(`SELECT DISTINCT product_category FROM analytics.orders_clean ORDER BY product_category`),
    chQuery(`SELECT DISTINCT country FROM analytics.orders_clean ORDER BY country`),
    chQuery(`SELECT DISTINCT status FROM analytics.orders_clean ORDER BY status`),
    chQuery(`SELECT min(toDate(order_date)) AS min_day, max(toDate(order_date)) AS max_day FROM analytics.orders_clean`),
  ]);

  state.allCategories = categories.map((r) => r.product_category);
  state.allCountries = countries.map((r) => r.country);
  state.allStatuses = statuses.map((r) => r.status);
  state.categories = new Set(state.allCategories);
  state.countries = new Set(state.allCountries);
  state.statuses = new Set(state.allStatuses);

  document.getElementById("filter-date-from").value = range[0].min_day;
  document.getElementById("filter-date-to").value = range[0].max_day;

  renderChips("chips-category", state.allCategories, state.categories);
  renderChips("chips-country", state.allCountries, state.countries);
  renderChips("chips-status", state.allStatuses, state.statuses);
}

function resetFilters() {
  document.getElementById("filter-date-from").value = "";
  document.getElementById("filter-date-to").value = "";
  state.categories = new Set(state.allCategories);
  state.countries = new Set(state.allCountries);
  state.statuses = new Set(state.allStatuses);
  renderChips("chips-category", state.allCategories, state.categories);
  renderChips("chips-country", state.allCountries, state.countries);
  renderChips("chips-status", state.allStatuses, state.statuses);
  loadDashboard();
}

let charts = {};

function upsertChart(id, config) {
  if (charts[id]) charts[id].destroy();
  const ctx = document.getElementById(id).getContext("2d");
  charts[id] = new Chart(ctx, config);
}

async function loadDashboard() {
  setStatus(true, "загрузка данных…");
  try {
    const where = buildWhere();
    const [totals, byDay, byCategory, byStatus, byCountry] = await Promise.all([
      chQuery(`
        SELECT count() AS orders, sum(revenue) AS revenue, uniqExact(country) AS countries
        FROM analytics.orders_clean ${where}
      `),
      chQuery(`
        SELECT toDate(order_date) AS day, sum(revenue) AS revenue
        FROM analytics.orders_clean ${where} GROUP BY day ORDER BY day
      `),
      chQuery(`
        SELECT product_category, sum(revenue) AS revenue
        FROM analytics.orders_clean ${where} GROUP BY product_category ORDER BY revenue DESC
      `),
      chQuery(`
        SELECT status, count() AS orders
        FROM analytics.orders_clean ${where} GROUP BY status ORDER BY orders DESC
      `),
      chQuery(`
        SELECT country, sum(revenue) AS revenue
        FROM analytics.orders_clean ${where} GROUP BY country ORDER BY revenue DESC LIMIT 10
      `),
    ]);

    const t = totals[0];
    document.getElementById("stat-revenue").textContent = fmtMoney(t.revenue || 0);
    document.getElementById("stat-orders").textContent = fmtInt(t.orders || 0);
    document.getElementById("stat-aov").textContent = t.orders > 0 ? fmtMoney(t.revenue / t.orders) : "$0";
    document.getElementById("stat-countries").textContent = fmtInt(t.countries || 0);

    const dayCtx = document.getElementById("chart-revenue-day").getContext("2d");
    const gradient = dayCtx.createLinearGradient(0, 0, 0, 280);
    gradient.addColorStop(0, "rgba(99, 102, 241, 0.45)");
    gradient.addColorStop(1, "rgba(99, 102, 241, 0)");

    upsertChart("chart-revenue-day", {
      type: "line",
      plugins: [crosshairPlugin],
      data: {
        labels: byDay.map((r) => r.day),
        datasets: [
          {
            label: "Выручка",
            data: byDay.map((r) => Number(r.revenue)),
            borderColor: PALETTE.accent2,
            backgroundColor: gradient,
            fill: true,
            tension: 0.35,
            borderWidth: 2,
            pointRadius: 0,
            pointHitRadius: 12,
            pointHoverRadius: 5,
            pointHoverBackgroundColor: PALETTE.accent2,
            pointHoverBorderColor: "#0b0f19",
            pointHoverBorderWidth: 2,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: "index", intersect: false },
        hover: { mode: "index", intersect: false },
        plugins: {
          legend: { display: false },
          tooltip: {
            backgroundColor: "rgba(15,21,38,0.95)",
            borderColor: "rgba(255,255,255,0.12)",
            borderWidth: 1,
            padding: 10,
            displayColors: false,
            titleFont: { weight: "600" },
            callbacks: {
              title: (items) => items[0].label,
              label: (item) => "Выручка: " + fmtMoney(item.parsed.y),
            },
          },
        },
        scales: {
          x: { grid: { display: false }, ticks: { maxTicksLimit: 10 } },
          y: { grid: { color: PALETTE.gridLine }, ticks: { callback: (v) => fmtMoney(v) } },
        },
      },
    });

    upsertChart("chart-category", {
      type: "bar",
      data: {
        labels: byCategory.map((r) => r.product_category),
        datasets: [
          {
            label: "Выручка",
            data: byCategory.map((r) => Number(r.revenue)),
            backgroundColor: CATEGORY_COLORS,
            borderRadius: 6,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { display: false },
          tooltip: { callbacks: { label: (item) => fmtMoney(item.parsed.y) } },
        },
        scales: {
          x: { grid: { display: false } },
          y: { grid: { color: PALETTE.gridLine }, ticks: { callback: (v) => fmtMoney(v) } },
        },
      },
    });

    upsertChart("chart-status", {
      type: "doughnut",
      data: {
        labels: byStatus.map((r) => r.status),
        datasets: [
          {
            data: byStatus.map((r) => Number(r.orders)),
            backgroundColor: CATEGORY_COLORS,
            borderColor: "#0b0f19",
            borderWidth: 3,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        cutout: "65%",
        plugins: {
          legend: { position: "bottom", labels: { boxWidth: 10, padding: 14 } },
          tooltip: { callbacks: { label: (item) => `${item.label}: ${fmtInt(item.parsed)}` } },
        },
      },
    });

    upsertChart("chart-country", {
      type: "bar",
      data: {
        labels: byCountry.map((r) => r.country),
        datasets: [
          {
            label: "Выручка",
            data: byCountry.map((r) => Number(r.revenue)),
            backgroundColor: PALETTE.accent3,
            borderRadius: 6,
          },
        ],
      },
      options: {
        indexAxis: "y",
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { display: false },
          tooltip: { callbacks: { label: (item) => fmtMoney(item.parsed.x) } },
        },
        scales: {
          x: { grid: { color: PALETTE.gridLine }, ticks: { callback: (v) => fmtMoney(v) } },
          y: { grid: { display: false } },
        },
      },
    });

    setStatus(true, "подключено · " + new Date().toLocaleTimeString("ru-RU"));
  } catch (err) {
    console.error(err);
    setStatus(false, "ошибка: " + err.message);
  }
}

async function init() {
  setStatus(true, "загрузка фильтров…");
  try {
    await loadFilterOptions();
  } catch (err) {
    console.error(err);
    setStatus(false, "ошибка: " + err.message);
    return;
  }
  loadDashboard();
}

document.getElementById("refresh").addEventListener("click", loadDashboard);
document.getElementById("reset-filters").addEventListener("click", resetFilters);
document.getElementById("filter-date-from").addEventListener("change", loadDashboard);
document.getElementById("filter-date-to").addEventListener("change", loadDashboard);

init();
