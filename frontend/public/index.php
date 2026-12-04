<?php
declare(strict_types=1);
ini_set('display_errors','0');
$root=is_dir(__DIR__.'/_nokatv') ? __DIR__.'/_nokatv' : dirname(__DIR__);
require $root.'/vendor/autoload.php';
require $root.'/app/Api.php';
require $root.'/app/SearchLimit.php';
require $root.'/app/Links.php';
Dotenv\Dotenv::createImmutable($root)->safeLoad();
$local=is_file($root.'/config.local.php') ? require $root.'/config.local.php' : [];
$env=fn(string $name,string $fallback='') => (string)($local[$name] ?? $_ENV[$name] ?? getenv($name) ?: $fallback);
$path=rawurldecode(parse_url($_SERVER['REQUEST_URI'],PHP_URL_PATH) ?: '/');
$isRelay=$path==='/backend/search';
header('X-Content-Type-Options: nosniff');header('Referrer-Policy: strict-origin-when-cross-origin');
$indexable=in_array($path,['/','/films','/series','/mentions-legales','/contact','/dmca'],true) || (bool)preg_match('~^/(film|serie)/([A-Za-z0-9_-]{1,200})$~D',$path);
header('Cache-Control: private, no-store');header('X-Robots-Tag: '.($indexable?'index, follow':'noindex, nofollow'));
if(!in_array($_SERVER['REQUEST_METHOD'],['GET','HEAD'],true)){http_response_code(405);header('Allow: GET, HEAD');exit;}
$twig=new Twig\Environment(new Twig\Loader\FilesystemLoader($root.'/templates'),['autoescape'=>'html','strict_variables'=>false]);
$twig->addFunction(new Twig\TwigFunction('detail_link','detailLink'));
$twig->addFunction(new Twig\TwigFunction('playback_link','playbackLink'));
$twig->addGlobal('asset_version',substr(hash_file('sha256',__DIR__.'/assets/app.js') ?: 'dev',0,12));
$twig->addFilter(new Twig\TwigFilter('groupby',function($items,$key){$out=[];foreach($items??[] as $item){$out[$item[$key]??1][]=$item;}return $out;}));
$twig->addGlobal('indexable',$indexable);$twig->addGlobal('query',[]);$twig->addGlobal('path',$path);
$twig->addGlobal('contact_email',$env('CONTACT_EMAIL','contact@nokatv.xyz'));
$render=function(string $template,array $data=[])use($twig){if(http_response_code()>=400){$data['indexable']=false;header('X-Robots-Tag: noindex, nofollow');}echo $twig->render($template,$data);};
$param=function(string $name,string $default=''):string {if(isset($_GET[$name])&&!is_string($_GET[$name]))throw new InvalidArgumentException();return (string)($_GET[$name]??$default);};
$sections=['/films'=>['movie','movies','Films'],'/series'=>['series','series','Séries'],'/animes'=>['anime','animes','Animés'],'/dramas'=>['drama','dramas','K-Dramas']];
try{
    if(in_array($path,['/contact','/dmca','/mentions-legales'],true)){$template=substr($path,1);$render($template.'.twig',['title'=>match($path){'/contact'=>'Contact','/dmca'=>'Droits d’auteur et retrait',default=>'Mentions légales'}]);exit;}
    if($path==='/ma-liste'){$render('saved.twig',['title'=>'Ma liste']);exit;}
    $isDetail=preg_match('~^/(anime|drama|film|serie)/([A-Za-z0-9_-]{1,200})$~D',$path,$detailMatch);
    $isPlayer=preg_match('~^/(regarder-anime|regarder-drama|regarder)/([A-Za-z0-9_-]{1,200})/([A-Za-z0-9_-]{1,220})$~D',$path,$playerMatch);
    if($path==='/sitemap.xml'){
        $baseUrl=rtrim($env('APP_URL','https://nokatv.xyz'),'/');
        $entries=[['/', '1.0'], ['/films', '0.8'], ['/series', '0.8']];
        $seen=['/'=>true,'/films'=>true,'/series'=>true,'/mentions-legales'=>true,'/contact'=>true,'/dmca'=>true];
        try{
            $api=new Api($env('NOKATV_API_BASE_URL'),$env('NOKATV_API_KEY'),$root.'/storage/cache');
            $maxPages=max(1,min(10,(int)$env('SITEMAP_MAX_PAGES','2')));
            foreach(['movies','series'] as $ep){
                for($p=1;$p<=$maxPages;$p++){
                    $res=$api->get($ep,['page'=>$p],3600);
                    foreach($res['items']??[] as $it){
                        if(!is_array($it)||empty($it['slug']))continue;
                        $locPath=detailLink($it);
                        if(!isset($seen[$locPath])){$seen[$locPath]=true;$entries[]=[$locPath,'0.7'];}
                    }
                    if(empty($res['pagination']['has_next']))break;
                }
            }
        }catch(Throwable){}
        foreach(['/mentions-legales','/contact','/dmca'] as $lp){$entries[]=[$lp,'0.3'];}
        header_remove('X-Robots-Tag');
        header('Content-Type: application/xml; charset=utf-8');
        header('Cache-Control: public, max-age=3600');
        echo "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n<urlset xmlns=\"http://www.sitemaps.org/schemas/sitemap/0.9\">\n";
        foreach($entries as [$u,$prio]){echo '  <url><loc>'.htmlspecialchars($baseUrl.$u,ENT_XML1|ENT_QUOTES,'UTF-8')."</loc><priority>{$prio}</priority></url>\n";}
        echo "</urlset>\n";
        exit;
    }
    if(!isset($sections[$path]) && !in_array($path,['/','/recherche','/backend/search'],true) && !$isDetail && !$isPlayer){http_response_code(404);$render('error.twig',['title'=>'Page introuvable','message'=>'Cette page n’existe pas.']);exit;}
    $api=new Api($env('NOKATV_API_BASE_URL'),$env('NOKATV_API_KEY'),$root.'/storage/cache');
    if($path==='/'){
        $top=$param('top','day');if(!in_array($top,['day','week','month'],true))throw new InvalidArgumentException();
        $data=$api->get('home',['top'=>$top]);
        $render('home.twig',['title'=>'Accueil','sections'=>$data['sections']??[],'warnings'=>$data['warnings']??[],'top'=>$top]);exit;
    }
    if($isDetail || $isPlayer){
        $match=$isPlayer?$playerMatch:$detailMatch;$slug=$match[2];
        $kind=match($match[1]){'anime','regarder-anime'=>'anime','drama','regarder-drama'=>'drama','serie'=>'series',default=>preg_match('~saison[- ]?\d+~i',$slug)?'series':'movie'};
        $source=$param('source','auto');if(!in_array($source,['auto','voirdrama','frenchstream'],true) || ($kind!=='drama'&&$source!=='auto'))throw new InvalidArgumentException();
        $item=loadTitle($api,$kind,$slug,$source);$kind=$item['type'];
        $back=match($kind){'movie'=>'/films','series'=>'/series','drama'=>'/dramas',default=>'/animes'};
        if(!$isPlayer){$render(in_array($kind,['anime','drama'],true)?$kind.'_detail.twig':'detail.twig',['title'=>$item['title'],'item'=>$item,'back'=>$back]);exit;}
        $episode=$match[1]==='regarder'?preg_replace('/^ep-/', '', $match[3]):$match[3];$params=$kind==='drama'?['source'=>$item['source']]:[];
        $play=$api->get('playback/'.$kind.'/'.rawurlencode($slug).'/'.rawurlencode($episode),$params,60);
        // Validation supplémentaire avant de construire un iframe ou une vidéo.
        $play['servers']=array_values(array_filter($play['servers']??[],fn($s)=>is_array($s)&&isset($s['url'])&&filter_var($s['url'],FILTER_VALIDATE_URL)&&in_array(parse_url($s['url'],PHP_URL_SCHEME),['https','http'],true)));
        if(!$play['servers'])throw new ApiError(404);
        $current=null;foreach($item['episodes']??[] as $e){if((string)$e['id']===$episode){$current=$e;break;}}
        $render('player.twig',['title'=>$item['title'].($current?' — '.$current['title']:''),'item'=>$item,'play'=>$play,'episode'=>$current,'back'=>$back]);exit;
    }
    $pageString=$param('page','1');if(!ctype_digit($pageString)||(int)$pageString<1||(int)$pageString>1000)throw new InvalidArgumentException();$page=(int)$pageString;
    if($isRelay || $path==='/recherche'){
        $q=trim($param('q'));$type=$param('type','all');
        if(!in_array($type,['all','movie','series','anime','drama'],true))throw new InvalidArgumentException();
        if($q===''&&!$isRelay){$render('search.twig',['title'=>'Recherche','type'=>$type]);exit;}
        if(mb_strlen($q)<2||mb_strlen($q)>120||$page>100)throw new InvalidArgumentException();
        if(!searchAllowed($root.'/storage/cache')){http_response_code(429);header('Retry-After: 60');if($isRelay){header('Content-Type: application/json');echo '{"error":"rate_limited"}';}else{$render('error.twig',['title'=>'Trop de recherches','message'=>'Patiente une minute avant de réessayer.']);}exit;}
        $data=$api->get('search',['q'=>$q,'page'=>$page,'type'=>$type]);
        if($isRelay){foreach($data['items'] as &$i){$i['href']=detailLink($i);}unset($i);header('Content-Type: application/json; charset=utf-8');echo json_encode($data,JSON_UNESCAPED_UNICODE|JSON_HEX_TAG);exit;}
        $title='Résultats pour « '.$q.' »';$query=['q'=>$q,'type'=>$type];$genres=[];$kind='all';
    }else{
        [$kind,$endpoint,$label]=$sections[$path];$q='';$type='all';
        $genres=$api->get('genres',['type'=>$kind],1800)['items']??[];
        $genre=$param('genre');$sort=$param('sort','latest');$version=$param('version','all');$source=$param('source','all');
        if(!in_array($sort,['latest','az'],true)||!in_array($version,['all','vf','vostfr'],true)||($genre!==''&&!in_array($genre,array_column($genres,'slug'),true)))throw new InvalidArgumentException();
        if(in_array($kind,['movie','series'],true)&&$sort!=='latest')throw new InvalidArgumentException();
        if(!in_array($source,['all','voirdrama','frenchstream'],true)||($kind!=='drama'&&$source!=='all'))throw new InvalidArgumentException();
        if($source==='frenchstream'&&($genre!==''||$version==='vf'))throw new InvalidArgumentException();
        $query=['version'=>$version];if($genre!=='')$query['genre']=$genre;
        if(in_array($kind,['anime','drama'],true))$query['sort']=$sort;
        if($kind==='drama')$query['source']=$source;
        $data=$api->get($endpoint,array_merge($query,['page'=>$page]));
        $title=$label;
    }
    $url=fn(int $p)=>$path.'?'.http_build_query(array_merge($query,['page'=>$p]));
    $render($path==='/recherche'?'search_results.twig':'catalog.twig',['title'=>$title,'items'=>$data['items']??[],'pagination'=>$data['pagination']??[],
        'warnings'=>$data['warnings']??[],'page'=>$page,'query'=>$query,'genres'=>$genres,'q'=>$q,'type'=>$type,'kind'=>$kind,'base_path'=>$path,'is_search'=>$path==='/recherche',
        'previous'=>$page>1?$url($page-1):null,'next'=>!empty($data['pagination']['has_next'])?$url($page+1):null]);
}catch(InvalidArgumentException $e){http_response_code(422);if($isRelay){header('Content-Type: application/json');echo '{"error":"invalid_parameters"}';}else{$render('error.twig',['title'=>'Paramètres invalides','message'=>'Vérifie les filtres ou saisis entre 2 et 120 caractères.']);}
}catch(Throwable $e){$status=$e instanceof ApiError?$e->status:503;http_response_code($status);if($isRelay){header('Content-Type: application/json');echo '{"error":"service_unavailable"}';}else{$render('error.twig',['title'=>$status===404?'Contenu indisponible':'Service momentanément indisponible','message'=>$status===404?'Cette fiche ou cet épisode n’est pas disponible.':'Impossible de récupérer les données. Réessaie dans quelques instants.']);}}
