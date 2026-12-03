# Суфлёр вживую в Chromium (без сервера: Студия отдаётся из studio/web, API подменён): голос (через prompter.hear),
# таймер, мнение «своими словами», колесо, фокус кнопок, совпадение строки чтения со словом.
#   python3 studio/tests/prompter_e2e.py
import json, os, sys
from playwright.sync_api import sync_playwright

WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'web')
W = lambda s: s.split()
S1 = ('Тринадцать погибших в Киеве за два дня. Удар пришёлся по торговому центру над метро Героев Днепра, где люди прятались от '
      'тревоги. Это не сводка, это соседи, коллеги, чьи-то родители.')
S2 = ('А теперь история, которая выглядит как анекдот. Но в Кремле к ней относятся всерьёз. Первого декабря на блог-платформе Medium '
      'появилась якобы стенограмма разговора президента Франции Эммануэля Макрона и британского премьера Энди Бернэма.')
S3 = ('Теперь о нефтезаводе Танеко в Татарстане. Дроны снова долетели до установки первичной переработки, и пожар тушили всю ночь.')
DOC = {'kind': 'script', 'id': 'test', 'title': 'Тест', 'words': 0, 'theses': 6, 'status': 'inserts_ready', 'claims': [], 'shorts': [], 'blocks': [
    {'type': 'section', 'text': 'Клишас: до 5 лет за видео прилётов'},
    {'type': 'para', 'items': W(S1)[:10] + [{'ins': True, 'kind': 'card', 'cue': 'надпись · 13 погибших'}] + W(S1)[10:]},
    {'type': 'opinion', 'theses': ['Удар по ТЦ над метро — по месту, где люди прячутся', '13 погибших за 2 и 3 декабря — Киев прифронтовой город',
                                   'День траура — это счёт, который предъявят на любых переговорах']},
    {'type': 'section', 'text': 'Фейковая «стенограмма» Макрона и Бернэма'},
    {'type': 'para', 'items': W(S2)},
    {'type': 'opinion', 'theses': ['Анонимный блог на японском, и через два дня Песков говорит о ядерной войне',
                                   'Проверили всеми источниками, но ни одного не назвали', 'По данным Медузы, цель — выдавить Европу из переговоров']},
    {'type': 'section', 'text': 'Удары по Танеко'},
    {'type': 'para', 'items': W(S3)},
]}
DOC['words'] = sum(len(b.get('items', [])) for b in DOC['blocks'])

fails = []
def check(cond, msg):
    print(('ОК   ' if cond else 'ОШИБКА ') + msg)
    if not cond: fails.append(msg)

def route(r):
    u = r.request.url.split('studio.test', 1)[1]
    if u.startswith('/static/'):
        f = os.path.join(WEB, u[len('/static/'):].split('?')[0])
        return r.fulfill(path=f) if os.path.exists(f) else r.fulfill(status=404)
    if u in ('/', '/index.html') or u.startswith('/#'):
        return r.fulfill(path=os.path.join(WEB, 'index.html'))
    if u == '/sw.js': return r.fulfill(path=os.path.join(WEB, 'sw.js'))
    if u.startswith('/api/me'): return r.fulfill(json={'user': {'name': 'test', 'role': 'owner'}, 'version': {}})
    if u.startswith('/api/prompter/script/'): return r.fulfill(json=DOC)
    if u.startswith('/api/'): return r.fulfill(json={})
    return r.fulfill(status=404)

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={'width': 1366, 'height': 768})
    errs = []
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.route('http://studio.test/**', route)
    pg.goto('http://studio.test/#/prompter/view?s=test')
    pg.wait_for_selector('#pread', timeout=8000)
    pg.click('#pread')
    pg.wait_for_selector('.pp-track .w')
    pg.wait_for_timeout(300)
    st = lambda: pg.evaluate("document.querySelector('.pp').prompter.state()")
    hear = lambda text: pg.evaluate("t => document.querySelector('.pp').prompter.hear(t)", text)
    def say(text, settle=400):   # как распознавание: фраза растёт по слову
        ws = text.split()
        for i in range(2, len(ws) + 1):
            hear(' '.join(ws[:i]))
        pg.wait_for_timeout(settle)
    hint = lambda: pg.evaluate("(() => { const h = document.querySelector('.pp-ophint'); return h.classList.contains('hidden') ? '' : h.textContent; })()")
    def line_ok():   # слово под строкой чтения = слово, до которого дочитали
        return pg.evaluate("""(() => { const s = document.querySelector('.pp').prompter.state(); const i = Math.min(s.N - 1, Math.floor(s.t));
          const w = document.querySelector('.pp-track .w[data-i="' + i + '"]'); const st = document.querySelector('.pp-stage');
          const y = w.getBoundingClientRect().top - st.getBoundingClientRect().top, read = st.clientHeight * 0.36;
          return Math.abs(y - read) < 120; })()""")
    import re
    cnt = lambda s: len([w for w in s.split() if re.sub(r'[^0-9a-zа-яёіїєґ]', '', w.lower())])
    n1 = len(W(S1)); a1 = n1; b1 = a1 + sum(cnt(x) for x in DOC['blocks'][2]['theses'])
    n2 = len(W(S2)); a2 = b1 + n2

    # --- голос ---
    say(' '.join(W(S1)[:20]))
    check(15 <= st()['target'] <= 21, f"голос идёт по тексту: {st()['target']:.0f} из первых 20 слов")
    check(line_ok(), 'строка чтения стоит на том слове, которое читаешь')
    say(' '.join(W(S1)[14:]))
    check(abs(st()['target'] - a1) < 0.6, f"дочитал до мнения — суфлёр в начале мнения ({st()['target']:.1f} ≈ {a1})")
    check('Мнение своими словами' in hint(), 'подсказка «Мнение своими словами…» на экране')
    check(pg.evaluate("!!document.querySelector('.pp-op.wait')"), 'блок мнения подсвечен')
    say('ну смотрите а теперь история которая выглядит как анекдот но в кремле к ней относятся всерьёз')   # говорит своими словами, задевая слова следующего сюжета
    check(abs(st()['target'] - a1) < 0.6, f"пока говоришь мнение — суфлёр стоит ({st()['target']:.1f})")
    pg.keyboard.press(' ')
    pg.wait_for_timeout(300)
    check(abs(st()['target'] - b1) < 0.6 and hint() == '', f"пробел — сразу к следующему сюжету ({st()['target']:.1f} ≈ {b1})")
    say(' '.join(W(S2)[:12]))
    check(b1 + 8 <= st()['target'] <= b1 + 13, f"голос подхватил следующий сюжет ({st()['target']:.0f})")
    check(line_ok(), 'строка чтения на месте после мнения (без прыжков)')
    # распознавание не услышало последние слова перед мнением, а дальше — мнение словами следующего сюжета
    say(' '.join(W(S2)[10:-3]))
    before = st()['target']
    say('удары по танеко теперь о нефтезаводе танеко в татарстане дроны снова долетели')
    check(st()['target'] <= a2 + 0.01, f"мнение не перепрыгивается голосом, даже словами следующего сюжета ({st()['target']:.1f} ≤ {a2})")
    b2 = a2 + sum(cnt(x) for x in DOC['blocks'][5]['theses'])
    pg.keyboard.press(' ')
    pg.wait_for_timeout(300)
    check(abs(st()['target'] - b2) < 0.6, f"не расслышал конец фразы — пробел всё равно сразу за мнение ({st()['target']:.1f} ≈ {b2})")
    # пауза голоса пробелом
    pg.keyboard.press(' ')
    t0 = st()['target']; say(' '.join(W(S3)[:8]))
    check(abs(st()['target'] - t0) < 0.01, 'пробел в режиме голоса — пауза: текст не двигается')
    pg.keyboard.press(' ')
    say(' '.join(W(S3)[:8]))
    check(st()['target'] > t0 + 4, 'пробел ещё раз — голос снова ведёт текст')

    # --- фокус кнопок и колесо ---
    pg.evaluate("document.querySelector('.pp').prompter.seek(5)")
    wpm0 = st()['wpm']
    pg.click('.pp-bar [data-a="faster"]')
    wpm1 = st()['wpm']
    pg.keyboard.press(' '); pg.keyboard.press(' ')
    check(st()['wpm'] == wpm1 == wpm0 + 10, f"после клика по «+» пробел не меняет скорость ({wpm0} → {wpm1} → {st()['wpm']})")
    t0 = st()['t']
    box = pg.query_selector('.pp-stage').bounding_box()
    pg.mouse.move(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2)
    pg.mouse.wheel(0, 3000)
    pg.wait_for_timeout(200)
    check(0 < st()['t'] - t0 < 15, f"сильный щелчок колесом — сдвиг не больше строки ({t0:.1f} → {st()['t']:.1f})")
    check(line_ok(), 'после колеса строка чтения на своём слове')
    pg.mouse.click(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2, button='middle')
    pg.wait_for_timeout(200)
    check(st()['t'] < st()['N'] - 5, 'нажатие колёсика не уводит в конец')

    # --- таймер ---
    pg.evaluate("document.querySelector('.pp').prompter.close()")
    pg.click('#pread'); pg.wait_for_selector('.pp-track .w'); pg.wait_for_timeout(300)
    pg.evaluate("document.querySelector('.pp').prompter.seek(%d)" % (a1 - 4))
    pg.keyboard.press(' ')
    pg.wait_for_timeout(2400 + 3000)   # отсчёт 3-2-1 + ~4 слова
    check(abs(st()['t'] - a1) < 0.01 and not st()['playing'], f"таймер встал в начале мнения ({st()['t']:.1f})")
    check('Мнение своими словами' in hint(), 'таймер: подсказка на экране')
    pg.wait_for_timeout(1500)
    check(abs(st()['t'] - a1) < 0.01, 'таймер ждёт, пока не нажмёшь')
    pg.keyboard.press(' ')
    pg.wait_for_timeout(1500)
    check(st()['playing'] and b1 <= st()['t'] < b1 + 8, f"пробел — таймер едет со следующего сюжета без отсчёта ({st()['t']:.1f})")
    check(line_ok(), 'таймер: строка чтения на месте')
    check(not errs, 'нет ошибок JS: ' + '; '.join(errs[:3]))
    b.close()
print('ИТОГ:', 'ВСЁ ОК' if not fails else f'ошибок {len(fails)}')
sys.exit(1 if fails else 0)
