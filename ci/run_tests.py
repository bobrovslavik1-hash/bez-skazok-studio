#!/usr/bin/env python3
"""Все самостоятельные тесты проекта одной командой — так же, как их гоняет GitHub (CI, .github/workflows).

    python3 ci/run_tests.py studio      # Студия: тесты с Postgres и без
    python3 ci/run_tests.py n8n         # код узлов n8n (node)
    python3 ci/run_tests.py worker      # сервер монтажа (ffmpeg, tesseract; cover_templates — Chromium)
    python3 ci/run_tests.py lint        # pyflakes + node --check app.js
    python3 ci/run_tests.py all         # всё подряд
    ... --only monthpack_check,k8r_check   # только эти
    ... --jobs 4                            # сколько тестов сразу (по умолчанию — по числу ядер)
    ... --part 2/8                          # одна доля из восьми — так сервер монтажа проверяют восемь машин GitHub сразу

Postgres: PGHOST / PGPORT / PGUSER (по умолчанию /tmp, 54329, postgres). Каждый тест Студии получает свою
чистую базу ci_<имя> «как на сервере» (worker/schema.sql + миграции Студии) — тесты не мешают друг другу,
рабочую базу не трогают (запускать только на тестовом Postgres!). Итог — таблица; в GitHub — ещё и в сводке
запуска (GITHUB_STEP_SUMMARY). Код выхода 1, если хоть один тест упал.

Не здесь (проверка глазами, нужен браузер и человек): studio/tests/ui_shots.py, prompter_e2e.py, fresh_e2e.py, roam_check.py;
n8n/tests/replay_plan.js — отчёт по записи, а не проверка.
"""
import argparse
import concurrent.futures as cf
import os
import shutil
import subprocess
import sys
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
PG = dict(host=os.environ.get('PGHOST', '/tmp'), port=os.environ.get('PGPORT', '54329'), user=os.environ.get('PGUSER', 'postgres'))
PY = sys.executable
T = 'studio/tests/'
N = 'n8n/tests/'
W = 'worker/tests/'
K5 = 'n8n/К5_Монтажный_план.js'

# (имя, база, [команды]) — база: 'pg' — своя база как на сервере (PGDATABASE), 'wipe' — пустая база
# для тестов, которые сами всё стирают (STUDIO_TEST_DSN), None — без базы.
STUDIO = [
    ('alerts_check', 'pg', [[PY, T + 'alerts_check.py']]),
    ('avto_check', 'pg', [[PY, T + 'avto_check.py']]),   # 02.01.27 задача 102: «Автоматизация» — от файла в папке до публикации, сценарии, база вставок и экранов
    ('backup_check', 'pg', [[PY, T + 'backup_check.py']]),   # сам создаёт bk_src и bk_dst
    ('comments_check', 'pg', [[PY, T + 'comments_check.py']]),
    ('competitors_check', 'pg', [[PY, T + 'competitors_check.py']]),
    ('cover_rotation_check', 'pg', [[PY, T + 'cover_rotation_check.py']]),
    ('shortsout_check', 'pg', [[PY, T + 'shortsout_check.py']]),   # 30.12 задача 101: открытый шортс — ещё на Facebook и в Threads (shortsout.py)
    ('cover_story_check', 'pg', [[PY, T + 'cover_story_check.py']]),   # 29.12 задача 100: фото обложки — из своей новости (coverphoto.py)
    ('funnel_check', 'pg', [[PY, T + 'funnel_check.py']]),
    ('live_check', 'pg', [[PY, T + 'live_check.py']]),
    ('memory_check', 'pg', [[PY, T + 'memory_check.py']]),
    # botstats берёт данные, которые оставил monthpack (MONTHPACK_KEEP=1), — одной цепочкой в одной базе
    ('monthpack_check + botstats_check', 'pg', [['env', 'MONTHPACK_KEEP=1', PY, T + 'monthpack_check.py'], [PY, T + 'botstats_check.py']]),
    ('peers_check', 'pg', [[PY, T + 'peers_check.py']]),
    ('textcheck_check', 'pg', [[PY, T + 'textcheck_check.py']]),   # 25.12 задача 85: повторы и вода в сценарии — числа txt_*
    ('menu_check', 'pg', [[PY, T + 'menu_check.py']]),   # 25.12 задача 85: меню «Длинные / Короткие», два суфлёра в день, счётчики
    ('mainstats_check', 'pg', [[PY, T + 'mainstats_check.py']]),   # 25.12 задача 85: «Главное» — восемь чисел длинных и коротких
    ('twenty_check', 'pg', [[PY, T + 'twenty_check.py']]),   # 29.12 задача 99: «20 выпусков» — двадцатки по порядку выхода, числа и выводы словами
    ('whatworks_check', 'pg', [[PY, T + 'whatworks_check.py']]),   # 29.12 задача 97: «Что заходит» — признаки против результатов, что на экране, когда уходят
    ('costs_check', 'pg', [[PY, T + 'costs_check.py']]),   # 22.12 задача 69: цены Fable и длинных запросов Haiku, запуски КН1 не «пустые»
    ('len_test_check', 'pg', [[PY, T + 'len_test_check.py']]),   # 18.12 задача 66: тест длины — len_next в К3 «Направления», метки эксперимента сами
    ('reportcheck_check', 'pg', [[PY, T + 'reportcheck_check.py']]),
    ('social_deep_check', 'pg', [[PY, T + 'social_deep_check.py']]),
    ('tg_stats_check', 'pg', [[PY, T + 'tg_stats_check.py']]),
    ('tidy_check', 'pg', [[PY, T + 'tidy_check.py']]),
    ('asr_fallback_check', 'pg', [[PY, T + 'asr_fallback_check.py']]),   # 28.12 задача 96: AssemblyAI не ответил — слова распознаёт свой сервер; пределы ожидания в минутах
    ('fresh_check', None, [['node', T + 'fresh_check.js']]),   # 01.01 задача 101: открытая вкладка Студии сама берёт новую версию, не мешая суфлёру и набору текста
    ('prompter_easy_check', None, [['node', T + 'prompter_easy_check.js']]),   # 30.12 задача 101: простой вид суфлёра — предложения, вопросы, чужие слова
    ('say_check', 'pg', [[PY, T + 'say_check.py']]),   # 29.12 задача 100: ударения у трудных имён — только на экране суфлёра
    ('ahead_check', 'pg', [[PY, T + 'ahead_check.py']]),   # 28.12 задача 96: «Перелёт» рисуется заранее, до записи
    ('scenedir_check', 'pg', [[PY, T + 'scenedir_check.py']]),   # 28.12 задача 94: «Режиссёр сцен» — предложения Claude, проверка по тексту, метки, откат
    ('insfix_check', 'pg', [[PY, T + 'insfix_check.py']]),   # 14.12 задача 47: ремонт вставок до записи
    ('livevideo_check', 'pg', [[PY, T + 'livevideo_check.py']]),   # 23.12 задача 76: живое видео по сюжетам — каналы, отбор, замена фото, откат
    ('whois_check', 'pg', [[PY, T + 'whois_check.py']]),   # 23.12 задача 78: карточка «кто это» — место, Викиданные, однофамильцы, фото, повторы
    ('media_check', 'pg', [[PY, T + 'media_check.py']]),   # 23.12 задача 77: паспорта фото, повторы, метки людей
    ('factory_check', 'pg', [[PY, T + 'factory_check.py']]),   # 23.12 задача 79: фабрика вставок в коде = узел n8n К4, повторы, правки К4
    ('scriptwork_check', 'pg', [[PY, T + 'scriptwork_check.py']]),   # 23.12 задача 79: сценарий в коде — каждый узел К3 в движке Студии = Node, запасные ходы, правки К3
    ('quickshort_check', 'pg', [[PY, T + 'quickshort_check.py']]),   # 26.12 задача 89: «news 3» — короткий без длинного: весь путь, КН2 и КН1, списки, бот, кнопка, уборка
    ('outbox_check', 'pg', [[PY, T + 'outbox_check.py']]),   # 26.12 задача 90: в Telegram — только то, где нужен Алекс; причины ложных тревог
    ('hostwatch_check', 'pg', [[PY, T + 'hostwatch_check.py']]),   # 12.12: прогноз диска неделя к неделе, Telegram < 14 дней
    ('video_review_check', 'pg', [[PY, T + 'video_review_check.py']]),
    ('voice_check', 'pg', [[PY, T + 'voice_check.py']]),
    ('words_check', 'pg', [[PY, T + 'words_check.py']]),
    ('ytdeep_check', 'pg', [[PY, T + 'ytdeep_check.py']]),
    ('conns_check', 'wipe', [[PY, T + 'conns_check.py']]),
    ('ig_unified_check', 'wipe', [[PY, T + 'ig_unified_check.py']]),
    ('stats_archive_check', 'wipe', [[PY, T + 'stats_archive_check.py']]),
    ('views_hold_check', 'wipe', [[PY, T + 'views_hold_check.py']]),   # 14.12: 0 просмотров от Meta не затирает число
    ('versions_check', 'wipe', [[PY, T + 'versions_check.py']]),
    ('steps_check', 'pg', [[PY, T + 'steps_check.py']]),   # 22.12 задача 70: сверка планов монтажа, шаги выпуска
    ('flow_check', 'pg', [[PY, T + 'flow_check.py']]),   # 23.12 задача 80: движок процессов вместо n8n — ход, продолжение после сбоя, перевод туда и обратно
    ('logins_move_check', 'pg', [[PY, T + 'logins_move_check.py']]),   # 23.12 задача 80: входы из n8n в Студию — значения не попадают на диск и в журналы
    ('keys_copy_check', 'pg', [[PY, T + 'keys_copy_check.py']]),   # 23.12 задача 80: ключи и входы Студии в копии секретов — старый сервер → копия → новый сервер
    ('b2_check', 'pg', [[PY, T + 'b2_check.py']]),   # 25.12 задача 84: копия под замком в Backblaze B2 — на подставном B2
    ('release_check', 'pg', [[PY, T + 'release_check.py']]),   # 25.12 задача 84: подпись выкладки — Студия, deploy/signed.py и настоящий update.sh
    ('ssh_keys_check', None, [[PY, T + 'ssh_keys_check.py']]),   # 25.12 задача 84: SSH только по ключу, без риска остаться без доступа
    ('loginhealth_check', 'pg', [[PY, T + 'loginhealth_check.py']]),   # 25.12 задача 84: входы Google, Meta, Telegram — когда кончатся
    ('freshness_check', 'pg', [[PY, T + 'freshness_check.py']]),   # 25.12 задача 84: закреплённые версии не устарели незаметно
    ('n8nprune_check', 'pg', [[PY, T + 'n8nprune_check.py']]),   # 25.12 задача 84: пустые запуски n8n удаляются, нужные — нет
    ('stack_check', None, [[PY, T + 'stack_check.py']]),   # 25.12 задача 84: закреплённые версии — по одному, с копией базы n8n и откатом
    ('n8nedit_check', None, [[PY, T + 'n8nedit_check.py']]),
    ('n8nlint_check', None, [[PY, T + 'n8nlint_check.py']]),   # 14.12 задача 47: надёжность процессов n8n
    ('inventory_check', None, [[PY, T + 'inventory_check.py']]),   # 18.12 Главный план 4.1: опись сервера без секретов
    ('error_queue_check', 'pg', [[PY, T + 'error_queue_check.py']]),   # 18.12 Главный план 3: сообщение о сбое без повторов
    ('pulse_check', 'pg', [[PY, T + 'pulse_check.py']]),   # 18.12 Главный план 3: «пульс» выпуска 16:00 / 17:00
    ('hostbackup_check', 'pg', [[PY, T + 'hostbackup_check.py']]),
    ('gdrive_check', 'pg', [[PY, T + 'gdrive_check.py']]),   # 18.12 Главный план 4.2 (Б2): копии на Google Диск, поколения 7/4/6, сверка   # 18.12 Главный план 4.2: ключ копий, копии секретов и процессов n8n
    ('restore_dry_check', None, [[PY, T + 'restore_dry_check.py']]),
    ('loginwatch_check', None, [[PY, T + 'loginwatch_check.py']]),
    ('secret_scan selftest', None, [[PY, 'ci/secret_scan.py', '--selftest']]),   # 18.12 задача 62: сторож входа в Студию, сторож сервера   # 18.12 Главный план 4.3: restore.sh --dry — копия → файлы по местам, новый адрес
    ('threads_cover_check', None, [[PY, T + 'threads_cover_check.py']]),
    ('threads_hook_check', None, [[PY, T + 'threads_hook_check.py']]),   # 18.12 задача 64: Threads — крючок под обложкой, ссылка в последнем
    ('tg_views_check', None, [[PY, T + 'tg_views_check.py']]),
    ('shorts_check', 'pg', [[PY, T + 'shorts_check.py']]),   # 18.12 задача 68: короткие новости, шаг 1 — вертикальное направление, пресеты с версиями, К5 не берёт вертикаль; 19.12 шаг 9 — статистика коротких
]

N8N = [(n, None, [['node', N + n + '.js']]) for n in (
    'error_alert_check', 'k13_check', 'k2_hold_check', 'k2_stats_check', 'k6_open_check', 'k8_check', 'k8_cuts_check', 'k8b_check', 'k8k_check', 'k8r_check',
    'memory_1012_check', 'memory_check', 'qc_parse_check')] + [
    ('opinion_check', None, [['node', N + 'opinion_check.js', K5, N + 'data_2026-12-01.json.gz']]),
    ('retake_check', None, [['node', N + 'retake_check.js', K5, N + 'data_2026-12-10.json.gz']]),
    ('retake_tail_check', None, [['node', N + 'retake_tail_check.js', K5]]),   # 22.12 задача 71: конец прошлой фразы — не дубль («и Залужный. И вот тут…»)
    ('k10_request_check', None, [['node', N + 'k10_request_check.js']]),   # 02.01.27 задача 101: Haiku без размышлений — разметка не остаётся без ответа
    ('preview_check', None, [['node', N + 'preview_check.js']]),   # 22.12 задача 71: строка «👂» в сообщении с превью; без слуха — как раньше
    ('manual_cuts_check', None, [['node', N + 'manual_cuts_check.js', K5, N + 'data_2026-12-10.json.gz']]),   # 14.12: ручные вырезы
    ('hidden_pauses_check', None, [['node', N + 'hidden_pauses_check.js', K5, N + 'data_2026-12-10.json.gz']]),   # 14.12: запинки внутри слова
    ('review_check', None, [['node', N + 'review_check.js', K5, N + 'data_2026-12-10.json.gz']]),   # 14.12 задача 47: места для нарезки, тишина под «Радаром»
    ('chunk_s_check', None, [['node', N + 'chunk_s_check.js', K5, N + 'data_2026-12-10.json.gz']]),   # 15.12 задача 52: куски по 2 минуты (edl.chunk_s)
    ('corner_check', None, [['node', N + 'corner_check.js', K5, N + 'data_2026-12-10.json.gz']]),
    ('script_align_check', None, [['node', N + 'script_align_check.js', K5, N + 'data_2026-11-30.json.gz', N + 'data_2026-12-01.json.gz', N + 'data_2026-12-10.json.gz']]),   # 18.12 Главный план 5: дубли по сценарию, главы по выравниванию   # 18.12 задача 57: вставка в углу (layout 'corner')
    ('plan_py_check', None, [['node', N + 'plan_py_check.js', K5, N + 'data_2026-12-10.json.gz']]),   # 22.12 задача 70: план на Python — сверка и переключатель в узле
    ('topic_start_test', None, [[PY, W + 'topic_start_test.py']]),   # 28.12 задача 96: переход и глава — на заголовке, который ведущий читает вслух
    ('lost_short_test', None, [[PY, W + 'lost_short_test.py']]),   # 02.01.27 задача 101: нарезка о главной новости не пропадает, мнения не сказал — нарезка из фактов, JS = Python
    ('skip_story_test', None, [[PY, W + 'skip_story_test.py']]),   # 25.12 задача 86: пропустил сюжет — без его вставок, номера подряд, JS = Python
    ('plan_parity_test', None, [[PY, W + 'plan_parity_test.py', '--n', '60']]),   # 22.12 задача 70: worker/plan.py = узел «Монтажный план» до миллисекунды
    ('live_video_check', None, [['node', N + 'live_video_check.js']]),   # 23.12 задача 76: процесс «Claude смотрит видео» — потолки и граф
    ('snapshot_check', None, [[PY, N + 'snapshot_check.py']]),   # 22.12 задача 74: снимок процессов без адресов триггеров, сборка с новыми
    ('speech_check', None, [['node', N + 'speech_check.js', 'n8n/К9_Разбор_речи.js', K5, N + 'data_2026-12-01.json.gz']]),
    ('k3_select_retry_check', None, [['node', N + 'k3_select_retry_check.js']]),
    ('k3_no_repeat_check', None, [['node', N + 'no_repeat_check.js']]),   # 25.12 задача 85: «Без повторов и воды» в К3 (выключено — как раньше)
    ('k3_open_ab_check', None, [['node', N + 'open_ab_check.js']]),   # 29.12 задача 101: начало по образцу А / Б, дробные числа, вопрос зрителю (К3)
    ('k3_open_fast_check', None, [['node', N + 'open_fast_check.js']]),   # 29.12 задача 100: сразу первая новость, заголовок — из трёх первых (К3)
    ('k3_short_main_check', None, [['node', N + 'short_main_check.js']]),   # 29.12 задача 100: первая нарезка — главная новость (К3)
    ('k3_len_test_check', None, [['node', N + 'len_test_check.js']]),   # 18.12 задача 66: тест длины и мысль дня в К3 («Конфиг», «Промпт сценария», «Разбор»)   # 18.12 задача 63: отбор вернул 1 сюжет — повтор и «⚠️ МАЛО»
    ('k3_compact_check', None, [['node', N + 'k3_compact_check.js']]),   # 22.12 задача 69: ответ сценария без пустых полей — тот же сценарий после разбора
    ('kn1_check', None, [['node', N + 'kn1_check.js']]),   # 18.12 задача 68: короткие новости, шаг 6 — КН1, сценарий 2:50 из сценария длинных
    ('kn2_check', None, [['node', N + 'kn2_check.js']]),   # 19.12 задача 68: короткие новости, шаг 5 — КН2, вставки 9:16 до записи (граф и код узлов)
    ('kn3_check', None, [['node', N + 'kn3_check.js']]),
    ('kn4_check', None, [['node', N + 'kn4_check.js']]),   # 19.12 задача 68: короткие новости, шаг 8 — КН4, публикация (граф и код узлов)   # 19.12 задача 68: короткие новости, шаг 7 — КН3, монтаж из папки (граф и код узлов)
]

WORKER = [(n, None, [[PY, W + n + '.py']]) for n in (
    'avto_test',   # 02.01.27 задача 102: «Автоматизация» — два телефона, вставки на словах, все сцены и экраны рисуются, настоящая сборка 9:16 и 16:9
    'geo_cues_test',   # 30.12 задача 101: место на карте по названию, строка субтитров не висит
    'first40_test', 'head_level_test',   # 29.12 задача 101: картинка и голос с первой секунды, ровная громкость начала
    'cta_time_test',   # 29.12 задача 100: плашка «подпишись» — на третьей минуте длинного
    'file_check_test', 'keyframes_test', 'voice_test', 'word_zoom_test', 'keyguard_test', 'chunk_cache_test',
    'progress_test', 'chunk_cuts_test', 'cover_templates_test', 'silence_map_test',
    'chunk_jobs_test',   # 25.12 задача 85: два куска сразу, звук и проверки рядом — ролик тот же; запасные ходы
    'daily_1412_test',   # 14.12 задача 47: скрин поста t.me, тишина под «Радаром», расшифровка у прошлого номера, Wikimedia, нарезка
    'local_asr_test', 'local_asr_flow_test',   # 15.12 задача 50: точные слова — сверка AssemblyAI + GigaAM, ход на сервере
    'local_asr_model_test',   # 15.12: настоящая модель GigaAM (Hugging Face) на речи espeak-ng
    'ear_test', 'ear_model_test', 'ear_lab_test', 'plan_ear_test',   # 22.12 задача 71: слух — склейки и оговорки по звуку (без модели, с настоящей GigaAM, весь путь К5 → план)
    'corner_layout_test',   # 18.12 задача 57: «Ведущий крупно, вставка в углу» (layout 'corner')
    'audio_master_test',   # 18.12 задача 65 (Главный план 6.1): звук −14 LUFS, пик ≤ −1 dBTP, видео не пережимается
    'live_video_test', 'ins_look_test', 'short_look_test', 'subfix_test', 'media_photos_test',   # 23.12 задача 76: живое видео — склейки, чёрные кадры, вырезка куска, нарезка репетиции
    'hop_test', 'hop_frames_test', 'mix_test', 'sceny_test', 'scene_times_test', 'spec_test', 'pics_test',   # 27.12 задача 91: «Перелёт» — места сюжетов, настоящая сборка длинного и коротких с ним, запасной «Радар»
    'steps_test',   # 22.12 задача 70: шаги — повтор одного шага, докачка, сервер убит посреди сборки
    'vertical_test',   # 18.12 задача 68: короткие новости 9:16 — правила кадра, субтитры не на лице, эталонный ролик 24 с, кадры шаблонов
    'short_cuts_test',      # 22.12 задача 72 (Л1): короткие — дубли и титры по сценарию, репетиция из длинной записи
    'rehearse_test',        # 22.12 задача 72 (Л1): репетиция коротких на сервере монтажа — план, запись, «файл в папке», скачивание
    'vertical_bleep_test',   # 28.12 задача 95: короткие — писк вместо мата, звёздочки в субтитрах, «только звук»
    'vertical_sound_test',   # 22.12 задача 74: пик звука коротких после AAC не выше −1 dBTP
    'vertical_auto_test',   # 19.12 задача 68, шаг 7: паузы и дубли, вставки из длинных, монтажный план из сценария КН1
    'vertical_tail_test',   # 24.12 задача 82: запись кончилась сразу после последнего слова — монтаж не встаёт
    'vertical_phone_test',   # 24.12 задача 83: файл с телефона — две звуковые дорожки (iPhone 16), порядок дорожек
    'vertical_look_test',   # 24.12 задача 83: заголовок сюжета не ложится на лицо и карточку, длинный — мельче, режется по словам
    'vertical_chat_test',   # 24.12 задача 83: «раз, два, поехали» и «всё, стоп, выключай» в ролик не попадают
    'fast_short_test',      # 28.12 задача 96: короткий быстрее, а ролик кадр в кадр тот же — кадры из копии, 60 к/с, копия во время скачивания, «Перелёт» заранее
    'lips_test',            # 28.12 задача 96: губы и голос готового ролика против записи, субтитры против услышанного (lips.py)
    'final_look_test',      # 28.12 задача 96: то же в настоящей сборке длинного и короткого — запись, где телефон начал картинку на 2 с позже звука
    'vertical_sync_test',   # 24.12 задача 83: картинка не отстаёт от звука, сколько бы планов ни было (границы планов на сетке кадров)
    'vertical_takes_test',  # 24.12 задача 83: прочитал дважды, перечитал кусок в конце — каждая фраза один раз, по порядку (takes.py)
    'folder_pair_test',      # 24.12 задача 83: перепутал папку — запись идёт в свой монтаж (/drive/pair, by_kind)
    'long_cuts_test',        # 24.12 задача 83: длинные — склейки кадр в кадр, смягчение щелчка точно на склейке (sel_expr)
    'long_sync_test',        # 24.12 задача 83: длинные — писк на мате, «Радар» на стыке тем, губы с голосом на 58 склейках (real_time, mute_expr)
    'long_late_sound_test',  # 24.12 задача 83: длинные — звук в файле начинается позже картинки: копия, расшифровка, монтаж; субтитры в настоящем времени
    'vertical_kn2_test',   # 19.12 задача 68, шаг 5: КН2 — вставки 9:16 до записи, карта-локатор сразу 9:16
    'vertical_intro_test',   # 19.12 задача 68: заставка коротких — «плашка дня» поверх крючка и «штамп дня» 0,8 с (fx_v_intro)
    'vertical_tidy_test')] + [   # 19.12 задача 68: уборка записи коротких 4K (ночью и после публикации), «Хранилище»
    # multicam_render берёт заготовки multicam_test из той же папки MC_TMP
    ('multicam_test + multicam_render_test', None, [[PY, W + 'multicam_test.py'], [PY, W + 'multicam_render_test.py']]),
]

LINT = [
    ('pyflakes', None, [[PY, '-m', 'pyflakes', 'studio/app', 'deploy/inventory.py', 'deploy/hostbackup.py', 'deploy/security_watch.py', 'deploy/signed.py', 'deploy/repo_state.py', 'deploy/ssh_keys.py', 'deploy/b2_get.py', 'deploy/stack.py', 'deploy/tests/rehearsal.py', 'deploy/logins_move.py', *sorted('worker/' + f for f in os.listdir(os.path.join(ROOT, 'worker')) if f.endswith('.py'))]]),
    # 18.12: скрипты сервера — синтаксис (сломанный update.sh остановил бы автообновление)
    ('bash -n deploy', None, [['bash', '-n', 'deploy/update.sh'], ['bash', '-n', 'deploy/install.sh'], ['bash', '-n', 'deploy/restore.sh'], ['bash', '-n', 'deploy/verify.sh'], ['bash', '-n', 'ci/mark.sh']]),
    ('node --check app.js', None, [['node', '--check', 'studio/web/app.js']]),
    ('runbook_pdf_check', None, [[PY, 'ci/runbook_pdf_check.py']]),   # 25.12 задача 85: PDF инструкции не старше RUNBOOK.md, команды копируются целиком
]

SETS = {'lint': LINT, 'studio': STUDIO, 'n8n': N8N, 'worker': WORKER}
# сколько секунд идёт тест на GitHub (28.12) — чтобы разложить сервер монтажа по машинам поровну (--part 2/8); новых здесь нет — считаем за 20
LONG = {'avto_test': 500, 'final_look_test': 100, 'fast_short_test': 60, 'lips_test': 65, 'long_sync_test': 545, 'multicam_test + multicam_render_test': 357, 'hop_test': 323, 'chunk_jobs_test': 304, 'scene_times_test': 265,
        'vertical_intro_test': 191, 'chunk_cuts_test': 189, 'progress_test': 185, 'hop_frames_test': 172, 'sceny_test': 142, 'short_look_test': 130,
        'steps_test': 96, 'live_video_test': 95, 'vertical_sync_test': 89, 'vertical_test': 72, 'vertical_tail_test': 65, 'vertical_bleep_test': 61,
        'vertical_phone_test': 56, 'vertical_sound_test': 46, 'cover_templates_test': 46, 'ins_look_test': 40, 'plan_ear_test': 37, 'corner_layout_test': 35,
        'audio_master_test': 27, 'head_level_test': 60, 'first40_test': 40, 'geo_cues_test': 3}


def share(items, k, n):
    """Доля k из n: самые долгие — первыми, каждый — туда, где пока меньше работы. Все доли вместе — все тесты, каждый один раз."""
    bags = [[0, []] for _ in range(n)]
    for it in sorted(items, key=lambda x: (-LONG.get(x[0], 20), x[0])):
        b = min(bags, key=lambda x: x[0])
        b[0] += LONG.get(it[0], 20)
        b[1].append(it)
    return bags[k - 1][1]
TIMEOUT = int(os.environ.get('CI_TEST_TIMEOUT', '900'))


def hooks():
    """22.12 (задача 74): перед каждым push — поиск ключей (ci/hooks/pre-push). Чужую настройку хуков не трогаем."""
    if os.environ.get('CI') or not os.path.isdir(os.path.join(ROOT, '.git')):
        return
    if not subprocess.run(['git', 'config', '--get', 'core.hooksPath'], cwd=ROOT, capture_output=True, text=True).stdout.strip():
        subprocess.run(['git', 'config', 'core.hooksPath', 'ci/hooks'], cwd=ROOT)


def psql(db, *args):
    return subprocess.run(['psql', '-X', '-q', '-h', PG['host'], '-p', PG['port'], '-U', PG['user'], '-d', db, '-v', 'ON_ERROR_STOP=1', *args],
                          capture_output=True, text=True, timeout=120)


def fresh_db(name, server_like):
    r = psql('postgres', '-c', f'DROP DATABASE IF EXISTS {name} WITH (FORCE)', '-c', f'CREATE DATABASE {name}')
    if r.returncode:
        return 'не создать базу: ' + r.stderr.strip()[-400:]
    if not server_like:
        return ''
    r = psql(name, '-f', os.path.join(ROOT, 'worker', 'schema.sql'))
    if r.returncode:
        return 'worker/schema.sql: ' + r.stderr.strip()[-400:]
    code = ("from app import config, db\n"
            f"config.DB_DSN = 'host={PG['host']} port={PG['port']} user={PG['user']} dbname={name}'\n"
            "db.init(); db.close()\n")
    r = subprocess.run([PY, '-c', code], cwd=os.path.join(ROOT, 'studio'), capture_output=True, text=True, timeout=180)
    if r.returncode:
        return 'миграции Студии (db.init): ' + (r.stderr or r.stdout).strip()[-600:]
    return ''


def run_one(item):
    name, dbkind, cmds = item
    t0 = time.time()
    env = dict(os.environ, PYTHONUNBUFFERED='1', PGHOST=PG['host'], PGPORT=PG['port'], PGUSER=PG['user'])
    slug = ''.join(ch if ch.isalnum() else '_' for ch in name.split(' ')[0])
    env['MC_TMP'] = os.environ.get('MC_TMP') or f'/tmp/ci_{slug}'
    if not os.environ.get('MC_TMP'):      # остатки прошлого прогона, который оборвали на середине, — не наши (25.12: progress_test падал из-за готовой копии)
        shutil.rmtree(env['MC_TMP'], ignore_errors=True)
    if any(c[-1].startswith('worker/') or (len(c) > 1 and str(c[1]).startswith('worker/')) for c in cmds):
        # сервер монтажа по умолчанию пишет в /data (как в контейнере) — в CI туда нельзя
        env.setdefault('MEDIA_DIR', f'/tmp/ci_{slug}/media')
        env.setdefault('STATE_DIR', f'/tmp/ci_{slug}/state')
    log = []
    if dbkind == 'pg':
        err = fresh_db('ci_' + slug, True)
        env['PGDATABASE'] = 'ci_' + slug
    elif dbkind == 'wipe':
        dbn = 'test_' + slug   # слово «test» в адресе — защита этих тестов от рабочей базы
        err = fresh_db(dbn, False)
        host = PG['host']
        env['STUDIO_TEST_DSN'] = (f'postgresql://{PG["user"]}@/{dbn}?host={host}&port={PG["port"]}&application_name=test' if host.startswith('/')
                                  else f'postgresql://{PG["user"]}@{host}:{PG["port"]}/{dbn}?application_name=test')
    else:
        err = ''
    if err:
        return name, False, time.time() - t0, err
    ok = True
    for cmd in cmds:
        try:
            r = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True, timeout=TIMEOUT)
            out, rc = (r.stdout or '') + (r.stderr or ''), r.returncode
        except subprocess.TimeoutExpired as e:
            out, rc = ((e.stdout or b'').decode('utf-8', 'replace') if isinstance(e.stdout, bytes) else (e.stdout or '')) + \
                f'\n… не уложился в {TIMEOUT} с', -1
        log.append(f'$ {" ".join(cmd)}\n{out}')
        # «couldn't stop thread … pool» — пул базы закрывается на выходе, это не ошибка
        if rc != 0:
            ok = False
            break
    return name, ok, time.time() - t0, '\n'.join(log)


def main():
    ap = argparse.ArgumentParser(description='Тесты проекта (как в CI)')
    ap.add_argument('sets', nargs='+', choices=[*SETS, 'all'])
    ap.add_argument('--only', default='', help='имена через запятую')
    ap.add_argument('--jobs', type=int, default=0)
    ap.add_argument('--part', default='', help='доля тестов: 2/8 — вторая из восьми')
    a = ap.parse_args()
    hooks()
    names = list(SETS) if 'all' in a.sets else a.sets
    items = [it for s in names for it in SETS[s]]
    if a.only:
        want = {x.strip() for x in a.only.split(',') if x.strip()}
        items = [it for it in items if want & {p.strip() for p in it[0].split('+')}]
    if a.part:
        k, n = (int(x) for x in a.part.split('/'))
        assert sorted(x[0] for i in range(1, n + 1) for x in share(items, i, n)) == sorted(x[0] for x in items), 'доли теряют тесты'
        items = share(items, k, n)
    jobs = a.jobs or max(2, os.cpu_count() or 2)
    print(f'Тестов: {len(items)}, сразу по {jobs}', flush=True)
    results = []
    with cf.ThreadPoolExecutor(jobs) as ex:
        for name, ok, sec, out in ex.map(run_one, items):
            results.append((name, ok, sec, out))
            # 15.12: тест сам пропустил проверку (внешний сбой сети — строка «ПРОПУСК …») — видно ⏭ и причину, а не тихий ✅
            skip = next((ln.strip() for ln in out.splitlines() if ln.startswith('ПРОПУСК')), '') if ok else ''
            print(f'{"⏭" if skip else ("✅" if ok else "❌")} {name}  ({sec:.0f} с){"  — " + skip[:200] if skip else ""}', flush=True)
    bad = [r for r in results if not r[1]]
    for name, _, _, out in bad:
        tail = '\n'.join(out.strip().splitlines()[-60:])
        print(f'\n========== ❌ {name} — конец вывода ==========\n{tail}\n', flush=True)
    summary = os.environ.get('GITHUB_STEP_SUMMARY')
    if summary:
        with open(summary, 'a', encoding='utf-8') as f:
            f.write(f'### {", ".join(names)}: {"✅ всё прошло" if not bad else f"❌ упало {len(bad)} из {len(results)}"}\n\n')
            f.write('| Тест | Итог | Время |\n|---|---|---|\n')
            for name, ok, sec, _ in sorted(results, key=lambda r: (r[1], r[0])):
                f.write(f'| {name} | {"✅" if ok else "❌"} | {sec:.0f} с |\n')
            for name, _, _, out in bad:
                tail = '\n'.join(out.strip().splitlines()[-40:]).replace('```', "'''")
                f.write(f'\n<details><summary>❌ {name}</summary>\n\n```\n{tail}\n```\n</details>\n')
            f.write('\n')
    print(f'\nИТОГ: {"всё прошло" if not bad else "упало " + ", ".join(b[0] for b in bad)} ({len(results) - len(bad)}/{len(results)})')
    if not (os.environ.get('CI') or a.part):      # 02.01.2027: код закрыт, сервер монтажа GitHub сам не проверяет — итог из чата идёт в подпись выкладки
        told = [w for w, need in (('Студия', {'lint', 'studio', 'n8n'}), ('монтаж', {'worker'})) if need <= set(names)]
        if told and not bad:
            n = {w: sum(1 for it in items for k in need if it in SETS[k]) for w, need in (('Студия', ('lint', 'studio', 'n8n')), ('монтаж', ('worker',)))}
            print("для подписи: deploy_tool(action='sign', tests='" + ', '.join(f'{w} {n[w]}/{n[w]}' for w in told) + "')" + ('   — это не весь набор (--only)' if a.only else ''))
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
