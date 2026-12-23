import { videos } from '../lib/store.js';
export default async function handler(req, res) { const m = await videos(); res.setHeader('cache-control', 's-maxage=300'); res.status(200).json({ total: m.list.length, feed: m.feed, archived: m.archived, saved: m.saved, notes: m.notes }); }
