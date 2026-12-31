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
  filterSynthetic: document.getElementById("filter-synthetic"),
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
    include_synthetic: String(els.filterSynthetic.checked),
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

  if (meta.live_offers > 0 && meta.synthetic_offers > 0) {
    els.dataSourceBadge.textContent = `Live (${meta.live_offers}) + Demo (${meta.synthetic_offers})`;
  } else if (meta.live_offers > 0) {
    els.dataSourceBadge.textContent = `Live Data (${meta.live_offers} offers)`;
  } else if (meta.synthetic_offers > 0) {
    els.dataSourceBadge.textContent = `Demo Dataset (${meta.days_tracked} days)`;
  } else {
    els.dataSourceBadge.textContent = "No Data Yet";
  }

  els.trackingMeta.textContent = meta.days_tracked
    ? `${meta.days_tracked} days tracked (${meta.first_booking_date} to ${meta.last_booking_date})`
    : "No snapshots yet";

  els.headlineSummary.textContent = h.summary || "Run a scan to begin collecting flight data.";

  els.kpiBestDay.textContent = h.best_booking_day || "—";
  els.kpiBestDayDetail.textContent = h.best_booking_day_avg
    ? `Avg best fare ${fmtUSD(h.best_booking_day_avg)} (save ~${fmtUSD(h.booking_day_savings_usd)} vs ${h.worst_booking_day})`
    : "Collect multi-day data";

  els.kpiBestWindow.textContent = h.best_advance_window || "—";
  els.kpiBestWindowDetail.textContent = h.best_advance_window_avg
    ? `Avg fare ${fmtUSD(h.best_advance_window_avg)} before departure`
    : "Need varied lead times";

  els.kpiBestCombo.textContent = h.best_trip_combo || "—";
  els.kpiBestComboDetail.textContent = h.best_trip_combo_avg
    ? `Avg fare ${fmtUSD(h.best_trip_combo_avg)} round-trip`
    : "Comparing Thu/Fri -> Sun/Mon";

  const deal = h.best_current_deal;
  if (deal) {
    els.kpiTopDeal.textContent = `${fmtUSD(deal.current_best_price)} (${deal.trip_combo})`;
    els.kpiTopDealDetail.textContent = `${deal.current_best_airline} • ${deal.outbound_date} @ ${deal.current_best_departure_time} • ${deal.action}`;
  } else {
    els.kpiTopDeal.textContent = "—";
    els.kpiTopDealDetail.textContent = "No matching upcoming offers";
  }

  if (state.selectedTrip) {
    const [o, r] = state.selectedTrip.split("|");
    els.trendSubtitle.textContent = `Price history for weekend trip ${o} -> ${r}`;
    els.clearTripBtn.classList.remove("hidden");
  } else {
    els.trendSubtitle.textContent = "Daily lowest & average fare across all upcoming tracked weekends";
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
  state.charts.trend = new Chart(ctx, {
    type: "line",
    data: {
      labels: series.map((d) => `${d.booking_date} (${d.booking_day})`),
      datasets: [
        {
          label: "Best Fare (Min)",
          data: series.map((d) => d.min_price),
          borderColor: colors.green,
          backgroundColor: colors.greenFill,
          fill: true,
          tension: 0.25,
          borderWidth: 2.5,
          pointRadius: 3,
        },
        {
          label: "Avg Best per Trip",
          data: series.map((d) => d.best_trip_avg),
          borderColor: colors.brand,
          backgroundColor: "transparent",
          tension: 0.25,
          borderWidth: 2,
          pointRadius: 2.5,
        },
        {
          label: "Overall Avg",
          data: series.map((d) => d.avg_price),
          borderColor: colors.amber,
          borderDash: [5, 4],
          backgroundColor: "transparent",
          tension: 0.25,
          borderWidth: 1.8,
          pointRadius: 0,
        },
      ],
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
  const valid = days.filter((d) => d.best_fare_avg !== null);
  const minVal = valid.length ? Math.min(...valid.map((d) => d.best_fare_avg)) : null;
  const maxVal = valid.length ? Math.max(...valid.map((d) => d.best_fare_avg)) : null;

  const barColors = days.map((d) => {
    if (d.best_fare_avg === null) return colors.slate;
    if (d.best_fare_avg === minVal) return colors.green;
    if (d.best_fare_avg === maxVal) return colors.red;
    return colors.brand;
  });

  const ctx = document.getElementById("chart-booking-day");
  state.charts.bookingDay = new Chart(ctx, {
    type: "bar",
    data: {
      labels: days.map((d) => d.short_name),
      datasets: [
        {
          label: "Avg Best Fare",
          data: days.map((d) => d.best_fare_avg),
          backgroundColor: barColors,
          borderRadius: 6,
        },
        {
          label: "All Offers Avg",
          data: days.map((d) => d.avg_price),
          backgroundColor: colors.slate,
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
  state.charts.advance = new Chart(ctx, {
    type: "line",
    data: {
      labels: windows.map((w) => w.window),
      datasets: [
        {
          label: "Avg Fare",
          data: windows.map((w) => w.avg_price),
          borderColor: colors.purple,
          backgroundColor: colors.brandFill,
          fill: true,
          tension: 0.3,
          borderWidth: 2.5,
        },
        {
          label: "Min Fare Observed",
          data: windows.map((w) => w.min_price),
          borderColor: colors.green,
          backgroundColor: "transparent",
          borderDash: [4, 4],
          tension: 0.3,
          borderWidth: 2,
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

function renderTripComboChart(combos, colors) {
  destroyChart("combo");
  const ctx = document.getElementById("chart-trip-combo");
  state.charts.combo = new Chart(ctx, {
    type: "bar",
    data: {
      labels: combos.map((c) => c.trip_combo),
      datasets: [
        {
          label: "Avg Fare",
          data: combos.map((c) => c.avg_price),
          backgroundColor: colors.brand,
          borderRadius: 6,
        },
        {
          label: "Lowest Observed",
          data: combos.map((c) => c.min_price),
          backgroundColor: colors.green,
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

    tr.innerHTML = `
      <th scope="row">
        ${r.outbound_date} &rarr; ${r.return_date}
        <span class="sub-meta">in ${r.days_before_departure} days</span>
      </th>
      <td><strong>${r.trip_combo}</strong></td>
      <td><span class="action-badge ${actionClass(r.action)}">${r.action}</span><span class="sub-meta">${r.confidence} conf.</span></td>
      <td><strong>${fmtUSD(r.current_best_price)}</strong><span class="sub-meta">P${Math.round(r.price_percentile)}</span></td>
      <td>
        ${r.current_best_airline}
        <span class="sub-meta">Out ${r.current_best_departure_time} &bull; Ret ${r.current_best_return_time} &bull; ${stopsTag} &bull; ${eveTag}</span>
      </td>
      <td>${fmtUSD(r.historical_min_price)} / ${fmtUSD(r.historical_avg_price)}</td>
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
[els.filterCombo, els.filterAirline, els.filterNonstop, els.filterEvening, els.filterSynthetic].forEach(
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
  if (state.analytics) renderFlightTimeChart(state.analytics, chartPalette());
});

els.timeViewHour.addEventListener("click", () => {
  state.timeView = "hour";
  els.timeViewHour.classList.add("active");
  els.timeViewBucket.classList.remove("active");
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
