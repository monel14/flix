<?php
declare(strict_types=1);
final class ApiError extends RuntimeException {
    public function __construct(public readonly int $status) {parent::__construct('API indisponible');}
}
final class Api {
    public function __construct(private string $base, private string $key, private string $cacheDir) {
        if (!filter_var($base, FILTER_VALIDATE_URL) || parse_url($base, PHP_URL_SCHEME) !== 'https' || $key === '') throw new ApiError(503);
    }
    public function get(string $path, array $params = [], int $ttl = 120): array {
        // Chemins exclusivement construits côté serveur, jamais une URL utilisateur.
        ksort($params);
        $url = rtrim($this->base,'/').'/api/v1/'.$path.($params ? '?'.http_build_query($params) : '');
        $file = $this->cacheDir.'/'.hash('sha256', $this->base.'|'.hash('sha256',$this->key).'|'.$url).'.json';
        if (is_file($file) && filemtime($file) > time()-$ttl) {
            $data = json_decode((string)file_get_contents($file),true);
            if (is_array($data)) return $data;
        }
        $curl = curl_init($url);
        curl_setopt_array($curl,[CURLOPT_RETURNTRANSFER=>true,CURLOPT_CONNECTTIMEOUT=>5,CURLOPT_TIMEOUT=>25,
            CURLOPT_FOLLOWLOCATION=>false,CURLOPT_PROTOCOLS=>CURLPROTO_HTTPS,
            CURLOPT_USERAGENT=>'NokaTV-PHP/0.1',CURLOPT_HTTPHEADER=>['Accept: application/json','X-API-Key: '.$this->key]]);
        $body=curl_exec($curl);$status=(int)curl_getinfo($curl,CURLINFO_RESPONSE_CODE);
        $errno=curl_errno($curl);$duration=(float)curl_getinfo($curl,CURLINFO_TOTAL_TIME);curl_close($curl);
        if($body===false || $status!==200)error_log(sprintf('NokaTV API failure endpoint=%s status=%d curl_errno=%d duration=%.3f',explode('?', $path,2)[0],$status,$errno,$duration));
        if ($body === false || $status !== 200) throw new ApiError(in_array($status,[404,429],true) ? $status : 503);
        $data=json_decode($body,true);
        if (!is_array($data)) throw new ApiError(503);
        if (!is_dir($this->cacheDir)) @mkdir($this->cacheDir,0700,true);
        if (is_writable($this->cacheDir)) {
            $tmp=tempnam($this->cacheDir,'tmp-');
            if ($tmp !== false) {file_put_contents($tmp,json_encode($data,JSON_UNESCAPED_UNICODE),LOCK_EX);rename($tmp,$file);}
            // Nettoyage opportuniste, pas de cron requis. Cap ~20 Mo ; maximum 300 entrées.
            $files=glob($this->cacheDir.'/*.json') ?: [];
            usort($files,fn($a,$b)=>filemtime($b)<=>filemtime($a));$size=0;
            foreach($files as $i=>$f){$size+=filesize($f);if($i>=300 || $size>20*1024*1024 || filemtime($f)<time()-3600) @unlink($f);}
        }
        return $data;
    }
}
