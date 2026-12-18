import assert from 'node:assert/strict';
import { afterEach, beforeEach, describe, test } from 'node:test';

import { clearApi, configureApi, mockBackend, request, rewritten } from './harness.mjs';

const locs = (xml) => [...xml.matchAll(/<loc>([^<]+)<\/loc>/g)].map((m) => m[1]);

const inventory = {
  movie: [{ type: 'movie', slug: 'dune' }, { type: 'movie', slug: '' }],
  series: [{ type: 'series', slug: 'dark' }],
  anime: Array.from({ length: 10000 }, (_, i) => ({ type: 'anime', slug: `a${i}` })),
  drama: [
    { type: 'drama', slug: 'k1', source: 'voirdrama' },
    { type: 'drama', slug: 'k2', source: 'other' },
  ],
};

describe('sitemaps', () => {
  beforeEach(() => {
    configureApi();
    delete process.env.APP_URL;
  });
  afterEach(() => {
    clearApi();
    delete process.env.APP_URL;
  });

  test('index lists one sitemap per 10 000-URL chunk', async (t) => {
    const calls = mockBackend(t, { 'sitemap-inventory': inventory });
    const res = await request(rewritten('/sitemap.xml'));
    assert.equal(res.status, 200);
    assert.equal(res.headers.get('content-type'), 'application/xml; charset=utf-8');
    assert.equal(res.headers.get('cache-control'), 'public, max-age=300');
    assert.equal(res.headers.get('x-robots-tag'), 'noindex, nofollow');
    assert.match(res.body, /^<\?xml version="1.0" encoding="UTF-8"\?>\n<sitemapindex /);
    assert.deepEqual(locs(res.body), [
      'https://nokatv.xyz/sitemap-movie-1.xml',
      'https://nokatv.xyz/sitemap-series-1.xml',
      'https://nokatv.xyz/sitemap-anime-1.xml',
      'https://nokatv.xyz/sitemap-anime-2.xml',
      'https://nokatv.xyz/sitemap-drama-1.xml',
    ]);
    assert.equal(calls[0].url.pathname, '/api/v1/sitemap-inventory');
  });

  test('movie sitemap includes static pages and skips empty slugs', async (t) => {
    mockBackend(t, { 'sitemap-inventory': inventory });
    const res = await request(rewritten('/sitemap-movie-1.xml'));
    assert.equal(res.status, 200);
    assert.match(res.body, /<urlset xmlns="http:\/\/www.sitemaps.org\/schemas\/sitemap\/0.9">/);
    assert.deepEqual(locs(res.body), [
      'https://nokatv.xyz/',
      'https://nokatv.xyz/films',
      'https://nokatv.xyz/mentions-legales',
      'https://nokatv.xyz/contact',
      'https://nokatv.xyz/dmca',
      'https://nokatv.xyz/film/dune',
    ]);
  });

  test('drama sitemap escapes query strings and drops unknown sources', async (t) => {
    mockBackend(t, { 'sitemap-inventory': inventory });
    const res = await request(rewritten('/sitemap-drama-1.xml'));
    assert.deepEqual(locs(res.body), [
      'https://nokatv.xyz/dramas',
      'https://nokatv.xyz/drama/k1?source=voirdrama',
      'https://nokatv.xyz/drama/k2',
    ]);
  });

  test('large inventories are split across pages', async (t) => {
    mockBackend(t, { 'sitemap-inventory': inventory });
    const first = locs((await request(rewritten('/sitemap-anime-1.xml'))).body);
    const second = locs((await request(rewritten('/sitemap-anime-2.xml'))).body);
    assert.equal(first.length, 10000);
    assert.equal(first[0], 'https://nokatv.xyz/animes');
    assert.deepEqual(second, ['https://nokatv.xyz/anime/a9999']);
  });

  test('out-of-range pages are 404', async (t) => {
    mockBackend(t, { 'sitemap-inventory': inventory });
    const res = await request(rewritten('/sitemap-movie-2.xml'));
    assert.equal(res.status, 404);
    assert.equal(res.body, '');
  });

  test('page 0 and unknown kinds are not sitemap routes', async (t) => {
    const calls = mockBackend(t, { 'sitemap-inventory': inventory });
    assert.equal((await request(rewritten('/sitemap-movie-0.xml'))).status, 404);
    assert.equal((await request(rewritten('/sitemap-music-1.xml'))).status, 404);
    assert.equal(calls.length, 0);
  });

  test('APP_URL overrides the host in every <loc>', async (t) => {
    process.env.APP_URL = 'https://preview.example.com/';
    mockBackend(t, { 'sitemap-inventory': inventory });
    const res = await request(rewritten('/sitemap-series-1.xml'));
    assert.deepEqual(locs(res.body), [
      'https://preview.example.com/series',
      'https://preview.example.com/film/dark',
    ]);
  });

  test('HEAD returns headers only', async (t) => {
    mockBackend(t, { 'sitemap-inventory': inventory });
    const res = await request(rewritten('/sitemap.xml'), { method: 'HEAD' });
    assert.equal(res.status, 200);
    assert.equal(res.body, '');
  });

  test('backend failure yields a 503 HTML error page', async (t) => {
    mockBackend(t, { 'sitemap-inventory': { status: 502, body: {} } });
    const res = await request(rewritten('/sitemap.xml'));
    assert.equal(res.status, 503);
    assert.match(res.headers.get('content-type'), /text\/html/);
  });
});
