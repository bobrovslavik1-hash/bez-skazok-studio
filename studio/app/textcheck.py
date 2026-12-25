"""Повторы и вода в сценарии — числа о тексте выпуска (25.12, задача 85; разбор и примеры — docs/ПОВТОРЫ_В_СЦЕНАРИИ.md).

Алекс о выпуске 24.12: «повторы и бесполезная информация». Подачу текста меняем с Нового года (переключатель «Без повторов и воды», fx_no_repeat),
а мерить начинаем сейчас: без чисел «до» не видно, помогло ли. Считает код, $0, ничего не правит и никого не будит:
  words      — слов в тексте (без тезисов мнения);        chapters — глав;
  theme      — самая расползшаяся тема: слово и в скольких главах о ней говорят (одно событие в 7 главах из 13 слышно как повтор);
  links      — пустых связок («Смотрите, что получается», «И вот странность», «Почему это важно?»);   questions — вопросов;
  said       — фраз, где почти всё уже звучало в прошлых главах;   opinion_same — % тезисов мнения, которые пересказывают свой же сюжет.
Числа попадают в месячный пакет (txt_*, monthpack.py)."""
import collections
import math
import re

STOP = set('это этот эта эти тот того том как так что чтобы если или для при про над под без уже ещё еще только также его ему ней них они она оно мы вы ты нас вас всё все весь '
           'был была было были будет будут есть нет не ни да на по за из от до во со же бы ли то а и но с в о об к у я он кто где когда потом теперь сейчас после перед через между '
           'свой своя свои своих'.split())
# слова любой новости: по ним тему не узнать
COMMON = tuple('укра росс киев москв войн воен зеленс путин трамп челов люд год дня дней ден сегод вчер ноябр декаб январ удар атак рак дрон област город район погиб ранен убит '
               'тысяч миллио сообщ заяв говор расска пишет сказал назвал минист презид глава главн данны стор котор почем важно больш около время всего вопрос подтве офици цифр итог коротк нов '
               'один перв втор трет работ может нужно страна госуда почти доллар директ челов новая новые'.split())
LINK = re.compile(r'^(почему это (важно|касается|нам)|и вот (что|странность|тут)|смотрите,? что|обратите внимание|вот что|что это значит|и главное|и (ещё )?(одна )?(деталь|новость)|и ещё (одн|вот)|'
                  r'зачем( это было)?\??$|так (кто|чего|что)|напомню|для понимания|что остаётся|то есть|здесь важно|важно понимать|теперь (о том|то)|есть и )', re.I)


def _stems(t: str) -> list:
    out = []
    for w in re.findall(r'[а-яa-z]+|\d[\d.,:]*', t.lower().replace('ё', 'е')):
        if w in STOP or (len(w) < 3 and not w[0].isdigit()):
            continue
        out.append(w.rstrip('.,:') if w[0].isdigit() else w[:6] if len(w) > 6 else w[:5])
    return out


def _clean(t) -> str:
    return re.sub(r'\s+', ' ', re.sub(r'\s*\[\d+\]', '', str(t or ''))).strip()


def _sents(t: str) -> list:
    return [x.strip() for x in re.split(r'(?<=[.!?…»])\s+(?=[А-ЯЁA-Z«\d])', t) if len(x.strip()) > 3]


def measure(script: dict | None) -> dict:
    segs = [g for g in ((script or {}).get('segments') or []) if isinstance(g, dict) and _clean(g.get('text'))]
    if not segs:
        return {}
    chs = [c.get('heading') or '' for c in (script or {}).get('chapters') or [] if isinstance(c, dict)]
    heads = [str(g.get('heading') or (chs[i] if i < len(chs) else '')) for i, g in enumerate(segs)]
    texts = [_clean(g['text']) for g in segs]
    sents = [_sents(t) for t in texts]
    allS = [x for s in sents for x in s]
    df = collections.Counter(w for x in allS for w in set(_stems(x)))
    n = len(allS)
    idf = lambda w: math.log(1 + n / (1 + df[w])) * (1.6 if w[0].isdigit() else 1)      # noqa: E731
    share = lambda A, seen: (sum(idf(a) for a in A if a in seen) / (sum(idf(a) for a in A) or 1)) if A else 0      # noqa: E731
    # фразы, где почти всё уже звучало в прошлых главах
    seen, said = set(), []
    for i, s in enumerate(sents):
        here = set()
        for x in s:
            A = set(_stems(x))
            if i and len(A) >= 4 and share(A, seen) >= .8:
                said.append(x)
            here |= A
        seen |= here
    # тема, которая расползлась по главам: слово из заголовка главы, о котором говорят (2+ раза) и в других
    cnt = [collections.Counter(w for w in _stems(h + '. ' + t)) for h, t in zip(heads, texts)]
    cand = {w for h in heads for w in _stems(h) if not w[0].isdigit() and len(w) >= 5 and not w.startswith(COMMON)}
    spread = {w: [i + 1 for i, c in enumerate(cnt) if c[w] >= 2] for w in cand}
    word = max(spread, key=lambda w: (len(spread[w]), sum(c[w] for c in cnt)), default='')
    full = next((m for h in heads for m in re.findall(r'[А-Яа-яЁё]+', h) if m.lower().replace('ё', 'е').startswith(word)), word) if word else ''
    links = [x for x in allS if LINK.search(x) and len(set(_stems(x))) <= 6]
    # тезисы, которые пересказывают свой же сюжет
    ops = [(i, str(o)) for i, g in enumerate(segs) for o in ((g.get('opinion') if isinstance(g.get('opinion'), list) else [g.get('opinion')]) or []) if _clean(o)]
    same = [o for i, o in ops if len(set(_stems(o))) >= 3 and share(set(_stems(o)), set(_stems(texts[i]))) >= .6]
    return {'words': sum(len(t.split()) for t in texts), 'chapters': len(segs), 'links': len(links), 'questions': sum(x.endswith('?') for x in allS),
            'theme': full.lower(), 'theme_chapters': len(spread.get(word) or []), 'said': len(said), 'opinions': len(ops),
            'opinion_same': round(100 * len(same) / len(ops)) if ops else None, 'examples': {'links': links[:12], 'said': said[:8], 'opinion_same': same[:8]}}
