"""Проверка 18.12 (задача 64) «Threads: цепляющая цепочка» (fx_threads_hook):
1) просьба к Claude: выключено — прежняя строка про threads; включено — крючок под картинкой, «главное за день», порядок сюжетов,
   правила «как цеплять» и «нельзя», постов 4–7;
2) публикация: первый пост — обложка картинкой без ссылки, ссылка — карточкой в последнем, в середине ссылок нет;
   без обложки первый пост — текст без ссылки.
Запуск без базы и сети: python3 studio/tests/threads_hook_check.py"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
os.environ.setdefault('STUDIO_SECRET', 'test-secret-' + 'x' * 40)
from app import cover, meta, pubtexts  # noqa: E402

fails = 0


def ok(cond, msg):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg)
    if not cond:
        fails += 1


# ---------- 1) просьба к Claude ----------
cover.inserts = lambda r: {'number': [], 'quote': [], 'post': [], 'map': []}
cover.history = lambda r: []
cover.candidates = lambda r: []
r = {'id': 'news-x', 'direction_id': 'news'}
script = {'title': 'T', 'chapters': [{'heading': h} for h in ('Мост', 'Бронь', 'Германия', 'Итог')],
          'segments': [{'heading': 'Мост', 'text': 'Текст выпуска'}]}
for flags in ({}, {'fx_cover_rotation': 'TRUE', 'fx_cover_v2': 'TRUE'}):
    d = dict({'name': 'Без сказок'}, **flags)
    off = pubtexts._prompt(r, {}, script, d, [])[0]
    on = pubtexts._prompt(r, {}, script, dict(d, fx_threads_hook='TRUE'), [])[0]
    tag = 'обложка v2' if flags else 'без ротации'
    ok('(к нему прикрепится ссылка на видео)' in off and 'крючок под картинкой' not in off, f'{tag}: выключено — прежняя просьба для threads')
    ok('крючок под картинкой' in on and '«Главное за день»' in on and 'мобилизация, ТЦК, бронь' in on, f'{tag}: включено — крючок, главное за день, порядок сюжетов')
    ok('Нельзя: выдумывать' in on and 'напиши ДА' in on and '«ШОК»' in on, f'{tag}: включено — правда и без приманок')
    ok('(к нему прикрепится ссылка на видео)' not in on and on.count('- threads —') == 1, f'{tag}: включено — одна просьба для threads, без «ссылки в 1-м посте»')
    ok(off.replace(pubtexts.threads_hook_rule(5), '') == off, f'{tag}: в выключенной просьбе нового правила нет')
ok(pubtexts._n_threads(script) == 5 and pubtexts._n_threads(script, True) == 5, '3 сюжета: 5 постов в обоих режимах')
one = {'chapters': [{'heading': 'Мост'}]}
ok(pubtexts._n_threads(one) == 3 and pubtexts._n_threads(one, True) == 4, '1 сюжет: было 3, с крючком 4 (крючок + главное + сюжет + итог)')
many = {'chapters': [{'heading': 'С%d' % i} for i in range(12)]}
ok(pubtexts._n_threads(many) == 6 and pubtexts._n_threads(many, True) == 7, '12 сюжетов: было 6, с крючком 7')
ok(pubtexts.hook_on({'fx_threads_hook': 'TRUE'}) and not pubtexts.hook_on({}) and not pubtexts.hook_on(None), 'hook_on: TRUE / пусто')

# ---------- 2) публикация ----------
calls = []


def fake_call(method, url, params=None, data=None, timeout=None):
    calls.append((url.rsplit('/', 1)[-1], dict(data or params or {})))
    if url.endswith('/threads'):
        return {'id': 'c%d' % len(calls)}
    if url.endswith('/threads_publish'):
        return {'id': 'p%d' % len(calls)}
    return {'permalink': 'https://threads.net/x'}


meta._call = fake_call
meta.time.sleep = lambda s: None
meta.conn = lambda kind, did, ws: {'enc': 'x', 'user_id': 'u1'}
meta.vault.unseal = lambda e: 'tok'
posts = ['Крымский мост. Железная дорога.\nАксёнов признал. Минобороны — ни слова.', 'Главное за день:\n— раз\n— два', 'Бронь по квотам', 'Итог: весь разбор в выпуске']
created = lambda: [c[1] for c in calls if c[0] == 'threads']  # noqa: E731

r = meta._threads_publish(posts, 'https://youtu.be/abc', 'main', None, 'news', 'https://media/x/out/cover.jpg', link_last=True)
c = created()
ok(r['ok'] and len(r['chain']) == 4, 'цепочка из 4 постов вышла')
ok(c[0]['media_type'] == 'IMAGE' and c[0]['image_url'].endswith('cover.jpg') and 'youtu' not in c[0]['text'] and 'link_attachment' not in c[0],
   '1-й пост — обложка картинкой, без ссылки')
ok(all('link_attachment' not in x and 'youtu' not in x['text'] for x in c[1:3]), 'в середине ссылок нет')
ok(c[3].get('link_attachment') == 'https://youtu.be/abc' and c[3]['reply_to_id'] == r['chain'][2], 'ссылка — карточкой в последнем посте, ответом на предыдущий')

calls.clear()
r = meta._threads_publish(posts, 'https://www.facebook.com/1/videos/2', 'main', None, 'news', '', link_last=True)
c = created()
ok(c[0]['media_type'] == 'TEXT' and 'link_attachment' not in c[0], 'обложки нет — 1-й пост текстом, тоже без ссылки')
ok(c[3].get('link_attachment') == 'https://www.facebook.com/1/videos/2', 'ссылка Facebook — в последнем')

calls.clear()
r = meta._threads_publish(posts, 'https://youtu.be/abc', 'main', ['p1', 'p2'], 'news', 'https://media/x/out/cover.jpg', link_last=True)
c = created()
ok(len(c) == 2 and 'link_attachment' not in c[0] and c[1].get('link_attachment') == 'https://youtu.be/abc' and c[0]['reply_to_id'] == 'p2',
   'повтор после сбоя: продолжает с 3-го поста, ссылка всё равно в последнем')

calls.clear()
r = meta._threads_publish(posts, 'https://youtu.be/abc', 'main', None, 'news', '')
c = created()
ok(c[0].get('link_attachment') == 'https://youtu.be/abc' and all('link_attachment' not in x for x in c[1:]), 'выключено — как раньше: ссылка в 1-м посте')

if fails:
    print(f'\nОШИБОК: {fails}')
    sys.exit(1)
print('\nThreads: цепляющая цепочка — всё прошло')
