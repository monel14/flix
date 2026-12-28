// Pure JS HTML templates matching frontend/templates/*.twig (zero Twing CPU overhead).
// Original Twig templates stay untouched for the PHP runtime.

export function esc(v) {
  if (v === null || v === undefined) return '';
  return String(v)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;');
}

export function detailLink(item) {
  const type = String(item?.type ?? '');
  const slug = encodeURIComponent(String(item?.slug ?? ''));
  const base = type === 'movie' || type === 'series' ? '/film/' : type === 'drama' ? '/drama/' : '/anime/';
  const source = String(item?.source ?? '');
  const suffix =
    type === 'drama' && (source === 'frenchstream' || source === 'voirdrama')
      ? `?source=${encodeURIComponent(source)}`
      : '';
  return `${base}${slug}${suffix}`;
}

export function playbackLink(item, episode) {
  const type = String(item?.type ?? '');
  const slug = encodeURIComponent(String(item?.slug ?? ''));
  const ep = encodeURIComponent(String(episode ?? ''));
  const prefix =
    type === 'movie' || type === 'series'
      ? `/regarder/${slug}/ep-`
      : type === 'drama'
        ? `/regarder-drama/${slug}/`
        : `/regarder-anime/${slug}/`;
  const source = String(item?.source ?? '');
  const suffix =
    type === 'drama' && (source === 'frenchstream' || source === 'voirdrama')
      ? `?source=${encodeURIComponent(source)}`
      : '';
  return `${prefix}${ep}${suffix}`;
}

function versionBadge(version) {
  const v = String(version ?? '').trim().toUpperCase();
  if (!v) return '';
  const cls = v.includes('VF') || v.includes('FRENCH') ? 'card-badge--vf' : 'card-badge--vostfr';
  return `<span class="card-badge ${cls}">${esc(v)}</span>`;
}

function padEp(num) {
  const s = String(num ?? '');
  return s.length === 1 ? `0${s}` : s;
}

function genreSlug(g) {
  return String(g ?? '').toLowerCase().replace(/ /g, '-');
}

function groupBySeason(episodes) {
  const map = new Map();
  for (const ep of episodes ?? []) {
    const key = String(ep?.season ?? 1);
    if (!map.has(key)) map.set(key, []);
    map.get(key).push(ep);
  }
  return [...map.entries()];
}

function cleanText(v, maxLen = 180) {
  const s = String(v ?? '').replace(/\s+/g, ' ').trim();
  if (!s) return '';
  return s.length > maxLen ? `${s.slice(0, maxLen - 1).trimEnd()}…` : s;
}

function absoluteOgImage(raw, canonicalBase) {
  const s = String(raw ?? '').trim();
  if (!s) return '';
  if (/^https?:\/\//i.test(s)) return s;
  if (s.startsWith('/')) return `${canonicalBase}${s}`;
  return '';
}

function buildOgMeta(ctx, canonicalBase, canonicalPath) {
  if (!ctx.gtag) return '';
  const og = ctx.og ?? {};
  const title = cleanText(og.title || `${ctx.title} — NokaTV`, 110);
  const desc = cleanText(
    og.description || 'Films, séries, animés et K-Dramas en streaming VF et VOSTFR sur NokaTV.',
    180,
  );
  const type = og.type || 'website';
  const url = `${canonicalBase}${canonicalPath}`;
  const image = absoluteOgImage(og.image, canonicalBase);
  const card = image ? 'summary_large_image' : 'summary';

  return (
    `<meta name="description" content="${esc(desc)}">` +
    `<meta property="og:site_name" content="NokaTV">` +
    `<meta property="og:locale" content="fr_FR">` +
    `<meta property="og:type" content="${esc(type)}">` +
    `<meta property="og:title" content="${esc(title)}">` +
    `<meta property="og:description" content="${esc(desc)}">` +
    `<meta property="og:url" content="${esc(url)}">` +
    (image ? `<meta property="og:image" content="${esc(image)}">` : '') +
    `<meta name="twitter:card" content="${card}">` +
    `<meta name="twitter:title" content="${esc(title)}">` +
    `<meta name="twitter:description" content="${esc(desc)}">` +
    (image ? `<meta name="twitter:image" content="${esc(image)}">` : '')
  );
}

function layout(ctx, content, headExtra = '', bodyClass = '') {
  const path = String(ctx.path ?? '/');
  const indexable = Boolean(ctx.indexable);
  const canonicalBase = ctx.canonical_base || 'https://nokatv.fun';
  const canonicalPath = ctx.canonical_path || path;
  const assetVersion = ctx.asset_version || 'dev';
  const q = ctx.q ?? '';
  const active = (cond) => (cond ? 'active' : '');
  const isDrama = path.startsWith('/drama') || path.startsWith('/dramas');
  const isAnime = path.startsWith('/anime') || path.startsWith('/animes');
  const ogMeta = buildOgMeta(ctx, canonicalBase, canonicalPath);

  return `<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover"><meta name="robots" content="${indexable ? 'index,follow' : 'noindex,nofollow'}">${indexable ? `<link rel="canonical" href="${esc(canonicalBase)}${esc(canonicalPath)}">` : ''}<meta name="theme-color" content="#487c91"><meta name="admaven-placement" content="Bqjk9qjkH"><title>${esc(ctx.title)} — NokaTV</title>${ogMeta}<link rel="icon" href="/static/icons/icon.svg"><link rel="stylesheet" href="/static/icons/icons.css"><link rel="stylesheet" href="/static/style.css?v=${esc(assetVersion)}"><link rel="stylesheet" href="/static/frontend.css?v=${esc(assetVersion)}">${headExtra}${ctx.gtag ? `<!-- Google Analytics : jamais sur une page d'erreur (503, 404, 422) --><script async src="https://www.googletagmanager.com/gtag/js?id=G-F96G5JC4K3"></script><script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}gtag('js',new Date());gtag('config','G-F96G5JC4K3');</script>` : ''}</head><body${bodyClass ? ` class="${esc(bodyClass)}"` : ''}><header class="site-header" id="site-header"><div class="header-inner"><a class="brand" href="/"><div class="brand-icon"><i class="fas fa-play"></i></div><span>Noka<b>TV</b></span></a><nav class="main-nav"><a href="/" class="nav-link ${active(path === '/')}">Accueil</a><a href="/films" class="nav-link ${active(path.startsWith('/films'))}">Films</a><a href="/series" class="nav-link ${active(path.startsWith('/series'))}">Séries</a><a href="/dramas" class="nav-link ${active(isDrama)}">K-Dramas</a><a href="/animes" class="nav-link ${active(isAnime)}">Animés</a><a href="/ma-liste" class="nav-link ${active(path === '/ma-liste')}"><i class="fas fa-bookmark" style="font-size: 0.8rem;"></i> Ma Liste</a></nav><div id="live-search" class="search-shell" data-query="${esc(q)}"><form class="search-bar" action="/recherche" method="get"><div class="search-input-wrapper"><i class="fas fa-magnifying-glass search-icon"></i><input type="text" name="q" id="search-input" placeholder="Films, séries, animés…" value="${esc(q)}"></div></form></div></div></header><main class="site-main">${content}</main><nav class="mobile-bottom-bar" aria-label="Navigation mobile"><a href="/" class="mobile-tab ${active(path === '/')}"><i class="fas fa-house"></i><span>Accueil</span></a><a href="/films" class="mobile-tab ${active(path.startsWith('/films'))}"><i class="fas fa-film"></i><span>Films</span></a><a href="/series" class="mobile-tab ${active(path.startsWith('/series'))}"><i class="fas fa-tv"></i><span>Séries</span></a><a href="/animes" class="mobile-tab ${active(isAnime)}"><i class="fas fa-dragon"></i><span>Animés</span></a><a href="/ma-liste" class="mobile-tab ${active(path === '/ma-liste')}"><i class="fas fa-bookmark"></i><span>Ma Liste</span></a></nav><footer class="site-footer"><p>© 2026 NokaTV — Plateforme de streaming multi-sources (Films, Séries, K-Dramas &amp; Animés).</p><p class="footer-links"><a href="https://nokatv.xyz/alternative">État des sites &amp; Alternatives</a> · <a href="/mentions-legales">Mentions légales</a> · <a href="/contact">Contact</a> · <a href="/dmca">DMCA</a></p><p class="footer-links footer-tg">Telegram : <a href="https://t.me/voirtvv" target="_blank" rel="noopener noreferrer">Principal</a> · <a href="https://t.me/voir_series" target="_blank" rel="noopener noreferrer">Séries</a> · <a href="https://t.me/voirmanga" target="_blank" rel="noopener noreferrer">Animés</a> · <a href="https://t.me/voirkdrama" target="_blank" rel="noopener noreferrer">K-Dramas</a> · <a href="https://t.me/voirdessinanimer" target="_blank" rel="noopener noreferrer">Animation</a></p></footer><script type="module" src="/assets/app.js?v=${esc(assetVersion)}"></script><script defer src="/static/hero.js?v=${esc(assetVersion)}"></script></body></html>`;
}

function renderRailCard(item, showEp = false) {
  return `<a href="${esc(detailLink(item))}" class="stream-card"><div class="card-poster-wrap"><img src="${esc(item.image_url)}" alt="${esc(item.title)}" loading="lazy">${versionBadge(item.version)}<div class="card-play-overlay"><div class="card-play-btn"><i class="fas fa-play"></i></div></div></div><div class="card-details"><p class="card-title">${esc(item.title)}</p>${showEp && item.latest_episode ? `<p class="card-meta-line"><span>Ép. ${esc(item.latest_episode)}</span></p>` : ''}</div></a>`;
}

function renderHome(ctx) {
  const sections = ctx.sections ?? {};
  const heroSlides = sections.hero?.items ?? [];
  const recentMovies = sections.movies?.items ?? [];
  const recentSeries = sections.series?.items ?? [];
  const animationMovies = sections.animation_movies?.items ?? [];
  const popularAnimes = sections.animes?.items ?? [];
  const popularDramas = sections.dramas?.items ?? [];
  const topFilter = ctx.top || 'day';
  const top = (sections.top?.items ?? []).slice(0, 10);

  let html = '';
  if (heroSlides.length) {
    const slidesHtml = heroSlides
      .map((slide, idx) => {
        const imgUrl = String(slide.image_url ?? '');
        const heroImageSd = imgUrl.replace('/w780/', '/w500/');
        const dataItem = JSON.stringify({
          title: slide.title,
          slug: slide.slug,
          image: heroImageSd,
          version: slide.version || '',
          source: slide.source || 'coflix',
          type: slide.type || 'movie',
        });
        const headingTag = idx === 0 ? 'h1' : 'h2';
        return `<div class="hero-slide ${idx === 0 ? 'active' : ''}" data-slide-index="${idx}"><div class="hero-slide-backdrop" style="background-image: url('${esc(imgUrl)}');" data-src="${esc(imgUrl)}"${heroImageSd !== imgUrl ? ` data-fallback="${esc(heroImageSd)}"` : ''}></div><div class="hero-slide-content"><div class="hero-slide-meta">${slide.version ? `<span class="hero-meta-text">${esc(slide.version)}</span>` : ''}${slide.year ? `<span class="hero-meta-divider">·</span><span class="hero-meta-text">${esc(slide.year)}</span>` : ''}</div><${headingTag} class="hero-slide-title">${esc(slide.title)}</${headingTag}>${slide.synopsis ? `<p class="hero-slide-synopsis">${esc(slide.synopsis)}</p>` : ''}<div class="hero-slide-actions"><a href="${esc(detailLink(slide))}" class="btn-cta btn-cta--primary btn-cta--big"><i class="fas fa-play"></i> Regarder</a><button type="button" class="btn-cta btn-cta--secondary hero-watchlist-btn" data-item="${esc(dataItem)}" aria-label="Ajouter ${esc(slide.title)} à ma liste"><i class="fas fa-plus"></i> <span>Ma Liste</span></button></div></div>${imgUrl ? `<div class="hero-slide-poster"><img src="${esc(heroImageSd)}" alt="${esc(slide.title)}" loading="eager" decoding="async" width="500" height="750" onerror="this.closest('.hero-slide-poster').style.display='none'"></div>` : ''}</div>`;
      })
      .join('');
    const controls =
      heroSlides.length > 1
        ? `<button class="hero-nav hero-nav--prev" id="hero-prev" aria-label="Précédent"><i class="fas fa-chevron-left"></i></button><button class="hero-nav hero-nav--next" id="hero-next" aria-label="Suivant"><i class="fas fa-chevron-right"></i></button><div class="hero-dots" id="hero-dots">${heroSlides.map((_, idx) => `<button class="hero-dot ${idx === 0 ? 'active' : ''}" data-idx="${idx}" aria-label="Slide ${idx + 1}"><span class="hero-dot-fill"></span></button>`).join('')}</div>`
        : '';
    html += `<section class="hero-slider-section" id="hero-slider"><div class="hero-slides-wrapper">${slidesHtml}</div>${controls}</section>`;
  }

  html += `<section class="content-section content-section--important continue-watching-section" id="continue-watching-section"><div class="section-header"><h2 class="section-title section-title--large"><i class="fas fa-clock-rotate-left"></i> Reprendre la lecture</h2></div><div class="cards-rail" id="continue-watching-rail"></div></section>`;

  if (top.length) {
    html += `<section class="content-section content-section--important"><div class="section-header"><h2 class="section-title section-title--large">Top 10 des Tendances</h2><div class="top-tabs-bar"><a href="/?top=day" class="top-tab-btn ${topFilter === 'day' ? 'active' : ''}">Aujourd'hui</a><a href="/?top=week" class="top-tab-btn ${topFilter === 'week' ? 'active' : ''}">Cette semaine</a><a href="/?top=month" class="top-tab-btn ${topFilter === 'month' ? 'active' : ''}">Ce mois</a></div></div><div class="cards-rail">${top
      .map(
        (item, idx) =>
          `<a href="${esc(detailLink(item))}" class="top-rail-card"><span class="top-rank-number">${idx + 1}</span><div class="top-card-inner"><div class="card-poster-wrap"><img src="${esc(item.image_url)}" alt="${esc(item.title)}" loading="${idx < 4 ? 'eager' : 'lazy'}">${versionBadge(item.version)}<div class="card-play-overlay"><div class="card-play-btn"><i class="fas fa-play"></i></div></div></div></div></a>`,
      )
      .join('')}</div></section>`;
  }

  html += `<section class="content-section"><div class="section-header"><h2 class="section-title">Films</h2><a href="/films" class="see-all-link">Voir tout <i class="fas fa-chevron-right"></i></a></div><div class="cards-rail">${recentMovies.length ? recentMovies.map((i) => renderRailCard(i)).join('') : '<p style="color: var(--text-dim);">Aucun film disponible pour le moment.</p>'}</div></section>`;

  if (animationMovies.length) {
    html += `<section class="content-section"><div class="section-header"><h2 class="section-title">Films d'animation</h2><a href="/films?genre=animation" class="see-all-link">Voir tout <i class="fas fa-chevron-right"></i></a></div><div class="cards-rail">${animationMovies.map((i) => renderRailCard(i)).join('')}</div></section>`;
  }

  html += `<section class="content-section"><div class="section-header"><h2 class="section-title">Séries</h2><a href="/series" class="see-all-link">Voir tout <i class="fas fa-chevron-right"></i></a></div><div class="cards-rail">${recentSeries.length ? recentSeries.map((i) => renderRailCard(i)).join('') : '<p style="color: var(--text-dim);">Aucune série disponible pour le moment.</p>'}</div></section>`;

  if (popularAnimes.length) {
    html += `<section class="content-section"><div class="section-header"><h2 class="section-title">Animés</h2><a href="/animes" class="see-all-link">Voir tout <i class="fas fa-chevron-right"></i></a></div><div class="cards-rail">${popularAnimes.map((i) => renderRailCard(i, true)).join('')}</div></section>`;
  }

  if (popularDramas.length) {
    html += `<section class="content-section content-section--compact"><div class="section-header"><h2 class="section-title">K-Dramas</h2><a href="/dramas" class="see-all-link">Voir tout <i class="fas fa-chevron-right"></i></a></div><div class="cards-rail">${popularDramas.map((i) => renderRailCard(i, true)).join('')}</div></section>`;
  }

  return layout(
    {
      ...ctx,
      og: {
        type: 'website',
        title: 'NokaTV — Films, Séries, Animés & K-Dramas en streaming',
        description:
          'Regardez films, séries, animés et K-Dramas en streaming VF et VOSTFR sur NokaTV.',
        image: heroSlides[0]?.image_url || recentMovies[0]?.image_url || '',
      },
    },
    html,
  );
}

function renderCatalog(ctx) {
  const section = ctx.kind === 'anime' ? 'animes' : ctx.kind === 'drama' ? 'dramas' : ctx.kind;
  const currentVersion = ctx.query?.version || 'all';
  const currentGenre = ctx.query?.genre || '';
  const currentSort = ctx.query?.sort || 'latest';
  const currentPage = ctx.page;
  const prevUrl = ctx.previous;
  const nextUrl = ctx.next;
  const lastPage = ctx.pagination?.total_pages ?? '?';
  const basePath = ctx.base_path;
  const genres = ctx.genres ?? [];
  const items = ctx.items ?? [];

  const versionLink = (v) => {
    const parts = [];
    if (currentGenre) parts.push(`genre=${encodeURIComponent(currentGenre)}`);
    if (currentSort && currentSort !== 'latest') parts.push(`sort=${encodeURIComponent(currentSort)}`);
    parts.push(`version=${v}`);
    return `${basePath}?${parts.join('&')}`;
  };

  const genreLink = (slug) => {
    const parts = [];
    if (slug) parts.push(`genre=${encodeURIComponent(slug)}`);
    if (currentVersion && currentVersion !== 'all') parts.push(`version=${encodeURIComponent(currentVersion)}`);
    if (currentSort && currentSort !== 'latest') parts.push(`sort=${encodeURIComponent(currentSort)}`);
    return `${basePath}${parts.length ? `?${parts.join('&')}` : ''}`;
  };

  const sortLink = (s) => {
    const parts = [];
    if (s === 'az') parts.push('sort=az');
    if (currentGenre) parts.push(`genre=${encodeURIComponent(currentGenre)}`);
    if (currentVersion && currentVersion !== 'all') parts.push(`version=${encodeURIComponent(currentVersion)}`);
    return `${basePath}${parts.length ? `?${parts.join('&')}` : ''}`;
  };

  const headExtra = `${prevUrl ? `<link rel="prev" href="${esc(prevUrl)}">` : ''}${nextUrl ? `<link rel="next" href="${esc(nextUrl)}">` : ''}`;

  const genreSelect = genres.length
    ? `<span class="toolbar-label">Genre :</span><select class="genre-dropdown-select" onchange="if (this.value) window.location.href=this.value;"><option value="${esc(genreLink(''))}"${!currentGenre ? ' selected' : ''}>Tous les genres (${genres.length})</option>${genres.map((g) => `<option value="${esc(genreLink(g.slug))}"${currentGenre === g.slug ? ' selected' : ''}>${esc(g.label)}</option>`).join('')}</select>`
    : '';

  const sortBar =
    section === 'dramas' || section === 'animes'
      ? `<div class="sort-segment-control"><a href="${esc(sortLink('latest'))}" class="sort-segment-btn ${!currentSort || currentSort === 'latest' ? 'active' : ''}" title="Nouveaux épisodes">Nouveautés</a><a href="${esc(sortLink('az'))}" class="sort-segment-btn ${currentSort === 'az' ? 'active' : ''}" title="Ordre alphabétique">A-Z</a></div>`
      : '';

  const cards = items.length
    ? items.map((i) => renderRailCard(i, true)).join('')
    : '<div class="empty-state" style="grid-column: 1 / -1;"><i class="fas fa-film"></i><p class="empty-state-title">Aucun titre trouvé avec ces critères de filtre.</p></div>';

  const pagination =
    prevUrl || nextUrl
      ? `<nav class="pagination-container" aria-label="Pagination">${prevUrl ? `<a href="${esc(prevUrl)}" class="pagination-btn"><i class="fas fa-arrow-left"></i> Précédent</a>` : ''}<span class="pagination-counter">${esc(currentPage)} / ${esc(lastPage)}</span>${nextUrl ? `<a href="${esc(nextUrl)}" class="pagination-btn">Suivant <i class="fas fa-arrow-right"></i></a>` : ''}</nav>`
      : '';

  const html = `<section class="content-section"><div class="section-header"><h1 class="section-title section-title--page">${esc(ctx.title)}</h1></div>${section === 'series' ? '<a href="/dramas" class="list-alias-link"><i class="fas fa-earth-asia"></i>Explorer les K-Dramas<i class="fas fa-chevron-right list-alias-link-chevron"></i></a>' : ''}<div class="catalog-toolbar"><div class="toolbar-group"><span class="toolbar-label">Langue :</span><div class="version-segment-control"><a href="${esc(versionLink('all'))}" class="version-segment-btn ${!currentVersion || currentVersion === 'all' ? 'active' : ''}">Toutes</a><a href="${esc(versionLink('vostfr'))}" class="version-segment-btn ${currentVersion === 'vostfr' ? 'active' : ''}">VOSTFR</a><a href="${esc(versionLink('vf'))}" class="version-segment-btn ${currentVersion === 'vf' ? 'active' : ''}">VF</a></div></div><div class="toolbar-group">${genreSelect}${sortBar}</div></div><div class="cards-grid">${cards}</div>${pagination}</section>`;

  const catalogDesc = currentGenre
    ? `Explorez ${ctx.title} (${currentGenre}) en streaming VF et VOSTFR sur NokaTV.`
    : `Explorez tout le catalogue ${ctx.title} en streaming VF et VOSTFR sur NokaTV.`;
  return layout(
    {
      ...ctx,
      og: {
        type: 'website',
        title: `${ctx.title} en streaming — NokaTV`,
        description: catalogDesc,
        image: items[0]?.image_url || '',
      },
    },
    html,
    headExtra,
  );
}

function renderDetail(ctx, variant) {
  const item = ctx.item ?? {};
  const episodes = item.episodes ?? [];
  const genres = item.genres ?? [];
  const synopsis = String(item.synopsis ?? '');
  const genreBase = variant === 'anime' ? '/animes' : variant === 'drama' ? '/dramas' : '/films';
  const playLabel =
    variant === 'anime' || variant === 'drama'
      ? "Lancer l'Épisode 1"
      : item.type !== 'movie'
        ? 'Épisode 1'
        : 'Regarder';

  const versionChip =
    item.version === 'VF'
      ? '<span class="card-badge card-badge--vf card-badge--static">VF</span>'
      : item.version
        ? `<span class="card-badge card-badge--vostfr card-badge--static">${esc(item.version)}</span>`
        : '';

  const genresHtml = genres.length
    ? `<div class="detail-genres-row">${genres
        .slice(0, 5)
        .map((g) => `<a href="${genreBase}?genre=${esc(encodeURIComponent(genreSlug(g)))}" class="detail-genre-badge">${esc(g)}</a>`)
        .join('')}${genres.length > 5 ? `<span class="detail-genre-badge detail-genre-more">+${genres.length - 5}</span>` : ''}</div>`
    : '';

  let html = `<div class="detail-cinematic-header">${item.image_url ? `<div class="detail-backdrop-full" style="background-image: url('${esc(item.image_url)}');"></div>` : ''}<div class="detail-layout-content"><div class="detail-poster-column"><img class="detail-poster-img" src="${esc(item.image_url)}" alt="${esc(item.title)}" loading="eager"><div style="display: flex; flex-direction: column; gap: 8px; width: 100%;">${item.first_episode_id ? `<a href="${esc(playbackLink(item, item.first_episode_id))}" class="btn-cta btn-cta--primary btn-cta--big" style="width: 100%;"><i class="fas fa-play"></i> ${playLabel}</a>` : ''}<div id="save-button" data-slug="${esc(item.slug)}" data-type="${esc(item.type)}" data-source="${esc(item.source)}" data-title="${esc(item.title)}" data-image="${esc(item.image_url)}"></div></div></div><div class="detail-meta-column"><div class="detail-chips-row">${versionChip}${variant === 'drama' && item.country ? `<span class="detail-meta-chip">${esc(item.country)}</span>` : ''}${item.year ? `<span class="detail-meta-chip">${esc(item.year)}</span>` : ''}${variant === 'movie_series' && item.content_type ? `<span class="detail-meta-chip">${esc(item.content_type)}</span>` : ''}${item.status ? `<span class="detail-meta-chip">${esc(item.status)}</span>` : ''}</div><h1 class="detail-main-title">${esc(item.title)}</h1>${genresHtml}${synopsis ? `<div class="synopsis-wrapper"><p class="detail-synopsis-text synopsis-collapsed" id="synopsis-text">${esc(synopsis)}</p><button class="synopsis-read-more" id="synopsis-toggle" aria-expanded="false">Lire plus</button></div>` : ''}</div></div></div>`;

  if (variant === 'movie_series') {
    if (item.type !== 'movie' && episodes.length) {
      const seasons = groupBySeason(episodes);
      const tabs =
        seasons.length > 1
          ? `<div class="season-tabs-bar" id="season-tabs" role="tablist" aria-label="Saisons">${seasons
              .map(
                ([num, eps], i) =>
                  `<button type="button" class="season-tab-btn ${i === 0 ? 'active' : ''}" data-target-season="${esc(num)}" role="tab" aria-selected="${i === 0 ? 'true' : 'false'}"><i class="fas fa-folder-open"></i> Saison ${esc(num)} <span class="season-ep-count">(${eps.length})</span></button>`,
              )
              .join('')}</div>`
          : '';
      const panes = seasons
        .map(
          ([num, eps], i) =>
            `<div class="season-pane ${i !== 0 && seasons.length > 1 ? 'is-hidden' : ''}" data-season-pane="${esc(num)}"><div class="episodes-grid-netflix">${eps
              .map((ep, idx) => {
                const epNum = ep.number || idx + 1;
                return `<a href="${esc(playbackLink(item, ep.id))}" class="episode-card-grid" data-episode-id="${esc(ep.id)}"><div class="episode-grid-thumb">${item.image_url ? `<img src="${esc(item.image_url)}" alt="${esc(ep.title)}" loading="lazy" class="episode-grid-thumb-img">` : ''}<div class="episode-grid-thumb-overlay"></div><span class="episode-grid-num-badge">${esc(padEp(epNum))}</span>${item.version ? `<span class="episode-grid-version-badge">${esc(item.version)}</span>` : ''}<div class="episode-grid-play-btn"><i class="fas fa-play"></i></div></div><div class="episode-grid-content"><span class="episode-grid-title" title="${esc(ep.title)}">${esc(ep.title)}</span><span class="episode-watched-badge hidden" title="Déjà vu"><i class="fas fa-check"></i></span></div></a>`;
              })
              .join('')}</div></div>`,
        )
        .join('');
      html += `<section class="episodes-section-block"><div class="episodes-header-bar"><h2 class="section-title">Épisodes Disponibles (${episodes.length})</h2>${tabs}</div>${panes}</section>`;
    }
    html += `<section class="content-section" style="margin-top:28px;background:var(--bg-surface);border:1px solid var(--border-subtle);border-radius:8px;padding:18px"><h2 class="section-title">À propos de ${esc(item.title)}</h2><div style="color:var(--text-body);font-size:.9rem;line-height:1.65"><p>Regardez <strong>${esc(item.title)}</strong> ${item.year ? `(${esc(item.year)})` : ''} en streaming complet ${item.version ? `en ${esc(item.version)}` : 'en VF et VOSTFR'} HD sur NokaTV.${genres.length ? ` Genre${genres.length > 1 ? 's' : ''}: ${esc(genres.join(', '))}.` : ''}${item.type !== 'movie' && episodes.length ? ` Série avec ${episodes.length} épisodes disponibles.` : ''}</p>${synopsis ? `<p style="margin-top:8px">${esc(synopsis.slice(0, 400))}${synopsis.length > 400 ? '...' : ''}</p>` : ''}<p style="margin-top:10px">Où regarder ${esc(item.title)} ? Sur NokaTV, plateforme d'agrégation qui référence les sources sans héberger les vidéos. Si un lien est mort, signalez-le via <a href="/contact" style="color:var(--brand-hover);text-decoration:underline">contact</a>.</p></div><div style="margin-top:18px"><h3 class="section-title" style="font-size:.95rem">Questions fréquentes</h3><details style="margin-top:8px"><summary style="cursor:pointer;font-weight:600">Où regarder ${esc(item.title)} en streaming gratuit ?</summary><p style="margin-top:6px;color:var(--text-muted)">Sur NokaTV, en cliquant sur le bouton Regarder ci-dessus. Choisissez la source (Voembed, Vidmoly, etc.) qui fonctionne.</p></details><details style="margin-top:8px"><summary style="cursor:pointer;font-weight:600">${esc(item.title)} est-il en VF ou VOSTFR ?</summary><p style="margin-top:6px;color:var(--text-muted)">${item.version ? `Version disponible: ${esc(item.version)}.` : 'VF et VOSTFR disponibles selon les sources.'} Utilisez le filtre version en haut du catalogue.</p></details></div></section>`;
  } else {
    if (episodes.length) {
      html += `<section class="episodes-section-block"><div class="episodes-header-bar"><h2 class="section-title">Épisodes Disponibles (${episodes.length})</h2></div><div class="episodes-grid-netflix">${episodes
        .map((ep, idx) => {
          const epNum = ep.number || idx + 1;
          const badge = ep.version || item.version;
          return `<a href="${esc(playbackLink(item, ep.id))}" class="episode-card-grid" data-episode-id="${esc(ep.id)}"><div class="episode-grid-thumb">${item.image_url ? `<img src="${esc(item.image_url)}" alt="${esc(ep.title)}" loading="lazy" class="episode-grid-thumb-img">` : ''}<div class="episode-grid-thumb-overlay"></div><span class="episode-grid-num-badge">${esc(padEp(epNum))}</span>${badge ? `<span class="episode-grid-version-badge">${esc(badge)}</span>` : ''}<div class="episode-grid-play-btn"><i class="fas fa-play"></i></div></div><div class="episode-grid-content"><span class="episode-grid-title" title="${esc(ep.title)}">${esc(ep.title)}</span><span class="episode-watched-badge hidden" title="Déjà vu"><i class="fas fa-check"></i></span></div></a>`;
        })
        .join('')}</div></section>`;
    }
    const langLabel = variant === 'anime' ? 'VF/VOSTFR' : 'VOSTFR/VF';
    html += `<section class="content-section" style="margin-top:28px;background:var(--bg-surface);border:1px solid var(--border-subtle);border-radius:8px;padding:18px"><h2 class="section-title">À propos de ${esc(item.title)}</h2><div style="color:var(--text-body);font-size:.9rem;line-height:1.65"><p>Regardez <strong>${esc(item.title)}</strong> ${item.year ? `(${esc(item.year)})` : ''} en streaming ${langLabel} HD sur NokaTV.${genres.length ? ` Genres: ${esc(genres.join(', '))}.` : ''} ${episodes.length} épisodes.</p>${synopsis ? `<p style="margin-top:8px">${esc(synopsis.slice(0, 400))}</p>` : ''}</div></section>`;
  }

  const detailOgType = item.type === 'movie' ? 'video.movie' : 'video.tv_show';
  const detailMetaDesc =
    synopsis ||
    `Regardez ${item.title}${item.year ? ` (${item.year})` : ''} en streaming${item.version ? ` ${item.version}` : ' VF et VOSTFR'} sur NokaTV.`;
  return layout(
    {
      ...ctx,
      og: {
        type: detailOgType,
        title: `${item.title}${item.year ? ` (${item.year})` : ''} — NokaTV`,
        description: detailMetaDesc,
        image: item.image_url || '',
      },
    },
    html,
  );
}

function renderPlayer(ctx) {
  const item = ctx.item ?? {};
  const play = ctx.play ?? {};
  const episode = ctx.episode;
  const servers = play.servers ?? [];
  const episodes = item.episodes ?? [];
  const genres = item.genres ?? [];
  const synopsis = String(item.synopsis ?? '').trim();
  const hasPlaylist = item.type !== 'movie' && episodes.length > 0;
  const dataItem = JSON.stringify({
    slug: item.slug,
    title: item.title,
    image: item.image_url,
    episode_title: episode?.title ?? '',
    url: `${ctx.path}${item.type === 'drama' ? `?source=${item.source}` : ''}`,
  });
  const saveItem = JSON.stringify({
    slug: item.slug,
    title: item.title,
    image: item.image_url,
    type: item.type || 'movie',
    source: item.source || 'coflix',
  });
  const dataConfig = JSON.stringify(servers);

  const metaParts = [
    episode ? `<span class="yt-meta-ep">${esc(episode.title)}</span>` : '',
    item.version ? `<span>${esc(item.version)}</span>` : '',
    item.year ? `<span>${esc(item.year)}</span>` : '',
    item.status ? `<span>${esc(item.status)}</span>` : '',
  ].filter(Boolean);

  const navBtns = [
    play.previous_episode_id
      ? `<a href="${esc(playbackLink(item, play.previous_episode_id))}" class="yt-nav-btn" data-prev aria-label="Épisode précédent" title="Épisode précédent"><i class="fas fa-backward-step"></i></a>`
      : '',
    play.next_episode_id
      ? `<a href="${esc(playbackLink(item, play.next_episode_id))}" class="yt-nav-btn yt-nav-btn--primary" data-next><span>Suivant</span><i class="fas fa-forward-step"></i></a>`
      : '',
  ]
    .filter(Boolean)
    .join('');

  const actions = [
    `<button type="button" class="yt-action hero-watchlist-btn" data-item="${esc(saveItem)}"><i class="fas fa-plus"></i> <span>Ma Liste</span></button>`,
    `<button id="player-share-btn" class="yt-action" type="button"><i class="fas fa-share-nodes"></i> <span>Partager</span></button>`,
    hasPlaylist
      ? `<button id="player-theater-btn" class="yt-action yt-desktop-only" type="button" aria-pressed="false" title="Mode cinéma"><i class="fas fa-film"></i> <span>Cinéma</span></button>`
      : '',
    `<button id="player-fullscreen-btn" class="yt-action" type="button"><i class="fas fa-expand"></i> <span>Plein écran</span></button>`,
    `<a href="${esc(detailLink(item))}" class="yt-action" title="Retour à la fiche"><i class="fas fa-circle-info"></i> <span>Fiche</span></a>`,
  ]
    .filter(Boolean)
    .join('');

  const genreBase = item.type === 'anime' ? '/animes' : item.type === 'drama' ? '/dramas' : '/films';
  const descGenres = genres.length
    ? `<div class="yt-desc-genres">${genres
        .slice(0, 6)
        .map((g) => `<a href="${genreBase}?genre=${esc(encodeURIComponent(genreSlug(g)))}" class="yt-genre-tag">${esc(g)}</a>`)
        .join('')}</div>`
    : '';
  const descBox =
    synopsis || genres.length
      ? `<div class="yt-desc-box" id="yt-desc">${synopsis ? `<p class="yt-desc-text is-clamped" id="yt-desc-text">${esc(synopsis)}</p>${synopsis.length > 140 ? '<button type="button" class="yt-desc-toggle" id="yt-desc-toggle" aria-expanded="false">Lire la suite</button>' : ''}` : ''}${descGenres}</div>`
      : '';

  let playlist = '';
  if (hasPlaylist) {
    const seasons = groupBySeason(episodes);
    const activeSeason =
      seasons.find(([, eps]) => eps.some((ep) => ep.id == play.episode_id))?.[0] ?? seasons[0]?.[0];
    const seasonTabs =
      seasons.length > 1
        ? `<div class="yt-season-tabs" role="tablist" aria-label="Saisons">${seasons
            .map(([num, eps]) => {
              const isSel = num === activeSeason;
              return `<button type="button" class="yt-season-tab${isSel ? ' active' : ''}" data-target-season="${esc(num)}" role="tab" aria-selected="${isSel ? 'true' : 'false'}">S${esc(num)} <small>${eps.length}</small></button>`;
            })
            .join('')}</div>`
        : '';
    const panes = seasons
      .map(([num, eps]) => {
        const hidden = seasons.length > 1 && num !== activeSeason;
        const tiles = eps
          .map((ep, idx) => {
            const active = ep.id == play.episode_id;
            const numLabel = padEp(ep.number || idx + 1);
            return `<a class="yt-ep-tile${active ? ' active' : ''}" href="${esc(playbackLink(item, ep.id))}" title="${esc(ep.title)}"${active ? ' aria-current="true"' : ''}>${esc(numLabel)}</a>`;
          })
          .join('');
        return `<div class="yt-ep-grid${hidden ? ' is-hidden' : ''}" data-season-pane="${esc(num)}">${tiles}</div>`;
      })
      .join('');
    playlist = `<aside class="yt-secondary" aria-label="Épisodes"><div class="yt-playlist-card"><div class="yt-playlist-head"><h2 class="yt-playlist-title">Épisodes</h2><span class="yt-playlist-count">${episodes.length}</span></div>${seasonTabs}<div class="yt-ep-scroll" id="playlist-rail">${panes}</div></div></aside>`;
  }

  const html = `<div class="yt-watch${hasPlaylist ? ' has-playlist' : ''}" id="yt-watch"><div class="yt-primary"><div class="yt-player-stage" id="yt-player-stage"><div id="video-player" data-item="${esc(dataItem)}" data-config="${esc(dataConfig)}"><div class="theater-frame-box"><div class="player-frame-status">Chargement de l’interface…</div></div></div></div><noscript>${servers.map((s) => `<p><a href="${esc(s.url)}" target="_blank" rel="noopener noreferrer">${esc(s.name)}</a></p>`).join('')}</noscript><div class="yt-meta"><div class="yt-head-row"><div class="yt-title-block"><h1 class="yt-title">${esc(item.title)}</h1>${metaParts.length ? `<p class="yt-meta-line">${metaParts.join('<span class="yt-dot">·</span>')}</p>` : ''}</div>${navBtns ? `<div class="yt-nav-pair">${navBtns}</div>` : ''}</div><div class="yt-actions" role="toolbar" aria-label="Actions">${actions}</div>${descBox}<details class="player-shortcuts-details yt-shortcuts"><summary>Raccourcis clavier</summary><div class="player-shortcuts-bar"><span><span class="shortcut-key">F</span> Plein écran</span><span><span class="shortcut-key">P</span> Épisode précédent</span><span><span class="shortcut-key">N</span> Épisode suivant</span></div></details></div></div>${playlist}</div>`;

  const playerOgDesc = episode
    ? `Regardez ${item.title} — ${episode.title} en streaming${item.version ? ` ${item.version}` : ''} sur NokaTV.`
    : synopsis || `Regardez ${item.title} en streaming sur NokaTV.`;
  return layout(
    {
      ...ctx,
      og: {
        type: episode ? 'video.episode' : 'video.movie',
        title: `${item.title}${episode ? ` — ${episode.title}` : ''} — NokaTV`,
        description: playerOgDesc,
        image: item.image_url || '',
      },
    },
    html,
    '',
    'is-player-page',
  );
}

function renderSearchForm(q, type) {
  const opts = [
    ['all', 'Tout le catalogue'],
    ['movie', 'Films'],
    ['series', 'Séries'],
    ['anime', 'Animés'],
    ['drama', 'K-Dramas'],
  ];
  return `<form class="catalog-toolbar" action="/recherche" method="get"><label class="sr-only" for="page-query">Titre à rechercher</label><input class="page-search-input" id="page-query" name="q" value="${esc(q ?? '')}" placeholder="Quel titre recherches-tu ?" minlength="2" maxlength="120" required><label class="sr-only" for="type">Catégorie</label><select class="genre-dropdown-select" name="type" id="type">${opts.map(([v, l]) => `<option value="${v}" ${(type || 'all') === v ? 'selected' : ''}>${l}</option>`).join('')}</select><button class="btn-cta btn-cta--primary" type="submit">Rechercher</button></form>`;
}

function renderSearch(ctx) {
  return layout(
    ctx,
    `<section class="content-section"><h1 class="section-title section-title--page">Explorer &amp; rechercher</h1><p class="catalog-description">Un film, une série, un animé ou un K-Drama ? Explore l’ensemble du catalogue.</p>${renderSearchForm(ctx.q, ctx.type)}</section>`,
  );
}

function renderSearchResults(ctx) {
  const items = ctx.items ?? [];
  const warnings = ctx.warnings ?? [];
  const warningHtml = warnings.length
    ? '<div class="source-warning" role="status">Certaines sources sont temporairement indisponibles ou en cours d’actualisation. Les résultats disponibles restent affichés.</div>'
    : '';
  const cardsHtml = items.length
    ? items
        .map(
          (item) =>
            `<a class="stream-card" href="${esc(detailLink(item))}"><div class="card-poster-wrap"><img src="${esc(item.image_url)}" alt="${esc(item.title)}" loading="lazy" width="300" height="450">${item.version ? `<span class="card-badge ${item.version === 'VF' ? 'card-badge--vf' : 'card-badge--vostfr'}">${esc(item.version)}</span>` : ''}<div class="card-play-overlay"><div class="card-play-btn"><i class="fas fa-play" aria-hidden="true"></i></div></div></div><div class="card-details"><p class="card-title">${esc(item.title)}</p>${item.latest_episode ? `<p class="card-meta-line"><span>Ép. ${esc(item.latest_episode)}</span></p>` : ''}</div></a>`,
        )
        .join('')
    : `<div class="empty-state"><p class="empty-state-title">Aucun titre trouvé sur cette page.</p><p>Essaie d’autres filtres${ctx.next ? ' ou la page suivante' : ''}.</p></div>`;
  const pagination =
    ctx.previous || ctx.next
      ? `<nav class="pagination-container">${ctx.previous ? `<a class="pagination-btn" href="${esc(ctx.previous)}">← Précédent</a>` : ''}<span>${esc(ctx.page)}</span>${ctx.next ? `<a class="pagination-btn" href="${esc(ctx.next)}">Suivant →</a>` : ''}</nav>`
      : '';
  return layout(
    ctx,
    `<section class="content-section"><div class="section-header"><h1 class="section-title section-title--page">${esc(ctx.title)}</h1></div>${renderSearchForm(ctx.q, ctx.type)}${warningHtml}<div class="cards-grid">${cardsHtml}</div>${pagination}</section>`,
  );
}

function renderStaticPage(ctx, name) {
  const email = esc(ctx.contact_email || 'contact@nokatv.xyz');
  if (name === 'saved.twig') {
    return layout(
      ctx,
      '<section class="content-section" id="saved-list"><noscript>Active JavaScript pour accéder à tes favoris.</noscript></section>',
    );
  }
  if (name === 'contact.twig') {
    return layout(
      ctx,
      `<section class="legal-page"><h1>Contact</h1><p class="legal-meta">Une question, un lien cassé, une demande de retrait ? Écrivez-nous.</p><h2>Adresse de contact</h2><p><a class="contact-mail" href="mailto:${email}">${email}</a></p><h2>Motifs de contact</h2><ul class="contact-list"><li><strong>Lien mort ou lecteur défaillant</strong> — indiquez l'URL de la fiche et l'épisode concerné.</li><li><strong>Demande de retrait (ayants droit)</strong> — indiquez l'URL concernée et la qualité au droit invoquée ; la référence est retirée dans les meilleurs délais.</li><li><strong>Suggestion d'amélioration</strong> — nouvelles sections, fonctionnalités, ergonomie.</li></ul><h2>Bon à savoir</h2><p>NokaTV est une plateforme d'agrégation : nous n'hébergeons aucune vidéo et ne pouvons agir que sur les <em>références</em> du catalogue (retrait d'une fiche, correction d'un titre ou d'un résumé). Pour un problème propre à un lecteur intégré, le recours le plus rapide reste de sélectionner un autre serveur disponible sur la fiche.</p></section>`,
    );
  }
  if (name === 'dmca.twig') {
    return layout(
      ctx,
      `<section class="content-section" style="max-width:800px;margin:0 auto;padding:24px"><h1 class="section-title section-title--page">DMCA — Droits d'auteur &amp; Retrait</h1><div style="background:var(--bg-surface);border:1px solid var(--border-subtle);border-radius:8px;padding:24px;margin-top:16px;line-height:1.7;color:var(--text-body)"><p><strong>NokaTV</strong> est un agrégateur qui référence des liens hypertextes vers des contenus hébergés sur des plateformes tierces et publiques. Aucun fichier multimédia n'est hébergé ou stocké sur nos serveurs.</p><h2 style="margin-top:24px;font-size:1.15rem;color:var(--text-heading)">Procédure de signalement (DMCA)</h2><p style="margin-top:8px">Nous respectons scrupuleusement les droits de propriété intellectuelle. Si vous êtes titulaire de droits d'auteur ou mandataire légal et que vous constatez qu'un lien renvoie vers un contenu non autorisé, vous pouvez nous transmettre une notification de retrait à l'adresse suivante :</p><p style="margin-top:12px"><strong>Email de contact :</strong> <a href="mailto:${email}" style="color:var(--brand-hover);text-decoration:underline">${email}</a></p><h3 style="margin-top:20px;font-size:1rem;color:var(--text-heading)">Éléments à inclure dans votre demande :</h3><ul style="margin-top:8px;padding-left:20px;list-style:disc"><li>L'identification claire de l'œuvre protégée par le droit d'auteur.</li><li>L'URL exacte de la page sur NokaTV contenant le lien contesté (ex : <code>https://nokatv.xyz/film/...</code>).</li><li>Une preuve attestant que vous êtes le titulaire des droits ou habilité à agir en son nom.</li><li>Vos coordonnées de contact (nom, adresse postale, numéro de téléphone et adresse email).</li><li>Une déclaration sur l'honneur indiquant que l'utilisation du contenu contesté n'est pas autorisée par le titulaire des droits, son mandataire ou la loi.</li></ul><h2 style="margin-top:24px;font-size:1.15rem;color:var(--text-heading)">Délai de traitement</h2><p style="margin-top:8px">Dès réception d'une notification valide et complète, nous procédons à la suppression des liens incriminés dans un délai de <strong>24 à 48 heures</strong>.</p></div></section>`,
    );
  }
  if (name === 'mentions-legales.twig') {
    return layout(
      ctx,
      `<section class="legal-page"><h1>Mentions légales</h1><p class="legal-meta">Plateforme NokaTV — document d'information sur le fonctionnement du site.</p><h2>1. Éditeur du site</h2><p>Le site NokaTV (ci-après « la plateforme ») est un service d'agrégation et d'indexation de catalogues de streaming tiers. Contact de l'éditeur : <a href="mailto:${email}">${email}</a>.</p><h2>2. Nature du service</h2><p>NokaTV n'héberge <strong>aucun fichier vidéo, audio ou photographique</strong>. La plateforme agrège à la volée des informations descriptives (titres, résumés, affiches relayées, listes d'épisodes) provenant de catalogues publics de tiers, et intègre des lecteurs vidéo fournis et hébergés par ces tiers. Aucune copie d'œuvre n'est stockée sur nos serveurs ; seules des informations techniques temporaires sont mises en cache pour assurer la rapidité d'affichage.</p><h2>3. Propriété intellectuelle</h2><p>Les œuvres référencées (films, séries, K-Dramas, animés) appartiennent exclusivement à leurs ayants droit respectifs. Les éléments d'identité du site (nom, logo, interface) sont la propriété de la plateforme.</p><p><strong>Procédure de retrait :</strong> tout ayant droit ou mandataire souhaitant le retrait d'une référence peut écrire à <a href="mailto:${email}">${email}</a> en indiquant l'URL concernée et la qualité au droit invoquée. La référence est retirée dans les meilleurs délais.</p><h2>4. Données personnelles</h2><p>La plateforme ne crée aucun compte, ne demande aucune inscription et ne collecte aucune donnée personnelle. L'historique de visionnage et la liste de favoris (« Ma Liste ») sont stockés <strong>exclusivement dans le stockage local de votre navigateur</strong> (localStorage) : ils ne quittent jamais votre appareil et vous pouvez les effacer à tout moment via les réglages du navigateur.</p><h2>5. Cookies</h2><p>La plateforme ne dépose aucun cookie publicitaire ni traceur tiers. Seul le stockage local technique décrit ci-dessus est utilisé, pour mémoriser vos préférences d'interface.</p><h2>6. Limitation de responsabilité</h2><p>Les contenus et lecteurs intégrés proviennent de tiers sur lesquels la plateforme n'exerce aucun contrôle éditorial ni technique. La disponibilité, la qualité et la légalité de ces contenus relèvent de la responsabilité de leurs hébergeurs.</p></section>`,
    );
  }
  return layout(
    ctx,
    `<section class="empty-state error-panel"><h1>${esc(ctx.title)}</h1><p>${esc(ctx.message)}</p><a class="btn-cta btn-cta--primary" href="/animes">Revenir au catalogue</a></section>`,
  );
}

export function renderTemplate(name, ctx) {
  switch (name) {
    case 'home.twig':
      return renderHome(ctx);
    case 'catalog.twig':
      return renderCatalog(ctx);
    case 'detail.twig':
      return renderDetail(ctx, 'movie_series');
    case 'anime_detail.twig':
      return renderDetail(ctx, 'anime');
    case 'drama_detail.twig':
      return renderDetail(ctx, 'drama');
    case 'player.twig':
      return renderPlayer(ctx);
    case 'search.twig':
      return renderSearch(ctx);
    case 'search_results.twig':
      return renderSearchResults(ctx);
    default:
      return renderStaticPage(ctx, name);
  }
}

