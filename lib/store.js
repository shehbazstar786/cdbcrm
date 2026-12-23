// Video list = seed (data/videos.json) + archive (Vercel Blob) + live YouTube feed. A video that is seen once in the feed is kept forever.
import seed from '../data/videos.json' with { type: 'json' };
import { put } from '@vercel/blob';
export const CHANNEL = 'UCDcY_s_-pVrKXX5Mtrear9w';
const FEED = `https://www.youtube.com/feeds/videos.xml?channel_id=${CHANNEL}`, FILE = 'archive.json';
const un = s => s.replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, '&');
const pick = (e, t) => un((e.match(new RegExp(`<${t}[^>]*>([\\s\\S]*?)</${t}>`)) || [, ''])[1]).trim();
export function parseFeed(xml) {
  return [...xml.matchAll(/<entry>([\s\S]*?)<\/entry>/g)].map(([, e]) => ({ id: pick(e, 'yt:videoId'), title: pick(e, 'title'), published: pick(e, 'published'), short: /\/shorts\//.test(e), description: pick(e, 'media:description') })).filter(v => /^[\w-]{11}$/.test(v.id) && v.title);
}
function archiveUrl() {
  const id = process.env.BLOB_STORE_ID?.replace(/^store_/, '') || process.env.BLOB_READ_WRITE_TOKEN?.split('_')[3];
  return id ? `https://${id.toLowerCase()}.public.blob.vercel-storage.com/${FILE}` : null;
}
let mem = null;
export async function videos(force) {
  if (!force && mem && Date.now() - mem.at < 10 * 60e3) return mem;
  const get = async (u, ms = 7000) => { const r = await fetch(u, { signal: AbortSignal.timeout(ms), headers: { 'user-agent': 'Mozilla/5.0 FPN-Videos' }, cache: 'no-store' }); return r; };
  let archive = [], archiveOk = false, feed = [], notes = [];
  const u = archiveUrl();
  await Promise.all([
    u && get(`${u}?t=${Date.now()}`).then(async r => { if (r.ok) { archive = await r.json(); archiveOk = true; } else if (r.status === 404) archiveOk = true; else notes.push('archive ' + r.status); }).catch(e => notes.push('archive ' + e.message)),
    get(FEED).then(async r => { if (r.ok) feed = parseFeed(await r.text()); else notes.push('feed ' + r.status); }).catch(e => notes.push('feed ' + e.message)),
  ]);
  const map = new Map(); for (const l of [seed, archive, feed]) for (const v of l) map.set(v.id, { ...map.get(v.id), ...v });
  const list = [...map.values()].sort((a, b) => b.published.localeCompare(a.published));
  const known = new Map([...seed, ...archive].map(v => [v.id, v]));
  const fresh = feed.filter(v => { const k = known.get(v.id); return !k || k.title !== v.title || k.description !== v.description; });
  let saved = 0;
  if (fresh.length && archiveOk) {
    const a = new Map(archive.map(v => [v.id, v])); for (const v of fresh) a.set(v.id, v);
    try { await put(FILE, JSON.stringify([...a.values()]), { access: 'public', allowOverwrite: true, addRandomSuffix: false, contentType: 'application/json', cacheControlMaxAge: 60 }); saved = fresh.length; } catch (e) { notes.push('save ' + e.message); }
  }
  mem = { at: Date.now(), list, feed: feed.length, archived: archive.length, saved, notes };
  return mem;
}
