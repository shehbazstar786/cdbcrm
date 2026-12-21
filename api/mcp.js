// Vercel Function for the Ghar Map Claude connector (same server code as web/functions/mcp.js).
// vercel.json rewrites /mcp to /api/mcp. The data files are bundled with the function and read
// from disk, so the connector does not spend extra requests and works behind preview protection.
import { readFile } from 'node:fs/promises';
import { join } from 'node:path';
import { onRequest } from '../web/functions/mcp.js';

const DATA_DIR = join(process.cwd(), 'web', 'public', 'data');

const ASSETS = {
  async fetch(req) {
    const name = new URL(req.url).pathname.replace(/^\/data\//, '');
    if (/^[\w.-]+\.json$/.test(name)) {
      try {
        const body = await readFile(join(DATA_DIR, name));
        return new Response(body, { headers: { 'content-type': 'application/json' } });
      } catch { /* not bundled: fall back to the public copy */ }
    }
    return fetch(req);
  },
};

const handle = (request) => onRequest({ request, env: { ASSETS } });

export const GET = handle;
export const POST = handle;
export const OPTIONS = handle;
