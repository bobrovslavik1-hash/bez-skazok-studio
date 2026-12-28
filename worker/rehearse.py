"""Репетиция коротких (22.12, Главный план Л1, задача 72): вертикальная «запись» из длинного выпуска — чтобы первая живая запись прошла без сюрпризов.

Берём слова длинной записи (со всеми дублями и паузами) и её сценарий → выбираем крючок, 5 сюжетов (2–4 предложения с метками вставок подряд
и мнение своими словами после них) и концовку → куски записи (мс) и «ответ Claude» в виде КН1 (его разбирает тот же узел «Разбор коротких»).
Сервер монтажа вырезает эти куски из записи на Диске и поворачивает кадр в 9:16 (app.do_vertical_rehearse) — дальше обычный путь КН2 → КН3.

compose(words, script) — без видео и сети, проверка — worker/tests/rehearse_test.py. Рабочие выпуски не трогает."""
import re

import plan as MP
import ear as ME

MARK = re.compile(r'\[(\d+)\]')
SENT = re.compile(r'(?<=[.!?…»"”])\s+(?=(?:\[\d+\]\s*)*[«"“А-ЯЁA-Z0-9])')
FLAGS = ('fx_script_align', 'fx_hidden_pauses', 'cut_pauses', 'cut_retakes', 'fx_retake_window', 'fx_smart_anchors', 'fx_anchor_order')


def data_of(words, script):
    """Вход для plan.py: слова записи [[от, до, слово] мс], сценарий, переключатели как у новостей."""
    return {'ep': {'id': 'rehearse', 'direction_id': 'news', 'script': script},
            'tr': {'words': [{'start': w[0], 'end': w[1], 'text': w[2]} for w in words]},
            'ins': [], 'dirs': [dict({k: 'TRUE' for k in FLAGS}, id='news')], 'au': {}}


def said(words, script):
    P = MP.Plan(**data_of(words, script))
    P.run()
    return P, ME.Said(P)


def sentences(script):
    """Предложения сегментов: [(сегмент, текст с метками, метки)]; метки, стоящие отдельно, — к предложению перед ними."""
    out = []
    for si, sg in enumerate(script.get('segments') or []):
        for x in SENT.split(str(sg.get('text') or '')):
            x = x.strip()
            m = re.match(r'^((?:\[\d+\]\s*)+)(.*)$', x, re.S)
            if m and out and out[-1][0] == si:
                out[-1][1] += ' ' + m.group(1).strip()
                x = m.group(2).strip()
            if x:
                out.append([si, x])
    return [(si, x, MARK.findall(x)) for si, x in out]


def n_words(x):
    return len([w for w in MARK.sub(' ', x).split() if re.search(r'[0-9A-Za-zА-Яа-яЁё]', w)])


# шаблон кадра по виду вставки — как в «Промпт коротких» (КН1), «голос» и карточка — не чаще раза на сюжет (как в «Разбор коротких»)
LAY = {'source_media': 'split', 'wikimedia': 'split', 'stock': 'split', 'screenshot': 'window', 'post': 'window', 'card': 'window', 'map': 'window',
       'quote': 'card', 'number': 'card', 'callout': 'card'}


def cover_line(heading, n=26):
    """Строка обложки из заголовка сюжета: целые слова, до n знаков («ЧЕРНИГОВ: УДАР ПО ТОРГ» — 24.12)."""
    out = ''
    for w in str(heading or '').upper().split():
        if out and len(out) + 1 + len(w) > n:
            break
        out = (out + ' ' + w).strip()
    while ' ' in out and out.rsplit(' ', 1)[1].lower() in ('и', 'в', 'на', 'с', 'к', 'о', 'у', 'из', 'за', 'для', 'без', 'по', 'от', 'до', 'не'):
        out = out.rsplit(' ', 1)[0]
    return out.rstrip(' ,;:—–-')


def short_script(script, long_id, answer):
    """Ответ в виде КН1 → сценарий коротких, как его кладёт узел «Разбор коротких» (то, что нужно КН2, КН3 и монтажному столу)."""
    ins = {str(i.get('marker')): i for i in script.get('inserts') or [] if isinstance(i, dict) and i.get('kind') in LAY}      # схемы и плашки в короткие не идут
    lay, segs, stories = {}, [], []

    def seg(heading, text, rubric, opinion=()):
        n = 0
        for m in MARK.findall(text):
            if m in ins:
                lay[m] = LAY[ins[m]['kind']]
                n += lay[m] == 'card'
                if lay[m] == 'card' and n > 1:
                    lay[m] = 'split'
        text = MARK.sub(lambda z: z.group(0) if z.group(1) in ins else '', text)
        segs.append({'heading': heading, 'text': re.sub(r'\s+', ' ', text).strip(), 'opinion': list(opinion), 'rubric': rubric})
        return [m for m in MARK.findall(text)]
    if answer.get('hook'):
        seg('Крючок', answer['hook'], 'hook')
    for k, st in enumerate(answer['stories']):
        mk = seg(st['heading'], st['text'], '', st['opinion'])
        stories.append({'n': k + 1, 'from': st['from'], 'heading': st['heading'], 'markers': mk})
    if answer.get('outro'):
        seg('Концовка', answer['outro'], 'outro')
    title = 'РЕПЕТИЦИЯ — не публиковать'
    return {'title': title, 'yt_title': title, 'yt_description': title, 'tags': [], 'format': 'vertical', 'segments': segs, 'chapters': [], 'shorts': [],
            'inserts': [dict(ins[m], v_layout=lay[m]) for m in lay], 'claims': [], 'sources': {},
            'v': {'from': long_id, 'seconds': 170, 'wpm': 150, 'words': sum(n_words(x['text']) for x in segs), 'layouts': lay, 'stories': stories, 'warnings': [],
                  'cover': [cover_line(x['heading']) for x in stories[:2]], 'rehearsal': True}}


def compose(words, script, stories=5, target_words=230, target_s=170.0, long_id='', known=None):
    """→ {'pieces': [[от, до] мс записи], 'answer': как отвечает Claude в КН1, 'script': сценарий коротких, 'words': слова новой записи [[от, до, слово] мс]}"""
    P, S = known or said(words, script)
    good = {str(i.get('marker')) for i in script.get('inserts') or [] if isinstance(i, dict) and i.get('kind') in LAY}
    sents = [(si, x, [m for m in mk if m in good]) for si, x, mk in sentences(script)]
    # предложение → слова сценария у Said (S.sw — все слова сегментов подряд)
    k, rng, at_seg = 0, [], -1
    for si, x, mk in sents:
        while at_seg < si:             # заголовок сегмента у Said — тоже слова
            at_seg += 1
            k += len(ME.tokens(str((script['segments'][at_seg] or {}).get('heading') or '')))
        c = sum(len(ME.tokens(q)) for q in re.split(r'\[\d+\]', x))
        rng.append((k, k + c))
        k += c
    while at_seg < len(script.get('segments') or []) - 1:
        at_seg += 1
        k += len(ME.tokens(str((script['segments'][at_seg] or {}).get('heading') or '')))
    if k != len(S.sw):
        raise ValueError('слова сценария не сошлись: %d и %d' % (k, len(S.sw)))
    segs = script.get('segments') or []

    def read(i):
        """Предложение прочитано целиком: доля слов и первое/последнее слово записи."""
        a, b = rng[i]
        w = [S.s2w[x] for x in range(a, b) if S.s2w[x] >= 0]
        return (len(w) / max(1, b - a), S.wi[min(w)] if w else None, S.wi[max(w)] if w else None)
    R = [read(i) for i in range(len(sents))]
    pool = []
    want = target_words / stories
    for i in range(len(sents)):
        si = sents[i][0]
        for j in range(i + 1, min(len(sents), i + 6) + 1):
            w = list(range(i, j))
            if any(sents[x][0] != si for x in w):
                break
            if any(R[x][0] < 0.8 for x in w):
                break
            nw, mk = sum(n_words(sents[x][1]) for x in w), [m for x in w for m in sents[x][2]]
            if not want * 0.75 <= nw <= want * 1.3 or len(mk) < 2:
                continue
            a, b = R[i][1], R[j - 1][2]
            raw = (P.e[b] - P.s[a]) / 1000.0
            if raw > 60 or b <= a:
                continue
            last = j == len(sents) or sents[j][0] != si            # после текста сегмента — мнение своими словами
            nxt = R[j][1] if j < len(sents) and R[j][1] else (P.n - 1)
            own = (P.s[nxt] - P.e[b]) / 1000.0 if last and nxt else 0
            pool.append({'si': si, 'i': i, 'j': j, 'a': a, 'b': b, 'nxt': nxt if last else None, 'own': own, 'mk': mk[:4], 'nw': nw,
                         'score': min(len(set(mk)), 3) + (2.0 if own > 6 else 0) - abs(nw - want) / want + min(raw - nw / 2.5, 12) / 12})
    best, used = [], set()
    for c in sorted(pool, key=lambda c: -c['score']):
        if c['si'] in used or not str(segs[c['si']].get('heading') or '').strip():
            continue
        used.add(c['si'])
        best.append(c)
        if len(best) == stories:
            break
    if len(best) < 3:
        raise ValueError('годных сюжетов %d — нужно хотя бы 3' % len(best))
    best.sort(key=lambda c: c['i'])
    taken = {x for c in best for x in range(c['i'], c['j'])}

    def lone(rg, lo, hi, marks):
        for i in rg:
            if i not in taken and R[i][0] >= 0.9 and lo <= n_words(sents[i][1]) <= hi and (not marks or sents[i][2]):
                return i
        return None
    hook = next((x for x in (lone(range(len(sents)), 6, 16, True), lone(range(len(sents)), 6, 20, False)) if x is not None), None)
    outro = next((x for x in (lone(range(len(sents) - 1, -1, -1), 4, 14, False),) if x is not None), None)
    pieces, ws, at = [], [], 0

    def take(a, b, pad=250):
        """Слова записи a..b — кусок с тишиной по краям (не залезая на соседние слова)."""
        nonlocal at
        t0 = max(P.s[a] - pad, P.e[a - 1] if a else 0)
        t1 = min(P.e[b] + pad, P.s[b + 1] if b + 1 < P.n else P.e[b] + pad)
        t0, t1 = int(min(t0, P.s[a])), int(max(t1, P.e[b]))
        for x in range(a, b + 1):
            ws.append([at + P.s[x] - t0, at + P.e[x] - t0, P.t[x]])
        pieces.append([t0, t1])
        at += t1 - t0

    def opinion(c, need_ms):
        """Конец мнения: ≈ need_ms своей речи после фактов, до конца фразы, не заходя в следующий сюжет."""
        if c['nxt'] is None or c['own'] < 3:
            return c['b']
        end, t = c['b'], P.e[c['b']]
        for x in range(c['b'] + 1, c['nxt']):
            if P.s[x] - t > need_ms * 1.5:
                break
            if re.search(r'[.!?…]["»”]?$', str(P.t[x])):
                end = x
                if P.e[x] - t >= need_ms:
                    break
        return end
    facts_s = sum(c['nw'] for c in best) / 2.5 + 8
    need = max(6.0, min(16.0, (target_s - facts_s) / max(1, sum(1 for c in best if c['own'] >= 3)))) * 1000
    ans = {'title': 'Репетиция коротких', 'yt_title': 'Репетиция коротких', 'description': 'Репетиция — не публиковать.', 'hashtags': [], 'stories': []}
    if hook is not None:
        take(R[hook][1], R[hook][2])
        ans['hook'] = sents[hook][1]
    for c in best:
        b = opinion(c, need)
        take(c['a'], b)
        ops = [str(x) for x in (segs[c['si']].get('opinion') or [])][:2]
        ans['stories'].append({'from': c['si'], 'heading': str(segs[c['si']].get('heading') or '').strip(), 'text': ' '.join(sents[x][1] for x in range(c['i'], c['j'])),
                               'opinion': ops or ['своими словами']})
    if outro is not None:
        take(R[outro][1], R[outro][2])
        ans['outro'] = sents[outro][1]
    return {'pieces': pieces, 'answer': ans, 'script': short_script(script, long_id, ans), 'words': ws, 'raw_s': round(at / 1000.0, 1),
            'stories': [{k2: c[k2] for k2 in ('si', 'nw', 'own', 'mk')} for c in best]}


def fit(words, script, target_s=170.0, long_id=''):
    """Репетиция нужной длины: сколько слов взять, чтобы после вырезанных пауз и дублей вышло ближе всего к target_s."""
    import vertical as V
    known, best = said(words, script), None
    for tw in range(200, 341, 20):
        try:
            c = compose(words, script, target_words=tw, target_s=target_s, long_id=long_id, known=known)
        except ValueError:
            continue
        c['total_s'] = V.edit_plan([[w[0] / 1000.0, w[1] / 1000.0, w[2]] for w in c['words']], c['script'])['total']
        if best is None or abs(c['total_s'] - target_s) < abs(best['total_s'] - target_s):
            best = c
    if best is None:
        raise ValueError('из этой записи репетиция не собирается: мало прочитанных подряд сюжетов со вставками')
    return best


# ---------- видео: куски длинной записи → вертикальная «запись с телефона» ----------
def cut_vertical(src, pieces, out, headers='', cx=None, size=(2160, 3840), preset='ultrafast', step=None):
    """Куски горизонтальной записи (мс) → вертикальный файл, как с iPhone: кадр 9:16 вокруг лица, 4K, HEVC, 30 к/с, повёрнут меткой (в файле лежит
    боком, как снимает телефон). src — файл или ссылка Диска (headers — «Authorization: …»), берутся только нужные места. Возвращает длину, с."""
    import os
    import subprocess

    import vertical as V
    net = ['-headers', headers] if headers else []
    d = os.path.dirname(out)
    r = subprocess.run(['ffprobe', '-v', 'error'] + net + ['-select_streams', 'v:0', '-show_entries', 'stream=width,height:stream_side_data=rotation',
                                                           '-of', 'json', src], capture_output=True, text=True, timeout=180)
    import json
    st = (json.loads(r.stdout or '{}').get('streams') or [{}])[0]
    w, h = int(st.get('width') or 0), int(st.get('height') or 0)
    if not w or not h:
        raise V.VerticalError('репетиция: запись не открылась — ' + (r.stderr or '')[-200:])
    if any(abs(int(float(x.get('rotation') or 0))) % 180 == 90 for x in st.get('side_data_list') or []):
        w, h = h, w
    if cx is None:       # где лицо: кадр из середины первого длинного куска, центральная часть 9:16 шире не нужна — ищем на всём кадре
        cx = _face_x(src, net, pieces, d)
    cw = min(w, int(h * 9 / 16 / 2) * 2)
    x = int(min(max(0, cx * w - cw / 2), w - cw) / 2) * 2
    W, H = size
    parts = []
    for i, (a, b) in enumerate(pieces):
        p = os.path.join(d, 'reh_%02d.mov' % i)
        # transpose=2 кладёт кадр на бок, метка поворота ниже ставит его обратно — так снимает iPhone
        V.sh(['ffmpeg', '-y', '-v', 'error'] + net + ['-ss', '%.3f' % (a / 1000.0), '-t', '%.3f' % ((b - a) / 1000.0), '-i', src,
              '-vf', f'crop={cw}:{h}:{x}:0,scale={W}:{H}:flags=bilinear,fps=30,setsar=1,transpose=2,format=yuv420p',
              '-c:v', 'libx265', '-preset', preset, '-crf', '22', '-tag:v', 'hvc1', '-x265-params', 'log-level=error',
              '-color_primaries', 'bt709', '-color_trc', 'bt709', '-colorspace', 'bt709', '-c:a', 'aac', '-b:a', '192k', '-ar', '48000', '-ac', '2', p], timeout=7200)
        parts.append(p)
        if step:
            step(i + 1, len(pieces))
    lst = os.path.join(d, 'reh.txt')
    with open(lst, 'w', encoding='utf-8') as f:
        f.write(''.join("file '%s'\n" % p for p in parts))
    flat = os.path.join(d, 'reh_flat.mov')
    V.sh(['ffmpeg', '-y', '-v', 'error', '-f', 'concat', '-safe', '0', '-i', lst, '-c', 'copy', flat], timeout=1800)
    V.sh(['ffmpeg', '-y', '-v', 'error', '-display_rotation:v:0', '-90', '-i', flat, '-c', 'copy', '-tag:v', 'hvc1', out], timeout=1800)
    for p in parts + [lst, flat]:
        os.remove(p)
    return V.probe(out)['duration']


def _face_x(src, net, pieces, d):
    """Середина лица по ширине горизонтального кадра (0…1); не нашлось — середина кадра."""
    import os
    import subprocess

    import vertical as V
    a, b = max(pieces, key=lambda z: z[1] - z[0])
    p = os.path.join(d, 'reh_face.mp4')
    try:
        subprocess.run(['ffmpeg', '-y', '-v', 'error'] + net + ['-ss', '%.3f' % (a / 1000.0), '-t', '4', '-i', src, '-an', '-vf', 'scale=960:-2,fps=5',
                       '-c:v', 'libx264', '-preset', 'ultrafast', p], capture_output=True, timeout=300, check=True)
        f = V.detect_face(p, n=5, size=(960, 540))
        return float(f['cx']) if f else 0.5
    except Exception:  # noqa — лицо не нашлось: середина
        return 0.5
    finally:
        if os.path.exists(p):
            os.remove(p)
