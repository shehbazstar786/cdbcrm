// FPN extras: traffic on the main roads and live Lahore weather with air quality.
// Live traffic colours need a free TomTom key (set VITE_TOMTOM_KEY in Vercel). Without it the map shows the
// main roads with moving flow lines, labelled as a road view, never as live traffic.
import { BRAND } from './brand.js';

const TOMTOM_KEY = import.meta.env.VITE_TOMTOM_KEY || '';
export const LIVE_TRAFFIC = Boolean(TOMTOM_KEY);
const MAIN = ['motorway', 'trunk', 'primary', 'secondary'];

// Dash patterns that, stepped through, make the dashes look like they travel along the road.
const DASH = [[0, 4, 3], [0.5, 4, 2.5], [1, 4, 2], [1.5, 4, 1.5], [2, 4, 1], [2.5, 4, 0.5], [3, 4, 0],
  [0, 0.5, 3, 3.5], [0, 1, 3, 3], [0, 1.5, 3, 2.5], [0, 2, 3, 2], [0, 2.5, 3, 1.5], [0, 3, 3, 1], [0, 3.5, 3, 0.5]];
let dashTimer = null, step = 0;

export function addTrafficLayers(map, before) {
  if (LIVE_TRAFFIC) {
    map.addSource('traffic', { type: 'raster', tileSize: 256, attribution: 'Traffic © TomTom',
      tiles: [`https://api.tomtom.com/traffic/map/4/tile/flow/relative0/{z}/{x}/{y}.png?key=${TOMTOM_KEY}&tileSize=256&thickness=8`] });
    map.addLayer({ id: 'traffic-live', type: 'raster', source: 'traffic', minzoom: 9, layout: { visibility: 'none' }, paint: { 'raster-opacity': 0.95 } }, before);
  }
  const width = (k) => ['interpolate', ['exponential', 1.5], ['zoom'], 10, ['match', ['get', 'class'], ['motorway', 'trunk'], 1.6 * k, 0.9 * k], 17, ['match', ['get', 'class'], ['motorway', 'trunk'], 9 * k, 6 * k]];
  map.addLayer({ id: 'flow-base', type: 'line', source: 'omt', 'source-layer': 'transportation', layout: { visibility: 'none', 'line-cap': 'round', 'line-join': 'round' },
    filter: ['in', ['get', 'class'], ['literal', MAIN]],
    paint: { 'line-color': ['match', ['get', 'class'], ['motorway', 'trunk'], '#e8590c', '#f59f00'], 'line-opacity': 0.35, 'line-width': width(1.6), 'line-blur': 2 } }, before);
  map.addLayer({ id: 'flow-dash', type: 'line', source: 'omt', 'source-layer': 'transportation', layout: { visibility: 'none', 'line-cap': 'butt' },
    filter: ['in', ['get', 'class'], ['literal', MAIN]],
    paint: { 'line-color': ['match', ['get', 'class'], ['motorway', 'trunk'], '#fff3bf', '#ffe8cc'], 'line-opacity': 0.95, 'line-width': width(0.6), 'line-dasharray': DASH[0] } }, before);
}

export function setTraffic(map, on) {
  const vis = on ? 'visible' : 'none';
  if (LIVE_TRAFFIC) map.setLayoutProperty('traffic-live', 'visibility', vis);
  for (const id of ['flow-base', 'flow-dash']) map.setLayoutProperty(id, 'visibility', vis);
  if (LIVE_TRAFFIC) map.setPaintProperty('flow-base', 'line-opacity', 0); // live colours carry the meaning
  clearInterval(dashTimer);
  if (on && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
    dashTimer = setInterval(() => { step = (step + 1) % DASH.length; if (map.getLayer('flow-dash')) map.setPaintProperty('flow-dash', 'line-dasharray', DASH[step]); }, 70);
  }
}

// ---------- weather ----------
const WX = { 0: ['☀️', 'Clear'], 1: ['🌤️', 'Mostly clear'], 2: ['⛅', 'Partly cloudy'], 3: ['☁️', 'Cloudy'], 45: ['🌫️', 'Fog'], 48: ['🌫️', 'Fog'],
  51: ['🌦️', 'Drizzle'], 53: ['🌦️', 'Drizzle'], 55: ['🌦️', 'Drizzle'], 61: ['🌧️', 'Rain'], 63: ['🌧️', 'Rain'], 65: ['🌧️', 'Heavy rain'],
  80: ['🌦️', 'Showers'], 81: ['🌧️', 'Showers'], 82: ['⛈️', 'Heavy showers'], 95: ['⛈️', 'Thunderstorm'], 96: ['⛈️', 'Thunderstorm'], 99: ['⛈️', 'Thunderstorm'] };
const wx = (c, day = 1) => { const [i, t] = WX[c] || ['🌡️', 'Weather']; return [c <= 1 && !day ? '🌙' : i, t]; };
const AQI = [[50, 'Good', '#2f9e44'], [100, 'Moderate', '#f08c00'], [150, 'Unhealthy for sensitive', '#e8590c'], [200, 'Unhealthy', '#e03131'], [300, 'Very unhealthy', '#9c36b5'], [1e9, 'Hazardous', '#7d1d3f']];
const aqiBand = (v) => AQI.find(([m]) => v <= m);
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
const t = (iso) => new Date(iso).toLocaleTimeString('en-PK', { hour: 'numeric', minute: '2-digit' });
const day = (iso, i) => (i === 0 ? 'Today' : new Date(`${iso}T12:00`).toLocaleDateString('en-PK', { weekday: 'short' }));

let place = { name: BRAND.city, lat: 31.5204, lng: 74.3587 }, wxTimer = null, chip, panel;

async function load() {
  const { lat, lng } = place;
  const f = `https://api.open-meteo.com/v1/forecast?latitude=${lat}&longitude=${lng}&current=temperature_2m,relative_humidity_2m,apparent_temperature,weather_code,wind_speed_10m,is_day&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,sunrise,sunset&timezone=Asia%2FKarachi&forecast_days=4`;
  const a = `https://air-quality-api.open-meteo.com/v1/air-quality?latitude=${lat}&longitude=${lng}&current=us_aqi,pm2_5&timezone=Asia%2FKarachi`;
  try { // shared, edge-cached copy first; straight from Open-Meteo if that is not there (local dev, other hosts)
    const r = await fetch(`/api/weather?lat=${lat.toFixed(2)}&lng=${lng.toFixed(2)}`);
    const j = r.ok ? await r.json() : null;
    if (j?.weather?.current) { render(j.weather, j.air); return; }
  } catch { /* fall through */ }
  try {
    const [w, q] = await Promise.all([fetch(f).then((r) => r.json()), fetch(a).then((r) => r.json()).catch(() => null)]);
    if (!w?.current) throw new Error('no weather');
    render(w, q?.error ? null : q);
  } catch { chip.innerHTML = '<span class="wx-i">🌡️</span> Weather unavailable'; }
}

function render(w, q) {
  const c = w.current, d = w.daily;
  const [icon, text] = wx(c.weather_code, c.is_day);
  const aqi = q?.current?.us_aqi != null ? Math.round(q.current.us_aqi) : null;
  const band = aqi != null ? aqiBand(aqi) : null;
  chip.innerHTML = `<span class="wx-i">${icon}</span> ${Math.round(c.temperature_2m)}°C${band ? ` <span class="wx-aqi" style="background:${band[2]}">AQI ${aqi}</span>` : ''}`;
  chip.title = `${place.name}: ${text}`;
  panel.innerHTML = `
    <div class="wx-head"><div><div class="wx-place">${esc(place.name)}</div><div class="wx-now">${icon} ${Math.round(c.temperature_2m)}°C <small>${esc(text)}</small></div></div>
      <button class="wx-x" aria-label="Close weather">×</button></div>
    <div class="wx-grid">
      <div><span>Feels like</span><b>${Math.round(c.apparent_temperature)}°C</b></div>
      <div><span>Humidity</span><b>${c.relative_humidity_2m}%</b></div>
      <div><span>Wind</span><b>${Math.round(c.wind_speed_10m)} km/h</b></div>
      <div><span>Sunrise · Sunset</span><b>${t(d.sunrise[0])} · ${t(d.sunset[0])}</b></div>
    </div>
    ${band ? `<div class="wx-air" style="--c:${band[2]}"><b>Air quality (US AQI) ${aqi}</b> · ${band[1]}${q.current.pm2_5 != null ? ` · PM2.5 ${Math.round(q.current.pm2_5)} µg/m³` : ''}${aqi > 150 ? '<br><small>Smog: mask lagayein aur bahar kam niklein.</small>' : ''}</div>` : ''}
    <div class="wx-days">${d.time.map((x, i) => { const [di] = wx(d.weather_code[i]); return `<div><span>${day(x, i)}</span><i>${di}</i><b>${Math.round(d.temperature_2m_max[i])}°</b><small>${Math.round(d.temperature_2m_min[i])}°</small>${d.precipitation_probability_max[i] >= 20 ? `<em>💧${d.precipitation_probability_max[i]}%</em>` : ''}</div>`; }).join('')}</div>
    <div class="wx-src">Live data: Open-Meteo · updates every 15 min</div>`;
  panel.querySelector('.wx-x').onclick = () => (panel.hidden = true);
}

export function initWeather(chipEl, panelEl) {
  chip = chipEl; panel = panelEl;
  chip.onclick = () => { panel.hidden = !panel.hidden; };
  load();
  wxTimer = setInterval(load, 15 * 60 * 1000);
}

// Weather for the society that is open (or back to the whole city).
export function setWeatherPlace(name, lat, lng) {
  if (!chip || !Number.isFinite(lat) || !Number.isFinite(lng)) return;
  if (place.name === name) return;
  place = { name, lat, lng };
  load();
}
