"""Проверка 04.12: первый пост Threads с обложкой-картинкой (ссылка текстом), если ссылка не на YouTube; ссылка YouTube — карточка, как раньше.
Запуск без базы и сети: python3 studio/tests/threads_cover_check.py"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
os.environ.setdefault('STUDIO_SECRET', 'test-secret-' + 'x' * 40)
from app import meta  # noqa: E402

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
posts = ['Главное за день: ' + 'слово ' * 90, 'второй', 'третий']

r = meta._threads_publish(posts, 'https://www.facebook.com/1/videos/2', 'main', None, 'news', 'https://media/x/out/cover.jpg')
first = calls[0][1]
assert r['ok'] and len(r['chain']) == 3, r
assert first['media_type'] == 'IMAGE' and first['image_url'].endswith('cover.jpg') and 'link_attachment' not in first, first
assert len(first['text']) <= 500 and first['text'].endswith('https://www.facebook.com/1/videos/2'), first['text'][-80:]
assert calls[2][1]['media_type'] == 'TEXT' and calls[2][1]['reply_to_id'] == r['chain'][0]

calls.clear()
r = meta._threads_publish(posts, 'https://youtu.be/abc', 'main', None, 'news', '')
assert calls[0][1]['media_type'] == 'TEXT' and calls[0][1]['link_attachment'] == 'https://youtu.be/abc'
print('ok: Threads — обложка картинкой при ссылке не на YouTube, карточка YouTube как раньше')
