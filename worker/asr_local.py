#!/usr/bin/env python3
"""Точные слова (15.12, задача 50; план «Конвейер», шаг 1). Второй распознаватель на сервере монтажа — GigaAM-v3 E2E CTC
(Сбер, лицензия MIT) через onnx-asr (ONNX Runtime, без torch), int8 ≈ 0,25 ГБ, бесплатно.

Зачем. AssemblyAI на запинках растягивает одно слово на 4–5 с («пригородной» 4,5 с, «Главное» 4,4 с): повтор, обрыв и пауза
оказываются внутри слова и пропадают из слов — «Монтажный план» их не видит (14.12: 1:56, 2:57). GigaAM отдаёт метки токенов
кадрами по 40 мс: второй заход — отдельные слова, пауза — пустые кадры. Правилами поверх растянутых слов это не починить.

Как устроено.
  • `python asr_local.py run <звук> <итог.json> [--state DIR]` — отдельный процесс: память освобождается сразу, сбой не трогает
    сервер монтажа. Звук → куски 6–20 с по самым тихим местам → GigaAM → слова {text, start, end, confidence} в мс записи.
    Сервер монтажа запускает его сразу после «Звука для расшифровки» — параллельно AssemblyAI.
  • `python asr_local.py fetch [--state DIR]` — только скачать модель (сервер монтажа делает это сам после запуска).
  • `merge(слова AssemblyAI, слова GigaAM, тишина)` — сверка «хирургически»: меняются только подозрительные места, остальные
    слова — AssemblyAI как есть (имена, числа, вставки, субтитры — без изменений):
      1) слова сопоставляются по порядку и времени (окончания и обрывы — с допуском, как ключи «Монтажного плана»);
      2) растянутое слово AssemblyAI (≥ 1 с и в 1,8 раза дольше нормы — то же правило, что в плане) и слово, которое
         AssemblyAI поставил дальше чем на 0,3 с от того же слова у GigaAM, получают время GigaAM;
      3) лишние слова GigaAM внутри растянутого слова (второй заход, обрыв, повтор) вставляются; внутри обычного слова — нет
         (это то же слово, разбитое иначе); паразиты («э», «мм») — никогда;
      4) слова GigaAM в паузе между словами AssemblyAI вставляются, только если это «эхо» — то же слово сказано рядом
         (брошенный заход «Днепр, удары по пригородн…»); шум и вдох паузу не рвут.
    Сбой, нет модели, долго — К5 берёт слова AssemblyAI как есть (запасной ход).
"""
import bisect
import difflib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time

MODEL = os.environ.get('LOCAL_ASR_MODEL', 'gigaam-v3-e2e-ctc')
QUANT = os.environ.get('LOCAL_ASR_QUANT', 'int8')          # '' — полная точность (fp32, ≈1 ГБ)
THREADS = int(os.environ.get('LOCAL_ASR_THREADS', '3') or 3)   # 4 ядра у сервера: одно оставляем остальному
BATCH = int(os.environ.get('LOCAL_ASR_BATCH', '2') or 2)
SR = 16000
GAP_S = 0.35   # токены одного слова идут подряд; пауза больше — это уже другое слово (или запинка внутри слова — её и надо видеть)

# ---------- слова: ключи как в «Монтажном плане» (К5, rkey / lat2cyr) ----------
LAT = {'a': 'а', 'b': 'б', 'c': 'к', 'd': 'д', 'e': 'е', 'f': 'ф', 'g': 'г', 'h': 'х', 'i': 'и', 'j': 'дж', 'k': 'к', 'l': 'л', 'm': 'м',
       'n': 'н', 'o': 'о', 'p': 'п', 'q': 'к', 'r': 'р', 's': 'с', 't': 'т', 'u': 'у', 'v': 'в', 'w': 'в', 'x': 'кс', 'y': 'й', 'z': 'з'}
FILLERS = {'э', 'ээ', 'эээ', 'эм', 'эмм', 'ммм', 'мм', 'м', 'хм', 'гм', 'ам', 'ы', 'ыы', 'аа', 'ааа', 'ну-у'}


def norm_word(t):
    return re.sub(r'[\W_]+', '', str(t or '').lower().replace('ё', 'е'))


def lat2cyr(w):
    w = str(w)
    for a, b in (('ee', 'и'), ('ea', 'и'), ('oo', 'у'), ('sh', 'ш'), ('ch', 'ч'), ('th', 'т'), ('ph', 'ф')):
        w = w.replace(a, b)
    w = re.sub(r'c(?=[eiy])', 'с', w)
    return re.sub(r'[a-z]', lambda m: LAT.get(m.group(0), m.group(0)), w)


def rkey(w):
    x = lat2cyr(norm_word(w))
    x = re.sub('[йиыеэяю]', 'и', x)
    x = re.sub('[оа]', 'а', x)
    x = re.sub('[ьъ]', '', x)
    return x if len(x) <= 3 else x[:5]


def letters(t):
    return len(norm_word(t))


def need(t):
    """Сколько мс нужно на слово (как в «Монтажном плане»): 75 мс на букву + 120."""
    return 75 * letters(t) + 120


def stretched(w):
    d = int(w.get('end') or 0) - int(w.get('start') or 0)
    return d >= 1000 and d >= 1.8 * need(w.get('text'))


def sim(a, b):
    """Похожесть двух слов 0…1: то же слово — 1; тот же ключ (окончание) — 0,9; обрыв («пригородн» / «пригородной») — 0,8."""
    a, b = norm_word(a), norm_word(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    ka, kb = rkey(a), rkey(b)
    if ka == kb and len(ka) >= 3:
        return 0.9
    if min(len(a), len(b)) >= 4 and (a.startswith(b) or b.startswith(a)):
        return 0.8
    if a.isdigit() != b.isdigit():
        return 0.0
    r = difflib.SequenceMatcher(None, lat2cyr(a), lat2cyr(b)).ratio()
    return r if r >= 0.6 else 0.0


# ---------- сопоставление по порядку: самая тяжёлая цепочка пар (i ↑, j ↑) ----------
def align(A, G):
    """A, G — слова по времени. Вернёт {номер слова A: номер слова G}. Пара — похожие слова рядом по времени
    (слово G — в пределах слова A ± 1,5 с; короткие слова, до 2 букв, — ± 0,6 с). Вес — похожесть минус чуть-чуть за расстояние,
    поэтому из двух одинаковых слов («Главное … главное») берётся ближайшее к началу слова A."""
    gs = [int(g['start']) for g in G]
    pairs = []
    for i, a in enumerate(A):
        a_s, a_e = int(a['start']), int(a['end'])
        pad = 600 if letters(a.get('text')) <= 2 else 1500
        lo, hi = a_s - pad, a_e + pad
        j = bisect.bisect_left(gs, lo - 4000)
        while j < len(G) and gs[j] <= hi:
            g = G[j]
            gc = (int(g['start']) + int(g['end'])) / 2.0
            if lo <= gc <= hi:
                s = sim(a.get('text'), g.get('text'))
                if s >= 0.5:
                    pairs.append((i, j, s - min(abs(int(g['start']) - a_s), 5000) / 50000.0))
            j += 1
    m = len(G)
    tree = [(0.0, -1)] * (m + 1)

    def query(j):   # лучшее по j' < j
        best, k = (0.0, -1), j
        while k > 0:
            if tree[k][0] > best[0]:
                best = tree[k]
            k -= k & -k
        return best

    def update(j, val):
        k = j + 1
        while k <= m:
            if val[0] > tree[k][0]:
                tree[k] = val
            k += k & -k

    val, prev, best_end = [0.0] * len(pairs), [-1] * len(pairs), (0.0, -1)
    p = 0
    while p < len(pairs):
        row = []
        i = pairs[p][0]
        while p < len(pairs) and pairs[p][0] == i:
            row.append(p)
            p += 1
        for q in row:   # сначала все пары строки i, потом обновление — так цепочка не берёт два слова G для одного A
            b = query(pairs[q][1])
            val[q], prev[q] = b[0] + pairs[q][2], b[1]
        for q in row:
            update(pairs[q][1], (val[q], q))
            if val[q] > best_end[0]:
                best_end = (val[q], q)
    match, q = {}, best_end[1]
    while q >= 0:
        match[pairs[q][0]] = pairs[q][1]
        q = prev[q]
    return match


# ---------- сверка ----------
def _refine(s, e, sil_a, sil):
    """Время слова GigaAM уточняется по карте тишины: начало — конец тишины прямо перед словом (до 0,3 с), иначе −40 мс;
    конец — начало тишины после слова (до 0,45 с), иначе +100 мс (метки CTC — пики, звук слова чуть шире)."""
    s, e = int(s), int(e)
    if sil:
        k = bisect.bisect_right(sil_a, s + 40) - 1
        s2 = s - 40
        if k >= 0 and sil[k][1] <= s + 40 and sil[k][1] >= s - 300:
            s2 = int(sil[k][1])
        k2 = bisect.bisect_left(sil_a, e - 40)
        e2 = e + 100
        if k2 < len(sil) and sil[k2][0] <= e + 450:
            e2 = int(sil[k2][0])
        s, e = s2, max(e2, s2 + 40)
    else:
        s, e = s - 40, e + 100
    return max(0, s), e


def alone(G, silences=None):
    """Слова только от GigaAM (AssemblyAI не ответил, 28.12, задача 96): время — по карте тишины, слово на слово не заходит, вид — как у AssemblyAI."""
    sil = sorted([int(a), int(b)] for a, b in (silences or []))
    sil_a, out = [x[0] for x in sil], []
    for g in sorted(G, key=lambda w: (int(w['start']), int(w['end']))):
        s, e = _refine(g['start'], g['end'], sil_a, sil)
        if out and s < out[-1]['end']:      # соседи сошлись — граница посередине между метками
            m = max(out[-1]['start'] + 40, min(int(g['start']), (out[-1]['end'] + s) // 2))
            out[-1]['end'], s = m, m
        out.append({'text': g['text'], 'start': s, 'end': max(e, s + 40), 'confidence': g.get('confidence'), 'src': 'g', **({'cont': True} if g.get('cont') else {})})
    return out


def merge(A, G, silences=None):
    """Слова AssemblyAI (A) + слова GigaAM (G) → (слова для «Монтажного плана», отчёт). Время — мс записи.
    Слова A сохраняют все свои поля (speaker и т. п.); поменялось время — src: 'gigaam-time'; вставленные — src: 'gigaam'."""
    A = sorted([dict(w) for w in (A or []) if isinstance(w, dict) and w.get('text') is not None and w.get('start') is not None
                and w.get('end') is not None], key=lambda w: int(w['start']))
    G = sorted([dict(w) for w in (G or []) if isinstance(w, dict) and norm_word(w.get('text')) and w.get('start') is not None
                and w.get('end') is not None], key=lambda w: int(w['start']))
    rep = {'a_words': len(A), 'g_words': len(G), 'matched': 0, 'retimed': [], 'inserted': [], 'stretched': 0}
    if not A or not G:
        rep.update(note='нет слов для сверки' if A else 'нет слов AssemblyAI', retimed_n=0, inserted_n=0)
        return [dict(w) for w in A], rep
    sil = sorted([[int(a), int(b)] for a, b in (silences or []) if b > a])
    sil_a = [x[0] for x in sil]
    match = align(A, G)
    rep['matched'] = len(match)
    used = set(match.values())
    out = []
    for i, a in enumerate(A):
        w = dict(a)
        st = stretched(a)
        rep['stretched'] += 1 if st else 0
        j = match.get(i)
        if j is not None:
            g = G[j]
            far = abs(int(g['start']) - int(a['start'])) > 300 and letters(a.get('text')) >= 3
            if st or far:
                s, e = _refine(g['start'], g['end'], sil_a, sil)
                w['start'], w['end'], w['src'] = s, e, 'gigaam-time'
                rep['retimed'].append({'at': int(a['start']), 'text': str(a.get('text'))[:40], 'was': [int(a['start']), int(a['end'])],
                                       'now': [s, e], 'why': 'растянутое' if st else 'не на месте'})
        out.append(w)
    # лишние слова GigaAM: где они — внутри слова A (растянутого / обычного) или в паузе
    a_s = [int(a['start']) for a in A]

    def inside(gc):
        k = bisect.bisect_right(a_s, gc) - 1
        if k >= 0 and int(A[k]['end']) >= gc - 30:
            return k
        return None

    def fill_ok(g, min_conf=0.35):
        t = norm_word(g.get('text'))
        c = g.get('confidence')
        return bool(t) and t not in FILLERS and (c is None or c >= min_conf)

    runs, cur = [], []   # подряд идущие лишние слова G в паузах — кандидаты «эхо»
    for j, g in enumerate(G):
        if j in used:
            if cur:
                runs.append(cur)
                cur = []
            continue
        gc = (int(g['start']) + int(g['end'])) / 2.0
        k = inside(gc)
        if k is not None:
            if cur:
                runs.append(cur)
                cur = []
            if stretched(A[k]) and fill_ok(g):
                s, e = _refine(g['start'], g['end'], sil_a, sil)
                out.append({'text': g['text'], 'start': s, 'end': e, 'confidence': g.get('confidence'), 'src': 'gigaam'})
                rep['inserted'].append({'at': s, 'text': str(g['text'])[:40], 'why': 'в растянутом слове «%s»' % str(A[k].get('text'))[:30]})
            continue
        cur.append(j)
    if cur:
        runs.append(cur)
    for run in runs:   # эхо: то же слово (ключ) сказано рядом — до 15 слов A после (≤ 20 с) или 8 до (≤ 10 с)
        t0 = int(G[run[0]]['start'])
        k0 = bisect.bisect_left(a_s, t0)
        near = [rkey(A[k].get('text')) for k in range(k0, min(len(A), k0 + 15)) if int(A[k]['start']) - t0 <= 20000]
        near += [rkey(A[k].get('text')) for k in range(max(0, k0 - 8), k0) if t0 - int(A[k]['end']) <= 10000]
        near = set(x for x in near if len(x) >= 3)
        content = [j for j in run if letters(G[j].get('text')) >= 3 and norm_word(G[j].get('text')) not in FILLERS]
        echo = [j for j in content if rkey(G[j].get('text')) in near]
        if not echo or len(echo) < 0.5 * len(content) or not all(fill_ok(G[j], 0.5) for j in echo):
            continue
        for j in run:
            g = G[j]
            if not fill_ok(g):
                continue
            s, e = _refine(g['start'], g['end'], sil_a, sil)
            out.append({'text': g['text'], 'start': s, 'end': e, 'confidence': g.get('confidence'), 'src': 'gigaam'})
            rep['inserted'].append({'at': s, 'text': str(g['text'])[:40], 'why': 'эхо в паузе'})
    out.sort(key=lambda w: (int(w['start']), int(w['end'])))
    for k in range(1, len(out)):   # без наложений: конец слова — не позже начала следующего
        if int(out[k]['start']) < int(out[k - 1]['end']):
            out[k - 1]['end'] = max(int(out[k - 1]['start']) + 30, int(out[k]['start']))
            if int(out[k]['start']) < int(out[k - 1]['start']) + 30:
                out[k]['start'] = int(out[k - 1]['start']) + 30
                out[k]['end'] = max(int(out[k]['end']), int(out[k]['start']) + 30)
    rep['retimed_n'], rep['inserted_n'] = len(rep['retimed']), len(rep['inserted'])
    far_n = sum(1 for x in rep['retimed'] if x.get('why') == 'не на месте')
    rep['far_n'] = far_n
    rep['retimed'], rep['inserted'] = rep['retimed'][:60], rep['inserted'][:60]
    # предохранители: если распознавания «не сходятся» целиком (сдвиг времени, другая запись, модель ошиблась), правок слишком
    # много — это не запинки, а сбой. Тогда слова AssemblyAI как есть, в отчёте — почему.
    why = ''
    if len(A) >= 200 and rep['matched'] < 0.5 * len(A):
        why = 'совпало меньше половины слов (%d из %d)' % (rep['matched'], len(A))
    elif rep['matched'] >= 200 and far_n > 0.08 * rep['matched']:
        why = 'у %d слов время расходится больше 0,3 с — похоже на сдвиг' % far_n
    elif rep['inserted_n'] > max(30, 0.04 * len(A)):
        why = 'слишком много лишних слов (%d)' % rep['inserted_n']
    if why:
        rep['suspect'] = why
        return [dict(w) for w in A], rep
    return out, rep


# ---------- распознавание ----------
def model_dir(state=None, model=MODEL, quant=QUANT):
    return os.path.join(state or os.environ.get('STATE_DIR', '/data/state'), 'models', model + ('-' + quant if quant else ''))


def load(state=None, model=MODEL, quant=QUANT, threads=THREADS):
    """Модель из папки состояния (том сервера переживает пересборку). Нет — скачать с Hugging Face во временную папку
    и переименовать (недокачанная папка не считается моделью)."""
    import onnx_asr
    import onnxruntime as rt
    so = rt.SessionOptions()
    so.intra_op_num_threads = max(1, int(threads))
    so.inter_op_num_threads = 1
    d = model_dir(state, model, quant)
    if os.path.isdir(d):
        return onnx_asr.load_model(model, path=d, quantization=quant or None, sess_options=so).with_timestamps()
    os.makedirs(os.path.dirname(d), exist_ok=True)
    tmp = '%s.part-%d' % (d, os.getpid())
    err = None
    for k in range(3):   # Hugging Face иногда отвечает 429/5xx — три попытки с паузой
        shutil.rmtree(tmp, ignore_errors=True)
        try:
            m = onnx_asr.load_model(model, path=tmp, quantization=quant or None, sess_options=so)
            break
        except Exception as e:  # noqa
            err = e
            print('модель не скачалась (попытка %d): %s' % (k + 1, why(e)), flush=True)
            time.sleep(10 * (k + 1))
    else:
        shutil.rmtree(tmp, ignore_errors=True)
        raise RuntimeError('модель не скачалась с Hugging Face: ' + why(err))
    try:
        os.replace(tmp, d)
    except OSError:   # параллельно скачала другая копия — берём её
        shutil.rmtree(tmp, ignore_errors=True)
    return m.with_timestamps()


def why(e):
    """Ошибка с причинами по цепочке (onnx-asr прячет ответ Hugging Face в __cause__)."""
    parts, seen = [], 0
    while e is not None and seen < 4:
        parts.append('%s: %s' % (type(e).__name__, str(e)[:300]))
        e = e.__cause__ or e.__context__
        seen += 1
    return ' ← '.join(parts)


def decode(path):
    import numpy as np
    p = subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-vn', '-ac', '1', '-ar', str(SR), '-f', 's16le', 'pipe:1'],
                       capture_output=True, timeout=1800)
    if p.returncode != 0:
        raise RuntimeError('ffmpeg: ' + p.stderr.decode('utf-8', 'ignore')[-300:])
    return np.frombuffer(p.stdout, dtype=np.int16)


def spans(x, min_s=6.0, max_s=20.0):
    """Куски 6–20 с, граница — в самом тихом месте окна (громкость окнами 20 мс, сглаживание 200 мс): слова не режутся."""
    import numpy as np
    hop = SR // 50
    n = len(x) // hop
    if n <= 0:
        return []
    db = np.empty(n, dtype=np.float32)
    for k in range(0, n, 3000):
        fr = x[k * hop:min(n, k + 3000) * hop].reshape(-1, hop).astype(np.float32)
        db[k:k + len(fr)] = 10.0 * np.log10((fr * fr).mean(axis=1) + 1.0)
    sm = np.convolve(db, np.ones(10, dtype=np.float32) / 10.0, mode='same')
    res, a, mn, mx = [], 0, int(min_s * 50), int(max_s * 50)
    while n - a > mx:
        lo, hi = a + mn, a + mx
        cut = lo + int(np.argmin(sm[lo:hi]))
        res.append((a, cut))
        a = cut
    res.append((a, n))
    return [(s * hop / SR, e * hop / SR) for s, e in res if e - s >= 10]


def seg_words(seg):
    """Токены куска (у e2e — части слов, слово начинается с пробела; у словаря по буквам — пробел отдельным токеном)
    → слова {text, start, end, confidence} в мс записи. Уверенность — exp(среднее log p токенов)."""
    toks = list(getattr(seg, 'tokens', None) or [])
    ts = list(getattr(seg, 'timestamps', None) or [])
    te = list(getattr(seg, 'end_timestamps', None) or [])
    lp = list(getattr(seg, 'logprobs', None) or [])
    base = float(getattr(seg, 'start', 0.0) or 0.0)
    words, cur = [], None
    for i, t in enumerate(toks):
        if t is None:
            continue
        st = base + (ts[i] if i < len(ts) else 0.0)
        en = base + (te[i] if i < len(te) else (ts[i] + 0.04 if i < len(ts) else 0.04))
        p = lp[i] if i < len(lp) else None
        if not t.strip():
            if cur:
                words.append(cur)
            cur = None
            continue
        if t.startswith(' ') or cur is None or st - cur['e'] > GAP_S:   # пауза между токенами — новое слово, даже без пробела
            if cur:
                words.append(cur)
            cur = {'text': t.strip(), 's': st, 'e': en, 'lp': [p] if p is not None else [], 'cont': cur is not None and not t.startswith(' ')}
        else:
            cur['text'] += t
            cur['e'] = max(cur['e'], en)
            if p is not None:
                cur['lp'].append(p)
    if cur:
        words.append(cur)
    res = []
    for w in words:
        if not norm_word(w['text']):   # знак препинания отдельным токеном — к предыдущему слову
            if res:
                res[-1]['text'] += w['text']
            continue
        conf = math.exp(sum(w['lp']) / len(w['lp'])) if w['lp'] else None
        res.append({'text': w['text'], 'start': int(round(w['s'] * 1000)), 'end': int(round(w['e'] * 1000)),
                    'confidence': round(min(1.0, conf), 3) if conf is not None else None, **({'cont': True} if w.get('cont') else {})})      # cont — продолжение того же слова после паузы (02.01)
    return res


def _write(path, obj):
    tmp = path + '.tmp-%d' % os.getpid()
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False)
    os.replace(tmp, path)


def _peak_mb():
    try:
        import resource
        return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0)
    except Exception:  # noqa
        return None


def run(audio, out, state=None, model=MODEL, quant=QUANT, threads=THREADS):
    t0 = time.time()
    size = os.path.getsize(audio) if os.path.isfile(audio) else None
    _write(out, {'status': 'running', 'pid': os.getpid(), 'started': t0, 'model': model, 'audio_size': size})
    try:
        import numpy as np
        m = load(state, model, quant, threads)
        t1 = time.time()
        x = decode(audio)
        dur = len(x) / float(SR)
        sp = spans(x)
        xf = x.astype(np.float32) / 32768.0
        del x
        words = []
        for seg in m.recognize_segments(xf, sp, sample_rate=SR, batch_size=BATCH):
            words += seg_words(seg)
        words.sort(key=lambda w: (w['start'], w['end']))
        took = time.time() - t1
        res = {'status': 'done', 'model': model + ('-' + quant if quant else ''), 'words': words, 'audio_s': round(dur, 1),
               'load_s': round(t1 - t0, 1), 'asr_s': round(took, 1), 'speed_x': round(dur / took, 1) if took > 0 else None,
               'chunks': len(sp), 'peak_mb': _peak_mb(), 'audio_size': size}
    except Exception as e:  # noqa — сервер монтажа увидит ошибку и возьмёт слова AssemblyAI
        res = {'status': 'error', 'error': why(e)[-1200:], 'model': model, 'audio_size': size,
               'peak_mb': _peak_mb()}
    res.update(pid=os.getpid(), started=t0, finished=time.time())
    _write(out, res)
    return res


def fetch(state=None, model=MODEL, quant=QUANT):
    d = model_dir(state, model, quant)
    if os.path.isdir(d):
        print('модель уже есть:', d, flush=True)
        return True
    t0 = time.time()
    load(state, model, quant, 1)
    print('модель скачана за %.0f с: %s' % (time.time() - t0, d), flush=True)
    return True


def main(argv):
    import argparse
    ap = argparse.ArgumentParser(description='GigaAM на сервере монтажа: точные слова для «Монтажного плана»')
    ap.add_argument('cmd', choices=['run', 'fetch'])
    ap.add_argument('audio', nargs='?')
    ap.add_argument('out', nargs='?')
    ap.add_argument('--state', default=None)
    ap.add_argument('--model', default=MODEL)
    ap.add_argument('--quant', default=QUANT)
    ap.add_argument('--threads', type=int, default=THREADS)
    a = ap.parse_args(argv)
    if a.cmd == 'fetch':
        return 0 if fetch(a.state, a.model, a.quant) else 1
    if not a.audio or not a.out:
        ap.error('run: нужны <звук> и <итог.json>')
    r = run(a.audio, a.out, a.state, a.model, a.quant, a.threads)
    print(json.dumps({k: v for k, v in r.items() if k != 'words'}, ensure_ascii=False), flush=True)
    return 0 if r.get('status') == 'done' else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
