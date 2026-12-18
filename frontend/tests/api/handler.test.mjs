import assert from 'node:assert/strict';
import { afterEach, beforeEach, describe, test } from 'node:test';

import { API_BASE, clearApi, configureApi, mockBackend, request, rewritten } from './harness.mjs';

const CANONICAL_RE = /<link rel="canonical" href="([^"]+)">/;
const ROBOTS_META_RE = /<meta name="robots" content="([^"]+)">/;

function assertBaseHeaders(res) {
  assert.equal(res.headers.get('x-content-type-options'), 'nosniff');
  assert.equal(res.headers.get('referrer-policy'), 'strict-origin-when-cross-origin');
  assert.ok(res.headers.has('cache-control'));
}

beforeEach(() => {
  configureApi();
  delete process.env.APP_URL;
});

afterEach(() => {
  clearApi();
});

describe('method handling', () => {
  test('rejects non GET/HEAD methods with 405', async (t) => {
    const calls = mockBackend(t);
    const res = await request(rewritten('/films'), { method: 'POST' });
    assert.equal(res.status, 405);
    assert.equal(res.headers.get('allow'), 'GET, HEAD');
    assert.equal(res.body, '');
    assertBaseHeaders(res);
    assert.equal(calls.length, 0);
  });

  test('HEAD renders headers without a body', async (t) => {
    mockBackend(t);
    const res = await request(rewritten('/contact'), { method: 'HEAD' });
    assert.equal(res.status, 200);
    assert.equal(res.body, '');
    assert.match(res.headers.get('content-type'), /text\/html/);
  });
});

describe('static pages and robots', () => {
  for (const path of ['/contact', '/dmca', '/mentions-legales']) {
    test(`${path} is indexable with a canonical link and no API call`, async (t) => {
      const calls = mockBackend(t);
      const res = await request(rewritten(path));
      assert.equal(res.status, 200);
      assertBaseHeaders(res);
      assert.equal(res.headers.get('x-robots-tag'), 'index, follow');
      assert.equal(res.headers.get('cache-control'), 'private, no-store');
      assert.equal(ROBOTS_META_RE.exec(res.body)?.[1], 'index,follow');
      assert.equal(CANONICAL_RE.exec(res.body)?.[1], `https://nokatv.xyz${path}`);
      assert.equal(calls.length, 0);
    });
  }

  test('/ma-liste renders but is not indexable', async (t) => {
    mockBackend(t);
    const res = await request(rewritten('/ma-liste'));
    assert.equal(res.status, 200);
    assert.equal(res.headers.get('x-robots-tag'), 'noindex, nofollow');
    assert.equal(ROBOTS_META_RE.exec(res.body)?.[1], 'noindex,nofollow');
    assert.equal(CANONICAL_RE.test(res.body), false);
  });

  test('unknown paths are 404 and noindex without hitting the API', async (t) => {
    const calls = mockBackend(t);
    const res = await request(rewritten('/does-not-exist'));
    assert.equal(res.status, 404);
    assert.equal(res.headers.get('x-robots-tag'), 'noindex, nofollow');
    assert.equal(CANONICAL_RE.test(res.body), false);
    assert.equal(calls.length, 0);
  });

  test('detail slugs with forbidden characters fall through to 404', async (t) => {
    const calls = mockBackend(t);
    const res = await request(rewritten('/film/a.b'));
    assert.equal(res.status, 404);
    assert.equal(calls.length, 0);
  });

  test('trailing slash is normalised before routing', async (t) => {
    mockBackend(t);
    const res = await request(rewritten('/contact/'));
    assert.equal(res.status, 200);
    assert.equal(CANONICAL_RE.exec(res.body)?.[1], 'https://nokatv.xyz/contact');
  });
});

describe('API client', () => {
  test('missing configuration yields 503 noindex', async (t) => {
    clearApi();
    const calls = mockBackend(t);
    const res = await request(rewritten('/'));
    assert.equal(res.status, 503);
    assert.equal(res.headers.get('x-robots-tag'), 'noindex, nofollow');
    assert.equal(calls.length, 0);
  });

  test('non-https base URL is refused', async (t) => {
    configureApi({ base: 'http://api.test' });
    const calls = mockBackend(t);
    const res = await request(rewritten('/'));
    assert.equal(res.status, 503);
    assert.equal(calls.length, 0);
  });

  test('home calls /api/v1/home with the API key and manual redirects', async (t) => {
    const key = configureApi({ base: `${API_BASE}/` });
    const calls = mockBackend(t, { home: { sections: [], warnings: [] } });
    const res = await request(rewritten('/'));
    assert.equal(res.status, 200);
    assert.equal(res.headers.get('x-robots-tag'), 'index, follow');
    assert.equal(calls.length, 1);
    assert.equal(calls[0].url.href, `${API_BASE}/api/v1/home?top=day`);
    assert.equal(calls[0].init.headers['X-API-Key'], key);
    assert.equal(calls[0].init.redirect, 'manual');
  });

  test('responses are cached per URL and key', async (t) => {
    const calls = mockBackend(t, { home: { sections: [] } });
    await request(rewritten('/?top=week'));
    await request(rewritten('/?top=week'));
    assert.equal(calls.length, 1);
    configureApi();
    await request(rewritten('/?top=week'));
    assert.equal(calls.length, 2);
  });

  test('backend 429 is propagated, other failures become 503', async (t) => {
    mockBackend(t, { home: { status: 429, body: {} } });
    assert.equal((await request(rewritten('/'))).status, 429);
    configureApi();
    t.mock.restoreAll();
    mockBackend(t, { home: { status: 500, body: {} } });
    assert.equal((await request(rewritten('/'))).status, 503);
  });

  test('invalid JSON from backend yields 503', async (t) => {
    mockBackend(t, { home: { status: 200, body: 'not json' } });
    assert.equal((await request(rewritten('/'))).status, 503);
  });
});

describe('parameter validation', () => {
  test('rejects unknown top values with 422 noindex', async (t) => {
    const calls = mockBackend(t);
    const res = await request(rewritten('/?top=year'));
    assert.equal(res.status, 422);
    assert.equal(res.headers.get('x-robots-tag'), 'noindex, nofollow');
    assert.equal(calls.length, 0);
  });

  test('rejects duplicated parameters', async (t) => {
    mockBackend(t, { home: { sections: [] } });
    const res = await request('/api/index?__path=/&top=day&top=week');
    assert.equal(res.status, 422);
  });

  test('rejects source on non-drama details', async (t) => {
    const calls = mockBackend(t);
    const res = await request(rewritten('/film/dune?source=voirdrama'));
    assert.equal(res.status, 422);
    assert.equal(calls.length, 0);
  });
});

describe('detail pages', () => {
  test('movie detail renders with canonical path', async (t) => {
    const calls = mockBackend(t, {
      'titles/movie/dune': { type: 'movie', slug: 'dune', title: 'Dune', episodes: [] },
    });
    const res = await request(rewritten('/film/dune'));
    assert.equal(res.status, 200);
    assert.equal(res.headers.get('x-robots-tag'), 'index, follow');
    assert.equal(CANONICAL_RE.exec(res.body)?.[1], 'https://nokatv.xyz/film/dune');
    assert.match(res.body, /Dune/);
    assert.equal(calls.length, 1);
  });

  test('/film/ falls back to series when movie is 404', async (t) => {
    const calls = mockBackend(t, {
      'titles/series/dark': { type: 'series', slug: 'dark', title: 'Dark', episodes: [] },
    });
    const res = await request(rewritten('/film/dark'));
    assert.equal(res.status, 200);
    assert.deepEqual(
      calls.map((c) => c.url.pathname),
      ['/api/v1/titles/movie/dark', '/api/v1/titles/series/dark'],
    );
  });

  test('slugs with "saison" are looked up as series first', async (t) => {
    const calls = mockBackend(t, {
      'titles/series/dark-saison-2': { type: 'series', slug: 'dark-saison-2', title: 'Dark S2', episodes: [] },
    });
    const res = await request(rewritten('/film/dark-saison-2'));
    assert.equal(res.status, 200);
    assert.equal(calls[0].url.pathname, '/api/v1/titles/series/dark-saison-2');
  });

  test('drama canonical keeps a whitelisted source', async (t) => {
    const calls = mockBackend(t, {
      'titles/drama/k1': { type: 'drama', slug: 'k1', title: 'K1', source: 'voirdrama', episodes: [] },
    });
    const res = await request(rewritten('/drama/k1?source=voirdrama'));
    assert.equal(res.status, 200);
    assert.equal(CANONICAL_RE.exec(res.body)?.[1], 'https://nokatv.xyz/drama/k1?source=voirdrama');
    assert.equal(calls[0].url.searchParams.get('source'), 'voirdrama');
  });

  test('unknown title is a 404 noindex page', async (t) => {
    mockBackend(t);
    const res = await request(rewritten('/anime/missing'));
    assert.equal(res.status, 404);
    assert.equal(res.headers.get('x-robots-tag'), 'noindex, nofollow');
    assert.equal(CANONICAL_RE.test(res.body), false);
  });
});

describe('player pages', () => {
  const anime = { type: 'anime', slug: 'naruto', title: 'Naruto', episodes: [{ id: '1', title: 'Episode 1' }] };

  test('renders with only http(s) servers and stays noindex', async (t) => {
    const calls = mockBackend(t, {
      'titles/anime/naruto': anime,
      'playback/anime/naruto/1': {
        servers: [
          { name: 'ok', url: 'https://cdn.test/v.m3u8' },
          { name: 'bad', url: 'javascript:alert(1)' },
          null,
        ],
      },
    });
    const res = await request(rewritten('/regarder-anime/naruto/1'));
    assert.equal(res.status, 200);
    assert.equal(res.headers.get('x-robots-tag'), 'noindex, nofollow');
    assert.match(res.body, /cdn\.test/);
    assert.doesNotMatch(res.body, /javascript:alert/);
    assert.equal(calls[1].url.pathname, '/api/v1/playback/anime/naruto/1');
  });

  test('movie player strips the ep- prefix', async (t) => {
    const calls = mockBackend(t, {
      'titles/movie/dune': { type: 'movie', slug: 'dune', title: 'Dune', episodes: [] },
      'playback/movie/dune/1': { servers: [{ name: 's', url: 'https://cdn.test/a' }] },
    });
    const res = await request(rewritten('/regarder/dune/ep-1'));
    assert.equal(res.status, 200);
    assert.equal(calls[1].url.pathname, '/api/v1/playback/movie/dune/1');
  });

  test('404 when no server is playable', async (t) => {
    mockBackend(t, {
      'titles/anime/naruto': anime,
      'playback/anime/naruto/2': { servers: [{ url: 'ftp://nope' }] },
    });
    const res = await request(rewritten('/regarder-anime/naruto/2'));
    assert.equal(res.status, 404);
  });
});

describe('catalog and search', () => {
  test('catalog validates genre against the backend list', async (t) => {
    mockBackend(t, { genres: { items: [{ slug: 'action', name: 'Action' }] }, animes: { items: [], pagination: {} } });
    assert.equal((await request(rewritten('/animes?genre=action'))).status, 200);
    assert.equal((await request(rewritten('/animes?genre=unknown'))).status, 422);
  });

  test('catalog forwards filters and page to the backend', async (t) => {
    const calls = mockBackend(t, {
      genres: { items: [] },
      dramas: { items: [], pagination: { has_next: true } },
    });
    const res = await request(rewritten('/dramas?source=voirdrama&sort=az&page=2'));
    assert.equal(res.status, 200);
    const backend = calls.find((c) => c.url.pathname === '/api/v1/dramas');
    assert.deepEqual(Object.fromEntries(backend.url.searchParams), {
      page: '2',
      sort: 'az',
      source: 'voirdrama',
      version: 'all',
    });
  });

  test('rejects out-of-range pages', async (t) => {
    mockBackend(t, { genres: { items: [] } });
    for (const page of ['0', '1001', '-1', 'abc']) {
      assert.equal((await request(rewritten(`/films?page=${page}`))).status, 422, `page=${page}`);
    }
  });

  test('empty /recherche renders the search form without an API call', async (t) => {
    const calls = mockBackend(t);
    const res = await request(rewritten('/recherche'));
    assert.equal(res.status, 200);
    assert.equal(res.headers.get('x-robots-tag'), 'noindex, nofollow');
    assert.equal(calls.length, 0);
  });

  test('search relay returns JSON with detail hrefs and escaped markup', async (t) => {
    mockBackend(t, {
      search: {
        items: [
          { type: 'drama', slug: 'k1', source: 'frenchstream', title: '<b>K1</b>' },
          { type: 'movie', slug: 'dune', title: 'Dune' },
        ],
        pagination: {},
      },
    });
    const res = await request(rewritten('/backend/search?q=du'), { ip: '198.51.100.10' });
    assert.equal(res.status, 200);
    assert.match(res.headers.get('content-type'), /application\/json/);
    assert.equal(res.headers.get('x-robots-tag'), 'noindex, nofollow');
    assert.doesNotMatch(res.body, /[<>]/);
    const json = JSON.parse(res.body);
    assert.deepEqual(json.items.map((i) => i.href), ['/drama/k1?source=frenchstream', '/film/dune']);
    assert.equal(json.items[0].title, '<b>K1</b>');
  });

  test('search relay reports invalid parameters as JSON 422', async (t) => {
    mockBackend(t);
    const res = await request(rewritten('/backend/search?q=a'), { ip: '198.51.100.11' });
    assert.equal(res.status, 422);
    assert.deepEqual(JSON.parse(res.body), { error: 'invalid_parameters' });
  });

  test('search is rate limited per IP', async (t) => {
    mockBackend(t, { search: { items: [] } });
    const ip = '198.51.100.12';
    for (let i = 0; i < 20; i += 1) {
      assert.equal((await request(rewritten(`/backend/search?q=q${i}`), { ip })).status, 200);
    }
    const limited = await request(rewritten('/backend/search?q=over'), { ip });
    assert.equal(limited.status, 429);
    assert.equal(limited.headers.get('retry-after'), '60');
    assert.deepEqual(JSON.parse(limited.body), { error: 'rate_limited' });
  });
});
