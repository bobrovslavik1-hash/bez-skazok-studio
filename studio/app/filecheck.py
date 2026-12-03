"""Проверка готового файла до публикации (03.12, переключатель «Проверка файла» = fx_file_check у направления).

Сам замер делает сервер монтажа после сборки (worker/app.py: file_check — ffprobe, чёрный и замёрзший кадр, тишина,
громкость ebur128) и отдаёт его в ответе /render как file_check = {stop: [...], warn: [...], info: {...}}.
К5 кладёт его в k_episodes.meta.file_check и пишет в превью; пересборка с монтажного стола — тоже.
stop — серьёзное: выпуск не уходит по расписанию (schedule.fire_due), в Telegram — причина. Кнопкой
«Опубликовать» можно выпустить и так: решает человек, посмотрев ролик.
"""


def stopped(meta: dict | None) -> list:
    fc = (meta or {}).get('file_check') or {}
    return [str(x) for x in (fc.get('stop') or [])] if isinstance(fc, dict) else []


def summary(fc) -> str:
    """Одна-две строки для Telegram: «⛔ …» — серьёзное, «🔎 Проверь: …», «✅ файл в порядке»."""
    if not isinstance(fc, dict):
        return ''
    if fc.get('error'):
        return '⚠️ Проверка файла не сработала: ' + str(fc['error'])[:150]
    out = []
    if fc.get('stop'):
        out.append('⛔ Файл с ошибкой: ' + '; '.join(map(str, fc['stop'])))
    if fc.get('warn'):
        out.append('🔎 Проверь файл: ' + '; '.join(map(str, fc['warn'])))
    if not out:
        i = fc.get('info') or {}
        out.append('✅ Файл в порядке' + (' (громкость %s LUFS)' % i['lufs'] if i.get('lufs') is not None else ''))
    return '\n'.join(out)
