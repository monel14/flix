import handler from '../../api/index.mjs';

export const API_BASE = 'https://api.test';

let keyCounter = 0;

// The handler keeps an in-memory API cache keyed on the API key hash, so a
// fresh key per scenario keeps tests independent from each other.
export function configureApi({ base = API_BASE, key } = {}) {
  keyCounter += 1;
  process.env.NOKATV_API_BASE_URL = base;
  process.env.NOKATV_API_KEY = key ?? `test-key-${keyCounter}`;
  return process.env.NOKATV_API_KEY;
}

export function clearApi() {
  delete process.env.NOKATV_API_BASE_URL;
  delete process.env.NOKATV_API_KEY;
}

function jsonResponse(status, body) {
  return new Response(typeof body === 'string' ? body : JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

/**
 * Replaces global fetch with a router over `/api/v1/<endpoint>` paths.
 * `routes` maps an endpoint (e.g. "home" or "titles/movie/foo") to either a
 * JSON body (status 200), `{ status, body }`, or a function returning one.
 */
export function mockBackend(t, routes = {}) {
  const calls = [];
  t.mock.method(globalThis, 'fetch', async (input, init = {}) => {
    const url = new URL(String(input));
    calls.push({ url, init });
    const endpoint = url.pathname.replace(/^\/api\/v1\//, '');
    let route = routes[decodeURIComponent(endpoint)];
    if (typeof route === 'function') route = route(url);
    if (route === undefined) return jsonResponse(404, { error: 'not_found' });
    if (route && typeof route === 'object' && 'status' in route && 'body' in route) {
      return jsonResponse(route.status, route.body);
    }
    return jsonResponse(200, route);
  });
  t.mock.method(console, 'error', () => {});
  return calls;
}

export async function request(url, { method = 'GET', headers = {}, ip = '203.0.113.1' } = {}) {
  const req = {
    method,
    url,
    headers: { 'x-real-ip': ip, ...headers },
    socket: { remoteAddress: ip },
  };
  const resHeaders = new Map();
  let resolveEnd;
  const ended = new Promise((resolve) => {
    resolveEnd = resolve;
  });
  const res = {
    statusCode: 200,
    setHeader(name, value) {
      resHeaders.set(name.toLowerCase(), String(value));
    },
    getHeader(name) {
      return resHeaders.get(name.toLowerCase());
    },
    end(body = '') {
      resolveEnd(String(body ?? ''));
    },
  };
  await handler(req, res);
  const body = await ended;
  return { status: res.statusCode, headers: resHeaders, body };
}

/** Vercel rewrites every path to /api/index?__path=/<path>; mimic that. */
export function rewritten(pathWithQuery) {
  const [p, qs] = pathWithQuery.split('?');
  const params = new URLSearchParams(qs ?? '');
  params.set('__path', p);
  return `/api/index?${params.toString()}`;
}
