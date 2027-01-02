# Живые экраны Студии для вставок «Автоматизации» (02.01.2027, задача 102): worker/avto/ekrany/*.webp + ekrany.json (где на экране кнопка, список, число).
# Снимаются со страниц studio/web на придуманном состоянии «ролик готов / собирается / вышел»: темы — из studio/app/avto_data, числа расходов и статистики —
# настоящие за декабрь 2026 (fixtures/avto/*.json), ни адресов, ни почт, ни остатка на счету. Вид Студии поменялся — запустить ещё раз и посмотреть глазами:
#   CHROME=/путь/chrome PGHOST=/tmp python3 studio/tests/avto_ekrany.py [имя …]
# «prevyu» — картинки вставок для вкладки «Вставки» (studio/web/avto/*.webp): запускать после съёмки экранов и когда база вставок поменялась.
import datetime
import json
import os
import re
import sys

from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
WEB, OUT, FIX = os.path.join(ROOT, 'studio', 'web'), os.path.join(ROOT, 'worker', 'avto', 'ekrany'), os.path.join(HERE, 'fixtures', 'avto')
sys.path.insert(0, os.path.join(ROOT, 'studio'))
os.environ.setdefault('PGHOST', '/tmp')
from app import avto  # noqa: E402

D = avto._data
NOW = datetime.datetime(2027, 1, 2, 15, 38, tzinfo=datetime.timezone(datetime.timedelta(hours=2)))
TO = ['YouTube', 'Facebook', 'Threads', 'Instagram', 'Telegram']
T0 = D('topics')['items'][0]
ago = lambda m: (NOW - datetime.timedelta(minutes=m)).isoformat()  # noqa: E731


def topics():
    return [{'id': t['id'], 'group': t['group'], 'title': t['title'], 'why': t['why'], 'shoot': t['shoot'], 'hook': t['hook'], 'cta': t['cta'], 'status': 'shot' if t is T0 else 'new', 'ep': None,
             'secs': avto.secs(t), 'words': 90, 'inserts': len(t['inserts']), 'format': t.get('format') or 'vertical', 'src': 'code'} for t in [T0] + D('topics')['items'][1:]]


def view(eps, hot=True):
    h = [('threads:1', 'threads', 'Марина', 'О, нужная штука. Можно приобрести?', 130, 'price'), ('threads:2', 'threads', 'Олег', 'Мне тоже такое сделаете?', 190, 'want'), ('facebook:3', 'facebook', 'Ирина', 'А как ты это подключил? Расскажи', 320, 'how')]
    return {'on': True, 'ready': True, 'folder_url': '#', 'folder': {}, 'episodes': eps, 'to': TO, 'yt_private': False, 'topics': topics(), 'groups': D('topics')['groups'], 'posts': D('posts')['items'], 'asked': [], 'clips': [], 'base': [],
            'hot': {'items': [{'key': k, 'platform': p, 'author': a, 'text': t, 'at': ago(m), 'title': T0['title'], 'answer': avto.ANSWERS[w], 'url': '#', 'can': True} for k, p, a, t, m, w in h] if hot else [], 'all': 3}}


def ep(**k):
    return dict({'id': 'auto-demo', 'title': T0['title'], 'status': 'preview_ready', 'created_at': ago(6), 'preview_url': '/demo.mp4', 'cover_url': '/demo.jpg', 'step': 'ready', 'step_t': '', 'fail': '', 'duration': 41.2, 'phones': 2, 'inserts': [1] * 4,
                 'by': 'script', 'format': 'vertical', 'cut_s': 6.1, 'retakes': 2, 'note': '', 'stop': [], 'topic': T0['id'], 'one': False, 'files': 2, 'links': [], 'tidy': False}, **k)


def live(pct, label, n):
    st = ['Запись получена', 'Скачиваю с Диска и слушаю', 'Подбираю вставки', 'Монтаж', 'Готово']
    return {'items': [{'id': 'auto-demo', 'title': T0['title'], 'dir': avto.DIR, 'dir_name': 'Автоматизация', 'color': '', 'format': 'vertical', 'since': ago(3), 'kind': 'rec', 'state': 'run', 'head': label, 'pct': pct, 'eta': 90, 'err': None, 'warn': [], 'acts': [],
                       'note': '', 'stages': [{'k': 'k%d' % i, 't': t, 'st': 'done' if i < n else 'run' if i == n else 'wait', **({'label': label, 'pct': pct} if i == n else {}), **({'at': ago(3), 'note': 'два телефона'} if not i else {})} for i, t in enumerate(st)]}],
            'poll': 30, 'now': NOW.isoformat(), 'worker': {'ok': True, 'busy': True, 'queued': 0, 'progress': True}}


def fx(n):
    with open(os.path.join(FIX, n + '.json'), encoding='utf-8') as f:
        return json.load(f)


def texts():
    p = avto.pub(T0['pub'], T0['cta'])
    j = lambda k: ' '.join(p[k]['hashtags'])  # noqa: E731
    return {'id': 'auto-demo', 'title': p['youtube']['title'], 'youtube': p['youtube']['description'], 'youtube_tags': j('youtube'), 'facebook': p['facebook']['text'], 'facebook_tags': j('facebook'), 'threads': p['threads'][0],
            'instagram': p['instagram']['text'], 'instagram_tags': j('instagram'), 'telegram': p['telegram']['text']}


def doc():
    avto.topic = lambda tid, ws='main': T0
    avto.cfg = lambda ws='main': dict(avto.CFG)
    return dict(avto.prompter_doc(T0['id']), folder='')


def sources():
    """66 источников — столько их у новостей на 02.01.2027: названия только у сайтов, каналы ниже кадра — числом."""
    roles = [{'key': k, 'label': a, 'hint': b} for k, a, b in (('official', 'Первоисточники', 'официальные заявления: считаются подтверждённым фактом'), ('ua_media', 'Украинские СМИ', 'новостные ленты: факт — когда его подтверждают два источника'),
                                                              ('world', 'Мир и США', 'мировые и американские издания'), ('signal', 'Telegram и YouTube', 'каналы: только сигнал, факт ищем в других местах'))]
    names = [('official', 'Белый дом', 'whitehouse.gov', 1, 25), ('official', 'ISW', 'understandingwar.org', 1, 11), ('ua_media', 'Українська правда', 'pravda.com.ua', 56, 463), ('ua_media', 'Укрінформ', 'ukrinform.ua', 124, 1117), ('ua_media', 'РБК-Україна', 'rbc.ua', 22, 186),
             ('ua_media', 'Інтерфакс-Україна', 'interfax.com.ua', 75, 727), ('world', 'Reuters', 'reuters.com', 208, 1146), ('world', 'AP', 'apnews.com', 118, 839), ('world', 'Axios', 'axios.com', 14, 67), ('world', 'Politico Europe', 'politico.eu', 22, 22)]
    row = lambda i, r, n, u, a, b, t='rss', l='Сайт': {'id': i, 'direction_id': 'news', 'role': r, 'type': t, 'type_label': l, 'name': n, 'url': 'https://' + u, 'site_url': 'https://' + u, 'enabled': True, 'state': 'ok', 'state_text': 'работает',  # noqa: E731, E741
                                                       'd1': a, 'd7': b, 'weight_label': 'обычный', 'takes': 'заголовки и полный текст статей', 'last_item_at': ago(9 + i * 4), 'total': 0}
    xs = [row(i, *n) for i, n in enumerate(names)]
    return {'sources': xs + [row(i, 'signal', 'Канал %d' % i, 't.me', 9, 60, 'telegram', 'Telegram') for i in range(len(xs), 66)], 'directions': ['news'], 'roles': roles, 'items': [], 'collector': {'last_run_at': ago(12)}, 'catalog': {}}


def connections():
    ok = {k: {'title': t, 'what': '', 'accounts': [], 'directions': [], 'publications': []} for k, t in (('youtube', 'YouTube'), ('facebook', 'Facebook'), ('threads', 'Threads'), ('instagram', 'Instagram'), ('telegram', 'Telegram'))}
    ok['youtube']['accounts'] = [{'credential_id': 'x', 'credential_name': '', 'title': 'Канал', 'used_by': [], 'check': {'state': 'ok', 'channels': []}}]
    m = {k: {'connected': True, 'connected_at': ago(9000), 'username': 'kanal', 'page': {'id': '1', 'name': 'Страница', 'link': '#'}, 'pages': []} for k in ('facebook', 'threads', 'instagram')}
    return {'platforms': ok, 'meta': m, 'telegram': {'connected': True, 'can_post': True, 'chat': {'title': 'Канал'}, 'bot': {}, 'connected_at': ago(9000)}, 'direction': avto.DIR, 'directions': [], 'error': None}


def pult():
    t = D('topics')['items']
    e = lambda i, st, lb, m: {'id': 'auto-%d' % i, 'title': t[i]['title'], 'status': st, 'status_label': lb, 'direction': avto.DIR, 'direction_name': 'Автоматизация', 'direction_color': '#b8711f', 'created_at': ago(m + 9), 'updated_at': ago(m), 'format': 'vertical', 'kind': 'rec'}  # noqa: E731
    return {'/api/nav': {'recorded': 0, 'montage': 0, 'review': 1, 'aired': 4, 'upcoming': [], 'episodes': [e(0, 'preview_ready', 'Готов — посмотри', 4), e(1, 'published', 'Опубликовано', 1500), e(2, 'published', 'Опубликовано', 2950), e(3, 'published', 'Опубликовано', 4400)]},
            '/api/overview': {'errors_24h': [], 'server': {'n8n': True, 'worker': True}, 'costs': {}, 'balance': {}}, '/api/stats': {'directions': [], 'platforms': []}}


LINKS = [{'k': k, 't': t, 'url': '#', 'ok': True} for k, t in avto.PLATS.items()]
BUSY = ep(status='rendering', preview_url='', cover_url='', duration=None, phones=None, inserts=[], retakes=None)
CSS = '.tabbar{display:none!important}.wrap{padding-bottom:60px!important}.mascot-spot,.demo-btn,.who,.look-btn,.side-foot{visibility:hidden}.pp-legend{display:none!important}'
KOT = """(sleep) => { const s = document.createElement('style'); s.textContent = '.kt{position:fixed;inset:0;z-index:99;display:grid;place-content:center;justify-items:center;gap:26px;background:linear-gradient(170deg,#f8f3e9,#efe6d5);font-family:Onest}.kt svg{width:min(56vw,420px)}.kt p{margin:0;background:#fffdf8;border:1px solid #dcd2c0;border-radius:22px;padding:16px 24px;font-size:22px;font-weight:600;color:#211f1a}';
  document.head.append(s); const e = document.createElement('div'); e.className = 'kt'; e.innerHTML = (sleep ? '' : '<p>Мяу! 1 ролик ждёт проверки</p>') + window.__cat[sleep ? 'sleep' : 'sit'] + (sleep ? '<p>Мур. Всё спокойно</p>' : ''); document.body.append(e); }"""
# имя: (страница, ответы API, где что: имя → селектор, высота кадра телефона или 0 — вся страница, что нажать)
S = {
    'gotov': ('/avto', {'/api/avto': view([ep()])}, {'knopka': '[data-avpub]', 'rolik': '.av-ep'}, 844, None),
    'ushlo': ('/avto', {'/api/avto': view([ep(status='published', links=LINKS)])}, {'ploshadki': '.av-out', 'rolik': '.av-ep'}, 844, None),
    'hod1': ('/avto', {'/api/avto': view([BUSY]), '/api/live': live(34, 'Рисую вставку 2 из 3', 3)}, {'hod': '.av-ep .lv-card'}, 844, None),
    'hod2': ('/avto', {'/api/avto': view([BUSY]), '/api/live': live(86, 'Собираю кадр 11 из 13', 3)}, {'hod': '.av-ep .lv-card'}, 844, None),
    'temy': ('/avto', {'/api/avto': view([])}, {'pervaya': '.av-next', 'spisok': '.av .sh-rest'}, 1900, None),
    'teksty': ('/avto', {'/api/avto': view([ep()]), '/api/avto/ep/auto-demo/texts': texts()}, {'youtube': '[data-k="youtube"]', 'threads': '[data-k="threads"]'}, 1700, '[data-avtx]'),
    'hotyat': ('/avto?tab=want', {'/api/avto': view([])}, {'komment': '.av-hot blockquote', 'otvet': '.av-hot textarea'}, 1250, None),
    'sufler': ('/avto', {'/api/avto': view([]), '/api/prompter/script/avto%3A': doc()}, {'tekst': '.pp-track .pp-s'}, 844, '[data-read]'),
    'rashody': ('/costs', {'/api/costs': fx('costs')}, {'mesyac': '.kpis .kpi:nth-child(3)'}, 1100, None),
    'statistika': ('/stats', {'/api/stats': fx('stats'), '/api/mainstats': fx('mainstats'), '/api/whatworks': {}}, {'chisla': '.ms-grid', 'niz': '.ms-grid ~ .card'}, 1700, None),
    'istochniki': ('/sources', {'/api/sources': sources()}, {'schet': '.src-sum', 'spisok': '.src-group:nth-of-type(2), .src-group'}, 1900, None),
    'podklyucheniya': ('/connections?dir=' + avto.DIR, {'/api/connections': connections()}, {'spisok': '.conn-sum'}, 844, None),
    'pult': ('/', pult(), {'sverhu': '.p-att', 'niz': '.p-pipe'}, 1500, None),
    'kot1': ('/avto', {'/api/avto': view([])}, {'kot': '.kt svg'}, 844, None),
    'kot2': ('/avto', {'/api/avto': view([])}, {'kot': '.kt svg'}, 844, None),
}


def previews():
    import asyncio
    from PIL import Image
    import io
    sys.path.insert(0, os.path.join(ROOT, 'worker'))
    from avto import montage, shoot
    from playwright.async_api import async_playwright
    out = os.path.join(WEB, 'avto')
    os.makedirs(out, exist_ok=True)
    bad = []

    async def go():
        async with async_playwright() as p:
            b = await p.chromium.launch(executable_path=os.environ.get('CHROME') or None, args=['--no-sandbox'])
            for x in D('base')['items']:
                d, buf = json.loads(json.dumps(x['d'])), []
                sp = {'scene': x['scene'], 'd': montage.screens(d, False) if x['scene'] == 'ekran' else d, 's': x['s'], 'w': 1080, 'h': 1920}
                r = await shoot.frames(b, sp, buf.append, still=x['s'] * (.3 if x['id'] == 'ekran-gotov' else .93))
                bad.extend('%s: %s' % (x['id'], w) for w in r['warn'])
                Image.open(io.BytesIO(buf[0])).convert('RGB').resize((324, 576), Image.LANCZOS).save(os.path.join(out, x['id'] + '.webp'), 'WEBP', quality=74, method=6)
            await b.close()
    asyncio.run(go())
    print('превью', len(D('base')['items']), 'в', out)
    [print('!!', x) for x in bad]
    return 1 if bad else 0


def main(only):
    from PIL import Image
    import io
    os.makedirs(OUT, exist_ok=True)
    idx = os.path.join(OUT, 'ekrany.json')
    box = json.load(open(idx, encoding='utf-8')) if os.path.exists(idx) else {}
    bad = []
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=os.environ.get('CHROME') or None)
        for frame, (w, h, dpr) in (('phone', (390, 844, 2.3)), ('pc', (1280, 760, 1.5))):
            for name, (page, api, sel, tall, press) in S.items():
                if only and name not in only:
                    continue
                c = b.new_context(viewport={'width': w, 'height': h}, device_scale_factor=dpr, locale='ru-RU', timezone_id='Europe/Sofia')
                pg = c.new_page()
                pg.on('pageerror', lambda e, n=name: bad.append('%s: %s' % (n, e)))
                pg.clock.set_fixed_time(NOW)
                pg.add_init_script("localStorage.setItem('studio-theme-v2','1');localStorage.setItem('studio-theme','libris-day');localStorage.setItem('studio.roam','0');localStorage.setItem('studio.desk','0')")

                def route(r, _req=None, api=api):
                    u = r.request.url.split('studio.test', 1)[1]
                    path = u.split('?')[0]
                    hit = next((v for k, v in api.items() if path == k or (k.endswith('%3A') and path.startswith(k))), None)
                    if hit is not None:
                        return r.fulfill(json=hit)
                    if path.startswith('/static/app.js'):
                        with open(os.path.join(WEB, 'app.js'), encoding='utf-8') as f:
                            js = f.read()
                        return r.fulfill(body=re.sub(r'(\n  const CAT = \{)', r'\n  setTimeout(() => { window.__cat = CAT; });\1', js, count=1), content_type='application/javascript')
                    f = os.path.join(WEB, path[8:]) if path.startswith('/static/') else os.path.join(WEB, 'index.html') if path in ('/', '/index.html') else ''
                    if path == '/demo.jpg':
                        f = os.path.join(FIX, 'demo.jpg')
                    if f:
                        return r.fulfill(path=f) if os.path.exists(f) else r.fulfill(status=404)
                    if path == '/api/me':
                        return r.fulfill(json={'user': {'name': 'Алекс', 'login': 'alex', 'role': 'owner'}, 'version': {'commit': ''}})
                    return r.fulfill(json={}) if path.startswith('/api/') else r.fulfill(status=404)
                pg.route('http://studio.test/**', route)
                pg.goto('http://studio.test/#' + page)
                pg.add_style_tag(content=CSS + {'rashody': '.card:has(#bal){display:none}', 'podklyucheniya': '.conns,.conns~.note{display:none!important}', 'pult': '.p-nums,.p-recent,.p-next,.p-dirs{display:none!important}'}.get(name, ''))
                pg.wait_for_timeout(900)
                if press:
                    pg.locator(press).first.click()
                    pg.wait_for_timeout(700)
                if name.startswith('kot'):
                    pg.evaluate(KOT, name == 'kot1')
                hh = h if frame == 'pc' and tall <= 1000 else max(h, min(tall, pg.evaluate('() => document.documentElement.scrollHeight')))
                if name == 'sufler':
                    pg.wait_for_timeout(600)
                elif hh != h:
                    pg.set_viewport_size({'width': w, 'height': hh})
                    pg.wait_for_timeout(400)
                q = {}
                for k, s in sel.items():
                    r = pg.evaluate('s => { const e = document.querySelector(s); if (!e) return null; const r = e.getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; }', s)
                    if not r:
                        bad.append('%s_%s: нет «%s»' % (frame, name, s))
                        continue
                    x0, y0, x1, y1 = max(0, r[0]), max(0, r[1]), min(w, r[0] + r[2]), min(hh if name != 'sufler' else h * .68, r[1] + r[3])   # только то, что в кадре
                    q[k] = [round(v * dpr, 1) for v in (x0, y0, x1 - x0, y1 - y0)]
                im = Image.open(io.BytesIO(pg.screenshot())).convert('RGB')
                im.save(os.path.join(OUT, '%s_%s.webp' % (frame, name)), 'WEBP', quality=80, method=6)
                box['%s_%s' % (frame, name)] = {'w': im.width, 'h': im.height, 'box': q}
                c.close()
        b.close()
    with open(idx, 'w', encoding='utf-8') as f:
        json.dump(box, f, ensure_ascii=False, indent=0, sort_keys=True)
    print('экранов', len(box), 'в', OUT)
    [print('!!', x) for x in bad]
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(previews() if sys.argv[1:] == ['prevyu'] else main(sys.argv[1:]))
