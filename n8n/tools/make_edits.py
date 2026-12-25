"""Файл правок процесса n8n из разницы «снимок живого процесса → файл узла в репозитории» (25.12, задача 86) — чтобы не собирать правки руками.

    python3 n8n/tools/make_edits.py ID_ПРОЦЕССА ИМЯ.json "о чём правки" "Монтажный план=n8n/К5_Монтажный_план.js" "Превью=n8n/К5_Превью.js" \\
        "Направления:=СТАРЫЙ КУСОК=>НОВЫЙ КУСОК"
Пишет n8n/ИМЯ.json и ту же копию в studio/app/n8n_edits (имя — как у прежних: k5_2612.json даёт ключ --app). Каждый старый кусок встречается в узле ровно
один раз; правки, наложенные подряд на снимок, дают файл репозитория знак в знак — иначе файл не пишется. Вносит Студия: n8n_edit_batch, сначала dry_run."""
import argparse
import difflib
import glob
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))


def hunks(old, new):
    """[(старый кусок, новый кусок)] — по строкам, с захватом соседних строк, пока старый кусок не станет единственным."""
    a, b = old.splitlines(True), new.splitlines(True)
    res, text = [], old
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == 'equal':
            continue
        up = 0
        while True:   # добираем строки сверху: снизу они могут быть уже новыми
            o, n = ''.join(a[i1 - up:i2]), ''.join(a[i1 - up:i1]) + ''.join(b[j1:j2])
            if o and text.count(o) == 1:
                break
            up += 1
            if up > i1:
                raise SystemExit('не нашёл единственный кусок у строки %d' % (i1 + 1))
        text = text.replace(o, n)
        res.append((o, n))
    if text != new:
        raise SystemExit('правки не сходятся с файлом')
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('proc')
    ap.add_argument('file')
    ap.add_argument('about')
    ap.add_argument('nodes', nargs='+')
    ap.add_argument('--app', default='')
    ap.add_argument('--why', default='')
    A = ap.parse_args()
    live = [json.load(open(p, encoding='utf-8')) for p in glob.glob(os.path.join(ROOT, 'n8n', 'живые', '*.json'))]
    w = next((x for x in live if x['id'] == A.proc), None)
    if not w:
        raise SystemExit('нет такого id; есть: ' + ', '.join('%s — %s' % (x['id'], x['name']) for x in live))
    nodes, edits = {n['name']: n for n in w['nodes']}, []
    for spec in A.nodes:
        if ':=' in spec and '=>' in spec:
            name, r = spec.split(':=', 1)
            pairs, field = [tuple(r.split('=>', 1))], 'query'
        else:
            name, path = spec.split('=', 1)
            field, pairs = 'jsCode', None
        cur = nodes[name]['parameters'][field]
        if pairs is None:
            new = open(os.path.join(ROOT, path), encoding='utf-8').read()
            if not cur.endswith('\n') and new.endswith('\n'):
                new = new.rstrip('\n')
            pairs = hunks(cur, new)
        for o, n in pairs:
            if cur.count(o) != 1:
                raise SystemExit('%s: старый кусок встречается %d раз: %s' % (name, cur.count(o), o[:120]))
            cur = cur.replace(o, n)
            edits.append({'node': name, 'field': 'parameters.' + field, 'old': o, 'new': n, 'why': A.why or A.about[:120]})
    out = {'about': A.about, w['name'].split(' ')[0]: {'id': w['id'], 'edits': edits}}
    t = json.dumps(out, ensure_ascii=False, indent=1) + '\n'
    for p in [os.path.join(ROOT, 'n8n', A.file)] + ([os.path.join(ROOT, 'studio', 'app', 'n8n_edits', A.app)] if A.app else []):
        open(p, 'w', encoding='utf-8').write(t)
    print('правок: %d (%s)' % (len(edits), ', '.join('%s %d' % (n, sum(e['node'] == n for e in edits)) for n in dict.fromkeys(e['node'] for e in edits))))


if __name__ == '__main__':
    sys.exit(main())
