"""Recette de navigation ; iframe simulé explicitement, pas une preuve de lecture média."""
import json,os
from pathlib import Path
from playwright.sync_api import sync_playwright

base=os.getenv('FRONTEND_TEST_URL','http://127.0.0.1:8080').rstrip('/')
output=Path(os.getenv('FRONTEND_TEST_OUTPUT',str(Path(__file__).resolve().parents[1]/'test-results')))
output.mkdir(exist_ok=True,parents=True)
checks=[]
with sync_playwright() as p:
    browser=p.chromium.launch(args=['--no-sandbox'])
    page=browser.new_page(viewport={'width':1440,'height':1000})
    errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    def visit(path,status=200):
        r=page.goto(base+path,wait_until='networkidle',timeout=65000)
        assert r and r.status==status,(path,r.status if r else None)
        checks.append({'path':path,'status':r.status})
    visit('/')
    assert page.locator('.content-section').count()==7
    assert page.locator('.hero-slider-section h1').count()==1
    for a in page.locator('.main-nav a').all():assert a.get_attribute('href').startswith('/')
    page.screenshot(path=str(output/'accueil-desktop.png'),full_page=True)
    detail_urls=[];player_urls=[]
    for listing in ['/films','/series','/dramas','/animes']:
        visit(listing)
        cards=page.locator('a.stream-card');assert cards.count()>0
        initial=cards.all_text_contents();detail=cards.first.get_attribute('href');detail_urls.append(detail)
        next_url=page.locator('.pagination-container a').last.get_attribute('href');visit(next_url)
        assert page.locator('a.stream-card').all_text_contents()!=initial
        visit(detail)
        assert page.locator('.detail-main-title').count()==1
        page.wait_for_selector('#save-button button');page.locator('#save-button button').click()
        assert 'Dans ma liste' in page.locator('#save-button').inner_text()
        link=page.locator('.detail-poster-column a.btn-cta--primary').first.get_attribute('href');player_urls.append(link)
        visit(link)
        page.wait_for_selector('.launch-player:not([disabled])')
        assert page.locator('.server-pill-btn').count()>0
    visit('/ma-liste');page.wait_for_selector('.saved-card');assert page.locator('.saved-card').count()==4
    page.locator('.remove-saved').first.click();assert page.locator('.saved-card').count()==3
    visit('/recherche');assert page.locator('#page-query').count()==1
    page.locator('#live-query').fill('harry');page.wait_for_selector('.dd-item',timeout=45000)
    assert page.locator('.dd-item').count()>0
    assert page.locator('.suggestion-kind').count()>0
    visit('/recherche?q=harry&type=all');assert page.locator('.stream-card').count()>0
    visit('/films?genre=action&version=vf');assert page.locator('.stream-card').count()>0
    visit('/dramas?source=frenchstream');assert page.locator('.stream-card').first.get_attribute('href').endswith('source=frenchstream')
    for legal in ['/contact','/dmca','/mentions-legales']:visit(legal)
    # Vérifie l'intégration iframe avec un document neutre, pas les vidéos tierces.
    def iframe_stub(route):
        if route.request.is_navigation_request() and route.request.frame.parent_frame:
            route.fulfill(status=200,content_type='text/html',body='<p>Lecteur simulé pour test de l’interface</p>')
        else:route.continue_()
    page.route('**/*',iframe_stub)
    visit(player_urls[0]);page.locator('.launch-player').click();page.wait_for_selector('#video-player iframe')
    frame=page.locator('#video-player iframe')
    assert frame.get_attribute('sandbox') is None
    assert frame.get_attribute('src').startswith(('https://','http://'))
    if page.locator('.server-pill-btn').count()>1:
        page.locator('.server-pill-btn').nth(1).click();assert page.locator('#video-player iframe').count()==0
        assert page.locator('.launch-player').count()==1
    page.screenshot(path=str(output/'lecteur-desktop.png'),full_page=True)
    page.unroute('**/*',iframe_stub)
    page.set_viewport_size({'width':390,'height':844})
    for path in ['/', '/films',detail_urls[0],player_urls[0]]:
        visit(path);assert page.evaluate('document.documentElement.scrollWidth')==390,path
        if path=='/':page.screenshot(path=str(output/'accueil-mobile.png'),full_page=True)
    for path in ['/films?genre=invalid','/animes?page[]=2','/dramas?source=frenchstream&genre=action']:visit(path,422)
    assert not errors,errors
    browser.close()
report={'checks':checks,'count':len(checks),'javascript_errors':errors,'mobile_width':390,'player_test':'interface, iframe simulé, changement de serveur ; média non validé'}
(output/'browser-results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
print(json.dumps(report,ensure_ascii=False,indent=2))
