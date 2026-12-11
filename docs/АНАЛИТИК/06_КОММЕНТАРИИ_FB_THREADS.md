# Аналитик, шаг 6 — комментарии и их тон, Facebook и Threads подробно

**Статус:** ✅ 11.12 (задача 30). Что сделано и отличия от плана (один переключатель `fx_comments`; тон — Haiku через К10 без Batch; алерт 12 — только запись) — карта, раздел 10я+++++++++++++++++++. Facebook и Threads начнут собираться после переподключения (дело Алекса А5).

## Прочитать
- `studio/app/stats.py`: `_fb_stats`, `_threads_stats`, `collect`, `stats.comments_data` (место под комментарии уже есть).
- `studio/app/meta.py`: `conn`, `_call`, `GRAPH`, `THREADS` — входы Facebook и Threads.
- n8n К8 — YouTube (вход YouTube живёт в n8n).

## Что сделать
1. **Комментарии YouTube:** `commentThreads.list` (1 единица за 100 комментариев) — n8n К8 раз в 6 ч для выпусков моложе 14 дней → `/internal/stats` `kind: comments`.
2. **Комментарии Facebook:** `/{post-id}/comments` (сама Студия).
3. **Ответы Threads:** разрешение `threads_read_replies` (если его нет — Алексу переподключить Threads, раздел «От Алекса»).
4. **Таблица `studio_comments`:** площадка, выпуск, id, текст, автор (без личных данных сверх имени), время, лайки, `tone`, `topic`.
5. **Тон и тема:** Haiku 5.5 пакетно (Batch API), раз в сутки, через n8n «К12 · Тон комментариев». Тон — позитив / нейтрально / негатив / спам; тема — 1–3 слова. ≈ $0,02 за 3000 комментариев.
6. **Алерт 12:** негатив > 30 % при ≥ 20 комментариях → вечерняя сводка.
7. **Facebook `video_insights`:** `/{video-id}/video_insights` — `total_video_avg_time_watched` (мс), `total_video_view_total_time`, `total_video_retention_graph`, `total_video_complete_views`. **Не опираться** на `total_video_impressions` — его убирают с Graph API v26.0.
8. **Threads insights:** `/{media-id}/insights` — views, likes, replies, reposts, quotes, shares (views и shares у Meta «в разработке» — пустые не затирают старые). У аккаунта — clicks и followers_count. Нужно разрешение `threads_manage_insights`.
9. Всё — в `studio_stats.extra` и `studio_stats_daily` (снимки 1/7/30) → в месячный пакет: тон по выпускам, топ тем, время просмотра Facebook, репосты и цитаты Threads.

## Переключатель и откат
- `fx_comments` («Комментарии и тон») — вкл. у новостей и «Автоматизации».
- Facebook и Threads подробно — `fx_social_deep` («Facebook и Threads подробно»).
- Выключено — как сейчас.

## Проверка
- `studio/tests/comments_check.py`: разбор ответов площадок на сохранённых образцах, тон, алерт 12.
- `studio/tests/social_deep_check.py`: FB и Threads insights, пустое не затирает.

## Готово, когда
Комментарии всех трёх площадок с тоном видны у выпуска и в пакете. Facebook — время просмотра и удержание, Threads — ответы, репосты, цитаты. В `00_ПЛАН.md` стоит ✅, в карте — строка.

## От Алекса
Возможно, переподключить Threads в Студии → «Подключения» (новые разрешения). Claude скажет, если ответ площадки «нет разрешения».

## Цена
< $0,1 в месяц (Haiku пакетно).
