/*
 * Blutwerte – Seitenleisten-Panel für Home Assistant.
 * Ohne Build-Schritt und ohne externe Bibliotheken; Farben kommen aus dem HA-Theme.
 */

const esc = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const NF = new Intl.NumberFormat("de-DE", { maximumFractionDigits: 3 });
const fmtNum = (v) => (v === null || v === undefined || v === "" ? "" : NF.format(v));
const fmtDate = (iso) => (iso ? `${iso.slice(8, 10)}.${iso.slice(5, 7)}.${iso.slice(0, 4)}` : "");
const parseNum = (s) => {
  if (s === null || s === undefined) return null;
  const t = String(s).trim().replace(/\s/g, "");
  if (!t) return null;
  const n = Number(t.includes(",") && t.includes(".") ? t.replace(/\./g, "").replace(",", ".") : t.replace(",", "."));
  return Number.isFinite(n) ? n : NaN;
};
const todayIso = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};
const slugify = (s) =>
  String(s)
    .toLowerCase()
    .replace(/ä/g, "ae").replace(/ö/g, "oe").replace(/ü/g, "ue").replace(/ß/g, "ss")
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "");
const ts = (iso) => new Date(`${iso}T12:00:00`).getTime();

const SOURCE_LABEL = { labor: "Labor", geraet: "Messgerät" };
const optBadge = (r) =>
  r.optimal_status === "im_ziel" ? '<span class="badge opt-in" title="im Zielbereich">◎ Ziel</span>'
  : r.optimal_status === "ausserhalb_ziel" ? '<span class="badge opt-out" title="außerhalb Zielbereich">◎ Ziel</span>' : "";
const STATUS_LABEL = { normal: "normal", hoch: "hoch", niedrig: "niedrig", unbekannt: "–" };

function rangeText(low, high, unit) {
  const u = unit ? ` ${unit}` : "";
  if (low != null && high != null) return `${fmtNum(low)} – ${fmtNum(high)}${u}`;
  if (low != null) return `> ${fmtNum(low)}${u}`;
  if (high != null) return `< ${fmtNum(high)}${u}`;
  return "kein Bereich";
}

function niceTicks(min, max, count = 5) {
  if (min === max) {
    const pad = Math.abs(min) * 0.1 || 1;
    min -= pad;
    max += pad;
  }
  const raw = (max - min) / count;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw) || raw;
  const start = Math.floor(min / step) * step;
  const end = Math.ceil(max / step) * step;
  const ticks = [];
  for (let v = start; v <= end + step / 2; v += step) ticks.push(Number(v.toFixed(10)));
  return { ticks, min: start, max: end };
}

/**
 * SVG-Liniendiagramm.
 * series: [{points:[{date, value, status, label}], color, dashed, name}]
 */
function chartSvg(series, opts) {
  const { width = 800, height = 300, refLow = null, refHigh = null, optLow = null, optHigh = null, spark = false, unit = "" } = opts;
  const all = series.flatMap((s) => s.points);
  if (!all.length) return "";
  const m = spark ? { l: 2, r: 2, t: 4, b: 4 } : { l: 52, r: 16, t: 14, b: 30 };
  const W = width - m.l - m.r;
  const H = height - m.t - m.b;

  let t0 = Math.min(...all.map((p) => ts(p.date)));
  let t1 = Math.max(...all.map((p) => ts(p.date)));
  if (t0 === t1) {
    t0 -= 30 * 864e5;
    t1 += 30 * 864e5;
  } else {
    const pad = (t1 - t0) * 0.04;
    t0 -= pad;
    t1 += pad;
  }
  const vals = all.map((p) => p.value);
  for (const r of [refLow, refHigh, optLow, optHigh]) if (r != null) vals.push(r);
  let vMin = Math.min(...vals);
  let vMax = Math.max(...vals);
  const span = vMax - vMin || Math.abs(vMax) * 0.2 || 1;
  const allPos = Math.min(...vals) >= 0;
  vMin -= span * 0.12;
  vMax += span * 0.12;
  if (allPos && vMin < 0) vMin = 0;
  const nt = niceTicks(vMin, vMax, spark ? 3 : 5);
  if (!spark) {
    vMin = allPos ? Math.max(0, nt.min) : nt.min;
    vMax = nt.max;
  }
  const x = (t) => m.l + ((t - t0) / (t1 - t0)) * W;
  const y = (v) => m.t + H - ((v - vMin) / (vMax - vMin)) * H;

  let out = `<svg viewBox="0 0 ${width} ${height}" ${spark ? 'preserveAspectRatio="none"' : ""} class="${spark ? "spark" : "chart"}" role="img">`;

  // Referenzband
  if (refLow != null || refHigh != null) {
    const yTop = refHigh != null ? Math.max(m.t, y(refHigh)) : m.t;
    const yBot = refLow != null ? Math.min(m.t + H, y(refLow)) : m.t + H;
    if (yBot > yTop) out += `<rect x="${m.l}" y="${yTop}" width="${W}" height="${yBot - yTop}" class="band"/>`;
  }
  if (optLow != null || optHigh != null) {
    const yTop = optHigh != null ? Math.max(m.t, y(optHigh)) : m.t;
    const yBot = optLow != null ? Math.min(m.t + H, y(optLow)) : m.t + H;
    if (yBot > yTop) {
      out += `<rect x="${m.l}" y="${yTop}" width="${W}" height="${yBot - yTop}" class="optband"/>`;
      if (!spark) {
        if (optHigh != null) out += `<line x1="${m.l}" x2="${m.l + W}" y1="${yTop}" y2="${yTop}" class="optline"/>`;
        if (optLow != null) out += `<line x1="${m.l}" x2="${m.l + W}" y1="${yBot}" y2="${yBot}" class="optline"/>`;
      }
    }
  }

  if (!spark) {
    for (const v of nt.ticks) {
      if (v < vMin - 1e-9 || v > vMax + 1e-9) continue;
      const yy = y(v);
      out += `<line x1="${m.l}" x2="${m.l + W}" y1="${yy}" y2="${yy}" class="gl"/>`;
      out += `<text x="${m.l - 8}" y="${yy + 4}" class="ylab">${esc(fmtNum(v))}</text>`;
    }
    // X-Achse: Jahre oder Monate
    const d0 = new Date(t0);
    const d1 = new Date(t1);
    const months = (d1.getFullYear() - d0.getFullYear()) * 12 + d1.getMonth() - d0.getMonth();
    const stepM = months > 48 ? 12 : months > 24 ? 6 : months > 10 ? 3 : 1;
    const cur = new Date(d0.getFullYear(), d0.getMonth() + 1, 1);
    while (cur.getMonth() % stepM !== 0) cur.setMonth(cur.getMonth() + 1);
    let guard = 0;
    while (cur.getTime() <= t1 && guard++ < 200) {
      const xx = x(cur.getTime());
      const lab =
        stepM === 12
          ? String(cur.getFullYear())
          : `${String(cur.getMonth() + 1).padStart(2, "0")}/${String(cur.getFullYear()).slice(2)}`;
      out += `<line x1="${xx}" x2="${xx}" y1="${m.t + H}" y2="${m.t + H + 4}" class="axis"/>`;
      out += `<text x="${xx}" y="${m.t + H + 18}" class="xlab">${lab}</text>`;
      cur.setMonth(cur.getMonth() + stepM);
    }
    out += `<line x1="${m.l}" x2="${m.l + W}" y1="${m.t + H}" y2="${m.t + H}" class="axis"/>`;
  }

  for (const s of series) {
    const pts = [...s.points].sort((a, b) => ts(a.date) - ts(b.date));
    if (!pts.length) continue;
    const d = pts.map((p, i) => `${i ? "L" : "M"}${x(ts(p.date)).toFixed(1)},${y(p.value).toFixed(1)}`).join(" ");
    out += `<path d="${d}" class="line" style="stroke:${s.color}" ${s.dashed ? 'stroke-dasharray="6 5"' : ""} ${spark ? 'vector-effect="non-scaling-stroke"' : ""}/>`;
    if (spark) {
      const last = pts[pts.length - 1];
      out += `<circle cx="${x(ts(last.date))}" cy="${y(last.value)}" r="2.5" style="fill:${s.color}" vector-effect="non-scaling-stroke"/>`;
      continue;
    }
    const showLabels = pts.length <= 14;
    for (const p of pts) {
      const out_ = p.status === "hoch" || p.status === "niedrig";
      const cx = x(ts(p.date));
      const cy = y(p.value);
      out += `<g class="pt"><circle cx="${cx}" cy="${cy}" r="${out_ ? 5.5 : 4.5}" class="${out_ ? "dot bad" : "dot"}" style="${out_ ? "" : `fill:${s.color}`}"/>`;
      out += `<circle cx="${cx}" cy="${cy}" r="14" class="hit"><title>${esc(`${fmtDate(p.date)} · ${fmtNum(p.value)} ${unit} · ${s.name}${p.label ? ` · ${p.label}` : ""}`)}</title></circle>`;
      if (showLabels) out += `<text x="${cx}" y="${cy - 10}" class="vlab">${esc(fmtNum(p.value))}</text>`;
      out += `</g>`;
    }
  }
  out += "</svg>";
  return out;
}

const STYLE = `
:host { display:block; min-height:100%; background: var(--primary-background-color); color: var(--primary-text-color);
  font-family: var(--paper-font-body1_-_font-family, Roboto, system-ui, sans-serif); --bw-lab: var(--primary-color, #03a9f4);
  --bw-dev: var(--warning-color, #ff9800); --bw-good: var(--success-color, #43a047); --bw-bad: var(--error-color, #db4437);
  --bw-opt: var(--accent-color, #b388ff); }
* { box-sizing: border-box; }
.toolbar { display:flex; align-items:center; gap:8px; height:56px; padding:0 12px; background: var(--app-header-background-color, var(--primary-color));
  color: var(--app-header-text-color, #fff); position: sticky; top:0; z-index:2; border-bottom: 1px solid var(--divider-color); }
.toolbar .title { font-size:20px; font-weight:400; margin-right:auto; white-space:nowrap; }
.toolbar button { color: inherit; }
.persons { display:flex; gap:4px; flex-wrap:wrap; }
.pill { border:1px solid currentColor; background:transparent; border-radius:16px; padding:4px 12px; font: inherit; font-size:14px; cursor:pointer; opacity:.75; color:inherit; }
.pill.on { opacity:1; background: rgba(255,255,255,.18); font-weight:500; }
main { padding: 16px; max-width: 1280px; margin: 0 auto; }
.actions { display:flex; gap:8px; flex-wrap:wrap; margin-bottom:16px; align-items:center; }
.btn { background: var(--primary-color); color: var(--text-primary-color, #fff); border:none; border-radius:8px; padding:9px 16px;
  font: inherit; font-size:14px; font-weight:500; cursor:pointer; display:inline-flex; align-items:center; gap:6px; }
.btn.flat { background: transparent; color: var(--primary-color); border:1px solid var(--divider-color); }
.btn.danger { background: var(--bw-bad); }
.btn.small { padding:5px 10px; font-size:13px; }
.btn:disabled { opacity:.5; cursor:default; }
.spacer { flex:1; }
.chips { display:flex; gap:6px; flex-wrap:wrap; }
.chip { border:1px solid var(--divider-color); background: var(--card-background-color); color: var(--primary-text-color); border-radius:16px;
  padding:4px 12px; font: inherit; font-size:13px; cursor:pointer; }
.chip.on { background: var(--primary-color); color: var(--text-primary-color,#fff); border-color: var(--primary-color); }
.summary { display:grid; grid-template-columns: repeat(auto-fit, minmax(160px,1fr)); gap:12px; margin-bottom:20px; }
.card { background: var(--card-background-color, #fff); border-radius: var(--ha-card-border-radius, 12px);
  box-shadow: var(--ha-card-box-shadow, none); border: 1px solid var(--divider-color); }
.stat { padding:14px 16px; }
.stat .k { font-size:13px; color: var(--secondary-text-color); }
.stat .v { font-size:24px; margin-top:4px; }
h2 { font-size:16px; font-weight:500; margin: 22px 0 10px; color: var(--secondary-text-color); text-transform: uppercase; letter-spacing:.04em; }
.grid { display:grid; grid-template-columns: repeat(auto-fill, minmax(230px,1fr)); gap:12px; }
.tile { padding:14px 16px 10px; cursor:pointer; transition: transform .08s; display:flex; flex-direction:column; gap:4px; }
.tile:hover { border-color: var(--primary-color); }
.tile .name { font-size:14px; color: var(--secondary-text-color); display:flex; gap:6px; align-items:center; }
.tile .val { font-size:26px; font-weight:400; }
.tile .val small { font-size:13px; color: var(--secondary-text-color); margin-left:4px; }
.tile .meta { display:flex; gap:8px; align-items:center; font-size:12px; color: var(--secondary-text-color); flex-wrap:wrap; }
.badge { font-size:11px; border-radius:10px; padding:2px 8px; font-weight:500; white-space:nowrap; }
.badge.normal { background: color-mix(in srgb, var(--bw-good) 18%, transparent); color: var(--bw-good); }
.badge.hoch, .badge.niedrig { background: color-mix(in srgb, var(--bw-bad) 18%, transparent); color: var(--bw-bad); }
.badge.unbekannt { background: var(--secondary-background-color); color: var(--secondary-text-color); }
.badge.dev { background: color-mix(in srgb, var(--bw-dev) 18%, transparent); color: var(--bw-dev); }
.delta.up::before { content:"▲ "; } .delta.down::before { content:"▼ "; }
svg.spark { width:100%; height:44px; margin-top:4px; }
svg.chart { width:100%; height:auto; display:block; }
.band { fill: var(--bw-good); opacity:.12; }
.optband { fill: var(--bw-opt); opacity:.16; }
.optline { stroke: var(--bw-opt); stroke-width:1.5; stroke-dasharray: 5 4; opacity:.9; }
.badge.opt-in { background: color-mix(in srgb, var(--bw-opt) 20%, transparent); color: var(--bw-opt); }
.badge.opt-out { background: transparent; color: var(--bw-opt); border:1px dashed var(--bw-opt); }
.legend i.optband { height:10px; opacity:.45; background: var(--bw-opt); }
.unitsel { display:inline-flex; gap:4px; margin-left:8px; vertical-align:middle; }
.opts { display:flex; flex-direction:column; gap:10px; margin-top:14px; }
.opts label.row { flex-direction:row; align-items:center; gap:8px; font-size:14px; color: var(--primary-text-color); }
.opts input[type=radio], .opts input[type=checkbox] { width:auto; }
.warn { background: color-mix(in srgb, var(--bw-dev) 14%, transparent); color: var(--primary-text-color); border-radius:8px; padding:10px 12px; margin:12px 0; font-size:14px; }
line.gl { stroke: var(--divider-color); stroke-width:1; }
line.axis { stroke: var(--secondary-text-color); opacity:.5; }
.ylab { fill: var(--secondary-text-color); font-size:12px; text-anchor:end; }
.xlab { fill: var(--secondary-text-color); font-size:12px; text-anchor:middle; }
.vlab { fill: var(--primary-text-color); font-size:11px; text-anchor:middle; }
.line { fill:none; stroke-width:2.5; stroke-linejoin:round; stroke-linecap:round; }
svg.spark .line { stroke-width:2; }
.dot { stroke: var(--card-background-color,#fff); stroke-width:2; }
.dot.bad { fill: var(--bw-bad); }
.hit { fill: transparent; cursor: default; }
.pt:hover .dot { r: 7; }
.detail-head { display:flex; align-items:flex-start; gap:12px; flex-wrap:wrap; margin-bottom:12px; }
.detail-head h1 { font-size:24px; font-weight:400; margin:0; }
.detail-head .sub { color: var(--secondary-text-color); font-size:14px; margin-top:4px; }
.panel { padding:16px; margin-bottom:16px; }
.legend { display:flex; gap:16px; font-size:13px; color: var(--secondary-text-color); margin-top:8px; flex-wrap:wrap; align-items:center; }
.legend i { display:inline-block; width:18px; height:3px; border-radius:2px; vertical-align:middle; margin-right:6px; }
.legend i.band { height:10px; opacity:.35; background: var(--bw-good); }
table { width:100%; border-collapse: collapse; font-size:14px; }
th { text-align:left; font-weight:500; color: var(--secondary-text-color); font-size:12px; text-transform:uppercase; padding:8px; border-bottom:1px solid var(--divider-color); }
td { padding:8px; border-bottom:1px solid var(--divider-color); vertical-align:middle; }
td.num { font-variant-numeric: tabular-nums; }
.tablewrap { overflow-x:auto; }
.iconbtn { background:none; border:none; color: var(--secondary-text-color); cursor:pointer; font-size:13px; padding:4px 8px; border-radius:6px; }
.iconbtn:hover { background: var(--secondary-background-color); }
.iconbtn.confirm { color: var(--bw-bad); font-weight:500; }
form .row, .rowgrid { display:grid; grid-template-columns: 2fr 1fr 0.9fr 0.8fr 0.8fr 32px; gap:8px; align-items:end; margin-bottom:8px; }
label { display:flex; flex-direction:column; gap:4px; font-size:12px; color: var(--secondary-text-color); }
input, select, textarea { font: inherit; font-size:15px; padding:9px 10px; border-radius:8px; border:1px solid var(--divider-color);
  background: var(--secondary-background-color, var(--card-background-color)); color: var(--primary-text-color); min-width:0; width:100%; }
input:focus, select:focus { outline: 2px solid var(--primary-color); outline-offset: -1px; }
.fields { display:grid; grid-template-columns: repeat(auto-fit, minmax(180px,1fr)); gap:12px; margin-bottom:16px; }
.unit { font-size:12px; color: var(--secondary-text-color); min-height:16px; }
.customf { display:none; grid-column: 1 / -1; grid-template-columns: 2fr 1fr; gap:8px; }
.customf.show { display:grid; }
.err { background: color-mix(in srgb, var(--bw-bad) 12%, transparent); color: var(--bw-bad); border-radius:8px; padding:10px 12px; margin:12px 0; font-size:14px; white-space:pre-line; }
.ok { background: color-mix(in srgb, var(--bw-good) 12%, transparent); color: var(--bw-good); border-radius:8px; padding:10px 12px; margin:12px 0; font-size:14px; }
.drop { border:2px dashed var(--divider-color); border-radius:12px; padding:40px 16px; text-align:center; cursor:pointer; color: var(--secondary-text-color); transition: all .1s; }
.drop.over { border-color: var(--primary-color); background: color-mix(in srgb, var(--primary-color) 8%, transparent); color: var(--primary-text-color); }
.drop .big { font-size:40px; line-height:1; margin-bottom:8px; }
.empty { text-align:center; padding:48px 16px; color: var(--secondary-text-color); }
.empty .big { font-size:48px; }
.hint { font-size:13px; color: var(--secondary-text-color); line-height:1.5; }
.toast { position:fixed; left:50%; bottom:24px; transform:translateX(-50%); background: var(--primary-text-color); color: var(--primary-background-color);
  padding:10px 18px; border-radius:8px; font-size:14px; z-index:10; box-shadow: 0 4px 16px rgba(0,0,0,.3); }
.rangeedit { display:flex; gap:8px; align-items:end; flex-wrap:wrap; margin-top:8px; }
.rangeedit input { width:110px; }
@media (max-width: 640px) {
  main { padding: 12px; }
  form .row, .rowgrid { grid-template-columns: 1fr 1fr; }
  .rowgrid .mk { grid-column: 1 / -1; }
  .hide-narrow { display:none; }
}
`;

class BlutwertePanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._s = {
      people: [], catalog: [], groups: [], person: null, data: null,
      view: "overview", marker: null, filter: "alle", period: "all",
      loading: true, error: null, confirmDel: null, editRange: false,
      importState: null, addPrefill: null,
    };
    this._rowSeq = 0;
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (this._menu) this._menu.hass = hass;
    if (first) this._init();
  }
  get hass() { return this._hass; }
  set narrow(n) { this._narrow = n; if (this._menu) this._menu.narrow = n; }
  set panel(p) { this._panel = p; }

  async _init() {
    const root = this.shadowRoot;
    root.innerHTML = `<style>${STYLE}</style>
      <div class="toolbar"><span id="menu"></span><div class="title">Blutwerte</div><div class="persons" id="persons"></div></div>
      <main id="content"></main>`;
    if (customElements.get("ha-menu-button")) {
      this._menu = document.createElement("ha-menu-button");
      this._menu.hass = this._hass;
      this._menu.narrow = this._narrow;
      root.getElementById("menu").appendChild(this._menu);
    }
    root.addEventListener("click", (e) => this._onClick(e));
    root.addEventListener("change", (e) => this._onChange(e));
    this._render();
    try {
      const res = await this._ws({ type: "blutwerte/people" });
      Object.assign(this._s, { people: res.people, catalog: res.catalog, groups: res.groups });
      let stored = null;
      try { stored = localStorage.getItem("blutwerte_person"); } catch (_) {}
      const pick = res.people.find((p) => p.entry_id === stored) || res.people[0];
      if (pick) await this._selectPerson(pick.entry_id);
      else { this._s.loading = false; this._render(); }
    } catch (err) {
      this._s.loading = false;
      this._s.error = err.message || String(err);
      this._render();
    }
  }

  _ws(msg) { return this._hass.callWS(msg); }

  async _selectPerson(entryId) {
    this._s.person = entryId;
    try { localStorage.setItem("blutwerte_person", entryId); } catch (_) {}
    await this._reload();
  }

  async _reload() {
    this._s.loading = true;
    this._render();
    try {
      this._s.data = await this._ws({ type: "blutwerte/data", entry_id: this._s.person });
      this._s.error = null;
    } catch (err) {
      this._s.error = err.message || String(err);
    }
    this._s.loading = false;
    this._render();
  }

  _toast(text) {
    const t = document.createElement("div");
    t.className = "toast";
    t.textContent = text;
    this.shadowRoot.appendChild(t);
    setTimeout(() => t.remove(), 2800);
  }

  // ------------------------------------------------------------ Daten-Helfer

  _series() {
    // marker -> {labor: [...], geraet: [...]}
    const by = {};
    for (const r of this._s.data?.results || []) {
      (by[r.marker] ||= { labor: [], geraet: [] })[r.source].push(r);
    }
    return by;
  }

  _marker(key) {
    return this._s.data?.markers?.[key] || { key, name: key, unit: "", group: "Eigene Werte" };
  }

  // ------------------------------------------------------------------ Render

  _render() {
    const s = this._s;
    const persons = this.shadowRoot.getElementById("persons");
    if (persons) {
      persons.innerHTML =
        s.people.length > 1
          ? s.people.map((p) => `<button class="pill ${p.entry_id === s.person ? "on" : ""}" data-action="person" data-id="${esc(p.entry_id)}">${esc(p.name)}</button>`).join("")
          : s.people.length === 1 ? `<span class="hide-narrow">${esc(s.people[0].name)}</span>` : "";
    }
    const c = this.shadowRoot.getElementById("content");
    if (!c) return;
    if (s.error && !s.data) {
      c.innerHTML = `<div class="err">${esc(s.error)}</div>`;
      return;
    }
    if (s.loading && !s.data) {
      c.innerHTML = `<div class="empty">Lade …</div>`;
      return;
    }
    if (!s.people.length) {
      c.innerHTML = `<div class="empty"><div class="big">🩸</div><p>Noch keine Person eingerichtet – oder du hast keinen Zugriff.</p>
        <p class="hint">Einstellungen → Geräte &amp; Dienste → Integration hinzufügen → <b>Blutwerte</b></p></div>`;
      return;
    }
    const view = { overview: this._viewOverview, detail: this._viewDetail, add: this._viewAdd, import: this._viewImport }[s.view];
    c.innerHTML = (s.error ? `<div class="err">${esc(s.error)}</div>` : "") + view.call(this);
    if (s.view === "import") this._wireDrop();
    if (s.view === "add") this._syncAllRows();
  }

  _viewOverview() {
    const s = this._s;
    const series = this._series();
    const keys = Object.keys(series);
    const header = `<div class="actions">
        <button class="btn" data-action="go-add">＋ Befund eintragen</button>
        <button class="btn flat" data-action="go-import">⇪ Datei importieren</button>
        <button class="btn flat" data-action="export">⇩ Export</button>
        <span class="spacer"></span>
        ${keys.length ? `<div class="chips">
          <button class="chip ${s.filter === "alle" ? "on" : ""}" data-action="filter" data-v="alle">Alle</button>
          <button class="chip ${s.filter === "auffaellig" ? "on" : ""}" data-action="filter" data-v="auffaellig">Auffällig</button>
          <button class="chip ${s.filter === "ziel" ? "on" : ""}" data-action="filter" data-v="ziel">Außerhalb Ziel</button>
        </div>` : ""}
      </div>`;
    if (!keys.length) {
      return header + `<div class="card empty"><div class="big">🩸</div><p>Noch keine Werte eingetragen.</p>
        <p class="hint">Trag einen Befund ein oder importiere eine CSV-/Excel-Datei mit deinen bisherigen Werten.</p></div>`;
    }

    const latestOf = (k) => {
      const lab = series[k].labor;
      const dev = series[k].geraet;
      const main = lab.length ? lab : dev;
      return { main, last: main[main.length - 1], prev: main[main.length - 2], hasDev: dev.length > 0, onlyDev: !lab.length };
    };
    const all = (s.data.results || []);
    const lastDate = all.length ? all.reduce((a, r) => (r.date > a ? r.date : a), "") : null;
    const outCount = keys.filter((k) => ["hoch", "niedrig"].includes(latestOf(k).last.status)).length;
    const optKeys = keys.filter((k) => latestOf(k).last.optimal_status);
    const optOut = optKeys.filter((k) => latestOf(k).last.optimal_status === "ausserhalb_ziel").length;

    let html = header + `<div class="summary">
      <div class="card stat"><div class="k">Erfasste Werte</div><div class="v">${keys.length}</div></div>
      <div class="card stat"><div class="k">Einträge gesamt</div><div class="v">${all.length}</div></div>
      <div class="card stat"><div class="k">Letzter Eintrag</div><div class="v">${fmtDate(lastDate)}</div></div>
      <div class="card stat"><div class="k">Außerhalb Normbereich</div><div class="v" style="color:${outCount ? "var(--bw-bad)" : "var(--bw-good)"}">${outCount}</div></div>
      ${optKeys.length ? `<div class="card stat"><div class="k">Im Zielbereich</div><div class="v" style="color:var(--bw-opt)">${optKeys.length - optOut} / ${optKeys.length}</div></div>` : ""}
    </div>`;

    const groups = [...s.groups];
    for (const g of groups) {
      let ks = keys.filter((k) => this._marker(k).group === g);
      if (s.filter === "auffaellig") ks = ks.filter((k) => ["hoch", "niedrig"].includes(latestOf(k).last.status));
      if (s.filter === "ziel") ks = ks.filter((k) => latestOf(k).last.optimal_status === "ausserhalb_ziel");
      if (!ks.length) continue;
      const order = s.catalog.map((c) => c.key);
      ks.sort((a, b) => (order.indexOf(a) + 1 || 999) - (order.indexOf(b) + 1 || 999) || a.localeCompare(b));
      html += `<h2>${esc(g)}</h2><div class="grid">`;
      for (const k of ks) {
        const mk = this._marker(k);
        const { main, last, prev, hasDev, onlyDev } = latestOf(k);
        let delta = "";
        if (prev) {
          const d = last.value - prev.value;
          if (Math.abs(d) > 1e-9) delta = `<span class="delta ${d > 0 ? "up" : "down"}">${fmtNum(Math.abs(Number(d.toFixed(4))))}</span>`;
        }
        const spark = main.length > 1
          ? chartSvg([{ points: main, color: onlyDev ? "var(--bw-dev)" : "var(--bw-lab)", name: "" }],
              { width: 200, height: 44, spark: true, refLow: last.ref_low, refHigh: last.ref_high, optLow: mk.opt_low, optHigh: mk.opt_high })
          : "";
        html += `<div class="card tile" data-action="open" data-k="${esc(k)}">
          <div class="name">${esc(mk.name)} ${onlyDev ? '<span class="badge dev">Messgerät</span>' : hasDev ? '<span class="badge dev">+ Gerät</span>' : ""}</div>
          <div class="val">${fmtNum(last.value)}<small>${esc(mk.unit)}</small></div>
          <div class="meta"><span class="badge ${esc(last.status)}">${esc(STATUS_LABEL[last.status] || last.status)}</span>${optBadge(last)}
            <span>${fmtDate(last.date)}</span>${delta}<span>· ${main.length}×</span></div>
          ${spark}
        </div>`;
      }
      html += `</div>`;
    }
    if (s.filter === "auffaellig" && !outCount) html += `<div class="card empty"><p>Alle zuletzt gemessenen Werte liegen im Normbereich.</p></div>`;
    if (s.filter === "ziel" && !optOut) html += `<div class="card empty"><p>${optKeys.length ? "Alle Werte mit Zielbereich liegen im Ziel." : "Noch keine Zielbereiche festgelegt – auf der Detailseite eines Werts unter „Zielbereich“."}</p></div>`;
    return html;
  }

  _viewDetail() {
    const s = this._s;
    const k = s.marker;
    const mk = this._marker(k);
    const ser = this._series()[k] || { labor: [], geraet: [] };
    const lab = ser.labor;
    const dev = ser.geraet;
    const latest = (lab.length ? lab : dev).slice(-1)[0];
    const refLow = latest ? latest.ref_low : mk.ref_low;
    const refHigh = latest ? latest.ref_high : mk.ref_high;

    const cutoff = { "1y": 365, "3y": 3 * 365, "5y": 5 * 365 }[s.period];
    const within = (arr) => (cutoff ? arr.filter((r) => ts(r.date) >= Date.now() - cutoff * 864e5) : arr);
    const series = [];
    if (lab.length) series.push({ points: within(lab).map((r) => ({ ...r, label: r.note })), color: "var(--bw-lab)", name: "Labor" });
    if (dev.length) series.push({ points: within(dev).map((r) => ({ ...r, label: r.note })), color: "var(--bw-dev)", name: "Messgerät", dashed: true });
    const hasPts = series.some((x) => x.points.length);

    const rangeSrc = mk.custom_range ? "eigener Bereich" : "Standard";
    const edit = (kind) => {
      const lo = kind === "optimal" ? mk.opt_low : mk.ref_low;
      const hi = kind === "optimal" ? mk.opt_high : mk.ref_high;
      const isSet = kind === "optimal" ? lo != null || hi != null : mk.custom_range;
      return `<div class="rangeedit">
          <label>${kind === "optimal" ? "Ziel" : "Norm"} unten<input id="rlow" inputmode="decimal" value="${esc(fmtNum(lo))}"></label>
          <label>${kind === "optimal" ? "Ziel" : "Norm"} oben<input id="rhigh" inputmode="decimal" value="${esc(fmtNum(hi))}"></label>
          <button class="btn small" data-action="range-save">Speichern</button>
          ${isSet ? `<button class="btn flat small" data-action="range-reset">${kind === "optimal" ? "Zielbereich entfernen" : `Standard (${esc(rangeText(mk.default_low, mk.default_high, ""))})`}</button>` : ""}
          <button class="btn flat small" data-action="range-cancel">Abbrechen</button>
        </div>
        <div class="hint" style="margin-top:6px">${kind === "optimal"
          ? "Dein persönlicher Optimal-/Zielbereich. Wird zusätzlich zum Normbereich angezeigt und bewertet."
          : "Gilt für alle Einträge ohne eigenen Bereich vom Befund."} Angaben in ${esc(mk.unit)}.</div>`;
    };
    const hasOpt = mk.opt_low != null || mk.opt_high != null;
    const rangeBox = s.editRange
      ? edit(s.editRange)
      : `<button class="iconbtn" data-action="range-edit" data-kind="normal">Normbereich: ${esc(rangeText(mk.ref_low, mk.ref_high, mk.unit))} (${rangeSrc}) ✎</button>
         <button class="iconbtn" data-action="range-edit" data-kind="optimal" style="color:var(--bw-opt)">${hasOpt ? `Zielbereich: ${esc(rangeText(mk.opt_low, mk.opt_high, mk.unit))} ✎` : "＋ Zielbereich festlegen"}</button>`;
    const unitSel = (mk.units || []).length > 1
      ? `<span class="unitsel">${mk.units.map((u) => `<button class="chip ${u === mk.unit ? "on" : ""}" data-action="unit" data-u="${esc(u)}">${esc(u)}</button>`).join("")}</span>`
      : "";

    const rows = [...lab, ...dev].sort((a, b) => (b.date + b.time).localeCompare(a.date + a.time));
    const table = rows.map((r) => `<tr>
        <td>${fmtDate(r.date)}</td>
        <td class="num"><b>${fmtNum(r.value)}</b> ${esc(mk.unit)}${r.raw_unit && r.raw_unit !== mk.unit ? `<div class="hint">eingetragen: ${fmtNum(r.raw_value)} ${esc(r.raw_unit)}</div>` : ""}</td>
        <td>${r.source === "geraet" ? '<span class="badge dev">Messgerät</span>' : "Labor"}</td>
        <td><span class="badge ${esc(r.status)}">${esc(STATUS_LABEL[r.status] || r.status)}</span> ${optBadge(r)}</td>
        <td class="hide-narrow">${esc(rangeText(r.ref_low, r.ref_high, ""))}${r.own_range ? " *" : ""}</td>
        <td class="hide-narrow">${esc(r.note || "")}</td>
        <td style="text-align:right"><button class="iconbtn ${s.confirmDel === r.id ? "confirm" : ""}" data-action="del" data-id="${esc(r.id)}">${s.confirmDel === r.id ? "Wirklich löschen?" : "Löschen"}</button></td>
      </tr>`).join("");

    let diffNote = "";
    if (lab.length && dev.length) {
      // Paare Labor/Gerät innerhalb von 3 Tagen
      const diffs = [];
      for (const d of dev) {
        const near = lab.find((l) => Math.abs(ts(l.date) - ts(d.date)) <= 3 * 864e5);
        if (near) diffs.push(d.value - near.value);
      }
      if (diffs.length) {
        const avg = diffs.reduce((a, b) => a + b, 0) / diffs.length;
        diffNote = `<div class="hint" style="margin-top:8px">Messgerät vs. Labor (Messungen höchstens 3 Tage auseinander, ${diffs.length} Paar${diffs.length > 1 ? "e" : ""}): im Schnitt <b>${avg >= 0 ? "+" : "−"}${fmtNum(Math.abs(Number(avg.toFixed(3))))} ${esc(mk.unit)}</b></div>`;
      }
    }

    return `<div class="actions"><button class="btn flat" data-action="back">← Übersicht</button><span class="spacer"></span>
        <button class="btn" data-action="go-add" data-k="${esc(k)}">＋ Wert eintragen</button></div>
      <div class="detail-head"><div><h1>${esc(mk.name)}${unitSel}</h1>
        <div class="sub">${latest ? `Zuletzt <b>${fmtNum(latest.value)} ${esc(mk.unit)}</b> am ${fmtDate(latest.date)} · ` : ""}${rows.length} Einträge</div>
        <div>${rangeBox}</div></div></div>
      <div class="card panel">
        <div class="chips" style="margin-bottom:8px">
          ${[["1y", "1 Jahr"], ["3y", "3 Jahre"], ["5y", "5 Jahre"], ["all", "Alles"]].map(([v, l]) => `<button class="chip ${s.period === v ? "on" : ""}" data-action="period" data-v="${v}">${l}</button>`).join("")}
        </div>
        ${hasPts ? chartSvg(series, { refLow, refHigh, optLow: mk.opt_low, optHigh: mk.opt_high, unit: mk.unit,
            ...((this.clientWidth || 1000) < 640 ? { width: 420, height: 280 } : {}) }) : `<div class="empty">Keine Werte in diesem Zeitraum.</div>`}
        <div class="legend">
          ${lab.length ? '<span><i style="background:var(--bw-lab)"></i>Labor</span>' : ""}
          ${dev.length ? '<span><i style="background:var(--bw-dev)"></i>Messgerät</span>' : ""}
          ${refLow != null || refHigh != null ? `<span><i class="band"></i>Normbereich ${esc(rangeText(refLow, refHigh, mk.unit))}</span>` : ""}
          ${hasOpt ? `<span><i class="optband"></i>Zielbereich ${esc(rangeText(mk.opt_low, mk.opt_high, mk.unit))}</span>` : ""}
          <span><i style="background:var(--bw-bad);height:8px;width:8px;border-radius:50%"></i>außerhalb</span>
        </div>
        ${diffNote}
      </div>
      <div class="card panel tablewrap"><table>
        <thead><tr><th>Datum</th><th>Wert</th><th>Quelle</th><th>Status</th><th class="hide-narrow">Referenz</th><th class="hide-narrow">Notiz</th><th></th></tr></thead>
        <tbody>${table}</tbody></table>
        ${rows.some((r) => r.own_range) ? '<div class="hint" style="margin-top:8px">* Referenzbereich vom jeweiligen Befund</div>' : ""}
      </div>`;
  }

  _markerOptions(selected) {
    const s = this._s;
    const custom = Object.values(s.data?.markers || {}).filter((m) => m.custom);
    let html = `<option value="">– Wert wählen –</option>`;
    for (const g of s.groups) {
      const items = g === "Eigene Werte" ? custom : s.catalog.filter((c) => c.group === g);
      if (!items.length) continue;
      html += `<optgroup label="${esc(g)}">` + items.map((m) => `<option value="${esc(m.key)}" ${m.key === selected ? "selected" : ""}>${esc(m.name)}</option>`).join("") + `</optgroup>`;
    }
    html += `<option value="__new">＋ Eigener neuer Wert …</option>`;
    return html;
  }

  _rowHtml(marker = "") {
    const id = ++this._rowSeq;
    return `<div class="rowgrid" data-row="${id}">
      <label class="mk">Wert<select data-field="marker" data-role="marker">${this._markerOptions(marker)}</select></label>
      <label>Messwert<input data-field="value" inputmode="decimal" placeholder="z. B. 44,5"></label>
      <label>Einheit<select data-field="unitsel" data-role="unit"></select></label>
      <label>Ref. unten<input data-field="ref_low" inputmode="decimal" placeholder="optional"></label>
      <label>Ref. oben<input data-field="ref_high" inputmode="decimal" placeholder="optional"></label>
      <button class="iconbtn" title="Zeile entfernen" data-action="row-del" data-row="${id}" style="margin-bottom:6px">✕</button>
      <div class="customf" data-custom>
        <label>Name des neuen Werts<input data-field="marker_name" placeholder="z. B. Omega-3-Index"></label>
        <label>Einheit<input data-field="unit" placeholder="z. B. %"></label>
      </div>
    </div>`;
  }

  _viewAdd() {
    const pre = this._s.addPrefill;
    const p = this._s.people.find((x) => x.entry_id === this._s.person);
    return `<div class="actions"><button class="btn flat" data-action="back">← Zurück</button></div>
      <div class="card panel">
        <h1 style="font-size:22px;font-weight:400;margin:0 0 4px">Befund eintragen${p ? ` · ${esc(p.name)}` : ""}</h1>
        <p class="hint" style="margin-top:0">Alle Werte eines Befunds auf einmal: Datum der Blutabnahme einmal angeben, dann pro Zeile einen Wert. Referenzbereiche vom Befund sind optional – ohne gilt der Normbereich aus den Einstellungen.</p>
        <div class="fields">
          <label>Datum der Blutabnahme<input type="date" id="f-date" value="${todayIso()}" max="${todayIso()}"></label>
          <label>Uhrzeit (optional)<input type="time" id="f-time"></label>
          <label>Quelle<select id="f-source"><option value="labor">Labor</option><option value="geraet">Messgerät (z. B. FORA)</option></select></label>
          <label>Notiz (optional)<input id="f-note" placeholder="z. B. nüchtern, Hausarzt"></label>
        </div>
        <div id="rows">${this._rowHtml(pre || "")}</div>
        <button class="btn flat small" data-action="row-add">＋ Weiterer Wert</button>
        <div id="add-err"></div>
        <div class="actions" style="margin-top:16px;margin-bottom:0"><span class="spacer"></span>
          <button class="btn flat" data-action="back">Abbrechen</button>
          <button class="btn" data-action="add-save" id="add-save">Speichern</button></div>
      </div>`;
  }

  _syncRow(row) {
    const sel = row.querySelector('[data-role="marker"]');
    const key = sel.value;
    const unitSel = row.querySelector('[data-role="unit"]');
    const cust = row.querySelector("[data-custom]");
    cust.classList.toggle("show", key === "__new");
    unitSel.disabled = !key || key === "__new";
    if (key && key !== "__new") {
      const mk = this._marker(key);
      const cat = this._s.catalog.find((c) => c.key === key);
      const opts = (mk.units && mk.units.length ? mk.units : cat?.units) || [mk.unit || cat?.unit || ""];
      const pref = mk.unit || cat?.unit;
      unitSel.innerHTML = opts.map((u) => `<option value="${esc(u)}" ${u === pref ? "selected" : ""}>${esc(u)}</option>`).join("");
      const lo = row.querySelector('[data-field="ref_low"]');
      const hi = row.querySelector('[data-field="ref_high"]');
      lo.placeholder = mk.ref_low != null ? fmtNum(mk.ref_low) : "optional";
      hi.placeholder = mk.ref_high != null ? fmtNum(mk.ref_high) : "optional";
    } else unitSel.innerHTML = "<option>–</option>";
  }

  _syncAllRows() {
    this.shadowRoot.querySelectorAll("[data-row].rowgrid").forEach((r) => this._syncRow(r));
  }

  async _saveAdd() {
    const root = this.shadowRoot;
    const errBox = root.getElementById("add-err");
    const errs = [];
    const items = [];
    root.querySelectorAll(".rowgrid").forEach((row, i) => {
      const f = (n) => row.querySelector(`[data-field="${n}"]`)?.value?.trim() ?? "";
      const key = f("marker");
      const val = parseNum(f("value"));
      if (!key && val === null) return; // leere Zeile
      const n = i + 1;
      if (!key) return errs.push(`Zeile ${n}: Wert auswählen`);
      if (val === null || Number.isNaN(val)) return errs.push(`Zeile ${n}: Messwert fehlt oder ist keine Zahl`);
      const item = { marker: key, value: val };
      if (key !== "__new" && f("unitsel")) item.unit = f("unitsel");
      for (const r of ["ref_low", "ref_high"]) {
        const v = parseNum(f(r));
        if (Number.isNaN(v)) return errs.push(`Zeile ${n}: Referenz ist keine Zahl`);
        if (v !== null) item[r] = v;
      }
      if (key === "__new") {
        const name = f("marker_name");
        const unit = f("unit");
        const slug = slugify(name);
        if (!name || !unit || !slug) return errs.push(`Zeile ${n}: für einen neuen Wert Name und Einheit angeben`);
        Object.assign(item, { marker: slug, marker_name: name, unit });
      }
      items.push(item);
    });
    if (!items.length && !errs.length) errs.push("Mindestens einen Wert eintragen");
    const date = root.getElementById("f-date").value;
    if (!date) errs.push("Datum fehlt");
    if (errs.length) {
      errBox.innerHTML = `<div class="err">${esc(errs.join("\n"))}</div>`;
      return;
    }
    const btn = root.getElementById("add-save");
    btn.disabled = true;
    try {
      const msg = { type: "blutwerte/add", entry_id: this._s.person, date, source: root.getElementById("f-source").value, items };
      const t = root.getElementById("f-time").value;
      if (t) msg.time = t.length === 5 ? `${t}:00` : t;
      const note = root.getElementById("f-note").value.trim();
      if (note) msg.note = note;
      const res = await this._ws(msg);
      this._toast(`${res.added} ${res.added === 1 ? "Wert" : "Werte"} gespeichert`);
      const back = this._s.addPrefill && this._s.marker ? "detail" : "overview";
      this._s.view = back;
      this._s.addPrefill = null;
      await this._reload();
    } catch (err) {
      btn.disabled = false;
      errBox.innerHTML = `<div class="err">${esc(err.message || String(err))}</div>`;
    }
  }

  _viewImport() {
    const st = this._s.importState || {};
    let body = "";
    if (st.busy) body = `<div class="empty">${esc(st.busy)}</div>`;
    else if (st.preview) {
      const p = st.preview;
      const rows = p.preview.slice(0, 200).map((r) => `<tr><td>${fmtDate(r.date)}</td><td>${esc(r.name)}</td>
        <td class="num">${fmtNum(r.value)} ${esc(r.unit)}</td><td>${esc(SOURCE_LABEL[r.source] || r.source)}</td>
        <td class="hide-narrow">${esc(r.ref_low != null || r.ref_high != null ? rangeText(r.ref_low, r.ref_high, "") : "")}</td>
        <td class="hide-narrow">${esc(r.note || "")}</td></tr>`).join("");
      const newM = Object.values(p.new_markers || {});
      const layoutName = { lang: "Langformat", breit: "Breitformat", gedreht: "gedrehtes Format: Werte in Zeilen, Daten in Spalten" }[p.layout] || p.layout;
      const opt = Object.values(p.optimal || {});
      body = `<div class="ok"><b>${p.would_import}</b> neue Einträge erkannt (${esc(layoutName)}, ${p.rows_in_file} Werte in der Datei${p.skipped_duplicates ? `, ${p.skipped_duplicates} schon vorhanden` : ""}).</div>
        ${p.replace && p.existing ? `<div class="warn">⚠ <b>Alles ersetzen</b> ist aktiv: Die <b>${p.existing}</b> vorhandenen Einträge dieser Person werden gelöscht und durch die Datei ersetzt.</div>` : ""}
        ${opt.length ? `<p class="hint"><b>Zielbereiche</b> (${opt.length}): ${esc(opt.map((o) => `${o.name} ${rangeText(o.low, o.high, o.unit)}`).join(" · "))}</p>` : ""}
        ${(p.skipped_without_values || []).length ? `<p class="hint">Ohne Messwerte übersprungen: ${esc(p.skipped_without_values.join(", "))}</p>` : ""}
        ${newM.length ? `<p class="hint">Neue eigene Werte: ${esc(newM.map((m) => `${m.name} (${m.unit})`).join(", "))}</p>` : ""}
        ${p.would_import ? `<div class="tablewrap"><table><thead><tr><th>Datum</th><th>Wert</th><th>Messwert</th><th>Quelle</th><th class="hide-narrow">Referenz</th><th class="hide-narrow">Notiz</th></tr></thead><tbody>${rows}</tbody></table></div>
          ${p.preview.length > 200 ? `<p class="hint">… und ${p.preview.length - 200} weitere</p>` : ""}` : ""}
        <div class="actions" style="margin-top:16px"><span class="spacer"></span>
          <button class="btn flat" data-action="import-reset">Andere Datei</button>
          ${p.would_import || p.replace || opt.length ? `<button class="btn ${p.replace && p.existing ? "danger" : ""}" data-action="import-confirm">${p.replace && p.existing ? "Ersetzen und " : ""}${p.would_import} Einträge importieren</button>` : ""}</div>`;
    } else {
      body = `<div class="drop" id="drop"><div class="big">⇪</div>
          <div><b>CSV- oder Excel-Datei hierher ziehen</b></div><div class="hint">oder klicken zum Auswählen</div></div>
        <input type="file" id="file" accept=".csv,.txt,.xlsx,.xlsm" hidden>
        <div class="opts">
          <div class="hint" style="margin:0">Spalten „Ref. min/max“ bzw. „Referenz“ in der Datei sind …</div>
          <label class="row"><input type="radio" name="refmode" value="labor" ${st.refMode === "optimal" ? "" : "checked"}> Laborreferenz (Normbereich vom Befund)</label>
          <label class="row"><input type="radio" name="refmode" value="optimal" ${st.refMode === "optimal" ? "checked" : ""}> meine Optimal-/Zielwerte</label>
          <label class="row"><input type="checkbox" id="skipdup" ${st.skip === false ? "" : "checked"}> Doppelte Einträge überspringen</label>
          <label class="row"><input type="checkbox" id="replace" ${st.replace ? "checked" : ""}> Alles ersetzen: vorhandene Einträge dieser Person vorher löschen (Neuimport)</label>
        </div>
        ${st.errors?.length ? `<div class="err"><b>Die Datei enthält Fehler – es wurde nichts gespeichert:</b>\n${esc(st.errors.slice(0, 15).join("\n"))}${st.errors.length > 15 ? `\n… und ${st.errors.length - 15} weitere` : ""}</div>` : ""}
        <details style="margin-top:16px"><summary class="hint" style="cursor:pointer">Welche Formate gehen?</summary>
        <div class="hint"><p><b>Langformat</b> – eine Zeile pro Messwert:<br><code>Datum;Parameter;Messwert;Einheit;Quelle;Referenz;Notiz</code><br><code>02.12.2026;Hämoglobin;15,1;g/dL;Labor;13,5 - 17,5;nüchtern</code></p>
        <p><b>Breitformat</b> – eine Zeile pro Befund, eine Spalte pro Wert:<br><code>Datum;Hb;Hkt;Ferritin [ng/mL];Quelle</code><br><code>02.12.2026;15,1;44,5;112;Labor</code></p>
        <p><b>Gedreht</b> – eine Zeile pro Wert, eine Spalte pro Datum (typische Excel-Verlaufsliste):<br><code>Parameter;Einheit;Ref. min;Ref. max;14.03.2014;06.02.2019;…</code><br>Zusätzliche Spalten wie „Letzter Wert“ oder „Kosten“ werden ignoriert, Zellkommentare werden zu Notizen, Text über einer Datumsspalte (z. B. „TRT Start“) wird Notiz für diesen Tag.</p>
        <p>Namen wie auf dem Befund (Hb, Hkt, GPT (ALT), Gamma-GT …), Komma oder Punkt, Datum 02.12.2026 oder 2026-12-02. Einheiten wie nmol/l oder mmol/l werden erkannt und umgerechnet. Zielbereiche über Spalten „Opt_min/Opt_max“ oder „Ziel“. Quelle leer = Labor, „FORA“/„Messgerät“ = Messgerät. Ein Export lässt sich direkt wieder importieren.</p></div></details>`;
    }
    const p = this._s.people.find((x) => x.entry_id === this._s.person);
    return `<div class="actions"><button class="btn flat" data-action="back">← Übersicht</button></div>
      <div class="card panel"><h1 style="font-size:22px;font-weight:400;margin:0 0 12px">Datei importieren${p ? ` · ${esc(p.name)}` : ""}</h1>${body}</div>`;
  }

  _wireDrop() {
    const drop = this.shadowRoot.getElementById("drop");
    const input = this.shadowRoot.getElementById("file");
    if (!drop) return;
    drop.addEventListener("click", () => input.click());
    drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("over"); });
    drop.addEventListener("dragleave", () => drop.classList.remove("over"));
    drop.addEventListener("drop", (e) => {
      e.preventDefault();
      drop.classList.remove("over");
      const f = e.dataTransfer?.files?.[0];
      if (f) this._upload(f);
    });
    input.addEventListener("change", () => input.files[0] && this._upload(input.files[0]));
  }

  async _upload(file) {
    const root = this.shadowRoot;
    const skip = root.getElementById("skipdup")?.checked !== false;
    const replace = !!root.getElementById("replace")?.checked;
    const refMode = root.querySelector('input[name="refmode"]:checked')?.value || "labor";
    const keep = { skip, replace, refMode };
    this._s.importState = { busy: `„${file.name}“ wird geprüft …`, ...keep };
    this._render();
    try {
      const fd = new FormData();
      fd.append("file", file);
      const resp = await this._hass.fetchWithAuth("/api/file_upload", { method: "POST", body: fd });
      if (!resp.ok) throw new Error(`Upload fehlgeschlagen (${resp.status})`);
      const { file_id } = await resp.json();
      const res = await this._ws({ type: "blutwerte/import", entry_id: this._s.person, file_id, skip_duplicates: skip, ref_mode: refMode, replace });
      this._s.importState = res.errors?.length ? { errors: res.errors, ...keep } : { preview: res, ...keep };
    } catch (err) {
      this._s.importState = { errors: [err.message || String(err)], ...keep };
    }
    this._render();
  }

  async _confirmImport() {
    const p = this._s.importState.preview;
    this._s.importState = { busy: "Importiere …" };
    this._render();
    try {
      const res = await this._ws({ type: "blutwerte/import_confirm", entry_id: this._s.person, token: p.token });
      this._toast(`${res.imported} Einträge importiert${p.replace && p.existing ? " (vorherige ersetzt)" : ""}`);
      this._s.importState = null;
      this._s.view = "overview";
      await this._reload();
    } catch (err) {
      this._s.importState = { errors: [err.message || String(err)] };
      this._render();
    }
  }

  async _export() {
    try {
      const res = await this._ws({ type: "blutwerte/export", entry_id: this._s.person });
      const blob = new Blob(["﻿" + res.csv], { type: "text/csv;charset=utf-8" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = res.filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 2000);
    } catch (err) {
      this._toast(`Export fehlgeschlagen: ${err.message || err}`);
    }
  }

  // ---------------------------------------------------------------- Events

  _onChange(e) {
    const t = e.target;
    if (t.matches('[data-role="marker"]')) this._syncRow(t.closest(".rowgrid"));
  }

  async _onClick(e) {
    const el = e.target.closest("[data-action]");
    if (!el) return;
    const a = el.dataset.action;
    const s = this._s;
    if (a !== "del") s.confirmDel = null;
    switch (a) {
      case "person":
        if (el.dataset.id !== s.person) {
          s.view = "overview";
          s.importState = null;
          await this._selectPerson(el.dataset.id);
        }
        return;
      case "open":
        Object.assign(s, { view: "detail", marker: el.dataset.k, editRange: false });
        break;
      case "back":
        s.view = s.view === "add" && s.addPrefill && s.marker ? "detail" : "overview";
        s.addPrefill = null;
        s.importState = null;
        break;
      case "filter":
        s.filter = el.dataset.v;
        break;
      case "period":
        s.period = el.dataset.v;
        break;
      case "go-add":
        s.addPrefill = el.dataset.k || null;
        s.view = "add";
        break;
      case "go-import":
        s.view = "import";
        s.importState = null;
        break;
      case "export":
        return this._export();
      case "row-add":
        this.shadowRoot.getElementById("rows").insertAdjacentHTML("beforeend", this._rowHtml());
        return;
      case "row-del": {
        const rows = this.shadowRoot.querySelectorAll(".rowgrid");
        if (rows.length > 1) this.shadowRoot.querySelector(`.rowgrid[data-row="${el.dataset.row}"]`)?.remove();
        return;
      }
      case "add-save":
        return this._saveAdd();
      case "del":
        if (s.confirmDel !== el.dataset.id) {
          s.confirmDel = el.dataset.id;
          break;
        }
        s.confirmDel = null;
        try {
          await this._ws({ type: "blutwerte/delete", entry_id: s.person, result_id: el.dataset.id });
          this._toast("Eintrag gelöscht");
          await this._reload();
          if (!this._series()[s.marker]) { s.view = "overview"; this._render(); }
        } catch (err) {
          this._toast(err.message || String(err));
        }
        return;
      case "range-edit":
        s.editRange = el.dataset.kind || "normal";
        break;
      case "unit":
        try {
          await this._ws({ type: "blutwerte/set_display_unit", entry_id: s.person, marker: s.marker, unit: el.dataset.u });
          await this._reload();
        } catch (err) {
          this._toast(err.message || String(err));
        }
        return;
      case "range-cancel":
        s.editRange = false;
        break;
      case "range-save":
      case "range-reset": {
        const msg = { type: "blutwerte/set_range", entry_id: s.person, marker: s.marker, kind: s.editRange || "normal" };
        if (a === "range-save") {
          const lo = parseNum(this.shadowRoot.getElementById("rlow").value);
          const hi = parseNum(this.shadowRoot.getElementById("rhigh").value);
          if (Number.isNaN(lo) || Number.isNaN(hi)) return this._toast("Bitte Zahlen eingeben");
          if (lo === null && hi === null) return this._toast("Mindestens eine Grenze angeben");
          if (lo !== null) msg.low = lo;
          if (hi !== null) msg.high = hi;
        }
        try {
          await this._ws(msg);
          s.editRange = false;
          await this._reload();
        } catch (err) {
          this._toast(err.message || String(err));
        }
        return;
      }
      case "import-reset":
        s.importState = null;
        break;
      case "import-confirm":
        return this._confirmImport();
      default:
        return;
    }
    this._render();
  }
}

customElements.define("blutwerte-panel", BlutwertePanel);
