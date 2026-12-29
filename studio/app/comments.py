"""Комментарии и их тон (11.12, «Аналитик», шаг 6; задание — docs/АНАЛИТИК/06_КОММЕНТАРИИ_FB_THREADS.md). Переключатель направления
«Комментарии, Facebook и Threads подробно» (fx_comments) — один на весь шаг (Алекс 11.12: переключателей и так много).

Сбор (раз в 6 ч, выпуски за 14 дней):
- YouTube — n8n «К8-К · 💬 Комментарии YouTube» (commentThreads.list, 1 единица квоты за 100) → /internal/stats kind comments.
- Facebook — сама Студия: /{видео}/comments, запасной ход — комментарии поста. Нужно право pages_read_user_content
  (без него Meta отвечает «#10» — причина видна в «Статистике», Алексу — переподключить Facebook).
- Threads — сама Студия: /{пост}/conversation (право threads_read_replies); свои посты цепочки и свои ответы — не комментарии.
Хранение — studio_comments: площадка, выпуск, текст (до 1000 знаков), имя автора (без других личных данных), время, лайки.
Тон и тема — Claude Haiku раз в сутки пачками по 150 (через шлюз n8n К10, расход считает costs.py): позитив / нейтрально / негатив /
спам, тема 1–3 слова. Свои комментарии и ответы канала тон не получают и в доли не входят.
Алерт 12 «много негатива» (> 30 % при ≥ 20 комментариях зрителей) — только запись для месячного отчёта, в Telegram не шлём.
Facebook video_insights и Threads insights подробно — в stats._fb_stats / _threads_stats (тот же переключатель)."""
import datetime as dt
import json
import logging
import re
import time
from zoneinfo import ZoneInfo

from . import config, db
from .flow import runs as flow   # процесс ведёт n8n или Студия — решает движок (23.12, задача 80)

log = logging.getLogger('studio.comments')
TZ = ZoneInfo('Europe/Sofia')
CFG = {'model': 'claude-haiku-5-5', 'batch': 150, 'calls_per_day': 20, 'every_s': 6 * 3600, 'fresh_days': 14, 'tone_hour': 4,
       'neg_share': 0.30, 'neg_min': 20}
TONES = {'pos': 'позитив', 'neu': 'нейтрально', 'neg': 'негатив', 'spam': 'спам'}
PLATS = ('youtube', 'facebook', 'threads')
WEBHOOK = '/webhook/studio-analyst'
SCHEMA = """
CREATE TABLE IF NOT EXISTS studio_comments (
  workspace_id TEXT NOT NULL DEFAULT 'main', platform TEXT NOT NULL, id TEXT NOT NULL, episode_id TEXT NOT NULL, direction_id TEXT NOT NULL DEFAULT '',
  object_id TEXT NOT NULL DEFAULT '', parent_id TEXT NOT NULL DEFAULT '', author TEXT NOT NULL DEFAULT '', own BOOLEAN NOT NULL DEFAULT FALSE,
  text TEXT NOT NULL DEFAULT '', at TIMESTAMPTZ, likes INT, replies INT, tone TEXT, topic TEXT, toned_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now(), PRIMARY KEY (workspace_id, platform, id));
CREATE INDEX IF NOT EXISTS studio_comments_ep ON studio_comments (workspace_id, episode_id);
CREATE INDEX IF NOT EXISTS studio_comments_untoned ON studio_comments (workspace_id, created_at) WHERE tone IS NULL AND NOT own;
"""
_READY = False


def ensure() -> None:
    global _READY
    if not _READY:
        if not db.table_exists('studio_comments'):
            db.x(SCHEMA)
        _READY = True


def cfg(ws: str = config.WORKSPACE) -> dict:
    c = db.get_setting('comments:cfg', None, ws)
    return {**CFG, **(c if isinstance(c, dict) else {})}


def flag_on(did: str, ws: str = config.WORKSPACE) -> bool:
    try:
        r = db.q1('SELECT fx_comments FROM studio_directions WHERE workspace_id = %s AND id = %s', (ws, did or 'news')) or {}
    except Exception:   # noqa — старая база без колонки
        return False
    return str(r.get('fx_comments') or 'FALSE').upper() == 'TRUE'


def _ts(v):
    if not v:
        return None
    try:
        t = dt.datetime.fromisoformat(str(v).replace('Z', '+00:00').replace('+0000', '+00:00'))
        return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)
    except ValueError:
        return None


def _int(v):
    try:
        return max(0, int(v)) if v is not None and str(v) != '' else None
    except (TypeError, ValueError):
        return None


def clean_text(s: str) -> str:
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', str(s or ''))).strip()[:1000]


def status(platform: str, did: str, ok: bool, err: str = '', n: int = 0, ws: str = config.WORKSPACE) -> None:
    """Как идёт сбор по площадке и направлению — для «Статистики» и алерта «сбор сломан»."""
    st = db.get_setting('comments:status', {}, ws) or {}
    st[f'{platform}@{did}'] = {'ok': bool(ok), 'err': str(err or '')[:300], 'n': int(n), 'at': dt.datetime.now(dt.timezone.utc).isoformat()}
    db.set_setting('comments:status', st, ws)


def save(platform: str, eid: str, rows: list, did: str = '', object_id: str = '', ws: str = config.WORKSPACE) -> int:
    """Новые и обновлённые комментарии одной площадки выпуска. Тон и тема уже размеченных не трогаем; текст поменялся — тон заново."""
    ensure()
    if platform not in PLATS or not eid:
        raise ValueError('Нужны площадка и выпуск')
    n = 0
    for c in rows or []:
        cid = str((c or {}).get('id') or '').strip()
        txt = clean_text((c or {}).get('text'))
        if not cid or not txt:
            continue
        db.x("""INSERT INTO studio_comments (workspace_id, platform, id, episode_id, direction_id, object_id, parent_id, author, own, text, at, likes, replies)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT (workspace_id, platform, id) DO UPDATE SET likes = COALESCE(EXCLUDED.likes, studio_comments.likes),
              replies = COALESCE(EXCLUDED.replies, studio_comments.replies), own = EXCLUDED.own, updated_at = now(),
              tone = CASE WHEN studio_comments.text = EXCLUDED.text THEN studio_comments.tone END,
              topic = CASE WHEN studio_comments.text = EXCLUDED.text THEN studio_comments.topic END, text = EXCLUDED.text""",
             (ws, platform, cid[:120], eid, did or '', str(object_id or c.get('object_id') or '')[:80], str(c.get('parent') or '')[:120],
              str(c.get('author') or '')[:80], bool(c.get('own')), txt, _ts(c.get('at')), _int(c.get('likes')), _int(c.get('replies'))))
        n += 1
    return n


def ingest(it: dict, ws: str = config.WORKSPACE) -> int:
    """n8n К8-К: {kind: comments, platform: youtube, episode_id, video_id, items: [{id, parent, author, own, text, at, likes, replies}]}
    или {kind: comments, platform, episode_id, error} — сбор не вышел (причина — в статус)."""
    eid, plat = str(it.get('episode_id') or ''), str(it.get('platform') or 'youtube')
    r = db.q1('SELECT direction_id FROM k_episodes WHERE id = %s', (eid,)) if eid else None
    did = (r or {}).get('direction_id') or 'news'
    if it.get('error'):
        status(plat, did, False, str(it['error']), 0, ws)
        return 0
    n = save(plat, eid, it.get('items') or [], did, str(it.get('video_id') or ''), ws)
    status(plat, did, True, '', n, ws)
    return n


# ---------- Facebook и Threads (сама Студия) ----------
def fb_comments(obj: str, token: str, page_id: str = '', pages: int = 5) -> list:
    from . import meta
    out, after = [], None
    for _ in range(pages):
        q = {'fields': 'id,message,from{name,id},created_time,like_count,comment_count,parent{id}', 'filter': 'stream', 'limit': 100,
             'access_token': token}
        if after:
            q['after'] = after
        r = meta._call('GET', meta.GRAPH + f'/{obj}/comments', q)
        for c in r.get('data') or []:
            fr = c.get('from') or {}
            out.append({'id': c.get('id'), 'text': c.get('message'), 'author': fr.get('name') or '', 'own': bool(page_id and str(fr.get('id')) == str(page_id)),
                        'at': c.get('created_time'), 'likes': c.get('like_count'), 'replies': c.get('comment_count'),
                        'parent': (c.get('parent') or {}).get('id') or ''})
        pg = r.get('paging') or {}
        after = (pg.get('cursors') or {}).get('after') if pg.get('next') else None
        if not after:
            break
    return out


def th_replies(post_id: str, token: str, own: str = '', chain: list | None = None, pages: int = 10) -> list:
    from . import meta
    mine, out, after = {str(x) for x in (chain or [])}, [], None
    for _ in range(pages):
        q = {'fields': 'id,text,username,timestamp,replied_to{id}', 'limit': 100, 'access_token': token}
        if after:
            q['after'] = after
        r = meta._call('GET', meta.THREADS + f'/v1.0/{post_id}/conversation', q)
        for c in r.get('data') or []:
            if str(c.get('id')) in mine:
                continue
            out.append({'id': c.get('id'), 'text': c.get('text'), 'author': c.get('username') or '',
                        'own': bool(own and str(c.get('username') or '').lower() == own.lower()), 'at': c.get('timestamp'),
                        'parent': (c.get('replied_to') or {}).get('id') or ''})
        pg = r.get('paging') or {}
        after = (pg.get('cursors') or {}).get('after') if pg.get('next') else None
        if not after:
            break
    return out


def collect(ws: str = config.WORKSPACE) -> dict:
    """Комментарии Facebook и ответы Threads у опубликованных за 14 дней выпусков направлений с переключателем."""
    from . import meta, stats, vault
    ensure()
    c = cfg(ws)
    cut = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=int(c['fresh_days']))
    done = {'facebook': 0, 'threads': 0, 'errors': []}
    keys, st = {}, {}   # st[(площадка, направление)] = [собрано, первая ошибка] — статус пишем один раз в конце: ошибка не прячется за удачей

    def note(plat, did, n=0, err=''):
        x = st.setdefault((plat, did), [0, ''])
        x[0] += n
        x[1] = x[1] or err
    for item in stats._published(ws):
        r, d = item['row'], item['dests']
        did = r.get('direction_id') or meta.MAIN_DIR
        if not r.get('created_at') or r['created_at'] < cut or not flag_on(did, ws):
            continue
        if did not in keys:
            try:
                fb = meta.conn('facebook', stats._conn_dir(did, 'facebook', ws), ws)   # короткие — подключением новостей (29.12)
                page = next((p for p in fb.get('pages') or [] if p['id'] == fb.get('page_id')), None)
                th = meta.conn('threads', stats._conn_dir(did, 'threads', ws), ws)
                keys[did] = (vault.unseal(page['enc']) if page and page.get('enc') else None, str(fb.get('page_id') or ''),
                             vault.unseal(th.get('enc')) if th.get('enc') else None, str(th.get('username') or ''))
            except Exception as e:   # noqa
                log.warning('ключи %s: %s', did, e)
                keys[did] = (None, '', None, '')
        fb_tok, page_id, th_tok, th_user = keys[did]
        if 'facebook' in d and fb_tok:
            vid = d['facebook']['id']
            try:
                rows = fb_comments(vid, fb_tok, page_id)
                done['facebook'] += save('facebook', r['id'], rows, did, vid, ws)
                note('facebook', did, len(rows))
            except Exception as e:   # noqa — чаще всего нет права pages_read_user_content
                done['errors'].append(f'facebook {r["id"]}: {e}')
                note('facebook', did, 0, explain(str(e), 'facebook'))
        if 'threads' in d and th_tok:
            pid = d['threads']['id']
            try:
                rows = th_replies(pid, th_tok, th_user, (r.get('meta') or {}).get('threads_chain') or [])
                done['threads'] += save('threads', r['id'], rows, did, pid, ws)
                note('threads', did, len(rows))
            except Exception as e:   # noqa — нет права threads_read_replies
                done['errors'].append(f'threads {r["id"]}: {e}')
                note('threads', did, 0, explain(str(e), 'threads'))
    for (plat, did), (n, err) in st.items():
        status(plat, did, not err, err, n, ws)
    return done


def explain(msg: str, plat: str) -> str:
    low = msg.lower()
    if plat == 'facebook' and ('#10' in low or 'pages_read_user_content' in low or 'permission' in low):
        return ('нет права читать комментарии зрителей (pages_read_user_content): Студия → «Подключения» → Facebook → переподключить, '
                'отметить все разрешения. Ответ Meta: ' + msg[:150])
    if plat == 'threads' and ('permission' in low or 'threads_read_replies' in low or 'scope' in low):
        return ('нет права читать ответы (threads_read_replies): Meta → приложение Threads → «Доступ к Threads API» → «Настроить» → «+ Добавить» '
                'threads_read_replies, потом Студия → «Подключения» → Threads → переподключить. Ответ Meta: ' + msg[:150])
    return msg[:300]


# ---------- тон и тема (Claude Haiku через К10) ----------
TONES_TOOL = {'name': 'tones', 'description': 'Тон и тема каждого комментария.', 'input_schema': {
    'type': 'object', 'properties': {'items': {'type': 'array', 'items': {'type': 'object', 'properties': {
        'n': {'type': 'integer'}, 'tone': {'type': 'string', 'enum': list(TONES)}, 'topic': {'type': 'string'}}, 'required': ['n', 'tone', 'topic']}}},
    'required': ['items']}}
TONE_SYSTEM = """Ты размечаешь комментарии зрителей русскоязычного новостного канала о войне в Украине, России и мировой политике.
Для каждого комментария (номер n): tone — pos (одобряет ведущего, выпуск или благодарит), neu (вопрос, факт, мнение о событии без оценки выпуска), neg (ругает ведущего или выпуск, оскорбления, «пропаганда», «фейк»), spam (реклама, ссылки, боты, набор символов); topic — тема 1–3 словами по-русски (например «удары по энергетике», «Трамп», «похвала ведущему», «звук», «длина выпуска»).
Спор о самих событиях — это neu, а не neg. Отвечай только инструментом tones, по одному пункту на каждый n."""


def _haiku(model: str, lines: list) -> list:
    user = 'Комментарии:\n' + '\n'.join(f'{i}. [{p}] {t}' for i, (p, t) in enumerate(lines, 1))
    body = {'episode_id': 'comments-tone', 'purpose': 'comments_tone',
            'body': {'model': model, 'max_tokens': 8000, 'system': TONE_SYSTEM, 'messages': [{'role': 'user', 'content': user}],
                     'tools': [TONES_TOOL], 'tool_choice': {'type': 'auto'}}}
    r = flow.post(WEBHOOK, body, 300)
    if r.status_code != 200:
        raise RuntimeError(f'n8n К10 ответил {r.status_code}')
    j = r.json()
    j = (j[0] if j else {}) if isinstance(j, list) else j
    if j.get('error'):
        e = j['error']
        raise RuntimeError('Claude: ' + str(e.get('message') if isinstance(e, dict) else e)[:300])
    blk = next((b for b in j.get('content') or [] if isinstance(b, dict) and b.get('type') == 'tool_use' and b.get('name') == 'tones'), None)
    if blk and isinstance((blk.get('input') or {}).get('items'), list):
        return blk['input']['items']
    txt = '\n'.join(b.get('text') or '' for b in j.get('content') or [] if isinstance(b, dict) and b.get('type') == 'text')
    m = re.search(r'\{[\s\S]*\}', txt)
    if m:
        try:
            x = json.loads(m.group(0))
            if isinstance(x.get('items'), list):
                return x['items']
        except ValueError:
            pass
    raise RuntimeError('Claude не вернул разметку')


def tone(ws: str = config.WORKSPACE, limit_calls: int | None = None) -> dict:
    """Неразмеченные комментарии зрителей → тон и тема пачками. Возвращает, сколько размечено и сколько осталось."""
    ensure()
    c = cfg(ws)
    done, calls, err = 0, 0, ''
    while calls < int(limit_calls if limit_calls is not None else c['calls_per_day']):
        rows = db.q('SELECT platform, id, text FROM studio_comments WHERE workspace_id = %s AND tone IS NULL AND NOT own ORDER BY created_at LIMIT %s',
                    (ws, int(c['batch'])))
        if not rows:
            break
        calls += 1
        try:
            res = _haiku(c['model'], [(r['platform'], r['text'][:500]) for r in rows])
        except Exception as e:   # noqa — завтра попробуем ещё раз
            err = str(e)[:300]
            log.warning('тон комментариев: %s', err)
            break
        got = 0
        for a in res:
            try:
                k = int(a.get('n')) - 1
            except (TypeError, ValueError):
                continue
            if 0 <= k < len(rows) and a.get('tone') in TONES:
                db.x('UPDATE studio_comments SET tone = %s, topic = %s, toned_at = now() WHERE workspace_id = %s AND platform = %s AND id = %s',
                     (a['tone'], str(a.get('topic') or '')[:60].strip().lower(), ws, rows[k]['platform'], rows[k]['id']))
                got += 1
        done += got
        if not got:
            err = 'Claude ответил без разметки'
            break
    left = db.q1('SELECT count(*)::int AS n FROM studio_comments WHERE workspace_id = %s AND tone IS NULL AND NOT own', (ws,))['n']
    db.set_setting('comments:tone_run', {'at': dt.datetime.now(dt.timezone.utc).isoformat(), 'done': done, 'calls': calls, 'left': left, 'err': err}, ws)
    return {'done': done, 'calls': calls, 'left': left, 'err': err}


# ---------- сводки ----------
def summary(eid: str, ws: str = config.WORKSPACE, with_list: bool = False) -> dict:
    """По выпуску: сколько комментариев зрителей по площадкам, доли тона, топ тем; with_list — последние негативные и топ по лайкам."""
    ensure()
    rows = db.q('SELECT platform, tone, topic, own FROM studio_comments WHERE workspace_id = %s AND episode_id = %s', (ws, eid))
    viewers = [r for r in rows if not r['own']]
    if not viewers:
        return {'n': 0}
    toned = [r for r in viewers if r['tone']]
    by = {}
    for r in viewers:
        by[r['platform']] = by.get(r['platform'], 0) + 1
    share = {t: round(sum(1 for r in toned if r['tone'] == t) / len(toned), 3) for t in TONES} if toned else {}
    tops = {}
    for r in toned:
        if r['topic'] and r['tone'] != 'spam':
            tops[r['topic']] = tops.get(r['topic'], 0) + 1
    out = {'n': len(viewers), 'own': len(rows) - len(viewers), 'by_platform': by, 'toned': len(toned), 'share': share,
           'topics': [{'topic': k, 'n': v} for k, v in sorted(tops.items(), key=lambda kv: -kv[1])[:5]]}
    if with_list:
        q = 'SELECT platform, author, text, likes, at, tone, topic FROM studio_comments WHERE workspace_id = %s AND episode_id = %s AND NOT own '
        out['negative'] = [_row(r) for r in db.q(q + "AND tone = 'neg' ORDER BY at DESC NULLS LAST LIMIT 5", (ws, eid))]
        out['top'] = [_row(r) for r in db.q(q + "AND coalesce(tone, '') <> 'spam' ORDER BY coalesce(likes, 0) DESC, at DESC NULLS LAST LIMIT 5", (ws, eid))]
    return out


def _row(r):
    return {'platform': r['platform'], 'author': r['author'], 'text': r['text'][:400], 'likes': r['likes'], 'tone': r['tone'], 'topic': r['topic'],
            'at': r['at'].isoformat() if r.get('at') else None}


def pack_fields(eid: str, ws: str = config.WORKSPACE) -> dict:
    """Месячный пакет, плоско: комментариев зрителей всего и по площадкам, доли тона, главная тема."""
    s = summary(eid, ws)
    if not s.get('n'):
        return {}
    sh = s.get('share') or {}
    out = {'cm_n': s['n'], 'cm_pos': sh.get('pos'), 'cm_neg': sh.get('neg'), 'cm_spam': sh.get('spam'),
           'cm_topic': (s.get('topics') or [{}])[0].get('topic') if s.get('topics') else None}
    for p in PLATS:
        if s['by_platform'].get(p):
            out[f'cm_{p[:2]}_n'] = s['by_platform'][p]
    return out


def month_topics(eids: list, ws: str = config.WORKSPACE, n: int = 10) -> dict:
    """Топ тем месяца (без спама) и тон по площадкам — блок месячного пакета."""
    ensure()
    if not eids:
        return {}
    rows = db.q("SELECT platform, tone, topic FROM studio_comments WHERE workspace_id = %s AND episode_id = ANY(%s) AND NOT own", (ws, list(eids)))
    if not rows:
        return {}
    tops, plat = {}, {}
    for r in rows:
        p = plat.setdefault(r['platform'], {'n': 0, 'pos': 0, 'neu': 0, 'neg': 0, 'spam': 0, 'toned': 0})
        p['n'] += 1
        if r['tone']:
            p[r['tone']] += 1
            p['toned'] += 1
        if r['topic'] and r['tone'] != 'spam':
            k = (r['topic'], r['tone'] or '')
            tops[k] = tops.get(k, 0) + 1
    agg = {}
    for (t, tn), v in tops.items():
        a = agg.setdefault(t, {'topic': t, 'n': 0, 'neg': 0, 'pos': 0})
        a['n'] += v
        if tn in ('neg', 'pos'):
            a[tn] += v
    return {'total': len(rows), 'platforms': plat, 'topics': sorted(agg.values(), key=lambda a: -a['n'])[:n]}


# ---------- алерт 12: много негатива (только запись) ----------
def rule_negative(ws: str = config.WORKSPACE) -> int:
    from . import alerts
    c = cfg(ws)
    rows = db.q("""SELECT episode_id, max(direction_id) AS did, count(*) FILTER (WHERE tone IS NOT NULL) AS toned,
          count(*) FILTER (WHERE tone = 'neg') AS neg FROM studio_comments WHERE workspace_id = %s AND NOT own AND tone <> 'spam'
          AND created_at > now() - interval '14 days' GROUP BY episode_id""", (ws,))
    n = 0
    for r in rows:
        if r['toned'] >= int(c['neg_min']) and r['neg'] / r['toned'] > float(c['neg_share']):
            s = summary(r['episode_id'], ws)
            tops = ', '.join(t['topic'] for t in (s.get('topics') or [])[:3])
            txt = (f"Много негатива в комментариях: {round(100 * r['neg'] / r['toned'])}% из {r['toned']} у выпуска {r['episode_id']}"
                   + (f'. Темы: {tops}' if tops else ''))
            if alerts.fire('negative_comments', r['episode_id'], txt, urgent=False, direction=r['did'] or '',
                           data={'neg': r['neg'], 'toned': r['toned']}, ws=ws) == 'logged':
                n += 1
    return n


# ---------- расписание ----------
def tick(now: dt.datetime | None = None, ws: str = config.WORKSPACE) -> dict:
    ensure()
    c = cfg(ws)
    now = now or dt.datetime.now(dt.timezone.utc)
    out = {}
    last = db.get_setting('comments:collected_at', None, ws)
    if not last or (now - _ts(last)).total_seconds() >= int(c['every_s']) - 60:
        out['collect'] = collect(ws)
        db.set_setting('comments:collected_at', now.isoformat(), ws)
    run = db.get_setting('comments:tone_run', {}, ws) or {}
    loc = now.astimezone(TZ)
    if loc.hour >= int(c['tone_hour']) and (not run.get('at') or _ts(run['at']).astimezone(TZ).date() < loc.date()):
        out['tone'] = tone(ws)
        out['alerts'] = rule_negative(ws)
    return out


def loop() -> None:
    time.sleep(300)
    while True:
        try:
            if db.q1("SELECT 1 FROM studio_directions WHERE upper(coalesce(fx_comments, 'FALSE')) = 'TRUE' LIMIT 1"):
                tick()
        except Exception as e:   # noqa — сбор комментариев не должен ронять Студию
            log.warning('комментарии: %s', e)
        time.sleep(1800)


def state(ws: str = config.WORKSPACE) -> dict:
    ensure()
    n = db.q1("SELECT count(*)::int AS n, count(*) FILTER (WHERE tone IS NULL AND NOT own)::int AS untoned FROM studio_comments WHERE workspace_id = %s", (ws,))
    return {'status': db.get_setting('comments:status', {}, ws) or {}, 'tone_run': db.get_setting('comments:tone_run', {}, ws) or {},
            'collected_at': db.get_setting('comments:collected_at', None, ws), 'total': n['n'], 'untoned': n['untoned']}
