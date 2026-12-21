// Vercel Function: Lahore weather + air quality from Open-Meteo, cached at the edge for 15 minutes
// so every visitor shares one upstream request per place.
const num = (v, lo, hi) => { const n = Number(v); return Number.isFinite(n) && n >= lo && n <= hi ? Math.round(n * 100) / 100 : null; };

export async function GET(request) {
  const q = new URL(request.url).searchParams;
  const lat = num(q.get('lat'), -90, 90) ?? 31.52, lng = num(q.get('lng'), -180, 180) ?? 74.36;
  const f = `https://api.open-meteo.com/v1/forecast?latitude=${lat}&longitude=${lng}&current=temperature_2m,relative_humidity_2m,apparent_temperature,weather_code,wind_speed_10m,is_day&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,sunrise,sunset&timezone=Asia%2FKarachi&forecast_days=4`;
  const a = `https://air-quality-api.open-meteo.com/v1/air-quality?latitude=${lat}&longitude=${lng}&current=us_aqi,pm2_5&timezone=Asia%2FKarachi`;
  try {
    const [w, aq] = await Promise.all([fetch(f).then((r) => r.json()), fetch(a).then((r) => r.json()).catch(() => null)]);
    if (!w || w.error || !w.current) throw new Error(w?.reason || 'no weather');
    return Response.json({ weather: w, air: aq && !aq.error ? aq : null },
      { headers: { 'cache-control': 'public, s-maxage=900, stale-while-revalidate=3600' } });
  } catch (e) {
    return Response.json({ error: String(e.message || e) }, { status: 502, headers: { 'cache-control': 'no-store' } });
  }
}
