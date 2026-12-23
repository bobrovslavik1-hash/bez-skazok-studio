from twin import *
T = Twin(['ebYyKz1YbyYeV4ir'])
def tg(r):
    if r['path'].startswith('/tg/bot'): return 200, {'ok': True, 'result': {'message_id': 7, 'chat': {'id': 1}, 'date': 1, 'text': 'x'}}
T.mock.routes.append(tg)
F = 'ebYyKz1YbyYeV4ir'
T.case('пусто', F, [{}], [], ['studio_outbox'])
T.case('два сообщения', F, [{}], [row('studio_outbox', text='Привет <b> & "кавычки" https://x.y/z', kind='a'), row('studio_outbox', text='второе\nстрока', chat_id='555', kind='b'), row('studio_outbox', text='', kind='c')], ['studio_outbox'])
print('итог', T.good, T.bad); T.n.stop(); os._exit(0)
