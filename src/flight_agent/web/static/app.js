/* Interactive Dashboard Logic for IND <-> PHL Airline Ticket Price Agent */

const state = {
  analytics: null,
  timeView: "bucket", // "bucket" | "hour"
  charts: {},
  selectedTrip: "",
};

const els = {
  filterCombo: document.getElementById("filter-combo"),
  filterAirline: document.getElementById("filter-airline"),
  filterTrip: document.getElementById("filter-trip"),
  filterNonstop: document.getElementById("filter-nonstop"),
  filterEvening: document.getElementById("filter-evening"),
  clearTripBtn: document.getElementById("clear-trip-btn"),
  collectBtn: document.getElementById("collect-btn"),
  themeToggle: document.getElementById("theme-toggle"),
  statusBanner: document.getElementById("status-banner"),
  dataSourceBadge: document.getElementById("data-source-badge"),
  trackingMeta: document.getElementById("tracking-meta"),
  headlineSummary: document.getElementById("headline-summary"),
  kpiBestDay: document.getElementById("kpi-best-day"),
  kpiBestDayDetail: document.getElementById("kpi-best-day-detail"),
  kpiBestWindow: document.getElementById("kpi-best-window"),
  kpiBestWindowDetail: document.getElementById("kpi-best-window-detail"),
  kpiBestCombo: document.getElementById("kpi-best-combo"),
  kpiBestComboDetail: document.getElementById("kpi-best-combo-detail"),
  kpiTopDeal: document.getElementById("kpi-top-deal"),
  kpiTopDealDetail: document.getElementById("kpi-top-deal-detail"),
  trendSubtitle: document.getElementById("trend-subtitle"),
  flightTimeSubtitle: document.getElementById("flight-time-subtitle"),
  upcomingTbody: document.getElementById("upcoming-tbody"),
  upcomingCount: document.getElementById("upcoming-count"),
  providerList: document.getElementById("provider-list"),
  runsTbody: document.getElementById("runs-tbody"),
  timeViewBucket: document.getElementById("time-view-bucket"),
  timeViewHour: document.getElementById("time-view-hour"),
};

/* ---------- Theme Handling (Modern Web Guidance two-state override) ---------- */
const darkMedia = window.matchMedia("(prefers-color-scheme: dark)");

function getCurrentRenderedScheme() {
  const meta = document.querySelector('meta[name="color-scheme"]');
  if (meta && (meta.content === "dark" || meta.content === "light")) {
    return meta.content;
  }
  return darkMedia.matches ? "dark" : "light";
}

function applyScheme(storedValue) {
  const meta = document.querySelector('meta[name="color-scheme"]');
  if (meta) {
    meta.content = storedValue || "light dark";
  }
  if (state.analytics) {
    renderAllCharts(state.analytics);
  }
}

els.themeToggle.addEventListener("click", () => {
  const current = getCurrentRenderedScheme();
  const target = current === "dark" ? "light" : "dark";
  const systemPref = darkMedia.matches ? "dark" : "light";

  try {
    if (target === systemPref) {
      localStorage.removeItem("color-scheme");
      applyScheme(null);
    } else {
      localStorage.setItem("color-scheme", target);
      applyScheme(target);
    }
  } catch (_) {
    applyScheme(target);
  }
});

window.addEventListener("storage", (e) => {
  if (e.key === "color-scheme") {
    applyScheme(e.newValue);
  }
});

darkMedia.addEventListener("change", () => {
  if (state.analytics) {
    renderAllCharts(state.analytics);
  }
});

/* ---------- Helpers ---------- */
function fmtUSD(val) {
  if (val === null || val === undefined || Number.isNaN(Number(val))) return "—";
  return `$${Math.round(Number(val)).toLocaleString()}`;
}

function showToast(message, durationMs = 4500) {
  els.statusBanner.textContent = message;
  els.statusBanner.classList.remove("hidden");
  clearTimeout(showToast._timer);
  showToast._timer = setTimeout(() => {
    els.statusBanner.classList.add("hidden");
  }, durationMs);
}

function chartPalette() {
  const isDark = getCurrentRenderedScheme() === "dark";
  return {
    text: isDark ? "#cbd5e1" : "#334155",
    grid: isDark ? "rgba(148, 163, 184, 0.16)" : "rgba(15, 23, 42, 0.08)",
    brand: isDark ? "#60a5fa" : "#1d4ed8",
    brandFill: isDark ? "rgba(96, 165, 250, 0.18)" : "rgba(29, 78, 216, 0.14)",
    green: isDark ? "#34d399" : "#059669",
    greenFill: isDark ? "rgba(52, 211, 153, 0.2)" : "rgba(5, 150, 105, 0.16)",
    amber: isDark ? "#fbbf24" : "#d97706",
    red: isDark ? "#f87171" : "#dc2626",
    purple: isDark ? "#a78bfa" : "#7c3aed",
    slate: isDark ? "#64748b" : "#94a3b8",
  };
}

function destroyChart(key) {
  if (state.charts[key]) {
    state.charts[key].destroy();
    delete state.charts[key];
  }
}

/* ---------- Data Fetching ---------- */
async function loadAnalytics() {
  const params = new URLSearchParams({
    trip_combo: els.filterCombo.value,
    airline: els.filterAirline.value,
    nonstop_only: String(els.filterNonstop.checked),
    evening_only: String(els.filterEvening.checked),
    include_synthetic: "false",
  });
  if (state.selectedTrip) {
    params.set("selected_trip", state.selectedTrip);
  }

  const res = await fetch(`/api/analytics?${params.toString()}`);
  if (!res.ok) {
    showToast("Failed to load flight analytics.");
    return;
  }
  const data = await res.json();
  state.analytics = data;

  populateDropdowns(data.metadata);
  renderHeaderAndKPIs(data);
  renderAllCharts(data);
  renderUpcomingTable(data.upcoming_recommendations);
}

async function loadDiagnostics() {
  const [provRes, runsRes] = await Promise.all([
    fetch("/api/providers"),
    fetch("/api/runs?limit=10"),
  ]);
  if (provRes.ok) {
    const provData = await provRes.json();
    renderProviders(provData);
  }
  if (runsRes.ok) {
    const runsData = await runsRes.json();
    renderRuns(runsData.runs || []);
  }
}

function populateDropdowns(meta) {
  const currentAirline = els.filterAirline.value;
  const airlines = meta.airlines || [];
  if (els.filterAirline.options.length <= 1 && airlines.length > 0) {
    for (const name of airlines) {
      const opt = document.createElement("option");
      opt.value = name;
      opt.textContent = name;
      els.filterAirline.appendChild(opt);
    }
    els.filterAirline.value = currentAirline;
  }

  const trips = meta.upcoming_trips || [];
  if (els.filterTrip.options.length <= 1 && trips.length > 0) {
    for (const t of trips) {
      const opt = document.createElement("option");
      opt.value = `${t.outbound_date}|${t.return_date}`;
      opt.textContent = `${t.outbound_date} -> ${t.return_date} (${t.trip_combo})`;
      els.filterTrip.appendChild(opt);
    }
  }
  els.filterTrip.value = state.selectedTrip;
}

/* ---------- Render KPIs & Header ---------- */
function renderHeaderAndKPIs(data) {
  const meta = data.metadata || {};
  const h = data.headline || {};

  if (meta.live_offers > 0) {
    const histTag = meta.history_days > 0 ? ` • ${meta.history_days}d Google RT history` : "";
    els.dataSourceBadge.textContent = `Live Round-Trip (${meta.live_offers} offers${histTag})`;
  } else {
    els.dataSourceBadge.textContent = "No Live Data Yet";
  }

  if (meta.history_days > 0 && meta.first_history_date && meta.last_history_date) {
    els.trackingMeta.textContent = `Real 60d lookback: ${meta.first_history_date} to ${meta.last_history_date} (${meta.days_tracked} daily scan${meta.days_tracked === 1 ? "" : "s"})`;
  } else if (meta.days_tracked) {
    els.trackingMeta.textContent = `${meta.days_tracked} day${meta.days_tracked === 1 ? "" : "s"} tracked (${meta.first_booking_date} to ${meta.last_booking_date})`;
  } else {
    els.trackingMeta.textContent = "No live snapshots yet";
  }

  els.headlineSummary.textContent = h.summary || "Run a live scan to begin collecting flight data.";

  const daySrcLabel = h.best_booking_day_source === "google_60d_history" ? " (60d Google RT history)" : "";
  els.kpiBestDay.textContent = h.best_booking_day || "—";
  els.kpiBestDayDetail.textContent = h.best_booking_day_avg
    ? `Avg RT ${fmtUSD(h.best_booking_day_avg)}${daySrcLabel} — save ~${fmtUSD(h.booking_day_savings_usd)} vs ${h.worst_booking_day}`
    : "Collect multi-day data";

  const winSrcLabel = h.best_advance_window_source === "google_60d_history" ? " (60d Google RT)" : "";
  els.kpiBestWindow.textContent = h.best_advance_window || "—";
  els.kpiBestWindowDetail.textContent = h.best_advance_window_avg
    ? `Avg RT fare ${fmtUSD(h.best_advance_window_avg)}${winSrcLabel}`
    : "Need varied lead times";

  els.kpiBestCombo.textContent = h.best_trip_combo || "—";
  els.kpiBestComboDetail.textContent = h.best_trip_combo_avg
    ? `Avg fare ${fmtUSD(h.best_trip_combo_avg)} round-trip`
    : "Comparing Thu/Fri -> Sun/Mon";

  const deal = h.best_current_deal;
  if (deal) {
    els.kpiTopDeal.textContent = `${fmtUSD(deal.current_best_price)} RT (${deal.trip_combo})`;
    els.kpiTopDealDetail.textContent = `${deal.current_best_airline} • ${deal.outbound_date} @ ${deal.current_best_departure_time} • ${deal.action}`;
  } else {
    els.kpiTopDeal.textContent = "—";
    els.kpiTopDealDetail.textContent = "No matching upcoming offers";
  }

  if (state.selectedTrip) {
    const [o, r] = state.selectedTrip.split("|");
    els.trendSubtitle.textContent = `Real round-trip price history for weekend ${o} -> ${r}`;
    els.clearTripBtn.classList.remove("hidden");
  } else {
    els.trendSubtitle.textContent = "Real 60-day Google Flights round-trip lookback + daily filtered snapshots";
    els.clearTripBtn.classList.add("hidden");
  }
}

/* ---------- Charts ---------- */
function renderAllCharts(data) {
  if (typeof Chart === "undefined") {
    showToast("Chart.js CDN unavailable offline — tables and recommendations still work.");
    return;
  }
  const colors = chartPalette();
  renderPriceOverTimeChart(data.price_over_time || [], colors);
  renderBookingDayChart(data.by_booking_day || [], colors);
  renderFlightTimeChart(data, colors);
  renderAdvanceWindowChart(data.by_advance_window || [], colors);
  renderTripComboChart(data.by_trip_combo || [], colors);
}

function commonScaleOptions(colors) {
  return {
    x: {
      ticks: { color: colors.text, maxRotation: 45 },
      grid: { color: colors.grid },
    },
    y: {
      ticks: {
        color: colors.text,
        callback: (v) => `$${v}`,
      },
      grid: { color: colors.grid },
    },
  };
}

function renderPriceOverTimeChart(series, colors) {
  destroyChart("trend");
  const ctx = document.getElementById("chart-price-trend");
  const hasGoogleHist = series.some((d) => d.google_60d_avg !== null && d.google_60d_avg !== undefined);
  const datasets = [];

  if (hasGoogleHist) {
    datasets.push({
      label: "Google 60d RT Lowest (Avg Across Trips)",
      data: series.map((d) => d.google_60d_avg),
      borderColor: colors.green,
      backgroundColor: colors.greenFill,
      fill: true,
      tension: 0.25,
      borderWidth: 2.4,
      pointRadius: 2.5,
      spanGaps: true,
    });
  }

  datasets.push({
    label: "Filtered Daily Best (RT)",
    data: series.map((d) => d.min_price),
    borderColor: colors.brand,
    backgroundColor: hasGoogleHist ? "transparent" : colors.brandFill,
    fill: !hasGoogleHist,
    tension: 0.25,
    borderWidth: 2.4,
    pointRadius: 4.5,
    spanGaps: true,
  });

  if (!state.selectedTrip) {
    datasets.push({
      label: "Filtered Daily Avg (RT)",
      data: series.map((d) => d.avg_price),
      borderColor: colors.amber,
      borderDash: [5, 4],
      backgroundColor: "transparent",
      tension: 0.25,
      borderWidth: 1.8,
      pointRadius: 3,
      spanGaps: true,
    });
  }

  state.charts.trend = new Chart(ctx, {
    type: "line",
    data: {
      labels: series.map((d) => `${d.booking_date} (${d.booking_day})`),
      datasets,
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      plugins: {
        legend: { labels: { color: colors.text } },
        tooltip: {
          callbacks: {
            label: (ctx) => `${ctx.dataset.label}: ${fmtUSD(ctx.parsed.y)}`,
          },
        },
      },
      scales: commonScaleOptions(colors),
    },
  });
}

function renderBookingDayChart(days, colors) {
  destroyChart("bookingDay");
  const hasGoogleHist = days.some((d) => d.google_60d_avg !== null && d.google_60d_avg !== undefined);
  const validDaily = days.filter((d) => d.best_fare_avg !== null);
  const useHistAsPrimary = hasGoogleHist && validDaily.length < 5;

  const primaryKey = useHistAsPrimary ? "google_60d_avg" : "best_fare_avg";
  const validPrimary = days.filter((d) => d[primaryKey] !== null);
  const minVal = validPrimary.length ? Math.min(...validPrimary.map((d) => d[primaryKey])) : null;
  const maxVal = validPrimary.length ? Math.max(...validPrimary.map((d) => d[primaryKey])) : null;

  const barColors = days.map((d) => {
    const v = d[primaryKey];
    if (v === null || v === undefined) return colors.slate;
    if (v === minVal) return colors.green;
    if (v === maxVal) return colors.red;
    return colors.brand;
  });

  const datasets = [];
  if (hasGoogleHist) {
    datasets.push({
      label: "60d Google Flights RT Avg",
      data: days.map((d) => d.google_60d_avg),
      backgroundColor: useHistAsPrimary ? barColors : colors.green,
      borderRadius: 6,
    });
  }
  if (validDaily.length > 0) {
    datasets.push({
      label: "Filtered Daily Best (RT)",
      data: days.map((d) => d.best_fare_avg),
      backgroundColor: useHistAsPrimary ? colors.purple : barColors,
      borderRadius: 6,
    });
  }

  const ctx = document.getElementById("chart-booking-day");
  state.charts.bookingDay = new Chart(ctx, {
    type: "bar",
    data: {
      labels: days.map((d) => d.short_name),
      datasets,
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { labels: { color: colors.text } },
        tooltip: {
          callbacks: {
            label: (ctx) => `${ctx.dataset.label}: ${fmtUSD(ctx.parsed.y)}`,
          },
        },
      },
      scales: commonScaleOptions(colors),
    },
  });
}

function renderFlightTimeChart(data, colors) {
  destroyChart("flightTime");
  const ctx = document.getElementById("chart-flight-time");

  if (state.timeView === "bucket") {
    const rows = data.by_time_bucket || [];
    state.charts.flightTime = new Chart(ctx, {
      type: "bar",
      data: {
        labels: rows.map((r) => r.time_bucket.replace(" (", "\n(")),
        datasets: [
          {
            label: "Nonstop Avg",
            data: rows.map((r) => r.nonstop_avg),
            backgroundColor: colors.green,
            borderRadius: 6,
          },
          {
            label: "Nonstop Min",
            data: rows.map((r) => r.nonstop_min),
            backgroundColor: colors.brand,
            borderRadius: 6,
          },
          {
            label: "Connecting Avg",
            data: rows.map((r) => r.connecting_avg),
            backgroundColor: colors.amber,
            borderRadius: 6,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { labels: { color: colors.text } },
          tooltip: {
            callbacks: {
              label: (ctx) => `${ctx.dataset.label}: ${fmtUSD(ctx.parsed.y)}`,
            },
          },
        },
        scales: commonScaleOptions(colors),
      },
    });
  } else {
    const rows = data.by_departure_hour || [];
    state.charts.flightTime = new Chart(ctx, {
      type: "bar",
      data: {
        labels: rows.map((r) => (r.is_evening ? `${r.label} ★` : r.label)),
        datasets: [
          {
            label: "Nonstop Avg",
            data: rows.map((r) => r.nonstop_avg),
            backgroundColor: rows.map((r) => (r.is_evening ? colors.green : colors.brand)),
            borderRadius: 5,
          },
          {
            label: "Connecting Avg",
            data: rows.map((r) => r.connecting_avg),
            backgroundColor: colors.amber,
            borderRadius: 5,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { labels: { color: colors.text } },
          tooltip: {
            callbacks: {
              label: (ctx) => `${ctx.dataset.label}: ${fmtUSD(ctx.parsed.y)}`,
            },
          },
        },
        scales: commonScaleOptions(colors),
      },
    });
  }
}

function renderAdvanceWindowChart(windows, colors) {
  destroyChart("advance");
  const ctx = document.getElementById("chart-advance-window");
  const hasGoogleHist = windows.some((w) => w.google_60d_avg !== null && w.google_60d_avg !== undefined);
  const datasets = [];

  if (hasGoogleHist) {
    datasets.push({
      label: "60d Google RT Avg",
      data: windows.map((w) => w.google_60d_avg),
      borderColor: colors.purple,
      backgroundColor: colors.brandFill,
      fill: true,
      tension: 0.3,
      borderWidth: 2.5,
      spanGaps: true,
    });
    datasets.push({
      label: "60d Google RT Min",
      data: windows.map((w) => w.google_60d_min),
      borderColor: colors.green,
      backgroundColor: "transparent",
      borderDash: [4, 4],
      tension: 0.3,
      borderWidth: 2,
      spanGaps: true,
    });
  }

  datasets.push({
    label: "Filtered Daily Avg (RT)",
    data: windows.map((w) => w.avg_price),
    borderColor: colors.brand,
    backgroundColor: hasGoogleHist ? "transparent" : colors.brandFill,
    fill: !hasGoogleHist,
    tension: 0.3,
    borderWidth: 2.2,
    pointRadius: 4.5,
    spanGaps: true,
  });

  state.charts.advance = new Chart(ctx, {
    type: "line",
    data: {
      labels: windows.map((w) => w.window),
      datasets,
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { labels: { color: colors.text } },
        tooltip: {
          callbacks: {
            label: (ctx) => `${ctx.dataset.label}: ${fmtUSD(ctx.parsed.y)}`,
          },
        },
      },
      scales: commonScaleOptions(colors),
    },
  });
}

function renderTripComboChart(combos, colors) {
  destroyChart("combo");
  const ctx = document.getElementById("chart-trip-combo");
  const hasGoogleHist = combos.some((c) => c.google_60d_avg !== null && c.google_60d_avg !== undefined);
  const datasets = [
    {
      label: "Filtered Avg (RT)",
      data: combos.map((c) => c.avg_price),
      backgroundColor: colors.brand,
      borderRadius: 6,
    },
    {
      label: "Filtered Lowest (RT)",
      data: combos.map((c) => c.min_price),
      backgroundColor: colors.green,
      borderRadius: 6,
    },
  ];
  if (hasGoogleHist) {
    datasets.push({
      label: "60d Google RT Avg",
      data: combos.map((c) => c.google_60d_avg),
      backgroundColor: colors.purple,
      borderRadius: 6,
    });
  }
  state.charts.combo = new Chart(ctx, {
    type: "bar",
    data: {
      labels: combos.map((c) => c.trip_combo),
      datasets,
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { labels: { color: colors.text } },
        tooltip: {
          callbacks: {
            label: (ctx) => `${ctx.dataset.label}: ${fmtUSD(ctx.parsed.y)}`,
          },
        },
      },
      scales: commonScaleOptions(colors),
    },
  });
}

/* ---------- Tables ---------- */
function actionClass(action) {
  if (action === "BOOK NOW") return "action-book";
  if (action === "GOOD DEAL") return "action-good";
  if (action === "WAIT") return "action-wait";
  return "action-watch";
}

function renderUpcomingTable(recs) {
  els.upcomingCount.textContent = `${recs.length} trips`;
  els.upcomingTbody.innerHTML = "";

  if (!recs.length) {
    els.upcomingTbody.innerHTML =
      '<tr><td colspan="9" class="empty-cell">No matching upcoming flights found. Try relaxing a filter or running a scan.</td></tr>';
    return;
  }

  for (const r of recs) {
    const tr = document.createElement("tr");
    const tripKey = `${r.outbound_date}|${r.return_date}`;
    if (state.selectedTrip === tripKey) {
      tr.classList.add("selected-row");
    }

    const delta = Number(r.trend_7d_delta || 0);
    const trendHtml =
      delta < -1
        ? `<span class="trend-down">▼ ${fmtUSD(Math.abs(delta))}</span>`
        : delta > 1
          ? `<span class="trend-up">▲ ${fmtUSD(delta)}</span>`
          : `<span class="trend-flat">→ $0</span>`;

    const stopsTag = r.is_nonstop ? "Nonstop" : "Connecting";
    const eveTag = r.is_evening ? "Evening" : "Daytime";
    const benchHtml =
      r.google_60d_min !== null && r.google_60d_min !== undefined
        ? `${fmtUSD(r.google_60d_min)} / ${fmtUSD(r.google_60d_avg)}<span class="sub-meta">${r.google_typical_low ? `Typical ${fmtUSD(r.google_typical_low)}–${fmtUSD(r.google_typical_high)} (${r.google_price_level || "typical"})` : "60d Google RT low/avg"}</span>`
        : `${fmtUSD(r.historical_min_price)} / ${fmtUSD(r.historical_avg_price)}`;

    tr.innerHTML = `
      <th scope="row">
        ${r.outbound_date} &rarr; ${r.return_date}
        <span class="sub-meta">in ${r.days_before_departure} days</span>
      </th>
      <td><strong>${r.trip_combo}</strong></td>
      <td><span class="action-badge ${actionClass(r.action)}">${r.action}</span><span class="sub-meta">${r.confidence} conf.</span></td>
      <td><strong>${fmtUSD(r.current_best_price)}</strong><span class="sub-meta">Round-Trip</span></td>
      <td>
        ${r.current_best_airline}
        <span class="sub-meta">Out ${r.current_best_departure_time} &bull; ${stopsTag} &bull; ${eveTag}</span>
      </td>
      <td>${benchHtml}</td>
      <td>${trendHtml}</td>
      <td><strong>${Math.round(r.optimization_score)}</strong>/100</td>
      <td>${r.rationale}</td>
    `;

    tr.addEventListener("click", () => {
      state.selectedTrip = state.selectedTrip === tripKey ? "" : tripKey;
      els.filterTrip.value = state.selectedTrip;
      loadAnalytics();
    });

    els.upcomingTbody.appendChild(tr);
  }
}

function renderProviders(provData) {
  els.providerList.innerHTML = "";
  for (const p of provData.providers || []) {
    const li = document.createElement("li");
    li.className = "provider-item";
    const badgeClass = p.available ? (p.is_synthetic ? "action-watch" : "action-book") : "action-wait";
    const badgeText = p.available ? (p.is_synthetic ? "Demo Ready" : "Active") : "Not Configured";
    li.innerHTML = `
      <div>
        <div class="provider-name">${p.name}</div>
        <div class="provider-desc">${p.description}</div>
      </div>
      <span class="action-badge ${badgeClass}">${badgeText}</span>
    `;
    els.providerList.appendChild(li);
  }
}

function renderRuns(runs) {
  els.runsTbody.innerHTML = "";
  if (!runs.length) {
    els.runsTbody.innerHTML = '<tr><td colspan="4" class="empty-cell">No runs recorded yet.</td></tr>';
    return;
  }
  for (const r of runs) {
    const tr = document.createElement("tr");
    const ts = (r.started_at || "").replace("T", " ").slice(0, 16);
    const statusCls = r.status === "success" ? "action-book" : r.status === "partial" ? "action-watch" : "action-wait";
    tr.innerHTML = `
      <td>${ts} UTC</td>
      <td>${r.provider_used}</td>
      <td><span class="action-badge ${statusCls}">${r.status}</span></td>
      <td>${r.offers_saved}</td>
    `;
    els.runsTbody.appendChild(tr);
  }
}

/* ---------- Event Listeners ---------- */
[els.filterCombo, els.filterAirline, els.filterNonstop, els.filterEvening].forEach(
  (el) => el.addEventListener("change", () => loadAnalytics())
);

els.filterTrip.addEventListener("change", () => {
  state.selectedTrip = els.filterTrip.value;
  loadAnalytics();
});

els.clearTripBtn.addEventListener("click", () => {
  state.selectedTrip = "";
  els.filterTrip.value = "";
  loadAnalytics();
});

els.timeViewBucket.addEventListener("click", () => {
  state.timeView = "bucket";
  els.timeViewBucket.classList.add("active");
  els.timeViewHour.classList.remove("active");
  if (els.flightTimeSubtitle) {
    els.flightTimeSubtitle.textContent = "Nonstop vs. connecting round-trip fares by departure window";
  }
  if (state.analytics) renderFlightTimeChart(state.analytics, chartPalette());
});

els.timeViewHour.addEventListener("click", () => {
  state.timeView = "hour";
  els.timeViewHour.classList.add("active");
  els.timeViewBucket.classList.remove("active");
  if (els.flightTimeSubtitle) {
    els.flightTimeSubtitle.textContent = "Nonstop vs. connecting round-trip fares by outbound departure hour (★ = evening)";
  }
  if (state.analytics) renderFlightTimeChart(state.analytics, chartPalette());
});

els.collectBtn.addEventListener("click", async () => {
  els.collectBtn.disabled = true;
  els.collectBtn.textContent = "Scanning...";
  try {
    const res = await fetch("/api/collect", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({}),
    });
    const payload = await res.json();
    if (!res.ok) {
      showToast(`Collection failed: ${payload.detail || "Unknown error"}`);
    } else {
      showToast(`Scan complete (${payload.provider_used}): saved ${payload.offers_saved} offers across ${payload.pairs_queried} date pairs.`);
      await Promise.all([loadAnalytics(), loadDiagnostics()]);
    }
  } catch (err) {
    showToast(`Scan error: ${err.message}`);
  } finally {
    els.collectBtn.disabled = false;
    els.collectBtn.textContent = "Run Scan Now";
  }
});

/* ---------- Initial Boot ---------- */
window.addEventListener("DOMContentLoaded", async () => {
  await Promise.all([loadAnalytics(), loadDiagnostics()]);
});
