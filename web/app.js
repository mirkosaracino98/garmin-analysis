"use strict";

// ------------------------------------------------------------------ stato
const S = {
  data: null, sport: "run", types: { run: null, bike: null }, d0: null, d1: null,
  minSteady: 10, tempCorr: true, tab: 0, binSel: {}, detailId: null,
};
const $ = (s) => document.querySelector(s);
const DAY = 86400000;
const PALETTE = ["#4ea1ff", "#2ecc71", "#b07cff", "#ffa94d", "#e377c2", "#17becf", "#bcbd22"];
const PLOT_LAYOUT = {
  paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)",
  font: { color: "#e6e8ec", family: "system-ui, sans-serif" },
  margin: { t: 20, r: 20, b: 40, l: 60 }, legend: { orientation: "h", y: -0.18 },
  xaxis: { gridcolor: "#2a2f3a" }, yaxis: { gridcolor: "#2a2f3a" }, hovermode: "closest",
};
const PLOT_CFG = { displaylogo: false, responsive: true, modeBarButtonsToRemove: ["lasso2d", "select2d"] };

// ------------------------------------------------------------------ util
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const mmss = (sec) => {
  if (!Number.isFinite(sec)) return "–";
  const s = Math.round(sec);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
};
const fmtDate = (d) => d.toLocaleDateString("it-IT", { day: "2-digit", month: "2-digit", year: "numeric" });
const isoDay = (d) => d.toISOString().slice(0, 10);
const num = (v, d = 1) => (Number.isFinite(v) ? v.toLocaleString("it-IT", { maximumFractionDigits: d, minimumFractionDigits: d }) : "–");
const fin = (v) => v !== null && v !== undefined && Number.isFinite(v);

function rolling(vals, n = 7) {
  const h = Math.floor(n / 2);
  return vals.map((_, i) => {
    const w = vals.slice(Math.max(0, i - h), i + h + 1).filter(Number.isFinite);
    return w.length >= 3 ? Stats.median(w) : null;
  });
}

function paceAxis(values) {
  const v = values.filter(Number.isFinite);
  if (!v.length) return {};
  const lo = Math.floor(Math.min(...v) / 15) * 15, hi = Math.max(...v) + 15;
  const ticks = [];
  for (let t = lo; t <= hi; t += 15) ticks.push(t);
  return { tickvals: ticks, ticktext: ticks.map(mmss), autorange: "reversed" };
}

function plot(el, traces, layout = {}) {
  const base = structuredClone(PLOT_LAYOUT);
  const l = { ...base, ...layout, xaxis: { ...base.xaxis, ...(layout.xaxis || {}) }, yaxis: { ...base.yaxis, ...(layout.yaxis || {}) } };
  Plotly.newPlot(el, traces, l, PLOT_CFG);
}

// ------------------------------------------------------------------ tendenze
function trend(rows, key, getVal = (r) => r[key]) {
  let d = rows.filter((r) => fin(getVal(r)));
  if (S.tempCorr) d = d.filter((r) => fin(r.temp));
  if (d.length < 5 || new Set(d.map((r) => isoDay(r.dt))).size < 3) return null;
  const t0 = Math.min(...d.map((r) => +r.dt));
  const days = d.map((r) => (r.dt - t0) / DAY);
  const temps = S.tempCorr ? d.map((r) => r.temp) : null;
  const fit = Stats.ols(d.map(getVal), days, temps);
  if (!fit) return null;
  const tempRef = temps ? temps.reduce((a, b) => a + b, 0) / temps.length : 0;
  return { ...fit, slope90: fit.beta[1] * 90, t0, tempRef };
}

function trendTrace(t, dates, name = "tendenza", color = "#ff5c5c") {
  const xs = [Math.min(...dates), Math.max(...dates)];
  const ys = xs.map((x) => t.beta[0] + t.beta[1] * (x - t.t0) / DAY + (S.tempCorr ? t.beta[2] * t.tempRef : 0));
  return { x: xs.map((x) => new Date(x)), y: ys, mode: "lines", name, line: { color, dash: "dash", width: 2 }, hoverinfo: "skip" };
}

function verdict(t, betterIfLower, unit, fmt = (v) => (v >= 0 ? "+" : "") + num(v, 2)) {
  if (!t) return "Dati insufficienti per una tendenza.";
  const improving = (t.slope90 < 0) === betterIfLower;
  const label = t.p >= 0.05 ? "⚪ nessuna tendenza statisticamente chiara"
    : improving ? "🟢 miglioramento" : "🔴 peggioramento";
  return `${label} — variazione <b>${fmt(t.slope90)} ${unit} ogni 90 giorni</b> ` +
    `<span class="muted">(p = ${t.p.toFixed(3)}, n = ${t.n} attività)</span>`;
}

// ------------------------------------------------------------------ dati filtrati
function filtered() {
  const types = S.types[S.sport];
  const d0 = S.d0 ? new Date(S.d0 + "T00:00:00") : null;
  const d1 = S.d1 ? new Date(S.d1 + "T23:59:59") : null;
  const all = S.data.activities.filter((a) => a.sport === S.sport && types.has(a.type)
    && (!d0 || a.dt >= d0) && (!d1 || a.dt <= d1));
  const steady = all.filter((a) => (a.steady_s || 0) >= S.minSteady * 60);
  const ids = new Set(steady.map((a) => a.id));
  const bins = S.data.binRows.filter((b) => ids.has(b.id));
  return { all, steady, bins };
}

// ------------------------------------------------------------------ tabs
const isRun = () => S.sport === "run";
const speedUnit = () => (isRun() ? "min/km" : "km/h");

function tabsDef() {
  const t = [
    ["Panoramica", renderOverview],
    ["Efficienza", renderEfficiency],
    [isRun() ? "FC a parità di passo" : "FC a parità di velocità", (c, f) => renderBins(c, f, "hr_at_speed")],
    [isRun() ? "Passo a parità di FC" : "Velocità a parità di FC", (c, f) => renderBins(c, f, "speed_at_hr")],
    ["Deriva cardiaca", renderDecoupling],
  ];
  if (isRun()) {
    t.push(["FC a parità di potenza", (c, f) => renderBins(c, f, "hr_at_power")]);
    t.push(["Biomeccanica", renderBiomech]);
  }
  t.push(["Singola attività", renderDetail]);
  return t;
}

function render() {
  const defs = tabsDef();
  if (S.tab >= defs.length) S.tab = 0;
  $("#tabs").innerHTML = defs.map(([n], i) => `<button data-tab="${i}" class="${i === S.tab ? "on" : ""}">${n}</button>`).join("");
  const c = $("#content");
  c.innerHTML = "";
  defs[S.tab][1](c, filtered());
}

function renderOverview(c, f) {
  const km = f.all.reduce((s, a) => s + (a.distance || 0), 0) / 1000;
  const h = f.all.reduce((s, a) => s + (a.duration || 0), 0) / 3600;
  const noHr = f.all.filter((a) => !fin(a.avg_hr)).length;
  c.innerHTML = `
    <div class="kpis">
      <div class="card kpi"><div class="label">Attività nel periodo</div><div class="value">${f.all.length}</div></div>
      <div class="card kpi"><div class="label">Con FC e tratti stabili</div><div class="value">${f.steady.length}</div></div>
      <div class="card kpi"><div class="label">Km totali</div><div class="value">${Math.round(km).toLocaleString("it-IT")}</div></div>
      <div class="card kpi"><div class="label">Ore totali</div><div class="value">${Math.round(h)}</div></div>
    </div>
    ${!isRun() && noHr ? `<div class="info">${noHr} uscite in bici non hanno la fascia cardio: contano nel volume ma non nelle analisi di efficienza.</div>` : ""}
    <h2>Volume mensile (km)</h2><div id="vol" class="chart small"></div>
    <h2>Riepilogo delle tendenze</h2><table id="summary"><tr><th>Metrica</th><th>Tendenza</th></tr></table>
    <p class="muted small">Le analisi usano solo i <b>tratti stabili</b>: dopo 10 minuti di riscaldamento, velocità costante,
    pendenza entro ±2% (corsa) o ±1,5% (bici) e, in bici, solo mentre si pedala.</p>`;
  const months = new Map();
  for (const a of f.all) {
    const k = `${a.dt.getFullYear()}-${String(a.dt.getMonth() + 1).padStart(2, "0")}-01`;
    const m = months.get(k) || { km: 0, n: 0 };
    m.km += (a.distance || 0) / 1000; m.n += 1;
    months.set(k, m);
  }
  const keys = [...months.keys()].sort();
  plot($("#vol"), [{
    type: "bar", x: keys, y: keys.map((k) => months.get(k).km), text: keys.map((k) => months.get(k).n),
    marker: { color: "#4ea1ff" }, hovertemplate: "%{x|%b %Y}: %{y:.0f} km · %{text} attività<extra></extra>",
  }], { yaxis: { title: "km" } });

  const checks = [["ef", "Efficiency Factor", false, "m/min/bpm"], ["decoupling", "Deriva cardiaca", true, "punti %"]];
  if (isRun()) checks.push(["power_hr", "Potenza / FC", false, "W/bpm"]);
  $("#summary").insertAdjacentHTML("beforeend", checks.map(([k, l, low, u]) =>
    `<tr><td>${l}</td><td>${verdict(trend(f.steady, k), low, u, (v) => (v >= 0 ? "+" : "") + num(v, 3))}</td></tr>`).join(""));
}

function renderEfficiency(c, f) {
  const t = trend(f.steady, "ef");
  c.innerHTML = `<p><b>Efficiency Factor</b> = velocità (m/min) ÷ frequenza cardiaca nei tratti stabili.
    Più è alto, più strada fai per battito.</p><p class="verdict">${verdict(t, false, "m/min/bpm", (v) => (v >= 0 ? "+" : "") + num(v, 3))}</p>
    <div id="ef" class="chart"></div>`;
  const A = f.steady.filter((a) => fin(a.ef));
  const traces = [{
    x: A.map((a) => a.dt), y: A.map((a) => a.ef), mode: "markers", name: "attività",
    marker: { size: 8, color: A.map((a) => a.temp), colorscale: "RdBu", reversescale: true, showscale: true, colorbar: { title: "°C" } },
    customdata: A.map((a) => [a.name, a.steady_hr, isRun() ? mmss(a.steady_pace) : num(a.steady_kmh, 1)]),
    hovertemplate: `%{x|%d/%m/%Y} %{customdata[0]}<br>EF %{y:.3f}<br>FC %{customdata[1]:.0f} · ${speedUnit()} %{customdata[2]}<extra></extra>`,
  }, { x: A.map((a) => a.dt), y: rolling(A.map((a) => a.ef)), mode: "lines", name: "mediana mobile (7)", line: { color: "#e6e8ec" } }];
  if (t) traces.push(trendTrace(t, A.map((a) => +a.dt)));
  plot($("#ef"), traces, { yaxis: { title: "EF" } });
}

const BIN_DEF = {
  hr_at_speed: () => ({
    label: (b) => (isRun() ? `${mmss(b)}–${mmss(b + 15)} /km` : `${b}–${b + 2} km/h`),
    ylab: "FC mediana (bpm)", lower: true, pace: false, unit: "bpm",
    intro: `Per ogni fascia di ${isRun() ? "passo" : "velocità"}, la FC mediana tenuta in quella fascia in ogni attività.
      <b>Se scende nel tempo, stai migliorando.</b>`,
  }),
  speed_at_hr: () => ({
    label: (b) => `${b}–${b + 5} bpm`,
    ylab: isRun() ? "passo (min/km)" : "velocità (km/h)", lower: isRun(), pace: isRun(), unit: isRun() ? "s/km" : "km/h",
    intro: `Per ogni fascia di FC, ${isRun() ? "il passo" : "la velocità"} mediana tenuta.
      <b>Se ${isRun() ? "il passo diventa più veloce" : "la velocità sale"} a parità di FC, stai migliorando.</b>`,
  }),
  hr_at_power: () => ({
    label: (b) => `${b}–${b + 10} W`, ylab: "FC mediana (bpm)", lower: true, pace: false, unit: "bpm",
    intro: `La potenza di corsa non dipende dal vento né (quasi) dalla pendenza: FC più bassa a parità di watt =
      cuore più efficiente. Utile da affiancare all'analisi sul passo.`,
  }),
};

function renderBins(c, f, kind) {
  const def = BIN_DEF[kind]();
  const rows = f.bins.filter((b) => b.kind === kind);
  const counts = new Map();
  for (const r of rows) counts.set(r.bin, (counts.get(r.bin) || new Set()).add(r.id));
  const good = [...counts.keys()].filter((b) => counts.get(b).size >= 5).sort((a, b) => a - b);
  c.innerHTML = `<p>${def.intro}</p>`;
  if (!good.length) { c.insertAdjacentHTML("beforeend", `<div class="info">Dati insufficienti.</div>`); return; }
  const selKey = S.sport + "_" + kind;
  if (!S.binSel[selKey] || !S.binSel[selKey].some((b) => good.includes(b))) {
    S.binSel[selKey] = [...good].sort((a, b) => counts.get(b).size - counts.get(a).size).slice(0, 3);
  }
  const sel = S.binSel[selKey].filter((b) => good.includes(b)).sort((a, b) => a - b);
  c.insertAdjacentHTML("beforeend", `
    <p class="muted small">Fasce da confrontare (tra parentesi: n. attività)</p>
    <div class="pills">${good.map((b) => `<button class="pill ${sel.includes(b) ? "on" : ""}" data-bin="${b}" data-key="${selKey}">${def.label(b)} (${counts.get(b).size})</button>`).join("")}</div>
    <div id="bins" class="chart"></div>
    <table id="bintab"><tr><th>Fascia</th><th>Attività</th><th>Valore medio</th><th>Tendenza</th></tr></table>`);
  const traces = [];
  const tableRows = [];
  sel.forEach((b, i) => {
    const g = rows.filter((r) => r.bin === b).sort((x, y) => x.dt - y.dt);
    const color = PALETTE[i % PALETTE.length];
    traces.push({
      x: g.map((r) => r.dt), y: g.map((r) => r.value), mode: "markers", name: def.label(b),
      marker: { color, size: 7, opacity: 0.75 },
      customdata: g.map((r) => [r.n_s / 60, fin(r.temp) ? r.temp : "–", def.pace ? mmss(r.value) : num(r.value, 1)]),
      hovertemplate: "%{x|%d/%m/%Y}<br>%{customdata[2]}<br>%{customdata[0]:.0f} min · %{customdata[1]}°C<extra></extra>",
    });
    const t = trend(g, "value");
    if (t) traces.push(trendTrace(t, g.map((r) => +r.dt), "tendenza " + def.label(b), color));
    const mean = g.reduce((s, r) => s + r.value, 0) / g.length;
    tableRows.push(`<tr><td>${def.label(b)}</td><td>${g.length}</td><td>${def.pace ? mmss(mean) : num(mean, 1)}</td>
      <td>${verdict(t, def.lower, def.unit, (v) => (v >= 0 ? "+" : "") + num(v, def.pace ? 1 : 2))}</td></tr>`);
  });
  const ys = traces.flatMap((t) => t.y);
  plot($("#bins"), traces, { yaxis: { title: def.ylab, ...(def.pace ? paceAxis(ys) : {}) } });
  $("#bintab").insertAdjacentHTML("beforeend", tableRows.join(""));
}

function renderDecoupling(c, f) {
  const A = f.steady.filter((a) => fin(a.decoupling));
  const t = trend(A, "decoupling");
  c.innerHTML = `<p><b>Disaccoppiamento aerobico (Pa:HR)</b>: quanto peggiora l'EF tra prima e seconda metà dei tratti stabili
    (solo attività con ≥30 minuti stabili). Sotto il <b>5%</b> la base aerobica regge bene la durata.</p>
    <p class="verdict">${verdict(t, true, "punti %")}</p><div id="dec" class="chart"></div>`;
  const traces = [{
    x: A.map((a) => a.dt), y: A.map((a) => a.decoupling), mode: "markers", name: "attività", text: A.map((a) => a.name),
    marker: { size: 8, color: A.map((a) => a.steady_s / 60), colorscale: "Viridis", showscale: true, colorbar: { title: "min stabili" } },
    hovertemplate: "%{x|%d/%m/%Y} %{text}<br>deriva %{y:.1f}%<extra></extra>",
  }];
  if (t) traces.push(trendTrace(t, A.map((a) => +a.dt)));
  plot($("#dec"), traces, {
    yaxis: { title: "deriva (%)" },
    shapes: [5, 0].map((y) => ({ type: "line", xref: "paper", x0: 0, x1: 1, y0: y, y1: y, line: { color: y ? "#ffa94d" : "#555", dash: y ? "dot" : "solid" } })),
  });
}

function renderBiomech(c, f) {
  c.innerHTML = `<p>Medie sui tratti stabili. Vanno lette <b>insieme al passo</b>: correndo più forte cadenza e falcata
    aumentano naturalmente.</p><div class="grid2" id="bio"></div>`;
  const metrics = [["cad", "Cadenza (passi/min)"], ["step_len", "Lunghezza passo (mm)"], ["gct", "Tempo di contatto (ms)"],
    ["vo", "Oscillazione verticale (mm)"], ["power_hr", "Potenza / FC (W/bpm)"], ["speed_per_watt", "Velocità per watt"]];
  for (const [k, label] of metrics) {
    const A = f.steady.filter((a) => fin(a[k]));
    if (A.length < 5) continue;
    const div = document.createElement("div");
    div.className = "card";
    div.innerHTML = `<b>${label}</b><div class="chart small"></div>`;
    $("#bio").appendChild(div);
    plot(div.querySelector(".chart"), [
      { x: A.map((a) => a.dt), y: A.map((a) => a[k]), mode: "markers", marker: { size: 6, opacity: 0.6, color: "#4ea1ff" }, name: label },
      { x: A.map((a) => a.dt), y: rolling(A.map((a) => a[k])), mode: "lines", line: { color: "#e6e8ec" }, name: "mediana mobile" },
    ], { showlegend: false, margin: { t: 10, r: 10, b: 30, l: 50 } });
  }
}

async function renderDetail(c, f) {
  const opts = [...f.all].sort((a, b) => b.dt - a.dt);
  if (!opts.length) { c.innerHTML = `<div class="info">Nessuna attività nel filtro.</div>`; return; }
  if (!opts.some((a) => a.id === S.detailId)) S.detailId = opts[0].id;
  c.innerHTML = `<select id="detail-sel">${opts.map((a) => `<option value="${a.id}" ${a.id === S.detailId ? "selected" : ""}>
    ${fmtDate(a.dt)} · ${esc(a.name)} · ${num((a.distance || 0) / 1000, 1)} km</option>`).join("")}</select>
    <div id="detail-kpi" class="kpis" style="margin-top:1rem"></div><div id="detail" class="chart"></div>
    <p class="muted small">In verde i tratti stabili usati nelle analisi.</p>`;
  const a = opts.find((x) => x.id === S.detailId);
  $("#detail-kpi").innerHTML = [
    ["Minuti stabili", Math.round((a.steady_s || 0) / 60)],
    ["EF", fin(a.ef) ? num(a.ef, 3) : "–"],
    ["Deriva", fin(a.decoupling) ? num(a.decoupling, 1) + "%" : "–"],
    ["Temperatura", fin(a.temp) ? Math.round(a.temp) + "°C" : "–"],
  ].map(([l, v]) => `<div class="card kpi"><div class="label">${l}</div><div class="value">${v}</div></div>`).join("");
  const r = await api(`/api/activity?id=${encodeURIComponent(a.id)}`);
  if (!r || S.detailId !== a.id) return;
  const d = await r.json();
  if (!$("#detail") || S.detailId !== a.id) return; // l'utente ha cambiato scheda nel frattempo
  const sm = (arr, n = 3) => arr.map((_, i) => {
    const w = arr.slice(Math.max(0, i - n), i + n + 1).filter(Number.isFinite);
    return w.length ? w.reduce((s, v) => s + v, 0) / w.length : null;
  });
  const spd = sm(d.speed.map((v) => (fin(v) ? (isRun() ? (v > 1 ? 1000 / v : null) : v * 3.6) : null)));
  const shapes = [];
  let start = null;
  d.steady.forEach((s, i) => {
    if (s && start === null) start = i;
    if ((!s || i === d.steady.length - 1) && start !== null) {
      shapes.push({ type: "rect", xref: "x", yref: "paper", x0: d.t[start], x1: d.t[i], y0: 0, y1: 1, fillcolor: "#2ecc71", opacity: 0.1, line: { width: 0 } });
      start = null;
    }
  });
  const traces = [{ x: d.t, y: spd, name: speedUnit(), line: { color: "#4ea1ff", width: 1 } }];
  if (d.hr.length) traces.push({ x: d.t, y: d.hr, name: "FC", yaxis: "y2", line: { color: "#ff5c5c", width: 1 } });
  plot($("#detail"), traces, {
    shapes, xaxis: { title: "minuti" },
    yaxis: { title: speedUnit(), ...(isRun() ? paceAxis(spd.map((v) => (fin(v) ? Math.min(v, 600) : NaN))) : {}) },
    yaxis2: { title: "FC", overlaying: "y", side: "right", gridcolor: "rgba(0,0,0,0)" },
  });
}

// ------------------------------------------------------------------ sidebar
function renderSidebar() {
  document.querySelectorAll(".seg button").forEach((b) => b.classList.toggle("on", b.dataset.sport === S.sport));
  const types = [...new Set(S.data.activities.filter((a) => a.sport === S.sport).map((a) => a.type))].sort();
  if (!S.types[S.sport]) S.types[S.sport] = new Set(types);
  $("#types").innerHTML = types.map((t) => `<label><input type="checkbox" data-type="${esc(t)}"
    ${S.types[S.sport].has(t) ? "checked" : ""}> ${esc(t.replace(/_/g, " "))}</label>`).join("");
}

function bindUI() {
  $("#tabs").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-tab]");
    if (b) { S.tab = +b.dataset.tab; render(); }
  });
  $("#content").addEventListener("click", (e) => {
    const p = e.target.closest(".pill");
    if (!p) return;
    const b = +p.dataset.bin, k = p.dataset.key;
    const s = new Set(S.binSel[k]);
    s.has(b) ? s.delete(b) : s.add(b);
    S.binSel[k] = [...s];
    render();
  });
  $("#content").addEventListener("change", (e) => {
    if (e.target.id === "detail-sel") { S.detailId = +e.target.value; render(); }
  });
  document.querySelectorAll(".seg button").forEach((b) => b.addEventListener("click", () => {
    S.sport = b.dataset.sport; renderSidebar(); render();
  }));
  $("#types").addEventListener("change", (e) => {
    const t = e.target.dataset.type;
    e.target.checked ? S.types[S.sport].add(t) : S.types[S.sport].delete(t);
    render();
  });
  $("#d0").addEventListener("change", (e) => { S.d0 = e.target.value; render(); });
  $("#d1").addEventListener("change", (e) => { S.d1 = e.target.value; render(); });
  $("#minsteady").addEventListener("input", (e) => { S.minSteady = +e.target.value; $("#minsteady-v").textContent = S.minSteady; });
  $("#minsteady").addEventListener("change", render);
  $("#tempcorr").addEventListener("change", (e) => { S.tempCorr = e.target.checked; render(); });
  $("#logout").addEventListener("click", async () => {
    await fetch("/api/logout", { method: "POST" });
    location.reload();
  });
}

// ------------------------------------------------------------------ rete & avvio
async function api(url, opts) {
  const r = await fetch(url, { credentials: "same-origin", ...opts });
  if (r.status === 401) { showLogin(); return null; }
  if (!r.ok) { $("#content").innerHTML = `<div class="info">Errore ${r.status}: ${esc((await r.json().catch(() => ({}))).error || "")}</div>`; return null; }
  return r;
}

function showLogin() {
  $("#app").hidden = true;
  $("#login").hidden = false;
  $("#pw").focus();
}

async function loadData() {
  const r = await api("/api/data");
  if (!r) return;
  const raw = await r.json();
  raw.activities.forEach((a) => { a.dt = new Date(a.date); });
  const byId = new Map(raw.activities.map((a) => [a.id, a]));
  const cols = raw.bins.cols;
  raw.binRows = raw.bins.rows.map((row) => {
    const o = Object.fromEntries(cols.map((c, i) => [c, row[i]]));
    const a = byId.get(o.id);
    return a ? { ...o, dt: a.dt, temp: a.temp } : null;
  }).filter(Boolean);
  S.data = raw;
  const dates = raw.activities.map((a) => +a.dt);
  S.d0 = isoDay(new Date(Math.min(...dates)));
  S.d1 = isoDay(new Date(Math.max(...dates)));
  Object.assign($("#d0"), { value: S.d0, min: S.d0, max: S.d1 });
  Object.assign($("#d1"), { value: S.d1, min: S.d0, max: S.d1 });
  $("#generated").textContent = "Dati aggiornati al " + new Date(raw.generated).toLocaleString("it-IT");
  $("#login").hidden = true;
  $("#app").hidden = false;
  renderSidebar();
  render();
}

$("#login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  $("#login-err").hidden = true;
  const r = await fetch("/api/login", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ password: $("#pw").value }),
  });
  if (r.ok) { $("#pw").value = ""; loadData(); }
  else { $("#login-err").textContent = r.status === 401 ? "Password errata." : `Errore ${r.status}`; $("#login-err").hidden = false; }
});

bindUI();
loadData();
