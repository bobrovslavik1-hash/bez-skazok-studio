"""В Telegram — только то, где нужен Алекс (26.12, задача 90).

Алекс 26.12: «там источник ждёт больше суток… нахуй она мне присылается… мне столько разного мусора приходит в телеграм». За 20–26.12 в очереди было 110 сообщений:
обновления кода 34, источники 30, проверка и ремонт вставок 12, репетиции Claude 10 — и меньше трёх десятков тех, что про выпуски.

Все, кто ему пишет — Студия, процессы n8n, сервер монтажа, скрипты сервера, — кладут строку в studio_outbox; «📮 Уведомления» раз в минуту шлёт те, у которых
пуст sent_at. Поэтому решает сама база: триггер на вставку ставит тихим quiet = TRUE и sent_at сразу. В Telegram они не уходят, в Студии остаются:
«Общие настройки» → «Сообщения в Telegram»; там же одна кнопка «Присылать всё подряд» (studio_settings tg:all). Сломался разбор — сообщение приходит, как раньше.

Новое сообщение: нужно действие Алекса или это его выпуск — ничего не делать, придёт; «для сведения» — строка в QUIET."""
from psycopg.types.json import Jsonb

from . import config, db

ALL = 'tg:all'
# вид, начало (регулярное выражение Postgres; пусто — любое), кроме, что это
QUIET = (
    ('source', '', '', 'лента молчит или не открывается'),                                   # видно в «Источниках»
    ('precheck', '', '', 'проверка фото до записи'),
    ('deploy', '^(✅|⛔)', '', 'обновление кода и программ'),                                # чужой код без подписи и откат — приходят
    ('security', '^🛡 Неделя', '', 'сводка охраны сервера за неделю'),                       # входы, новые пользователи, файлы — приходят
    ('n8n_error', '', '^🚨 Сбой: (К2|К3|К4 · 🖼|К5|К6|КН1|КН3|КН4|Студия · 🎬 Публикация)', 'разовый сбой фонового процесса'),   # встала статистика — скажет алерт
    ('alert', '^(⚡|🔥)', '', 'взлёт шортса или поста'),
    ('alert', '^📣', '🔒', 'взлёты выпуска вместе'),                                         # среди них закрытые шортсы — приходит
    ('episode', '^🔧 Починил вставки', '', 'ремонт вставок до записи'),
    ('episode', '^🗂 Фото-повторы', '', 'замена повторов фото'),
    ('episode', '^🎬 (Живое видео|Проверка забраковала|Видео в)', '', 'живое видео в вставках'),
    ('episode', '^📱 (КОРОТКИЙ · вставки|Короткие новости: вставки)', '', 'вставки 9:16 до записи'),
    ('episode', '^🔎 План монтажа', '', 'сверка планов монтажа'),
    ('episode', '^✅ «.*»: план монтажа теперь считает', '', 'сверка планов монтажа'),
    ('episode', '^🔁 (Монтаж споткнулся|Короткие: монтаж споткнулся)', '', 'сервер сам пробует ещё раз'),
    ('episode', '^🎛 ', '', 'ответ на твою кнопку в Студии'),
    ('episode', '^🔁 Из Студии', '', 'ответ на твою кнопку в Студии'),
    ('episode', '^🗓 «.*» выйдет на YouTube', '', 'ответ на твою кнопку в Студии'),
)


def _lit(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def sql() -> str:
    rows = ',\n        '.join(f'({_lit(k)}, {_lit(p)}, {_lit(x)})' for k, p, x, _ in QUIET)
    return f"""
ALTER TABLE studio_outbox ADD COLUMN IF NOT EXISTS quiet BOOLEAN NOT NULL DEFAULT FALSE;
CREATE INDEX IF NOT EXISTS studio_outbox_at ON studio_outbox (created_at DESC);
CREATE OR REPLACE FUNCTION studio_outbox_quiet() RETURNS trigger LANGUAGE plpgsql AS $q$
DECLARE hush BOOLEAN := FALSE; ep TEXT;
BEGIN
  IF NEW.sent_at IS NOT NULL THEN RETURN NEW; END IF;
  BEGIN
    IF EXISTS (SELECT 1 FROM studio_settings WHERE workspace_id = 'main' AND key = {_lit(ALL)} AND value = 'true'::jsonb) THEN RETURN NEW; END IF;
    hush := EXISTS (SELECT 1 FROM (VALUES
        {rows}) v(k, p, x) WHERE v.k = coalesce(NEW.kind, '') AND (v.p = '' OR NEW.text ~ v.p) AND (v.x = '' OR NEW.text !~ v.x));
    IF NOT hush AND NEW.kind = 'episode' THEN      -- репетиции Claude: пробный монтаж без съёмки
      ep := substring(NEW.text from '([a-z][a-z0-9_-]*-[0-9]{{8}}-[0-9]{{4}}-[a-z0-9]+)');
      hush := NEW.text ~ 'РЕПЕТИЦИЯ' OR (ep IS NOT NULL AND EXISTS (SELECT 1 FROM k_episodes r LEFT JOIN k_episodes s ON s.id = r.meta->>'script_id'
        WHERE r.id = ep AND (coalesce(r.script->'v', '{{}}'::jsonb) ? 'rehearsal' OR coalesce(s.script->'v', '{{}}'::jsonb) ? 'rehearsal')));
      IF hush AND ep IS NOT NULL AND NEW.text ~ 'превью готово' AND EXISTS (SELECT 1 FROM k_episodes r LEFT JOIN k_episodes s ON s.id = r.meta->>'script_id' WHERE r.id = ep
        AND (coalesce(r.script->'v', '{{}}'::jsonb) ? 'try' OR coalesce(s.script->'v', '{{}}'::jsonb) ? 'try')) THEN hush := FALSE; END IF;      -- проба нового для Алекса (shorts.rehearse with_): это превью он и ждёт
    END IF;
  EXCEPTION WHEN OTHERS THEN hush := FALSE;        -- не разобрались — пусть придёт
  END;
  IF hush THEN NEW.quiet := TRUE; NEW.sent_at := now(); END IF;
  RETURN NEW;
END $q$;
DROP TRIGGER IF EXISTS studio_outbox_quiet ON studio_outbox;
CREATE TRIGGER studio_outbox_quiet BEFORE INSERT ON studio_outbox FOR EACH ROW EXECUTE FUNCTION studio_outbox_quiet();
"""


def ensure() -> None:
    with db.pool.connection() as c:
        c.execute(sql())


def view(limit: int = 60, ws: str = config.WORKSPACE) -> dict:
    """Что осталось в Студии: последние тихие сообщения и счёт за неделю. what — почему тихое."""
    week = db.q1("SELECT count(*) FILTER (WHERE quiet)::int AS quiet, count(*) FILTER (WHERE NOT quiet)::int AS sent FROM studio_outbox WHERE created_at > now() - interval '7 days'")
    rules = Jsonb([{'i': i, 'k': k, 'p': p, 'x': x} for i, (k, p, x, _) in enumerate(QUIET)])
    rows = db.q("""SELECT o.text, o.created_at, (SELECT min(v.i) FROM jsonb_to_recordset(%s::jsonb) AS v(i int, k text, p text, x text)
                      WHERE v.k = coalesce(o.kind, '') AND (v.p = '' OR o.text ~ v.p) AND (v.x = '' OR o.text !~ v.x)) AS i
                   FROM studio_outbox o WHERE o.quiet ORDER BY o.id DESC LIMIT %s""", (rules, max(1, min(int(limit), 300))))
    return {'all': db.get_setting(ALL, False, ws) is True, 'week': week,
            'items': [{'at': r['created_at'].isoformat(), 'what': QUIET[r['i']][3] if r['i'] is not None else 'репетиция Claude', 'text': r['text'][:600]} for r in rows]}


def set_all(on: bool, by: str, ws: str = config.WORKSPACE) -> dict:
    db.set_setting(ALL, bool(on), ws)
    db.audit(by, 'telegram_all', {'on': bool(on)}, ws)
    return view(ws=ws)
