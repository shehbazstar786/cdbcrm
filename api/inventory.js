// Vercel Function: FPN website inventory, read from the team's Google Sheet and cached for 5 minutes.
// Only rows marked "Show on website = Yes" and only public columns leave this function.
const SHEET = process.env.INVENTORY_SHEET_ID || '1xQoyT8siuGxKQzi1U1_PLpAI2hGqIJ9-BK1cTI7O3EM';
const csvUrl = (tab) => `https://docs.google.com/spreadsheets/d/${SHEET}/gviz/tq?tqx=out:csv&sheet=${encodeURIComponent(tab)}`;

function parseCsv(text) {
  const rows = []; let row = [], cell = '', q = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (q) { if (c === '"') { if (text[i + 1] === '"') { cell += '"'; i++; } else q = false; } else cell += c; }
    else if (c === '"') q = true;
    else if (c === ',') { row.push(cell); cell = ''; }
    else if (c === '\n') { row.push(cell); rows.push(row); row = []; cell = ''; }
    else if (c !== '\r') cell += c;
  }
  if (cell || row.length) { row.push(cell); rows.push(row); }
  return rows;
}
const records = (text) => {
  const [head = [], ...rest] = parseCsv(text);
  const keys = head.map((h) => h.trim().toLowerCase());
  return rest.filter((r) => r.some((v) => v.trim())).map((r) => Object.fromEntries(keys.map((k, i) => [k, (r[i] ?? '').trim()])));
};
const num = (v) => { const n = Number(String(v || '').replace(/[^\d.]/g, '')); return Number.isFinite(n) && n > 0 ? n : null; };
const yes = (v) => /^y(es)?$/i.test(String(v || '').trim());

export async function GET() {
  try {
    const [inv, proj] = await Promise.all(['Inventory', 'Projects'].map((t) => fetch(csvUrl(t)).then((r) => {
      if (!r.ok) throw new Error(`sheet ${t}: ${r.status}`);
      return r.text();
    })));
    const projects = records(proj).filter((p) => p.project && yes(p['show on website'])).map((p) => ({
      name: p.project, location: p.location || null, developer: p.developer || null, possession: p.possession || null,
      link: /^https?:\/\//.test(p['brochure or video link']) ? p['brochure or video link'] : null,
      about: p['short description (shown on website)'] || null }));
    const shown = new Set(projects.map((p) => p.name));
    const units = records(inv).filter((u) => yes(u['show on website']) && shown.has(u.project) && u['unit no']).map((u) => ({
      project: u.project, floor: u.floor || '', unit: u['unit no'], type: u.type || '', beds: num(u.bedrooms),
      sqft: num(u['size (sq ft)']), price: num(u['total price (pkr)']), down: num(u['down payment (pkr)']),
      monthly: num(u['monthly instalment (pkr)']), status: u.status || 'Available', updated: u['last updated'] || null }));
    return Response.json({ projects, units, fetchedAt: new Date().toISOString() },
      { headers: { 'cache-control': 'public, s-maxage=300, stale-while-revalidate=600' } });
  } catch (e) {
    return Response.json({ error: String(e.message || e) }, { status: 502, headers: { 'cache-control': 'no-store' } });
  }
}
