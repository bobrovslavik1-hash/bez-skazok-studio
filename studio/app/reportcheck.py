"""Проверка месячного отчёта кодом (10.12, «Аналитик» шаг 3; задание — docs/АНАЛИТИК/03_АВТООТЧЁТ.md).

ИИ пишет отчёт, но цифры в тексте — только заглушками {{ключ}} из пакета (analyst.keyed). Здесь код:
- подставляет значения в заглушки (по-русски: «1 242», «5,2 %», «$0,86»);
- ищет любые цифры в тексте, кроме дат, порядковых («7-й день»), названий выпусков в «ёлочках» и самих заглушек:
  цифра не из пакета — утверждение вычёркивается (и это повод для одного повтора у Opus);
- правила маленьких чисел: группа или вариант меньше 5 выпусков не может быть «уверенно»; разница меньше разброса
  (MAD) — только «пока непонятно»;
- у каждого совета есть metric_key (из monthpack.METRICS), иначе совет убирается; советов не больше 3, советов по речи — 3.

Только чистые функции: без базы и сети (тест — studio/tests/reportcheck_check.py).
"""
import copy
import math
import re

MIN_N = 5
CONF = ('уверенно', 'похоже', 'пока непонятно')
SECTIONS = (('past', 'Что советовали и что вышло'), ('summary', 'Итог месяца'), ('platforms', 'Площадки'),
            ('episodes', 'Выпуски: лучшие и худшие'), ('packaging', 'Упаковка'), ('content', 'Содержание'), ('speech', 'Речь'),
            ('production', 'Производство'), ('experiments', 'Эксперименты'))
AREAS = ('упаковка', 'содержание', 'площадки и время')
PH = re.compile(r'\{\{\s*([A-Za-z0-9_.\-]+)\s*\}\}')
MONTHS = 'января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря'
# что цифрами писать можно без пакета
OK_PATTERNS = [
    r'\b\d{1,2}\.\d{1,2}(?:\.\d{2,4})?\b',                       # 03.12, 03.12.2026
    r'\b\d{1,2}\s*(?:[–-]\s*\d{1,2}\s*)?(?:' + MONTHS + r')\b',   # 3 декабря, 1–7 декабря
    r'\b20\d\d\b',                                                # год
    r'\b\d{1,2}:\d{2}\b',                                         # время 06:00
    r'\b\d+(?:\s*[–-]\s*\d+)?-(?:[а-яё]{1,3})\b',                 # 7-й, 3-го, 1–2-я
    r'(?:анти-)?топ-\d\b',                                       # топ-3
    r'\bW\d{1,2}\b',                                              # неделя W49
]
RULE_NUMS = {1, 2, 3, 5, 6}   # из правил: «1–2 эксперимента», «3 совета», «меньше 5 выпусков», «больше 6 в минуту»
NUM = re.compile(r'(?<![\w.,])[-−]?\d+(?:[   ]\d{3})*(?:[.,]\d+)?(?![\w])')


# ---------- числа по-русски ----------
def fmt(v, unit: str = '') -> str:
    if v is None:
        return 'нет данных'
    if isinstance(v, bool):
        return 'да' if v else 'нет'
    try:
        x = float(v)
    except (TypeError, ValueError):
        return str(v)
    if math.isnan(x):
        return 'нет данных'
    if unit == '$':
        s = f'{x:.2f}'.replace('.', ',')
        return '$' + s
    if abs(x - round(x)) < 1e-9 and abs(x) >= 1:
        s = f'{int(round(x)):,}'.replace(',', ' ')
    else:
        d = 1 if abs(x) >= 10 or unit == '%' else 2
        s = f'{x:.{d}f}'.rstrip('0').rstrip('.').replace('.', ',')
        if s in ('-0', ''):
            s = '0'
    if unit == '%':
        return s + ' %'
    return s


def _norm_num(s: str):
    s = s.replace(' ', '').replace(' ', '').replace(' ', '').replace('−', '-').replace(',', '.')
    try:
        return float(s)
    except ValueError:
        return None


def allowed_values(keys: dict) -> set:
    """Числа, которые есть в пакете (как их покажет fmt) — их можно написать и без заглушки."""
    out = set()
    for k in keys.values():
        v = k.get('v') if isinstance(k, dict) else k
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            n = _norm_num(fmt(v, (k or {}).get('unit', '') if isinstance(k, dict) else '').replace('$', '').replace('%', ''))
            if n is not None:
                out.add(round(n, 2))
    return out


def stray_numbers(text: str, allowed: set) -> list:
    """Цифры в тексте, которых нет в пакете (кроме дат, порядковых, названий в «ёлочках» и правил)."""
    t = PH.sub(' ', text or '')
    t = re.sub(r'«[^»]{0,200}»', ' ', t)
    for p in OK_PATTERNS:
        t = re.sub(p, ' ', t, flags=re.I)
    out = []
    for m in NUM.finditer(t):
        n = _norm_num(m.group(0))
        if n is None:
            continue
        if n in RULE_NUMS or round(n, 2) in allowed or round(abs(n), 2) in allowed:
            continue
        out.append(m.group(0).strip())
    return out


def fill(text: str, keys: dict) -> tuple:
    """Подставить значения. → (текст, неизвестные ключи)."""
    missing = []

    def rep(m):
        k = m.group(1)
        if k not in keys:
            missing.append(k)
            return '[нет данных]'
        it = keys[k]
        return fmt(it.get('v'), it.get('unit', '')) if isinstance(it, dict) else fmt(it)
    return PH.sub(rep, text or ''), missing


# ---------- одно утверждение ----------
def _ev_ok(ev, keys):
    return [k for k in (ev or []) if isinstance(k, str) and k in keys]


def _spread_conflict(ev: list, keys: dict) -> bool:
    """Сравниваются ≥2 числа одной метрики (вариант и база, этот и прошлый месяц, группа и группа), а разница меньше разброса."""
    by = {}
    for k in ev:
        it = keys.get(k) or {}
        if it.get('metric') and it.get('v') is not None and it.get('spread') is not None:
            by.setdefault(it['metric'], []).append(it)
    for xs in by.values():
        if len(xs) < 2:
            continue
        vals = [float(x['v']) for x in xs]
        sp = max(float(x['spread']) for x in xs)
        if sp > 0 and (max(vals) - min(vals)) < sp:
            return True
    return False


def _claim(c: dict, keys: dict, allowed: set, where: str, issues: list) -> dict | None:
    if isinstance(c, str):
        c = {'text': c}
    if not isinstance(c, dict):
        return None
    raw = str(c.get('text') or '').strip()
    if not raw:
        return None
    used = PH.findall(raw)
    ev = list(dict.fromkeys(_ev_ok(c.get('evidence'), keys) + [k for k in used if k in keys]))
    text, missing = fill(raw, keys)
    stray = stray_numbers(raw, allowed)
    conf = c.get('confidence') if c.get('confidence') in CONF else 'похоже'
    out = {'text': text, 'raw': raw, 'evidence': ev, 'confidence': conf}
    if missing:
        issues.append({'where': where, 'kind': 'unknown_key', 'hard': True, 'text': f'нет в пакете: {", ".join(missing)}', 'claim': raw[:200]})
        out['struck'] = True
    if stray:
        issues.append({'where': where, 'kind': 'stray_number', 'hard': True, 'text': f'цифры не из пакета: {", ".join(stray[:5])}', 'claim': raw[:200]})
        out['struck'] = True
    if out.get('struck'):
        return out
    ns = [keys[k].get('n') for k in ev if isinstance(keys[k], dict) and keys[k].get('n') is not None]
    if conf == 'уверенно' and ns and min(ns) < MIN_N:
        issues.append({'where': where, 'kind': 'small_n', 'hard': False, 'text': f'«уверенно» на {min(ns)} выпусках — стало «пока непонятно»', 'claim': raw[:200]})
        out['confidence'] = 'пока непонятно'
    elif conf != 'пока непонятно' and _spread_conflict(ev, keys):
        issues.append({'where': where, 'kind': 'within_spread', 'hard': False, 'text': 'разница меньше разброса — стало «пока непонятно»', 'claim': raw[:200]})
        out['confidence'] = 'пока непонятно'
    return out


def check(report: dict, keys: dict, metrics: dict) -> dict:
    """Черновик ИИ (с заглушками) → отчёт с числами + замечания. hard — повод для одного повтора у Opus."""
    rep = copy.deepcopy(report) if isinstance(report, dict) else {}
    allowed = allowed_values(keys)
    issues = []
    out = {'main': None, 'summary': [], 'sections': [], 'speech_tips': [], 'recs': []}
    if isinstance(rep.get('main'), dict):      # (25.12) главный вывод — первая страница
        out['main'] = _claim(rep['main'], keys, allowed, 'main', issues)
    for i, c in enumerate(rep.get('summary') or []):
        x = _claim(c, keys, allowed, f'summary[{i}]', issues)
        if x:
            out['summary'].append(x)
    if len(out['summary']) > 5:
        out['summary'] = out['summary'][:5]
    got = {}
    for s in rep.get('sections') or []:
        if not isinstance(s, dict):
            continue
        sid = str(s.get('id') or '').strip()
        if sid not in dict(SECTIONS) or sid == 'summary':
            continue
        claims = []
        for i, c in enumerate(s.get('claims') or []):
            x = _claim(c, keys, allowed, f'{sid}[{i}]', issues)
            if x:
                claims.append(x)
        got.setdefault(sid, []).extend(claims)
    for sid, title in SECTIONS:
        if sid == 'summary':
            continue
        if sid not in got and sid != 'past':
            issues.append({'where': sid, 'kind': 'missing_section', 'hard': False, 'text': f'нет раздела «{title}»'})
        out['sections'].append({'id': sid, 'title': title, 'claims': got.get(sid, [])})
    for i, t in enumerate(rep.get('speech_tips') or []):
        x = _claim(t, keys, allowed, f'speech_tips[{i}]', issues)
        if x:
            out['speech_tips'].append(x)
    live_tips = [t for t in out['speech_tips'] if not t.get('struck')]
    if len(live_tips) != 3:
        issues.append({'where': 'speech_tips', 'kind': 'tips_count', 'hard': False, 'text': f'советов по речи {len(live_tips)}, нужно ровно 3'})
    for i, r in enumerate(rep.get('recs') or []):
        if not isinstance(r, dict):
            continue
        mk = str(r.get('metric_key') or '').strip()
        if mk not in metrics:
            issues.append({'where': f'recs[{i}]', 'kind': 'no_metric', 'hard': True, 'text': f'у совета нет проверяемой метрики (metric_key «{mk}»)',
                           'claim': str(r.get('title') or '')[:200]})
            continue
        if len([x for x in out['recs'] if not x.get('struck')]) >= 3:
            issues.append({'where': f'recs[{i}]', 'kind': 'too_many_recs', 'hard': False, 'text': 'советов больше 3 — лишние убраны'})
            break
        txt = _claim({'text': r.get('text'), 'evidence': r.get('evidence'), 'confidence': 'похоже'}, keys, allowed, f'recs[{i}]', issues)
        ttl, miss_t = fill(str(r.get('title') or '').strip()[:160], keys)
        stray_t = stray_numbers(str(r.get('title') or ''), allowed)
        if not txt or not ttl:
            continue
        if stray_t or miss_t:
            issues.append({'where': f'recs[{i}].title', 'kind': 'stray_number', 'hard': True, 'text': 'цифры в названии совета не из пакета', 'claim': ttl})
            txt['struck'] = True
        thr, miss_h = fill(str(r.get('threshold') or '').strip()[:200], keys)
        area = r.get('area') if r.get('area') in AREAS else 'содержание'
        try:
            days = max(7, min(42, int(r.get('days') or 14)))
        except (TypeError, ValueError):
            days = 14
        out['recs'].append({'area': area, 'kind': 'experiment' if r.get('kind') == 'experiment' else 'tweak', 'title': ttl,
                            'text': txt['text'], 'raw': txt['raw'], 'evidence': txt['evidence'], 'struck': bool(txt.get('struck')),
                            'change': fill(str(r.get('change') or '').strip()[:600], keys)[0], 'metric_key': mk,
                            'expect': 'down' if r.get('expect') == 'down' else 'up', 'threshold': thr, 'days': days,
                            'rollback': fill(str(r.get('rollback') or '').strip()[:300], keys)[0]})
    if not [x for x in out['recs'] if not x.get('struck')]:
        issues.append({'where': 'recs', 'kind': 'no_recs', 'hard': False, 'text': 'нет ни одного совета с метрикой'})
    hard = [x for x in issues if x.get('hard')]
    return {'report': out, 'issues': issues, 'hard': len(hard),
            'struck': sum(1 for s in [[out['main']] if out['main'] else [], out['summary']] + [x['claims'] for x in out['sections']] + [out['speech_tips'], out['recs']] for c in s if c.get('struck'))}


def issues_text(issues: list) -> str:
    """Замечания проверки — строками для повтора у Opus."""
    return '\n'.join(f"- {x['where']}: {x['text']}" + (f" — «{x['claim']}»" if x.get('claim') else '') for x in issues)
