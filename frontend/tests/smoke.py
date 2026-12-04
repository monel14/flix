"""Recette HTTP sur le serveur de développement déjà démarré ; source réelle."""
import json, os
from pathlib import Path
import requests
from bs4 import BeautifulSoup
base=os.getenv('FRONTEND_TEST_URL','http://127.0.0.1:8080')
results=[]
def get(path,status=200):
    r=requests.get(base+path,timeout=50)
    assert r.status_code==status,(path,r.status_code)
    results.append({'path':path,'status':r.status_code})
    return r
r=get('/animes');s=BeautifulSoup(r.text,'html.parser');links=[a['href'] for a in s.select('a.stream-card')];assert len(links)>0
assert 'NOKATV_API_KEY' not in r.text and 'X-API-Key' not in r.text
s2=BeautifulSoup(get('/animes?page=2').text,'html.parser');assert links != [a['href'] for a in s2.select('a.stream-card')]
assert BeautifulSoup(get('/animes?genre=action').text,'html.parser').select('a.stream-card')
assert BeautifulSoup(get('/animes?sort=az').text,'html.parser').select('a.stream-card')
assert BeautifulSoup(get('/recherche?q=naruto').text,'html.parser').select('a.stream-card')
assert get('/backend/search?q=naruto').json()['items']
assert BeautifulSoup(get(links[0]).text,'html.parser').select_one('h1')
get('/ma-liste')
for path in ['/.env','/composer.json','/app/Api.php','/storage/cache','/vendor/autoload.php','/unknown']:
    get(path,404)
for path in ['/animes?page=0','/animes?genre=invalid','/animes?sort=bad','/backend/search?q=x','/animes?page[]=2']:
    get(path,422)
assert requests.post(base+'/animes',timeout=10).status_code==405
# Aucun secret de la configuration locale dans les pages ou fichiers publics.
env=(Path(__file__).resolve().parents[1]/'.env').read_text()
key=next(line.split('=',1)[1] for line in env.splitlines() if line.startswith('NOKATV_API_KEY='))
assert key not in r.text
for file in (Path(__file__).resolve().parents[1]/'public').rglob('*'):
    if file.is_file(): assert key.encode() not in file.read_bytes(),file
print(json.dumps({'passed':len(results)+2,'checks':results},ensure_ascii=False,indent=2))
