"""Удержание подробно (10.12, «Аналитик», шаг 4; переключатель «Удержание подробно», fx_retention_plus). Код, без ИИ.

YouTube отдаёт кривую удержания ровно 100 точками на любой ролик: у 30-минутного выпуска точка — каждые 18 с, у 25-минутного — 15 с.
Точнее внутри точки — только по нашим данным (что было на экране и что сказано). Здесь:
- все точки с секундами: доля зрителей, относительно похожих роликов YouTube (0,5 — медиана), где начинают (startedWatching)
  и где бросают (stoppedWatching), кривая без рекламы (organic) — сырьё приходит от n8n «К8-Р»;
- горячие места: 3–5 самых резких падений (сверх обычного спада вокруг), 2–3 места, где кривая росла (пересмотры), где больше
  всего бросают и куда перематывают — у каждого секунды, глава, вставка на экране, фраза и речь (паразиты, запинки, паузы);
- сюжеты на кривой: главы (meta.chapters_text) → потеря зрителей в минуту, с какой минуты сюжета уход ускоряется, темп речи;
  сильнейший сюжет и что после него; «голые» куски — ведущий без вставок дольше 20 с — против ухода в них;
- признаки выпуска для месячного пакета: вступление до первого сюжета, первая вставка, вставок в минуту, средняя длина плана,
  доля ведущего во весь кадр, длины сюжетов, слов в минуту, паузы, «крючок» (точки 1–3) и что в нём сказано.

Время. Слова (edl.words), вставки (edl.inserts at_ms), паразиты и запинки (studio_speech fillers/stumbles ms) и главы
(chapters_text) — уже во времени готового ролика, как на YouTube: К5 считает план с вклейками «Радар». Сами вклейки (edl.gaps
[{at_ms, dur_ms}]) и остановки К9 (stops ms — по кускам записи) — во времени БЕЗ вклеек: к ним прибавляются вклейки до момента.
Заставка идёт поверх первых секунд и время не сдвигает. Длина ролика (meta.stats.total_ms) — замер готового файла.
"""
import logging
import re
import statistics

from . import db

log = logging.getLogger('studio.retplus')
BARE_S = 20            # «голый» кусок: ведущий без вставок дольше 20 с
INTRO_S = 3.6          # заставка поверх первых секунд (worker INTRO_S) — кадр закрыт
HOOK_PTS = 3           # «крючок» = точки 1–3 (у 30-минутного — первые ~54 с)
TAIL_PTS = 3           # последние точки — конец ролика и энд-карта: там уходят все, горячими не считаем
WORD_RE = re.compile(r'[a-zа-яё0-9]+', re.I)
STOP = set('и в во не на что с со как а но то это по к ко у из за от до же ли бы же или о об для при над под он она они мы вы я ты его её их '
           'там тут так уже ещё вот был была были будет есть нет да'.split())


def on(direction_id: str, ws: str = 'main') -> bool:
    d = db.q1('SELECT fx_retention_plus FROM studio_directions WHERE workspace_id = %s AND id = %s', (ws, direction_id or 'news')) or {}
    return str(d.get('fx_retention_plus') or 'FALSE').upper() == 'TRUE'


def mmss(sec) -> str:
    sec = int(round(sec or 0))
    return f'{sec // 3600}:{sec % 3600 // 60:02d}:{sec % 60:02d}' if sec >= 3600 else f'{sec // 60}:{sec % 60:02d}'


def _f(v):
    try:
        return float(v) if v is not None and str(v).strip() != '' else None
    except (TypeError, ValueError):
        return None


def chapters(text: str) -> list:
    """«0:00 Вступление\\n2:18 Сюжет…» → [(сек, заголовок)] по возрастанию."""
    out = []
    for line in str(text or '').splitlines():
        m = re.match(r'\s*(\d{1,2}):(\d{2})(?::(\d{2}))?\s+(.+)', line)
        if m:
            sec = int(m.group(1)) * 60 + int(m.group(2)) if m.group(3) is None else int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3))
            out.append((sec, m.group(4).strip()[:80]))
    return sorted(out)


# ---------- время: готовый ролик без вклеек ↔ YouTube ----------
class Timeline:
    def __init__(self, edl: dict):
        edl = edl if isinstance(edl, dict) else {}
        self.gaps = sorted((float(g.get('at_ms') or 0) / 1000.0, float(g.get('dur_ms') or 0) / 1000.0)
                           for g in (edl.get('gaps') or []) if isinstance(g, dict) and _f(g.get('dur_ms')))

    def yt(self, s: float) -> float:
        """Секунда ролика без вклеек (вклейки, остановки К9) → секунда на YouTube."""
        return s + sum(d for a, d in self.gaps if a <= s + 1e-6)

    def raw(self, y: float):
        """Секунда YouTube → секунда без вклеек; внутри вклейки — None."""
        add = 0.0
        for a, d in self.gaps:
            if y < a + add:
                break
            if y < a + add + d:
                return None
            add += d
        return y - add

    def gap_spans(self) -> list:
        out, add = [], 0.0
        for a, d in self.gaps:
            out.append((a + add, a + add + d))
            add += d
        return out


def _words(edl: dict) -> list:
    """edl.words: [[s, e, w]] (К5) или [{s, e, w}] → [(s_сек, e_сек, слово)], время — как на YouTube (с вклейками)."""
    out = []
    for w in (edl or {}).get('words') or []:
        if isinstance(w, (list, tuple)) and len(w) >= 3:
            s, e, t = w[0], w[1], w[2]
        elif isinstance(w, dict):
            s, e, t = w.get('s'), w.get('e'), w.get('w') or w.get('text')
        else:
            continue
        if _f(s) is not None:
            out.append((float(s) / 1000.0, float(_f(e) or s) / 1000.0, str(t or '')))
    return out


def _inserts(edl: dict, tl: Timeline) -> list:
    """Вставки во времени YouTube: [(начало, конец, вид, подпись)]; заставку «Радар» (stinger) не считаем — она во вклейке."""
    out = []
    for i in (edl or {}).get('inserts') or []:
        if not isinstance(i, dict) or _f(i.get('at_ms')) is None:
            continue
        kind = str(i.get('kind') or '')
        if kind == 'stinger':
            continue
        a = float(i['at_ms']) / 1000.0   # план К5 — уже с вклейками
        d = float(_f(i.get('dur_ms')) or 6000) / 1000.0
        lab = str(i.get('label') or i.get('title') or i.get('heading') or i.get('quote') or i.get('number') or i.get('query') or '')[:60]
        out.append((a, a + d, kind, lab))
    return sorted(out)


def _union(spans: list) -> list:
    out = []
    for a, b in sorted(spans):
        if out and a <= out[-1][1] + 0.05:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def _ratio_at(pts: list, sec: float) -> float | None:
    """Доля зрителей в секунду sec (линейно между точками)."""
    if not pts:
        return None
    if sec <= pts[0]['sec']:
        return pts[0]['r']
    for a, b in zip(pts, pts[1:]):
        if a['sec'] <= sec <= b['sec']:
            k = (sec - a['sec']) / max(1e-6, b['sec'] - a['sec'])
            return a['r'] + (b['r'] - a['r']) * k
    return pts[-1]['r']


def _loss(pts, a, b):
    """Потеря зрителей на отрезке: п.п. в минуту (от всех, кто начал) и % в минуту от тех, кто был в начале отрезка."""
    ra, rb = _ratio_at(pts, a), _ratio_at(pts, b)
    mins = max(1e-6, (b - a) / 60.0)
    if ra is None or rb is None:
        return None, None
    return round((ra - rb) * 100 / mins, 2), (round((ra - rb) / ra * 100 / mins, 2) if ra > 0 else None)


# ---------- главное ----------
def analyze(curve: list, duration, edl: dict | None = None, meta: dict | None = None, passport: dict | None = None,
            speech: dict | None = None, organic: list | None = None) -> dict:
    """Кривая (точки [x, r, rel, начали, бросили]) + монтажный план + речь → точки с секундами, горячие места, сюжеты, «голые»
    куски, речь на кривой, признаки выпуска. Нет длины ролика — только точки без секунд."""
    from .ytdeep import starts
    curve, organic = starts(curve), starts(organic) if organic else organic      # 30.12: число точки — сколько дошло до НАЧАЛА куска, а не до конца
    edl, meta, speech = edl or {}, meta or {}, speech or {}
    dur = _f(duration) or 0
    if not dur:
        st = meta.get('stats') if isinstance(meta.get('stats'), dict) else {}
        dur = (_f(st.get('total_ms')) or 0) / 1000.0 or _f((meta.get('v_result') or {}).get('duration') if isinstance(meta.get('v_result'), dict) else None) or 0   # короткие: длина — в итоге сборки (29.12)
    pts = []
    for i, p in enumerate(curve or []):
        x, r = _f(p[0]), _f(p[1])
        if x is None or r is None:
            continue
        g = lambda k: _f(p[k]) if len(p) > k else None   # noqa: E731
        pts.append({'i': i, 'x': x, 'sec': int(round(x * dur)) if dur else None, 'r': r, 'rel': g(2), 'st': g(3), 'sp': g(4)})
    out = {'duration': int(dur) if dur else None, 'step_s': round(dur / 100, 1) if dur else None, 'n': len(pts)}
    if not pts:
        return out
    if organic:
        om = {round(_f(o[0]), 3): _f(o[1]) for o in organic if len(o) >= 2 and _f(o[0]) is not None}
        for p in pts:
            if round(p['x'], 3) in om:
                p['org'] = om[round(p['x'], 3)]
    out['points'] = [{k: (round(v, 4) if isinstance(v, float) else v) for k, v in p.items() if v is not None and k != 'x'} for p in pts]
    out['has'] = {'started': any(p['st'] is not None for p in pts), 'organic': any('org' in p for p in pts),
                  'rel': any(p['rel'] is not None for p in pts)}
    rel = sorted(p['rel'] for p in pts if p['rel'] is not None)
    if rel:
        out['rel_median'] = rel[len(rel) // 2]
    # «крючок» — точки 1–3 (первая точка — 1 % ролика)
    hk = pts[1:HOOK_PTS + 1] if pts[0]['x'] < 0.005 else pts[:HOOK_PTS]
    out['hook'] = [{'n': k + 1, 'sec': p['sec'], 't': mmss(p['sec']) if p['sec'] is not None else '', 'r': round(p['r'], 4)} for k, p in enumerate(hk)]
    if not dur:
        return out

    tl = Timeline(edl)
    words = _words(edl)
    ins = _inserts(edl, tl) or [(float(x[0]), float(x[1]), str(x[2]), str(x[3]) if len(x) > 3 else '') for x in (meta.get('screen') or []) if isinstance(x, list) and len(x) > 2 and x[2] not in ('stinger', 'chapter')]
    chs = chapters(meta.get('chapters_text')) or chapters(((meta.get('vpub') or {}).get('youtube') or {}).get('description') if isinstance(meta.get('vpub'), dict) else '')   # у коротких темы — в описании
    yt_words = words   # уже время YouTube
    # (11.12, шаг 10, часть 0) тембр и подача голоса: ряд по секундам из meta.voice, вклейки — не голос ведущего
    vraw = meta.get('voice') if isinstance(meta.get('voice'), dict) else {}
    vsum, vv = {}, None
    if vraw.get('seconds'):
        from . import voice as _voice
        gsp = tl.gap_spans()
        vv = {'seconds': [([0, s[1], 0] if any(a <= i < b for a, b in gsp) else s) for i, s in enumerate(vraw['seconds'])]}
        vsum = _voice.summarize(vv)
        vv['pitch_hz'] = vsum.get('pitch_hz')
        if vsum.get('pitch_hz'):
            out['voice'] = vsum

    def voice_in(a, b):
        if not vv or not vv.get('pitch_hz'):
            return {}
        from . import voice as _voice
        return _voice.window(vv, a, b)

    def phrase(sec, before=4.0, after=3.0):
        ws = [w for a, b, w in yt_words if sec - before <= a <= sec + after]
        return ' '.join(ws)[:160]

    def ctx(sec):
        c = {}
        if chs:
            c['chapter'] = next((h for t, h in reversed(chs) if t <= sec + 0.5), chs[0][1])
        on = [x for x in ins if x[0] - 0.5 <= sec <= x[1] + 0.5]
        if on:
            c['insert'] = (on[-1][2] + (': ' + on[-1][3] if on[-1][3] else ''))[:80]
        elif ins or words:
            c['insert'] = ''   # ведущий без вставки
        ph = phrase(sec)
        if ph:
            c['phrase'] = ph
        return c

    # подсказка у каждой точки (страница «YouTube подробно»: наведи — глава, что на экране, фраза)
    out['chapter_marks'] = [{'sec': t, 't': mmss(t), 'title': h} for t, h in chs]
    for p, q in zip(pts, out['points']):
        c = ctx(p['sec'])
        if chs:
            q['ch'] = max(0, next((j for j in range(len(chs) - 1, -1, -1) if chs[j][0] <= p['sec'] + 0.5), 0))
        if c.get('insert') is not None:
            q['ins'] = c['insert'][:50]
        if c.get('phrase'):
            q['ph'] = phrase(p['sec'], 2.5, 2.5)[:90]
    # речь (разбор К9) → метки во времени YouTube
    marks = []
    for x in ((speech.get('fillers') or {}).get('at') or []):
        if _f(x.get('ms')) is not None:
            marks.append({'sec': round(float(x['ms']) / 1000.0, 1), 'kind': 'filler', 'text': str(x.get('w') or '')[:40]})
    for x in ((speech.get('stumbles') or {}).get('at') or []):
        if _f(x.get('ms')) is not None:
            marks.append({'sec': round(float(x['ms']) / 1000.0, 1), 'kind': 'stumble', 'text': str(x.get('text') or '')[:40]})
    for x in ((speech.get('stops') or {}).get('top') or []):
        if _f(x.get('ms')) is not None:
            marks.append({'sec': round(tl.yt(float(x['ms']) / 1000.0), 1), 'kind': 'pause', 's': _f(x.get('s')),
                          'text': (str(x.get('before') or '')[-30:] + ' … ' + str(x.get('after') or '')[:30]).strip()})
    marks.sort(key=lambda m: m['sec'])
    out['speech_marks'] = marks[:150]

    def speech_in(a, b):
        f = sum(1 for m in marks if a <= m['sec'] <= b and m['kind'] == 'filler')
        s = sum(1 for m in marks if a <= m['sec'] <= b and m['kind'] == 'stumble')
        p = round(sum(m.get('s') or 0 for m in marks if a <= m['sec'] <= b and m['kind'] == 'pause'), 1)
        return {'fillers': f, 'stumbles': s, 'pause_s': p}

    # горячие места
    body = [k for k in range(1, len(pts)) if k < len(pts) - TAIL_PTS]
    drops = {k: pts[k - 1]['r'] - pts[k]['r'] for k in range(1, len(pts))}
    base = {}
    for k in body:   # обычный спад вокруг: медиана падений ±10 точек
        win = [drops[j] for j in range(max(1, k - 10), min(len(pts), k + 11)) if j != k]
        base[k] = statistics.median(win) if win else 0
    def spot(k, kind, val, extra=None):
        p, inside = pts[k], kind in ('stopped', 'started')      # «бросили» и «начали» — числа самого куска: от его начала до начала следующего; падение — между прошлой точкой и этой
        a = p['sec'] if inside else pts[k - 1]['sec'] if k > 0 else 0
        z = p['sec'] if not inside else pts[k + 1]['sec'] if k + 1 < len(pts) else int(dur)
        h = {'kind': kind, 'n': p['i'], 'sec': z, 't': mmss(z), 'from_sec': a, 'from_t': mmss(a), 'r': round(p['r'], 4),
             'value': round(val, 4), **ctx(z)}
        h['speech'] = speech_in(a, z)
        vw = voice_in(min(a, z - 20), z)
        if vw:
            h['voice'] = vw
        if extra:
            h.update(extra)
        return h

    def pick(cands, n, gap=3):
        got = []
        for k, v in sorted(cands, key=lambda kv: -kv[1]):
            if v <= 0 or any(abs(k - g) < gap for g, _ in got):
                continue
            got.append((k, v))
            if len(got) >= n:
                break
        return got   # сильнейшее первым

    def above(cands, x=1.5):
        """«где бросают / куда перематывают» — только заметно выше обычного по ролику (медиана × 1,5), иначе это шум."""
        vs = [v for _, v in cands]
        m = statistics.median(vs) if vs else 0
        return [(k, v) for k, v in cands if v > m * x and v > 0]
    first_body = [k for k in body if k > HOOK_PTS]   # падение в «крючке» — отдельно (точки 1–3), тут — середина ролика
    # меньше 0,2 п.п. сверх обычного — дрожание кривой, не место
    dr = pick([(k, drops[k] - base[k]) for k in first_body if drops[k] - base[k] >= 0.002], 5)
    rs = pick([(k, -drops[k]) for k in body if -drops[k] >= 0.002], 3)
    sp = pick(above([(k, pts[k]['sp']) for k in first_body if pts[k]['sp'] is not None]), 3)
    sw = pick(above([(k, pts[k]['st']) for k in body if pts[k]['st'] is not None]), 3)
    out['hotspots'] = {
        'drops': [spot(k, 'drop', drops[k], {'excess': round(v, 4)}) for k, v in dr],
        'rises': [spot(k, 'rise', -drops[k]) for k, v in rs],
        'stopped': [spot(k, 'stopped', v) for k, v in sp],
        'started': [spot(k, 'started', v) for k, v in sw],
    }
    hs = out['hotspots']['drops']
    vd = [h['voice']['st'] for h in hs if h.get('voice')]
    if vd and vsum.get('pitch_st'):   # голос в местах резкого ухода против всего выпуска (живость, полутона)
        out['drops_voice'] = {'st': round(statistics.median(vd), 2), 'all_st': vsum['pitch_st'], 'n': len(vd)}
    if vv and vv.get('pitch_hz'):   # живость и громкость у каждой точки кривой (окно от прошлой точки, не меньше 20 с)
        tr = []
        for k, p in enumerate(pts):
            a = pts[k - 1]['sec'] if k else 0
            w = voice_in(min(a, p['sec'] - 20), p['sec'])
            if w:
                tr.append([p['i'], w['st'], w['db']])
        out['voice_track'] = tr
    if hs:
        out['drops_speech'] = {'fillers': sum(h['speech']['fillers'] for h in hs), 'stumbles': sum(h['speech']['stumbles'] for h in hs),
                               'pause_s': round(sum(h['speech']['pause_s'] for h in hs), 1), 'n': len(hs)}

    # сюжеты на кривой
    end_all = pts[-TAIL_PTS - 1]['sec'] if len(pts) > TAIL_PTS + 1 else dur
    total_loss = _loss(pts, pts[0]['sec'], end_all)
    out['loss_pp_min'], out['loss_rel_min'] = total_loss
    stories = [s for s in ((passport or {}).get('stories') or []) if isinstance(s, dict)]
    tok = lambda t: {w for w in WORD_RE.findall(str(t or '').lower()) if len(w) > 2 and w not in STOP}   # noqa: E731
    rows = []
    for j, (t0, h) in enumerate(chs):
        t1 = chs[j + 1][0] if j + 1 < len(chs) else dur
        if t1 - t0 < 5:
            continue
        pp, rl = _loss(pts, t0, t1)
        row = {'n': j + 1, 'title': h, 'sec': t0, 't': mmss(t0), 'end': t1, 'len_s': int(t1 - t0), 'r_start': round(_ratio_at(pts, t0), 4),
               'r_end': round(_ratio_at(pts, t1), 4), 'loss_pp_min': pp, 'loss_rel_min': rl}
        inner = [p for p in pts if t0 <= p['sec'] <= t1]
        if t1 - t0 >= 90 and len(inner) >= 4:   # с какой минуты сюжета уход ускоряется: темп падения на следующих 2 точках > 1,5× среднего
            avg = (inner[0]['r'] - inner[-1]['r']) / max(1, len(inner) - 1)
            for a, b in zip(range(len(inner) - 2), range(2, len(inner))):
                if avg > 0 and (inner[a]['r'] - inner[b]['r']) / 2 > 1.5 * avg and a > 0:
                    row['accel_at_s'] = inner[a]['sec'] - t0
                    row['accel_t'] = mmss(inner[a]['sec'])
                    break
        wn = [w for a, b, w in yt_words if t0 <= a < t1]
        if wn:
            row['wpm'] = round(len(wn) / max(1e-6, (t1 - t0) / 60), 1)
        row['speech'] = speech_in(t0, t1)
        vw = voice_in(t0, t1)
        if vw:
            row['voice'] = vw
        ht = tok(h)
        best = max(stories, key=lambda s: len(ht & tok(s.get('title'))), default=None) if ht else None
        if best and len(ht & tok(best.get('title'))) >= max(1, len(ht) // 2):
            row.update({k: best.get(k) for k in ('rank', 'memo', 'rubric') if best.get(k) not in (None, '')})
        rows.append(row)
    if rows:
        out['chapters'] = rows
        # «сильнейший / слабейший» — только где ещё смотрят ≥ 5 % начавших: на хвосте кривой 1–2 зрителя, доли там скачут
        cand = [r for r in rows if r.get('loss_rel_min') is not None and r['len_s'] >= 30 and r['sec'] > 0 and r['r_start'] >= 0.05]
        if cand:
            best = min(cand, key=lambda r: r['loss_rel_min'])
            k = rows.index(best)
            out['strongest'] = {'n': best['n'], 'title': best['title'], 't': best['t'], 'loss_rel_min': best['loss_rel_min'],
                                'next': ({'title': rows[k + 1]['title'], 't': rows[k + 1]['t'], 'loss_rel_min': rows[k + 1]['loss_rel_min']}
                                         if k + 1 < len(rows) else None)}
            worst = max(cand, key=lambda r: r['loss_rel_min'])
            out['weakest'] = {'n': worst['n'], 'title': worst['title'], 't': worst['t'], 'loss_rel_min': worst['loss_rel_min']}

    # «голые» куски: ведущий без вставок (и без вклейки, и не под заставкой) дольше 20 с
    if ins or words:
        content_end = min(dur, words[-1][1]) if words else dur
        covered = _union([(a, b) for a, b, _, _ in ins] + tl.gap_spans() + ([] if edl.get('no_intro') else [(0, INTRO_S)]))
        bare, pos = [], 0.0
        for a, b in covered + [[content_end, content_end]]:
            if a - pos > BARE_S and pos < content_end:
                bare.append((pos, min(a, content_end)))
            pos = max(pos, b)
        brows = []
        for a, b in bare:
            pp, rl = _loss(pts, a, b)
            brows.append({'sec': int(a), 't': mmss(a), 'end': int(b), 'len_s': int(b - a), 'loss_pp_min': pp, 'loss_rel_min': rl,
                          'chapter': ctx(a).get('chapter', '')})
        cov_s = sum(min(b, content_end) - a for a, b in covered if a < content_end)
        out['bare'] = brows
        out['bare_vs_all'] = None
        rl = [b['loss_rel_min'] for b in brows if b['loss_rel_min'] is not None]
        if rl and total_loss[1]:
            out['bare_vs_all'] = round(statistics.median(rl) / total_loss[1], 2) if total_loss[1] > 0 else None
        # признаки монтажа
        real = [x for x in ins if x[2] != 'chapter']
        edges = sorted({round(v, 1) for a, b, _, _ in ins for v in (a, b) if 0 < v < content_end} |
                       {round(v, 1) for a, b in tl.gap_spans() for v in (a, b) if 0 < v < content_end})
        mins = content_end / 60.0 if content_end else 0
        out['features'] = {
            'first_insert_s': int(real[0][0]) if real else None,
            'inserts_per_min': round(len(real) / mins, 2) if mins else None,
            'avg_shot_s': round(content_end / (len(edges) + 1), 1) if content_end else None,
            'host_share': round(max(0.0, 1 - cov_s / content_end), 3) if content_end else None,
            'bare_n': len(brows), 'bare_s': sum(b['len_s'] for b in brows),
            'wpm': round(len(words) / max(1e-6, (words[-1][1] - words[0][0]) / 60), 1) if len(words) > 10 else None,
        }
    else:
        out['features'] = {}
    f = out['features']
    if rows:
        lens = [r['len_s'] for r in rows if r['sec'] > 0] or [r['len_s'] for r in rows]
        f['story_med_s'] = int(statistics.median(lens))
        mx = max(rows, key=lambda r: r['len_s'])
        f['story_max_s'], f['story_max_title'] = mx['len_s'], mx['title']
        first = next((r for r in rows if r.get('rank')), None)
        f['intro_s'] = first['sec'] if first else (rows[1]['sec'] if len(rows) > 1 else None)
    if vsum.get('pitch_hz'):   # признаки голоса (шаг 10)
        f.update(v_pitch_hz=vsum['pitch_hz'], v_pitch_st=vsum.get('pitch_st'), v_loud_db=vsum.get('loud_db'),
                 v_loud_range_db=vsum.get('loud_range_db'), v_label=vsum.get('label'), v_end_st=vsum.get('end_vs_start_st'),
                 v_end_db=vsum.get('end_vs_start_db'), v_mono_min=vsum.get('mono_min_share'))
    stp = speech.get('stops') or {}
    if stp:
        f['pauses_s'], f['long_pauses'] = stp.get('total_s'), stp.get('long')
    for k, h in enumerate(out['hook'][:3], 1):
        f[f'hook{k}'] = h['r']
    if out.get('rel_median') is not None:
        f['rel_median'] = out['rel_median']
    # что в «крючке» сказано: главная новость, цифра, вопрос (по расшифровке)
    hook_end = max(30.0, float(out['hook'][-1]['sec'] or 0)) if out['hook'] else 30.0
    hw = [w for a, b, w in yt_words if a < hook_end]
    if hw:
        txt = ' '.join(hw)
        kinds = []
        lead = next((s for s in stories if s.get('rank') == 1), None) or next((s for s in stories if s.get('opening')), None)
        if lead and len(tok(lead.get('title')) & tok(txt)) >= 2:
            kinds.append('главная новость')
        if re.search(r'\d', txt) or re.search(r'\b(тысяч|миллион|миллиард|процент|сотни|десятки|двадцат|тридцат|сорок|пятьдесят|сто)\w*', txt.lower()):
            kinds.append('цифра')
        if '?' in txt:
            kinds.append('вопрос')
        f['hook_kind'] = kinds or ['без зацепки']
        f['hook_text'] = txt[:300]
    return out


def for_episode(eid: str, curve: list, duration, organic: list | None = None) -> dict:
    """Всё нужное из базы по выпуску (монтажный план, главы, паспорт, разбор речи) → analyze. Чего нет — без того блока."""
    r = db.q1('SELECT edl, meta FROM k_episodes WHERE id = %s', (eid,)) if db.table_exists('k_episodes') else None
    edl, meta = (r or {}).get('edl') or {}, (r or {}).get('meta') or {}
    sid = meta.get('script_id')
    p = db.q1('SELECT data FROM studio_passports WHERE script_id = %s', (sid,)) if sid and db.table_exists('studio_passports') else None
    sp = db.q1('SELECT data FROM studio_speech WHERE episode_id = %s', (eid,)) if db.table_exists('studio_speech') else None
    spd = (sp or {}).get('data')
    return analyze(curve, duration, edl if isinstance(edl, dict) else {}, meta if isinstance(meta, dict) else {},
                   (p or {}).get('data') if isinstance((p or {}).get('data'), dict) else {}, spd if isinstance(spd, dict) else {}, organic)
