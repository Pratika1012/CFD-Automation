"use strict";

const screen = document.querySelector("#view");
const roleSelect = document.querySelector("#actor-select");
const roleNames = { operator: "Operator", reviewer: "Compliance reviewer", executive: "Executive" };
const pages = {
  overview: "Overview", execution: "Execution desk", risk: "Risk & controls",
  operations: "Client operations", intelligence: "Strategic intelligence", audit: "Audit trail"
};
const state = {
  data: null, view: "overview", role: sessionStorage.getItem("meridian-role") || "operator",
  period: 7, opsTab: "kyc", executionTab: "orders", auditFilter: "all",
  auditQuery: "", loading: false, error: ""
};
if (!Object.hasOwn(roleNames, state.role)) state.role = "operator";
roleSelect.value = state.role;

const usNumbers = new Intl.NumberFormat("en-US");
const currency = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 2 });
const compactCurrency = new Intl.NumberFormat("en-US", {
  style: "currency", currency: "USD", notation: "compact", maximumFractionDigits: 1
});
const displayDate = new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric", timeZone: "UTC" });
const displayTime = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: "UTC" });
const languageNames = { en: "English", es: "Spanish", ar: "Arabic", hi: "Hindi", fr: "French" };
const personNames = { clean: "Clean match", expired: "Expired document", name_mismatch: "Name mismatch", watchlist: "Watchlist flag" };
const scenarioNames = { normal: "Baseline", market_shock: "Market shock", venue_outage: "Venue outage", recover: "Recovered" };
const riskPolicies = {
  max_b_lots: "B-Book max lots", default_exposure_cap: "Symbol exposure cap (USD)", drawdown_cap: "Daily drawdown cap (USD)"
};

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, character => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  })[character]);
}

function icon(name, extra = "") {
  return `<svg class="icon ${extra}" aria-hidden="true"><use href="#i-${name}"></use></svg>`;
}

function finite(value) {
  return Number.isFinite(Number(value)) && value !== null && value !== "";
}

function money(value, compact = false) {
  return finite(value) ? (compact ? compactCurrency : currency).format(Number(value)) : "—";
}

function signedMoney(value, compact = false) {
  return (Number(value) > 0 ? "+" : "") + money(value, compact);
}

function integer(value) {
  return finite(value) ? usNumbers.format(Number(value)) : "—";
}

function percent(value) {
  return finite(value) ? `${Math.round(Number(value) * 10) / 10}%` : "—";
}

function timestamp(value, short = false) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return esc(value);
  return short ? displayTime.format(date) + " UTC" : displayDate.format(date) + ", " + displayTime.format(date) + " UTC";
}

function pill(label, tone) {
  const normalized = String(label).toLowerCase();
  const inferred = /filled|approved|healthy|operational|completed|verified|online|active|connected/.test(normalized) ? "success"
    : /reject|blocked|halt|critical|offline|down|breach|failed|unavailable/.test(normalized) ? "danger"
    : /pend|review|warning|escalat|degrad|medium|flag|elevated/.test(normalized) ? "warning"
    : /a-book|netting|info/.test(normalized) ? "info" : "neutral";
  return `<span class="badge badge-${tone || inferred}">${esc(label)}</span>`;
}

function heading(title, description, actions = "") {
  return `<header class="page-heading">
    <div><h1 class="page-title">${esc(title)}</h1><p class="page-description">${esc(description)}</p></div>
    ${actions ? `<div class="page-actions">${actions}</div>` : ""}
  </header>`;
}

function panel(title, subtitle, body, action = "", extra = "") {
  return `<section class="panel ${extra}">
    <header class="panel-header"><div><h2 class="panel-title">${esc(title)}</h2>
    ${subtitle ? `<p class="panel-description">${esc(subtitle)}</p>` : ""}</div>${action}</header>
    <div class="panel-body">${body}</div>
  </section>`;
}

function button(label, attributes = "", tone = "secondary") {
  return `<button class="button button-${tone}" type="button" ${attributes}>${esc(label)}</button>`;
}

function exportLink(label, filename) {
  return `<a class="button button-secondary" href="/api/export/${esc(filename)}" download>${icon("download")}${esc(label)}</a>`;
}

function empty(message) {
  return `<div class="empty-state">${esc(message)}</div>`;
}

function field(label, control, help = "") {
  return `<label class="field"><span>${esc(label)}</span>${control}${help ? `<small>${esc(help)}</small>` : ""}</label>`;
}

function options(rows, label, value = row => row, selected = "") {
  return rows.map(row => `<option value="${esc(value(row))}"${String(value(row)) === String(selected) ? " selected" : ""}>${esc(label(row))}</option>`).join("");
}

function clientsOptions(defaultId = "") {
  return options(state.data.clients, client => `${client.name} · ${client.id}`, client => client.id, defaultId);
}

function table(headers, rows, noResults = "No records yet.", className = "") {
  if (!rows.length) return empty(noResults);
  return `<div class="table-wrap"><table class="${className}"><thead><tr>${headers.map(item =>
    `<th scope="col">${esc(item)}</th>`).join("")}</tr></thead><tbody>${rows.map(row =>
    `<tr>${row.map(item => `<td>${item}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}

function tabs(values, active, scope, label) {
  return `<div class="view-tabs" aria-label="${esc(label)}">${Object.entries(values).map(([key, title]) =>
    `<button type="button" data-tab="${key}" data-tab-scope="${scope}" aria-pressed="${key === active}" class="${key === active ? "is-active" : ""}">${esc(title)}</button>`).join("")}</div>`;
}

function callout(text, tone = "info") {
  return `<div class="callout callout-${tone}">${esc(text)}</div>`;
}

function numeral(label, value, detail, tone = "") {
  return `<article class="metric-card mini-metric"><span class="metric-label">${esc(label)}</span>
    <strong class="metric-value ${tone}">${esc(value)}</strong><small class="metric-meta">${esc(detail)}</small></article>`;
}

function handleOverlayClose() {
  const dialog = document.querySelector("#meridian-dialog");
  if (dialog?.open) dialog.close();
  dialog?.remove();
}

function showDialog(title, html, actions = "") {
  handleOverlayClose();
  const dialog = document.createElement("dialog");
  dialog.id = "meridian-dialog";
  dialog.className = "demo-dialog";
  dialog.setAttribute("aria-labelledby", "dialog-title");
  dialog.innerHTML = `<div class="dialog-frame">
    <header class="dialog-header">
      <h2 id="dialog-title">${esc(title)}</h2>
      <button class="button button-quiet icon-button" type="button" data-action="close-dialog" aria-label="Close">×</button>
    </header>
    <div class="dialog-content">${html}</div>
    ${actions ? `<footer class="dialog-actions">${actions}</footer>` : ""}
  </div>`;
  dialog.addEventListener("close", () => dialog.remove());
  dialog.addEventListener("click", event => {
    if (event.target === dialog) dialog.close();
  });
  document.body.append(dialog);
  dialog.showModal();
}

function askForReason(title, label, mode, defaultReason) {
  showDialog(title, `<form id="reason-form" data-submit="control" class="stack">
    <input type="hidden" name="action" value="${esc(mode)}">
    ${field("Reason for the audit trail", `<textarea name="reason" rows="3" required maxlength="160">${esc(defaultReason)}</textarea>`)}
  </form>`, `${button("Cancel", 'data-action="close-dialog"')}
    <button form="reason-form" class="button button-${mode === "halt" ? "danger" : "primary"}" type="submit">${esc(label)}</button>`);
}

function notify(message, type = "success") {
  const region = document.querySelector("#toast-region");
  const toast = document.createElement("div");
  toast.className = `toast toast-${type}`;
  toast.textContent = message;
  if (type === "error") toast.setAttribute("role", "alert");
  region.append(toast);
  setTimeout(() => toast.remove(), 5000);
}

async function loadState() {
  const response = await fetch("/api/state", { cache: "no-store" });
  if (!response.ok) throw new Error(`The demo server returned HTTP ${response.status}.`);
  state.data = await response.json();
  state.error = "";
}

async function mutate(path, body, trigger, after) {
  if (state.loading) return;
  state.loading = true;
  if (trigger) {
    trigger.disabled = true;
    trigger.setAttribute("aria-busy", "true");
  }
  let applied = false;
  try {
    const response = await fetch("/api/" + path, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Demo-Actor": state.role },
      body: JSON.stringify(body)
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "The demo could not complete that action.");
    applied = true;
    await loadState();
    if (typeof after === "function") after();
    render();
    const outcome = /^(blocked|declined|rejected)$/i.test(result.status || "") ? "warning" : "success";
    notify(result.message || "Demo updated.", outcome);
  } catch (error) {
    notify(applied ? "Action recorded. Refresh to load the latest data." : error.message, "error");
  } finally {
    if (trigger) {
      trigger.disabled = false;
      trigger.removeAttribute("aria-busy");
    }
    state.loading = false;
  }
}

function go(view, selectTab) {
  if (!Object.hasOwn(pages, view)) return;
  if (selectTab && view === "operations") state.opsTab = selectTab;
  state.view = view;
  if (location.hash !== "#" + view) history.pushState(null, "", "#" + view);
  document.body.classList.remove("menu-open");
  document.querySelector("#mobile-menu")?.setAttribute("aria-expanded", "false");
  document.querySelector(".app-shell")?.classList.remove("sidebar-open");
  render();
  window.scrollTo({ top: 0, behavior: "instant" });
  screen.focus({ preventScroll: true });
}

function render() {
  document.querySelector("#active-section").textContent = pages[state.view];
  document.querySelectorAll(".primary-nav [data-view]").forEach(item => {
    const current = item.dataset.view === state.view;
    item.classList.toggle("active", current);
    item.classList.toggle("is-active", current);
    if (current) item.setAttribute("aria-current", "page");
    else item.removeAttribute("aria-current");
  });
  const engineIndicator = document.querySelector("#engine-status");
  const isHalted = state.data?.policy.halted;
  engineIndicator?.classList.toggle("is-halted", Boolean(isHalted));
  engineIndicator?.classList.toggle("halted", Boolean(isHalted));
  document.querySelector("#engine-status-label").textContent = state.data ? (isHalted ? "Execution halted" : "Engine operational") : "Connecting";
  if (state.error) {
    screen.innerHTML = heading("Connection interrupted", state.error, button("Retry", 'data-action="refresh"', "primary"));
    return;
  }
  if (!state.data) return;
  const renderers = { overview, execution, risk, operations, intelligence, audit };
  renderers[state.view]();
}

function setText(id, value) {
  const el = document.querySelector("#" + id);
  if (el) el.textContent = value;
}

function setHTML(id, value) {
  const el = document.querySelector("#" + id);
  if (el) el.innerHTML = value;
}

function alertRows(limit) {
  const alerts = state.data.metrics.alerts || state.data.alerts || [];
  return alerts.slice(0, limit).map(alert => `<li class="event-item">
    <span class="event-icon event-${alert.severity === "Critical" ? "danger" : "warning"}">${icon("bell")}</span>
    <div class="event-content"><div class="event-title">${esc(alert.title || alert.name)}</div>
    <div class="event-meta">${esc(alert.detail || alert.message || "")}</div></div>
    ${pill(alert.severity || "Warning", alert.severity === "High" ? "danger" : undefined)}
  </li>`).join("");
}

function ordersTable(orders, dense = false) {
  const rows = orders.map(order => {
    const detail = `<button type="button" class="text-button mono" data-action="order-details" data-id="${esc(order.id)}">${esc(order.id)}</button>`;
    const instrument = `<span class="table-primary">${esc(order.symbol)}</span>`;
    const direction = `<span class="${order.side.toLowerCase() === "buy" ? "positive" : "negative"}">${esc(order.side)}</span>`;
    const lotSize = integer(order.lots);
    const routing = pill(order.route || "Blocked");
    const status = pill(order.status);
    if (dense) return [instrument, direction, lotSize, routing, status];
    return [detail, `${instrument}<small class="cell-caption">${esc(order.client_name || order.client_id)}</small>`, direction,
      lotSize, money(order.notional, true), routing, status, timestamp(order.created_at, true)];
  });
  const headers = dense ? ["Instrument", "Side", "Lots", "Route", "Status"] :
    ["Order", "Instrument / client", "Side", "Lots", "Notional", "Route", "Status", "Time"];
  return table(headers, rows, "No orders to show.", dense ? "compact-table" : "");
}

function overview() {
  screen.replaceChildren(document.querySelector("#overview-template").content.cloneNode(true));
  const { metrics, orders, policy } = state.data;
  setText("dash-exposure", money(metrics.net_exposure, true));
  setText("dash-pnl", signedMoney(metrics.daily_pnl, true));
  setText("dash-volume", money(metrics.volume, true));
  setText("dash-alerts", integer(metrics.open_alerts));
  setText("dash-exposure-meta", "Across simulated instruments");
  setText("dash-pnl-meta", policy.scenario === "market_shock" ? "Market shock applied" : "Current session");
  setText("dash-volume-meta", `${integer(metrics.orders_count ?? orders.length)} orders in the ledger`);
  setText("dash-alerts-meta", policy.halted ? "Execution halted" : "Outstanding risk and operations items");
  document.querySelector("#dash-pnl")?.classList.toggle("negative", Number(metrics.daily_pnl) < 0);
  setHTML("dash-orders", ordersTable(orders.slice(0, 5), true));
  const alerts = alertRows(3);
  setHTML("dash-alert-list", alerts ? `<ul class="event-list">${alerts}</ul>` : empty("There are no open alerts."));
  const routes = ["A-Book", "B-Book", "LP Netting"];
  const routeClasses = ["route-a", "route-b", "route-lp"];
  const counts = routes.map(route => orders.filter(order => order.route === route && order.status === "Filled").length);
  const total = counts.reduce((sum, count) => sum + count, 0);
  const ratios = counts.map(count => total ? 100 * count / total : 0);
  setHTML("dash-mix", `<div class="mix-content">
    <div class="mix-ring" style="--mix-a:${ratios[0]}%;--mix-ab:${ratios[0] + ratios[1]}%;${total ? "" : "--ring-empty:1;"}">
      <div><strong>${integer(total)}</strong><small>Filled orders</small></div>
    </div>
    <div class="mix-legend">${routes.map((route, index) => `<div class="mix-legend-row">
      <span><i class="route-dot ${routeClasses[index]}"></i>${route}</span><b>${percent(ratios[index])}</b>
    </div>`).join("")}</div>
  </div>`);
  document.querySelectorAll("[data-period]").forEach(item => {
    const selected = Number(item.dataset.period) === state.period;
    item.classList.toggle("is-active", selected);
    item.setAttribute("aria-pressed", String(selected));
  });
  const series = metrics.chart.slice(-state.period);
  setHTML("dash-chart", series.length ? `<div class="chart-figure">
    <canvas id="pnl-chart" role="img" aria-label="Simulated daily profit and loss over ${state.period} days. Latest point ${esc(signedMoney(series.at(-1).pnl))}."></canvas>
    <div class="chart-tooltip" hidden></div>
  </div>` : empty("Chart data is unavailable."));
  if (series.length) initChart(series);
}

let chartObserver;
function initChart(series) {
  chartObserver?.disconnect();
  const canvas = document.querySelector("#pnl-chart");
  const tooltip = canvas.nextElementSibling;
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  let hoverPoint = null;
  let locations = [];

  function draw() {
    const width = canvas.clientWidth;
    const height = canvas.clientHeight;
    if (!width || !height) return;
    const ratio = window.devicePixelRatio || 1;
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);

    const values = series.map(item => Number(item.pnl));
    const minValue = Math.min(0, ...values);
    const maxValue = Math.max(0, ...values);
    const step = Math.max(2500, Math.ceil((maxValue - minValue) / 4 / 2500) * 2500);
    const start = Math.floor(minValue / step) * step;
    const end = Math.max(start + step * 3, Math.ceil(maxValue / step) * step);
    const plot = { left: 51, right: width - 14, top: 14, bottom: height - 28 };
    const x = index => plot.left + index * (plot.right - plot.left) / Math.max(1, series.length - 1);
    const y = value => plot.bottom - (value - start) / (end - start) * (plot.bottom - plot.top);
    ctx.font = '11px "Segoe UI", sans-serif';
    ctx.textBaseline = "middle";
    ctx.textAlign = "right";
    for (let value = start; value <= end; value += step) {
      const pointY = y(value);
      ctx.strokeStyle = value === 0 ? "#cbd5e5" : "#e9eef7";
      ctx.beginPath();
      ctx.moveTo(plot.left, pointY);
      ctx.lineTo(plot.right, pointY);
      ctx.stroke();
      ctx.fillStyle = "#61708a";
      ctx.fillText(money(value, true), plot.left - 8, pointY);
    }
    ctx.textAlign = "center";
    const labels = Math.min(width < 425 ? 4 : 7, series.length);
    for (let mark = 0; mark < labels; mark++) {
      const index = Math.round(mark * (series.length - 1) / Math.max(1, labels - 1));
      const date = new Date(series[index].date);
      const label = Number.isNaN(date.getTime()) ? String(series[index].date) : displayDate.format(date);
      const labelX = Math.max(plot.left, Math.min(x(index), width - 25));
      ctx.fillText(label, labelX, height - 10);
    }
    locations = values.map((value, index) => [x(index), y(value)]);
    const fill = ctx.createLinearGradient(0, plot.top, 0, plot.bottom);
    fill.addColorStop(0, "rgba(45, 95, 238, .23)");
    fill.addColorStop(1, "rgba(45, 95, 238, .015)");
    ctx.beginPath();
    locations.forEach(([px, py], index) => index ? ctx.lineTo(px, py) : ctx.moveTo(px, py));
    ctx.lineTo(locations.at(-1)[0], plot.bottom);
    ctx.lineTo(locations[0][0], plot.bottom);
    ctx.closePath();
    ctx.fillStyle = fill;
    ctx.fill();
    ctx.beginPath();
    locations.forEach(([px, py], index) => index ? ctx.lineTo(px, py) : ctx.moveTo(px, py));
    ctx.strokeStyle = "#305fed";
    ctx.lineWidth = 2.5;
    ctx.lineJoin = "round";
    ctx.stroke();
    const point = hoverPoint ?? locations.length - 1;
    const [px, py] = locations[point];
    if (hoverPoint !== null) {
      ctx.strokeStyle = "#a1b3e6";
      ctx.lineWidth = 1;
      ctx.setLineDash([4, 4]);
      ctx.beginPath();
      ctx.moveTo(px, plot.top);
      ctx.lineTo(px, plot.bottom);
      ctx.stroke();
      ctx.setLineDash([]);
    }
    ctx.beginPath();
    ctx.arc(px, py, 4.5, 0, Math.PI * 2);
    ctx.fillStyle = "#305fed";
    ctx.fill();
    ctx.strokeStyle = "#fff";
    ctx.lineWidth = 1.5;
    ctx.stroke();
  }

  chartObserver = new ResizeObserver(draw);
  chartObserver.observe(canvas);
  canvas.addEventListener("pointermove", event => {
    if (!locations.length) return;
    const offset = event.clientX - canvas.getBoundingClientRect().left;
    const left = locations[0][0];
    const spacing = (locations.at(-1)[0] - left) / Math.max(1, locations.length - 1);
    hoverPoint = Math.max(0, Math.min(locations.length - 1, Math.round((offset - left) / (spacing || 1))));
    const item = series[hoverPoint];
    tooltip.textContent = `${displayDate.format(new Date(item.date))} · ${signedMoney(item.pnl)}`;
    tooltip.style.left = `${Math.max(64, Math.min(locations[hoverPoint][0], canvas.clientWidth - 75))}px`;
    tooltip.hidden = false;
    draw();
  });
  canvas.addEventListener("pointerleave", () => {
    tooltip.hidden = true;
    hoverPoint = null;
    draw();
  });
}

function formFooter(label, allowed, message = "Switch to Operator to run this workflow.") {
  return `<div class="form-actions"><button class="button button-primary" type="submit"${allowed ? "" : " disabled"}>${esc(label)}</button>
    ${allowed ? "" : `<small class="muted">${esc(message)}</small>`}</div>`;
}

function canOperate() {
  return state.role === "operator";
}

function canReview() {
  return state.role === "reviewer" || state.role === "executive";
}

function isExecutive() {
  return state.role === "executive";
}

function tinyMarket() {
  return table(["Instrument", "Quote", "Move", "Spread"], state.data.market.map(asset => [
    `<span class="table-primary">${esc(asset.symbol)}</span><small class="cell-caption">${esc(asset.name)}</small>`,
    `<span class="mono">${Number(asset.price).toFixed(asset.decimals)}</span>`,
    `<span class="${asset.change >= 0 ? "positive" : "negative"}">${asset.change > 0 ? "+" : ""}${percent(asset.change)}</span>`,
    `${esc(asset.spread_bps)} bps`
  ]));
}

function orderTicket() {
  const { market, policy } = state.data;
  return `<form data-submit="order" class="stack">
    ${field("Demo client", `<select name="client_id" required>${clientsOptions()}</select>`)}
    ${field("Instrument", `<select name="symbol" required>${options(market, asset => asset.symbol + " · " + asset.name, asset => asset.symbol)}</select>`)}
    <div class="form-grid">
      ${field("Side", '<select name="side"><option value="buy">Buy</option><option value="sell">Sell</option></select>')}
      ${field("Lots", '<input name="lots" type="number" min="0.01" max="100" step="0.01" value="0.25" required>')}
    </div>
    ${policy.halted ? callout("Execution is halted. Submitting a ticket records the block and its reason.", "danger") : ""}
    ${formFooter("Simulate order", canOperate())}
  </form>`;
}

function execution() {
  const { orders, venues, policy } = state.data;
  const liveOrders = orders.filter(order => order.status === "Filled");
  const venueRows = venues.map(venue => [`<b>${esc(venue.name)}</b>`, pill(venue.status),
    finite(venue.latency) ? `${integer(venue.latency)} ms` : "—", percent(venue.fill_rate)]);
  const ledgerRows = state.executionTab === "filled" ? liveOrders :
    state.executionTab === "blocked" ? orders.filter(order => order.status !== "Filled") : orders;
  const walkthrough = `<div class="route-explainer">
    <div><span class="route-dot route-a"></span><b>A-Book</b><p>Send orders that meet external routing rules through the simulated liquidity bridge.</p></div>
    <div><span class="route-dot route-b"></span><b>B-Book</b><p>Internalize eligible orders within the ${esc(policy.max_b_lots)}-lot threshold and symbol cap.</p></div>
      <div><span class="route-dot route-lp"></span><b>LP Netting</b><p>Match eligible external orders against opposite exposure at the same liquidity provider.</p></div>
  </div>`;
  screen.innerHTML = `${heading("Execution desk", "Submit simulated CFD orders and inspect every routing decision.", exportLink("Export ledger", "orders.csv"))}
    <div class="wide-grid">
      ${panel("Order ticket", "Simulated MT5 / manager gateway", orderTicket())}
      ${panel("Market watch", "Seeded quotes · USD reference values", tinyMarket(), pill("Simulated feed", "info"))}
    </div>
    ${panel("Order ledger", "Select an order ID to inspect the decision, venue, and risk checks.", tabs({
      orders: "All orders", filled: "Filled", blocked: "Blocked"
    }, state.executionTab, "execution", "Order filters") + ordersTable(ledgerRows))}
    <div class="grid-2">
      ${panel("Liquidity bridge", "Mock upstream venues", table(["Venue", "Status", "Latency", "Fill rate"], venueRows))}
      ${panel("Routing policy", "Deterministic rules applied by Python", walkthrough, pill("Policy v" + policy.version, "info"))}
    </div>`;
}

function policyForm() {
  return `<form data-submit="proposal" class="stack">
    <div class="form-grid">
      ${field("Proposed change", `<select name="kind" id="proposal-kind">
        <option value="max_b_lots">B-Book max lots</option>
        <option value="default_exposure_cap">Symbol exposure cap</option>
        <option value="drawdown_cap">Daily drawdown cap</option>
        <option value="offer">Commercial offer</option>
      </select>`)}
      ${field("New value", '<input name="value" id="proposal-value" type="number" value="1.5" min="0.01" step="0.01" required>')}
    </div>
    ${field("Business reason", '<textarea name="reason" rows="2" maxlength="200" placeholder="Describe the proposed change" required></textarea>')}
    ${formFooter("Request executive approval", canOperate())}
  </form>`;
}

function approvalQueue() {
  return table(["Proposal", "Reason", "Status", "Review"], state.data.approvals.map(item => {
    const value = item.kind === "policy" ? Object.entries(item.value).map(([key, amount]) =>
      `${riskPolicies[key] || key} to ${key === "max_b_lots" ? integer(amount) : money(amount)}`).join(", ") : item.value;
    const mutable = /^pending/i.test(item.status);
    const controls = mutable && isExecutive()
      ? `<div class="cluster">${button("Approve", `data-action="approval" data-id="${esc(item.id)}" data-decision="approve"`, "primary")}
        ${button("Reject", `data-action="approval" data-id="${esc(item.id)}" data-decision="reject"`)}</div>`
      : esc(item.reviewer ? (roleNames[item.reviewer] || item.reviewer) : "Executive review");
    return [`<b>${esc(value)}</b><small class="cell-caption">${esc(item.id)}</small>`, esc(item.reason), pill(item.status), controls];
  }), "No proposals have been submitted.");
}

function risk() {
  const { policy, metrics, analytics } = state.data;
  const controlButton = policy.halted
    ? button("Resume execution", 'data-action="resume"' + (isExecutive() ? "" : " disabled"), "primary")
    : button("Halt execution", 'data-action="halt"' + (isExecutive() ? "" : " disabled"), "danger");
  const scenario = scenarioNames[policy.scenario] || policy.scenario || "Baseline";
  const scenarios = `<div class="scenario-list">
    <div><div><b>Market shock</b><p>Simulate a drawdown breach and automatic halt.</p></div>${button("Run shock", 'data-action="scenario" data-scenario="market_shock"')}</div>
    <div><div><b>Venue outage</b><p>Take the primary liquidity provider offline and test backup routing.</p></div>${button("Simulate outage", 'data-action="scenario" data-scenario="venue_outage"')}</div>
    <div><div><b>Restore conditions</b><p>Restore baseline quotes, P&L, and venue availability.</p></div>${button("Recover", 'data-action="scenario" data-scenario="recover"')}</div>
  </div>`;
  const exposures = analytics.exposures.map(row => [
    `<b>${esc(row.symbol)}</b>`, signedMoney(row.net_notional, true), signedMoney(row.external_notional, true), money(row.limit, true),
    `<div class="utilization"><div><span style="width:${Math.min(100, Math.max(0, Number(row.utilization) || 0))}%"></span></div><b>${percent(row.utilization)}</b></div>`
  ]);
  screen.innerHTML = `${heading("Risk & controls", "Monitor exposure, rehearse disruptions, and review changes to the execution policy.")}
    <div class="metric-grid metric-grid-four">
      ${numeral("Daily P&L", signedMoney(metrics.daily_pnl, true), "Current simulated session", Number(metrics.daily_pnl) < 0 ? "negative" : "")}
      ${numeral("Drawdown cap", money(policy.drawdown_cap, true), "Automatic execution halt")}
      ${numeral("Symbol exposure cap", money(policy.default_exposure_cap, true), "Internal exposure limit")}
      ${numeral("Active scenario", scenario, "Simulated market conditions")}
    </div>
    <div class="grid-2">
      ${panel("Execution controls", "Emergency halt and executive sign-off", `<div class="stack">
        ${callout(policy.halted ? (policy.halt_reason || "Execution is halted.") : "The routing engine is accepting simulated orders.", policy.halted ? "danger" : "success")}
        <div class="form-actions">${controlButton}${isExecutive() ? "" : '<small class="muted">Switch to Executive to change execution state.</small>'}</div>
        <p class="operation-note">After a market shock, restore conditions before signing off on a restart.</p>
      </div>`, pill(policy.halted ? "Halted" : "Operational"))}
      ${panel("Scenario controls", "Rehearse disruptions during the demo", scenarios)}
    </div>
    ${panel("Exposure by instrument", "Signed internal and external exposure in USD", table(["Instrument", "Internal net", "External net", "Internal limit", "Utilization"], exposures))}
    <div class="grid-2">
      ${panel("Propose a policy or offer", "Operators submit changes for executive sign-off.", policyForm())}
      ${panel("Approval queue", "Approved policy values are applied to subsequent orders.", approvalQueue())}
    </div>`;
}

function reviewControls(record, workflow) {
  const status = String(record.status).toLowerCase();
  if (!/pending|review|escalat|draft/i.test(status) || /approved|rejected/.test(status)) {
    return record.reviewer ? `<small class="muted">Reviewed by ${esc(roleNames[record.reviewer] || record.reviewer)}</small>` : "";
  }
  if (status.includes("escalat") && !isExecutive()) return '<small class="muted">An Executive must decide this escalation.</small>';
  if (!canReview()) return '<small class="muted">Switch to Compliance reviewer or Executive to review.</small>';
  const buttons = workflow === "kyc" ? [["Approve", "approve"], ["Reject", "reject"], ["Escalate", "escalate"]] :
    [["Review draft", "approve"], ["Escalate", "escalate"]];
  return `<div class="cluster">${buttons.filter(([, decision]) => {
    if (decision === "approve" && workflow === "kyc" && record.flags?.length) return false;
    return decision !== "escalate" || !status.includes("escalat");
  })
    .map(([label, decision]) => button(label, `data-action="review" data-workflow="${workflow}" data-id="${esc(record.id)}" data-decision="${decision}"`,
      decision === "approve" ? "primary" : "secondary")).join("")}</div>`;
}

function recordHeader(record, name) {
  return `<header class="record-header"><div><b>${esc(name)}</b><small>${esc(record.id)} · ${timestamp(record.created_at)}</small></div>${pill(record.status)}</header>`;
}

function kycView() {
  const documents = { passport: "Passport", national_id: "National ID", proof_of_address: "Proof of address" };
  const form = `<form data-submit="kyc" class="stack">
    ${field("Demo client", `<select name="client_id">${clientsOptions("CL-1004")}</select>`)}
    ${field("Document type", `<select name="document_type">${options(Object.values(documents), label => label)}</select>`)}
    ${field("Synthetic document result", `<select name="scenario">${options(Object.keys(personNames), key => personNames[key])}</select>`)}
    ${formFooter("Extract demo document", canOperate())}
  </form>`;
  const caseList = state.data.kyc.map(record => `<article class="record">
    ${recordHeader(record, record.client_name)}
    <div class="record-meta">${esc(documents[record.document_type] || record.document_type)} · ${percent(Number(record.confidence) <= 1 ? Number(record.confidence) * 100 : record.confidence)} extraction confidence</div>
    <p>${esc(record.summary)}</p>
    ${record.flags?.length ? `<div class="cluster">${record.flags.map(flag => pill(flag, "warning")).join("")}</div>` : ""}
    ${reviewControls(record, "kyc")}
  </article>`).join("");
  return `<div class="wide-grid">${panel("Document intake", "Run mock OCR and screening on a synthetic case.", form)}
    ${panel("Compliance review queue", "Human decisions control client verification.", caseList || empty("No cases available."))}</div>`;
}

function supportView() {
  const categories = { withdrawal: "Withdrawal status", execution: "Execution query", onboarding: "Account onboarding", lead: "Sales enquiry" };
  const form = `<form data-submit="tickets" class="stack">
    ${field("Demo client", `<select name="client_id">${clientsOptions("CL-1003")}</select>`)}
    <div class="form-grid">
      ${field("Language", `<select name="language">${options(Object.keys(languageNames), key => languageNames[key], key => key, "es")}</select>`)}
      ${field("Category", `<select name="category">${options(Object.values(categories), label => label)}</select>`)}
    </div>
    ${field("Client message", '<textarea name="message" rows="3" required maxlength="500">¿Pueden confirmar el estado de mi retiro de demostración?</textarea>')}
    ${formFooter("Draft reply", canOperate())}
  </form>`;
  const ticketList = state.data.tickets.map(record => `<article class="record">
    ${recordHeader(record, record.client_name)}
    <div class="record-meta">${esc(languageNames[record.language] || record.language)} · ${esc(categories[record.category] || record.category)}</div>
    <p dir="auto">${esc(record.message)}</p>
    <blockquote dir="auto">${esc(record.draft)}</blockquote>
    ${reviewControls(record, "tickets")}
  </article>`).join("");
  return `<div class="wide-grid">${panel("Multilingual support", "Create a mock CRM ticket with a reply draft for review.", form)}
    ${panel("Drafts & escalations", "Reviewer approval records the reply in the demo CRM.", ticketList || empty("No support tickets available."))}</div>`;
}

function coachView() {
  const signals = { rapid_trading: "Rapid trading", loss_streak: "Loss streak", spend_limit: "Spending threshold" };
  const form = `<form data-submit="coach" class="stack">
    ${field("Demo client", `<select name="client_id">${options(state.data.clients,
      client => `${client.name} · ${client.consent ? "Opted in" : "No consent"}`, client => client.id)}</select>`)}
    ${field("Behavior signal", `<select name="signal">${options(Object.keys(signals), key => signals[key])}</select>`)}
    ${formFooter("Simulate alert", canOperate())}
  </form>`;
  const rows = state.data.coach.map(record => [`<b>${esc(record.client_name)}</b>`, esc(signals[record.signal] || record.signal),
    esc(record.message), timestamp(record.created_at)]);
  return `<div class="wide-grid">${panel("Opt-in coaching", "Synthetic activity cues and behavior-only reminders.", form)}
    ${panel("Behavior alerts", "Messages remain in the demo coaching log.", table(["Client", "Signal", "Message", "Recorded"], rows))}</div>`;
}

function paymentsView() {
  const payment = `<form data-submit="payment" class="stack">
    ${field("Demo client", `<select name="client_id">${clientsOptions()}</select>`)}
    ${field("Direction", '<select name="direction"><option value="deposit">Deposit</option><option value="withdrawal">Withdrawal</option></select>')}
    ${field("Amount (USD)", '<input name="amount" type="number" min="1" max="100000" step="0.01" value="500" required>')}
    ${formFooter("Simulate payment", canOperate())}
  </form>`;
  const rows = state.data.payments.map(item => [`<b>${esc(item.client_name)}</b><small class="cell-caption">${esc(item.id)}</small>`,
    esc(item.direction), money(item.amount), pill(item.status), esc(item.rail)]);
  return `<div class="wide-grid">${panel("Payment gateway", "Use the sandbox rail to update a demo account balance.", payment)}
    ${panel("Payment ledger", "Synthetic deposits and withdrawals.", table(["Client", "Direction", "Amount", "Status", "Rail"], rows))}</div>`;
}

function clientsView() {
  const rows = state.data.clients.map(item => [
    `<b>${esc(item.name)}</b><small class="cell-caption">${esc(item.id)}</small>`, esc(item.segment),
    pill(item.kyc), pill(item.consent ? "Opted in" : "No consent", item.consent ? "success" : "neutral"), money(item.balance)
  ]);
  return panel("Demo client directory", "Verification status, coaching consent, and cash balance by account.",
    table(["Client", "Segment", "KYC status", "Coach consent", "Cash balance"], rows));
}

function operations() {
  const contents = { kyc: kycView, support: supportView, payments: paymentsView, coach: coachView, clients: clientsView };
  screen.innerHTML = `${heading("Client operations", "Run onboarding, support, payments, and opt-in coaching for demo accounts.")}
    ${tabs({ kyc: "KYC / AML", support: "Support & CRM", payments: "Payments", coach: "Trading coach", clients: "Clients" },
      state.opsTab, "operations", "Client operations")}
    ${contents[state.opsTab]()}`;
}

function intelligence() {
  const { analytics } = state.data;
  const { weekly } = analytics;
  const stressRows = analytics.stress.map(item => [
    `<b>${esc(item.name)}</b><small class="cell-caption">${esc(item.description)}</small>`,
    signedMoney(item.projected_pnl, true), money(item.remaining_cap, true), pill(item.severity)
  ]);
  const channelRows = analytics.channels.map(item => [
    `<b>${esc(item.name)}</b>`, integer(item.accounts), percent(item.retention), money(item.ltv)
  ]);
  const competitors = analytics.competitors.map(item => `<article class="record">
    <div class="record-header"><b>${esc(item.name)}</b>${pill("Synthetic benchmark", "neutral")}</div>
    <p><strong>${esc(item.gap)}</strong></p>
    <p>${esc(item.opportunity)}</p>
    <small class="muted">${esc(item.evidence)}</small>
  </article>`).join("");
  const list = entries => entries.length ? `<ul class="brief-list">${entries.map(item => `<li>${esc(item)}</li>`).join("")}</ul>` : empty("No items currently.");
  const evidence = weekly.evidence || [
    { label: "Execution and exposure", source: "SQLite orders and current demo policy" },
    { label: "Client and operations activity", source: "SQLite demo clients, payments, and case queues" },
    { label: "Market benchmark", source: "Seeded synthetic comparison data" }
  ];
  screen.innerHTML = `${heading("Strategic intelligence", "Review risk, client value, and market opportunities through a read-only operating snapshot.",
    exportLink("Download weekly brief", "brief.md"))}
    ${panel(weekly.title || "Weekly executive brief", weekly.period || "Current simulation snapshot", `
      <p class="brief-summary">${esc(weekly.summary)}</p>
      <div class="grid-2"><div><h3>Key findings</h3>${list(weekly.highlights)}</div>
      <div><h3>Actions for executive review</h3>${list(weekly.actions)}</div></div>
      ${weekly.conflicts?.length ? `<div class="brief-conflicts"><h3>Decision conflicts</h3>${list(weekly.conflicts)}</div>` : ""}
      <details class="disclosure"><summary>Evidence and data sources</summary>
        ${table(["Finding area", "Source"], evidence.map(item => [esc(item.label), `<code>${esc(item.source)}</code>`]))}
      </details>
    `, pill("Read only", "info"), "brief-panel")}
    <div class="grid-2">
      ${panel("Risk Radar", "Illustrative stress and resilience scenarios", table(["Scenario", "Projected P&L", "Cap headroom", "Severity"], stressRows))}
      ${panel("Strength Amplifier", "Seeded acquisition and retention cohorts", table(["Channel", "Accounts", "Retention", "Est. LTV"], channelRows))}
    </div>
    ${panel("Market opportunities", "Synthetic competitor gaps and offer ideas", `<div class="grid-3">${competitors}</div>`)}`;
}

function auditResults() {
  const needle = state.auditQuery.trim().toLowerCase();
  const filtered = state.data.audit.filter(item =>
    (state.auditFilter === "all" || item.category === state.auditFilter) &&
    (!needle || [item.id, item.category, item.action, item.actor, item.detail, item.entity_id].some(value => String(value ?? "").toLowerCase().includes(needle))));
  setText("audit-count", `${integer(filtered.length)} event${filtered.length === 1 ? "" : "s"}`);
  setHTML("audit-results", table(["Time", "Category", "Action", "Actor", "Record", "Details"], filtered.map(item => [
    timestamp(item.created_at), pill(item.category), esc(item.action), esc(roleNames[item.actor] || item.actor),
    `<span class="mono">${esc(item.entity_id || "—")}</span>`, esc(item.detail)
  ]), "No audit events match your filters."));
}

function audit() {
  const categories = Array.from(new Set(state.data.audit.map(item => item.category))).sort();
  if (!categories.includes(state.auditFilter)) state.auditFilter = "all";
  screen.innerHTML = `${heading("Audit trail", "Trace simulated orders, approvals, client reviews, and changes to execution controls.",
    exportLink("Export CSV", "audit.csv"))}
    ${panel("Event log", "All activity is stored in the local SQLite database.", `<div class="audit-controls">
        ${field("Find an event", `<input id="audit-search" type="search" placeholder="Search by detail, actor, or record ID" value="${esc(state.auditQuery)}">`)}
        ${field("Category", `<select id="audit-filter">${options(["all", ...categories], value => value === "all" ? "All categories" : value, value => value, state.auditFilter)}</select>`)}
      </div><div id="audit-results"></div>`, '<span class="badge badge-neutral" id="audit-count" aria-live="polite"></span>')}`;
  auditResults();
}

function orderDetails(id) {
  const order = state.data.orders.find(item => String(item.id) === id);
  if (!order) return;
  const asset = state.data.market.find(item => item.symbol === order.symbol);
  showDialog(`Order ${order.id}`, `<div class="stack">
    <div class="cluster">${pill(order.route)}${pill(order.status)}</div>
    <dl class="detail-grid">
      <div><dt>Client</dt><dd>${esc(order.client_name)}</dd></div>
      <div><dt>Instrument</dt><dd>${esc(order.symbol)}</dd></div>
      <div><dt>Side / lots</dt><dd>${esc(order.side)} / ${integer(order.lots)}</dd></div>
      <div><dt>${order.status === "Filled" ? "Simulated fill price" : "Reference quote"}</dt><dd>${finite(order.price) ? Number(order.price).toFixed(asset?.decimals ?? 2) : "—"}</dd></div>
      <div><dt>Notional</dt><dd>${money(order.notional)}</dd></div>
      <div><dt>Venue</dt><dd>${esc(order.venue || "—")}</dd></div>
      <div><dt>Time</dt><dd>${timestamp(order.created_at)}</dd></div>
    </dl>
    <p class="callout">${esc(order.reason)}</p>
  </div>`);
}

function walkthrough() {
  showDialog("Client demo guide", `<ol class="walkthrough-list">
    <li><div><b>Route three orders</b><p>As Operator on a fresh demo, buy 0.25 EURUSD lots for Alex Morgan. Buy and then sell 0.50 EURUSD lots for Priya Shah. Open the order IDs to see B-Book, A-Book, and LP Netting.</p></div>
      ${button("Execution desk", 'data-view="execution"')}</li>
    <li><div><b>Trigger a risk halt</b><p>Run Market shock and submit another order. Recover market conditions, then switch to Executive to resume execution.</p></div>
      ${button("Risk & controls", 'data-view="risk"')}</li>
    <li><div><b>Review a client case</b><p>Extract a synthetic document as Operator. Switch to Compliance reviewer to review the result. Try a multilingual support draft from the same page.</p></div>
      ${button("Client operations", 'data-view="operations" data-start-tab="kyc"')}</li>
    <li><div><b>Open the executive brief</b><p>Review stress scenarios and market opportunities. Export the weekly brief or follow each decision in the audit trail.</p></div>
      ${button("Executive brief", 'data-view="intelligence"')}</li>
  </ol>`, `${button("Reset demo", 'data-action="reset"')}${button("Done", 'data-action="close-dialog"', "primary")}`);
}

function reviewRecord(element) {
  const { workflow, id, decision } = element.dataset;
  if (workflow !== "tickets" || decision !== "approve") {
    mutate(`${workflow}/${encodeURIComponent(id)}`, { decision }, element);
    return;
  }
  const ticket = state.data.tickets.find(record => String(record.id) === id);
  if (!ticket) return;
  showDialog(`Review reply for ${ticket.client_name}`, `<form data-submit="reply" id="reply-form" class="stack">
    <input type="hidden" name="id" value="${esc(id)}">
    ${field("Reply to record in the demo CRM", `<textarea name="reply" dir="auto" rows="6" maxlength="1000" required>${esc(ticket.draft)}</textarea>`)}
  </form>`, `${button("Cancel", 'data-action="close-dialog"')}<button type="submit" form="reply-form" class="button button-primary">Approve reply</button>`);
}

document.addEventListener("click", event => {
  const target = event.target.closest("button, a");
  if (!target) return;
  if (target.classList.contains("skip-link")) {
    event.preventDefault();
    screen.focus();
    return;
  }
  if (target.dataset.view) {
    event.preventDefault();
    handleOverlayClose();
    go(target.dataset.view, target.dataset.startTab);
  }
  if (target.dataset.period) {
    state.period = Number(target.dataset.period);
    overview();
    document.querySelector(`[data-period="${state.period}"]`)?.focus({ preventScroll: true });
  }
  if (target.dataset.tab) {
    if (target.dataset.tabScope === "operations") state.opsTab = target.dataset.tab;
    else state.executionTab = target.dataset.tab;
    render();
    document.querySelector(`[data-tab="${target.dataset.tab}"]`)?.focus({ preventScroll: true });
  }
  switch (target.dataset.action) {
    case "walkthrough": walkthrough(); break;
    case "close-dialog": handleOverlayClose(); break;
    case "order-details": orderDetails(target.dataset.id); break;
    case "review": reviewRecord(target); break;
    case "scenario": mutate("scenarios", { scenario: target.dataset.scenario }, target); break;
    case "approval": mutate(`approvals/${encodeURIComponent(target.dataset.id)}`, { decision: target.dataset.decision }, target); break;
    case "halt": askForReason("Halt simulated execution", "Halt execution", "halt", "Executive halt for demo risk review."); break;
    case "resume": askForReason("Resume simulated execution", "Resume execution", "resume", "Market conditions and risk limits reviewed."); break;
    case "reset":
      showDialog("Reset the demo?", "<p>This clears local demo activity and restores the original synthetic data.</p>",
        `${button("Cancel", 'data-action="close-dialog"')}${button("Reset demo data", 'data-action="confirm-reset"', "danger")}`);
      break;
    case "confirm-reset":
      mutate("reset", {}, target, () => {
        handleOverlayClose();
        state.role = "operator";
        roleSelect.value = state.role;
        sessionStorage.setItem("meridian-role", state.role);
        state.opsTab = "kyc";
        state.executionTab = "orders";
        state.auditFilter = "all";
        state.auditQuery = "";
        state.period = 7;
        go("overview");
      });
      break;
    case "refresh": start(); break;
  }
});

document.addEventListener("submit", event => {
  const form = event.target;
  if (!form.dataset.submit) return;
  event.preventDefault();
  const data = Object.fromEntries(new FormData(form));
  const trigger = event.submitter;
  switch (form.dataset.submit) {
    case "order": mutate("orders", { ...data, lots: Number(data.lots) }, trigger); break;
    case "control": mutate("controls", data, trigger, handleOverlayClose); break;
    case "payment": mutate("payments", { ...data, amount: Number(data.amount) }, trigger); break;
    case "kyc": mutate("kyc", data, trigger); break;
    case "tickets": mutate("tickets", data, trigger); break;
    case "coach": mutate("coach", data, trigger); break;
    case "proposal": {
      const body = data.kind === "offer" ? { kind: "offer", value: data.value, reason: data.reason } :
        { kind: "policy", value: { [data.kind]: Number(data.value) }, reason: data.reason };
      mutate("approvals", body, trigger);
      break;
    }
    case "reply":
      mutate(`tickets/${encodeURIComponent(data.id)}`, { decision: "approve", reply: data.reply }, trigger, handleOverlayClose);
      break;
  }
});

document.addEventListener("change", event => {
  if (event.target === roleSelect) {
    state.role = roleSelect.value;
    sessionStorage.setItem("meridian-role", state.role);
    render();
    notify(`Viewing as ${roleNames[state.role]}.`);
  }
  if (event.target.id === "audit-filter") {
    state.auditFilter = event.target.value;
    auditResults();
  }
  if (event.target.id === "proposal-kind") {
    const input = document.querySelector("#proposal-value");
    const kind = event.target.value;
    input.type = kind === "offer" ? "text" : "number";
    input.maxLength = 140;
    input.value = kind === "offer" ? "" : String(state.data.policy[kind]);
    input.placeholder = kind === "offer" ? "Describe the offer" : "";
  }
});

document.addEventListener("input", event => {
  if (event.target.id === "audit-search") {
    state.auditQuery = event.target.value;
    auditResults();
  }
});

document.querySelector("#mobile-menu")?.addEventListener("click", event => {
  const opened = document.body.classList.toggle("menu-open");
  document.querySelector(".app-shell")?.classList.toggle("sidebar-open", opened);
  event.currentTarget.setAttribute("aria-expanded", String(opened));
});

document.querySelector("#mobile-overlay")?.addEventListener("click", () => {
  document.body.classList.remove("menu-open");
  document.querySelector(".app-shell")?.classList.remove("sidebar-open");
  document.querySelector("#mobile-menu")?.setAttribute("aria-expanded", "false");
});

window.addEventListener("popstate", () => {
  const view = location.hash.slice(1);
  state.view = Object.hasOwn(pages, view) ? view : "overview";
  render();
});

async function start() {
  try {
    await loadState();
  } catch (error) {
    state.error = error.message;
  }
  render();
}

const initialView = location.hash.slice(1);
if (Object.hasOwn(pages, initialView)) state.view = initialView;
start();
