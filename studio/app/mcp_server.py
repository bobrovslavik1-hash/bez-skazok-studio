"""MCP-вход Студии: через него Claude сам читает журнал, выпуски и расходы (и делает разрешённые действия)."""
import base64
import json

import anyio
from mcp.server.fastmcp import FastMCP, Image
from mcp.server.transport_security import TransportSecuritySettings

from . import alerts, analyst, avto, b2, backup, hostbackup, claudelog, content, costs, cover, db, directions, feeds, livevideo, localasr, loginhealth, logs, mainstats, memory, monthpack, n8n, n8nedit, peers, release, services, scenedir, shorts, sources, stats, storage, versions, video_review, ytdeep, comments, tgdeep, funnel, competitors, words, voice, botstats, inventory, steps, quickshort, outbox, scriptwork, say as say_marks

mcp = FastMCP(
    'bez-skazok-studio',
    instructions=('Студия конвейера «Без сказок»: состояние сервера, журнал запусков n8n с ошибками, выпуски, расходы на Claude и баланс, '
                  'источники новостей (список, проверка ссылки, добавление, сбор). Секреты в ответах скрыты. '
                  'Для разбора поломки начни с diagnostics_report. Удалять источники — только когда человек сам попросил. '
                  'Правка процессов n8n: n8n_workflow → n8n_edit_node (копия до правки, откат n8n_undo). '
                  'Работу веди в журнале задач: claude_tasks в начале, claude_task_start, claude_task_step после каждого шага.'),
    stateless_http=True, json_response=True, streamable_http_path='/',
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
)


async def _run(fn, *a, **kw):
    """Выполняет в отдельном потоке и скрывает секреты (ключи, токен ссылок на превью) во всём ответе."""
    return logs.redact(await anyio.to_thread.run_sync(lambda: fn(*a, **kw)))


@mcp.tool()
async def studio_overview() -> dict:
    """Сводка: сервер (диск, монтаж занят ли, n8n, worker), ошибки за сутки, последние выпуски, расходы и оценка баланса."""
    return await _run(services.overview)


@mcp.tool()
async def list_episodes(limit: int = 20, kind: str | None = None) -> list:
    """Выпуски и сценарии, новые сверху. kind: 'recording' — записи и монтаж, 'script' — сценарии, пусто — всё."""
    return await _run(services.episodes, limit, kind)


@mcp.tool()
async def get_episode(episode_id: str) -> dict:
    """Подробности выпуска: статус, сценарий (счётчики), вставки с ошибками, метаданные монтажа, стоимость по вызовам Claude."""
    ep = await _run(services.episode, episode_id)
    return ep or {'error': 'нет такого выпуска'}


@mcp.tool()
async def list_runs(limit: int = 30, view: str = 'important', workflow_id: str | None = None) -> dict:
    """Запуски процессов n8n, новые сверху: статус, длительность; у ошибок — узел и текст ошибки.
    view: important — без «пустых» проверок по расписанию, all — всё, errors — только ошибки."""
    try:
        return await _run(logs.list_runs, limit, view, workflow_id)
    except n8n.N8nError as e:
        return {'error': str(e)}


@mcp.tool()
async def get_run(execution_id: str, with_samples: bool = True) -> dict:
    """Один запуск n8n по узлам: статус и время каждого узла, ошибка, сжатые примеры данных (секреты скрыты)."""
    try:
        return await _run(logs.run_details, execution_id, with_samples)
    except n8n.N8nError as e:
        return {'error': str(e)}


@mcp.tool()
async def diagnostics_report(hours: int = 24) -> dict:
    """Тот же отчёт, что кнопка «Скачать JSON»: сводка, разбор ошибок за период, последние запуски, выпуски, расходы, источники."""
    return await _run(services.report, hours)


@mcp.tool()
async def storage_report() -> dict:
    """Хранилище: что и сколько лежит на сервере — папки выпусков по видам файлов (запись 4K, лёгкая копия, готовое видео,
    куски пересборки, шортсы, вставки; жёсткие ссылки — один раз), базы и самые большие таблицы, Docker (образы, кэш сборки,
    тома, логи контейнеров — отчёт update.sh раз в час), кто и когда это убирает, риски; inventory — опись сервера коротко
    (версии, контейнеры, сервисы compose, имена переменных, тома, расписание, безопасность — Главный план 4.1).
    Только чтение, ничего не удаляет."""
    return await _run(storage.report)


@mcp.tool()
async def backup_check() -> dict:
    """Ночная копия базы: собрать полную копию как ночью (сжатую), распаковать и залить во временные копии таблиц
    (транзакция откатывается — база не меняется), сверить строки 1:1 и повторную заливку (без дублей). Размер, влезает ли
    в Telegram, таблицы вне копии (unknown — новые, дописать в backup.TABLES или EXCLUDED). host_copies (18.12, Главный план 4.2) —
    копии секретов и процессов n8n с сервера: есть ли ключ копий, последние копии (когда, размер, ушли ли в Telegram),
    последний запуск deploy/hostbackup.py и его ошибки; second_place — Google Диск, third_place (25.12) — Backblaze B2 под замком. Только чтение."""
    res = await _run(backup.check)
    try:
        res['host_copies'] = await _run(hostbackup.status)
    except Exception as e:   # noqa — проверка копии базы не должна падать из-за копий хоста
        res['host_copies'] = {'error': str(e)[:200]}
    return res


@mcp.tool()
async def copies_tool(action: str = 'status') -> dict:
    """Копии сервера (25.12, задача 84). status — ключ копий, последние копии, Google Диск, Backblaze B2 под замком. now — сделать копии сейчас:
    сервер увидит просьбу за 2 минуты (не во время монтажа), потом Telegram в :15, Google Диск в :50, B2 — в течение 5 минут. b2 — прямо сейчас
    положить набор дня в B2 (ключ вписывает Алекс в Настройках). Пароля ключа копий у Claude нет и быть не должно."""
    try:
        if action == 'now':
            return await _run(hostbackup.want, 'claude-mcp')
        if action == 'b2':
            return await _run(b2.run)
        return await _run(hostbackup.status)
    except (hostbackup.CopyError, b2.B2Error) as e:
        return {'error': str(e)}


@mcp.tool()
async def deploy_tool(action: str = 'status', sha: str = '', note: str = '', force: bool = False, tests: str = '') -> dict:
    """Выкладка кода на сервер (25.12, задача 84): сервер берёт из main ТОЛЬКО подписанный коммит. Порядок: push в main → deploy_tool(action='sign', note='что внутри').
    status — что работает, что в main, что подписано, чего ждём; repo — открыт ли код всем, принял ли GitHub ключ сервера. sign — подписать main (или sha
    из main): тесты зелёные — Студия подпишет сама в течение 2–6 минут, красные — отказ. force=True — не ждать тестов: только в крайнем случае, об этом
    уйдёт сообщение Алексу. tests — итог ПОЛНОГО прогона в чате, словами «Студия 120/120, монтаж 62/62»: код закрыт (02.01.2027), и тесты сервера монтажа
    GitHub сам не гоняет — менялась папка worker, прогони python3 ci/run_tests.py worker и передай итог; кончились минуты GitHub — так же и Студию.
    rollback — вернуть прошлый подписанный код (sha из history или пусто — предыдущий), за 2–5 минут. cancel — снять просьбу.
    Подписывать только свой код и только по задаче Алекса; чужой незнакомый коммит в main — не подписывать, сказать Алексу. Одни документы подписи не требуют."""
    try:
        if action == 'sign':
            return await _run(lambda: release.ask(sha or 'main', 'claude-mcp', note, force, tests=tests))
        if action == 'rollback':
            return await _run(release.rollback, sha, 'claude-mcp', note)
        if action == 'cancel':
            return await _run(release.cancel, 'claude-mcp')
        return await _run(release.status)
    except release.ReleaseError as e:
        return {'error': str(e)}


@mcp.tool()
async def logins_health(refresh: bool = False) -> dict:
    """Входы сервисов: живы ли и когда кончатся (25.12, задача 84) — Google (YouTube, отчёты, Таблицы), Facebook, Threads, Instagram, Telegram-канал.
    У каждого: state (ok, dead, idle, young, unknown), text, until, days_left. problems — что пора переподключить (о них Студия сама пишет Алексу раз в сутки).
    refresh=True — спросить сервисы сейчас, иначе утренняя проверка. Ключей в ответе нет."""
    st = None if refresh else await _run(db.get_setting, loginhealth.STATE)
    return {k: v for k, v in (st or await _run(loginhealth.check)).items() if k != 'said'}


@mcp.tool()
async def montage_data(episode_id: str) -> dict:
    """Слова записи и сценарий выпуска — для сверки монтажа на настоящей записи (18.12, Главный план 5): {"words": [[начало мс,
    конец мс, слово], …], "script": {…}} — тот же вид, что n8n/tests/data_*.json.gz. Слова — asr.json сервера монтажа в папке
    выпуска (сверенные AssemblyAI + GigaAM; папки живут 7 дней). Только чтение. Большой ответ — бери с _save_result_to_file."""
    return await _run(_montage_data, episode_id)


def _montage_data(episode_id: str) -> dict:
    import json as _json
    import os as _os
    import re as _re
    from . import config as _cfg
    eid = _re.sub(r'[^A-Za-z0-9_.-]', '', str(episode_id or ''))
    if not eid:
        return {'error': 'нужен id выпуска'}
    row = db.q1('SELECT id, script FROM k_episodes WHERE id = %s', (eid,))
    if not row:
        return {'error': 'нет такого выпуска'}
    p = _os.path.join(_cfg.MEDIA_DIR, eid, 'asr.json')
    if not _os.path.isfile(p):
        return {'error': 'слов записи нет на сервере (папка выпуска убрана — живёт 7 дней, или расшифровки не было)'}
    with open(p, encoding='utf-8') as f:
        rec = _json.load(f)
    words = [[w.get('start'), w.get('end'), w.get('text')] for w in rec.get('words') or [] if w.get('text') is not None]
    sc = row['script']
    if isinstance(sc, str):
        sc = _json.loads(sc or '{}')
    return {'episode': eid, 'saved_at': rec.get('saved_at'), 'words': words, 'script': sc or {}}


@mcp.tool()
async def costs_summary(days: int = 30) -> dict:
    """Расходы на Claude: сегодня, 7 и 30 дней, по дням, моделям и процессам; оценка баланса."""
    return await _run(costs.summary, days)


@mcp.tool()
async def list_sources() -> dict:
    """Источники новостей: каждый с состоянием (работает / не открывается / молчит / выключен), сколько собрано за сутки и неделю,
    плюс последние 30 материалов ленты, состояние сборщика (Студия читает ленты сама раз в 30 минут) и итог проверки
    стартового набора с сервера (catalog). У источников без группы — role_guess: куда Студия отнесла бы его сама."""
    return await _run(sources.overview)


def _src_call(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except feeds.FeedError as e:
        return {'error': str(e)}
    except (LookupError, ValueError) as e:
        return {'error': str(e)}


@mcp.tool()
async def check_source(link: str) -> dict:
    """Проверить ссылку, ничего не сохраняя: сайт (найдёт RSS), Telegram-канал (t.me/имя) или YouTube-канал (youtube.com/@имя).
    Вернёт тип, название и 5 последних материалов."""
    return await _run(_src_call, sources.check, link)


@mcp.tool()
async def add_source(link: str, name: str | None = None, direction_id: str = 'news', weight: int = 1, enabled: bool = True,
                     note: str = '', role: str | None = None) -> dict:
    """Добавить источник по ссылке (сайт, t.me/канал, youtube.com/@канал) и сразу собрать первые материалы.
    weight: 1 — обычный, 2 — важный, 3 — главный. role — группа: official (первоисточник), ua_media, front, ru_inside,
    world, opinion (мнения, не факты), signal (пропаганда/непроверенное, только как «утверждают»), resonance (резонанс Украины:
    только сигнал, сюжет — по подтверждению), propaganda (пропаганда для разбора: только рубрика Z); не указана —
    Студия отнесёт сама, если узнает источник; 'none' — без группы.
    Добавляй только те источники, о которых попросил человек."""
    return await _run(_src_call, sources.add, link, name, direction_id, weight, enabled, note, 'claude-mcp', 'main', role)


@mcp.tool()
async def update_source(source_id: int, enabled: bool | None = None, name: str | None = None, weight: int | None = None,
                        direction_id: str | None = None, note: str | None = None, role: str | None = None) -> dict:
    """Изменить источник: включить/выключить, переименовать, поменять важность (1–3), направление или группу (role)."""
    changes = {'enabled': enabled, 'name': name, 'weight': weight, 'direction_id': direction_id, 'note': note, 'role': role}
    return await _run(_src_call, sources.update, source_id, changes, 'claude-mcp')


@mcp.tool()
async def set_sources_enabled(enabled: bool, role: str = 'all') -> dict:
    """Включить или выключить разом: все источники (role='all'), одну группу (official, ua_media, front, ru_inside, world,
    opinion, signal) или источники без группы (role='none'). Выключенные не собираются и не идут в сценарии."""
    return await _run(_src_call, sources.set_enabled, enabled, role, 'claude-mcp')


@mcp.tool()
async def auto_group_sources() -> dict:
    """Разложить по группам источники без группы: Студия узнаёт известные каналы и сайты и применяет простые правила
    (госсайты — первоисточники, российские сайты — только сигнал, YouTube — мнения). Незнакомые остаются без группы."""
    return await _run(_src_call, sources.auto_group, 'claude-mcp')


@mcp.tool()
async def list_directions() -> list:
    """Направления (рубрики) и их настройки: длительность, стиль сценария, виды вставок, монтаж, папка на Диске, публикация.
    Только чтение: менять — в Студии, раздел «Направления»."""
    return await _run(directions.list_)


@mcp.tool()
async def delete_episode(episode_id: str) -> dict:
    """Удалить выпуск или сценарий целиком: запись в базе, вставки, файлы на сервере (запись, готовое видео).
    Расходы остаются в истории, исходник на Google Диске не трогается. Только по прямой просьбе человека."""
    return await _run(_src_call, services.delete_episode, episode_id, 'claude-mcp')


@mcp.tool()
async def redo_episode(episode_id: str) -> dict:
    """Пересобрать выпуск — то же, что кнопка «Пересобрать» в Студии: запись заново пройдёт монтаж под новым номером
    (старт в течение 2 минут), старый выпуск станет «Заменён новым». Только по просьбе человека."""
    return await _run(_src_call, services.episode_action, episode_id, 'redo', 'claude-mcp')


@mcp.tool()
async def montage_steps(episode_id: str = '', limit: int = 5) -> list:
    """Шаги монтажа выпуска (скачивание, звук, расшифровка, план, сборка, кадры): сколько длился каждый, с какой попытки, был ли взят
    готовым, сбои К5 и продолжение после них. episode_id пусто — последние limit выпусков. Для разбора сбоя и замера скорости."""
    return await _run(steps.show, episode_id, limit)


@mcp.tool()
async def redo_failed_inserts(episode_id: str) -> dict:
    """Переделать неудавшиеся вставки — то же, что кнопка в Студии: К4 заново делает только вставки без файла
    (остальные не трогает), итог приходит в Telegram и в inserts_redo выпуска. В готовый ролик они встают после redo_episode."""
    return await _run(_src_call, services.redo_inserts, episode_id, 'claude-mcp')


@mcp.tool()
async def remove_source(source_id: int) -> dict:
    """Удалить источник из списка (собранные материалы останутся). Только по прямой просьбе человека."""
    return await _run(_src_call, sources.remove, source_id, 'claude-mcp')


@mcp.tool()
async def collect_sources(source_id: int | None = None) -> dict:
    """Собрать свежее прямо сейчас: со всех включённых источников или с одного. Ждёт окончания и возвращает итог по каждому."""
    res = await _run(sources.collect, source_id, 'claude-mcp')
    await _run(db.audit, 'claude-mcp', 'sources_collect', {'id': source_id})
    return res


@mcp.tool()
async def feed_item(item_id: int) -> dict:
    """Один материал ленты целиком: полный текст статьи, текст поста или расшифровка видео (content), откуда и когда."""
    it = await _run(content.item, item_id)
    return it or {'error': 'нет такого материала'}


@mcp.tool()
async def feed_items(limit: int = 30, source_id: int | None = None) -> list:
    """Последние материалы из ленты источников (заголовок, ссылка, источник, время), новые сверху."""
    return await _run(sources.items, limit, source_id)


@mcp.tool()
async def list_workflows() -> list:
    """Процессы n8n: id, название, включён ли."""
    try:
        wf = await _run(n8n.workflows, True)
    except n8n.N8nError as e:
        return [{'error': str(e)}]
    return [{'id': k, 'name': v['name'], 'active': v['active']} for k, v in sorted(wf.items(), key=lambda kv: kv[1]['name'])]


@mcp.tool()
async def set_balance(amount_usd: float, note: str = '') -> dict:
    """Записать текущий остаток на счёте Claude (после пополнения). От него Студия считает оценку и предупреждает при пороге."""
    if not (0 <= amount_usd <= 10000):
        return {'error': 'сумма вне разумных пределов'}
    res = await _run(costs.set_balance, amount_usd, note, 'claude-mcp')
    return res


@mcp.tool()
async def list_versions() -> dict:
    """Версии конвейера (v1, v2, …) новые сверху: что в каждой (источники, переключатели, код, процессы n8n), чем отличается
    от предыдущей, статистика выпусков по версии (просмотры YouTube, досмотр, точность фактов, дубли, цена) и что изменилось
    после действующей версии (drift). Только чтение."""
    return await _run(versions.overview)


@mcp.tool()
async def snapshot_version(note: str) -> dict:
    """Зафиксировать текущее состояние новой версией с заметкой, что поменяли (после правок процессов n8n, кода, настроек).
    Ничего не меняет в конвейере — только записывает снимок; выпуски дальше считаются по новой версии."""
    return await _run(versions.snapshot, str(note or '')[:300], 'claude', 'manual')


@mcp.tool()
async def version_workflow(version: str, workflow: str) -> dict:
    """Граф процесса n8n из снимка версии (узлы и связи как были) — чтобы вернуть процесс к той версии через n8n.
    version — «v1»; workflow — часть имени процесса («К5», «Сценарий»). Только чтение; менять процесс — инструментами n8n."""
    return await _run(versions.workflow_of, version, workflow)


@mcp.tool()
async def audit_log(limit: int = 30) -> list:
    """Последние действия в Студии (кто, что, когда) — и людей, и Claude через MCP."""
    rows = await _run(db.q, 'SELECT actor, action, detail, at FROM studio_audit ORDER BY at DESC LIMIT %s', (max(1, min(limit, 200)),))
    for r in rows:
        r['at'] = r['at'].isoformat()
    return rows


async def _ed(fn, *a):
    try:
        return await _run(fn, *a)
    except (n8nedit.EditError, n8n.N8nError, ValueError) as e:
        return {'error': str(e)[:500]}


@mcp.tool()
async def n8n_workflow(workflow: str, node: str = '', full: bool = False) -> dict:
    """Процесс n8n по id или части имени («К5», «Сценарий»): узлы (имя, тип, поля) и связи. node — один узел целиком
    (все параметры, код). full — все узлы целиком (большой ответ). Только чтение."""
    return await _ed(n8nedit.show, workflow, node, full)


@mcp.tool()
async def n8n_lint(workflow: str = '', only_risky: bool = True) -> dict:
    """Надёжность процессов n8n (14.12): узлы с внешними сервисами (Google, Telegram, AssemblyAI, Claude, YouTube…) и их защита.
    red — нет повторов и сбой останавливает процесс (так упал монтаж 14.12); yellow — сообщение в Telegram без повтора: связь моргнёт —
    пропадёт молча; info — без повтора, процесс идёт дальше. workflow — часть имени или id; пусто — все процессы конвейера.
    Только чтение."""
    from . import n8nlint
    return await _ed(n8nlint.audit, workflow, only_risky)


@mcp.tool()
async def n8n_edit_node(workflow: str, node: str, field: str, new: str, old: str = '') -> dict:
    """Правка одного поля узла. field — путь через точку: parameters.jsCode, parameters.options.timeout, disabled.
    С old — заменить ровно одно вхождение текста old на new (для кода и промптов). Без old — записать new целиком
    (JSON-значение или текст). Перед записью Студия сохраняет копию процесса; опубликованный процесс публикуется заново.
    Особые field: «__insert__» — новый узел в связь; «__merge__» — new JSON-объект полей узла одной правкой (retryOnFail, maxTries,
    waitBetweenTries, onError…; null — убрать); «__settings__.errorWorkflow» — настройка процесса (node — любое);
    «__file__» — пачка правок одной записью из файла studio/app/n8n_edits (new — имя файла, old «dry» — только проверить)."""
    return await _ed(n8nedit.edit_node, workflow, node, field, new, old)


@mcp.tool()
async def n8n_edit_batch(workflow: str, text: str, dry_run: bool = False) -> dict:
    """Много правок одного процесса одной записью: одна копия (один n8n_undo) и одна публикация, а не подошла хоть одна — не пишется ничего.
    text — JSON: список {node, field, new, old} (как у n8n_edit_node) или файл правок репозитория целиком (берётся часть с id этого процесса).
    dry_run — только проверить, что правки подходят к живому процессу."""
    return await _ed(n8nedit.edit_many, workflow, text, 'claude-mcp', dry_run)


@mcp.tool()
async def n8n_replace_graph(workflow: str, graph_json: str) -> dict:
    """Записать процесс целиком: JSON {nodes, connections[, settings]} (добавить/удалить узлы, связи). Копия до записи сохраняется."""
    return await _ed(n8nedit.replace_graph, workflow, graph_json)


@mcp.tool()
async def n8n_create_workflow(name: str, graph_json: str) -> dict:
    """Новый процесс n8n (выключенный): JSON {nodes, connections[, settings]}."""
    return await _ed(n8nedit.create, name, graph_json)


@mcp.tool()
async def n8n_set_active(workflow: str, active: bool) -> dict:
    """Включить или выключить процесс n8n. Только по прямой просьбе человека."""
    return await _ed(n8nedit.set_active, workflow, active)


@mcp.tool()
async def n8n_delete_temp(workflow: str) -> dict:
    """Удалить ВРЕМЕННЫЙ процесс n8n (18.12, правило Алекса: созданные Claude временные процессы удалять самому, когда не нужны):
    только если в названии «ВРЕМЕННО» и он выключен. Перед удалением — копия графа (n8n_backups по id). Рабочие так не удалить."""
    return await _ed(n8nedit.delete_temp, workflow)


@mcp.tool()
async def n8n_backups(workflow: str, limit: int = 10) -> list | dict:
    """Копии процесса до правок через Студию (id, когда, кто, что правили)."""
    return await _ed(n8nedit.backups, workflow, limit)


@mcp.tool()
async def n8n_undo(workflow: str, backup_id: int | None = None) -> dict:
    """Вернуть процесс к копии до правки (последней или указанной backup_id). Текущее состояние тоже сохраняется копией."""
    return await _ed(n8nedit.undo, workflow, backup_id)


@mcp.tool()
async def flows_tool(action: str = 'list', flow: str = '') -> dict:
    """Процессы студии: кто ведёт — n8n или движок Студии (23.12, задача 80; экран «Процессы»). action:
    list — все процессы и входы сервисов; check — можно ли перевести (сверяет с живым n8n, ничего не меняет);
    studio — перевести на Студию; n8n — вернуть в n8n. Переводить и возвращать — только по прямой просьбе Алекса.
    flow — id процесса, часть имени или часть студии: service, answers, stats, publish, bot, montage; пусто — все (кроме studio).
    Процесс, который ведёт Студия, правят в коде: studio/app/flow/graphs/<id>.json, а не через n8n_edit_node."""
    return await _ed(flow_mcp, action, flow)


def flow_mcp(action: str, ref: str) -> dict:
    from .flow import plan, runs
    ref = str(ref or '').strip()
    ids = [i for i, m in plan.META.items() if not ref or ref in (i, m['part']) or ref.lower() in (m['title'] + ' ' + runs.flows()[i].name).lower()]
    if ref in plan.SUBS:
        raise ValueError(f'это под-процесс («{plan.SUBS[ref]}») — идёт вместе с тем, кто его зовёт')
    if not ids:
        raise ValueError(f'нет процесса «{ref}»')
    if action == 'check':
        return {'flows': [{'id': i, 'title': plan.META[i]['title'], 'studio': runs.on(i), 'stop': runs.ready(i)} for i in ids], 'busy': runs.busy()}
    if action in ('studio', 'n8n'):
        if not ref:
            raise ValueError('назови процесс или часть студии')
        return dict(runs.switch_many(ids, action == 'studio', 'mcp'), on=sum(runs.on(i) for i in plan.META), total=len(plan.META))
    if action != 'list':
        raise ValueError('action: list, check, studio или n8n')
    d = runs.listing()
    keep = ('id', 'title', 'part', 'studio', 'since', 'when', 'last_tick', 'last_run', 'note', 'stop', 'ahead')
    return {'on': d['on'], 'total': d['total'], 'live': d['live'], 'busy': d['busy'], 'node': d['node'], 'flows': [{k: f[k] for k in keep if f.get(k)} for f in d['flows'] if f['id'] in ids],
            'logins': [{k: x[k] for k in ('name', 'kind', 'have', 'state', 'error') if x.get(k) not in (None, '')} for x in d['logins']['logins']], 'logins_report': d['logins']['report'], 'logins_wanted': d['logins']['wanted']}


@mcp.tool()
async def claude_tasks(view: str = 'open', limit: int = 10) -> list:
    """Журнал задач Claude (общий для всех аккаунтов): view open — незаконченные, all — все. С планом, шагами и «что дальше».
    Вызывай в начале каждого чата: если есть открытая задача — её продолжают, а не начинают заново."""
    return await _run(claudelog.tasks, view, limit)


@mcp.tool()
async def claude_task_start(title: str, request: str, plan: str, touches: str = '', account: str = '') -> dict:
    """Начать задачу: title — коротко; request — задача словами Алекса; plan — шаги; touches — что будешь менять
    (файлы, процессы n8n) — чтобы другой аккаунт не трогал; account — «1» или «2»."""
    return await _run(claudelog.start, title, request, plan, touches, account)


@mcp.tool()
async def claude_task_step(task_id: int, done: str, changed: str = '', next: str = '', account: str = '', plan: str = '') -> dict:
    """После КАЖДОГО шага: done — что сделано; changed — файлы, коммиты, процессы n8n; next — что дальше. Лимит может
    оборваться в любой момент — пиши сразу, не копи. plan — новый план, если поменялся."""
    return await _run(claudelog.step, task_id, done, changed, next, account, plan)


@mcp.tool()
async def claude_task_finish(task_id: int, result: str, status: str = 'done', account: str = '') -> dict:
    """Закрыть задачу: result — итог для Алекса; status done или dropped."""
    return await _run(claudelog.finish, task_id, result, status, account)


@mcp.tool()
async def stats_history(direction: str = '', days: int = 60) -> dict:
    """Для аналитики: подписчики направления по дням и площадкам (сейчас, +за сутки, +за 7 дней) и числа каждого выпуска по дням
    (просмотры, лайки, комментарии, extra YouTube — subs, досмотр). direction пусто — все направления. История ведётся с 05.12."""
    return await _run(stats.history, direction, days)


@mcp.tool()
async def memory_passports(direction: str = 'news', limit: int = 3, full: bool = False, rebuild: bool = False) -> dict:
    """Память выпусков (fx_memory): паспорта последних вышедших выпусков — сюжеты (место, начало, обложка, секунды, класс памяти),
    основы слов, имена, числа, цитаты, обещания — и темы, которые держим (/держи). full — все поля. rebuild — сначала построить
    паспорта заново (как фоновый проход раз в 5 минут)."""
    out = {}
    if rebuild:
        out['rebuild'] = await _run(memory.run_once)
    out['passports'] = await _run(memory.passports, direction, limit, full)
    out['holds'] = await _run(memory.holds, direction)
    return out


@mcp.tool()
async def cover_preview(episode_id: str, template: str = '', lines: str = '', marker: str = '', photos: str = '', color: str = ''):
    """Обложки по шаблонам (08.12, «Обложка: разные шаблоны»). Без template — что есть у выпуска для обложки: порядок шаблонов
    в ротации (уровень 0 — все правила соблюдены), вставки (цифры, цитаты, посты, карты), снимки, 5 прошлых обложек.
    С template (two_photos, main, three, number, quote, post, map, face, wide, circle, half) — превью картинкой 640×360; обложка выпуска НЕ меняется.
    Свой вариант: lines — строки через «|», marker — номер вставки (для number, quote, post, map), photos — номера снимков через
    запятую; проверяется так же, как вариант Claude (цифра и цитата — только из выпуска). color — red, yellow, orange, blue, cyan,
    violet, white. template='story' (29.12) — репетиция «Фото обложки — из своей новости»: какие снимки нашлись к строкам обложки (или к своим lines) и
    как это выглядит; выпуск не меняется, ≈ 3 цента."""
    ln = [x.strip() for x in lines.split('|')] if lines.strip() else None
    ph = [x.strip() for x in photos.split(',') if x.strip()] if photos.strip() else None
    try:
        res = await anyio.to_thread.run_sync(lambda: cover.preview(episode_id, template.strip(), ln, marker.strip(), ph, color.strip()))
    except (cover.CoverError, LookupError) as e:
        return {'error': str(e)}
    small = res.pop('small', '') if isinstance(res, dict) else ''
    info = logs.redact(res)
    if small:
        return [Image(data=base64.b64decode(small), format='jpeg'), info]
    return info


@mcp.tool()
async def local_asr_check(episode_id: str, action: str = 'status', windows: str = '') -> dict:
    """Точные слова (15.12, задача 50): проверка GigaAM на прошлой записи, ничего в выпусках не меняет. action: start — сервер монтажа
    берёт звук записи прямо с Диска и распознаёт GigaAM (минуты; идёт монтаж — откажет); status — итог: скорость (speed_x — во
    сколько раз быстрее звука), память, слова GigaAM в окнах windows («116-135, 200-210» — секунды записи) и сверка со словами
    AssemblyAI этого выпуска (merge: retimed — у каких слов время GigaAM и почему, inserted — какие слова вставлены); clean —
    убрать папку проверки (/data/media/_asrcheck/<выпуск>); ear — «слух» (22.12): прослушать склейки и оговорки этой записи, ear_status —
    его итог (stats, heard — что услышано в каждом месте); ear_final / ear_status_final — то же по звуку готового ролика (оригинала на Диске уже нет);
    lab / lab_final (windows — «сколько мест/вариант», «40/1»), lab_status / lab_status_final — подсаженные места с известным ответом: сколько
    ложных повторов вырезано (должно быть 0) и сколько настоящих найдено. rehearse, rehearse_status, rehearse_done — то же, что shorts_rehearsal."""
    try:
        if action.strip().startswith('rehearse'):     # чат, открытый до 22.12, новых инструментов не видит
            return await _run(_rehearsal, action.strip(), episode_id.strip())
        return await _run(localasr.check, episode_id.strip(), action.strip() or 'status', windows)
    except Exception as e:  # noqa
        return {'error': str(e)[-400:]}


def _rehearsal(action: str, episode_id: str = '', with_: str = '') -> dict:
    action, _, more = action.partition(' ')         # «start fx_scenes» — чат, который ещё не видит with_
    if action in ('start', 'rehearse'):
        return shorts.rehearse(episode_id, with_=','.join(x for x in (with_, *more.split()) if x))
    if action in ('done', 'rehearse_done'):
        return shorts.rehearse_done()
    return shorts.rehearse_status()


@mcp.tool()
async def shorts_rehearsal(action: str = 'status', episode_id: str = '', with_: str = '') -> dict:
    """Репетиция коротких (22.12, Главный план Л1): весь путь КН2 → КН3 без новой записи и без публикации. action: start — из длинной записи
    episode_id (номер выпуска-монтажа не старше 7 дней; идёт монтаж — откажет) сервер вырезает 7 кусков в вертикальный файл «как с iPhone»,
    дальше всё само, превью — в бот; status — ход и итог (время шагов — montage.meta.timeline, итог — meta.v_result); done — убрать репетицию
    («Отменён»). with_ — новое, что ещё выключено, попробовать только в этой репетиции («fx_scenes» — «Сцены по словам»); у направления ничего
    не меняется. Занимает сервер монтажа на 15–30 минут — не запускать перед записью Алекса.
    script, script_status — то же, что script_rehearsal (проба сценария длинного): чат, открытый до 30.12, нового инструмента не видит."""
    try:
        if action.strip() in ('script', 'script_status'):
            return await _run(scriptwork.try_start, 'news', with_) if action.strip() == 'script' else await _run(scriptwork.try_state)
        return await _run(_rehearsal, action.strip() or 'status', episode_id.strip(), with_.strip())
    except Exception as e:  # noqa
        return {'error': str(e)[-400:]}


@mcp.tool()
async def script_rehearsal(action: str = 'status', direction: str = 'news', with_: str = '') -> dict:
    """Проба сценария длинного (29.12): как пишут правила К3 после правки — по сегодняшним материалам, без выпуска, без сообщений и без вставок.
    action: start — написать (в фоне, 3–8 минут, ≈ доллар Claude; лучше после публикации); status — что получилось: заголовок, порядок сюжетов, начало целиком, шортсы.
    with_ — переключатели, которые ещё выключены, только на эту пробу («fx_len_test» — короткий выпуск); у направления ничего не меняется."""
    try:
        if action.strip() == 'start':
            return await _run(scriptwork.try_start, direction.strip() or 'news', with_)
        return await _run(scriptwork.try_state)
    except Exception as e:  # noqa
        return {'error': str(e)[-400:]}


@mcp.tool()
async def say_tool(action: str = 'list', word: str = '', say: str = '') -> dict:
    """Ударения в суфлёре (29.12, say.py): у трудных имён и названий — знак ударения, только на экране суфлёра. action: list — сколько слов в словаре и последние
    со знаком; set — поставить или поправить рукой: word «Сибига», say «Сиби́га» (знак U+0301 после гласной; каждая форма слова — отдельно); off — слово без знака."""
    try:
        if action.strip() in ('set', 'off'):
            return await _run(say_marks.set_word, word, say if action.strip() == 'set' else '')
        return await _run(say_marks.listing)
    except Exception as e:  # noqa
        return {'error': str(e)[-400:]}


@mcp.tool()
async def quick_short(action: str = 'status', again: bool = False) -> dict:
    """«news 3» — короткий без длинного (26.12, quickshort.py): новости за сутки → сценарий короткого → фото и карточки; дальше КН2, КН3, КН4, как у
    обычного. action: status — шаги, сколько длился каждый, вставки и ошибка последней сборки; start — собрать (≈ 35 центов, сценарий придёт Алексу в бот;
    только по его просьбе). again=True — собрать другой, хотя сегодняшний ещё не снят: прежний станет «Заменён новым»."""
    def _go():
        if action.strip() == 'start':
            try:
                return quickshort.start('claude-mcp', again)
            except quickshort.QuickError as e:
                return {'error': str(e)}
        return {**quickshort.view(), 'last': quickshort.state()}
    return await _run(_go)


def _avto_do(a: str, episode_id: str = '', data: str = '', wide: bool = False) -> dict:
    try:
        if a == 'topic':
            return avto.topic(episode_id.strip()) or {'error': 'нет такой темы'}
        if a == 'add':
            return avto.add_topics(json.loads(data), 'claude-mcp')
        if a == 'check':
            return avto.check(data.strip(), wide)
        if a == 'redo':
            return avto.redo(episode_id.strip(), actor='claude-mcp')
        v, q = avto.view(), db.get_setting('avto:asks', {}) or {}
        return {k: v[k] for k in ('on', 'ready', 'folder', 'folder_url', 'to', 'yt_private', 'clips')} | {'episodes': v['episodes'][:12], 'hot': len(v['hot']['items']), 'threads_asks': {'n': len(q.get('items') or {}), 'mine': q.get('mine'), 'err': q.get('err'), 'ts': q.get('ts')}, 'topics': [[t['id'], t['status'], t['title']] for t in v['topics']]}
    except (ValueError, LookupError, RuntimeError) as e:
        return {'error': str(e)[:400]}


@mcp.tool()
async def avto_tool(action: str = 'status', episode_id: str = '', data: str = '', wide: bool = False) -> dict:
    """«Автоматизация» — ролики с телефона (02.01.2027, avto.py; docs/карта/АВТОМАТИЗАЦИЯ.md). action: status — включено ли, папка, ролики с ходом и причинами сбоев, темы
    и сколько их осталось; topic — сценарий темы целиком (episode_id = id темы); add — добавить темы, которые придумал Claude в чате: data = JSON-список в виде
    studio/app/avto_data/topics.json (бесплатно, в отличие от кнопки «Придумать ещё»); check — нарисовать на сервере монтажа по кадру каждого вида вставок и каждого
    экрана базы: что не рисуется (data = id одной вставки — вернуть её кадр jpg); redo — собрать ролик заново. Публикует только Алекс, кнопкой."""
    return await _run(_avto_do, action.strip(), episode_id, data, wide)


@mcp.tool()
async def scenes_tool(action: str = 'status', episode_id: str = '') -> dict:
    """Живые сцены сценария (28.12, scenedir.py, «Режиссёр сцен» — fx_scene_dir у направления). episode_id — номер СЦЕНАРИЯ (длинного или короткого).
    suggest — предложить сцены, ничего не меняя: что, где, проходит ли пробу на сервере монтажа (один запрос Claude, ≈ 5 центов); apply — предложить и поставить
    (слова текста не меняются); undo — убрать всё, что поставил режиссёр; status — что стоит и что не прошло. После записи не работает."""
    if action.startswith('avto'):      # 02.01: чат, открытый до выкладки, нового инструмента не видит — «Автоматизация» (avto, avto_check, avto_topic…) и отсюда
        return await _run(_avto_do, action[5:] or 'status', episode_id, episode_id)
    def _go():
        eid = episode_id.strip()
        try:
            if action == 'undo':
                return scenedir.undo(eid)
            if action in ('suggest', 'apply'):
                r = scenedir.suggest(eid)
                if action == 'apply':
                    return {'ok': True, **scenedir.apply(r)}
                return scenedir.view(r)
            e = db.q1("SELECT id, status, script->>'title' AS title, meta->'scene_dir' AS scenes FROM k_episodes WHERE id = %s", (eid,)) if eid else None
            return e or {'last': db.q("SELECT id, status, meta->'scene_dir' AS scenes FROM k_episodes WHERE meta ? 'scene_dir' ORDER BY created_at DESC LIMIT 4")}
        except scenedir.SceneError as x:
            return {'error': str(x)}
    return await _run(_go)


@mcp.tool()
async def quiet_messages(limit: int = 60) -> dict:
    """Сообщения, которые Алексу в Telegram не ушли (26.12, outbox.py): молчащие ленты, обновления кода, проверка и ремонт вставок, разовые сбои фоновых
    процессов, взлёты. what — почему тихое, week — сколько ушло и сколько осталось за 7 дней. Смотреть в начале работы: что из этого пора чинить."""
    return await _run(outbox.view, limit)


@mcp.tool()
async def yt_deep(episode_id: str = '') -> dict:
    """Глубокая статистика YouTube (08.12, этап 3): без episode_id — что уже собрано (по видам: reach — показы и CTR обложки
    по дням, retention — кривая удержания, traffic — источники трафика; последний день). С episode_id — сводка выпуска:
    CTR (всего и за первую неделю), удержание (доля зрителей на 10/25/50/75/90 %, где сильнее всего уходят), трафик (доли
    источников), снимки чисел через сутки, 7 и 30 дней после публикации, метки (шаблон и цвет обложки, время записи, длина,
    сюжеты, рубрики, «новое/развитие/повтор», откуда сюжеты). (10.12, шаг 4) Ещё detail — удержание подробно: горячие места
    (падения, рост, где бросают, куда перематывают — секунды, глава, вставка, фраза, речь), сюжеты на кривой (потеря в минуту,
    ускорение ухода, темп), «голые» куски ведущего, признаки выпуска; все 100 точек — на странице «YouTube подробно»."""
    if not episode_id.strip():
        return await _run(ytdeep.status)

    def _one(eid):
        s = ytdeep.summary(eid)
        d = ytdeep.detail(eid)
        if d:
            s['detail'] = {k: v for k, v in d.items() if k not in ('points', 'speech_marks')}
            s['detail']['speech_marks_n'] = len(d.get('speech_marks') or [])
        return s
    return await _run(_one, episode_id.strip())


@mcp.tool()
async def alerts_log(days: int = 7, episode: str = '') -> dict:
    """Алерты (10.12, «Аналитик» шаги 1–2): что срабатывало за days дней — правило, ключ, текст, срочное ли, ушло ли в Telegram
    (sent_at), копилось ли ночью (held). В Telegram идёт только срочное: 1 не опубликовалось, 2 сбор сломан, 3 квота YouTube,
    14 брак монтажа, 15 пульс выпуска, 16 копии, 4 взлёт (и за сутки), 5 провал, 9 всплеск FB/Threads, 10 шортс, 17 шортсы закрыты;
    wave — общее сообщение о выпуске: события 4 за сутки, 9, 10 и 17 вместе (24.12), сами они тогда записаны как несрочные;
    остальное (6 итог суток, 7 CTR, 8 крючок, 11 отписки, 13 стоимость) — только запись. episode — ещё «против ровесников» этого выпуска (1/3/6/24 ч, 7 дн: x, медиана, ×, z, n).
    Пороги — studio_settings 'alerts:cfg' и 'alerts:peers'."""
    out = {'alerts': await _run(alerts.recent, days)}
    if episode:
        out['peers'] = await _run(peers.vs_peers, episode)
    return out


@mcp.tool()
async def comments_tool(episode_id: str = '', action: str = 'get') -> dict:
    """Комментарии и тон (11.12, «Аналитик» шаг 6; comments.py). action: get — по выпуску episode_id: сколько по площадкам, доли тона,
    топ тем, последние негативные и самые залайканные; state — как идёт сбор по площадкам (ошибки прав Meta), разметка тона;
    collect — собрать Facebook и Threads сейчас; tone — разметить неразмеченные сейчас (Claude Haiku, доли цента)."""
    if action == 'state':
        return await _run(comments.state)
    if action == 'collect':
        return await _run(comments.collect)
    if action == 'tone':
        return await _run(comments.tone)
    return await _run(comments.summary, episode_id, with_list=True)


@mcp.tool()
async def tg_funnel_tool(action: str = 'state', direction: str = 'news') -> dict:
    """Telegram подробно и воронка (11.12, «Аналитик» шаг 7; tgdeep.py, funnel.py). action: state — вход Telegram для статистики
    (без секретов), как прошёл сбор по каналам; channel — канал направления за 30 дней (рост, пришли/ушли, источники, просмотры постов);
    collect — собрать сейчас (нужен вход); funnel — воронка направления за 30 дней (ссылки /go/, «Старт» с метками, вступления, заявки);
    poll — прочитать ботов сейчас."""
    if action == 'collect':
        return await _run(tgdeep.collect)
    if action == 'channel':
        return await _run(tgdeep.page, direction or 'news')
    if action == 'funnel':
        return await _run(funnel.page, direction or 'news')
    if action == 'poll':
        return await _run(funnel.poll_once)
    st = await _run(tgdeep.status)
    st.pop('api_id', None)
    return st


@mcp.tool()
async def competitors_tool(action: str = 'state', direction: str = 'news', link: str = '', channel_id: int = 0, video_id: str = '') -> dict:
    """Чужие каналы — «Конкуренты» (11.12, «Аналитик» шаг 8; competitors.py, n8n К13). action: state — сколько каналов, роликов,
    выбросов, как прошёл последний снимок, квота сегодня, Gemini; page — каналы направления и выбросы за 30 дней; videos — ролики
    канала channel_id (номер в списке); collect — снять сейчас (+ обложки и разборы, если есть ключ Gemini); add — добавить канал
    link (ссылка youtube.com/@имя) в направление — только по просьбе Алекса; probe — проверить ссылку link через К13, ничего не сохраняя
    (1 единица квоты; запасной ход — страница канала); cover / deep — разобрать ролик video_id в Gemini."""
    if action == 'probe':
        r = await _run(competitors.resolve, link)
        r['gateway'] = await _run(competitors.db.get_setting, 'competitors:gateway', {})
        return r
    if action == 'page':
        return await _run(competitors.page, direction or 'news')
    if action == 'videos':
        return await _run(competitors.channel_videos, channel_id)
    if action == 'collect':
        r = await _run(competitors.collect)
        r['analyze'] = await _run(competitors.analyze)
        return r
    if action == 'add':
        return await _run(competitors.add, link, direction or 'news', '', 2, '', 'claude')
    if action == 'cover':
        return await _run(competitors.cover_one, video_id)
    if action == 'deep':
        return await _run(competitors.deep_one, video_id)
    return await _run(competitors.state)


@mcp.tool()
async def words_tool(action: str = 'state', direction: str = 'news', month: str = '', episode_id: str = '', flag: str = '') -> dict:
    """Слова и упаковка (11.12, «Аналитик» шаг 9; words.py). action: state — сколько выпусков размечено, кэш эмоций, последние запуски;
    episode — метки выпуска episode_id (заголовок, обложка, первые ≈54 с); page — раздел месяца month ('2026-12') направления: CTR канала
    за 60 дней, группы признаков (сглаженный CTR, остаток против ожидаемого, доля на точках 2–3, вердикт кода), гипотезы из чужих
    выбросов, A/B; label — пересчитать метки сейчас; emotions — эмоция Claude Haiku сейчас (доли цента); experiment — гипотезу flag
    (words:t_q, words:t_emo=fear…) в журнал экспериментов «в плане» — только по просьбе Алекса."""
    if action == 'episode':
        return await _run(words.for_episode, episode_id) or {'note': 'меток нет: переключатель выключен или выпуск ещё не размечен'}
    if action == 'page':
        r = await _run(words.page, direction or 'news', month)
        r['groups'] = [g for g in r.get('groups') or [] if g.get('n', 0) >= 2]
        for g in r['groups']:
            g.pop('ids', None)
        return r
    if action == 'label':
        return await _run(words.label_all)
    if action == 'emotions':
        return await _run(words.emotions)
    if action == 'experiment':
        return await _run(words.hypothesis_to_experiment, direction or 'news', flag, '', '', 'claude')
    return await _run(words.state)


@mcp.tool()
async def bot_tool(text: str = '/стат', send_pdf: bool = False, use_ai: bool = True) -> dict:
    """Статистика в боте (11.12, «Аналитик» шаг 10; botstats.py): что бот ответит Алексу на text (/вчера, /сравни 12.12 15.12, свободный
    текст — Haiku выбирает команду). Ничего не отправляет в Telegram (send_pdf=True у /месяц — отправит PDF автоотчёта)."""
    return await _run(botstats.answer, text, '', 'news', botstats.config.WORKSPACE, use_ai, send_pdf)


@mcp.tool()
async def voice_tool(episode_id: str = '', action: str = 'get') -> dict:
    """Тембр и подача голоса (11.12, «Аналитик» шаг 10; voice.py, сервер монтажа /voice). action: get — сводка выпуска episode_id
    (высота Гц, живость — разброс в полутонах, громкость и перепады, по минутам, к концу); run — замерить выпуск сейчас (готовый
    ролик есть на сервере 7 дней); due — какие выпуски ждут замера; tick — один проход цикла."""
    if action == 'run':
        return await _run(voice.measure, episode_id)
    if action == 'due':
        return {'episodes': [r['id'] for r in await _run(voice.due)]}
    if action == 'tick':
        return {'done': await _run(voice.tick)}
    return await _run(voice.for_episode, episode_id)


@mcp.tool()
async def video_review_tool(episode_id: str = '', action: str = 'get', direction: str = 'news', month: str = '') -> dict:
    """Разбор видео по смыслу (11.12, «Аналитик» шаг 5; video_review.py). action: get — разбор выпуска episode_id (места: причина,
    уверенность, что видно на кадрах, почему); run — разобрать сейчас (кадры с сервера монтажа → Gemini Flash-Lite, <1 цента; нужен ключ
    Gemini в «Ключах сервисов»); month — сравнение лучших и худших выпуска за month (direction); state — ключ, лимит, потрачено."""
    if action == 'run':
        return await _run(video_review.review, episode_id, force=True, actor='claude')
    if action == 'month':
        return await _run(video_review.month_compare, direction or 'news', month)
    if action == 'state':
        return await _run(video_review.state)
    return await _run(video_review.public, episode_id)


@mcp.tool()
async def live_video_tool(action: str = 'state', episode_id: str = '', settings: dict | None = None) -> dict:
    """Живое видео в выпуске (23.12, livevideo.py): после вставок сценария Студия ищет видео событий в каналах и ленте, Claude смотрит кадры
    и берёт 3 самых сильных на выпуск, по 8–15 с, вместо фото. action: state — где включено, последние прогоны, медиатека, последняя
    репетиция; rehearse — репетиция на сценарии episode_id (в фоне 3–6 минут, в выпуске ничего не меняет, нарезка — ссылкой в бот, ~8 центов);
    run — подобрать и поставить сейчас; undo — вернуть прежние вставки; settings — показать или поменять настройки (settings={'total': 4}). scenes — что предложил бы «Режиссёр сцен» (в фоне, без episode_id — итог), scenes_undo — убрать его сцены. who — карточки «кто это» (whois.py): кого показало бы в сценарии episode_id и какой строкой; в выпуске ничего не меняет."""
    if action == 'rehearse':
        return await _run(livevideo.run_bg, episode_id, True)
    if action == 'run':
        return await _run(livevideo.run_bg, episode_id, False)
    if action == 'undo':
        return {'back': await _run(livevideo.restore, episode_id)}
    if action == 'who':
        return await _run(livevideo.who_try, episode_id)
    if action == 'scenes':              # 28.12: чат, открытый до выкладки, новых инструментов не видит — проба режиссёра сцен и отсюда
        return await _run(scenedir.try_bg, episode_id.strip())
    if action == 'scenes_undo':
        return await _run(scenedir.undo, episode_id.strip())
    if action == 'settings':
        return await _run(livevideo.set_cfg, settings or {})
    return await _run(livevideo.state)


@mcp.tool()
async def auto_report(direction: str = 'news', month: str = '', action: str = 'get', send: bool = False, id: int = 0) -> dict:
    """Месячный отчёт сам (10.12, «Аналитик» шаг 3; analyst.py, n8n К10). action: get — последний отчёт месяца (утверждения с
    подставленными числами, уверенность, замечания проверки, советы и их статусы, A/B-тесты); run — собрать сейчас в фоне (Opus пишет,
    код и Sonnet проверяют, ~$0,5; send=True — сразу PDF в Telegram; только по просьбе Алекса); send — отправить готовый отчёт id в
    Telegram. month '2026-12'; пусто — прошлый месяц, если сегодня 1–7 число, иначе текущий."""
    if action == 'run':
        return await _run(analyst.run_bg, direction or 'news', month, send, 'claude')
    if action == 'send':
        return await _run(analyst.send_report, id)
    return await _run(analyst.view, direction or 'news', month)


@mcp.tool()
async def stats_main(direction: str = 'news', days: int = 30) -> dict:
    """Статистика · «Главное» (25.12): восемь чисел направления за 7 или 30 дней против такого же отрезка до них (chg — на сколько
    изменилось, pp — в процентных пунктах, n — по скольким выпускам), выводы словами (say), лучшие и худшие выпуски. direction:
    news — длинные, short_day — короткие. together (29.12) — длинные, короткие и нарезки из длинных вместе: ролики, просмотры, лайки,
    комментарии, подписки, по дням; closed — сколько нарезок закрыто. С этого начинай любой вопрос «как дела у канала»; подробно —
    month_pack, yt_deep, what_works."""
    return await _run(mainstats.page, direction, days)


@mcp.tool()
async def what_works(direction: str = 'news', days: int = 60) -> dict:
    """Что заходит, а что нет (29.12): links — признаки выпусков (живость голоса, слова-паразиты, темп, длина, частота вставок, заголовок, час выхода…)
    против просмотров и удержания: found — подозреваемые с уровнем «похоже», none — где разницы не видно, few — мало выпусков;
    screen — что было на экране, когда уходили: pct — уход против «ведущий без вставки» (минус — уходят реже), se — разброс. Код, $0.
    «похоже» — повод для опыта «через выпуск», а не причина."""
    from . import whatworks
    return await _run(whatworks.build, direction or 'news', 'main', max(30, min(180, int(days or 60))))


@mcp.tool()
async def twenty_tool(action: str = 'get', direction: str = 'news', n: int = 0, text: str = '') -> dict:
    """«20 выпусков» (29.12, задача 99; twenty.py): длинные выпуски двадцатками по порядку выхода. action: get — двадцатка n (0 — последняя полная): восемь чисел
    (chg — против прошлой двадцатки), who — кто что принёс, minute — первая минута против просмотров за неделю, open — событие против сводки ударов, halves — первые
    десять против вторых, cuts — шортсы из длинных, eps — все выпуски, text — выводы словами. save — записать выводы двадцатки n; text — JSON:
    {"title", "at": "2026-12-29", "items": [{"fact": цифра словами, "means": что значит, "do": что делаем, "level": уверенно | похоже | пока непонятно}],
    "now": [{"text", "who": "Студия" | "Алекс, один раз"}] — что меняем, "test": [что проверяем опытом], "unknown": чего не видно}. Обычным языком: это читает Алекс;
    ежедневных дел ему не давать. Пустые items — убрать выводы."""
    from . import twenty
    if action == 'save':
        return await _run(twenty.save, direction or 'news', n, text)
    return await _run(twenty.page, direction or 'news', n, 'main', True)


@mcp.tool()
async def month_pack(direction: str = 'news', month: str = '', detail: bool = False, fmt: str = 'json') -> dict:
    """Месячный пакет для месячного разбора (10.12, этап 4; инструкция — docs/МЕСЯЧНЫЙ_РАЗБОР.md). month — '2026-12'; пусто — прошлый
    месяц, если сегодня 1–7 число, иначе текущий. Числа считает код: выпуски месяца (числа на 1/7/30 день по площадкам, CTR 1-й недели,
    удержание, трафик, метки, речь, монтаж, стоимость, фон дня), подписчики (начало → конец), суммы и медианы, всплески, топ-3 и
    анти-топ-3 на 7-й день, группы (шаблон и цвет обложки, формат Threads, рубрика, день, время записи и публикации, длина, сюжеты,
    новостной день) с enough (≥5 выпусков), речь по неделям, производство, эксперименты (вариант против базы), полнота и errors.
    detail — ещё сюжеты с секундами, главы и точки кривой удержания. fmt: json — весь пакет, brief — без строк выпусков,
    csv — таблица выпусков текстом (как файл «Скачать CSV» в Студии)."""
    pack = await _run(monthpack.build, direction or 'news', month, detail)
    if fmt == 'csv':
        return {'month': pack['month'], 'direction': pack['direction'], 'csv': monthpack.to_csv(pack).lstrip('\ufeff')}
    return monthpack.brief(pack) if fmt == 'brief' else pack


@mcp.tool()
async def experiments(direction: str = '') -> dict:
    """Журнал экспериментов (этап 4): что меняли, с какого числа (started, ends — план, stopped — факт), метрика и порог, переключатель
    направления (flag), режим (period — по датам, marks — метки «вариант/база» у выпусков), статус (planned, running, done, dropped),
    итог (verdict worked / failed / unclear, result словами). direction пусто — все направления. Цифры «вариант против базы» — в month_pack."""
    return {'experiments': await _run(monthpack.exp_list, direction), 'metrics': monthpack.METRICS}


@mcp.tool()
async def experiment_save(id: int = 0, direction: str = '', title: str = '', code: str = '', hypothesis: str = '', change: str = '',
                          metric: str = '', metric_key: str = '', threshold: str = '', flag: str = '', mode: str = '', started: str = '',
                          ends: str = '', stopped: str = '', status: str = '', verdict: str = '', result: str = '', rollback: str = '') -> dict:
    """Записать эксперимент в журнал (id 0 — новый, иначе правка; меняются только непустые поля). Новый — только после «да» Алекса
    в чате. metric_key — главная метрика для сравнения (ключ из experiments → metrics), mode period | marks, даты '2026-12-15'.
    status running без started — стартует сегодня; done/dropped без stopped — сегодня. Переключатель (flag) включает/выключает
    отдельно — в «Направлениях»; здесь только запись."""
    data = {k: v for k, v in dict(direction_id=direction, title=title, code=code, hypothesis=hypothesis, change=change, metric=metric,
                                  metric_key=metric_key, threshold=threshold, flag=flag, mode=mode, started=started, ends=ends, stopped=stopped,
                                  status=status, verdict=verdict, result=result, rollback=rollback).items() if str(v or '').strip()}
    if id:
        data['id'] = int(id)
    try:
        return await _run(monthpack.exp_save, data, 'claude')
    except (ValueError, LookupError) as e:
        return {'error': str(e)}


@mcp.tool()
async def experiment_mark(experiment_id: int, episode_id: str, arm: str = 'test') -> dict:
    """Метка выпуска в эксперименте с mode marks: arm test — вариант, base — база, пусто — снять метку."""
    try:
        return await _run(monthpack.exp_mark, experiment_id, episode_id, arm, 'claude')
    except (ValueError, LookupError) as e:
        return {'error': str(e)}


@mcp.tool()
async def server_inventory(section: str = '') -> dict:
    """Опись сервера (18.12, Главный план 4.1; только чтение, без секретов): что стоит на сервере и от чего зависит студия —
    контейнеры и образы, тома и папки с размерами, открытые порты, cron и службы, имена переменных окружения (без значений),
    Caddy, версии n8n / Postgres / Caddy, файлы compose, входы n8n по именам и где ими пользуются, таблицы баз, внешние сервисы,
    риски. Хост пишет опись раз в 6 часов и после смены скрипта (deploy/inventory.py из update.sh). Без section — сводка и риски;
    section — один раздел: host, docker, compose, n8n, postgres, caddy, ports, schedule, security, files, logins, workflows,
    tables, services, risks, watch (сторож), fresh (не устарели ли закреплённые версии; что и когда обновлял deploy/stack.py)."""
    return await _run(inventory.report, section)
