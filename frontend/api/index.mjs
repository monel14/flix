import crypto from 'node:crypto';
import fs from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const require = createRequire(import.meta.url);
const { createEnvironment, createFilesystemLoader, createFilter, createFunction } = require('twing');

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const ROOT_DIR = path.resolve(__dirname, '..');
const TEMPLATES_DIR = path.join(ROOT_DIR, 'templates');
const APP_JS_PATH = path.join(ROOT_DIR, 'public', 'assets', 'app.js');

const CACHE_MAX_ENTRIES = 300;
const apiCache = new Map();
const searchBuckets = new Map();

class InvalidParameterError extends Error {}
class ApiError extends Error {
  constructor(status) {
    super('API indisponible');
    this.status = status;
  }
}

function envVar(name, fallback = '') {
  const val = process.env[name];
  return typeof val === 'string' && val.length > 0 ? val : fallback;
}

function prop(obj, key) {
  if (!obj) return undefined;
  return obj instanceof Map ? obj.get(key) : obj[key];
}

function detailLink(item) {
  const type = String(prop(item, 'type') ?? '');
  const slug = encodeURIComponent(String(prop(item, 'slug') ?? ''));
  const base = type === 'movie' || type === 'series' ? '/film/' : type === 'drama' ? '/drama/' : '/anime/';
  const source = String(prop(item, 'source') ?? '');
  const suffix = type === 'drama' && (source === 'frenchstream' || source === 'voirdrama')
    ? `?source=${encodeURIComponent(source)}`
    : '';
  return `${base}${slug}${suffix}`;
}

function playbackLink(item, episode) {
  const type = String(prop(item, 'type') ?? '');
  const slug = encodeURIComponent(String(prop(item, 'slug') ?? ''));
  const ep = encodeURIComponent(String(episode ?? ''));
  const prefix = type === 'movie' || type === 'series'
    ? `/regarder/${slug}/ep-`
    : type === 'drama'
      ? `/regarder-drama/${slug}/`
      : `/regarder-anime/${slug}/`;
  const source = String(prop(item, 'source') ?? '');
  const suffix = type === 'drama' && (source === 'frenchstream' || source === 'voirdrama')
    ? `?source=${encodeURIComponent(source)}`
    : '';
  return `${prefix}${ep}${suffix}`;
}

function computeAssetVersion() {
  try {
    const buf = fs.readFileSync(APP_JS_PATH);
    return crypto.createHash('sha256').update(buf).digest('hex').slice(0, 12);
  } catch {
    return 'dev';
  }
}

const ASSET_VERSION = computeAssetVersion();

function createTwigEnv() {
  const loader = createFilesystemLoader(fs);
  loader.addPath(TEMPLATES_DIR);
  const env = createEnvironment(loader, { autoescape: 'html', strictVariables: false });
  env.globals.set('asset_version', ASSET_VERSION);
  env.addFunction(createFunction('detail_link', async (_ec, item) => detailLink(item), [{ name: 'item' }]));
  env.addFunction(
    createFunction('playback_link', async (_ec, item, episode) => playbackLink(item, episode), [
      { name: 'item' },
      { name: 'episode' },
    ]),
  );
  env.addFilter(
    createFilter(
      'groupby',
      async (_ec, items, key) => {
        const list = items instanceof Map ? [...items.values()] : Array.isArray(items) ? items : [];
        const grouped = new Map();
        for (const item of list) {
          const groupKey = String(prop(item, key) ?? 1);
          if (!grouped.has(groupKey)) grouped.set(groupKey, []);
          grouped.get(groupKey).push(item);
        }
        return grouped;
      },
      [{ name: 'key' }],
    ),
  );
  return env;
}

const twig = createTwigEnv();

function buildApiClient() {
  const base = envVar('NOKATV_API_BASE_URL');
  const key = envVar('NOKATV_API_KEY');
  let parsed;
  try {
    parsed = new URL(base);
  } catch {
    throw new ApiError(503);
  }
  if (parsed.protocol !== 'https:' || !key) {
    throw new ApiError(503);
  }
  const cleanBase = base.replace(/\/+$/, '');
  const keyHash = crypto.createHash('sha256').update(key).digest('hex');

  return {
    async get(endpointPath, params = {}, ttlSeconds = 120, timeoutMs = 25000) {
      const qs = new URLSearchParams();
      for (const k of Object.keys(params).sort()) {
        if (params[k] !== undefined && params[k] !== null) {
          qs.set(k, String(params[k]));
        }
      }
      const queryStr = qs.toString();
      const url = `${cleanBase}/api/v1/${endpointPath}${queryStr ? `?${queryStr}` : ''}`;
      const cacheKey = crypto.createHash('sha256').update(`${cleanBase}|${keyHash}|${url}`).digest('hex');
      const now = Date.now();
      const cached = apiCache.get(cacheKey);
      if (cached && cached.expiresAt > now) {
        return cached.data;
      }

      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), timeoutMs);
      let response;
      try {
        response = await fetch(url, {
          method: 'GET',
          redirect: 'manual',
          signal: controller.signal,
          headers: {
            Accept: 'application/json',
            'X-API-Key': key,
            'User-Agent': 'NokaTV-Vercel/0.1',
          },
        });
      } catch (err) {
        clearTimeout(timer);
        console.error(`NokaTV API failure endpoint=${endpointPath.split('?')[0]} error=${err?.message || 'fetch_error'}`);
        throw new ApiError(503);
      }
      clearTimeout(timer);

      if (response.status !== 200) {
        console.error(`NokaTV API failure endpoint=${endpointPath.split('?')[0]} status=${response.status}`);
        throw new ApiError(response.status === 404 || response.status === 429 ? response.status : 503);
      }

      let data;
      try {
        data = await response.json();
      } catch {
        throw new ApiError(503);
      }
      if (!data || typeof data !== 'object') {
        throw new ApiError(503);
      }

      if (apiCache.size >= CACHE_MAX_ENTRIES) {
        const oldestKey = apiCache.keys().next().value;
        if (oldestKey) apiCache.delete(oldestKey);
      }
      apiCache.set(cacheKey, { data, expiresAt: now + ttlSeconds * 1000 });
      return data;
    },
  };
}

async function loadTitle(api, kind, slug, source = 'auto') {
  const params = kind === 'drama' && source !== 'auto' ? { source } : {};
  try {
    return await api.get(`titles/${kind}/${encodeURIComponent(slug)}`, params, 300);
  } catch (err) {
    if (err instanceof ApiError && err.status === 404 && (kind === 'movie' || kind === 'series')) {
      const alt = kind === 'movie' ? 'series' : 'movie';
      return await api.get(`titles/${alt}/${encodeURIComponent(slug)}`, {}, 300);
    }
    throw err;
  }
}

function searchAllowed(req) {
  const rawIp =
    (typeof req.headers['x-real-ip'] === 'string' && req.headers['x-real-ip'].trim()) ||
    (typeof req.headers['x-forwarded-for'] === 'string' && req.headers['x-forwarded-for'].split(',')[0].trim()) ||
    req.socket?.remoteAddress ||
    'unknown';
  const ipHash = crypto.createHash('sha256').update(rawIp).digest('hex');
  const now = Math.floor(Date.now() / 1000);
  const cutoff = now - 60;

  for (const [k, times] of searchBuckets.entries()) {
    const filtered = times.filter((t) => t > cutoff);
    if (filtered.length === 0) searchBuckets.delete(k);
    else searchBuckets.set(k, filtered);
  }

  const globalTimes = searchBuckets.get('global') ?? [];
  const localTimes = searchBuckets.get(ipHash) ?? [];
  if (globalTimes.length >= 60 || localTimes.length >= 20) {
    return false;
  }
  globalTimes.push(now);
  localTimes.push(now);
  searchBuckets.set('global', globalTimes);
  searchBuckets.set(ipHash, localTimes);
  return true;
}

function xmlEscape(str) {
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&apos;');
}

function hostBaseUrl() {
  const raw = envVar('APP_URL', 'https://nokatv.xyz').trim().replace(/\/+$/, '');
  return /^https?:\/\/[^/]+$/.test(raw) ? raw : 'https://nokatv.xyz';
}

function sitemapItemPath(row) {
  const kind = String(row?.type ?? 'anime');
  const slug = String(row?.slug ?? '');
  if (!slug) return null;
  if (kind === 'movie' || kind === 'series') return `/film/${encodeURIComponent(slug)}`;
  if (kind === 'drama') {
    const source = String(row?.source ?? '');
    const suffix = source === 'voirdrama' || source === 'frenchstream' ? `?source=${encodeURIComponent(source)}` : '';
    return `/drama/${encodeURIComponent(slug)}${suffix}`;
  }
  return `/anime/${encodeURIComponent(slug)}`;
}

async function serveSitemap(req, res, pathname, sitemapMatch) {
  const api = buildApiClient();
  const inv = await api.get('sitemap-inventory', {}, 300, 60000);
  const host = hostBaseUrl();
  const statics = {
    movie: ['/', '/films', '/mentions-legales', '/contact', '/dmca'],
    series: ['/series'],
    anime: ['/animes'],
    drama: ['/dramas'],
  };

  const chunks = {};
  for (const kind of ['movie', 'series', 'anime', 'drama']) {
    const list = [...(statics[kind] ?? [])];
    for (const row of inv[kind] ?? []) {
      const p = sitemapItemPath(row);
      if (p) list.push(p);
    }
    const groups = [];
    for (let i = 0; i < list.length; i += 10000) {
      groups.push(list.slice(i, i + 10000));
    }
    chunks[kind] = groups;
  }

  res.setHeader('Content-Type', 'application/xml; charset=utf-8');
  res.setHeader('Cache-Control', 'public, max-age=300');

  if (pathname === '/sitemap.xml') {
    let xml = '<?xml version="1.0" encoding="UTF-8"?>\n<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">';
    for (const kind of Object.keys(chunks)) {
      chunks[kind].forEach((_, idx) => {
        xml += `<sitemap><loc>${xmlEscape(`${host}/sitemap-${kind}-${idx + 1}.xml`)}</loc></sitemap>`;
      });
    }
    xml += '</sitemapindex>';
    res.statusCode = 200;
    return res.end(req.method === 'HEAD' ? '' : xml);
  }

  const kind = sitemapMatch[1];
  const idx = Number(sitemapMatch[2]) - 1;
  const pageUrls = chunks[kind]?.[idx];
  if (!pageUrls) {
    res.statusCode = 404;
    return res.end();
  }
  let xml = '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">';
  for (const p of pageUrls) {
    xml += `<url><loc>${xmlEscape(`${host}${p}`)}</loc></url>`;
  }
  xml += '</urlset>';
  res.statusCode = 200;
  return res.end(req.method === 'HEAD' ? '' : xml);
}

function parseRequestUrl(req) {
  const rawUrl = req.url || '/';
  const parsed = new URL(rawUrl, 'http://localhost');
  const rewrittenPath = parsed.searchParams.get('__path');
  if (rewrittenPath !== null) {
    parsed.searchParams.delete('__path');
  }
  let rawPath = rewrittenPath !== null ? rewrittenPath : parsed.pathname;
  if (!rawPath.startsWith('/')) rawPath = `/${rawPath}`;
  if (rawPath.length > 1 && rawPath.endsWith('/')) {
    rawPath = rawPath.slice(0, -1);
  }
  let decodedPath;
  try {
    decodedPath = decodeURIComponent(rawPath) || '/';
  } catch {
    decodedPath = rawPath || '/';
  }
  return { pathname: decodedPath, searchParams: parsed.searchParams };
}

function isValidHttpUrl(raw) {
  if (typeof raw !== 'string' || !raw) return false;
  try {
    const u = new URL(raw);
    return u.protocol === 'https:' || u.protocol === 'http:';
  } catch {
    return false;
  }
}

// Exposed for frontend/tests/api only; Vercel invokes the default export.
export { detailLink, playbackLink, sitemapItemPath, parseRequestUrl, xmlEscape, hostBaseUrl, isValidHttpUrl };

export default async function handler(req, res) {
  const { pathname, searchParams } = parseRequestUrl(req);
  const isRelay = pathname === '/backend/search';

  res.setHeader('X-Content-Type-Options', 'nosniff');
  res.setHeader('Referrer-Policy', 'strict-origin-when-cross-origin');
  res.setHeader('Cache-Control', 'private, no-store');

  const isIndexablePath =
    ['/', '/films', '/series', '/animes', '/dramas', '/mentions-legales', '/contact', '/dmca'].includes(pathname) ||
    /^\/(film|serie|anime|drama)\/([A-Za-z0-9_-]{1,200})$/.test(pathname);
  res.setHeader('X-Robots-Tag', isIndexablePath ? 'index, follow' : 'noindex, nofollow');

  if (req.method !== 'GET' && req.method !== 'HEAD') {
    res.statusCode = 405;
    res.setHeader('Allow', 'GET, HEAD');
    return res.end();
  }

  let canonicalPath = pathname;
  if (pathname.startsWith('/drama/')) {
    const src = searchParams.get('source');
    if (src === 'voirdrama' || src === 'frenchstream') {
      canonicalPath += `?${new URLSearchParams({ source: src }).toString()}`;
    }
  }

  const contactEmail = envVar('CONTACT_EMAIL', 'contact@nokatv.xyz');
  const render = async (template, statusCode, data = {}) => {
    res.statusCode = statusCode;
    res.setHeader('Content-Type', 'text/html; charset=utf-8');
    const isErr = statusCode >= 400;
    if (isErr) {
      res.setHeader('X-Robots-Tag', 'noindex, nofollow');
    }
    const ctx = {
      asset_version: ASSET_VERSION,
      canonical_path: canonicalPath,
      contact_email: contactEmail,
      indexable: isErr ? false : isIndexablePath,
      gtag: !isErr,
      path: pathname,
      query: {},
      ...data,
    };
    const html = await twig.render(template, ctx);
    res.end(req.method === 'HEAD' ? '' : html);
  };

  const param = (name, fallback = '') => {
    const all = searchParams.getAll(name);
    if (all.length === 0) return fallback;
    if (all.length > 1) throw new InvalidParameterError();
    return all[0];
  };

  const sections = {
    '/films': ['movie', 'movies', 'Films'],
    '/series': ['series', 'series', 'Séries'],
    '/animes': ['anime', 'animes', 'Animés'],
    '/dramas': ['drama', 'dramas', 'K-Dramas'],
  };

  try {
    if (pathname === '/contact' || pathname === '/dmca' || pathname === '/mentions-legales') {
      const titles = {
        '/contact': 'Contact',
        '/dmca': 'Droits d’auteur et retrait',
        '/mentions-legales': 'Mentions légales',
      };
      await render(`${pathname.slice(1)}.twig`, 200, { title: titles[pathname] });
      return;
    }

    if (pathname === '/ma-liste') {
      await render('saved.twig', 200, { title: 'Ma liste' });
      return;
    }

    const detailMatch = /^\/(anime|drama|film|serie)\/([A-Za-z0-9_-]{1,200})$/.exec(pathname);
    const playerMatch = /^\/(regarder-anime|regarder-drama|regarder)\/([A-Za-z0-9_-]{1,200})\/([A-Za-z0-9_-]{1,220})$/.exec(pathname);
    const sitemapMatch = /^\/sitemap-(movie|series|anime|drama)-([1-9][0-9]*)\.xml$/.exec(pathname);

    if (pathname === '/sitemap.xml' || sitemapMatch) {
      await serveSitemap(req, res, pathname, sitemapMatch);
      return;
    }

    if (!sections[pathname] && !['/', '/recherche', '/backend/search'].includes(pathname) && !detailMatch && !playerMatch) {
      await render('error.twig', 404, {
        title: 'Page introuvable',
        message: 'Cette page n’existe pas.',
      });
      return;
    }

    const api = buildApiClient();

    if (pathname === '/') {
      const top = param('top', 'day');
      if (!['day', 'week', 'month'].includes(top)) throw new InvalidParameterError();
      const data = await api.get('home', { top });
      await render('home.twig', 200, {
        title: 'Accueil',
        sections: data.sections ?? [],
        warnings: data.warnings ?? [],
        top,
      });
      return;
    }

    if (detailMatch || playerMatch) {
      const isPlayer = Boolean(playerMatch);
      const match = isPlayer ? playerMatch : detailMatch;
      const routePrefix = match[1];
      const slug = match[2];
      let kind = 'movie';
      if (routePrefix === 'anime' || routePrefix === 'regarder-anime') kind = 'anime';
      else if (routePrefix === 'drama' || routePrefix === 'regarder-drama') kind = 'drama';
      else if (routePrefix === 'serie') kind = 'series';
      else kind = /saison[- ]?\d+/i.test(slug) ? 'series' : 'movie';

      const source = param('source', 'auto');
      if (!['auto', 'voirdrama', 'frenchstream'].includes(source) || (kind !== 'drama' && source !== 'auto')) {
        throw new InvalidParameterError();
      }
      const item = await loadTitle(api, kind, slug, source);
      kind = item.type;
      const back =
        kind === 'movie' ? '/films' : kind === 'series' ? '/series' : kind === 'drama' ? '/dramas' : '/animes';

      if (!isPlayer) {
        const tpl = kind === 'anime' || kind === 'drama' ? `${kind}_detail.twig` : 'detail.twig';
        await render(tpl, 200, { title: item.title, item, back });
        return;
      }

      const episodeId = routePrefix === 'regarder' ? match[3].replace(/^ep-/, '') : match[3];
      const params = kind === 'drama' ? { source: item.source } : {};
      const play = await api.get(`playback/${kind}/${encodeURIComponent(slug)}/${encodeURIComponent(episodeId)}`, params, 60);
      play.servers = (play.servers ?? []).filter(
        (s) => s && typeof s === 'object' && isValidHttpUrl(s.url),
      );
      if (play.servers.length === 0) throw new ApiError(404);
      const currentEpisode = (item.episodes ?? []).find((ep) => String(ep.id) === episodeId) ?? null;
      await render('player.twig', 200, {
        title: item.title + (currentEpisode ? ` — ${currentEpisode.title}` : ''),
        item,
        play,
        episode: currentEpisode,
        back,
      });
      return;
    }

    const pageStr = param('page', '1');
    if (!/^\d+$/.test(pageStr)) throw new InvalidParameterError();
    const page = Number(pageStr);
    if (!Number.isSafeInteger(page) || page < 1 || page > 1000) throw new InvalidParameterError();

    let title;
    let query = {};
    let genres = [];
    let kind = 'all';
    let q = '';
    let type = 'all';
    let data;

    if (isRelay || pathname === '/recherche') {
      q = param('q', '').trim();
      type = param('type', 'all');
      if (!['all', 'movie', 'series', 'anime', 'drama'].includes(type)) throw new InvalidParameterError();
      if (q === '' && !isRelay) {
        await render('search.twig', 200, { title: 'Recherche', type });
        return;
      }
      if (q.length < 2 || q.length > 120 || page > 100) throw new InvalidParameterError();
      if (!searchAllowed(req)) {
        res.statusCode = 429;
        res.setHeader('Retry-After', '60');
        if (isRelay) {
          res.setHeader('Content-Type', 'application/json; charset=utf-8');
          return res.end(req.method === 'HEAD' ? '' : '{"error":"rate_limited"}');
        }
        await render('error.twig', 429, {
          title: 'Trop de recherches',
          message: 'Patiente une minute avant de réessayer.',
        });
        return;
      }
      data = await api.get('search', { q, page, type });
      if (isRelay) {
        const items = (data.items ?? []).map((item) => ({ ...item, href: detailLink(item) }));
        res.statusCode = 200;
        res.setHeader('Content-Type', 'application/json; charset=utf-8');
        return res.end(
          req.method === 'HEAD'
            ? ''
            : JSON.stringify({ ...data, items }).replace(/</g, '\\u003C').replace(/>/g, '\\u003E'),
        );
      }
      title = `Résultats pour « ${q} »`;
      query = { q, type };
    } else {
      const [secKind, endpoint, label] = sections[pathname];
      kind = secKind;
      const genresRes = await api.get('genres', { type: kind }, 1800);
      genres = genresRes.items ?? [];
      const genre = param('genre', '');
      const sort = param('sort', 'latest');
      const version = param('version', 'all');
      const source = param('source', 'all');

      const genreSlugs = new Set(genres.map((g) => g.slug));
      if (
        !['latest', 'az'].includes(sort) ||
        !['all', 'vf', 'vostfr'].includes(version) ||
        (genre !== '' && !genreSlugs.has(genre))
      ) {
        throw new InvalidParameterError();
      }
      if ((kind === 'movie' || kind === 'series') && sort !== 'latest') throw new InvalidParameterError();
      if (!['all', 'voirdrama', 'frenchstream'].includes(source) || (kind !== 'drama' && source !== 'all')) {
        throw new InvalidParameterError();
      }
      if (source === 'frenchstream' && (genre !== '' || version === 'vf')) {
        throw new InvalidParameterError();
      }

      query = { version };
      if (genre !== '') query.genre = genre;
      if (kind === 'anime' || kind === 'drama') query.sort = sort;
      if (kind === 'drama') query.source = source;
      data = await api.get(endpoint, { ...query, page });
      title = label;
    }

    const buildPageUrl = (p) => {
      const qs = new URLSearchParams();
      for (const [k, v] of Object.entries({ ...query, page: p })) {
        qs.set(k, String(v));
      }
      return `${pathname}?${qs.toString()}`;
    };

    const tpl = pathname === '/recherche' ? 'search_results.twig' : 'catalog.twig';
    await render(tpl, 200, {
      title,
      items: data.items ?? [],
      pagination: data.pagination ?? {},
      warnings: data.warnings ?? [],
      page,
      query,
      genres,
      q,
      type,
      kind,
      base_path: pathname,
      is_search: pathname === '/recherche',
      previous: page > 1 ? buildPageUrl(page - 1) : null,
      next: data.pagination?.has_next ? buildPageUrl(page + 1) : null,
    });
  } catch (err) {
    if (err instanceof InvalidParameterError) {
      if (isRelay) {
        res.statusCode = 422;
        res.setHeader('Content-Type', 'application/json; charset=utf-8');
        return res.end(req.method === 'HEAD' ? '' : '{"error":"invalid_parameters"}');
      }
      await render('error.twig', 422, {
        title: 'Paramètres invalides',
        message: 'Vérifie les filtres ou saisis entre 2 et 120 caractères.',
      });
      return;
    }
    const status = err instanceof ApiError ? err.status : 503;
    if (!(err instanceof ApiError)) {
      console.error('NokaTV handler error:', err);
    }
    if (isRelay) {
      res.statusCode = status;
      res.setHeader('Content-Type', 'application/json; charset=utf-8');
      return res.end(req.method === 'HEAD' ? '' : '{"error":"service_unavailable"}');
    }
    await render('error.twig', status, {
      title: status === 404 ? 'Contenu indisponible' : 'Service momentanément indisponible',
      message:
        status === 404
          ? 'Cette fiche ou cet épisode n’est pas disponible.'
          : 'Impossible de récupérer les données. Réessaie dans quelques instants.',
    });
  }
}
