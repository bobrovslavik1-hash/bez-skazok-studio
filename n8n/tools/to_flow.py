#!/usr/bin/env python3
"""Процессы n8n → движок Студии (23.12, задача 80, уход от n8n).

    python3 n8n/tools/to_flow.py --origin          # отпечатки n8n/живые → studio/app/flow/origin.json
    python3 n8n/tools/to_flow.py --take ID [ID …]  # граф из n8n/живые → studio/app/flow/graphs (затирает правки этого графа в коде!)
    python3 n8n/tools/to_flow.py --edit ФАЙЛ …     # правки процессов файлом (studio/app/n8n_edits/*.json) → в графы кода, а не в n8n
    python3 n8n/tools/to_flow.py --diff            # чем графы в коде уже отличаются от n8n

origin.json — с какой версии n8n снят каждый граф. По нему Студия перед переводом видит, правили ли процесс в n8n после снимка
(правили — не переведёт, чтобы правка не потерялась), а сами графы в коде можно менять дальше."""
import glob
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
FLOW = os.path.join(ROOT, 'studio', 'app', 'flow')
sys.path.insert(0, os.path.join(ROOT, 'studio'))
os.environ.setdefault('STUDIO_DB_DSN', 'host=none')


def live() -> dict:
    out = {}
    for p in glob.glob(os.path.join(ROOT, 'n8n', 'живые', '*.json')):
        with open(p, encoding='utf-8') as f:
            g = json.load(f)
        out[g['id']] = g
    return out


def main(argv: list) -> int:
    from app.flow import plan, runs
    lv = live()
    if argv[:1] == ['--take']:
        for i in argv[1:]:
            with open(os.path.join(FLOW, 'graphs', i + '.json'), 'w', encoding='utf-8') as f:
                json.dump({k: lv[i][k] for k in ('id', 'name', 'nodes', 'connections', 'settings') if k in lv[i]}, f, ensure_ascii=False, indent=1)
            print('взят', lv[i]['name'])
        argv = ['--origin']
    if argv[:1] == ['--origin']:
        with open(os.path.join(FLOW, 'origin.json'), 'w', encoding='utf-8') as f:
            json.dump({i: runs.print_of(lv[i]) for i in sorted(lv) if i not in plan.LEFT}, f, indent=1)
            f.write('\n')
        print('отпечатков:', len(lv) - len(plan.LEFT))
        return 0
    if argv[:1] == ['--edit']:
        from app import n8nedit
        for p in argv[1:]:
            with open(p, encoding='utf-8') as f:
                d = json.load(f)
            for name, x in d.items():
                if not isinstance(x, dict) or not x.get('edits'):
                    continue
                path = os.path.join(FLOW, 'graphs', x['id'] + '.json')
                with open(path, encoding='utf-8') as f:
                    g = json.load(f)
                for e in x['edits']:
                    n8nedit._apply(g, e['node'], e['field'], e['new'] if isinstance(e.get('new'), str) else json.dumps(e.get('new'), ensure_ascii=False), e.get('old') or '')
                with open(path, 'w', encoding='utf-8') as f:
                    json.dump(g, f, ensure_ascii=False, indent=1)
                print(f'{os.path.basename(p)}: {name} — правок {len(x["edits"])}')
        return 0
    if argv[:1] == ['--diff']:
        for i, f in sorted(runs.flows().items(), key=lambda kv: kv[1].name):
            a, b = runs._norm(f.raw)['nodes'], runs._norm(lv[i])['nodes']
            d = ['+ ' + x for x in a if x not in b] + ['− ' + x for x in b if x not in a] + ['≠ ' + x for x in a if x in b and a[x] != b[x]]
            if d or runs.print_of(f.raw) != runs.print_of(lv[i]):
                print(f.name + ':', '; '.join(d) or 'связи')
        return 0
    print(__doc__)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
