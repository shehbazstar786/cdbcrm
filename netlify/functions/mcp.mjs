// Netlify Function wrapper for the Ghar Map MCP server (same code as web/functions/mcp.js).
// Reads the site's own static data over HTTP, so it works on any Netlify deploy without extra setup.
import { onRequest } from '../../web/functions/mcp.js';

export default async (request) => onRequest({ request, env: { ASSETS: { fetch: (req) => fetch(req) } } });

export const config = { path: '/mcp' };
