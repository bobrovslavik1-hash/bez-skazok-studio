"""Открытая вкладка Студии сама берёт новую версию (01.01, задача 101) — в настоящем браузере, сервер подставной. Запускают руками (нужен playwright), в общий набор не входит:
    python3 studio/tests/fresh_e2e.py
Логика без браузера — studio/tests/fresh_check.js."""
import os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
src = open(os.path.join(HERE, 'prompter_e2e.py'), encoding='utf-8').read().split('with sync_playwright()')[0]
exec(compile(src.replace('__file__', repr(os.path.join(HERE, 'prompter_e2e.py'))), 'prompter_e2e.py', 'exec'))

V, loads = {'v': 'aaa1111'}, []


def serve(r):
    u = r.request.url.split('studio.test', 1)[1]
    h = {'x-studio-version': V['v']}
    if u in ('/', '/index.html'):
        loads.append(V['v'])
    if u.startswith('/api/me'):
        return r.fulfill(json={'user': {'name': 't', 'role': 'owner'}, 'version': {'commit': V['v'], 'at': ''}}, headers=h)
    if u.startswith('/api/live'):
        return r.fulfill(json={'items': [], 'poll': 1}, headers=h)
    if u.startswith('/api/prompter/script/'):
        return r.fulfill(json=DOC, headers=h)
    return r.fulfill(json={}, headers=h) if u.startswith('/api/') else route(r)


with sync_playwright() as p:
    b = p.chromium.launch(args=['--no-sandbox'])
    pg = b.new_page(viewport={'width': 390, 'height': 844})
    errs = []
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.route('http://studio.test/**', serve)
    pg.goto('http://studio.test/#/prompter/view?s=test')
    pg.wait_for_selector('#pread')
    pg.wait_for_timeout(1500)
    check(len(loads) == 1, 'та же версия — страница не перезагружается')
    pg.click('#pread')
    pg.wait_for_selector('.pp-track .w')
    V['v'] = 'bbb2222'
    pg.wait_for_timeout(3500)
    check(len(loads) == 1 and pg.locator('.pp').count() == 1, 'идёт суфлёр — новая версия ждёт')
    pg.click('.pp [data-a=close]', force=True)
    pg.wait_for_timeout(3500)
    check(len(loads) == 2 and '#/prompter/view?s=test' in pg.url, 'суфлёр закрыт — страница сама взяла новую версию и осталась на том же сценарии')
    pg.wait_for_timeout(3000)
    check(len(loads) == 2, 'по кругу не перезагружается')
    pg.evaluate("location.hash = '#/prompter/edit?draft=1'")
    pg.wait_for_selector('textarea', timeout=5000)
    pg.fill('textarea', 'мой текст')
    V['v'] = 'ccc3333'
    pg.wait_for_timeout(3500)
    check(len(loads) == 2 and pg.input_value('textarea') == 'мой текст', 'пишет свой текст — страница его не трогает')
    pg.evaluate("location.hash = '#/'")
    pg.wait_for_timeout(2500)
    check(len(loads) == 3, 'перешёл в другой раздел — открылась новая версия')
    check(not errs, 'ошибок на странице нет' + str(errs[:2] or ''))
    b.close()
print('ПРОВАЛ' if fails else 'ВСЁ ХОРОШО')
sys.exit(1 if fails else 0)
