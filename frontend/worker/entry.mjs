import { createArrayLoader, createEnvironment, createFilter, createFunction } from 'twing';
import { ASSET_VERSION, TEMPLATES } from 'virtual:nokatv-templates';

const CACHE_MAX_ENTRIES = 200;
const KV_BACKUP_MIN_INTERVAL_MS = 15 * 60 * 1000;
const KV_BACKUP_TTL_SECONDS = 7 * 86400;
const apiCache = new Map();
const searchBuckets = new Map();
const kvWrittenAt = new Map();

class InvalidParameterError extends Error {}
class ApiError extends Error {
  constructor(status) {
    super('API indisponible');
    this.status = status;
  }
}

function envVar(env, name, fallback = '') {
  const val = env?.[name];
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

let cachedTwig = null;
function getTwig() {
  if (cachedTwig) return cachedTwig;
  const loader = createArrayLoader(TEMPLATES);
  const twig = createEnvironment(loader, { autoescape: 'html', strictVariables: false });
  twig.globals.set('asset_version', ASSET_VERSION);
  twig.addFunction(createFunction('detail_link', async (_ec, item) => detailLink(item), [{ name: 'item' }]));
  twig.addFunction(
    createFunction('playback_link', async (_ec, item, episode) => playbackLink(item, episode), [
      { name: 'item' },
      { name: 'episode' },
    ]),
  );
  twig.addFilter(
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
  cachedTwig = twig;
  return twig;
}

function buildApiClient(env) {
  const base = envVar(env, 'NOKATV_API_BASE_URL');
  const key = envVar(env, 'NOKATV_API_KEY');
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
      const now = Date.now();
      const cached = apiCache.get(url);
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
            'User-Agent': 'NokaTV-Worker/0.1',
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
      apiCache.set(url, { data, expiresAt: now + ttlSeconds * 1000 });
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

function searchAllowed(request) {
  const rawIp =
    request.headers.get('cf-connecting-ip') ||
    request.headers.get('x-real-ip') ||
    'unknown';
  const now = Math.floor(Date.now() / 1000);
  const cutoff = now - 60;

  for (const [k, times] of searchBuckets.entries()) {
    const filtered = times.filter((t) => t > cutoff);
    if (filtered.length === 0) searchBuckets.delete(k);
    else searchBuckets.set(k, filtered);
  }

  const globalTimes = searchBuckets.get('global') ?? [];
  const localTimes = searchBuckets.get(rawIp) ?? [];
  if (globalTimes.length >= 60 || localTimes.length >= 20) {
    return false;
  }
  globalTimes.push(now);
  localTimes.push(now);
  searchBuckets.set('global', globalTimes);
  searchBuckets.set(rawIp, localTimes);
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

function hostBaseUrl(env) {
  const raw = envVar(env, 'APP_URL', 'https://nokatv.fun').trim().replace(/\/+$/, '');
  return /^https?:\/\/[^/]+$/.test(raw) ? raw : 'https://nokatv.fun';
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

function baseHeaders(isIndexablePath) {
  return {
    'X-Content-Type-Options': 'nosniff',
    'Referrer-Policy': 'strict-origin-when-cross-origin',
    'Cache-Control': 'private, no-store',
    'X-Robots-Tag': isIndexablePath ? 'index, follow' : 'noindex, nofollow',
  };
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

async function handleSitemap(request, env, pathname, sitemapMatch) {
  const api = buildApiClient(env);
  const inv = await api.get('sitemap-inventory', {}, 300, 60000);
  const host = hostBaseUrl(env);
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
    for (let i = 0; i < list.length; i += 10000) groups.push(list.slice(i, i + 10000));
    chunks[kind] = groups;
  }
  const hdrs = {
    'Content-Type': 'application/xml; charset=utf-8',
    'Cache-Control': 'public, max-age=300',
    'X-Content-Type-Options': 'nosniff',
  };
  if (pathname === '/sitemap.xml') {
    let xml = '<?xml version="1.0" encoding="UTF-8"?>\n<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">';
    for (const kind of Object.keys(chunks)) {
      chunks[kind].forEach((_, idx) => {
        xml += `<sitemap><loc>${xmlEscape(`${host}/sitemap-${kind}-${idx + 1}.xml`)}</loc></sitemap>`;
      });
    }
    xml += '</sitemapindex>';
    return new Response(request.method === 'HEAD' ? null : xml, { status: 200, headers: hdrs });
  }
  const pageUrls = chunks[sitemapMatch[1]]?.[Number(sitemapMatch[2]) - 1];
  if (!pageUrls) return new Response(null, { status: 404, headers: hdrs });
  let xml = '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">';
  for (const p of pageUrls) xml += `<url><loc>${xmlEscape(`${host}${p}`)}</loc></url>`;
  xml += '</urlset>';
  return new Response(request.method === 'HEAD' ? null : xml, { status: 200, headers: hdrs });
}

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    if (url.hostname === 'www.nokatv.fun' || url.hostname === 'www.nokatv.xyz') {
      url.hostname = url.hostname.slice(4);
      return Response.redirect(url.toString(), 308);
    }
    let rawPath = url.pathname;
    if (rawPath.length > 1 && rawPath.endsWith('/')) rawPath = rawPath.slice(0, -1);
    let pathname;
    try {
      pathname = decodeURIComponent(rawPath) || '/';
    } catch {
      pathname = rawPath || '/';
    }

    // Serve static assets from Workers Static Assets directly (zero Worker CPU on cache)
    if (
      env.ASSETS &&
      (pathname.startsWith('/assets/') || pathname.startsWith('/static/') || pathname === '/robots.txt')
    ) {
      return env.ASSETS.fetch(request);
    }

    const searchParams = url.searchParams;
    const isRelay = pathname === '/backend/search';
    const isIndexablePath =
      ['/', '/films', '/series', '/animes', '/dramas', '/mentions-legales', '/contact', '/dmca'].includes(pathname) ||
      /^\/(film|serie|anime|drama)\/([A-Za-z0-9_-]{1,200})$/.test(pathname);

    if (request.method !== 'GET' && request.method !== 'HEAD') {
      return new Response(null, {
        status: 405,
        headers: { ...baseHeaders(isIndexablePath), Allow: 'GET, HEAD' },
      });
    }

    // Edge HTML cache for public GET pages to stay comfortably inside the 10ms free-tier CPU budget
    const isCacheablePage =
      request.method === 'GET' &&
      !isRelay &&
      isIndexablePath &&
      !pathname.startsWith('/contact') &&
      !pathname.startsWith('/dmca') &&
      !pathname.startsWith('/mentions-legales');
    const edgeCache = typeof caches !== 'undefined' ? caches.default : null;
    const staleCacheReq = isCacheablePage && edgeCache
      ? new Request(`${url.origin}${url.pathname}${url.search}${url.search ? '&' : '?'}__nokatv_stale=1`)
      : null;
    const isTopCatalog =
      ['/', '/films', '/series', '/animes', '/dramas'].includes(pathname) &&
      (pathname === '/'
        ? ['', 'day', 'week', 'month'].includes(searchParams.get('top') || '')
        : (!searchParams.has('genre') && !searchParams.has('source') && (!searchParams.has('page') || searchParams.get('page') === '1') && (!searchParams.has('version') || searchParams.get('version') === 'all') && (!searchParams.has('sort') || searchParams.get('sort') === 'latest')));
    const kvBackupKey = isCacheablePage && isTopCatalog
      ? `html_backup:${pathname}${pathname === '/' ? `?top=${searchParams.get('top') || 'day'}` : ''}`
      : null;

    if (isCacheablePage && edgeCache) {
      const hit = await edgeCache.match(request);
      if (hit) {
        const res = new Response(hit.body, hit);
        res.headers.set('X-Worker-Cache', 'HIT');
        return res;
      }
    }

    let canonicalPath = pathname;
    if (pathname.startsWith('/drama/')) {
      const src = searchParams.get('source');
      if (src === 'voirdrama' || src === 'frenchstream') {
        canonicalPath += `?${new URLSearchParams({ source: src }).toString()}`;
      }
    }

    const contactEmail = envVar(env, 'CONTACT_EMAIL', 'contact@nokatv.xyz');
    const canonicalBase = hostBaseUrl(env);
    const twig = getTwig();

    const render = async (template, statusCode, data = {}, cacheSeconds = 0) => {
      const isErr = statusCode >= 400;
      const hdrs = {
        ...baseHeaders(isErr ? false : isIndexablePath),
        'Content-Type': 'text/html; charset=utf-8',
        'X-Worker-Cache': 'MISS',
      };
      if (cacheSeconds > 0 && !isErr) {
        hdrs['Cache-Control'] = `public, max-age=0, s-maxage=${cacheSeconds}`;
      }
      const html = await twig.render(template, {
        asset_version: ASSET_VERSION,
        canonical_base: canonicalBase,
        canonical_path: canonicalPath,
        contact_email: contactEmail,
        indexable: isErr ? false : isIndexablePath,
        gtag: !isErr,
        path: pathname,
        query: {},
        ...data,
      });
      const response = new Response(request.method === 'HEAD' ? null : html, { status: statusCode, headers: hdrs });
      if (cacheSeconds > 0 && !isErr && isCacheablePage && edgeCache && ctx?.waitUntil) {
        ctx.waitUntil(edgeCache.put(request, response.clone()));
        if (staleCacheReq) {
          const staleHdrs = { ...hdrs, 'Cache-Control': 'public, max-age=0, s-maxage=86400' };
          ctx.waitUntil(edgeCache.put(staleCacheReq, new Response(html, { status: 200, headers: staleHdrs })));
        }
        if (kvBackupKey && env.SITEMAP_KV) {
          const last = kvWrittenAt.get(kvBackupKey) || 0;
          const nowMs = Date.now();
          if (nowMs - last >= KV_BACKUP_MIN_INTERVAL_MS) {
            kvWrittenAt.set(kvBackupKey, nowMs);
            ctx.waitUntil(
              env.SITEMAP_KV.put(kvBackupKey, html, { expirationTtl: KV_BACKUP_TTL_SECONDS }).catch(() => {}),
            );
          }
        }
      }
      return response;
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
        return await render(`${pathname.slice(1)}.twig`, 200, { title: titles[pathname] });
      }

      if (pathname === '/ma-liste') {
        return await render('saved.twig', 200, { title: 'Ma liste' });
      }

      const detailMatch = /^\/(anime|drama|film|serie)\/([A-Za-z0-9_-]{1,200})$/.exec(pathname);
      const playerMatch = /^\/(regarder-anime|regarder-drama|regarder)\/([A-Za-z0-9_-]{1,200})\/([A-Za-z0-9_-]{1,220})$/.exec(pathname);
      const sitemapMatch = /^\/sitemap-(movie|series|anime|drama)-([1-9][0-9]*)\.xml$/.exec(pathname);

      if (pathname === '/sitemap.xml' || sitemapMatch) {
        return await handleSitemap(request, env, pathname, sitemapMatch);
      }

      if (!sections[pathname] && !['/', '/recherche', '/backend/search'].includes(pathname) && !detailMatch && !playerMatch) {
        return await render('error.twig', 404, {
          title: 'Page introuvable',
          message: 'Cette page n’existe pas.',
        });
      }

      const api = buildApiClient(env);

      if (pathname === '/') {
        const top = param('top', 'day');
        if (!['day', 'week', 'month'].includes(top)) throw new InvalidParameterError();
        const data = await api.get('home', { top }, 300, 12000);
        return await render(
          'home.twig',
          200,
          { title: 'Accueil', sections: data.sections ?? [], warnings: data.warnings ?? [], top },
          300,
        );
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
          return await render(tpl, 200, { title: item.title, item, back }, 900);
        }

        const episodeId = routePrefix === 'regarder' ? match[3].replace(/^ep-/, '') : match[3];
        const params = kind === 'drama' ? { source: item.source } : {};
        const play = await api.get(`playback/${kind}/${encodeURIComponent(slug)}/${encodeURIComponent(episodeId)}`, params, 60);
        play.servers = (play.servers ?? []).filter((s) => s && typeof s === 'object' && isValidHttpUrl(s.url));
        if (play.servers.length === 0) throw new ApiError(404);
        const currentEpisode = (item.episodes ?? []).find((ep) => String(ep.id) === episodeId) ?? null;
        return await render('player.twig', 200, {
          title: item.title + (currentEpisode ? ` — ${currentEpisode.title}` : ''),
          item,
          play,
          episode: currentEpisode,
          back,
        });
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
          return await render('search.twig', 200, { title: 'Recherche', type });
        }
        if (q.length < 2 || q.length > 120 || page > 100) throw new InvalidParameterError();
        if (!searchAllowed(request)) {
          const hdrs = { ...baseHeaders(false), 'Retry-After': '60' };
          if (isRelay) {
            hdrs['Content-Type'] = 'application/json; charset=utf-8';
            return new Response(request.method === 'HEAD' ? null : '{"error":"rate_limited"}', { status: 429, headers: hdrs });
          }
          return await render('error.twig', 429, {
            title: 'Trop de recherches',
            message: 'Patiente une minute avant de réessayer.',
          });
        }
        data = await api.get('search', { q, page, type });
        if (isRelay) {
          const items = (data.items ?? []).map((item) => ({ ...item, href: detailLink(item) }));
          const body = JSON.stringify({ ...data, items }).replace(/</g, '\\u003C').replace(/>/g, '\\u003E');
          return new Response(request.method === 'HEAD' ? null : body, {
            status: 200,
            headers: { ...baseHeaders(false), 'Content-Type': 'application/json; charset=utf-8' },
          });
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
        if (source === 'frenchstream' && (genre !== '' || version === 'vf')) throw new InvalidParameterError();

        query = { version };
        if (genre !== '') query.genre = genre;
        if (kind === 'anime' || kind === 'drama') query.sort = sort;
        if (kind === 'drama') query.source = source;
        data = await api.get(endpoint, { ...query, page }, 300, 12000);
        title = label;
      }

      const buildPageUrl = (p) => {
        const qs = new URLSearchParams();
        for (const [k, v] of Object.entries({ ...query, page: p })) qs.set(k, String(v));
        return `${pathname}?${qs.toString()}`;
      };

      const tpl = pathname === '/recherche' ? 'search_results.twig' : 'catalog.twig';
      return await render(
        tpl,
        200,
        {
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
        },
        pathname === '/recherche' ? 0 : 300,
      );
    } catch (err) {
      if (err instanceof InvalidParameterError) {
        if (isRelay) {
          return new Response(request.method === 'HEAD' ? null : '{"error":"invalid_parameters"}', {
            status: 422,
            headers: { ...baseHeaders(false), 'Content-Type': 'application/json; charset=utf-8' },
          });
        }
        return await render('error.twig', 422, {
          title: 'Paramètres invalides',
          message: 'Vérifie les filtres ou saisis entre 2 et 120 caractères.',
        });
      }
      const status = err instanceof ApiError ? err.status : 503;
      if (!(err instanceof ApiError)) console.error('NokaTV worker error:', err);
      if (isCacheablePage && status >= 500) {
        if (edgeCache && staleCacheReq) {
          const stale = await edgeCache.match(staleCacheReq);
          if (stale) {
            const staleHdrs = new Headers(stale.headers);
            staleHdrs.set('Cache-Control', 'public, max-age=0, s-maxage=30');
            staleHdrs.set('X-Worker-Cache', 'STALE');
            staleHdrs.set('X-Robots-Tag', 'index, follow');
            return new Response(stale.body, { status: 200, headers: staleHdrs });
          }
        }
        if (kvBackupKey && env.SITEMAP_KV) {
          try {
            const kvHtml = await env.SITEMAP_KV.get(kvBackupKey, 'text');
            if (kvHtml) {
              const kvHdrs = {
                ...baseHeaders(true),
                'Content-Type': 'text/html; charset=utf-8',
                'Cache-Control': 'public, max-age=0, s-maxage=30',
                'X-Worker-Cache': 'KV-STALE',
              };
              const res = new Response(kvHtml, { status: 200, headers: kvHdrs });
              if (edgeCache && staleCacheReq && ctx?.waitUntil) {
                ctx.waitUntil(edgeCache.put(staleCacheReq, res.clone()));
              }
              return res;
            }
          } catch {}
        }
      }
      if (isRelay) {
        return new Response(request.method === 'HEAD' ? null : '{"error":"service_unavailable"}', {
          status,
          headers: { ...baseHeaders(false), 'Content-Type': 'application/json; charset=utf-8' },
        });
      }
      return await render('error.twig', status, {
        title: status === 404 ? 'Contenu indisponible' : 'Service momentanément indisponible',
        message:
          status === 404
            ? 'Cette fiche ou cet épisode n’est pas disponible.'
            : 'Impossible de récupérer les données. Réessaie dans quelques instants.',
      });
    }
  },
};

