# Проверка «живого экрана» (кот гуляет, лазер, уходит в меню): python3 studio/tests/roam_check.py — кадры в /tmp/roam
import os, sys
os.environ['WALL_PHOTO']='/tmp/wall.jpg'
sys.argv=['x','/']
src=open('studio/tests/ui_shots.py').read().split("os.makedirs(OUT")[0]
g={'__file__':os.path.abspath('studio/tests/ui_shots.py')}; exec(src,g)
from playwright.sync_api import sync_playwright
errs=[]; out='/tmp/roam'; os.makedirs(out,exist_ok=True)
def st(pg): return pg.evaluate("(()=>{const r=document.getElementById('roam');if(!r)return 'нет кота';const m=r.style.transform.match(/translate3d\\(([-\\d.]+)px, ([-\\d.]+)px/);return r.dataset.act+'/'+r.dataset.pose+' @'+(m?Math.round(+m[1])+','+Math.round(+m[2]):'')+(r.classList.contains('on')?'':' (скрыт)')})()")
def shot(pg,n):
    b=pg.evaluate("(()=>{const r=document.getElementById('roam').getBoundingClientRect();return [r.left,r.top]})()")
    x0=max(0,b[0]-120); y0=max(0,b[1]-140)
    pg.screenshot(path=f'{out}/{n}.png', clip={'x':x0,'y':y0,'width':380,'height':280})
with sync_playwright() as p:
    br=p.chromium.launch(); pg=br.new_page(viewport={'width':1440,'height':900})
    pg.on('pageerror',lambda e: errs.append(str(e)))
    pg.route('http://studio.test/**', g['route'])
    pg.goto('http://studio.test/'); pg.wait_for_timeout(250); print('выход из меню:', st(pg)); shot(pg,'1_enter')
    pg.wait_for_timeout(2500); print('через 2.5 с:', st(pg)); shot(pg,'2_after')
    # лазер: ведём мышь
    for i in range(30):
        pg.mouse.move(700+i*12, 600-i*4); pg.wait_for_timeout(40)
    print('погоня:', st(pg)); shot(pg,'3_chase')
    pg.wait_for_timeout(1500); print('догнал:', st(pg)); shot(pg,'4_catch')
    pg.screenshot(path=f'{out}/full.png')
    # нажать на кота
    pg.mouse.move(300,300)
    b=pg.evaluate("(()=>{const r=document.querySelector('#roam .pose:not([style*=none])');const q=[...document.querySelectorAll('#roam .pose')].find(e=>getComputedStyle(e).display!=='none').getBoundingClientRect();return [q.left+q.width/2,q.top+q.height/2]})()")
    pg.wait_for_timeout(2700)
    b=pg.evaluate("(()=>{const q=[...document.querySelectorAll('#roam .pose')].find(e=>getComputedStyle(e).display!=='none').getBoundingClientRect();return [q.left+q.width/2,q.top+q.height/2]})()")
    pg.mouse.click(b[0],b[1]); pg.wait_for_timeout(250); print('нажал:', st(pg), '| сказал:', pg.evaluate("document.querySelector('.roam-say').textContent")); shot(pg,'5_poke')
    # сон
    pg.evaluate("(()=>{})()")
    # раздел — кот убегает
    pg.click('.side .nav a[data-nav=\"#/stats\"]'); pg.wait_for_timeout(300); print('открыл раздел:', st(pg))
    pg.wait_for_timeout(2500); print('через 2.5 с:', st(pg), '| кот в меню:', pg.evaluate("!document.querySelector('.mascot-spot').classList.contains('away')"))
    pg.screenshot(path=f'{out}/page_blur.png')
    pg.click('.side .nav a[data-nav=\"#/stats\"]'); pg.wait_for_timeout(400); print('снова чистый экран:', st(pg))
    br.close()
print('ошибки JS:', [e for e in errs if 'length' not in e and 'n8n' not in e])
