from scen import *
K6, K6A, KN4, COVER, CHECK, Q = 'C8kXFSVvCkAlO0lt', '84jjGV8HeP78q1di', 'LcDnVcnPfyMWHcAV', 'gTxkue90lWQXhXQf', 'YLJmkqV6lzdzjgNf', 'WewBb7S9qti4dTbi'
T = Twin([K6A, K6, KN4, COVER, CHECK, Q, 'neIAc6S8GoHNipQs'])
yt, tg = YT(), TG(); T.calm = 4
def rest(r):
    if r['path'] == '/worker/trim': return 200, {'ok': True, 'freed_mb': 5}
    if r['path'] == '/studio/internal/meta/publish': return 200, {'ok': True}
    if r['path'] == '/worker/vertical/tg_version': return 200, {'ok': True, 'mb': 41}
    if r['path'] == '/studio/internal/shorts/publish': return 200, {'ok': True, 'social': {'facebook': {'ok': True}, 'telegram': {'ok': False, 'error': 'бот не админ'}} if SOC.get('bad') else {'facebook': {'ok': True}, 'telegram': {'ok': True}}}
SOC = {}
T.mock.routes += [yt, tg, rest]
D = [row('studio_directions', **NEWS), row('studio_directions', **AUTO), row('studio_directions', **SHORT)]
TB = ['k_episodes', 'studio_outbox']
F3 = ['final.mp4', 'subs.srt', 'short_1.mp4', 'short_2.mp4', 'short_3.mp4', 'cover.jpg']
SC = row('k_episodes', id='s1', direction_id='news', mode='sources', status='inserts_ready', script=SCRIPT, meta={})
EDL = {'inserts': [{'kind': 'ai_image'}, {'kind': 'card'}, {'kind': 'ai_image'}]}
def rs(**f):
    def go(): yt.reset(**f); tg.reset()
    return go
IN = [{'episode_id': 'news-1'}]
KW = dict(tables=TB, hits=join_uploads, ignore=r'fileType|fileSize')
files('news-1', F3)
T.case('К6: всё с нуля', K6, IN, D + [SC, ep(edl=EDL)], reset=rs(), **KW)
T.case('К6: выпуск и один шортс уже вышли', K6, IN, D + [SC, ep(youtube_id='oldmain0001', meta=dict(META, yt_shorts={'short_1': 'old1'}))], reset=rs(), **KW)
T.case('К6: YouTube не принял выпуск', K6, IN, D + [SC, ep()], reset=rs(video=1), **KW)
T.case('К6: не прошёл второй шортс', K6, IN, D + [SC, ep()], reset=rs(video=3), **KW)
T.case('К6: YouTube не принимает ничего', K6, IN, D + [SC, ep()], reset=rs(video='all'), **KW)
T.case('К6: субтитры нельзя', K6, IN, D + [SC, ep()], reset=rs(captions=True), **KW)
# 29.12 (задача 98): длинный открывается сам, нарезки остаются закрытыми
OD = [row('studio_directions', **dict(NEWS, fx_yt_open_long='TRUE')), row('studio_directions', **AUTO), row('studio_directions', **SHORT)]
def told(want):   # что Алекс увидит в Telegram
    def go(en, es, a, b):
        txt = json.dumps(a, ensure_ascii=False)
        ok = want in txt if want else ('🟢' not in txt and '🔴' not in txt)
        T.good += ok; T.bad += not ok
        print('       ' + ('ок  ' if ok else 'НЕ ТО ') + (want or 'не открываем'), flush=True)
    return go
T.case('К6 сам открывает: с картинками ИИ', K6, IN, OD + [SC, ep(edl=EDL)], reset=rs(), after=told('🟢'), **KW)
T.case('К6 сам открывает: YouTube обрабатывает долго', K6, IN, OD + [SC, ep()], reset=rs(slow=2), after=told('🟢'), **KW)
T.case('К6 сам открывает: так и не обработал — открываем', K6, IN, OD + [SC, ep()], reset=rs(slow=99), after=told('🟢'), **KW)
T.case('К6 сам открывает: YouTube не отвечает про обработку', K6, IN, OD + [SC, ep()], reset=rs(state='error'), after=told('🟢'), **KW)
T.case('К6 сам открывает: отказ', K6, IN, OD + [SC, ep()], reset=rs(open='403'), after=told('🔴'), **KW)
T.case('К6 сам открывает: оставил закрытым', K6, IN, OD + [SC, ep()], reset=rs(open='kept'), after=told('🔴'), **KW)
T.case('К6 сам открывает: выпуск уже был загружен', K6, IN, OD + [SC, ep(youtube_id='oldmain0001', meta=dict(META, yt_shorts={'short_1': 'old1'}))], reset=rs(), after=told(''), **KW)
T.case('К6 сам открывает: выпуск не загрузился', K6, IN, OD + [SC, ep()], reset=rs(video=1), after=told(''), **KW)
files('news-1', ['final.mp4', 'short_1.mp4', 'short_3.mp4'])
T.case('К6: нет файла шортса и субтитров', K6, IN, D + [SC, ep()], reset=rs(), **KW)
files('news-1', [])
T.case('К6: нет файла выпуска', K6, IN, D + [SC, ep()], reset=rs(), **KW)
files('news-1', F3)
T.case('К6: без текстов из Студии, без шортсов', K6, IN, D + [SC, ep(meta={'script_id': 's1'})], reset=rs(), **KW)
T.case('К6: YouTube выключен', K6, IN, [row('studio_directions', **dict(NEWS, publish_youtube='FALSE', publish_tiktok='TRUE')), SC, ep()], reset=rs(), **KW)
files('auto-1', F3)
T.case('К6 → К6-А: «Автоматизация»', K6, [{'episode_id': 'auto-1'}], D + [ep(id='auto-1', direction_id='auto', edl=EDL)], reset=rs(), order=False, **KW)
T.case('очередь: заявка на публикацию', Q, [{}], D + [SC, ep(status='publish_requested')], reset=rs(), order=False, **KW)
T.case('очередь: пусто', Q, [{}], D + [SC, ep(status='preview_ready')], reset=rs(), **KW)
S1 = {'title': 'Главное', 'yt_title': 'Почти 30 ракет перед перемирием #shorts', 'yt_description': 'Текст\nссылка: тут\n#Киев #ракеты', 'tags': ['Киев', 'удар по городу'], 'v': {'from': 's1'}}
files('short-1', ['final.mp4'])
LONG = ep(id='news-9', status='published', youtube_id='longvideo01')
T.case('КН4: короткий', KN4, [{}], D + [LONG, ep(id='short-1', direction_id='short_day', status='v_publish', script=S1, meta={'script_id': 'ss1'}), row('k_episodes', id='ss1', direction_id='short_day', mode='sources', status='script_ready', script=S1, meta={})], reset=rs(), **KW)
VP = {'youtube': {'title': 'Заголовок Алекса', 'description': 'Описание Алекса'}, 'tags': ['Киев', 'дроны ночью'], 'pin': 'Что думаете?'}
SOC['bad'] = 1
T.case('КН4: тексты Алекса, Telegram не принял', KN4, [{}], D + [LONG, ep(id='short-1', direction_id='short_day', status='v_publish', script=S1, meta={'script_id': 'ss1', 'vpub': VP})], reset=rs(), **KW)
SOC.clear()
T.case('КН4: YouTube не принял', KN4, [{}], D + [ep(id='short-1', direction_id='short_day', status='v_publish', script=S1, meta={'script_id': 'ss1'})], reset=rs(video='all'), **KW)
T.case('КН4: очередь пуста', KN4, [{}], D, reset=rs(), **KW)
HOOK = lambda b: [{'headers': {}, 'params': {}, 'query': {}, 'body': b}]
T.case('обложка: поставилась', COVER, HOOK({'episode_id': 'news-1', 'youtube_id': 'abcdefghijk'}), D + [ep()], reset=rs(), **KW)
T.case('обложка: YouTube не дал', COVER, HOOK({'episode_id': 'news-1', 'youtube_id': 'abcdefghijk'}), D + [ep()], reset=rs(thumb=True), **KW)
T.case('обложка: «Автоматизация»', COVER, HOOK({'episode_id': 'auto-1', 'youtube_id': 'abcdefghijk'}), D + [ep(id='auto-1', direction_id='auto')], reset=rs(), **KW)
T.case('обложка: неверный номер', COVER, HOOK({'episode_id': 'news-1', 'youtube_id': 'x'}), D + [ep()], reset=rs(), skip_nodes=('Ошибка в процессе',), norm=[(r'\n?https?://\S+/executions/\d+', '')], **KW)
T.case('вход YouTube: жив', CHECK, HOOK({}), D, reset=rs(), **KW)
T.case('вход YouTube: канала нет', CHECK, HOOK({}), D, reset=rs(login='none'), **KW)
print('итог', T.good, T.bad); T.n.stop(); os._exit(0)
