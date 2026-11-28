"""Builds the imperial / Elo fork of mb26-dev/ha-tropical-weather (v1.5.6).

Reads ../twc-src/src/card.src.js, applies checked replacements, writes card.us.js.
Every replacement must match exactly once, so an upstream change fails loudly.
"""
import sys
from pathlib import Path

UP = Path(sys.argv[1] if len(sys.argv) > 1 else "../ha-tropical-weather")  # upstream checkout
src = (UP / "src/card.src.js").read_text(encoding="utf-8")


def rep(old, new, count=1):
    global src
    n = src.count(old)
    if n != count:
        sys.exit(f"patch failed ({n} matches, want {count}):\n{old[:200]}")
    src = src.replace(old, new)


# ---------------------------------------------------------------- unit layer
rep(
    "function num(v) { const n = parseFloat(v); return Number.isFinite(n) ? n : null; }",
    r'''function num(v) { const n = parseFloat(v); return Number.isFinite(n) ? n : null; }

// ---- imperial fork: everything inside the card stays metric; values are converted on the
// way in (states + forecasts) and on the way out (display helpers below).
let US = false;
const K = { "°F": [(v) => (v - 32) * 5 / 9, "°C"], "mph": [(v) => v * 1.609344, "km/h"], "m/s": [(v) => v * 3.6, "km/h"], "kn": [(v) => v * 1.852, "km/h"], "ft/s": [(v) => v * 1.09728, "km/h"],
  "inHg": [(v) => v * 33.8639, "hPa"], "mmHg": [(v) => v * 1.33322, "hPa"], "psi": [(v) => v * 68.9476, "hPa"], "mbar": [(v) => v, "hPa"], "Pa": [(v) => v / 100, "hPa"], "kPa": [(v) => v * 10, "hPa"],
  "in": [(v) => v * 25.4, "mm"], "cm": [(v) => v * 10, "mm"], "mi": [(v) => v * 1.609344, "km"], "ft": [(v) => v * 0.0003048, "km"], "yd": [(v) => v * 0.0009144, "km"], "m": [(v) => v / 1000, "km"] };
const cvt = (v, unit) => { const n = num(v); return n === null || !K[unit] ? v : K[unit][0](n); };
const WX_UNITS = { temperature_unit: ["temperature", "apparent_temperature", "dew_point", "templow", "native_temperature"], pressure_unit: ["pressure"], wind_speed_unit: ["wind_speed", "wind_gust_speed"], visibility_unit: ["visibility"], precipitation_unit: ["precipitation"] };
function metricRow(row, a) {
  const o = { ...row };
  for (const [uk, keys] of Object.entries(WX_UNITS)) { const u = a[uk]; if (!K[u]) continue; for (const k of keys) if (o[k] !== undefined && o[k] !== null) o[k] = cvt(o[k], u); }
  return o;
}
const _metricCache = new WeakMap();
function metricState(id, st) {
  if (!st) return st;
  const hit = _metricCache.get(st); if (hit) return hit;
  let out = st;
  const a = st.attributes || {};
  if (id.startsWith("weather.")) {
    const na = metricRow(a, a);
    for (const uk of Object.keys(WX_UNITS)) if (K[a[uk]]) na[uk] = K[a[uk]][1];
    out = { ...st, attributes: na };
  } else if (K[a.unit_of_measurement] && a.unit_of_measurement !== "m") {
    out = { ...st, state: num(st.state) === null ? st.state : String(cvt(st.state, a.unit_of_measurement)), attributes: { ...a, unit_of_measurement: K[a.unit_of_measurement][1] } };
  }
  _metricCache.set(st, out);
  return out;
}
function metricHass(hass) {
  const states = new Proxy(hass.states, { get: (t, id) => (typeof id === "string" ? metricState(id, t[id]) : t[id]) });
  return Object.create(hass, { states: { value: states } });
}
// display helpers (input metric)
const dT = (c) => (c === null || c === undefined ? c : US ? c * 9 / 5 + 32 : c);
const dTd = (c) => (US ? c * 9 / 5 : c); // temperature difference
const dW = (k) => (k === null || k === undefined ? k : US ? k / 1.609344 : k);
const dD = (k) => (k === null || k === undefined ? k : US ? k / 1.609344 : k);
const uW = () => (US ? " mph" : " km/h");
const uD = () => (US ? " mi" : " km");
const fR = (mm) => (US ? `${(mm / 25.4).toFixed(2)} in` : `${mm.toFixed(1)} mm`);
const fRn = (mm) => (US ? (mm / 25.4).toFixed(2) : mm.toFixed(1));
const fP = (h) => (US ? (h / 33.8639).toFixed(2) : String(Math.round(h)));
const uP = () => (US ? " inHg" : " hPa");''',
)

# ---------------------------------------------------------------- hass wrapper / forecasts
rep(
    "  set hass(hass) {\n    const first = !this._hass;\n    this._hass = hass;",
    "  set hass(hass) {\n    const first = !this._hass;\n    this._rawHass = hass;\n    this._hass = metricHass(hass);",
)
rep("    if (this._radarEl) this._radarEl.hass = hass;", "    for (const el of Object.values(this._embeds || {})) el.hass = hass;")
rep(
    "const sub = (id, type, cb) => this._hass.connection.subscribeMessage((ev) => { cb(ev.forecast || []); this._render(); },",
    "const sub = (id, type, cb) => this._hass.connection.subscribeMessage((ev) => { const ra = (this._rawHass.states[id] || {}).attributes || {}; cb((ev.forecast || []).map((r) => metricRow(r, ra))); this._render(); },",
)
# lightning history comes straight from the recorder in the sensor's own unit
rep(
    "const pts = (r[id] || []).map((x) => ({ t: (x.lu || x.lc) * 1000, d: num(x.s) })).filter((x) => x.d !== null);",
    "const lu = ((this._rawHass.states[id] || {}).attributes || {}).unit_of_measurement;\n          const pts = (r[id] || []).map((x) => ({ t: (x.lu || x.lc) * 1000, d: num(cvt(x.s, lu)) })).filter((x) => x.d !== null);",
)
rep("this._subs = [];\n    this._lastKey = \"\";\n  }", "this._subs = [];\n    this._lastKey = \"\";\n    this._embeds = {};\n  }")

# config defaults
rep("      radar_card: null,", "      radar_card: null,\n      extra_tabs: [],\n      default_tab: \"hourly\",\n      tab_reset: 0,\n      units: \"auto\",\n      cyclone_distance: null,\n      wide_layout: 1100,")
rep("    this._lastKey = \"\";\n  }\n\n  getCardSize()", "    this._lastKey = \"\";\n    this._tab = this._config.default_tab || \"hourly\";\n  }\n\n  getCardSize()")
rep("c.cyclone, c.wind_gust,", "c.cyclone, c.cyclone_distance, c.wind_gust,")

# ---------------------------------------------------------------- time formats (12 h in US mode)
rep(
    '  _fmtTime(d) { return new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: this._tz() }).format(d); }',
    '  _fmtTime(d) { return US ? new Intl.DateTimeFormat("en-US", { hour: "numeric", minute: "2-digit", timeZone: this._tz() }).format(d) : new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: this._tz() }).format(d); }\n'
    '  _hhTxt(t) { return US ? new Intl.DateTimeFormat("en-US", { hour: "numeric", timeZone: this._tz() }).format(new Date(t)).replace(" AM", "a").replace(" PM", "p") : this._hh(t); }',
)
rep(
    '  _fmtHour(d) { return new Intl.DateTimeFormat("en-GB", { hour: "2-digit", hourCycle: "h23", timeZone: this._tz() }).format(d).replace(/\\D/g, "") + ":00"; }',
    '  _fmtHour(d) { return US ? new Intl.DateTimeFormat("en-US", { hour: "numeric", timeZone: this._tz() }).format(d) : new Intl.DateTimeFormat("en-GB", { hour: "2-digit", hourCycle: "h23", timeZone: this._tz() }).format(d).replace(/\\D/g, "") + ":00"; }',
)
rep("const span = (w) => `${w.start <= Date.now() ? T(\"now\") : this._hh(w.start)}–${this._hh(w.end + 3600000)}`;",
    "const span = (w) => `${w.start <= Date.now() ? T(\"now\") : this._hhTxt(w.start)}–${this._hhTxt(w.end + 3600000)}`;")
rep("`${day}${this._hh(rows[i].t)}–${this._hh(rows[j].t + 3600000)}`", "`${day}${this._hhTxt(rows[i].t)}–${this._hhTxt(rows[j].t + 3600000)}`")
rep('labels += `<text x="${cx}" y="${base + 22}" class="lbl">${i === 0 ? T("now") : this._fmtHour(d).slice(0, 2)}</text>`;',
    'labels += `<text x="${cx}" y="${base + 22}" class="lbl">${i === 0 ? T("now") : US ? this._hhTxt(d) : this._fmtHour(d).slice(0, 2)}</text>`;')

# ---------------------------------------------------------------- display conversions
rep('<b style="color:${pl[1]}">${Math.round(asNow)}°</b>', '<b style="color:${pl[1]}">${Math.round(dT(asNow))}°</b>')
rep("${T(\"models_agree\", { n: most, m })} · ${mm.toFixed(1)} mm`", "${T(\"models_agree\", { n: most, m })} · ${fR(mm)}`")
rep("${T(\"peak\", { p: Math.round(peak) })} · ${mm.toFixed(1)} mm`", "${T(\"peak\", { p: Math.round(peak) })} · ${fR(mm)}`")
rep(
    '''      { k: "temperature", label: T("temperature"), unit: "°", dec: 1 },
      { k: "wind_speed", label: T("wind"), unit: " km/h", dec: 0 },
      { k: "humidity", label: T("humidity"), unit: " %", dec: 0 },
      { k: "pressure", label: T("pressure"), unit: " hPa", dec: 0 },''',
    '''      { k: "temperature", label: T("temperature"), unit: "°", dec: 1, f: dT, fd: dTd },
      { k: "wind_speed", label: T("wind"), unit: uW(), dec: 0, f: dW, fd: dW },
      { k: "humidity", label: T("humidity"), unit: " %", dec: 0 },
      { k: "pressure", label: T("pressure"), unit: uP(), dec: US ? 2 : 0, f: (h) => (US ? h / 33.8639 : h), fd: (h) => (US ? h / 33.8639 : h) },''',
)
rep("title=\"${esc(x.n)}: ${x.v.toFixed(m.dec)}${m.unit}\"", "title=\"${esc(x.n)}: ${(m.f ? m.f(x.v) : x.v).toFixed(m.dec)}${m.unit}\"")
rep("title=\"${T(\"measured\")}: ${local[m.k].toFixed(m.dec)}${m.unit}\"", "title=\"${T(\"measured\")}: ${(m.f ? m.f(local[m.k]) : local[m.k]).toFixed(m.dec)}${m.unit}\"")
rep('<b>${shown.toFixed(m.dec)}${m.unit}</b><em class="${agree ? "ag" : "dg"}">${agree ? T("agree") : "± " + (spread / 2).toFixed(m.dec)}</em>',
    '<b>${(m.f ? m.f(shown) : shown).toFixed(m.dec)}${m.unit}</b><em class="${agree ? "ag" : "dg"}">${agree ? T("agree") : "± " + (m.fd ? m.fd(spread / 2) : spread / 2).toFixed(m.dec)}</em>')
rep('class="tv">${Math.round(temps[i])}°</text>', 'class="tv">${Math.round(dT(temps[i]))}°</text>')
rep('<b>${mm.toFixed(1)}</b></span>', '<b>${fRn(mm)}</b></span>')
rep('<span class="dlo">${tl !== null ? Math.round(tl) + "°" : ""}</span>', '<span class="dlo">${tl !== null ? Math.round(dT(tl)) + "°" : ""}</span>')
rep('<span class="dhi">${Math.round(th)}°</span>', '<span class="dhi">${Math.round(dT(th))}°</span>')
rep('${ws !== null && ws >= 20 ? "💨 " + Math.round(ws) : ""}', '${ws !== null && ws >= 20 ? "💨 " + Math.round(dW(ws)) : ""}')
rep('<div class="rng"><span>${Math.round(lo)}°</span>', '<div class="rng"><span>${Math.round(dT(lo))}°</span>')
rep('</i><span>${Math.round(hi)}°</span></div>', '</i><span>${Math.round(dT(hi))}°</span></div>')
rep('${T("max")} ${Math.round(peak)}${gpk !== null ? ` · ${T("gust")} ${Math.round(gpk)}` : ""} km/h</span>',
    '${T("max")} ${Math.round(dW(peak))}${gpk !== null ? ` · ${T("gust")} ${Math.round(dW(gpk))}` : ""}${uW()}</span>')
rep('${T("gust")} ${Math.round(gust)} km/h</span>', '${T("gust")} ${Math.round(dW(gust))}${uW()}</span>')
rep('<b>${ws !== null ? Math.round(ws) : "–"}<small> km/h</small></b>', '<b>${ws !== null ? Math.round(dW(ws)) : "–"}<small>${uW()}</small></b>')
rep('<span class="wh">${th !== null ? Math.round(th) + "°" : "–"}</span>', '<span class="wh">${th !== null ? Math.round(dT(th)) + "°" : "–"}</span>')
rep('<span class="wl">${tl !== null ? Math.round(tl) + "°" : ""}</span>', '<span class="wl">${tl !== null ? Math.round(dT(tl)) + "°" : ""}</span>')
# tides: heights are shown in the sensor's own unit (ft for US NOAA stations)
rep('class="pv">${x.h.toFixed(1)} m</text>', 'class="pv">${x.h.toFixed(1)}${this._tideU()}</text>')
rep('${T("now")} ${tide.now.toFixed(2)} m ·', '${T("now")} ${tide.now.toFixed(1)}${this._tideU()} ·')
rep('(${tide.next.h.toFixed(2)} m)</span>', '(${tide.next.h.toFixed(1)}${this._tideU()})</span>')
rep('<b>${tide.now.toFixed(1)}<small> m</small></b>', '<b>${tide.now.toFixed(1)}<small>${this._tideU()}</small></b>')
# hero + tiles
rep('<div class="temp">${temp !== null ? temp.toFixed(1) : "–"}<sup>°C', '<div class="temp">${temp !== null ? dT(temp).toFixed(1) : "–"}<sup>${US ? "°F" : "°C"}')
rep('${T("feels_like")} <b style="color:${hl.c}">${hi !== null ? Math.round(hi) + "°" : "–"}</b>', '${T("feels_like")} <b style="color:${hl.c}">${hi !== null ? Math.round(dT(hi)) + "°" : "–"}</b>')
rep('<b style="color:${hl.c}">${hi !== null ? Math.round(hi) + "°" : "–"}</b><span class="ts">${hl.t}</span>', '<b style="color:${hl.c}">${hi !== null ? Math.round(dT(hi)) + "°" : "–"}</b><span class="ts">${hl.t}</span>')
rep('<b>${dp !== null ? dp.toFixed(0) + "°" : "–"}</b>', '<b>${dp !== null ? dT(dp).toFixed(0) + "°" : "–"}</b>')
rep('<b>${Math.round(pShown)}<small> hPa</small></b><span class="ts">${pt ? `${pt.arrow} ${pt.t > 0 ? "+" : ""}${pt.t.toFixed(1)} / 3 h',
    '<b>${fP(pShown)}<small>${uP()}</small></b><span class="ts">${pt ? `${pt.arrow} ${pt.t > 0 ? "+" : ""}${US ? (pt.t / 33.8639).toFixed(2) : pt.t.toFixed(1)} / 3 h')
rep('<b>${lt.d.toFixed(0)}<small> km</small></b>', '<b>${dD(lt.d).toFixed(0)}<small>${uD()}</small></b>')
rep('<b>${sea.toFixed(1)}°</b>', '<b>${dT(sea).toFixed(1)}°</b>')
rep('${cyc.dist !== null ? ` · ${T("km_away", { d: Math.round(cyc.dist) })}` : ""}', '${cyc.dist !== null ? ` · ${US ? Math.round(dD(cyc.dist)) + " mi away" : T("km_away", { d: Math.round(cyc.dist) })}` : ""}')
rep('${T("lightning")} <b>${lt.d.toFixed(0)} km</b>', '${T("lightning")} <b>${dD(lt.d).toFixed(0)}${uD()}</b>')

# ---------------------------------------------------------------- Hurricane Tracker style cyclone sensors
rep(
    '''    if (!s || ["unknown", "unavailable", "none", "", "None"].includes(s.state)) return null;
    const a = s.attributes || {};
    const dist = num(a.distance_km ?? a.distance ?? a.distance_to_home_km);''',
    '''    if (!s || ["unknown", "unavailable", "none", "", "None", "clear", "off"].includes(s.state)) return null;
    const a = s.attributes || {};
    const dist = this._config.cyclone_distance ? this._num(this._config.cyclone_distance) : num(a.distance_km ?? a.distance ?? a.distance_to_home_km);''',
)

# ---------------------------------------------------------------- NWS Alerts integration (Alerts list attribute)
rep(
    '''    for (const id of this._alertIds()) {
      const st = this._state(id);
      if (!st) continue;
      const at = st.attributes || {};''',
    '''    const entries = [];
    for (const id0 of this._alertIds()) {
      const s0 = this._state(id0);
      if (!s0) continue;
      const L = s0.attributes && s0.attributes.Alerts;
      if (Array.isArray(L)) L.forEach((x, i) => entries.push([id0 + "#" + i, { state: "on", last_changed: s0.last_changed, attributes: {
        headline: x.Headline || x.Event, event: x.Event, description: x.Description, instruction: x.Instruction, severity: x.Severity,
        expires: x.Ends || x.Expires, onset: x.Onset, web: x.URL, sent: x.Sent, areaDesc: x.AreasAffected, status: x.Status || "Actual", sender_name: x.SenderName || "National Weather Service" } }]));
      else entries.push([id0, s0]);
    }
    for (const [id, st] of entries) {
      const at = st.attributes || {};''',
)

# ---------------------------------------------------------------- NOAA Tides style sensor (next high/low only)
rep(
    '''    if (!s || !Array.isArray(s.attributes.predictions)) return null;
    const p = s.attributes.predictions.map(''',
    '''    if (!s) return null;
    let pred = s.attributes.predictions;
    const at = s.attributes;
    if (!Array.isArray(pred) && at.high_tide_time && at.low_tide_time) {
      // NOAA Tides: only the next high and low are known; repeat them every 12 h 25 min (semi-diurnal)
      const hi = { t: Date.parse(at.high_tide_time), h: num(at.high_tide_height), type: "high" }, lo = { t: Date.parse(at.low_tide_time), h: num(at.low_tide_height), type: "low" };
      const C = 44700000;
      pred = [];
      for (let k = -3; k <= 3; k++) for (const x of [hi, lo]) pred.push({ time: new Date(x.t + k * C).toISOString(), height: x.h, type: x.type, est: k !== 0 });
    }
    if (!Array.isArray(pred)) return null;
    const p = pred.map(''',
)
rep(
    "  _tideNow() {",
    "  _tideU() { const u = (this._rawHass && this._rawHass.states[this._config.tide] || {}).attributes; return \" \" + ((u && u.unit_of_measurement) || this._config.tide_unit || (US ? \"ft\" : \"m\")); }\n\n  _tideNow() {",
)

# ---------------------------------------------------------------- embedded tabs (radar_card + extra_tabs)
rep(
    '''  async _ensureRadar() {
    if (this._radarEl || !this._config.radar_card || this._radarLoading) return;
    this._radarLoading = true;
    try {
      const helpers = await window.loadCardHelpers();
      const el = await helpers.createCardElement(this._config.radar_card);
      el.hass = this._hass;
      this._radarEl = el;
      if (this._root) this._root.radar.appendChild(el);
    } catch (e) {
      if (this._root) this._root.radar.innerHTML = `<div class="empty">${T("radar_error")}</div>`;
    }
    this._radarLoading = false;
  }''',
    '''  _embedCfg(k) {
    if (k === "radar") return this._config.radar_card;
    const m = /^x(\\d+)$/.exec(k);
    return m ? ((this._config.extra_tabs || [])[+m[1]] || {}).card : null;
  }
  async _ensureEmbed(k) {
    this._loading = this._loading || {};
    const cfg = this._embedCfg(k);
    if (!cfg || this._embeds[k] || this._loading[k]) return;
    this._loading[k] = true;
    try {
      const helpers = await window.loadCardHelpers();
      const el = await helpers.createCardElement(cfg);
      el.hass = this._rawHass;
      el.dataset.k = k;
      el.style.display = this._tab === k ? "" : "none";
      this._embeds[k] = el;
      if (this._root) this._root.radar.appendChild(el);
    } catch (e) {
      if (this._root) this._root.radar.insertAdjacentHTML("beforeend", `<div class="empty" data-k="${k}">${T("radar_error")}</div>`);
    }
    this._loading[k] = false;
  }''',
)
rep(
    '''].filter(([k]) => (k !== "tide" || c.tide) && (k !== "radar" || c.radar_card));''',
    '''].filter(([k]) => (k !== "tide" || c.tide) && (k !== "radar" || c.radar_card) && !(c.hide_tabs || []).includes(k));
    (c.extra_tabs || []).forEach((x, i) => tabs.push(["x" + i, esc(x.name || "Tab " + (i + 1))]));
    if (!tabs.some(([k]) => k === this._tab)) this._tab = tabs[0][0];''',
)
rep('    else if (this._tab === "radar") body = "";', '    else if (this._tab === "radar" || /^x\\d+$/.test(this._tab)) body = "";')
rep(
    '''    this._root.radar.style.display = this._tab === "radar" ? "block" : "none";
    if (this._tab === "radar") this._ensureRadar();''',
    '''    const emb = this._tab === "radar" || /^x\\d+$/.test(this._tab);
    this._root.radar.style.display = emb ? "block" : "none";
    for (const el of this._root.radar.children) el.style.display = el.dataset.k === this._tab ? "" : "none";
    if (emb) this._ensureEmbed(this._tab);''',
)
# tab clicks: optional return to the default tab after a while (wall panels)
rep(
    '''const b = e.target.closest("button[data-tab]"); if (b) { this._tab = b.dataset.tab; this._render(); return; }''',
    '''const b = e.target.closest("button[data-tab]"); if (b) { this._tab = b.dataset.tab; this._render(); this._armReset(); return; }''',
)
rep(
    "  _embedCfg(k) {",
    '''  _armReset() {
    clearTimeout(this._resetT);
    const s = num(this._config.tab_reset);
    if (s && this._tab !== this._config.default_tab) this._resetT = setTimeout(() => { this._tab = this._config.default_tab; this._render(); }, s * 1000);
  }

  _embedCfg(k) {''',
)

# ---------------------------------------------------------------- wide two-column layout (wall panels)
# left: sky + content, right: tabs + tab body + embedded cards
rep(
    '''this.shadowRoot.innerHTML = `<style>${TropicalWeatherCard.styles}</style><ha-card><div class="hero"><div class="skyhost"></div><div class="overlay"></div></div><div class="content"></div><div class="radar"></div></ha-card>`;
      this._root = { sky: this.shadowRoot.querySelector(".skyhost"), overlay: this.shadowRoot.querySelector(".overlay"), content: this.shadowRoot.querySelector(".content"), radar: this.shadowRoot.querySelector(".radar") };''',
    '''this.shadowRoot.innerHTML = `<style>${TropicalWeatherCard.styles}${US_STYLES}</style><ha-card><div class="cols"><div class="lcol"><div class="hero"><div class="skyhost"></div><div class="overlay"></div></div><div class="content"></div></div><div class="rcol"><div class="side"></div><div class="radar"></div></div></div></ha-card>`;
      this._root = { sky: this.shadowRoot.querySelector(".skyhost"), overlay: this.shadowRoot.querySelector(".overlay"), content: this.shadowRoot.querySelector(".content"), side: this.shadowRoot.querySelector(".side"), radar: this.shadowRoot.querySelector(".radar"), card: this.shadowRoot.querySelector("ha-card") };
      this._root.side.addEventListener("click", (e) => { const b = e.target.closest("button[data-tab]"); if (b) { this._tab = b.dataset.tab; this._render(); this._armReset(); } });''',
)
rep(
    '''      <div class="tabs">${tabs.map(([k, l]) => `<button data-tab="${k}" class="${this._tab === k ? "on" : ""}">${l}</button>`).join("")}</div>
      <div class="body">${body}</div>`;''',
    '''`;
    this._root.side.innerHTML = `<div class="tabs">${tabs.map(([k, l]) => `<button data-tab="${k}" class="${this._tab === k ? "on" : ""}">${l}</button>`).join("")}</div>
      <div class="body">${body}</div>`;
    this._root.card.classList.toggle("wide", (this._root.card.clientWidth || 0) >= (num(c.wide_layout) || 1e9));''',
)
# units mode is decided per render
rep(
    "    LANG = this._lang();\n    const c = this._config;\n    const wid = this._activeWeather();",
    "    LANG = this._lang();\n    const c = this._config;\n    US = c.units === \"imperial\" || (c.units !== \"metric\" && !!(this._rawHass.config && this._rawHass.config.unit_system && this._rawHass.config.unit_system.temperature === \"°F\"));\n    const wid = this._activeWeather();",
)
# re-render when the card width crosses the wide threshold
rep(
    "this._ro = new ResizeObserver((en) => { const w = en[0].contentRect.width; const b = this._colsFor(w); this._cw = w; if (b !== this._colsNow) this._render(); });\n        this._ro.observe(this._root.content);",
    "this._ro = new ResizeObserver((en) => { const w = en[0].contentRect.width; const b = this._colsFor(w); this._cw = w; if (b !== this._colsNow) this._render(); });\n        this._ro.observe(this._root.content);\n        this._ro2 = new ResizeObserver(() => { const wide = (this._root.card.clientWidth || 0) >= (num(this._config.wide_layout) || 1e9); if (wide !== this._root.card.classList.contains(\"wide\")) this._render(); });\n        this._ro2.observe(this._root.card);",
)

# ---------------------------------------------------------------- registration under a new name
rep(
    'customElements.define("tropical-weather-card", TropicalWeatherCard);\nwindow.customCards = window.customCards || [];\nwindow.customCards.push({ type: "tropical-weather-card", name: "Tropical Weather Card", description: "A weather card built for the tropics: heat index, rain outlook, thunderstorm tracking, tides and day planning in 19 languages", preview: true });',
    'const US_STYLES = `\n  ha-card.wide .cols { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, var(--twc-right, 1.15fr)); align-items: start; }\n  ha-card.wide .rcol { border-left: 1px solid rgba(255,255,255,.06); min-height: 100%; }\n  .tabs { flex-wrap: wrap; }\n`;\nif (!customElements.get("tropical-weather-card-us")) customElements.define("tropical-weather-card-us", TropicalWeatherCard);\nwindow.customCards = window.customCards || [];\nwindow.customCards.push({ type: "tropical-weather-card-us", name: "Tropical Weather Card (US / wall panel)", description: "Fork of mb26-dev/ha-tropical-weather with imperial units, NWS Alerts, NOAA Tides, Hurricane Tracker and extra embedded tabs", preview: false });',
)
rep("console.info(`%c TROPICAL-WEATHER-CARD %c v${TWC_VERSION} `", "console.info(`%c TROPICAL-WEATHER-CARD-US %c v${TWC_VERSION}-us2 `")

i18n = (UP / "src/i18n.js").read_text(encoding="utf-8") + "\n" + (UP / "src/tile_icons.js").read_text(encoding="utf-8")
out = Path(__file__).resolve().parent.parent / "dist/tropical-weather-card-us.js"
out.write_text(src.replace("/*__I18N__*/", i18n.rstrip() + "\n"), encoding="utf-8")
print(out, "written")
