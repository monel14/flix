import {createApp,h,ref,onMounted,onBeforeUnmount,nextTick} from 'vue';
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
const player=document.querySelector<HTMLElement>('#video-player');
if(player)createApp({setup(){
 let servers:Server[]=[];try{servers=JSON.parse(player.dataset.config||'[]').filter((s:Server)=>{try{const u=new URL(s.url,location.href);const sameOrigin=u.origin===location.origin;/* Notre proxy HLS est une source légitime : il sert le flux depuis notre domaine pour fournir le bon Referer au CDN. */const isProxy=u.pathname.startsWith('/hls/');return ['http:','https:'].includes(u.protocol)&&(!sameOrigin||isProxy);}catch{return false;}});}catch{}
 const selected=ref(0),started=ref(false),error=ref(''),video=ref<HTMLVideoElement>();let engine:any,run=0;
 const dispose=()=>{run++;engine?.destroy();engine=null;if(video.value){video.value.pause();video.value.removeAttribute('src');video.value.load();}};
 const direct=(s:Server)=>/\.(m3u8|mp4|webm)(?:[?#]|$)/i.test(s.url)||['hls','m3u8','mp4','video','direct'].includes(s.type.toLowerCase());
 const fallbackNext=(msg:string)=>{
  if(selected.value+1<servers.length){
   dispose();
   selected.value+=1;
   error.value='';
   const next=servers[selected.value];
   if(next&&direct(next))void launch();
   else started.value=true;
  }else error.value=msg;
 };
 const launch=async()=>{dispose();const generation=run;started.value=true;error.value='';await nextTick();const s=servers[selected.value];if(!s||!direct(s)||!video.value)return;
  const v=video.value;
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
    engine.on(Hls.Events.MANIFEST_PARSED,()=>{if(generation===run)v.play().catch(()=>{});});
    engine.on(Hls.Events.ERROR,(_:any,data:any)=>{
     if(generation!==run||!data?.fatal)return;
     fallbackNext('Flux indisponible ou incompatible. Essaie un autre serveur.');
    });
    engine.loadSource(s.url);engine.attachMedia(v);}
   }catch{fallbackNext('Ce navigateur ne peut pas lire ce flux. Essaie un autre serveur.');}
  }else{v.src=s.url;v.play().catch(()=>{});}
 };
 const choose=(index:number)=>{dispose();selected.value=index;started.value=false;error.value='';};
 onBeforeUnmount(dispose);
 return()=>{
  const s=servers[selected.value];if(!s)return h('p',{class:'source-warning'},'Aucun lecteur compatible disponible.');
  return[h('div',{class:'servers-selector-bar','aria-label':'Choisir un serveur'},servers.map((server,i)=>h('button',{class:['server-pill-btn',i===selected.value?'active':''],onClick:()=>choose(i),'aria-pressed':i===selected.value},server.name+(server.version?' · '+server.version:'')))),
h('div',{class:'theater-frame-box'},!started.value?h('div',{class:'player-launch-panel'},[h('button',{class:'launch-player',onClick:launch},[h('span','▶'),h('strong','Lancer la lecture')]),h('p',s.name+' · '+s.version)]):direct(s)?h('video',{ref:video,controls:true,preload:'none',playsinline:true,onError:()=>{if(started.value)fallbackNext('Impossible de charger ce média. Essaie un autre serveur.');}}):h('iframe',{key:s.url,src:s.url,title:'Lecteur '+s.name,allow:'autoplay; fullscreen; encrypted-media; picture-in-picture',allowfullscreen:true,referrerpolicy:'strict-origin-when-cross-origin'})),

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

const fullscreen=()=>{const el=document.querySelector<HTMLElement>('.theater-frame-box');if(document.fullscreenElement)document.exitFullscreen?.();else el?.requestFullscreen?.();};
document.getElementById('player-fullscreen-btn')?.addEventListener('click',fullscreen);
document.getElementById('player-share-btn')?.addEventListener('click',async()=>{try{if(navigator.share)await navigator.share({title:document.title,url:location.href});else {await navigator.clipboard.writeText(location.href);const b=document.getElementById('player-share-btn');if(b)b.textContent='Lien copié';}}catch{}});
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
