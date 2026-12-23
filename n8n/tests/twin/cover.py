"""Что в процессах ещё ни разу не сверяли с n8n: узлы, выходы развилок, запросы к базе с пустым ответом.
    TWIN_COVER=/tmp/cover.json ./run.sh t_….py   (все файлы t_*.py)   →   python3 n8n/tests/twin/cover.py /tmp/cover.json"""
import glob, json, os, sys
GR = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'studio', 'app', 'flow', 'graphs')
c, total, miss = json.load(open(sys.argv[1], encoding='utf-8')), 0, 0
for p in sorted(glob.glob(GR + '/*.json')):
    g = json.load(open(p, encoding='utf-8'))
    got, out = c.get(g['id'], {}), []
    for n in g['nodes']:
        kind = n['type'].split('.')[-1]
        if kind == 'stickyNote' or n.get('disabled'):
            continue
        total += 1
        t = got.get(n['name'])
        if t is None:
            out.append(n['name'] + ': ни разу'); miss += 1
            continue
        links = (g['connections'].get(n['name']) or {}).get('main') or []
        lost = [i for i, x in enumerate(links) if x and f'выход {i}' not in t]
        if lost:
            out.append(f'{n["name"]}: выход {lost} не проверен')
        if kind == 'postgres' and 'пусто' not in t and not n.get('alwaysOutputData') and 'SELECT' in (n['parameters'].get('query') or '').upper()[:400]:
            out.append(n['name'] + ': пустой ответ базы не проверен')
    if out:
        print(g['name'] + '\n   ' + '\n   '.join(out))
print(f'узлов {total}, ни разу не выполнялись {miss}')
