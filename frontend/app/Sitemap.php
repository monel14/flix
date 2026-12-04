<?php
declare(strict_types=1);
function serveSitemap(string $path,array $match, callable $env,string $root): void {
    $base=rtrim($env('APP_URL','https://nokatv.xyz'),'/');
    $api=new Api($env('NOKATV_API_BASE_URL'),$env('NOKATV_API_KEY'),$root.'/storage/cache');
    $snapshot=$root.'/storage/sitemap-inventory.json';
    try {
        $data=$api->get('sitemap-inventory',[],300);
        if(!isset($data['categories']) || !is_array($data['categories']))throw new RuntimeException();
        if(!is_dir(dirname($snapshot)))mkdir(dirname($snapshot),0700,true);
        $tmp=tempnam(dirname($snapshot),'sitemap-');
        if($tmp!==false){file_put_contents($tmp,json_encode($data),LOCK_EX);rename($tmp,$snapshot);}
    }catch(Throwable $e){
        $data=is_file($snapshot)?json_decode((string)file_get_contents($snapshot),true):null;
        if(!is_array($data)){http_response_code(503);header('Retry-After: 300');return;}
    }
    $categories=$data['categories'];
    $static=['movie'=>['/','/films','/mentions-legales','/contact','/dmca'],'series'=>['/series'],'anime'=>['/animes'],'drama'=>['/dramas']];
    foreach($static as $kind=>$paths){
        $safe=array_filter($categories[$kind]??[],fn($p)=>is_string($p)&&preg_match('~^/(film|anime|drama)/[A-Za-z0-9_-]{1,200}(?:\\?source=(?:voirdrama|frenchstream))?$~D',$p));
        $categories[$kind]=array_chunk(array_values(array_unique(array_merge($paths,$safe))),10000);
    }
    $esc=fn($s)=>htmlspecialchars($s,ENT_XML1|ENT_QUOTES,'UTF-8');
    $isIndex=$path==='/sitemap.xml';
    if(!$isIndex && !isset($categories[$match[1]][(int)$match[2]-1])){http_response_code(404);return;}
    header_remove('X-Robots-Tag');header('Content-Type: application/xml; charset=utf-8');header('Cache-Control: public, max-age=300');
    echo '<?xml version="1.0" encoding="UTF-8"?>'."\n";
    if($isIndex){
        echo '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">';
        foreach($categories as $kind=>$chunks)foreach($chunks as $i=>$_)echo '<sitemap><loc>'.$esc($base.'/sitemap-'.$kind.'-'.($i+1).'.xml').'</loc></sitemap>';
        echo '</sitemapindex>';
    }else{
        echo '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">';
        foreach($categories[$match[1]][(int)$match[2]-1] as $p)echo '<url><loc>'.$esc($base.$p).'</loc></url>';
        echo '</urlset>';
    }
}
