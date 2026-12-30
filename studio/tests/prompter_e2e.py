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
    head_ok = lambda: pg.evaluate("""(() => { const i = Math.floor(document.querySelector('.pp').prompter.state().t); const h = document.querySelector('.pp-track .pp-sec[data-sec-at="' + i + '"]');
      const st = document.querySelector('.pp-stage'); if (!h) return false; const y = h.getBoundingClientRect().top - st.getBoundingClientRect().top; return Math.abs(y - st.clientHeight * 0.36) < 60; })()""")
    check(head_ok(), 'под стрелками сначала название новой темы: его читаешь вслух')
    pg.wait_for_timeout(4200)
    check(st()['t'] > b1 + 0.5 and line_ok(), f"прочитал название — текст поехал дальше сам ({st()['t']:.1f}), строка чтения на месте")
    pg.keyboard.press(' ')
    pg.evaluate("document.querySelector('.pp').prompter.jump(1)"); pg.wait_for_timeout(250)
    check(head_ok() and not st()['playing'], 'стрелка «следующий сюжет» — тоже к названию')
    pg.mouse.move(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2); pg.mouse.wheel(0, 40); pg.wait_for_timeout(700)
    check(line_ok(), 'покрутил колесом — название больше не держится')

    # --- простой вид (30.12, задача 101): вопросы, чужие слова, прежний вид одной кнопкой ---
    pg.evaluate("document.querySelector('.pp').prompter.close()")
    S4 = 'Света нет с ночи. Как поднять людей из шахты без электричества? Мэр сказал: «Город полностью в блэкауте». Смотрим, что известно.'
    DOC['blocks'] = [{'type': 'para', 'items': W(S4)}, {'type': 'opinion', 'theses': ['Сеть на пределе', 'Спроси зрителя: У вас сейчас есть свет?', 'Дальше: удар по Киеву и обмен.']},
                     {'type': 'section', 'text': 'Киев: ракеты за часы до перемирия'}, {'type': 'para', 'items': W(S2)}]
    pg.reload(); pg.wait_for_selector('#pread'); pg.wait_for_timeout(200)
    check(pg.evaluate("!!document.querySelector('.pp-preview.easy .pp-qm')"), 'страница сценария показывает тот же простой вид')
    pg.click('#pread'); pg.wait_for_selector('.pp-track .w'); pg.wait_for_timeout(300)
    txt = lambda sel: pg.evaluate("s => [...document.querySelectorAll(s)].map(x => x.textContent.replace(/\\s+/g, ' ').trim()).join(' ')", sel)
    check(txt('.pp-track .w.q') == 'Как поднять людей из шахты без электричества?' and pg.evaluate("document.querySelector('.pp-track .pp-qm + *').textContent.trim().startsWith('Как')"),
          'вопрос жёлтый целиком, знак стоит перед его первым словом')
    check(txt('.pp-track .w.cit') == '«Город полностью в блэкауте».', 'чужие слова отмечены')
    check(txt('.pp-track .pp-op-t.ask') == 'Спроси зрителя: У вас сейчас есть свет?' and pg.evaluate("document.querySelectorAll('.pp-track .pp-op-t.next').length") == 1, 'вопрос зрителю — в своей рамке, «Дальше» отдельно')
    check(txt('.pp-track .pp-topic').startswith('Начало · сразу с первой фразы') and 'тема 2 из 2 · прочитай название' in txt('.pp-track .pp-topic'), 'начало без приветствия, у темы — номер и «прочитай название»')
    n = pg.evaluate("document.querySelectorAll('.pp-track .w').length"); tops = pg.evaluate("[0, 4].map(i => document.querySelector('.pp-track .w[data-i=\"' + i + '\"]').getBoundingClientRect().top)")
    check(n == st()['N'] and tops[1] > tops[0] + 20, 'слов столько же, второе предложение — с новой строки')
    vis = lambda sel: pg.evaluate("s => { const x = document.querySelector(s); return !!x && getComputedStyle(x).display !== 'none'; }", sel)
    check(vis('.pp-legend'), 'до пуска видно, что значат цвета')
    pg.evaluate("document.querySelector('.pp').prompter.seek(9)")   # до конца вопроса два слова
    pg.keyboard.press(' '); pg.wait_for_timeout(2400 + 1150)
    t1 = st()['t']; pg.wait_for_timeout(350); t2 = st()['t']
    check(t1 == t2 == 11, f"после вопроса суфлёр ждёт ({t1:.2f} → {t2:.2f})")
    pg.wait_for_timeout(900)
    check(st()['t'] > 11.3 and not vis('.pp-legend'), f"и едет дальше сам ({st()['t']:.1f}), подпись убралась")
    pg.keyboard.press(' '); t1 = st()['t']
    pg.click('.pp-bar [data-a="panel"]'); pg.click('.pp-panel [data-p="easy"]'); pg.wait_for_timeout(200)
    check(not pg.evaluate("!!document.querySelector('.pp-track .pp-s, .pp-track .pp-qm')") and st()['N'] == n and abs(st()['t'] - t1) < 0.01 and line_ok(), 'выключил — прежний вид на том же месте')
    pg.click('.pp-panel [data-p="easy"]'); pg.wait_for_timeout(200)
    check(pg.evaluate("!!document.querySelector('.pp-track .pp-qm')") and abs(st()['t'] - t1) < 0.01 and line_ok(), 'включил — снова простой, место то же')
    check(not errs, 'нет ошибок JS: ' + '; '.join(errs[:3]))
    b.close()
print('ИТОГ:', 'ВСЁ ОК' if not fails else f'ошибок {len(fails)}')
sys.exit(1 if fails else 0)
