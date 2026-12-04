<?php
declare(strict_types=1);
function detailLink(array $item): string {
    $prefix=match($item['type']??'anime') {'movie','series'=>'/film/','drama'=>'/drama/',default=>'/anime/'};
    $url=$prefix.rawurlencode($item['slug']);
    if(($item['type']??'')==='drama' && in_array($item['source']??'', ['frenchstream','voirdrama'], true)) $url.='?'.http_build_query(['source'=>$item['source']]);
    return $url;
}
function playbackLink(array $item,string $episode): string {
    $prefix=match($item['type']??'anime') {'movie','series'=>'/regarder/','drama'=>'/regarder-drama/',default=>'/regarder-anime/'};
    $url=$prefix.rawurlencode($item['slug']).'/'.(in_array($item['type']??'', ['movie','series'],true)?'ep-':'').rawurlencode($episode);
    if(($item['type']??'')==='drama' && in_array($item['source']??'', ['frenchstream','voirdrama'],true))$url.='?'.http_build_query(['source'=>$item['source']]);
    return $url;
}
function loadTitle(Api $api,string $kind,string $slug,string $source='auto'): array {
    $params=$kind==='drama' && $source!=='auto'?['source'=>$source]:[];
    try {return $api->get('titles/'.$kind.'/'.rawurlencode($slug),$params,300);}
    catch(ApiError $e){
        if($e->status!==404 || !in_array($kind,['movie','series'],true))throw $e;
        // Préserve les URLs historiques /film/ partagées par films et séries.
        $other=$kind==='movie'?'series':'movie';
        return $api->get('titles/'.$other.'/'.rawurlencode($slug),[],300);
    }
}
