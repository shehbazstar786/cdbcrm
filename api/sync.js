// Daily cron: refresh the list, then tell IndexNow (Bing and others) about pages from the last 3 days. Google reads sitemap.xml instead.
import { videos } from '../lib/store.js';
import { urls } from './index.js';
const KEY = '7c1e4b9a2f604d3e8a5b91c07d26ef38', HOST = 'video.friendspropertynetwork.com';
let last = 0;
export default async function handler(req, res) {
  const m = await videos(); let indexnow = 'skipped';
  if (/vercel-cron/.test(req.headers['user-agent'] || '') && Date.now() - last > 3600e3) {
    last = Date.now();
    const urlList = urls(m.list).filter(x => Date.now() - Date.parse(x.at) < 3 * 864e5).map(x => x.u);
    if (urlList.length) indexnow = await fetch('https://api.indexnow.org/indexnow', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ host: HOST, key: KEY, keyLocation: `https://${HOST}/${KEY}.txt`, urlList }), signal: AbortSignal.timeout(8000) }).then(r => r.status, e => e.message);
  }
  res.setHeader('cache-control', 'no-store');
  res.status(200).json({ total: m.list.length, feed: m.feed, archived: m.archived, saved: m.saved, notes: m.notes, indexnow });
}
