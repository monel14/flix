<?php
declare(strict_types=1);
// Limite simple au relais de recherche : quota global + par adresse TCP.
// Ne fait pas confiance aux en-têtes X-Forwarded-For fournis par le client.
function searchAllowed(string $dir): bool {
    if(!is_dir($dir)) @mkdir($dir,0700,true);
    $fp=@fopen($dir.'/search-rate.lock','c+');
    if(!$fp || !flock($fp,LOCK_EX))return false;
    $now=time();$state=json_decode(stream_get_contents($fp),true) ?: [];
    $key=hash('sha256',$_SERVER['REMOTE_ADDR']??'unknown');
    foreach($state as $id=>$times) {$state[$id]=array_values(array_filter($times,fn($t)=>is_int($t)&&$t>$now-60));if(!$state[$id])unset($state[$id]);}
    $global=$state['global']??[];$local=$state[$key]??[];
    $ok=count($global)<60 && count($local)<20;
    if($ok){$global[]=$now;$local[]=$now;$state['global']=$global;$state[$key]=$local;}
    ftruncate($fp,0);rewind($fp);fwrite($fp,json_encode($state));flock($fp,LOCK_UN);fclose($fp);return $ok;
}
