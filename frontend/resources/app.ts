import {createApp,h,ref,onMounted,onBeforeUnmount,nextTick} from 'vue';
/* feuille du lecteur maison : injectée une seule fois, aucun fichier CSS à déployer */
const NK_CSS=`.nk-wrap{position:absolute;inset:0;background:#000;overflow:hidden}
.nk-wrap video{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;background:#000}
.nk-ctl{position:absolute;left:0;right:0;bottom:0;z-index:5;padding:44px 14px 10px;
 background:linear-gradient(180deg,transparent,rgba(4,5,7,.92) 62%);
 transition:opacity .3s,transform .3s}
.nk-wrap.nk-masque .nk-ctl{opacity:0;transform:translateY(6px);pointer-events:none}
.nk-wrap.nk-masque{cursor:none}
.nk-tl{position:relative;height:16px;display:flex;align-items:center;cursor:pointer;margin-bottom:2px}
.nk-track{position:relative;width:100%;height:4px;border-radius:2px;background:rgba(255,255,255,.22)}
.nk-buf{position:absolute;left:0;top:0;height:100%;border-radius:2px;background:rgba(255,255,255,.32);transition:width .35s}
.nk-fill{position:absolute;left:0;top:0;height:100%;border-radius:2px;background:#f97316}
.nk-knob{position:absolute;top:50%;width:12px;height:12px;margin-left:-6px;border-radius:50%;background:#fff;
 transform:translateY(-50%) scale(.7);transition:transform .15s;box-shadow:0 1px 6px rgba(0,0,0,.5)}
.nk-tl:hover .nk-knob{transform:translateY(-50%) scale(1)}
.nk-row{display:flex;align-items:center;gap:4px;color:#fff}
.sp{flex:1}  /* réutilise la classe .sp déjà présente côté site */
.nk-b{width:34px;height:34px;border-radius:9px;display:grid;place-items:center;color:#fff;
 background:none;border:none;cursor:pointer;transition:background .15s,transform .12s;flex:none}
.nk-b:hover{background:rgba(255,255,255,.1)}
.nk-b:active{transform:scale(.92)}
.nk-b svg{width:19px;height:19px;fill:currentColor;pointer-events:none}
.nk-b.nk-txt{width:auto;padding:0 8px;font:700 11px/1 system-ui,sans-serif;gap:5px;letter-spacing:.02em}
.nk-tm{font:600 12px/1 system-ui,sans-serif;font-variant-numeric:tabular-nums;margin:0 6px;white-space:nowrap}
.nk-tm b{font-weight:800}
.nk-chip{display:inline-flex;align-items:center;gap:5px;height:22px;padding:0 9px;border-radius:11px;
 background:rgba(255,255,255,.09);font:600 10.5px/1 system-ui,sans-serif;white-space:nowrap}
.nk-chip i{width:6px;height:6px;border-radius:50%;background:#22c55e;box-shadow:0 0 7px #22c55e}
.nk-menu{position:absolute;right:12px;bottom:64px;z-index:9;min-width:210px;padding:6px;display:none;
 border-radius:12px;border:1px solid rgba(255,255,255,.09);background:rgba(13,16,21,.97);
 backdrop-filter:blur(12px);box-shadow:0 18px 50px rgba(0,0,0,.6)}
.nk-menu.nk-ouvert{display:block}
.nk-menu .nk-mh{padding:7px 11px 6px;font:700 9.5px/1 system-ui,sans-serif;letter-spacing:.1em;
 text-transform:uppercase;color:#6b7683;border-bottom:1px solid rgba(255,255,255,.06);margin-bottom:4px}
.nk-opt{display:flex;align-items:center;gap:9px;width:100%;padding:9px 11px;border-radius:8px;
 border:none;background:none;cursor:pointer;color:#dfe4ea;font:650 12.5px/1 system-ui,sans-serif;text-align:left}
.nk-opt:hover{background:rgba(255,255,255,.07)}
.nk-opt em{margin-left:auto;font-style:normal;font-weight:500;font-size:10.5px;color:#7b8794}
.nk-opt .nk-v{width:8px;color:#f97316;font-weight:800;opacity:0}
.nk-opt[aria-checked="true"]{color:#fff}
.nk-opt[aria-checked="true"] .nk-v{opacity:1}
.nk-opt[aria-checked="true"]{background:rgba(249,115,22,.1)}
.nk-reprendre{position:absolute;left:50%;bottom:84px;transform:translateX(-50%);z-index:6;
 display:flex;flex-direction:column;gap:2px;align-items:center;padding:10px 20px;
 border:1px solid rgba(255,255,255,.13);border-radius:14px;background:rgba(12,14,18,.88);
 color:#f2f4f7;font:600 14px/1.2 system-ui,sans-serif;cursor:pointer;backdrop-filter:blur(10px)}
.nk-reprendre b{color:#fb923c}
.nk-reprendre small{font-weight:400;font-size:11px;opacity:.55}
.nk-reprendre:hover{background:rgba(24,28,35,.95)}
.nk-saut-arriere video{animation:nk-recul .22s ease-out}
.nk-saut-avant video{animation:nk-avance .22s ease-out}
@keyframes nk-recul{from{transform:translateX(-6px)}to{transform:translateX(0)}}
@keyframes nk-avance{from{transform:translateX(6px)}to{transform:translateX(0)}}
@media (max-width:520px){
 .nk-tm{font-size:11px;margin:0 3px}
 .nk-chip{display:none}
 .nk-b{width:30px;height:30px}
}`;
if(typeof document!=='undefined'&&!document.getElementById('nk-player-css')){const st=document.createElement('style');st.id='nk-player-css';st.textContent=NK_CSS;document.head.append(st);}

type Kind='movie'|'series'|'anime'|'drama';
interface Item {slug:string;title:string;type:Kind;source:string;image_url:string;href?:string}
interface Saved {slug:string;title:string;type:Kind;source:string;image:string}
const labels={movie:'Film',series:'Série',anime:'Animé',drama:'K-Drama'};
function detailUrl(item:{slug:string;type:Kind;source?:string}):string {
 const prefix=item.type==='drama'?'/drama/':item.type==='anime'?'/anime/':'/film/';
 return prefix+encodeURIComponent(item.slug)+(item.type==='drama'&&['frenchstream','voirdrama'].includes(item.source||'')?'?'+new URLSearchParams({source:item.source}):'');
}
const search=document.querySelector<HTMLElement>('#live-search');
if(search)createApp({setup(){
 const q=ref(search.dataset.query||''),items=ref<Item[]>([]),state=ref(''),open=ref(false);
 let timer:ReturnType<typeof setTimeout>,controller:AbortController,generation=0;
 const update=(value:string)=>{q.value=value;clearTimeout(timer);controller?.abort();const request=++generation;items.value=[];
  if(value.trim().length<2){open.value=false;state.value='';return;}open.value=true;state.value='Recherche…';
  timer=setTimeout(async()=>{controller=new AbortController();try{const r=await fetch('/backend/search?'+new URLSearchParams({q:value.trim(),type:'all'}),{signal:controller.signal});if(!r.ok)throw new Error();const d=await r.json();if(request!==generation)return;items.value=d.items.slice(0,6);state.value=items.value.length?'':'Aucun résultat.';}catch(e){if(e.name!=='AbortError'&&request===generation)state.value='Recherche indisponible. Réessaie dans un instant.';}},400);
 };
 const outside=(e:Event)=>{if(!search.contains(e.target as Node))open.value=false;};
 onMounted(()=>document.addEventListener('click',outside));onBeforeUnmount(()=>{controller?.abort();clearTimeout(timer);document.removeEventListener('click',outside);});
 return()=>[h('form',{class:'search-bar search-input-wrapper',action:'/recherche',method:'get'},[
  h('i',{class:'fas fa-magnifying-glass search-icon'}),
  h('input',{id:'live-query',name:'q',value:q.value,placeholder:'Films, séries, animés…',minlength:2,maxlength:120,autocomplete:'off','aria-expanded':open.value,'aria-controls':'search-suggestions',onInput:e=>update((e.target as HTMLInputElement).value),onKeydown:e=>{if(e.key==='Escape')open.value=false;}})]),
  open.value?h('div',{class:'search-dropdown',id:'search-suggestions','aria-live':'polite'},items.value.length?items.value.map(item=>h('a',{class:'dd-item',href:detailUrl(item)},[h('img',{class:'dd-poster',src:item.image_url,alt:''}),h('span',[item.title,h('small',{class:'suggestion-kind'},labels[item.type]||'')])])):h('p',{class:'search-feedback'},state.value)):null];
}}).mount(search);
const storageKey='nokatv.frontend.saved';
const read=():Saved[]=>{try{
 const raw=JSON.parse(localStorage.getItem(storageKey)||localStorage.getItem('nokatv_watchlist')||'[]');if(!Array.isArray(raw))return[];
 return raw.filter(x=>x&&typeof x.slug==='string'&&/^[a-zA-Z0-9_-]{1,200}$/.test(x.slug)&&typeof x.title==='string'&&typeof x.image==='string'&&x.image.startsWith('https://')).slice(0,200).map(x=>({slug:x.slug,title:x.title,image:x.image,type:['movie','series','anime','drama'].includes(x.type)?x.type:'anime',source:['coflix','voiranime','voirdrama','frenchstream'].includes(x.source)?x.source:'voiranime'}));
}catch{return[];}};
const identity=(i:Pick<Saved,'slug'|'type'|'source'>)=>i.source+':'+i.type+':'+i.slug;
const saveEl=document.querySelector<HTMLElement>('#save-button');
if(saveEl)createApp({setup(){
 const active=ref(false),error=ref('');
 const item:Saved={slug:saveEl.dataset.slug,title:saveEl.dataset.title,image:saveEl.dataset.image,type:saveEl.dataset.type as Kind,source:saveEl.dataset.source};
 onMounted(()=>active.value=read().some(x=>identity(x)===identity(item)));
 const toggle=()=>{try{const list=read().filter(x=>identity(x)!==identity(item));if(!active.value)list.unshift(item);localStorage.setItem(storageKey,JSON.stringify(list.slice(0,200)));active.value=!active.value;}catch{error.value='Stockage local indisponible.';}};
 return()=>[h('button',{class:'btn-cta btn-cta--secondary',onClick:toggle,'aria-pressed':active.value},active.value?'✓ Dans ma liste':'+ Ajouter à ma liste'),error.value?h('p',{role:'status'},error.value):null];
}}).mount(saveEl);
const saved=document.querySelector('#saved-list');
if(saved)createApp({setup(){
 const items=ref<Saved[]>([]),error=ref(''),filter=ref('all');onMounted(()=>items.value=read());
 const remove=(item:Saved)=>{try{const list=items.value.filter(x=>identity(x)!==identity(item));localStorage.setItem(storageKey,JSON.stringify(list));items.value=list;}catch{error.value='Impossible de modifier le stockage local.';}};
 return()=>{const shown=items.value.filter(x=>filter.value==='all'||x.type===filter.value);return [
 h('div',{class:'section-header'},[h('h1',{class:'section-title section-title--page'},[h('i',{class:'fas fa-bookmark'}),' Ma Liste de Favoris']),h('div',{style:'font-size:.9rem;font-weight:700;color:var(--text-muted)'},shown.length+' titre'+(shown.length>1?'s':'')+' enregistré'+(shown.length>1?'s':''))]),
 items.value.length?h('div',{class:'genres-scroll-bar'},Object.entries({all:'Tous',movie:'Films',series:'Séries',drama:'K-Dramas',anime:'Animés'}).map(([value,label])=>h('button',{class:['genre-chip',filter.value===value?'active':''],onClick:()=>filter.value=value},label))):null,
 error.value?h('p',{role:'status'},error.value):null,
 items.value.length?h('div',{class:'cards-grid'},shown.map(item=>h('div',{class:'stream-card saved-card',style:'position:relative'},[
 h('a',{href:detailUrl(item)},[h('div',{class:'card-poster-wrap'},[h('img',{src:item.image,alt:item.title,loading:'lazy'}),h('div',{class:'card-play-overlay'},[h('div',{class:'card-play-btn'},[h('i',{class:'fas fa-play'})])])])]),
 h('div',{class:'card-details',style:'display:flex;justify-content:space-between;align-items:flex-start'},[h('div',{style:'min-width:0;flex:1'},[h('a',{href:detailUrl(item)},[h('p',{class:'card-title'},item.title)]),h('p',{class:'card-meta-line'},labels[item.type])]),h('button',{class:'remove-fav-btn remove-saved',onClick:()=>remove(item),'aria-label':'Retirer '+item.title,title:'Retirer de ma liste'},[h('i',{class:'fas fa-trash-can'})])])
 ]))):h('div',{style:'text-align:center;padding:60px 20px;color:var(--text-muted)'},[h('i',{class:'fas fa-bookmark',style:'font-size:3.5rem;margin-bottom:16px;opacity:.3'}),h('h2',{style:'font-size:1.2rem;font-weight:700;color:#fff;margin-bottom:8px'},'Votre liste est vide'),h('p',{style:'font-size:.92rem;max-width:440px;margin:0 auto 24px;line-height:1.6'},"Ajoutez des films, séries, K-Dramas ou animés à votre liste en cliquant sur le bouton « + Ma Liste » sur la fiche d’un titre."),h('a',{href:'/',class:'btn-cta btn-cta--primary'},[h('i',{class:'fas fa-compass'}),' Découvrir des titres'])])];};
}}).mount(saved);
interface Server {name:string;url:string;type:string;version:string}

/* ------------------------------------------------------------------ LE LECTEUR MAISON
   Remplace `<video controls>` : la barre, le menu qualité et la reprise sont à nous.
   hls.js reste seul responsable du flux ; nous, on dessine. */
const NK_SAUT = 10;          // secondes
const NK_REPRISE_MIN = 15;   // sous 15 s on ne propose rien
const NK_REPRISE_FIN = 45;   // à moins de 45 s de la fin, le média est « fini »

const mmss = (sec: number): string => {
  if (!isFinite(sec) || sec < 0) return '0:00';
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = Math.floor(sec % 60);
  return (h ? h + ':' + String(m).padStart(2, '0') : String(m)) + ':' + String(s).padStart(2, '0');
};

/* Icônes : SVG inline, aucune police d'icônes requise. */
const IC = {
  play: 'M8 5.5v13l11-6.5z',
  pause: 'M7 5h4v14H7zm6 0h4v14h-4z',
  bwd: 'M12.5 5V2L7 6.5 12.5 11V7.5A5.5 5.5 0 1 1 7 13h-2a7.5 7.5 0 1 0 7.5-8z',
  fwd: 'M11.5 5V2L17 6.5 11.5 11V7.5A5.5 5.5 0 1 0 17 13h2a7.5 7.5 0 1 1-7.5-8z',
  vol: 'M11 5 6 9H3v6h3l5 4V5z',
  mute: 'M11 5 6 9H3v6h3l5 4V5zM15.5 8.5l4.5 7m0-7-4.5 7',
  qual: 'M4 6h16v2H4zm0 5h16v2H4zm0 5h10v2H4z',
  fs: 'M4 9V4h5v2H6v3H4zm16 0h-2V6h-3V4h5v5zM4 15h2v3h3v2H4v-5zm14 0h2v5h-5v-2h3v-3z',
};

/* vrais nœuds SVG : h() renvoie un VNode, illisible pour append() sur du DOM brut */
function nkIcone(d: string): SVGSVGElement {
  const NS = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(NS, 'svg');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('aria-hidden', 'true');
  const path = document.createElementNS(NS, 'path');
  path.setAttribute('d', d);
  svg.append(path);
  return svg;
}

const shouldLockLandscape=(videoEl?:HTMLVideoElement|null)=>{
 const orient=screen.orientation as (ScreenOrientation & {lock?:(o:string)=>Promise<void>;unlock?:()=>void})|undefined;
 if(!orient||typeof orient.lock!=='function')return false;
 if(videoEl&&videoEl.videoWidth>0&&videoEl.videoHeight>videoEl.videoWidth)return false;
 const isTouch=Boolean(window.matchMedia?.('(pointer: coarse)').matches)||/Android|Mobi/i.test(navigator.userAgent);
 return isTouch;
};

const lockLandscape=(videoEl?:HTMLVideoElement|null)=>{
 if(!shouldLockLandscape(videoEl))return;
 const orient=screen.orientation as (ScreenOrientation & {lock?:(o:string)=>Promise<void>})|undefined;
 try{void orient?.lock?.('landscape')?.catch(()=>{});}catch{}
};

const unlockOrientation=()=>{
 const orient=screen.orientation as (ScreenOrientation & {unlock?:()=>void})|undefined;
 try{orient?.unlock?.();}catch{}
};

const onFullscreenChange=()=>{
 const doc=document as any;
 const fsEl=(document.fullscreenElement||doc.webkitFullscreenElement) as HTMLElement|null;
 if(fsEl){
  if(fsEl.matches?.('.theater-frame-box,.nk-wrap')||fsEl.querySelector?.('.nk-wrap,video')){
   lockLandscape(fsEl.tagName==='VIDEO'?(fsEl as HTMLVideoElement):fsEl.querySelector?.('video'));
  }
 }else{
  unlockOrientation();
 }
};
document.addEventListener('fullscreenchange',onFullscreenChange);
document.addEventListener('webkitfullscreenchange',onFullscreenChange);

const toggleFullscreen=(target?:HTMLElement|null,videoEl?:HTMLVideoElement|null)=>{
 const doc=document as any;
 if(document.fullscreenElement||doc.webkitFullscreenElement){
  unlockOrientation();
  void (document.exitFullscreen?.()??doc.webkitExitFullscreen?.());
  return;
 }
 const v=videoEl as any;
 if(v&&typeof v.webkitEnterFullscreen==='function'&&!target?.requestFullscreen){
  if(v.webkitDisplayingFullscreen)v.webkitExitFullscreen?.();
  else v.webkitEnterFullscreen();
  return;
 }
 if(target?.requestFullscreen){
  void target.requestFullscreen().then(()=>{
   lockLandscape(videoEl);
  }).catch(()=>{
   if(v&&typeof v.webkitEnterFullscreen==='function')v.webkitEnterFullscreen();
  });
  return;
 }
 if((target as any)?.webkitRequestFullscreen){
  (target as any).webkitRequestFullscreen();
  lockLandscape(videoEl);
  return;
 }
 if(v&&typeof v.webkitEnterFullscreen==='function'){
  if(v.webkitDisplayingFullscreen)v.webkitExitFullscreen?.();
  else v.webkitEnterFullscreen();
 }
};

/* Le lecteur : état interne, pas de template. */
function creerLecteur(
  cle: string,
  surErreur: () => void,
  opts?: { poster?: string; label?: string; onNext?: () => void }
) {
  const racine = document.createElement('div');
  racine.className = 'nk-wrap nk-loading';
  let engine: any = null;

  /* --- structure --- */
  racine.innerHTML = `
    <video playsinline x-webkit-airplay="allow" preload="metadata"></video>
    <div class="nk-loader is-initial is-on" role="status" aria-live="polite">
      <img class="nk-loader-bg" alt="" aria-hidden="true">
      <div class="nk-loader-scrim"></div>
      <div class="nk-loader-body">
        <div class="nk-spinner" aria-hidden="true"></div>
        <span class="nk-loader-txt">Chargement…</span>
        <button type="button" class="nk-loader-next" hidden>Essayer le serveur suivant</button>
      </div>
    </div>
    <div class="nk-center" aria-hidden="false">
      <button type="button" class="nk-cb" data-act="cbwd" aria-label="Reculer 10 secondes"></button>
      <button type="button" class="nk-cb nk-cb-play" data-act="cplay" aria-label="Lecture / Pause"></button>
      <button type="button" class="nk-cb" data-act="cfwd" aria-label="Avancer 10 secondes"></button>
    </div>
    <div class="nk-ctl">
      <div class="nk-tl" role="slider" aria-label="Position" tabindex="0">
        <div class="nk-scrub-tip" aria-hidden="true">0:00</div>
        <div class="nk-track"><div class="nk-buf"></div><div class="nk-fill"></div><div class="nk-knob"></div></div>
      </div>
      <div class="nk-row">
        <button class="nk-b" data-act="bwd" aria-label="Reculer 10 secondes"></button>
        <button class="nk-b" data-act="play" aria-label="Lecture"></button>
        <button class="nk-b" data-act="fwd" aria-label="Avancer 10 secondes"></button>
        <span class="nk-tm"><b data-tmo>0:00</b> / <span data-dur>0:00</span></span>
        <span class="sp"></span>
        <span class="nk-volbox"><button class="nk-b" data-act="mute" aria-label="Couper le son"></button><span class="nk-volpop"><input class="nk-vol" type="range" min="0" max="1" step="0.05" value="1" aria-label="Volume"></span></span>
        <button class="nk-b nk-txt" data-act="qual" aria-label="Qualité"><span data-qlab>AUTO</span></button>
        <button class="nk-b" data-act="fs" aria-label="Plein écran"></button>
      </div>
    </div>
    <div class="nk-vol-osd" aria-live="polite"></div>
    <div class="nk-menu"><div class="nk-mh">Qualité</div><div class="nk-opts"></div></div>`;
  const $ = <T extends HTMLElement = HTMLElement>(sel: string) => racine.querySelector(sel) as T;
  const video = $<HTMLVideoElement>('video');
  const btn = (a: string) => $<HTMLButtonElement>(`[data-act="${a}"]`);

  btn('bwd').append(nkIcone(IC.bwd));
  btn('fwd').append(nkIcone(IC.fwd));
  btn('play').append(nkIcone(IC.play));
  btn('cbwd').append(nkIcone(IC.bwd));
  btn('cplay').append(nkIcone(IC.play));
  btn('cfwd').append(nkIcone(IC.fwd));
  btn('mute').append(nkIcone(IC.vol));
  btn('qual').prepend(nkIcone(IC.qual));
  btn('fs').append(nkIcone(IC.fs));

  /* --- loader initial & buffering --- */
  const loaderEl = $('.nk-loader');
  const loaderBg = $<HTMLImageElement>('.nk-loader-bg');
  const loaderTxt = $('.nk-loader-txt');
  const loaderNext = $<HTMLButtonElement>('.nk-loader-next');
  if (opts?.poster) {
    loaderBg.addEventListener('error', () => loaderBg.remove(), { once: true });
    loaderBg.src = opts.poster;
  } else {
    loaderBg.remove();
  }
  if (opts?.label) loaderTxt.textContent = opts.label;
  if (opts?.onNext) {
    loaderNext.addEventListener('click', (e) => {
      e.stopPropagation();
      opts.onNext?.();
    });
  }
  let pretInitial = false;
  let waitTimer: ReturnType<typeof setTimeout> | null = null;
  let slowTimer: ReturnType<typeof setTimeout> | null = setTimeout(() => {
    if (!pretInitial) {
      loaderTxt.textContent = 'Connexion lente…';
    }
  }, 12000);
  let nextTimer: ReturnType<typeof setTimeout> | null = setTimeout(() => {
    if (!pretInitial && opts?.onNext) {
      loaderNext.hidden = false;
    }
  }, 25000);
  const cacherLoader = () => {
    if (waitTimer) { clearTimeout(waitTimer); waitTimer = null; }
    if (!pretInitial) {
      pretInitial = true;
      if (slowTimer) { clearTimeout(slowTimer); slowTimer = null; }
      if (nextTimer) { clearTimeout(nextTimer); nextTimer = null; }
      loaderNext.hidden = true;
      loaderEl.classList.remove('is-initial');
    }
    loaderEl.classList.remove('is-on');
    racine.classList.remove('nk-loading');
  };
  const planifierSpinner = () => {
    if (!pretInitial || video.ended) return;
    if (waitTimer) clearTimeout(waitTimer);
    waitTimer = setTimeout(() => {
      if (!video.ended) {
        loaderEl.classList.add('is-on');
        racine.classList.add('nk-loading');
      }
    }, 250);
  };
  video.addEventListener('loadeddata', cacherLoader);
  video.addEventListener('canplay', cacherLoader);
  video.addEventListener('playing', cacherLoader);
  video.addEventListener('seeked', cacherLoader);
  video.addEventListener('waiting', planifierSpinner);
  video.addEventListener('seeking', planifierSpinner);
  video.addEventListener('ended', cacherLoader);
  video.addEventListener('pause', () => {
    if (pretInitial && !video.seeking) {
      if (waitTimer) { clearTimeout(waitTimer); waitTimer = null; }
      loaderEl.classList.remove('is-on');
      racine.classList.remove('nk-loading');
    }
  });

  /* --- barre --- */
  const dessiner = () => {
    const d = video.duration || 0, p = d ? (video.currentTime / d) * 100 : 0;
    const fill = $('.nk-fill'), knob = $('.nk-knob');
    fill.style.width = p + '%'; knob.style.left = p + '%';
    $('[data-tmo]').textContent = mmss(video.currentTime);
    let fin = 0;
    try { if (video.buffered.length) fin = video.buffered.end(video.buffered.length - 1); } catch {}
    $('.nk-buf').style.width = d ? (fin / d) * 100 + '%' : '0%';
  };
  video.addEventListener('timeupdate', dessiner);
  video.addEventListener('progress', dessiner);
  video.addEventListener('loadedmetadata', () => {
    $('[data-dur]').textContent = mmss(video.duration);
    proposerReprise();
  });
  video.addEventListener('play', () => {
    btn('play').replaceChildren(nkIcone(IC.pause));
    btn('cplay').replaceChildren(nkIcone(IC.pause));
    bouger();
  });
  video.addEventListener('pause', () => {
    btn('play').replaceChildren(nkIcone(IC.play));
    btn('cplay').replaceChildren(nkIcone(IC.play));
    racine.classList.remove('nk-masque');
    if (minuterie) { clearTimeout(minuterie); minuterie = null; }
    memoriser();
  });
  video.addEventListener('ended', oublier);

  const tl = $('.nk-tl');
  const scrubTip = $('.nk-scrub-tip');
  let scrubbing = false;
  const seekAt = (clientX: number) => {
    const r = tl.getBoundingClientRect();
    if (!r.width || !video.duration) return;
    const ratio = Math.min(Math.max((clientX - r.left) / r.width, 0), 1);
    const target = ratio * video.duration;
    video.currentTime = target;
    scrubTip.textContent = mmss(target);
    const px = Math.min(Math.max(ratio * r.width, 28), Math.max(r.width - 28, 28));
    scrubTip.style.left = px + 'px';
    dessiner();
  };
  tl.addEventListener('pointerdown', (e) => {
    scrubbing = true;
    tl.classList.add('is-scrubbing');
    racine.classList.remove('nk-masque');
    if (minuterie) { clearTimeout(minuterie); minuterie = null; }
    racine.querySelector('.nk-reprendre')?.remove();
    tl.setPointerCapture?.(e.pointerId);
    seekAt(e.clientX);
  });
  tl.addEventListener('pointermove', (e) => { if (scrubbing) seekAt(e.clientX); });
  const endScrub = (e: PointerEvent) => {
    if (!scrubbing) return;
    scrubbing = false;
    tl.classList.remove('is-scrubbing');
    try { tl.releasePointerCapture?.(e.pointerId); } catch {}
    bouger();
  };
  tl.addEventListener('pointerup', endScrub);
  tl.addEventListener('pointercancel', endScrub);
  tl.addEventListener('keydown', (e) => {
    const k = (e as KeyboardEvent).key;
    if (k === 'ArrowRight') { e.preventDefault(); e.stopPropagation(); sauter(NK_SAUT); }
    if (k === 'ArrowLeft') { e.preventDefault(); e.stopPropagation(); sauter(-NK_SAUT); }
  });

  /* --- boutons --- */
  const sauter = (delta: number) => {
    if (!isFinite(video.duration)) return;
    video.currentTime = Math.min(Math.max(video.currentTime + delta, 0), video.duration - 0.25);
    dessiner(); memoriser();
    racine.classList.remove('nk-saut-avant', 'nk-saut-arriere');
    void racine.offsetWidth;
    racine.classList.add(delta < 0 ? 'nk-saut-arriere' : 'nk-saut-avant');
    setTimeout(() => racine.classList.remove('nk-saut-avant', 'nk-saut-arriere'), 240);
  };
  btn('bwd').onclick = () => { sauter(-NK_SAUT); bouger(); };
  btn('fwd').onclick = () => { sauter(NK_SAUT); bouger(); };
  btn('cbwd').onclick = (e) => { e.stopPropagation(); sauter(-NK_SAUT); bouger(); };
  btn('cfwd').onclick = (e) => { e.stopPropagation(); sauter(NK_SAUT); bouger(); };
  const togglePlay = () => { video.paused ? void video.play().catch(() => {}) : video.pause(); };
  btn('play').onclick = () => { togglePlay(); bouger(); };
  btn('cplay').onclick = (e) => { e.stopPropagation(); togglePlay(); bouger(); };
  const volRange = $<HTMLInputElement>('.nk-vol');
  const volOsd = $('.nk-vol-osd');
  let osdTimer: ReturnType<typeof setTimeout> | null = null;
  let volReady = false;
  const showVolOsd = () => {
    if (!volReady) return;
    volOsd.textContent = (video.muted || video.volume === 0) ? 'Muet' : Math.round(video.volume * 100) + '%';
    volOsd.classList.add('nk-osd-on');
    if (osdTimer) clearTimeout(osdTimer);
    osdTimer = setTimeout(() => volOsd.classList.remove('nk-osd-on'), 900);
  };
  const syncVol = () => {
    const muted = video.muted || video.volume === 0;
    btn('mute').replaceChildren(nkIcone(muted ? IC.mute : IC.vol));
    btn('mute').setAttribute('aria-label', muted ? 'Rétablir le son' : 'Couper le son');
    btn('mute').style.opacity = muted ? '.55' : '1';
    volRange.value = String(video.muted ? 0 : video.volume);
  };
  const setVol = (v: number) => {
    const clamped = Math.round(Math.min(Math.max(v, 0), 1) * 100) / 100;
    video.volume = clamped;
    video.muted = clamped === 0;
    try { localStorage.setItem('nokatv.volume', String(clamped)); } catch {}
    syncVol();
  };
  try {
    const rawVol = localStorage.getItem('nokatv.volume');
    if (rawVol !== null && rawVol.trim() !== '') {
      const savedVol = Number(rawVol);
      if (isFinite(savedVol) && savedVol >= 0 && savedVol <= 1) {
        video.volume = savedVol;
        if (savedVol === 0) video.muted = true;
      }
    }
  } catch {}
  syncVol();
  volReady = true;
  video.addEventListener('volumechange', () => { syncVol(); showVolOsd(); });
  btn('mute').onclick = () => {
    if (video.muted || video.volume === 0) {
      video.muted = false;
      if (video.volume === 0) setVol(1);
    } else video.muted = true;
    syncVol();
  };
  volRange.addEventListener('input', () => setVol(Number(volRange.value)));
  btn('fs').onclick = () => {
    const cadre = racine.closest('.theater-frame-box') as HTMLElement | null;
    toggleFullscreen(cadre || racine, video);
  };

  /* --- menu qualité --- */
  const menu = $('.nk-menu');
  btn('qual').onclick = (e) => { e.stopPropagation(); menu.classList.toggle('nk-ouvert'); bouger(); };
  menu.addEventListener('click', (e) => e.stopPropagation());
  document.addEventListener('click', () => menu.classList.remove('nk-ouvert'));

  function construireMenu() {
    const opts = $('.nk-opts');
    opts.replaceChildren();
    const levels: any[] = (engine && Array.isArray(engine.levels)) ? engine.levels : [];
    const manuel: number = engine ? (engine.autoLevelEnabled ? -1 : (typeof engine.manualLevel === 'number' ? engine.manualLevel : engine.currentLevel)) : -1;
    const entree = (label: string, sous: string, actif: boolean, action: () => void) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'nk-opt'; b.setAttribute('aria-checked', String(actif));
      const v = document.createElement('span'); v.className = 'nk-v'; v.textContent = '✓';
      const l = document.createElement('span'); l.textContent = label;
      const e = document.createElement('em'); e.textContent = sous;
      b.append(v, l, e);
      b.onclick = () => { action(); menu.classList.remove('nk-ouvert'); };
      opts.append(b);
    };
    levels.forEach((n, idx) => {
      if (!n) return;
      const kbps = Math.round((n.bitrate || 0) / 1000);
      const label = (n.height ? n.height + 'p' : n.name) || '—';
      entree(label, kbps ? kbps + ' kbps' : '', manuel === idx, () => {
        if (engine && Array.isArray(engine.levels) && idx >= 0 && idx < engine.levels.length && engine.levels[idx]) {
          try {
            engine.autoLevelCapping = -1;
            engine.currentLevel = idx;
            const cur = engine.levels[engine.currentLevel];
            $('[data-qlab]').textContent = (cur && cur.height === n.height)
              ? (n.height ? n.height + 'p' : label)
              : (n.height ? n.height + 'p…' : label + '…');
          } catch {
            try { engine.currentLevel = -1; } catch {}
            $('[data-qlab]').textContent = 'AUTO';
          }
        } else {
          $('[data-qlab]').textContent = 'AUTO';
        }
        construireMenu();
      });
    });
    entree('Automatique', 'selon débit', manuel === -1, () => {
      if (engine) {
        try {
          engine.currentLevel = -1;
        } catch {}
        $('[data-qlab]').textContent = 'AUTO';
      }
      construireMenu();
    });
  }

  /* --- reprise --- */
  const cleStockage = 'nokatv.reprise.' + cle;
  let memoire: { t: number; d: number } | null = null;
  const lire = (): { t: number; d: number } | null => {
    try { const b = localStorage.getItem(cleStockage); if (b) return JSON.parse(b); } catch {}
    return memoire;
  };
  function memoriser() {
    if (!isFinite(video.duration) || video.duration < 60 || video.currentTime < NK_REPRISE_MIN) return;
    const etat = { t: Math.floor(video.currentTime), d: Math.floor(video.duration) };
    memoire = etat;
    try { localStorage.setItem(cleStockage, JSON.stringify(etat)); } catch {}
  }
  function oublier() { memoire = null; try { localStorage.removeItem(cleStockage); } catch {} }
  let dernier = 0;
  video.addEventListener('timeupdate', () => {
    if (Date.now() - dernier > 5000) { dernier = Date.now(); memoriser(); }
  });
  document.addEventListener('visibilitychange', () => { if (document.hidden) memoriser(); });
  window.addEventListener('pagehide', memoriser);

  let reprendreTimer: ReturnType<typeof setTimeout> | null = null;
  function proposerReprise() {
    if (reprendreTimer) { clearTimeout(reprendreTimer); reprendreTimer = null; }
    const vieux = racine.querySelector('.nk-reprendre');
    if (vieux) vieux.remove();
    const r = lire();
    if (!r || !isFinite(video.duration)) return;
    if (r.t < NK_REPRISE_MIN || video.duration - r.t < NK_REPRISE_FIN) return;
    const b = document.createElement('button');
    b.className = 'nk-reprendre';
    b.innerHTML = `<span>Reprendre à <b>${mmss(r.t)}</b></span><small>ou touchez la barre pour repartir du début</small><span class="close-reprendre" role="button" aria-label="Fermer">&times;</span>`;
    const cacher = () => {
      if (reprendreTimer) { clearTimeout(reprendreTimer); reprendreTimer = null; }
      if (!b.isConnected) return;
      b.classList.add('nk-reprendre-out');
      setTimeout(() => b.remove(), 260);
    };
    b.querySelector('.close-reprendre')?.addEventListener('click', (e) => {
      e.preventDefault();
      e.stopPropagation();
      cacher();
    });
    b.addEventListener('pointerenter', () => {
      if (reprendreTimer) { clearTimeout(reprendreTimer); reprendreTimer = null; }
    });
    b.addEventListener('pointerleave', () => {
      if (reprendreTimer) clearTimeout(reprendreTimer);
      reprendreTimer = setTimeout(cacher, 8000);
    });
    reprendreTimer = setTimeout(cacher, 8000);
    b.onclick = (e) => {
      e.stopPropagation();
      if (reprendreTimer) { clearTimeout(reprendreTimer); reprendreTimer = null; }
      video.currentTime = r.t;
      void video.play().catch(() => {});
      b.remove();
      memoriser();
    };
    racine.append(b);
  }

  /* --- masquage intelligent & gestes tactiles (tap / double-tap ±10 s) --- */
  let minuterie: ReturnType<typeof setTimeout> | null = null;
  let tapTimer: ReturnType<typeof setTimeout> | null = null;
  let lastTapTime = 0;
  let lastTapSide: 'left' | 'mid' | 'right' = 'mid';
  let lastPointerType = 'mouse';

  const bouger = () => {
    racine.classList.remove('nk-masque');
    if (minuterie) clearTimeout(minuterie);
    if (scrubbing || menu.classList.contains('nk-ouvert')) return;
    const delay = lastPointerType === 'touch' ? 3500 : 3000;
    minuterie = setTimeout(() => {
      if (!video.paused && !scrubbing && !menu.classList.contains('nk-ouvert')) {
        racine.classList.add('nk-masque');
      }
    }, delay);
  };
  const masquerMaintenant = () => {
    if (video.paused || scrubbing || menu.classList.contains('nk-ouvert')) return;
    if (minuterie) { clearTimeout(minuterie); minuterie = null; }
    racine.classList.add('nk-masque');
  };
  racine.addEventListener('pointerdown', (e) => {
    if (e.pointerType) lastPointerType = e.pointerType;
  }, { passive: true });
  racine.addEventListener('mousemove', (e) => {
    if (lastPointerType === 'touch' && e.movementX === 0 && e.movementY === 0) return;
    lastPointerType = 'mouse';
    bouger();
  });
  video.addEventListener('click', (e) => {
    if (menu.classList.contains('nk-ouvert')) {
      menu.classList.remove('nk-ouvert');
      bouger();
      return;
    }
    if (lastPointerType !== 'touch') {
      togglePlay();
      bouger();
      return;
    }
    const r = video.getBoundingClientRect();
    const relX = r.width > 0 ? (e.clientX - r.left) / r.width : 0.5;
    const side: 'left' | 'mid' | 'right' = relX < 0.38 ? 'left' : relX > 0.62 ? 'right' : 'mid';
    const now = Date.now();
    if (now - lastTapTime < 280 && side === lastTapSide) {
      if (tapTimer) { clearTimeout(tapTimer); tapTimer = null; }
      lastTapTime = 0;
      if (side === 'left') { sauter(-NK_SAUT); bouger(); }
      else if (side === 'right') { sauter(NK_SAUT); bouger(); }
      else { togglePlay(); bouger(); }
      return;
    }
    lastTapTime = now;
    lastTapSide = side;
    if (tapTimer) clearTimeout(tapTimer);
    tapTimer = setTimeout(() => {
      tapTimer = null;
      if (racine.classList.contains('nk-masque')) bouger();
      else masquerMaintenant();
    }, 240);
  });

  /* --- raccourcis clavier (AZERTY via e.key) --- */
  const onKey = (e: KeyboardEvent) => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const active = document.activeElement as HTMLElement | null;
    if (active && (['INPUT', 'TEXTAREA', 'SELECT'].includes(active.tagName) || active.isContentEditable)) return;
    const key = e.key.toLowerCase();
    if (key === ' ' || key === 'k') {
      e.preventDefault();
      video.paused ? void video.play().catch(() => {}) : video.pause();
      bouger();
    } else if (key === 'm') {
      e.preventDefault();
      btn('mute').click();
      bouger();
    } else if (key === 'arrowup') {
      e.preventDefault();
      setVol((video.muted ? 0 : video.volume) + 0.1);
      bouger();
    } else if (key === 'arrowdown') {
      e.preventDefault();
      setVol((video.muted ? 0 : video.volume) - 0.1);
      bouger();
    } else if (key === 'arrowright') {
      e.preventDefault();
      sauter(5);
      bouger();
    } else if (key === 'arrowleft') {
      e.preventDefault();
      sauter(-5);
      bouger();
    }
  };
  document.addEventListener('keydown', onKey);

  /* --- branchement du flux : on réutilise la config hls.js de l'app --- */
  return {
    racine, video,
    /** hls.js nous prévient quand le manifeste est prêt */
    pret: () => { construireMenu(); },
    niveauChange: (e: any) => {
      const n = e && engine && Array.isArray(engine.levels) ? engine.levels[e.level] : null;
      $('[data-qlab]').textContent = n && n.height ? n.height + 'p' : 'AUTO';
      construireMenu();
    },
    brancher: (moteur: any) => { engine = moteur; },
    detruire: () => {
      if (minuterie) clearTimeout(minuterie);
      if (tapTimer) clearTimeout(tapTimer);
      if (osdTimer) clearTimeout(osdTimer);
      if (reprendreTimer) clearTimeout(reprendreTimer);
      if (waitTimer) clearTimeout(waitTimer);
      if (slowTimer) clearTimeout(slowTimer);
      if (nextTimer) clearTimeout(nextTimer);
      document.removeEventListener('keydown', onKey);
      memoriser();
      try { engine && engine.destroy(); } catch {}
      engine = null;
      video.pause(); video.removeAttribute('src'); video.load();
    },
  };
}

const player=document.querySelector<HTMLElement>('#video-player');
if(player)createApp({setup(){
 let servers:Server[]=[];try{servers=JSON.parse(player.dataset.config||'[]').filter((s:Server)=>{try{const u=new URL(s.url,location.href);const sameOrigin=u.origin===location.origin;/* Notre proxy HLS est une source légitime : il sert le flux depuis notre domaine pour fournir le bon Referer au CDN. */const isProxy=u.pathname.startsWith('/hls/');return ['http:','https:'].includes(u.protocol)&&(!sameOrigin||isProxy);}catch{return false;}});}catch{}
 const selected=ref(0),started=ref(false),error=ref(''),video=ref<HTMLVideoElement>();
 /* clé de reprise : type:source:slug:épisode — sinon tous les épisodes partagent la même position */
 let engine:any,run=0,lecteur:ReturnType<typeof creerLecteur>|null=null;
 const lireItem=():any=>{try{return JSON.parse(player.dataset.item||'{}');}catch{return {};}};
 const cleReprise=()=>{
  const conf=lireItem();
  /* l'épisode est dans l'URL : /regarder/{slug}/ep-{id} — sinon chaque épisode partagerait la même position */
  const ep=(location.pathname.match(/\/ep-(\d+)/)||[])[1]||'';
  return [conf.type||'x',conf.source||'x',conf.slug||location.pathname,ep].join(':');
 };
 const dispose=()=>{
  run++;lecteur?.detruire();lecteur=null;engine?.destroy();engine=null;
  if(video.value){video.value.pause();video.value.removeAttribute('src');video.value.load();}
  video.value=undefined;
  /* la racine du lecteur vit hors du rendu Vue : c'est à nous de la retirer */
  document.querySelectorAll('.theater-frame-box .nk-wrap').forEach(n=>n.remove());
 };
 const direct=(s:Server)=>/\.(m3u8|mp4|webm)(?:[?#]|$)/i.test(s.url)||['hls','m3u8','mp4','video','direct'].includes(s.type.toLowerCase());
 const fallbackNext=(msg:string)=>{
  if(selected.value+1<servers.length){
   dispose();
   selected.value+=1;
   error.value='';
   const next=servers[selected.value];
   if(next&&direct(next))void launch(true);
   else started.value=true;
  }else error.value=msg;
 };
 const launch=async(isFallback=false)=>{dispose();const generation=run;started.value=true;error.value='';await nextTick();
  const s=servers[selected.value];if(!s||!direct(s))return;
  /* Le cadre est rendu par Vue, mais son contenu nous appartient : on ne fait pas passer
     un nœud DOM dans le rendu (Vue le sérialiserait en [object Object]). */
  const cadre=player.querySelector<HTMLElement>('.theater-frame-box');
  if(!lecteur&&cadre){
    const conf=lireItem();
    const hasNext=selected.value+1<servers.length;
    lecteur=creerLecteur(
      cleReprise(),
      ()=>fallbackNext('Flux indisponible ou incompatible. Essaie un autre serveur.'),
      {
        poster:typeof conf.image==='string'?conf.image:'',
        label:isFallback?'Changement de serveur…':'Chargement…',
        onNext:hasNext?()=>fallbackNext('Flux indisponible ou incompatible. Essaie un autre serveur.'):undefined,
      }
    );
    video.value=lecteur.video;
    cadre.append(lecteur.racine);
  }
  const v=video.value;
  if(!v)return;
  /* le lecteur maison dessine ; hls.js alimente. On lui passe le moteur une fois créé. */
  if(/m3u8/i.test(s.url)||['hls','m3u8'].includes(s.type.toLowerCase())){
   /* Chromium renvoie "maybe" pour HLS sans savoir le lire : on ne fait confiance
      au lecteur natif que sur "probably", sinon hls.js (MSE) d'abord. */
   const nativeHls=v.canPlayType('application/vnd.apple.mpegurl');
   if(nativeHls==='probably'){v.src=s.url;void v.play().catch(()=>{});}
   else try{
    const {default:Hls}=await import('hls.js');if(generation!==run)return;
    if(!Hls.isSupported()){if(nativeHls)v.src=s.url;else throw new Error();void v.play().catch(()=>{});}else{
    const downlink=(navigator as any).connection?.downlink;
    engine=new Hls({
     startLevel:-1,
     capLevelToPlayerSize:true,
     abrEwmaDefaultEstimate:typeof downlink==='number'&&downlink>0?downlink*1_000_000:1_500_000,
     abrBandWidthFactor:0.9,
     abrBandWidthUpFactor:0.7,
     maxBufferLength:30,
     maxMaxBufferLength:60,
    });
    let netRetries=0,mediaRetries=0;
    engine.on(Hls.Events.MANIFEST_PARSED,()=>{if(generation!==run)return;netRetries=0;mediaRetries=0;lecteur?.pret();v.play().catch(()=>{});});
    engine.on(Hls.Events.LEVEL_SWITCHED,(_:any,d:any)=>{if(generation===run){netRetries=0;lecteur?.niveauChange(d);}});
    engine.on(Hls.Events.ERROR,(_:any,data:any)=>{
     if(generation!==run)return;
     if(!data?.fatal){
      if(data?.type===Hls.ErrorTypes.NETWORK_ERROR&&engine&&!engine.autoLevelEnabled&&['fragLoadError','levelLoadError'].includes(data.details)){
       try{engine.currentLevel=-1;}catch{}
      }
      return;
     }
     if(data.type===Hls.ErrorTypes.NETWORK_ERROR&&netRetries<1){
      netRetries++;
      try{engine.startLoad();return;}catch{}
     }
     if(data.type===Hls.ErrorTypes.MEDIA_ERROR&&mediaRetries<1){
      mediaRetries++;
      try{engine.recoverMediaError();return;}catch{}
     }
     fallbackNext('Flux indisponible ou incompatible. Essaie un autre serveur.');
    });
    lecteur?.brancher(engine);   // sans ça, le menu qualité et le chip débit n'ont aucun moteur
    engine.loadSource(s.url);engine.attachMedia(v);}
   }catch{fallbackNext('Ce navigateur ne peut pas lire ce flux. Essaie un autre serveur.');}
  }else{v.src=s.url;v.play().catch(()=>{});}
 };
 /* passée au direct, l'iframe remplace la vidéo — mais ses boutons du haut restent vivants */
 const choose=(index:number)=>{const enLecture=!!lecteur;
 const etait=started.value&&enLecture;
  dispose();selected.value=index;started.value=etait;error.value='';
  /* si on écoutait déjà un direct et qu'on passe à un autre direct, on enchaîne sans re-cliquer */
  if(etait&&servers[index]&&direct(servers[index]))void launch();};
 onBeforeUnmount(dispose);
 return()=>{
  const s=servers[selected.value];if(!s)return h('p',{class:'source-warning'},'Aucun lecteur compatible disponible.');
  return[
h('div',{class:'theater-frame-box'},!started.value?h('div',{class:'player-launch-panel'},[h('button',{class:'launch-player',onClick:()=>launch(false)},[h('span','▶'),h('strong','Lancer la lecture')]),h('p',s.name+' · '+s.version)]):direct(s)?null:h('iframe',{key:s.url,src:s.url,title:'Lecteur '+s.name,allow:'autoplay; fullscreen; encrypted-media; picture-in-picture',allowfullscreen:true,referrerpolicy:'strict-origin-when-cross-origin'})),
h('div',{class:'servers-selector-bar','aria-label':'Choisir un serveur'},servers.map((server,i)=>h('button',{class:['server-pill-btn',i===selected.value?'active':''],onClick:()=>choose(i),'aria-pressed':i===selected.value},server.name+(server.version?' · '+server.version:'')))),

   error.value?h('p',{class:'source-warning',role:'status'},error.value):null,
   s.url.startsWith('http:')&&location.protocol==='https:'?h('p',{class:'source-warning'},'Ce serveur HTTP peut être bloqué sur une page HTTPS. Choisis un autre serveur.'):null,
   h('p',{class:'external-reader'},[h('a',{href:s.url,target:'_blank',rel:'noopener noreferrer'},'Ouvrir ce lecteur dans un nouvel onglet ↗')])];
 };
}}).mount(player);
document.querySelectorAll<HTMLImageElement>('.stream-card img,.detail-poster-img,.hero-art').forEach(img=>{const fallback=()=>{img.src='/static/poster-placeholder.svg';img.alt='Affiche indisponible';};img.addEventListener('error',fallback,{once:true});if(img.complete&&!img.naturalWidth)fallback();});

document.querySelectorAll<HTMLButtonElement>('.hero-watchlist-btn').forEach(btn=>{
 let data:any;try{data=JSON.parse(btn.dataset.item||'{}');}catch{return;}
 const item:Saved={slug:data.slug,title:data.title,image:data.image,type:data.type||'movie',source:data.source||'coflix'};
 const update=()=>{const active=read().some(x=>identity(x)===identity(item));btn.replaceChildren();const icon=document.createElement('i');icon.className=active?'fas fa-check':'fas fa-plus';const span=document.createElement('span');span.textContent=active?'Dans ma liste':'Ma Liste';btn.append(icon,' ',span);btn.setAttribute('aria-pressed',String(active));};
 btn.addEventListener('click',()=>{try{const list=read();const active=list.some(x=>identity(x)===identity(item));localStorage.setItem(storageKey,JSON.stringify(active?list.filter(x=>identity(x)!==identity(item)):[item,...list].slice(0,200)));update();}catch{btn.title='Stockage local indisponible';}});update();
});
const synopsis=document.getElementById('synopsis-text'),toggle=document.getElementById('synopsis-toggle');
toggle?.addEventListener('click',()=>{const collapsed=synopsis?.classList.toggle('synopsis-collapsed');toggle.textContent=collapsed?'Lire plus':'Lire moins';toggle.setAttribute('aria-expanded',String(!collapsed));});
document.querySelectorAll<HTMLButtonElement>('[data-target-season]').forEach(btn=>btn.addEventListener('click',()=>{document.querySelectorAll<HTMLElement>('[data-season-pane]').forEach(p=>p.classList.toggle('is-hidden',p.dataset.seasonPane!==btn.dataset.targetSeason));document.querySelectorAll<HTMLButtonElement>('[data-target-season]').forEach(b=>{b.classList.toggle('active',b===btn);b.setAttribute('aria-selected',String(b===btn));});}));

const fullscreen=()=>{toggleFullscreen(document.querySelector<HTMLElement>('.theater-frame-box'),document.querySelector<HTMLVideoElement>('.theater-frame-box video'));};
document.getElementById('player-fullscreen-btn')?.addEventListener('click',fullscreen);
const shareBtn=document.getElementById('player-share-btn');
let shareResetTimer:ReturnType<typeof setTimeout>|null=null;
shareBtn?.addEventListener('click',async()=>{try{if(navigator.share)await navigator.share({title:document.title,url:location.href});else{await navigator.clipboard.writeText(location.href);const orig=shareBtn.innerHTML;shareBtn.innerHTML='<i class="fas fa-check"></i> <span>Lien copié !</span>';if(shareResetTimer)clearTimeout(shareResetTimer);shareResetTimer=setTimeout(()=>{shareBtn.innerHTML=orig;shareResetTimer=null;},2000);}}catch{}});
const ytWatch=document.getElementById('yt-watch'),theaterBtn=document.getElementById('player-theater-btn');
const syncTheater=(on:boolean)=>{if(!ytWatch||!theaterBtn)return;ytWatch.classList.toggle('is-theater',on);theaterBtn.setAttribute('aria-pressed',String(on));theaterBtn.classList.toggle('is-active',on);const lbl=theaterBtn.querySelector('span');if(lbl)lbl.textContent=on?'Vue normale':'Cinéma';};
if(ytWatch&&theaterBtn){try{syncTheater(localStorage.getItem('nokatv.theater')==='1');}catch{}theaterBtn.addEventListener('click',()=>{const next=!ytWatch.classList.contains('is-theater');syncTheater(next);try{localStorage.setItem('nokatv.theater',next?'1':'0');}catch{}});}
const ytDescText=document.getElementById('yt-desc-text'),ytDescToggle=document.getElementById('yt-desc-toggle');
ytDescToggle?.addEventListener('click',()=>{if(!ytDescText)return;const clamped=ytDescText.classList.toggle('is-clamped');ytDescToggle.textContent=clamped?'Lire la suite':'Réduire';ytDescToggle.setAttribute('aria-expanded',String(!clamped));});
const plRail=document.getElementById('playlist-rail'),activeEp=plRail?.querySelector<HTMLElement>('.yt-ep-tile.active,.yt-ep-row.active');
if(plRail&&activeEp){plRail.scrollTop=Math.max(0,activeEp.offsetTop-plRail.clientHeight/2+activeEp.clientHeight/2);}
document.querySelectorAll<HTMLElement>('[data-scroll]').forEach(btn=>btn.addEventListener('click',()=>document.getElementById('playlist-rail')?.scrollBy({left:Number(btn.dataset.scroll)*500,behavior:'smooth'})));
if(player)document.addEventListener('keydown',e=>{if(e.target instanceof HTMLInputElement||e.target instanceof HTMLTextAreaElement||e.ctrlKey||e.metaKey||e.altKey)return;const key=e.key.toLowerCase();if(key==='f'){e.preventDefault();fullscreen();}else if(key==='n'||key==='p')document.querySelector<HTMLAnchorElement>(key==='n'?'[data-next]':'[data-prev]')?.click();});
// Playback history is recorded only when the visitor actually launches a server.
const historyKey='nokatv_watch_history';
if(player)player.addEventListener('click',e=>{if(!(e.target as HTMLElement).closest('.launch-player'))return;try{const item=JSON.parse(player.dataset.item||'{}');if(!item.slug)return;const old=JSON.parse(localStorage.getItem(historyKey)||'[]');localStorage.setItem(historyKey,JSON.stringify([item,...(Array.isArray(old)?old:[]).filter(x=>x.slug!==item.slug)].slice(0,12)));}catch{}});
const historyRail=document.getElementById('continue-watching-rail'),historySection=document.getElementById('continue-watching-section');
if(historyRail&&historySection)try{
 const list=JSON.parse(localStorage.getItem(historyKey)||'[]');
 if(Array.isArray(list))for(const item of list.slice(0,12)){
  if(typeof item.url!=='string'||!/^\/regarder(?:-anime|-drama)?\/[A-Za-z0-9_-]+\/[A-Za-z0-9_-]+(?:\?source=(?:voirdrama|frenchstream))?$/.test(item.url)||typeof item.image!=='string'||!item.image.startsWith('https://'))continue;
  const card=document.createElement('a');card.className='history-card';card.href=item.url;
  const wrap=document.createElement('div');wrap.className='history-thumb-wrap';const img=document.createElement('img');img.src=item.image;img.alt=item.title;wrap.append(img);
  const remove=document.createElement('button');remove.type='button';remove.className='history-remove-btn';remove.setAttribute('aria-label','Retirer '+item.title+' de votre historique');const icon=document.createElement('i');icon.className='fas fa-times';remove.append(icon);
  remove.addEventListener('click',e=>{e.preventDefault();e.stopPropagation();try{const all=JSON.parse(localStorage.getItem(historyKey)||'[]');localStorage.setItem(historyKey,JSON.stringify(all.filter(x=>x.slug!==item.slug)));card.remove();if(!historyRail.children.length)historySection.style.display='none';}catch{}});wrap.append(remove);
  const info=document.createElement('div');info.className='history-info';for(const [cls,text] of [['history-title',item.title],['history-sub',item.episode_title||'Reprendre']]){const p=document.createElement('p');p.className=cls;p.textContent=text;info.append(p);}card.append(wrap,info);historyRail.append(card);
 }if(historyRail.children.length)historySection.style.display='block';
}catch{}
