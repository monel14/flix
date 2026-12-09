/* Lecteur HLS/MP4 du site — remplace l'iframe pour les flux directs.
 *
 * Pourquoi : un `.m3u8` dans une <iframe> ne joue pas (le navigateur le
 * télécharge) et déclenche les pubs de l'embed. Un flux direct lu ici ne
 * traverse aucune page tierce : ni pop-up, ni overlay, ni redirection.
 *
 * Contrat avec les templates :
 *   - chaque bouton source porte data-link et data-type ("hls"|"mp4"|"embed")
 *     et, pour les flux directs, data-src (URL proxifiée) ;
 *   - <video id="player-video"> et <iframe id="player-frame"> coexistent ;
 *   - window.NokaPlayer.play({src, type}) bascule de l'un à l'autre.
 */
(function () {
  'use strict';

  var HLS_SCRIPT = '/static/hls.min.js';
  var hlsLoading = null;

  var video = null;
  var frame = null;
  var hls = null;
  var overlay = null;
  var lastSrc = '';
  var lastType = '';

  function log() {
    if (window.NOKATV_DEBUG && window.console) {
      console.log.apply(console, ['[player]'].concat([].slice.call(arguments)));
    }
  }

  /* Charge hls.js à la demande (413 Ko : inutile de le charger si le
   * visiteur ne regarde qu'un embed). */
  function loadHls() {
    if (window.Hls) return Promise.resolve(window.Hls);
    if (hlsLoading) return hlsLoading;
    hlsLoading = new Promise(function (resolve, reject) {
      var s = document.createElement('script');
      s.src = HLS_SCRIPT;
      s.async = true;
      s.onload = function () {
        window.Hls ? resolve(window.Hls) : reject(new Error('hls.js indisponible'));
      };
      s.onerror = function () { reject(new Error('hls.js introuvable')); };
      document.head.appendChild(s);
    });
    return hlsLoading;
  }

  function el(id) { return document.getElementById(id); }

  function ensureOverlay() {
    if (overlay) return overlay;
    var box = el('theater-box');
    if (!box) return null;
    overlay = document.createElement('div');
    overlay.className = 'player-msg';
    overlay.setAttribute('role', 'status');
    overlay.hidden = true;
    box.appendChild(overlay);
    return overlay;
  }

  function say(text) {
    var o = ensureOverlay();
    if (!o) return;
    o.textContent = text;
    o.hidden = !text;
  }

  function destroy() {
    if (hls) { try { hls.destroy(); } catch (e) {} hls = null; }
    if (video) {
      try {
        video.pause();
        video.removeAttribute('src');
        video.load();
      } catch (e) {}
    }
    lastSrc = '';
    lastType = '';
  }

  // Affichage piloté par style.display uniquement : un attribut `hidden`
  // laissé en place empêcherait tout réaffichage après une bascule.
  function showVideo() {
    if (frame) frame.style.display = 'none';
    if (video) { video.removeAttribute('hidden'); video.style.display = ''; }
  }

  function showFrame() {
    if (video) video.style.display = 'none';
    if (frame) { frame.removeAttribute('hidden'); frame.style.display = ''; }
  }

  function playMp4(src) {
    showVideo();
    say('');
    video.src = src;
    video.play().catch(function () { log('autoplay mp4 bloqué'); });
  }

  function playHls(src) {
    showVideo();
    say('Chargement du flux…');
    loadHls().then(function (Hls) {
      if (video.canPlayType('application/vnd.apple.mpegurl') && !Hls.isSupported()) {
        // Safari / iOS : lecture native, pas besoin de hls.js
        video.src = src;
        video.play().catch(function () {});
        say('');
        return;
      }
      if (!Hls.isSupported()) {
        say('Ce navigateur ne peut pas lire ce flux. Choisis une autre source.');
        return;
      }
      if (hls) { try { hls.destroy(); } catch (e) {} }
      hls = new Hls({ enableWorker: true });
      hls.on(Hls.Events.MANIFEST_PARSED, function (_, data) {
        say('');
        log('manifeste parsé,', data.levels.length, 'qualité(s)');
        video.play().catch(function () { log('autoplay hls bloqué'); });
      });
      hls.on(Hls.Events.ERROR, function (_, data) {
        if (!data.fatal) return;
        log('erreur HLS fatale :', data.type, data.details);
        if (data.type === Hls.ErrorTypes.NETWORK_ERROR) {
          say('Flux indisponible. Essaie une autre source.');
        } else if (data.type === Hls.ErrorTypes.MEDIA_ERROR) {
          try { hls.recoverMediaError(); } catch (e) { say('Erreur média. Essaie une autre source.'); }
        } else {
          say('Lecture impossible. Essaie une autre source.');
          destroy();
        }
      });
      hls.loadSource(src);
      hls.attachMedia(video);
    }).catch(function () {
      say('Lecteur HLS indisponible. Choisis une autre source.');
    });
  }

  function play(options) {
    var src = (options && options.src) || '';
    var type = ((options && options.type) || 'embed').toLowerCase();
    if (!src) return;

    // Rejouer la même source ne doit pas relancer le chargement.
    if (src === lastSrc && type === lastType) return;
    lastSrc = src;
    lastType = type;

    if (type === 'hls' || type === 'mp4') {
      destroy();
      lastSrc = src;
      lastType = type;
      if (type === 'mp4') playMp4(src); else playHls(src);
      return;
    }

    // Embed : comportement historique (iframe de l'hébergeur).
    destroy();
    lastSrc = src;
    lastType = type;
    say('');
    showFrame();
    var sep = src.indexOf('?') >= 0 ? '&' : '?';
    frame.src = src + sep + 'autoplay=1';
  }

  function init() {
    video = el('player-video');
    frame = el('player-frame');
    if (!video && !frame) return;

    if (video) {
      video.addEventListener('error', function () {
        if (getComputedStyle(video).display === 'none') return;
        say('Impossible de lire ce flux. Essaie une autre source.');
      });
    }

    // Reprise des boutons sources : le template pose les data-*.
    document.querySelectorAll('.server-pill-btn').forEach(function (btn) {
      if (btn._nokaHooked) return;
      btn._nokaHooked = true;
      btn.addEventListener('click', function () {
        play({
          src: btn.getAttribute('data-src') || btn.getAttribute('data-link'),
          type: btn.getAttribute('data-type') || 'embed'
        });
      });
    });

    // Source par défaut choisie par le serveur (premier bouton).
    var first = document.querySelector('.server-pill-btn');
    if (first && first.classList.contains('active')) {
      var src = first.getAttribute('data-src') || first.getAttribute('data-link');
      var type = first.getAttribute('data-type') || 'embed';
      // L'iframe est déjà chargée côté template : on ne la recharge pas.
      if (type !== 'embed' && src) play({ src: src, type: type });
    }
  }

  window.NokaPlayer = {
    play: play,
    destroy: destroy,
    isDirect: function (type) { return type === 'hls' || type === 'mp4'; }
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
