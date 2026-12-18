import assert from 'node:assert/strict';
import { afterEach, describe, test } from 'node:test';

import {
  detailLink,
  hostBaseUrl,
  isValidHttpUrl,
  parseRequestUrl,
  playbackLink,
  sitemapItemPath,
  xmlEscape,
} from '../../api/index.mjs';

describe('detailLink', () => {
  test('movies and series share the /film/ route', () => {
    assert.equal(detailLink({ type: 'movie', slug: 'dune' }), '/film/dune');
    assert.equal(detailLink({ type: 'series', slug: 'dark-saison-1' }), '/film/dark-saison-1');
  });

  test('anime is the fallback for anime and unknown types', () => {
    assert.equal(detailLink({ type: 'anime', slug: 'one-piece' }), '/anime/one-piece');
    assert.equal(detailLink({ type: 'other', slug: 'x' }), '/anime/x');
    assert.equal(detailLink({}), '/anime/');
    assert.equal(detailLink(null), '/anime/');
  });

  test('drama keeps only whitelisted sources in the query string', () => {
    assert.equal(detailLink({ type: 'drama', slug: 'k1', source: 'voirdrama' }), '/drama/k1?source=voirdrama');
    assert.equal(detailLink({ type: 'drama', slug: 'k1', source: 'frenchstream' }), '/drama/k1?source=frenchstream');
    assert.equal(detailLink({ type: 'drama', slug: 'k1', source: 'evil' }), '/drama/k1');
    assert.equal(detailLink({ type: 'movie', slug: 'k1', source: 'voirdrama' }), '/film/k1');
  });

  test('encodes the slug', () => {
    assert.equal(detailLink({ type: 'movie', slug: 'a b/c?d' }), '/film/a%20b%2Fc%3Fd');
  });

  test('accepts Twing Map contexts', () => {
    const item = new Map([
      ['type', 'drama'],
      ['slug', 'k2'],
      ['source', 'frenchstream'],
    ]);
    assert.equal(detailLink(item), '/drama/k2?source=frenchstream');
  });
});

describe('playbackLink', () => {
  test('movies and series use /regarder/<slug>/ep-<n>', () => {
    assert.equal(playbackLink({ type: 'movie', slug: 'dune' }, 1), '/regarder/dune/ep-1');
    assert.equal(playbackLink({ type: 'series', slug: 'dark' }, '3'), '/regarder/dark/ep-3');
  });

  test('drama and anime use their own prefixes', () => {
    assert.equal(playbackLink({ type: 'drama', slug: 'k1' }, 2), '/regarder-drama/k1/2');
    assert.equal(
      playbackLink({ type: 'drama', slug: 'k1', source: 'voirdrama' }, 2),
      '/regarder-drama/k1/2?source=voirdrama',
    );
    assert.equal(playbackLink({ type: 'anime', slug: 'naruto' }, 'ep-12'), '/regarder-anime/naruto/ep-12');
  });

  test('encodes slug and episode, tolerates a missing episode', () => {
    assert.equal(playbackLink({ type: 'anime', slug: 'a b' }, 'x/y'), '/regarder-anime/a%20b/x%2Fy');
    assert.equal(playbackLink({ type: 'anime', slug: 's' }, undefined), '/regarder-anime/s/');
  });
});

describe('sitemapItemPath', () => {
  test('skips rows without slug', () => {
    assert.equal(sitemapItemPath({ type: 'movie' }), null);
    assert.equal(sitemapItemPath(null), null);
  });

  test('maps each type to its canonical detail path', () => {
    assert.equal(sitemapItemPath({ type: 'movie', slug: 'm' }), '/film/m');
    assert.equal(sitemapItemPath({ type: 'series', slug: 's' }), '/film/s');
    assert.equal(sitemapItemPath({ slug: 'a' }), '/anime/a');
    assert.equal(sitemapItemPath({ type: 'drama', slug: 'd' }), '/drama/d');
    assert.equal(sitemapItemPath({ type: 'drama', slug: 'd', source: 'voirdrama' }), '/drama/d?source=voirdrama');
    assert.equal(sitemapItemPath({ type: 'drama', slug: 'd', source: 'other' }), '/drama/d');
  });
});

describe('parseRequestUrl', () => {
  const parse = (url) => parseRequestUrl({ url });

  test('uses the Vercel __path rewrite and drops it from the params', () => {
    const { pathname, searchParams } = parse('/api/index?__path=/films&page=2');
    assert.equal(pathname, '/films');
    assert.equal(searchParams.get('page'), '2');
    assert.equal(searchParams.has('__path'), false);
  });

  test('falls back to the raw pathname without rewrite', () => {
    assert.equal(parse('/dramas?x=1').pathname, '/dramas');
    assert.equal(parseRequestUrl({}).pathname, '/');
  });

  test('normalises leading and trailing slashes', () => {
    assert.equal(parse('/api/index?__path=films/').pathname, '/films');
    assert.equal(parse('/api/index?__path=/').pathname, '/');
    assert.equal(parse('/api/index?__path=').pathname, '/');
  });

  test('decodes percent-encoding and survives malformed sequences', () => {
    assert.equal(parse('/api/index?__path=%2Fanime%2Fa%2520b').pathname, '/anime/a b');
    assert.equal(parse('/anime/%E0%A4%A').pathname, '/anime/%E0%A4%A');
  });
});

test('xmlEscape escapes the five XML entities', () => {
  assert.equal(xmlEscape(`a&b<c>d"e'f`), 'a&amp;b&lt;c&gt;d&quot;e&apos;f');
  assert.equal(xmlEscape(42), '42');
});

describe('hostBaseUrl', () => {
  const original = process.env.APP_URL;
  afterEach(() => {
    if (original === undefined) delete process.env.APP_URL;
    else process.env.APP_URL = original;
  });

  test('defaults to the production host', () => {
    delete process.env.APP_URL;
    assert.equal(hostBaseUrl(), 'https://nokatv.xyz');
  });

  test('strips trailing slashes from APP_URL', () => {
    process.env.APP_URL = 'https://preview.example.com//';
    assert.equal(hostBaseUrl(), 'https://preview.example.com');
  });

  test('rejects APP_URL values with a path or bad scheme', () => {
    process.env.APP_URL = 'https://example.com/evil';
    assert.equal(hostBaseUrl(), 'https://nokatv.xyz');
    process.env.APP_URL = 'javascript:alert(1)';
    assert.equal(hostBaseUrl(), 'https://nokatv.xyz');
  });
});

test('isValidHttpUrl only accepts http(s) URLs', () => {
  assert.equal(isValidHttpUrl('https://cdn.test/a.m3u8'), true);
  assert.equal(isValidHttpUrl('http://cdn.test/a'), true);
  assert.equal(isValidHttpUrl('javascript:alert(1)'), false);
  assert.equal(isValidHttpUrl('data:text/html,x'), false);
  assert.equal(isValidHttpUrl('/relative'), false);
  assert.equal(isValidHttpUrl(''), false);
  assert.equal(isValidHttpUrl(undefined), false);
});
