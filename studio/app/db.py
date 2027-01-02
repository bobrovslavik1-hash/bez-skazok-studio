"""База: та же Postgres, что у конвейера. Таблицы Студии начинаются с studio_ и создаются при старте."""
import logging
import os

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from . import config

log = logging.getLogger('studio.db')
pool: ConnectionPool | None = None

MIGRATIONS = """
CREATE TABLE IF NOT EXISTS studio_workspaces (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, plan TEXT NOT NULL DEFAULT 'owner', created_at TIMESTAMPTZ DEFAULT now());
INSERT INTO studio_workspaces (id, name) VALUES ('main', 'Без сказок') ON CONFLICT DO NOTHING;
CREATE TABLE IF NOT EXISTS studio_users (
  id BIGSERIAL PRIMARY KEY, workspace_id TEXT NOT NULL REFERENCES studio_workspaces(id), login TEXT UNIQUE NOT NULL,
  name TEXT, pass_hash TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'owner', created_at TIMESTAMPTZ DEFAULT now(), last_login TIMESTAMPTZ);
CREATE TABLE IF NOT EXISTS studio_costs (
  execution_id TEXT NOT NULL, node TEXT NOT NULL, run_index INT NOT NULL DEFAULT 0, workspace_id TEXT NOT NULL DEFAULT 'main',
  workflow_id TEXT, workflow_name TEXT, episode_id TEXT, model TEXT,
  input_tokens INT DEFAULT 0, output_tokens INT DEFAULT 0, cache_write_tokens INT DEFAULT 0, cache_read_tokens INT DEFAULT 0,
  usd NUMERIC(12,5) NOT NULL DEFAULT 0, at TIMESTAMPTZ, PRIMARY KEY (execution_id, node, run_index));
CREATE INDEX IF NOT EXISTS studio_costs_ws_at ON studio_costs (workspace_id, at DESC);
CREATE INDEX IF NOT EXISTS studio_costs_episode ON studio_costs (episode_id);
CREATE TABLE IF NOT EXISTS studio_scan (workflow_id TEXT PRIMARY KEY, last_execution_id BIGINT NOT NULL DEFAULT 0, updated_at TIMESTAMPTZ DEFAULT now());
CREATE TABLE IF NOT EXISTS studio_balance (
  id BIGSERIAL PRIMARY KEY, workspace_id TEXT NOT NULL DEFAULT 'main', provider TEXT NOT NULL DEFAULT 'anthropic',
  balance_usd NUMERIC(10,2) NOT NULL, note TEXT, at TIMESTAMPTZ DEFAULT now());
CREATE TABLE IF NOT EXISTS studio_settings (
  workspace_id TEXT NOT NULL DEFAULT 'main', key TEXT NOT NULL, value JSONB, updated_at TIMESTAMPTZ DEFAULT now(), PRIMARY KEY (workspace_id, key));
CREATE TABLE IF NOT EXISTS studio_outbox (
  id BIGSERIAL PRIMARY KEY, workspace_id TEXT NOT NULL DEFAULT 'main', chat_id TEXT, text TEXT NOT NULL, kind TEXT,
  created_at TIMESTAMPTZ DEFAULT now(), sent_at TIMESTAMPTZ);
CREATE INDEX IF NOT EXISTS studio_outbox_pending ON studio_outbox (id) WHERE sent_at IS NULL;
CREATE TABLE IF NOT EXISTS studio_audit (
  id BIGSERIAL PRIMARY KEY, workspace_id TEXT NOT NULL DEFAULT 'main', actor TEXT, action TEXT, detail JSONB, at TIMESTAMPTZ DEFAULT now());
CREATE TABLE IF NOT EXISTS studio_sources (
  id BIGSERIAL PRIMARY KEY, workspace_id TEXT NOT NULL DEFAULT 'main', direction_id TEXT NOT NULL DEFAULT 'news',
  type TEXT NOT NULL, url TEXT NOT NULL, name TEXT NOT NULL, site_url TEXT, weight SMALLINT NOT NULL DEFAULT 1,
  enabled BOOLEAN NOT NULL DEFAULT TRUE, note TEXT,
  last_run_at TIMESTAMPTZ, last_ok_at TIMESTAMPTZ, last_error TEXT, last_new INT, fails INT NOT NULL DEFAULT 0, alert_at TIMESTAMPTZ,
  created_by TEXT, created_at TIMESTAMPTZ DEFAULT now(), updated_at TIMESTAMPTZ DEFAULT now(),
  UNIQUE (workspace_id, direction_id, type, url));
ALTER TABLE studio_sources ADD COLUMN IF NOT EXISTS role TEXT;
CREATE TABLE IF NOT EXISTS studio_texts (
  id BIGSERIAL PRIMARY KEY, workspace_id TEXT NOT NULL DEFAULT 'main', title TEXT NOT NULL, body TEXT NOT NULL,
  created_by TEXT, created_at TIMESTAMPTZ DEFAULT now(), updated_at TIMESTAMPTZ DEFAULT now());
CREATE TABLE IF NOT EXISTS studio_directions (
  workspace_id TEXT NOT NULL DEFAULT 'main', id TEXT NOT NULL, sort INT NOT NULL DEFAULT 0,
  enabled TEXT NOT NULL DEFAULT 'TRUE', name TEXT NOT NULL DEFAULT '', mode TEXT NOT NULL DEFAULT 'topic',
  sources_on TEXT NOT NULL DEFAULT 'FALSE', inserts TEXT NOT NULL DEFAULT 'card,quote,number', ai_images TEXT NOT NULL DEFAULT 'FALSE',
  language TEXT NOT NULL DEFAULT 'ru', minutes INT NOT NULL DEFAULT 15, words_per_min INT NOT NULL DEFAULT 130, shorts INT NOT NULL DEFAULT 3,
  drive_folder_id TEXT NOT NULL DEFAULT '', brand_color TEXT NOT NULL DEFAULT '#111111', accent_color TEXT NOT NULL DEFAULT '#E53935',
  logo_url TEXT NOT NULL DEFAULT '', style_prompt TEXT NOT NULL DEFAULT '',
  publish_youtube TEXT NOT NULL DEFAULT 'FALSE', publish_telegram TEXT NOT NULL DEFAULT 'FALSE', publish_tiktok TEXT NOT NULL DEFAULT 'FALSE',
  youtube_privacy TEXT NOT NULL DEFAULT 'private', stock_sources TEXT NOT NULL DEFAULT '',
  cut_pauses TEXT NOT NULL DEFAULT 'TRUE', pause_cut_ms INT NOT NULL DEFAULT 700, pause_keep_ms INT NOT NULL DEFAULT 150,
  cut_retakes TEXT NOT NULL DEFAULT 'TRUE',
  created_at TIMESTAMPTZ DEFAULT now(), updated_at TIMESTAMPTZ DEFAULT now(), updated_by TEXT,
  PRIMARY KEY (workspace_id, id));
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS publish_facebook TEXT NOT NULL DEFAULT 'FALSE';
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS publish_threads TEXT NOT NULL DEFAULT 'FALSE';
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS hashtags TEXT;
-- подача новостей: opinion — разбор и мнение ведущего (как сейчас), facts — только факты без оценок (эксперимент Alex 28.11)
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS delivery TEXT NOT NULL DEFAULT 'opinion';
-- окна публикации по расписанию («19:00,21:30»): кнопка «В ближайшее окно» у выпуска, как очередь у Buffer
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS publish_slots TEXT NOT NULL DEFAULT '';
-- бриф для вставок: «о чём эти видео и какие вставки нужны» — главная подсказка монтажу для видео без сценария (К5)
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS insert_brief TEXT NOT NULL DEFAULT '';
-- ведущий в кадре: при записи экрана/закадре выключи — тогда монтаж не выносит ведущего пип-окном в угол поверх вставок
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS host_on_camera TEXT NOT NULL DEFAULT 'TRUE';
-- эффекты монтажа (30.11): каждый можно выключить у направления, по умолчанию включены. К5 кладёт их в план монтажа (edl)
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_sfx TEXT NOT NULL DEFAULT 'TRUE';
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_bleep TEXT NOT NULL DEFAULT 'TRUE';
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_zoom TEXT NOT NULL DEFAULT 'TRUE';
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_denoise TEXT NOT NULL DEFAULT 'TRUE';
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_speedup TEXT NOT NULL DEFAULT 'TRUE';
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_shorts_fit TEXT NOT NULL DEFAULT 'TRUE';
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_long_inserts TEXT NOT NULL DEFAULT 'TRUE';
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_cover TEXT NOT NULL DEFAULT 'TRUE';
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_smart_anchors TEXT NOT NULL DEFAULT 'TRUE';
-- монтаж новостей v2 (03.12): у новостей включено, у остальных направлений — выключено (у каждого направления свой профиль).
-- Колонка без значения по умолчанию: пустую заполняем один раз, дальше значение меняет только человек в Студии.
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_clean_shots TEXT;
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_pip_docs TEXT;
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_exit TEXT;
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_locator_map TEXT;
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_read_time TEXT;
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_smart_inserts TEXT;
UPDATE studio_directions SET fx_clean_shots = CASE WHEN id = 'news' THEN 'TRUE' ELSE 'FALSE' END WHERE fx_clean_shots IS NULL;
UPDATE studio_directions SET fx_pip_docs = CASE WHEN id = 'news' THEN 'TRUE' ELSE 'FALSE' END WHERE fx_pip_docs IS NULL;
UPDATE studio_directions SET fx_exit = CASE WHEN id = 'news' THEN 'TRUE' ELSE 'FALSE' END WHERE fx_exit IS NULL;
UPDATE studio_directions SET fx_locator_map = CASE WHEN id = 'news' THEN 'TRUE' ELSE 'FALSE' END WHERE fx_locator_map IS NULL;
UPDATE studio_directions SET fx_read_time = CASE WHEN id = 'news' THEN 'TRUE' ELSE 'FALSE' END WHERE fx_read_time IS NULL;
UPDATE studio_directions SET fx_smart_inserts = CASE WHEN id = 'news' THEN 'TRUE' ELSE 'FALSE' END WHERE fx_smart_inserts IS NULL;
-- 04.12 (вечер, разбор выпуска Алексом): «ведущий в окошке 60/40» — 3 вставки из 5 с ведущим в углу, 2 из 5 на весь кадр (у новостей включено);
-- «мягкие склейки» — короткий переход звука на каждой склейке вместо обрыва (включено у всех)
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_pip_mix TEXT;
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_soft_cuts TEXT;
UPDATE studio_directions SET fx_pip_mix = CASE WHEN id = 'news' THEN 'TRUE' ELSE 'FALSE' END WHERE fx_pip_mix IS NULL;
UPDATE studio_directions SET fx_soft_cuts = 'TRUE' WHERE fx_soft_cuts IS NULL;
-- 04.12 (вечер, Алекс: «карта — полный шлак», «видео ни разу не вставлялось»): «Карта удара с расстоянием» — у ударов и атак линия
-- от места пуска (или от Киева) до цели и «≈ N км»; «Больше живых кадров» — сценарист ставит 2+ фото/видео источников на сюжет,
-- фабрика сначала пробует скачать видео из поста Telegram, не вышло — фото, как раньше. У новостей включено
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_map_route TEXT;
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_live_media TEXT;
UPDATE studio_directions SET fx_map_route = CASE WHEN id = 'news' THEN 'TRUE' ELSE 'FALSE' END WHERE fx_map_route IS NULL;
UPDATE studio_directions SET fx_live_media = CASE WHEN id = 'news' THEN 'TRUE' ELSE 'FALSE' END WHERE fx_live_media IS NULL;
-- 04.12 (вечер, Алекс: «вчерашняя обложка лучше»): «Обложка: лучшие фото» — сервер монтажа смотрит на сами снимки, картинки-текст
-- и флаги меняет на живые фото, одно — с лицом. Включено у всех (обложка у всех направлений одна и та же)
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_cover_pick TEXT;
UPDATE studio_directions SET fx_cover_pick = 'TRUE' WHERE fx_cover_pick IS NULL;
-- 04.12 (вечер, Алекс: «в Facebook заставки нету» — Facebook показывает первый кадр, красный или тёмный): «Обложка в Facebook» —
-- обложка выпуска уходит превью вместе с видео при загрузке в Facebook (meta._fb_chunked, поле thumb). Включено у всех
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_fb_thumb TEXT;
UPDATE studio_directions SET fx_fb_thumb = 'TRUE' WHERE fx_fb_thumb IS NULL;
-- 04.12 «Facebook: обложка первым кадром» — в Facebook уходит версия ролика с обложкой первой секундой (out/final_fb.mp4):
-- превью у Reels Facebook берёт с первого кадра. Включено у всех
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_fb_intro TEXT;
UPDATE studio_directions SET fx_fb_intro = 'TRUE' WHERE fx_fb_intro IS NULL;
-- 04.12: Алекс — «почему я так близко в кадре»: у новостей смена плана на склейках (+12 %) выключается один раз; включить снова — «Наезды» в Студии
UPDATE studio_directions SET fx_zoom = 'FALSE' WHERE id = 'news' AND NOT EXISTS (SELECT 1 FROM studio_settings WHERE key = 'mig:news_zoom_off_0412');
INSERT INTO studio_settings (workspace_id, key, value) VALUES ('main', 'mig:news_zoom_off_0412', 'true'::jsonb) ON CONFLICT DO NOTHING;
-- мнение ведущего своими словами (03.12, план 10г): К3 пишет мнение тезисами (segments[].opinion), суфлёр показывает их
-- отдельно, К5 не считает мнение ошибкой. У новостей включено, у остальных — выключено
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_own_opinion TEXT;
UPDATE studio_directions SET fx_own_opinion = CASE WHEN id = 'news' THEN 'TRUE' ELSE 'FALSE' END WHERE fx_own_opinion IS NULL;
-- разбор речи (03.12, план 10г, п. 4): n8n «К9 · Разбор речи» после монтажа сравнивает сценарий и запись кодом, без Claude.
-- Три показателя без общей оценки: точность фактов, доля своих слов в мнении, дубли на минуту; data — флаги цифр и обороты.
-- Переключатель fx_speech_report у направления: разбор и списки «твои обороты» / «не писать» в промпте К3. У новостей включён
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_speech_report TEXT;
UPDATE studio_directions SET fx_speech_report = CASE WHEN id = 'news' THEN 'TRUE' ELSE 'FALSE' END WHERE fx_speech_report IS NULL;
-- проверка готового файла FFmpeg до публикации (03.12, 10д п. 3): сервер монтажа после сборки смотрит потоки, длину, черноту,
-- стоп-кадр, тишину и громкость; серьёзное — выпуск не уходит по расписанию. У новостей включено, у остальных — выключено
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_file_check TEXT;
UPDATE studio_directions SET fx_file_check = CASE WHEN id = 'news' THEN 'TRUE' ELSE 'FALSE' END WHERE fx_file_check IS NULL;
-- умный отбор источников (03.12, 10д п. 4): К3 «Промпт отбора» — до 1200 материалов вместо 600, одинаковые новости склеены
-- кодом («пишут ещё N»), квоты групп источников. Только у направлений с источниками; у новостей включено
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_smart_sources TEXT;
UPDATE studio_directions SET fx_smart_sources = CASE WHEN id = 'news' THEN 'TRUE' ELSE 'FALSE' END WHERE fx_smart_sources IS NULL;
-- вставки по месту в тексте (03.12): К5 ищет фразу-якорь не дальше ~4 минут речи от прошлой вставки и берёт совпадение ближе к месту
-- по тексту сценария (раньше одна неверно найденная фраза пропускала 30 вставок). Включено у всех направлений
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_anchor_order TEXT;
UPDATE studio_directions SET fx_anchor_order = 'TRUE' WHERE fx_anchor_order IS NULL;
-- пересборка по кускам (03.12): после проверки кадров и с монтажного стола сервер монтажа собирает заново только изменённые
-- 4-минутные куски, остальные берёт готовыми. Включено у всех направлений
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_fast_redo TEXT;
UPDATE studio_directions SET fx_fast_redo = 'TRUE' WHERE fx_fast_redo IS NULL;
-- проверка вставок до записи (05.12): процесс «К4 · ✅ Проверка вставок до записи» сразу после готовых вставок смотрит файлы
-- глазами Claude и помечает брак (status = 'bad'); К5 после сборки тогда не пересобирает ролик сам, а показывает сомнительные. У новостей включено
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_precheck TEXT;
UPDATE studio_directions SET fx_precheck = CASE WHEN id = 'news' THEN 'TRUE' ELSE 'FALSE' END WHERE fx_precheck IS NULL;
-- холодное открытие (05.12): К3 начинает выпуск с 15-30 с самого сильного (живой кадр сразу) и обещания «сегодня: …»,
-- конец открытия — поле cold_open_end; сюжеты — по важности, а не по странам. У новостей включено
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_cold_open TEXT;
UPDATE studio_directions SET fx_cold_open = CASE WHEN id = 'news' THEN 'TRUE' ELSE 'FALSE' END WHERE fx_cold_open IS NULL;
-- сквозное выравнивание (05.12): К5 ставит вставки по выравниванию всего сценария с речью слово в слово (позиция — по соседям),
-- не прочитанная фраза — между прочитанными соседями с пометкой «проверь». На записях 30.11 и 01.12: 44 из 44 и 97 вставок (было 43 и 96). У новостей включено
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_align TEXT;
UPDATE studio_directions SET fx_align = CASE WHEN id = 'news' THEN 'TRUE' ELSE 'FALSE' END WHERE fx_align IS NULL;
-- не дольше 30 с одному в кадре (05.12): К5 ставит на 6 с фото/видео/карту той же темы, ведущий в окошке. У новостей включено
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_max_host TEXT;
UPDATE studio_directions SET fx_max_host = CASE WHEN id = 'news' THEN 'TRUE' ELSE 'FALSE' END WHERE fx_max_host IS NULL;
-- словарь названий для расшифровки (05.12): К5 передаёт в AssemblyAI keyterms_prompt — имена, места, каналы и источники из сценария (до 100).
-- Проверено пробным запросом 05.12: модель assemblyai-stt-3-7, русский, принято. У новостей включено
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_keyterms TEXT;
UPDATE studio_directions SET fx_keyterms = CASE WHEN id = 'news' THEN 'TRUE' ELSE 'FALSE' END WHERE fx_keyterms IS NULL;
-- заставка «Радар» (05.12): в начале выпуска вместо обычной заставки и между темами — там, где ведущий помолчал ≥ 2,3 с. У новостей включено
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_stinger TEXT;
UPDATE studio_directions SET fx_stinger = CASE WHEN id = 'news' THEN 'TRUE' ELSE 'FALSE' END WHERE fx_stinger IS NULL;
-- экран сомнительных вставок (05.12): в карточке выпуска и в монтажном столе — только вставки, которые надо посмотреть глазами
-- (место под вопросом, сомнение проверки кадров после сборки), у каждой причина, «Посмотреть место» и «Норм». У новостей включено
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_doubts TEXT;
UPDATE studio_directions SET fx_doubts = CASE WHEN id = 'news' THEN 'TRUE' ELSE 'FALSE' END WHERE fx_doubts IS NULL;
-- мнение голосом (05.12): голосовое боту-продюсеру (К2) → Whisper → в суфлёре на месте мнения темы твои слова (meta.voice_op).
-- По порядку тем; ответ голосовым на подтверждение бота — заменить мнение этой темы. У новостей включено
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_voice_opinion TEXT;
UPDATE studio_directions SET fx_voice_opinion = CASE WHEN id = 'news' THEN 'TRUE' ELSE 'FALSE' END WHERE fx_voice_opinion IS NULL;
-- «Радар» без паузы (05.12): паузы перед темой нет — монтаж вклеивает 1,7 с в ленту и ставит «Радар» поверх; речь не режется. У новостей включено
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_stinger_gap TEXT;
UPDATE studio_directions SET fx_stinger_gap = CASE WHEN id = 'news' THEN 'TRUE' ELSE 'FALSE' END WHERE fx_stinger_gap IS NULL;
-- «Ход выпуска» в Студии (05.12): что сервер делает с выпуском прямо сейчас — этапы, проценты, ошибки (live.py, сервер монтажа /progress).
-- Только показывает, конвейер не трогает. Включено у всех направлений
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_live TEXT;
UPDATE studio_directions SET fx_live = 'TRUE' WHERE fx_live IS NULL;
-- уборка после публикации (05.12, «да» Алекса): у опубликованного выпуска — запись и куски пересборки, заменённые пересборки
-- той же записи — целиком (tidy.py). Готовое видео, Facebook, шортсы — 7 дней, как раньше. Включено у всех направлений
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_tidy TEXT;
UPDATE studio_directions SET fx_tidy = 'TRUE' WHERE fx_tidy IS NULL;
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_multicam TEXT;
UPDATE studio_directions SET fx_multicam = CASE WHEN id = 'avtomatizaciya-i-uroki' THEN 'TRUE' ELSE 'FALSE' END WHERE fx_multicam IS NULL;
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_keyguard TEXT;
UPDATE studio_directions SET fx_keyguard = CASE WHEN id = 'avtomatizaciya-i-uroki' THEN 'TRUE' ELSE 'FALSE' END WHERE fx_keyguard IS NULL;
-- 06.12 Алекс: в «Автоматизации и уроках» шортсов нет (позже — отдельный конвейер). Один раз: «Шортсов» = 0; потом можно менять в Студии
UPDATE studio_directions SET shorts = 0, updated_at = now(), updated_by = 'claude' WHERE id = 'avtomatizaciya-i-uroki' AND NOT EXISTS (SELECT 1 FROM studio_settings WHERE key = 'mig:noda_shorts_off_0612');
INSERT INTO studio_settings (workspace_id, key, value) VALUES ('main', 'mig:noda_shorts_off_0612', 'true'::jsonb) ON CONFLICT DO NOTHING;
-- (04.12) свой YouTube-канал направления: вход n8n (id), которым его публикует К6. Пусто: у новостей — канал К6, у других — YouTube не публикуется
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS yt_credential_id TEXT;
-- (04.12) Instagram: Reels из шортсов вместе с YouTube (публикует Студия, вход — у направления)
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS publish_instagram TEXT NOT NULL DEFAULT 'FALSE';
-- дорожка субтитров на YouTube (03.12, 10д п. 6): К6 после загрузки выпуска грузит subs.srt (captions.insert, русский).
-- Не получилось — выпуск всё равно опубликован, в итоге публикации строка «субтитры не загрузились». У новостей включено
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_yt_captions TEXT;
UPDATE studio_directions SET fx_yt_captions = CASE WHEN id = 'news' THEN 'TRUE' ELSE 'FALSE' END WHERE fx_yt_captions IS NULL;
-- отметка «синтетический контент» на YouTube (03.12, 10д п. 8): если в выпуске стоят картинки ИИ (вставки ai_image),
-- К6 после загрузки ставит status.containsSyntheticMedia — YouTube требует отмечать реалистичный ИИ-контент.
-- Срабатывает только при картинках ИИ, поэтому включено у всех направлений
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_ai_label TEXT;
UPDATE studio_directions SET fx_ai_label = 'TRUE' WHERE fx_ai_label IS NULL;
CREATE TABLE IF NOT EXISTS studio_speech (
  episode_id TEXT PRIMARY KEY,
  direction_id TEXT NOT NULL,
  script_id TEXT,
  recorded_at TIMESTAMPTZ,
  minutes REAL,
  facts_pct REAL, facts_words INT, facts_said INT,
  numbers_total INT, numbers_ok INT, numbers_unknown INT, numbers_flags INT,
  opinion_blocks INT, opinion_sec INT, opinion_own_pct REAL,
  retakes INT, retakes_per_min REAL, wpm INT, has_opinion BOOLEAN,
  data JSONB NOT NULL DEFAULT '{}'::jsonb,
  error TEXT NOT NULL DEFAULT '',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS studio_speech_dir ON studio_speech (direction_id, recorded_at DESC);
-- списки для промпта К3 (обновляет К9 после каждого разбора): обороты из 2+ записей; hidden — что Алекс убрал в Студии
CREATE TABLE IF NOT EXISTS studio_speech_lists (
  direction_id TEXT PRIMARY KEY,
  mine JSONB NOT NULL DEFAULT '[]'::jsonb,
  skip JSONB NOT NULL DEFAULT '[]'::jsonb,
  hidden JSONB NOT NULL DEFAULT '[]'::jsonb,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- статистика выпусков по площадкам (stats.py): просмотры/лайки/комментарии, обновляются раз в несколько часов.
-- comments_data — место под будущий сбор комментариев (пока не используется)
CREATE TABLE IF NOT EXISTS studio_stats (
  workspace_id TEXT NOT NULL DEFAULT 'main',
  episode_id TEXT NOT NULL,
  platform TEXT NOT NULL,
  views BIGINT, likes BIGINT, comments BIGINT,
  extra JSONB NOT NULL DEFAULT '{}'::jsonb,
  comments_data JSONB,
  checked_at TIMESTAMPTZ DEFAULT now(),
  PRIMARY KEY (workspace_id, episode_id, platform));
-- архив статистики (03.12): что нужно, чтобы показывать и обновлять числа выпуска и после его удаления из Студии —
-- название, направление, куда опубликован (dests: id и ссылки площадок). deleted_at — когда выпуск удалили (числа остаются)
CREATE TABLE IF NOT EXISTS studio_stats_eps (
  workspace_id TEXT NOT NULL DEFAULT 'main',
  episode_id TEXT NOT NULL,
  direction_id TEXT, title TEXT, dests JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ, published_at TIMESTAMPTZ, deleted_at TIMESTAMPTZ, updated_at TIMESTAMPTZ DEFAULT now(),
  PRIMARY KEY (workspace_id, episode_id));
-- оформление: своя картинка для обоев (фото кота и т. п.). В копию базы не входит — это не данные конвейера
CREATE TABLE IF NOT EXISTS studio_assets (
  workspace_id TEXT NOT NULL DEFAULT 'main', key TEXT NOT NULL, mime TEXT NOT NULL, data BYTEA NOT NULL, size INT NOT NULL,
  updated_at TIMESTAMPTZ DEFAULT now(), updated_by TEXT, PRIMARY KEY (workspace_id, key));
-- учёт выпуска: база сама отмечает время каждой смены статуса (meta.timeline) — кто бы его ни менял: n8n или Студия.
-- Таблицу k_episodes создаёт конвейер; если её ещё нет или прав не хватает — пропускаем, Студия запускается всё равно.
DO $$
BEGIN
  IF to_regclass('public.k_episodes') IS NOT NULL THEN
    CREATE OR REPLACE FUNCTION studio_k_timeline() RETURNS trigger LANGUAGE plpgsql AS $f$
    BEGIN
      -- (12.12) заливка из копии базы (backup.restore) переносит timeline как был — без отметки «сейчас»
      IF current_setting('studio.restore', true) = '1' THEN
        RETURN NEW;
      END IF;
      IF TG_OP = 'INSERT' OR NEW.status IS DISTINCT FROM OLD.status THEN
        NEW.meta := COALESCE(NEW.meta, '{}'::jsonb) || jsonb_build_object('timeline',
          COALESCE(NEW.meta->'timeline', '[]'::jsonb) || jsonb_build_array(jsonb_build_object('s', NEW.status, 'at', now())));
      END IF;
      RETURN NEW;
    END $f$;
    IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'studio_k_timeline' AND tgrelid = 'public.k_episodes'::regclass) THEN
      CREATE TRIGGER studio_k_timeline BEFORE INSERT OR UPDATE OF status ON k_episodes
        FOR EACH ROW EXECUTE FUNCTION studio_k_timeline();
    END IF;
  END IF;
EXCEPTION WHEN OTHERS THEN
  RAISE NOTICE 'учёт этапов выпуска не включён: %', SQLERRM;
END $$;
-- монтажный стол: самый первый план монтажа (edl_auto — «Вернуть как было») и план, который сейчас пересобирается (edl_next)
DO $$
BEGIN
  IF to_regclass('public.k_episodes') IS NOT NULL THEN
    ALTER TABLE k_episodes ADD COLUMN IF NOT EXISTS edl_auto JSONB;
    ALTER TABLE k_episodes ADD COLUMN IF NOT EXISTS edl_next JSONB;
  END IF;
EXCEPTION WHEN OTHERS THEN
  RAISE NOTICE 'монтажный стол: колонки плана не добавлены: %', SQLERRM;
END $$;
-- хэштеги канала новостей выбрал владелец 27.11 (меняются в «Направлениях»; NULL — значит ещё не ставили)
UPDATE studio_directions SET hashtags = '#БезСказок #новости #война #политика' WHERE id = 'news' AND hashtags IS NULL;
CREATE TABLE IF NOT EXISTS studio_accounts (
  workspace_id TEXT NOT NULL DEFAULT 'main', credential_id TEXT NOT NULL, title TEXT NOT NULL DEFAULT '', url TEXT NOT NULL DEFAULT '',
  notes TEXT NOT NULL DEFAULT '', created_at TIMESTAMPTZ DEFAULT now(), updated_at TIMESTAMPTZ DEFAULT now(), updated_by TEXT,
  PRIMARY KEY (workspace_id, credential_id));
-- версии конвейера (03.12): снимки направлений, источников, процессов n8n и кода; журнал — какая версия когда действовала
CREATE TABLE IF NOT EXISTS studio_versions (
  id SERIAL PRIMARY KEY, workspace_id TEXT NOT NULL DEFAULT 'main', num INT NOT NULL, name TEXT NOT NULL, note TEXT NOT NULL DEFAULT '',
  kind TEXT NOT NULL DEFAULT 'manual', created_at TIMESTAMPTZ DEFAULT now(), created_by TEXT,
  code JSONB, fp JSONB, summary JSONB, directions JSONB, sources JSONB, n8n JSONB,
  UNIQUE (workspace_id, num));
CREATE TABLE IF NOT EXISTS studio_version_events (
  id BIGSERIAL PRIMARY KEY, workspace_id TEXT NOT NULL DEFAULT 'main', version_id INT NOT NULL, kind TEXT NOT NULL,
  at TIMESTAMPTZ NOT NULL DEFAULT now(), actor TEXT);
CREATE INDEX IF NOT EXISTS studio_version_events_at ON studio_version_events (workspace_id, at);
-- (05.12) история для аналитики: подписчики направления по дням и числа выпусков по дням (последнее значение дня)
CREATE TABLE IF NOT EXISTS studio_followers (
  workspace_id TEXT NOT NULL DEFAULT 'main', day DATE NOT NULL, direction_id TEXT NOT NULL, platform TEXT NOT NULL,
  followers BIGINT, err TEXT, at TIMESTAMPTZ NOT NULL DEFAULT now(), PRIMARY KEY (workspace_id, day, direction_id, platform));
CREATE TABLE IF NOT EXISTS studio_stats_daily (
  workspace_id TEXT NOT NULL DEFAULT 'main', day DATE NOT NULL, episode_id TEXT NOT NULL, platform TEXT NOT NULL,
  views BIGINT, likes BIGINT, comments BIGINT, extra JSONB NOT NULL DEFAULT '{}'::jsonb, at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (workspace_id, day, episode_id, platform));
CREATE TABLE IF NOT EXISTS studio_n8n_backups (
  id BIGSERIAL PRIMARY KEY, wid TEXT NOT NULL, name TEXT, graph JSONB NOT NULL, actor TEXT, reason TEXT, at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS studio_n8n_backups_wid ON studio_n8n_backups (wid, at DESC);
CREATE TABLE IF NOT EXISTS studio_claude_tasks (
  id BIGSERIAL PRIMARY KEY, title TEXT NOT NULL, request TEXT, plan TEXT, touches TEXT, account TEXT,
  status TEXT NOT NULL DEFAULT 'open', result TEXT, created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS studio_claude_steps (
  id BIGSERIAL PRIMARY KEY, task_id BIGINT NOT NULL, account TEXT, done TEXT NOT NULL, changed TEXT, next TEXT,
  at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS studio_claude_steps_task ON studio_claude_steps (task_id, at);
CREATE TABLE IF NOT EXISTS studio_metrics (
  at TIMESTAMPTZ NOT NULL DEFAULT now(), ram_used_pct REAL, ram_avail_gb REAL, swap_used_gb REAL, cpu_pct REAL, steal_pct REAL,
  load1 REAL, disk_free_gb REAL, busy BOOLEAN);
CREATE INDEX IF NOT EXISTS studio_metrics_at ON studio_metrics (at);
DO $$ BEGIN
  IF to_regclass('k_items') IS NOT NULL THEN
    ALTER TABLE k_items ADD COLUMN IF NOT EXISTS source_id BIGINT;
    CREATE INDEX IF NOT EXISTS k_items_source_time ON k_items (source_id, collected_at DESC);
  END IF;
END $$;
-- 08.12 «Память выпусков» (этап 1 плана «новости без повторов»): паспорт каждого вышедшего выпуска (memory.py) — сюжеты, основы слов,
-- имена, числа, цитаты, секунды, начало и обложка. К3 сравнивает свежие новости с паспортами трёх прошлых выпусков: новое / развитие /
-- повтор, правило усталости. Один паспорт на сценарий; status: aired — вышел, pending — ещё в монтаже, dead — запись отменена
CREATE TABLE IF NOT EXISTS studio_passports (
  script_id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL DEFAULT 'main', direction_id TEXT NOT NULL, episode_id TEXT,
  status TEXT NOT NULL DEFAULT 'aired', aired_at TIMESTAMPTZ, script_at TIMESTAMPTZ, data JSONB NOT NULL,
  created_at TIMESTAMPTZ DEFAULT now(), updated_at TIMESTAMPTZ DEFAULT now());
CREATE INDEX IF NOT EXISTS studio_passports_dir ON studio_passports (direction_id, aired_at DESC);
-- «Держать тему» (/держи в боте): тема остаётся главной, даже если память считает её повтором (по умолчанию 3 дня)
CREATE TABLE IF NOT EXISTS studio_memory_holds (
  id BIGSERIAL PRIMARY KEY, workspace_id TEXT NOT NULL DEFAULT 'main', direction_id TEXT NOT NULL DEFAULT 'news',
  words TEXT NOT NULL, until TIMESTAMPTZ NOT NULL, created_by TEXT, created_at TIMESTAMPTZ DEFAULT now());
CREATE INDEX IF NOT EXISTS studio_memory_holds_dir ON studio_memory_holds (direction_id, until);
-- переключатели: «Память выпусков» (К3: окно с прошлого выпуска, новое/развитие/повтор, усталость, лог в бот) — у новостей включена;
-- «Второй эшелон» (К3: рубрики Z-каналов, резонанс Украины, обещали — проверили, фейк дня, цифра дня, когда свежего мало) — у всех
-- выключен, пока в группах «Пропаганда для разбора» и «Резонанс Украины» не набрались каналы (включает Алекс или Claude по его «да»)
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_memory TEXT;
UPDATE studio_directions SET fx_memory = CASE WHEN id = 'news' THEN 'TRUE' ELSE 'FALSE' END WHERE fx_memory IS NULL;
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_echelon TEXT;
UPDATE studio_directions SET fx_echelon = 'FALSE' WHERE fx_echelon IS NULL;
-- просмотры постов Telegram (для групп «Пропаганда для разбора» и «Резонанс Украины»: пост «залетел» — в 1,5 раза выше обычного)
DO $$ BEGIN
  IF to_regclass('k_items') IS NOT NULL THEN
    ALTER TABLE k_items ADD COLUMN IF NOT EXISTS views INT;
  END IF;
END $$;
-- 06.12 Алекс: «взять у новостей полезное». Один раз включаем у «Автоматизации и уроков»: проверку готового файла (для записи экрана
-- стоп-кадр — только предупреждение), экран сомнительных вставок, субтитры на YouTube, уход вставки, словарь названий (базовый словарь техники в К5)
UPDATE studio_directions SET fx_file_check = 'TRUE', fx_doubts = 'TRUE', fx_yt_captions = 'TRUE', fx_exit = 'TRUE', fx_keyterms = 'TRUE', updated_at = now(), updated_by = 'claude'
  WHERE id = 'avtomatizaciya-i-uroki' AND NOT EXISTS (SELECT 1 FROM studio_settings WHERE key = 'mig:noda_news_flags_0612');
INSERT INTO studio_settings (workspace_id, key, value) VALUES ('main', 'mig:noda_news_flags_0612', 'true'::jsonb) ON CONFLICT DO NOTHING;
-- 08.12, этап 2 плана: «Обложка: разные шаблоны» — 8 шаблонов и ротация «не как вчера» (Студия cover.py, сервер монтажа gfx.cover_page).
-- Алекс 08.12: «просто бери и делай 8 шаблонов» — у новостей включаем один раз; у остальных выключено (откат — выключить)
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_cover_rotation TEXT;
UPDATE studio_directions SET fx_cover_rotation = 'FALSE' WHERE fx_cover_rotation IS NULL;
UPDATE studio_directions SET fx_cover_rotation = 'TRUE', updated_at = now(), updated_by = 'claude'
  WHERE id = 'news' AND NOT EXISTS (SELECT 1 FROM studio_settings WHERE key = 'mig:news_cover_rotation_0812');
INSERT INTO studio_settings (workspace_id, key, value) VALUES ('main', 'mig:news_cover_rotation_0812', 'true'::jsonb) ON CONFLICT DO NOTHING;
-- 08.12, этап 3 плана: глубокая статистика YouTube (ytdeep.py) — показы и CTR обложки по дням (Reporting API), кривая удержания,
-- источники трафика (Analytics API); числа шлёт n8n «К8-Р». Переключатель «Статистика YouTube: CTR, удержание, трафик» — только сбор,
-- выпуски не меняет: включаем у всех направлений с YouTube один раз
CREATE TABLE IF NOT EXISTS studio_stats_yt (
  workspace_id TEXT NOT NULL DEFAULT 'main', video_id TEXT NOT NULL, kind TEXT NOT NULL, day DATE NOT NULL,
  episode_id TEXT, data JSONB NOT NULL DEFAULT '{}'::jsonb, src TEXT, at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (workspace_id, video_id, kind, day));
CREATE INDEX IF NOT EXISTS studio_stats_yt_ep ON studio_stats_yt (episode_id, kind, day);
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_yt_deep TEXT;
UPDATE studio_directions SET fx_yt_deep = 'FALSE' WHERE fx_yt_deep IS NULL;
UPDATE studio_directions SET fx_yt_deep = 'TRUE', updated_at = now(), updated_by = 'claude'
  WHERE id IN ('news', 'avtomatizaciya-i-uroki') AND NOT EXISTS (SELECT 1 FROM studio_settings WHERE key = 'mig:yt_deep_0812');
INSERT INTO studio_settings (workspace_id, key, value) VALUES ('main', 'mig:yt_deep_0812', 'true'::jsonb) ON CONFLICT DO NOTHING;
-- 10.12, этап 4 плана («CRM»): месячная статистика (monthpack.py). Журнал экспериментов (что меняли, с какого числа, метрика и порог,
-- чем закончилось) и метки выпусков «вариант / база»; фон дня (studio_daybook: сколько материалов и сильных новостей было за день —
-- k_items убираются через 30 дней, поэтому снимок каждый час). Переключатель «Месячная статистика: фон дня и эксперименты»
-- (fx_month_stats) — только сбор и журнал, выпуски не меняет: включаем у новостей и «Автоматизации» один раз
CREATE TABLE IF NOT EXISTS studio_experiments (
  id BIGSERIAL PRIMARY KEY, workspace_id TEXT NOT NULL DEFAULT 'main', direction_id TEXT NOT NULL, code TEXT NOT NULL DEFAULT '',
  title TEXT NOT NULL, hypothesis TEXT NOT NULL DEFAULT '', change TEXT NOT NULL DEFAULT '', metric TEXT NOT NULL DEFAULT '',
  metric_key TEXT NOT NULL DEFAULT '', threshold TEXT NOT NULL DEFAULT '', flag TEXT NOT NULL DEFAULT '', mode TEXT NOT NULL DEFAULT 'period',
  started DATE, ends DATE, stopped DATE, status TEXT NOT NULL DEFAULT 'planned', verdict TEXT NOT NULL DEFAULT '', result TEXT NOT NULL DEFAULT '',
  rollback TEXT NOT NULL DEFAULT '', created_by TEXT, created_at TIMESTAMPTZ DEFAULT now(), updated_at TIMESTAMPTZ DEFAULT now());
CREATE INDEX IF NOT EXISTS studio_experiments_dir ON studio_experiments (workspace_id, direction_id, started);
CREATE TABLE IF NOT EXISTS studio_experiment_marks (
  experiment_id BIGINT NOT NULL, episode_id TEXT NOT NULL, arm TEXT NOT NULL DEFAULT 'test', created_by TEXT, at TIMESTAMPTZ DEFAULT now(),
  PRIMARY KEY (experiment_id, episode_id));
CREATE TABLE IF NOT EXISTS studio_daybook (
  workspace_id TEXT NOT NULL DEFAULT 'main', day DATE NOT NULL, direction_id TEXT NOT NULL, kind TEXT NOT NULL, data JSONB NOT NULL DEFAULT '{}'::jsonb,
  at TIMESTAMPTZ NOT NULL DEFAULT now(), PRIMARY KEY (workspace_id, day, direction_id, kind));
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_month_stats TEXT;
UPDATE studio_directions SET fx_month_stats = 'FALSE' WHERE fx_month_stats IS NULL;
UPDATE studio_directions SET fx_month_stats = 'TRUE', updated_at = now(), updated_by = 'claude'
  WHERE id IN ('news', 'avtomatizaciya-i-uroki') AND NOT EXISTS (SELECT 1 FROM studio_settings WHERE key = 'mig:month_stats_1012');
INSERT INTO studio_settings (workspace_id, key, value) VALUES ('main', 'mig:month_stats_1012', 'true'::jsonb) ON CONFLICT DO NOTHING;
-- 10.12, «Аналитик» шаги 1–2 (docs/АНАЛИТИК): алерты в Telegram (alerts.py) — только срочное и важное, вечерней сводки нет
-- (решение Алекса 10.12); несрочное только пишется в studio_alerts. Ранние замеры (peers.py): каждый замер выпуска моложе 8 суток
-- с возрастом в минутах — для сравнения с «ровесниками». Переключатели «Алерты в Telegram» (fx_alerts) и «Просмотры первых суток»
-- (fx_early_stats): включаем у новостей и «Автоматизации» один раз
CREATE TABLE IF NOT EXISTS studio_alerts (
  id BIGSERIAL PRIMARY KEY, workspace_id TEXT NOT NULL DEFAULT 'main', rule TEXT NOT NULL, key TEXT NOT NULL, day DATE NOT NULL,
  direction_id TEXT, text TEXT NOT NULL, urgent BOOLEAN NOT NULL DEFAULT TRUE, held BOOLEAN NOT NULL DEFAULT FALSE,
  sent_at TIMESTAMPTZ, data JSONB NOT NULL DEFAULT '{}'::jsonb, at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (workspace_id, rule, key, day));
CREATE INDEX IF NOT EXISTS studio_alerts_at ON studio_alerts (workspace_id, at DESC);
CREATE TABLE IF NOT EXISTS studio_stats_early (
  workspace_id TEXT NOT NULL DEFAULT 'main', episode_id TEXT NOT NULL, platform TEXT NOT NULL, item TEXT NOT NULL DEFAULT '',
  age_min INT NOT NULL, views BIGINT, likes BIGINT, comments BIGINT, at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (workspace_id, episode_id, platform, item, age_min));
CREATE INDEX IF NOT EXISTS studio_stats_early_ep ON studio_stats_early (episode_id, platform);
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_alerts TEXT;
UPDATE studio_directions SET fx_alerts = 'FALSE' WHERE fx_alerts IS NULL;
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_early_stats TEXT;
UPDATE studio_directions SET fx_early_stats = 'FALSE' WHERE fx_early_stats IS NULL;
UPDATE studio_directions SET fx_alerts = 'TRUE', fx_early_stats = 'TRUE', updated_at = now(), updated_by = 'claude'
  WHERE id IN ('news', 'avtomatizaciya-i-uroki') AND NOT EXISTS (SELECT 1 FROM studio_settings WHERE key = 'mig:alerts_early_1012');
INSERT INTO studio_settings (workspace_id, key, value) VALUES ('main', 'mig:alerts_early_1012', 'true'::jsonb) ON CONFLICT DO NOTHING;
-- 10.12 дубли: перечитал 2–5 предложений назад — остаётся последний дубль (К5 «Монтажный план», fx_retake_window). Включено у всех
-- (К5 без значения тоже считает включённым); выключил — дубли ищутся по-старому (начало фразы буква в букву, 80 слов)
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_retake_window TEXT NOT NULL DEFAULT 'TRUE';
-- 10.12 пересборка: куски по склейкам записи (сервер монтажа edl.chunk_by_cuts, только вместе с fx_fast_redo). Правка в одном месте
-- пересобирает один кусок, «Пересобрать» берёт готовые куски прошлого номера. Включено у всех; выключил — куски как раньше
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_chunk_by_cuts TEXT NOT NULL DEFAULT 'TRUE';
-- 15.12 задача 52 (правка 3): куски по 2 минуты записи вместо 4 (К5 «Монтажный план» → edl.chunk_s = 120). Одна правка на монтажном
-- столе пересобирает кусок вдвое короче — пересборка ≈ 4 мин вместо 5–6. Включено у всех; выкл. — куски по 4 минуты, как раньше.
-- Выпуски, собранные до включения, пересобираются своими кусками (в их плане chunk_s нет — сервер монтажа берёт 240)
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_short_chunks TEXT NOT NULL DEFAULT 'TRUE';
-- 14.12 запинки внутри слова (задача 46): AssemblyAI прячет запинку и паузу в одном растянутом слове («пригородной» 4,5 с).
-- К5 «Монтажный план» находит тишину по карте сервера монтажа (/audio → silences): паузу внутри слова вырезает, второй заход
-- оставляет, первый вырезает; повторы подряд сравнивает по корням («говорит / говорил»). Включено у новостей; выкл. — как раньше
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_hidden_pauses TEXT;
UPDATE studio_directions SET fx_hidden_pauses = 'TRUE', updated_at = now(), updated_by = 'claude'
  WHERE id = 'news' AND NOT EXISTS (SELECT 1 FROM studio_settings WHERE key = 'mig:hidden_pauses_1412');
INSERT INTO studio_settings (workspace_id, key, value) VALUES ('main', 'mig:hidden_pauses_1412', 'true'::jsonb) ON CONFLICT DO NOTHING;
-- 14.12 задача 47 «ежедневный выпуск без поломок» (вкл. у всех; выкл. — как раньше):
-- fx_asr_reuse — «Пересобрать» берёт расшифровку прошлого номера той же записи (сервер монтажа asr.json, К5 «Расшифровка уже есть?»):
--   слова те же → план тот же, кроме правки → кэш кусков берёт готовые куски (14.12 новая расшифровка: 1 кусок из 7, 20 мин)
-- fx_stinger_quiet — под «Радаром» на оставленной паузе и под заставкой в начале микрофон ведущего молчит (шорохи, движения)
-- fx_review_reel — нарезка мест для проверки: стыки вырезов, вставки под вопросом, мат — ссылка в превью, 1–3 мин вместо выпуска
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_asr_reuse TEXT NOT NULL DEFAULT 'TRUE';
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_stinger_quiet TEXT NOT NULL DEFAULT 'TRUE';
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_review_reel TEXT NOT NULL DEFAULT 'TRUE';
-- 15.12 задача 50 (план «Конвейер», шаг 1) — точные слова: GigaAM-v3 на сервере монтажа рядом с AssemblyAI (К5 «Точные слова (GigaAM)»):
-- растянутые слова AssemblyAI получают время GigaAM (метки 40 мс), второй заход, обрыв и повтор внутри них становятся отдельными
-- словами, брошенный заход в паузе («эхо») — тоже; остальные слова — AssemblyAI как есть. Сбой/долго — слова AssemblyAI. Пусто — выкл.
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_local_asr TEXT;
-- включено у новостей 15.12 (модель на сервере скачана — /health local_asr_model; выкл. переключателем — как раньше)
UPDATE studio_directions SET fx_local_asr = 'TRUE', updated_at = now(), updated_by = 'claude'
  WHERE id = 'news' AND NOT EXISTS (SELECT 1 FROM studio_settings WHERE key = 'mig:local_asr_1512');
INSERT INTO studio_settings (workspace_id, key, value) VALUES ('main', 'mig:local_asr_1512', 'true'::jsonb) ON CONFLICT DO NOTHING;
-- fx_insert_fix — ремонт вставок до записи (insfix.py): сломанный скрин — ещё раз, фото Wikimedia — поиск с повторами, «не то» фото
--   источника — скрин самой статьи; итог в Telegram. Вкл. у всех
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_insert_fix TEXT NOT NULL DEFAULT 'TRUE';
-- 10.12, «Аналитик» шаг 3 (docs/АНАЛИТИК/03_АВТООТЧЁТ.md): месячный отчёт сам, 3-го числа (analyst.py). Отчёты, память советов,
-- итоги A/B-тестов обложек YouTube (вносит Алекс формой). Переключатель «Месячный отчёт сам» (fx_auto_report) — вкл. у новостей
-- и «Автоматизации» один раз; выключен — отчёт не пишется, разбор вручную в чате (docs/МЕСЯЧНЫЙ_РАЗБОР.md)
CREATE TABLE IF NOT EXISTS studio_reports (
  id BIGSERIAL PRIMARY KEY, workspace_id TEXT NOT NULL DEFAULT 'main', direction_id TEXT NOT NULL, month TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'running', stage TEXT NOT NULL DEFAULT '', actor TEXT, error TEXT NOT NULL DEFAULT '',
  draft JSONB, report JSONB, issues JSONB NOT NULL DEFAULT '[]'::jsonb, remarks JSONB NOT NULL DEFAULT '[]'::jsonb,
  past JSONB NOT NULL DEFAULT '[]'::jsonb, mini JSONB NOT NULL DEFAULT '{}'::jsonb, keys_n INT, retried BOOLEAN NOT NULL DEFAULT FALSE,
  html TEXT, pdf BYTEA, sent_at TIMESTAMPTZ, send_error TEXT NOT NULL DEFAULT '',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS studio_reports_dm ON studio_reports (workspace_id, direction_id, month, id DESC);
CREATE TABLE IF NOT EXISTS studio_strategy_recs (
  id BIGSERIAL PRIMARY KEY, workspace_id TEXT NOT NULL DEFAULT 'main', direction_id TEXT NOT NULL, month TEXT NOT NULL, report_id BIGINT,
  area TEXT NOT NULL DEFAULT '', kind TEXT NOT NULL DEFAULT 'tweak', title TEXT NOT NULL DEFAULT '', text TEXT NOT NULL DEFAULT '',
  change TEXT NOT NULL DEFAULT '', metric_key TEXT NOT NULL DEFAULT '', expect TEXT NOT NULL DEFAULT 'up', threshold TEXT NOT NULL DEFAULT '',
  days INT NOT NULL DEFAULT 14, rollback TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'proposed', experiment_id BIGINT,
  started DATE, stopped DATE, result JSONB NOT NULL DEFAULT '{}'::jsonb, verdict TEXT NOT NULL DEFAULT '', episodes INT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS studio_strategy_recs_dm ON studio_strategy_recs (workspace_id, direction_id, month);
CREATE TABLE IF NOT EXISTS studio_ab_tests (
  id BIGSERIAL PRIMARY KEY, workspace_id TEXT NOT NULL DEFAULT 'main', direction_id TEXT NOT NULL, episode_id TEXT NOT NULL DEFAULT '',
  day DATE, variants TEXT NOT NULL DEFAULT '', result TEXT NOT NULL DEFAULT 'unclear', winner TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '',
  created_by TEXT, created_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS studio_ab_tests_d ON studio_ab_tests (workspace_id, direction_id, day);
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_auto_report TEXT;
UPDATE studio_directions SET fx_auto_report = 'FALSE' WHERE fx_auto_report IS NULL;
UPDATE studio_directions SET fx_auto_report = 'TRUE', updated_at = now(), updated_by = 'claude'
  WHERE id IN ('news', 'avtomatizaciya-i-uroki') AND NOT EXISTS (SELECT 1 FROM studio_settings WHERE key = 'mig:auto_report_1012');
INSERT INTO studio_settings (workspace_id, key, value) VALUES ('main', 'mig:auto_report_1012', 'true'::jsonb) ON CONFLICT DO NOTHING;
-- 10.12, «Аналитик», шаг 4: удержание подробно — все 100 точек кривой с секундами, где начинают и бросают смотреть, горячие места,
-- сюжеты и «голые» куски ведущего на кривой, паразиты и паузы на кривой, признаки выпуска в месячном пакете (ytdeep.detail, код, без ИИ).
-- Переключатель «Удержание подробно» (fx_retention_plus) — только показ и счёт, выпуски не меняет: вкл. у новостей и «Автоматизации» один раз
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_retention_plus TEXT;
UPDATE studio_directions SET fx_retention_plus = 'FALSE' WHERE fx_retention_plus IS NULL;
UPDATE studio_directions SET fx_retention_plus = 'TRUE', updated_at = now(), updated_by = 'claude'
  WHERE id IN ('news', 'avtomatizaciya-i-uroki') AND NOT EXISTS (SELECT 1 FROM studio_settings WHERE key = 'mig:retention_plus_1012');
INSERT INTO studio_settings (workspace_id, key, value) VALUES ('main', 'mig:retention_plus_1012', 'true'::jsonb) ON CONFLICT DO NOTHING;
-- Переключатель «Разбор видео по смыслу» (fx_video_review, 11.12, «Аналитик» шаг 5): кадры горячих мест → Gemini. Без ключа Gemini ничего не шлёт. Вкл. у новостей один раз
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_video_review TEXT;
UPDATE studio_directions SET fx_video_review = 'FALSE' WHERE fx_video_review IS NULL;
UPDATE studio_directions SET fx_video_review = 'TRUE', updated_at = now(), updated_by = 'claude'
  WHERE id = 'news' AND NOT EXISTS (SELECT 1 FROM studio_settings WHERE key = 'mig:video_review_1112');
INSERT INTO studio_settings (workspace_id, key, value) VALUES ('main', 'mig:video_review_1112', 'true'::jsonb) ON CONFLICT DO NOTHING;
-- 11.12, «Аналитик» шаг 6: один переключатель «Комментарии, Facebook и Threads подробно» (fx_comments) — вкл. у новостей и «Автоматизации» один раз
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_comments TEXT;
UPDATE studio_directions SET fx_comments = 'FALSE' WHERE fx_comments IS NULL;
UPDATE studio_directions SET fx_comments = 'TRUE', updated_at = now(), updated_by = 'claude'
  WHERE id IN ('news', 'avtomatizaciya-i-uroki') AND NOT EXISTS (SELECT 1 FROM studio_settings WHERE key = 'mig:comments_1112');
INSERT INTO studio_settings (workspace_id, key, value) VALUES ('main', 'mig:comments_1112', 'true'::jsonb) ON CONFLICT DO NOTHING;
-- 11.12, «Аналитик» шаг 7: один переключатель «Telegram подробно и воронка» (fx_tg_stats) — вкл. у новостей и «Автоматизации» один раз.
-- Без входа Telegram для статистики — как раньше (просмотры со страницы t.me/s/); ссылки /go/ перенаправляют всегда
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_tg_stats TEXT;
UPDATE studio_directions SET fx_tg_stats = 'FALSE' WHERE fx_tg_stats IS NULL;
UPDATE studio_directions SET fx_tg_stats = 'TRUE', updated_at = now(), updated_by = 'claude'
  WHERE id IN ('news', 'avtomatizaciya-i-uroki') AND NOT EXISTS (SELECT 1 FROM studio_settings WHERE key = 'mig:tg_stats_1112');
INSERT INTO studio_settings (workspace_id, key, value) VALUES ('main', 'mig:tg_stats_1112', 'true'::jsonb) ON CONFLICT DO NOTHING;
-- 11.12, «Аналитик» шаг 8: «Чужие каналы» (fx_competitors) — снимки конкурентов раз в сутки, выбросы, обложки и ролики в Gemini. Вкл. у новостей один раз
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_competitors TEXT;
UPDATE studio_directions SET fx_competitors = 'FALSE' WHERE fx_competitors IS NULL;
UPDATE studio_directions SET fx_competitors = 'TRUE', updated_at = now(), updated_by = 'claude'
  WHERE id = 'news' AND NOT EXISTS (SELECT 1 FROM studio_settings WHERE key = 'mig:competitors_1112');
INSERT INTO studio_settings (workspace_id, key, value) VALUES ('main', 'mig:competitors_1112', 'true'::jsonb) ON CONFLICT DO NOTHING;
-- 11.12, «Аналитик» шаг 9: «Слова и упаковка» (fx_words) — метки заголовка, обложки и первых ≈54 с (meta.words), эмоция — Claude Haiku
-- раз в сутки (кэш studio_words_emo по тексту), раздел words в месячном пакете. Вкл. у новостей один раз
CREATE TABLE IF NOT EXISTS studio_words_emo (
  workspace_id TEXT NOT NULL DEFAULT 'main', h TEXT NOT NULL, text TEXT NOT NULL DEFAULT '', emo TEXT NOT NULL, src TEXT NOT NULL DEFAULT 'haiku',
  at TIMESTAMPTZ NOT NULL DEFAULT now(), PRIMARY KEY (workspace_id, h));
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_words TEXT;
UPDATE studio_directions SET fx_words = 'FALSE' WHERE fx_words IS NULL;
UPDATE studio_directions SET fx_words = 'TRUE', updated_at = now(), updated_by = 'claude'
  WHERE id = 'news' AND NOT EXISTS (SELECT 1 FROM studio_settings WHERE key = 'mig:words_1112');
INSERT INTO studio_settings (workspace_id, key, value) VALUES ('main', 'mig:words_1112', 'true'::jsonb) ON CONFLICT DO NOTHING;
-- 11.12, «Аналитик» шаг 10: «Статистика в боте» (fx_bot_stats) — /вчера, /сравни, /уходы… в боте-продюсере (n8n К2 → /internal/bot),
-- свободный текст понимает Claude Haiku (только выбор команды), числа — из Студии. Вкл. у новостей один раз
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_bot_stats TEXT;
UPDATE studio_directions SET fx_bot_stats = 'FALSE' WHERE fx_bot_stats IS NULL;
UPDATE studio_directions SET fx_bot_stats = 'TRUE', updated_at = now(), updated_by = 'claude'
  WHERE id = 'news' AND NOT EXISTS (SELECT 1 FROM studio_settings WHERE key = 'mig:bot_stats_1112');
INSERT INTO studio_settings (workspace_id, key, value) VALUES ('main', 'mig:bot_stats_1112', 'true'::jsonb) ON CONFLICT DO NOTHING;
-- 18.12, задача 57 «Обложка v2» (Алекс 17.12: «сегодняшняя заставка поломанная», исследование 17.12): только шаблоны с фото
-- («два фото» → «главное» → «цифра»), без ротации «не как вчера», 2 строки до 20 знаков о темах №1–2, крупный текст, правый нижний угол
-- пустой (длительность ролика). Вкл. у новостей один раз; откат — выключить (вернётся ротация 08.12)
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_cover_v2 TEXT;
UPDATE studio_directions SET fx_cover_v2 = 'FALSE' WHERE fx_cover_v2 IS NULL;
UPDATE studio_directions SET fx_cover_v2 = 'TRUE', updated_at = now(), updated_by = 'claude'
  WHERE id = 'news' AND NOT EXISTS (SELECT 1 FROM studio_settings WHERE key = 'mig:news_cover_v2_1812');
INSERT INTO studio_settings (workspace_id, key, value) VALUES ('main', 'mig:news_cover_v2_1812', 'true'::jsonb) ON CONFLICT DO NOTHING;
-- 29.12, задача 97 «Обложки по очереди» (Алекс 29.12: обложки длинных «в одинаковом визуальном формате»): поверх «Обложки v2» — шесть видов
-- с живым фото по кругу, цвет ленты не как у двух прошлых. Вкл. у новостей один раз; откат — выключить (снова «два фото» с красной лентой)
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_cover_mix TEXT;
UPDATE studio_directions SET fx_cover_mix = 'FALSE' WHERE fx_cover_mix IS NULL;
UPDATE studio_directions SET fx_cover_mix = 'TRUE', updated_at = now(), updated_by = 'claude'
  WHERE id = 'news' AND NOT EXISTS (SELECT 1 FROM studio_settings WHERE key = 'mig:news_cover_mix_2912');
INSERT INTO studio_settings (workspace_id, key, value) VALUES ('main', 'mig:news_cover_mix_2912', 'true'::jsonb) ON CONFLICT DO NOTHING;
-- 29.12, задача 100 «Фото обложки — из своей новости» (Алекс 29.12: «если написано про дроны… чтобы про дроны… про вора — про вора»): поверх «Обложки v2»
-- снимок к каждой строке — только из её сюжета, живого нет — той же новости из ленты или архива, Claude смотрит сами снимки (coverphoto.py). Вкл. у новостей один раз
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_cover_story TEXT;
UPDATE studio_directions SET fx_cover_story = 'FALSE' WHERE fx_cover_story IS NULL;
UPDATE studio_directions SET fx_cover_story = 'TRUE', updated_at = now(), updated_by = 'claude'
  WHERE id = 'news' AND NOT EXISTS (SELECT 1 FROM studio_settings WHERE key = 'mig:news_cover_story_2912');
INSERT INTO studio_settings (workspace_id, key, value) VALUES ('main', 'mig:news_cover_story_2912', 'true'::jsonb) ON CONFLICT DO NOTHING;
-- 29.12, задача 98 «Длинный выпуск открывается сам» (Алекс 29.12: «чтобы он сразу постился, чтобы я не заходил каждый раз… а шорты так пусть
-- и будут»): К6 грузит закрытым, ставит обложку и субтитры и в конце сам открывает длинный; нарезки остаются закрытыми. Вкл. у новостей один раз
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_yt_open_long TEXT;
UPDATE studio_directions SET fx_yt_open_long = 'FALSE' WHERE fx_yt_open_long IS NULL;
UPDATE studio_directions SET fx_yt_open_long = 'TRUE', updated_at = now(), updated_by = 'claude'
  WHERE id = 'news' AND NOT EXISTS (SELECT 1 FROM studio_settings WHERE key = 'mig:news_open_long_2912');
INSERT INTO studio_settings (workspace_id, key, value) VALUES ('main', 'mig:news_open_long_2912', 'true'::jsonb) ON CONFLICT DO NOTHING;
-- 18.12, задача 57 «Ведущий крупно, вставка в углу» (Алекс 17.12 по кадру Наки): каждое 2-е фото и скрин статьи — маленькой карточкой
-- справа сверху, ведущий на весь кадр (К5 «Монтажный план» layout 'corner', сервер монтажа). Вкл. у новостей один раз
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_corner TEXT;
UPDATE studio_directions SET fx_corner = 'FALSE' WHERE fx_corner IS NULL;
UPDATE studio_directions SET fx_corner = 'TRUE', updated_at = now(), updated_by = 'claude'
  WHERE id = 'news' AND NOT EXISTS (SELECT 1 FROM studio_settings WHERE key = 'mig:news_corner_1812');
INSERT INTO studio_settings (workspace_id, key, value) VALUES ('main', 'mig:news_corner_1812', 'true'::jsonb) ON CONFLICT DO NOTHING;
-- 18.12, задача 61 (Главный план 5) «Дубли по сценарию»: К5 «Монтажный план» выстраивает всю речь напротив сценария (Витерби с возвратами
-- назад) — возврат = дубль, вырез от брошенной попытки до последней; главы, которых прежний поиск не нашёл, — по выравниванию.
-- Дополняет прежний поиск (все его вырезы остаются). Узел «Направления» в К5 передаёт его с 18.12
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_script_align TEXT;
-- 18.12 днём: сверка на 6 записях (30.11, 01.12, 10.12, 15–17.12) — прежние вырезы все на месте, найдены главы, которые прежний
-- поиск терял (16.12: №102, 108, 113; 10.12: №105), лишних вырезов нет. Решение Алекса 18.12 «делай, что можешь» → вкл. у новостей один раз
UPDATE studio_directions SET fx_script_align = 'TRUE', updated_at = now(), updated_by = 'claude'
  WHERE id = 'news' AND NOT EXISTS (SELECT 1 FROM studio_settings WHERE key = 'mig:news_script_align_1812');
INSERT INTO studio_settings (workspace_id, key, value) VALUES ('main', 'mig:news_script_align_1812', 'true'::jsonb) ON CONFLICT DO NOTHING;
-- 18.12, задача 64 «Threads: цепляющая цепочка» (Алекс: «в Threads читают — нужна триггер-движуха, правда, но с хуком»):
-- 1-й пост — обложка картинкой и крючок, 2-й — «главное за день», сюжеты с позицией и живым вопросом, ссылка — в последнем.
-- Вкл. у новостей один раз; выключи — цепочка как раньше (pubtexts.py, meta.py)
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_threads_hook TEXT;
UPDATE studio_directions SET fx_threads_hook = 'FALSE' WHERE fx_threads_hook IS NULL;
UPDATE studio_directions SET fx_threads_hook = 'TRUE', updated_at = now(), updated_by = 'claude'
  WHERE id = 'news' AND NOT EXISTS (SELECT 1 FROM studio_settings WHERE key = 'mig:news_threads_hook_1812');
INSERT INTO studio_settings (workspace_id, key, value) VALUES ('main', 'mig:news_threads_hook_1812', 'true'::jsonb) ON CONFLICT DO NOTHING;
-- 18.12, задача 65 (Главный план 6.1) «Звук: −14 LUFS без хрипа»: второй проход звука готового ролика на сервере монтажа —
-- замер всего ролика (голос + звуки монтажа + «Радар»), одно усиление до −14 LUFS, лимитер на 4× частоте (пик ≤ −1 dBTP).
-- 16–18.12 file_check каждый день: пики +0,2…+0,6 dBFS «может хрипеть», громкость −15. Видео не пережимается; ошибка — звук как раньше.
-- Узел «Направления» К5 передаёт его с 18.12. Вкл. у новостей один раз; выключи — как раньше
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_audio_master TEXT;
UPDATE studio_directions SET fx_audio_master = 'FALSE' WHERE fx_audio_master IS NULL;
UPDATE studio_directions SET fx_audio_master = 'TRUE', updated_at = now(), updated_by = 'claude'
  WHERE id = 'news' AND NOT EXISTS (SELECT 1 FROM studio_settings WHERE key = 'mig:news_audio_master_1812');
INSERT INTO studio_settings (workspace_id, key, value) VALUES ('main', 'mig:news_audio_master_1812', 'true'::jsonb) ON CONFLICT DO NOTHING;
-- 18.12, задача 66 (Алекс: «включай правила», «с завтрашнего дня 12–15 минут, сравним с выпусками»):
-- fx_day_thought — «Подача: мысль дня и заголовок-формула» (К3 «Промпт сценария»): одна мысль выпуска во вступлении и в итоге, мнение главных
--   сюжетов — ответ на вопрос сюжета, заголовок YouTube по формуле, рубрики и «Коротко»;
-- fx_len_test — «Тест длины: 12–15 мин через выпуск» (К3 «Конфиг» + «Направления»): короткий (заказ 17 мин → ролик 12–15) и обычный по очереди,
--   первый — короткий; вариант пишется в сценарий (script.len_variant), метки эксперимента «len1215» Студия ставит сама (monthpack.auto_marks).
-- Оба вкл. у новостей один раз; выключи — как раньше
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_day_thought TEXT;
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_len_test TEXT;
UPDATE studio_directions SET fx_day_thought = 'FALSE' WHERE fx_day_thought IS NULL;
UPDATE studio_directions SET fx_len_test = 'FALSE' WHERE fx_len_test IS NULL;
UPDATE studio_directions SET fx_day_thought = 'TRUE', fx_len_test = 'TRUE', updated_at = now(), updated_by = 'claude'
  WHERE id = 'news' AND NOT EXISTS (SELECT 1 FROM studio_settings WHERE key = 'mig:news_len_test_1812');
INSERT INTO studio_settings (workspace_id, key, value) VALUES ('main', 'mig:news_len_test_1812', 'true'::jsonb) ON CONFLICT DO NOTHING;
-- 18.12 вечером (Алекс): «короткий делать не будем — короткие будут отдельно, вертикальные 3–8 минут, своим монтажом; длинный — как был,
-- 17–25 минут — нормальный выпуск». Тест длины у новостей выключить один раз (эксперимент len1215 — dropped); «Мысль дня» остаётся
UPDATE studio_directions SET fx_len_test = 'FALSE', updated_at = now(), updated_by = 'claude'
  WHERE id = 'news' AND NOT EXISTS (SELECT 1 FROM studio_settings WHERE key = 'mig:news_len_test_off_1812');
INSERT INTO studio_settings (workspace_id, key, value) VALUES ('main', 'mig:news_len_test_off_1812', 'true'::jsonb) ON CONFLICT DO NOTHING;
-- 18.12, задача 59 (Главный план 3) «Пульс выпуска»: сегодня есть сценарий или запись, а превью нет к 16:00 — Telegram «стоит на шаге X»;
-- не опубликовано к 17:00 — ещё одно (alerts.py, правило 15). Вкл. у новостей один раз; выключи — молчит
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_pulse TEXT;
UPDATE studio_directions SET fx_pulse = 'FALSE' WHERE fx_pulse IS NULL;
UPDATE studio_directions SET fx_pulse = 'TRUE', updated_at = now(), updated_by = 'claude'
  WHERE id = 'news' AND NOT EXISTS (SELECT 1 FROM studio_settings WHERE key = 'mig:news_pulse_1812');
INSERT INTO studio_settings (workspace_id, key, value) VALUES ('main', 'mig:news_pulse_1812', 'true'::jsonb) ON CONFLICT DO NOTHING;
-- 22.12, задача 70 (Главный план 10.3) «План монтажа в коде»: монтажный план (вырезы, места вставок, главы, шортсы, субтитры) считает
-- сервер монтажа (worker/plan.py — перенос узла К5 «Монтажный план» один к одному). Выключено — монтаж по плану n8n, а сервер считает
-- рядом для сверки (stats.plan_py); после 5 записей подряд без отличий Студия включает сама один раз (steps.plan_check).
-- Включено — план сервера, нет ответа — план n8n. Узел «Направления» К5 передаёт его с 22.12
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_plan_py TEXT;
UPDATE studio_directions SET fx_plan_py = 'FALSE' WHERE fx_plan_py IS NULL;
-- 22.12, задача 70 (Главный план 10.2) «Сбой повторяет один шаг»: монтаж К5 после сбоя продолжается под тем же номером, готовые шаги
-- (запись, звук, слова, куски сборки) берутся готовыми. Выключено — как до 22.12: временный сбой — один раз пересборка под новым номером.
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_resume TEXT;
UPDATE studio_directions SET fx_resume = 'TRUE' WHERE fx_resume IS NULL;
-- 22.12, задача 71 (Главный план 5) «Слух: склейки и оговорки по звуку»: до сборки сервер монтажа прослушивает склейки дублей и оговорки
-- (worker/ear.py) — чистое не показывает в нарезке, слышную оговорку вырезает, вырезанное по ошибке возвращает. Выключено — как раньше.
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_ear TEXT;
UPDATE studio_directions SET fx_ear = 'FALSE' WHERE fx_ear IS NULL;
-- 22.12, вечер: слух прослушан на записях 16–22.12 (лишнего не вырезал) — включён у новостей один раз, слово Алекса; выключить — в «Направлениях»
UPDATE studio_directions SET fx_ear = 'TRUE', updated_at = now(), updated_by = 'claude'
  WHERE id = 'news' AND NOT EXISTS (SELECT 1 FROM studio_settings WHERE key = 'mig:news_ear_2212');
INSERT INTO studio_settings (workspace_id, key, value) VALUES ('main', 'mig:news_ear_2212', 'true'::jsonb) ON CONFLICT DO NOTHING;
-- шаги выпуска: копия отметок сервера монтажа (steps.json в папке выпуска) и сбои К5 (шаг «k5»); пишет Студия (steps.sync) и k_montage_failed
CREATE TABLE IF NOT EXISTS k_steps (
  episode_id TEXT NOT NULL, step TEXT NOT NULL, status TEXT, input_hash TEXT, artifact_path TEXT, started_at TIMESTAMPTZ, finished_at TIMESTAMPTZ,
  seconds REAL, attempt INT NOT NULL DEFAULT 1, fails INT NOT NULL DEFAULT 0, reused INT NOT NULL DEFAULT 0, error TEXT, note TEXT,
  updated_at TIMESTAMPTZ DEFAULT now(), PRIMARY KEY (episode_id, step));
-- Монтаж К5 остановился: p_msg — «узел: ошибка», p_exec — запуск n8n, p_id — выпуск (знает только сторож Студии steps.watch).
-- Зовут: обработчик «К5 · 🚑 Сбой монтажа» и Студия (обработчик не сработал — steps.watch). Один запуск разбирается один раз.
-- Решение: продолжить с того же места (state = wait, запись снова «новая» — К5 возьмёт её в течение 2 минут) или «Ошибка» и сообщение.
-- Не продолжаем: дело в самой записи или ключе; сервер монтажа сам уже повторял шаг и не смог; та же ошибка второй раз; продолжали уже 3 раза.
CREATE OR REPLACE FUNCTION k_montage_failed(p_msg TEXT, p_exec TEXT DEFAULT NULL, p_id TEXT DEFAULT NULL) RETURNS JSONB LANGUAGE plpgsql AS $f$
DECLARE
  msg TEXT := left(btrim(coalesce(p_msg, '')), 300);
  node TEXT := left(btrim(split_part(coalesce(p_msg, ''), ':', 1)), 80);   -- узел К5, на котором упало
  ex TEXT := coalesce(p_exec, '');
  -- временное: сеть, перегрузка, перезапуск — по кодам и по словам узлов n8n («The service refused the connection - perhaps it is offline»)
  trans BOOLEAN := coalesce(p_msg, '') ~* '(\\y(500|502|503|504|520|522|524|529|429)\\y|service unavailable|internal server error|bad gateway|gateway time-?out|timed? ?-?out|etimedout|econnreset|econnrefused|econnaborted|enotfound|epipe|eai_again|socket hang up|fetch failed|overloaded|too many requests|(not able|failed) to (process|handle) your request|refused the connection|cannot be established|is offline|closed unexpectedly|closed the connection|закрыл связь|currently not available|out-of-memory|did not finish|try again later|temporarily unavailable|connection (terminated|reset|refused|aborted|broken|error)|terminating connection|перезапус|оборвал|не ответил)';
  -- повтор не поможет: дело в записи, доступе, ключе или деньгах на счёте; остановил человек
  dead BOOLEAN := coalesce(p_msg, '') ~* '(нет видео или звука|\\y40[134]\\y|notfound|not found for url|forbidden|insufficient|payment required|credit balance|invalid x-api-key|authorization failed|остановлен вручную|больше 2,5 часа)';
  e RECORD; f RECORD; prev JSONB; n INT; act TEXT; res JSONB := '[]'::jsonb; took INT := 0;
BEGIN
  IF node IN ('Ошибка', 'Статус', 'AssemblyAI', 'Claude', 'Слот', 'Ждём', 'Готово', 'Сбой', 'Сообщить') THEN   -- «Ошибка: монтаж: …» — двоеточие в самом имени узла
    node := left(btrim(split_part(p_msg, ':', 1) || ':' || split_part(p_msg, ':', 2)), 80);
  END IF;
  IF msg ~* '(out-of-memory issue|did not finish)' THEN   -- так n8n называет запуск, оборванный его же перезапуском
    msg := CASE WHEN node = '' OR node = msg THEN '' ELSE node || ': ' END || 'n8n перезапускался посреди монтажа';
  END IF;
  IF node LIKE 'Статус: %' THEN dead := FALSE; END IF;   -- 404 на вопрос о задаче: сервер её забыл — продолжить как раз поможет
  -- 22.12 (задача 72) короткие (КН3, mode vrec, номер запуска — meta.kn3_exec): раньше их сбой не разбирал никто — выпуск молча висел «в монтаже»
  -- и 2 часа не пускал в монтаж длинные. Временный сбой — берём ту же запись ещё раз с начала (3 минуты записи), один раз; иначе «Ошибка».
  FOR e IN
    SELECT k.id, coalesce(k.drive_file_id, '') AS file_id, coalesce(k.meta->>'file_name', '') AS name FROM k_episodes k
    WHERE k.mode = 'vrec' AND k.status IN ('recording', 'rendering')
      AND ((ex <> '' AND k.meta->>'kn3_exec' = ex) OR (p_id IS NOT NULL AND k.id = p_id)) FOR UPDATE OF k
  LOOP
    act := CASE WHEN (trans OR node NOT IN ('Ошибка: загрузка', 'Ошибка: монтаж')) AND NOT dead AND e.file_id <> '' AND left(e.file_id, 9) <> 'rehearse_'
      AND NOT EXISTS (SELECT 1 FROM k_episodes o WHERE o.mode = 'vrec' AND o.drive_file_id = e.file_id AND o.meta->>'auto_redo' = 'true') THEN 'redo' ELSE 'error' END;
    UPDATE k_episodes SET status = 'error', updated_at = now(), meta = coalesce(meta, '{}'::jsonb) || jsonb_build_object('fail', msg)
      || CASE WHEN act = 'redo' THEN '{"auto_redo": true}'::jsonb ELSE '{}'::jsonb END WHERE id = e.id;
    IF act = 'redo' THEN DELETE FROM k_files WHERE drive_file_id = e.file_id; END IF;
    INSERT INTO studio_outbox (text, kind) VALUES (CASE WHEN act = 'redo'
      THEN '🔁 Короткие: монтаж споткнулся о временный сбой (запись тут ни при чём): ' || e.id || E'\n' || msg || E'\nБеру запись ещё раз сам, превью придёт как обычно.'
      ELSE '⚠️ Короткие: монтаж упал — ' || coalesce(nullif(e.name, ''), e.id) || E'\n' || msg || E'\nДлинные это не держит. Напиши Claude: «Короткие новости, восстановление».' END, 'episode');
    res := res || jsonb_build_array(jsonb_build_object('id', e.id, 'act', act, 'n', 1));
  END LOOP;
  IF jsonb_array_length(res) > 0 THEN RETURN res; END IF;
  FOR e IN
    SELECT k.id, k.direction_id, k.status, coalesce(k.drive_file_id, '') AS file_id, coalesce(k.meta, '{}'::jsonb) AS meta,
           upper(coalesce((SELECT to_jsonb(d)->>'fx_resume' FROM studio_directions d WHERE d.workspace_id = 'main' AND d.id = k.direction_id LIMIT 1), 'TRUE')) = 'TRUE' AS on_
    FROM k_episodes k
    WHERE k.status IN ('recording', 'rendering') AND k.mode IN ('rec', 'free') AND coalesce(k.meta->>'montage_job', '') = ''
      AND coalesce(k.meta->'resume'->>'state', '') <> 'wait'
      AND CASE WHEN p_id IS NOT NULL THEN k.id = p_id AND (ex = '' OR coalesce(k.meta->>'k5_exec', '') = ex)
               WHEN ex <> '' AND k.meta->>'k5_exec' IS NOT NULL THEN k.meta->>'k5_exec' = ex
               ELSE k.updated_at > now() - interval '3 hours' END
    ORDER BY k.created_at FOR UPDATE OF k
  LOOP
    prev := CASE WHEN jsonb_typeof(e.meta->'resume') = 'object' THEN e.meta->'resume' ELSE '{}'::jsonb END;
    IF ex <> '' AND prev->>'exec' = ex THEN CONTINUE; END IF;   -- этот запуск уже разобрали
    n := coalesce((prev->>'n')::int, 0);
    act := 'error';
    IF e.on_ THEN
      IF n < 3 AND NOT dead AND e.file_id <> ''
         AND (trans OR (node NOT IN ('Ошибка: загрузка', 'Ошибка: монтаж') AND coalesce(prev->>'why', '') <> msg)) THEN
        act := 'resume';
      END IF;
    ELSIF trans AND NOT dead AND coalesce(e.meta->>'file_name', '') <> '' AND NOT EXISTS (
        SELECT 1 FROM k_episodes o WHERE o.direction_id = e.direction_id AND o.meta->>'file_name' = e.meta->>'file_name'
          AND o.meta->>'auto_redo' = 'true' AND o.created_at > now() - interval '12 hours') THEN
      act := 'redo';
    END IF;
    IF act = 'resume' THEN
      UPDATE k_episodes SET status = 'recording', updated_at = now(), meta = coalesce(meta, '{}'::jsonb) || jsonb_build_object('resume', jsonb_build_object('state', 'wait', 'n', n + 1, 'step', node, 'why', msg, 'at', now(), 'exec', ex, 'was', e.status,
               'log', coalesce(prev->'log', '[]'::jsonb) || jsonb_build_array(jsonb_build_object('at', now(), 'step', node, 'why', msg)))) WHERE id = e.id;
      DELETE FROM k_files WHERE drive_file_id = e.file_id OR episode_id = e.id;
    ELSIF act = 'redo' THEN
      UPDATE k_episodes SET status = 'redo', updated_at = now(), meta = coalesce(meta, '{}'::jsonb) || jsonb_build_object('fail', msg, 'auto_redo', true) WHERE id = e.id;
      DELETE FROM k_files WHERE episode_id = e.id;
      INSERT INTO studio_outbox (text, kind) VALUES ('🔁 Монтаж споткнулся о временный сбой внешнего сервиса (запись тут ни при чём): ' || e.id || E'\n' || msg
        || E'\nПересобираю сам — один раз. Превью придёт как обычно, нажимать ничего не надо.', 'episode');
    ELSE
      UPDATE k_episodes SET status = 'error', updated_at = now(), meta = coalesce(meta, '{}'::jsonb) || jsonb_build_object('fail', msg)
        || CASE WHEN n > 0 THEN jsonb_build_object('resume', prev || jsonb_build_object('state', 'fail', 'exec', ex)) ELSE '{}'::jsonb END WHERE id = e.id;
      INSERT INTO studio_outbox (text, kind) VALUES ('⚠️ Монтаж упал: ' || e.id || E'\n' || msg || CASE WHEN n > 0 THEN E'\nПробовал продолжить сам — не помогло (повторов: ' || n || ').' ELSE '' END
        || E'\nВыпуск помечен «Ошибка» — в Студии можно нажать «Пересобрать».', 'episode');
    END IF;
    INSERT INTO k_steps (episode_id, step, status, started_at, finished_at, attempt, fails, error) VALUES (e.id, 'k5', CASE act WHEN 'error' THEN 'err' ELSE act END, now(), now(), n + 1, n + 1, msg)
      ON CONFLICT (episode_id, step) DO UPDATE SET status = EXCLUDED.status, finished_at = now(), attempt = EXCLUDED.attempt, fails = k_steps.fails + 1, error = EXCLUDED.error, updated_at = now();
    res := res || jsonb_build_array(jsonb_build_object('id', e.id, 'act', act, 'n', n + 1));
  END LOOP;
  -- упал до того, как у записи появился номер (раньше такая запись молча терялась): пусть К5 возьмёт её ещё раз, до 3 раз
  -- короткие (КН3) здесь не трогаем: у них те же имена узлов, их подбирает сторож Студии (steps.watch_short_files)
  IF p_id IS NULL AND node IN ('Отметить файл', 'Найти сценарий', 'Эпизод', 'Статус: запись получена') THEN
    FOR f IN SELECT k.drive_file_id, k.name FROM k_files k JOIN studio_directions d ON d.workspace_id = 'main' AND d.id = k.direction_id
        WHERE k.episode_id IS NULL AND k.seen_at > now() - interval '10 minutes' AND coalesce(to_jsonb(d)->>'format', 'horizontal') <> 'vertical'
    LOOP
      INSERT INTO k_steps (episode_id, step, status, started_at, finished_at, attempt, fails, error) VALUES ('file:' || f.drive_file_id, 'take', 'err', now(), now(), 1, 1, msg)
        ON CONFLICT (episode_id, step) DO UPDATE SET finished_at = now(), attempt = k_steps.attempt + 1, fails = k_steps.fails + 1, error = EXCLUDED.error, updated_at = now()
        RETURNING attempt INTO took;
      IF took <= 3 THEN
        DELETE FROM k_files WHERE drive_file_id = f.drive_file_id;
      ELSE
        INSERT INTO studio_outbox (text, kind) VALUES ('⚠️ Запись «' || coalesce(f.name, f.drive_file_id) || E'» не взялась в монтаж, пробовал 4 раза.\n' || msg || E'\nНапиши Claude: «запись не взялась в монтаж».', 'episode');
      END IF;
      res := res || jsonb_build_array(jsonb_build_object('file', f.drive_file_id, 'act', CASE WHEN took <= 3 THEN 'retake' ELSE 'lost' END, 'n', took));
    END LOOP;
  END IF;
  RETURN res;
END $f$;
-- 22.12, задача 69: Fable 5.2 ($8/$40) до сегодня считалась по цене Sonnet ($2/$10) — один раз поправить записанное (тест моделей 16.12)
UPDATE studio_costs SET usd = round((input_tokens * 8.0 + output_tokens * 40.0) / 1e6, 5)
  WHERE model ILIKE '%fable%' AND NOT EXISTS (SELECT 1 FROM studio_settings WHERE key = 'mig:fable_price_2212');
INSERT INTO studio_settings (workspace_id, key, value) VALUES ('main', 'mig:fable_price_2212', 'true'::jsonb) ON CONFLICT DO NOTHING;
-- 18.12, задача 68 «Короткие новости, шаг 1» (docs/КОРОТКИЕ_НОВОСТИ/00_ПЛАН.md): вертикальная часть студии.
-- format — 'horizontal' (как было) или 'vertical' (короткие новости 9:16: свои процессы КН1–КН4, монтаж worker/vertical.py).
-- К5 вертикальные направления не берёт (узел «Направления» К5: format <> 'vertical', правка 18.12).
-- v_seconds — длина ролика (2:50 = 170 с), v_preset — пресет раскладок кадра; fx_v_* — переключатели коротких (раздел Студии
-- «Короткие новости»). У горизонтальных направлений они ничего не значат и выключены.
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS format TEXT NOT NULL DEFAULT 'horizontal';
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS v_seconds INT NOT NULL DEFAULT 170;
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS v_preset TEXT NOT NULL DEFAULT 'news916';
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_v_script TEXT NOT NULL DEFAULT 'FALSE';
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_v_inserts TEXT NOT NULL DEFAULT 'FALSE';
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_v_montage TEXT NOT NULL DEFAULT 'FALSE';
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_v_publish TEXT NOT NULL DEFAULT 'FALSE';
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_v_word_hl TEXT NOT NULL DEFAULT 'TRUE';
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_v_plates TEXT NOT NULL DEFAULT 'TRUE';
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_v_transitions TEXT NOT NULL DEFAULT 'TRUE';
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_v_len_check TEXT NOT NULL DEFAULT 'TRUE';
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_v_face TEXT NOT NULL DEFAULT 'TRUE';
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_v_intro TEXT NOT NULL DEFAULT 'FALSE';
-- 24.12 (задача 83): перепутал папку — запись всё равно попадёт в свой монтаж (сервер монтажа /drive/pair, shorts.push_pair_once)
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_v_route TEXT NOT NULL DEFAULT 'TRUE';
-- пресеты раскладок кадра коротких: JSON с версиями (сохранить — новая версия и действующая; «Вернуть» — старая действующей)
CREATE TABLE IF NOT EXISTS studio_layout_presets (
  workspace_id TEXT NOT NULL DEFAULT 'main', name TEXT NOT NULL, version INT NOT NULL, data JSONB NOT NULL,
  active BOOLEAN NOT NULL DEFAULT FALSE, note TEXT NOT NULL DEFAULT '', created_at TIMESTAMPTZ DEFAULT now(), created_by TEXT,
  PRIMARY KEY (workspace_id, name, version));
CREATE UNIQUE INDEX IF NOT EXISTS studio_layout_presets_one_active ON studio_layout_presets (workspace_id, name) WHERE active;
-- 19.12 (задача 68, шаг 9): fx_v_go — в подписях коротких (Facebook, Telegram) ссылка «полный выпуск» идёт через /go/ Студии,
-- чтобы считать переходы в длинный выпуск. Выключено: адрес Студии в подписи виден зрителю — включать по слову Алекса
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_v_go TEXT NOT NULL DEFAULT 'FALSE';
-- 23.12, задача 76 «Живое видео» (livevideo.py, worker/live.py): после вставок сценария Студия сама ищет видео событий в каналах и ленте,
-- Claude смотрит кадры и берёт 3 самых сильных на выпуск, по 8–15 с, вместо фото. Выключено — вставки как раньше. Включение — по слову Алекса
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_live_video TEXT NOT NULL DEFAULT 'FALSE';
-- 23.12, задача 77 «Медиатека с паспортом» (media.py): паспорт каждого фото вставок и каждого просмотренного ролика — откуда, что видно, кто, где,
-- отпечатки картинки, в каких выпусках стояло (used). key — один вид адреса: t.me/канал/номер у поста, ph:отпечаток у фото. hidden — «не
-- показывать» (рукой из Студии). file — копия фото на сервере монтажа (_library)
CREATE TABLE IF NOT EXISTS studio_media (
  id BIGSERIAL PRIMARY KEY, workspace_id TEXT NOT NULL DEFAULT 'main', kind TEXT NOT NULL, key TEXT NOT NULL, url TEXT NOT NULL DEFAULT '',
  source_name TEXT NOT NULL DEFAULT '', source_rank INT NOT NULL DEFAULT 1, published_at TIMESTAMPTZ, text TEXT NOT NULL DEFAULT '',
  what TEXT NOT NULL DEFAULT '', place TEXT NOT NULL DEFAULT '', people JSONB NOT NULL DEFAULT '[]'::jsonb, graphic BOOLEAN NOT NULL DEFAULT FALSE,
  hidden BOOLEAN NOT NULL DEFAULT FALSE, credit TEXT NOT NULL DEFAULT '', file TEXT NOT NULL DEFAULT '', dur_s REAL, w INT, h INT,
  hash JSONB NOT NULL DEFAULT '[]'::jsonb, used JSONB NOT NULL DEFAULT '[]'::jsonb, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(), UNIQUE (workspace_id, kind, key));
CREATE INDEX IF NOT EXISTS studio_media_time ON studio_media (workspace_id, kind, published_at DESC);
CREATE TABLE IF NOT EXISTS studio_media_thumbs (media_id BIGINT PRIMARY KEY REFERENCES studio_media (id) ON DELETE CASCADE, jpg BYTEA NOT NULL);
-- реестр людей (people.py): имена и должности из сценариев; метка (пропагандист, санкции, розыск МУС) — только с официальной ссылкой или рукой
CREATE TABLE IF NOT EXISTS studio_people (
  id BIGSERIAL PRIMARY KEY, workspace_id TEXT NOT NULL DEFAULT 'main', key TEXT NOT NULL, name TEXT NOT NULL, aliases JSONB NOT NULL DEFAULT '[]'::jsonb,
  role TEXT NOT NULL DEFAULT '', country TEXT NOT NULL DEFAULT '', label TEXT NOT NULL DEFAULT '', label_text TEXT NOT NULL DEFAULT '', label_src TEXT NOT NULL DEFAULT '',
  note TEXT NOT NULL DEFAULT '', locked BOOLEAN NOT NULL DEFAULT FALSE, mentions INT NOT NULL DEFAULT 0, last_ep TEXT NOT NULL DEFAULT '', last_at TIMESTAMPTZ,
  added_by TEXT NOT NULL DEFAULT 'auto', created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now(), UNIQUE (workspace_id, key));
-- fx_media — «Медиатека: паспорта и люди». Выключено — ничего не собирается. Включение — по слову Алекса
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_media TEXT NOT NULL DEFAULT 'FALSE';
-- 23.12 (задача 78) «Новый вид вставок»: окошко ведущего крупнее и со скруглением, скрин статьи не в углу, карточка «кто это». Включение — по слову Алекса
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_ins_look TEXT NOT NULL DEFAULT 'FALSE';
-- 23.12 (задача 78) «Вставки в шортсах»: фото, видео, карты и карточки длинного — в его шортсах 9:16. Включение — по слову Алекса
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_short_inserts TEXT NOT NULL DEFAULT 'FALSE';
-- 23.12 (задача 78) «Субтитры по сценарию»: имена, названия и числа на экране — как в сценарии (worker/subfix.py). Включение — по слову Алекса
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_sub_fix TEXT NOT NULL DEFAULT 'FALSE';
-- 25.12 (задача 85, «да» Алекса): эти три — включены у новостей один раз; выключит человек — сами не вернутся
UPDATE studio_directions SET fx_ins_look = 'TRUE', fx_short_inserts = 'TRUE', fx_sub_fix = 'TRUE', updated_at = now(), updated_by = 'claude'
  WHERE id = 'news' AND NOT EXISTS (SELECT 1 FROM studio_settings WHERE key = 'mig:news_ins_look_2512');
INSERT INTO studio_settings (workspace_id, key, value) VALUES ('main', 'mig:news_ins_look_2512', 'true'::jsonb) ON CONFLICT DO NOTHING;
-- 23.12 (задача 79) «Фабрика вставок в Студии»: файлы вставок делает код Студии (factory.py), а не процесс n8n К4. Включение — по слову Алекса
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_factory_py TEXT NOT NULL DEFAULT 'FALSE';
-- 23.12 (задача 79) «Сценарий пишет Студия»: отбор, статьи и сценарий — код Студии (scriptwork.py) теми же узлами, а не процесс n8n К3. Включение — по слову Алекса
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_script_py TEXT NOT NULL DEFAULT 'FALSE';
-- 25.12 (задача 85) «Без повторов и воды»: К3 — одно событие в одной главе, факт один раз, объём — потолок, а не норма. Включение — по слову Алекса, после Нового года
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_no_repeat TEXT NOT NULL DEFAULT 'FALSE';
-- 25.12 (задача 85) «Открывать событием»: первый сюжет — событие с последствиями, сводка ударов — второй (К3). Выключено: включает Алекс
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_open_event TEXT NOT NULL DEFAULT 'FALSE';
-- 29.12 (задача 100, «да» Алекса: «первая идёт самая сильная новость дня. Согласен»): включено у новостей один раз; выключит человек — само не вернётся
UPDATE studio_directions SET fx_open_event = 'TRUE', updated_at = now(), updated_by = 'claude'
  WHERE id = 'news' AND NOT EXISTS (SELECT 1 FROM studio_settings WHERE key = 'mig:news_open_event_2912');
INSERT INTO studio_settings (workspace_id, key, value) VALUES ('main', 'mig:news_open_event_2912', 'true'::jsonb) ON CONFLICT DO NOTHING;
-- 29.12 (задача 100) «Первая нарезка — главная новость»: из трёх нарезок длинного первая — из первого сюжета, две другие Claude выбирает как раньше (К3).
-- Тест Алекса на 20 выпусков, запись — в журнале экспериментов: включено у новостей один раз
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_short_main TEXT NOT NULL DEFAULT 'FALSE';
UPDATE studio_directions SET fx_short_main = 'TRUE', updated_at = now(), updated_by = 'claude'
  WHERE id = 'news' AND NOT EXISTS (SELECT 1 FROM studio_settings WHERE key = 'mig:news_short_main_2912');
INSERT INTO studio_settings (workspace_id, key, value) VALUES ('main', 'mig:news_short_main_2912', 'true'::jsonb) ON CONFLICT DO NOTHING;
-- 29.12 (задача 100, Алекс 18:30: «люди уходят после 30 секунд… давай сегодня сделаем, чтобы завтрашний выпуск был уже совсем по-новому») — два правила сценария (К3):
-- fx_open_fast «Сразу первая новость»: без перечисления тем в начале, темы — одной фразой после первой новости; fx_title_first «Заголовок — из трёх первых новостей»,
-- третья — про самого зрителя. Включены у новостей один раз; выключит человек — сами не вернутся
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_open_fast TEXT NOT NULL DEFAULT 'FALSE';
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_title_first TEXT NOT NULL DEFAULT 'FALSE';
UPDATE studio_directions SET fx_open_fast = 'TRUE', updated_at = now(), updated_by = 'claude'
  WHERE id = 'news' AND NOT EXISTS (SELECT 1 FROM studio_settings WHERE key = 'mig:news_open_fast_2912');
INSERT INTO studio_settings (workspace_id, key, value) VALUES ('main', 'mig:news_open_fast_2912', 'true'::jsonb) ON CONFLICT DO NOTHING;
UPDATE studio_directions SET fx_title_first = 'TRUE', updated_at = now(), updated_by = 'claude'
  WHERE id = 'news' AND NOT EXISTS (SELECT 1 FROM studio_settings WHERE key = 'mig:news_title_first_2912');
INSERT INTO studio_settings (workspace_id, key, value) VALUES ('main', 'mig:news_title_first_2912', 'true'::jsonb) ON CONFLICT DO NOTHING;
-- fx_say_marks «Ударения у трудных имён» (say.py): знак виден только в суфлёре. studio_say — словарь: слово маленькими → оно же со знаком, '' — знак не нужен
CREATE TABLE IF NOT EXISTS studio_say (
  workspace_id TEXT NOT NULL DEFAULT 'main', w TEXT NOT NULL, say TEXT NOT NULL DEFAULT '', by TEXT NOT NULL DEFAULT 'claude',
  at TIMESTAMPTZ NOT NULL DEFAULT now(), PRIMARY KEY (workspace_id, w));
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_say_marks TEXT NOT NULL DEFAULT 'FALSE';
UPDATE studio_directions SET fx_say_marks = 'TRUE', updated_at = now(), updated_by = 'claude'
  WHERE id IN ('news', 'short_day') AND NOT EXISTS (SELECT 1 FROM studio_settings WHERE key = 'mig:say_marks_2912');
INSERT INTO studio_settings (workspace_id, key, value) VALUES ('main', 'mig:say_marks_2912', 'true'::jsonb) ON CONFLICT DO NOTHING;
-- 29.12 (задача 101; Алекс 20:08 по итогу «Большой статистики»: «слова, картинки и звук — давай менять… я говорю да на весь список») — с выпуска 30.12, первого во второй двадцатке:
-- fx_open_ab — начало по образцу А «факт, который не сходится» / Б «вопрос зрителя», по пять выпусков (К3; в суфлёре нет заголовка первой новости); fx_say_round — дробные числа круглыми;
-- fx_ask — вопрос зрителю: последним тезисом и первым комментарием на YouTube (К3, К6); fx_first40 — картинка с первой секунды, без заставки и тишины в начале (К5, сервер монтажа);
-- fx_shorts_out — шортс, открытый на YouTube, сам уходит на Facebook и в Threads (shortsout.py). Включены у новостей один раз; выключит человек — сами не вернутся
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_open_ab TEXT NOT NULL DEFAULT 'FALSE';
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_say_round TEXT NOT NULL DEFAULT 'FALSE';
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_ask TEXT NOT NULL DEFAULT 'FALSE';
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_first40 TEXT NOT NULL DEFAULT 'FALSE';
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_shorts_out TEXT NOT NULL DEFAULT 'FALSE';
UPDATE studio_directions SET fx_open_ab = 'TRUE', fx_say_round = 'TRUE', fx_ask = 'TRUE', fx_first40 = 'TRUE', fx_shorts_out = 'TRUE', updated_at = now(), updated_by = 'claude'
  WHERE id = 'news' AND NOT EXISTS (SELECT 1 FROM studio_settings WHERE key = 'mig:news_second20_2912');
INSERT INTO studio_settings (workspace_id, key, value) VALUES ('main', 'mig:news_second20_2912', 'true'::jsonb) ON CONFLICT DO NOTHING;
-- 01.01 (задачи 99 и 101): «Я не хочу отчёт 3 января, хочу каждый 20-й выпуск» (Алекс 29.12). Отчёт 3-го числа сам не собирается и денег не тратит; двадцатки — «Статистика → 20 выпусков»
UPDATE studio_directions SET fx_auto_report = 'FALSE', updated_at = now(), updated_by = 'claude'
  WHERE id = 'news' AND NOT EXISTS (SELECT 1 FROM studio_settings WHERE key = 'mig:news_report_by20_0101');
INSERT INTO studio_settings (workspace_id, key, value) VALUES ('main', 'mig:news_report_by20_0101', 'true'::jsonb) ON CONFLICT DO NOTHING;
-- 25.12 (задача 85) «Быстрая сборка»: по два куска сразу, звук рядом с картинкой, проверки рядом с шортсами (сервер монтажа, edl.par). Вкл. у всех: ролик тот же
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_render_par TEXT NOT NULL DEFAULT 'TRUE';
-- 27.12 (задача 91) «Перелёт»: планета вместо «Радара» — в начале выпуска и между темами (сервер монтажа, worker/hop.py). «Да» Алекса 27.12 — на длинные
-- и короткие: включено один раз; выключит человек — само не вернётся
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_hop TEXT NOT NULL DEFAULT 'FALSE';
UPDATE studio_directions SET fx_hop = 'TRUE', updated_at = now(), updated_by = 'claude'
  WHERE id IN ('news', 'short_day') AND NOT EXISTS (SELECT 1 FROM studio_settings WHERE key = 'mig:hop_2712');
INSERT INTO studio_settings (workspace_id, key, value) VALUES ('main', 'mig:hop_2712', 'true'::jsonb) ON CONFLICT DO NOTHING;
-- 25.12 (задача 86) «Пропустил сюжет — без его вставок»: непрочитанный сюжет — без вставок, заставки и шортса, номера сюжетов подряд. Включение — по слову Алекса
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_skip_story TEXT NOT NULL DEFAULT 'FALSE';
-- эта ветка (vykladka-2612, задача 86) включает её у новостей один раз — вливать в main только после «да» Алекса; выключит человек — сама не вернётся
UPDATE studio_directions SET fx_skip_story = 'TRUE', updated_at = now(), updated_by = 'claude'
  WHERE id = 'news' AND NOT EXISTS (SELECT 1 FROM studio_settings WHERE key = 'mig:news_skip_story_2612');
INSERT INTO studio_settings (workspace_id, key, value) VALUES ('main', 'mig:news_skip_story_2612', 'true'::jsonb) ON CONFLICT DO NOTHING;
-- 27.12 (задача 92) «Умный звук»: под словами ведущего звук переходов и вставок тише голоса, в паузе — громче (сервер монтажа, worker/mix.py).
-- Просьба Алекса 27.12: включено один раз у длинных и коротких новостей; выключит человек — само не вернётся
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_smart_sound TEXT NOT NULL DEFAULT 'FALSE';
UPDATE studio_directions SET fx_smart_sound = 'TRUE', updated_at = now(), updated_by = 'claude'
  WHERE id IN ('news', 'short_day') AND NOT EXISTS (SELECT 1 FROM studio_settings WHERE key = 'mig:smart_sound_2712');
INSERT INTO studio_settings (workspace_id, key, value) VALUES ('main', 'mig:smart_sound_2712', 'true'::jsonb) ON CONFLICT DO NOTHING;
-- 27.12 (задача 92) «Сцены по словам» (короткие): карта, цифра и цитата — живой сценой, её моменты на словах ведущего (сервер монтажа, worker/sceny.py).
-- Выключено: включает Алекс, когда посмотрит пример
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_scenes TEXT NOT NULL DEFAULT 'FALSE';
-- 28.12 (задача 94) «Режиссёр сцен» (scenedir.py): после сценария Студия сама предлагает и ставит живые сцены — хроника, схема, сравнение, опрос, точки на карте
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_scene_dir TEXT NOT NULL DEFAULT 'FALSE';
-- 02.01 (задача 102) «Автоматизация»: ролики с телефона — своя папка, монтаж с двух телефонов, темы и сценарии (studio/app/avto.py, worker/avto/). Включено один раз
-- у «Автоматизации и уроков»; «Опубликовать везде» там теперь правда везде и для всех: до 02.01 все площадки у направления стояли выключенными, а YouTube — закрытым
ALTER TABLE studio_directions ADD COLUMN IF NOT EXISTS fx_avto TEXT NOT NULL DEFAULT 'FALSE';
UPDATE studio_directions SET fx_avto = 'TRUE', fx_comments = 'TRUE', publish_youtube = 'TRUE', publish_facebook = 'TRUE', publish_threads = 'TRUE', publish_instagram = 'TRUE',
    publish_telegram = 'TRUE', youtube_privacy = 'public', updated_at = now(), updated_by = 'claude'
  WHERE id = 'avtomatizaciya-i-uroki' AND NOT EXISTS (SELECT 1 FROM studio_settings WHERE key = 'mig:avto_0201');
INSERT INTO studio_settings (workspace_id, key, value) VALUES ('main', 'mig:avto_0201', 'true'::jsonb) ON CONFLICT DO NOTHING;
-- направление «Короткие новости — главное за день» создаёт Студия при старте один раз (shorts.ensure, отметка mig:short_day_1812):
-- не здесь, чтобы восстановление копии на новом сервере не встречало «лишнюю» строку
"""


def init() -> None:
    """Подключение: строка STUDIO_DB_DSN или стандартные переменные PGHOST, PGUSER, PGPASSWORD, PGDATABASE."""
    global pool
    if not config.DB_DSN and not os.environ.get('PGHOST'):
        raise RuntimeError('Нет STUDIO_DB_DSN или PGHOST — Студия не знает, где база')
    pool = ConnectionPool(config.DB_DSN, min_size=1, max_size=12, kwargs={'row_factory': dict_row, 'autocommit': True}, open=True)
    with pool.connection() as c:
        c.execute(MIGRATIONS)
    log.info('база готова')


def close() -> None:
    if pool:
        pool.close()


def q(sql: str, params=None) -> list:
    with pool.connection() as c:
        cur = c.execute(sql, params)
        return cur.fetchall() if cur.description else []


def q1(sql: str, params=None):
    rows = q(sql, params)
    return rows[0] if rows else None


def x(sql: str, params=None) -> int:
    with pool.connection() as c:
        return c.execute(sql, params).rowcount


def table_exists(name: str) -> bool:
    r = q1('SELECT to_regclass(%s) IS NOT NULL AS ok', (name,))
    return bool(r and r['ok'])


def get_setting(key: str, default=None, ws: str = config.WORKSPACE):
    r = q1('SELECT value FROM studio_settings WHERE workspace_id = %s AND key = %s', (ws, key))
    return default if r is None or r['value'] is None else r['value']


def set_setting(key: str, value, ws: str = config.WORKSPACE) -> None:
    x('INSERT INTO studio_settings (workspace_id, key, value, updated_at) VALUES (%s, %s, %s, now()) '
      'ON CONFLICT (workspace_id, key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()', (ws, key, Jsonb(value)))


def audit(actor: str, action: str, detail: dict | None = None, ws: str = config.WORKSPACE) -> None:
    try:
        x('INSERT INTO studio_audit (workspace_id, actor, action, detail) VALUES (%s, %s, %s, %s)', (ws, actor, action, Jsonb(detail or {})))
    except Exception as e:  # аудит не должен ронять действие
        log.warning('audit: %s', e)


def notify(text: str, kind: str = 'info', ws: str = config.WORKSPACE) -> None:
    """Сообщение владельцу в Telegram: кладём в очередь, n8n отправляет раз в минуту."""
    x('INSERT INTO studio_outbox (workspace_id, chat_id, text, kind) VALUES (%s, %s, %s, %s)', (ws, config.OWNER_CHAT_ID or None, text, kind))
