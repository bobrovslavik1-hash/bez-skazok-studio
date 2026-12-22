"""Шаги выпуска (22.12, Главный план 10.2, задача 70): готовый шаг с тем же входом не делается дважды, сбой повторяет один шаг.

В папке выпуска лежит steps.json — что уже сделано и из чего:
    {'v': 1, 'steps': {'fetch': {'st': 'run' | 'done' | 'err', 'fp': отпечаток входа, 'try': попытка, 'at': начало, 'end': конец,
                                 'err': текст сбоя, 'fails': сколько раз падал, 'reused': сколько раз взят готовым,
                                 'files': {файл: [размер, время]}, 'res': итог шага}}}
Шаги: fetch — запись с Диска и лёгкая копия, audio — звук и карта тишины, asr — слова, plan — план монтажа, render — сборка,
frames — кадры для проверки. Шаг готов, если совпал отпечаток входа и файлы на месте такими же. Состояние живёт рядом с файлами:
убрали папку выпуска — убралось и оно. Студия копирует сводку в базу (k_steps) — для статистики «сколько длится каждый шаг»."""
import copy
import hashlib
import json
import os
import re
import threading
import time

FILE = 'steps.json'
NAMES = {'fetch': 'Скачивание', 'audio': 'Звук', 'asr': 'Расшифровка', 'plan': 'План монтажа', 'render': 'Сборка', 'frames': 'Кадры для проверки'}
# пауза перед повтором шага, с; длина списка — сколько раз повторяем сами, не роняя весь монтаж
PAUSES = {'fetch': (15, 60), 'render': (20,)}
MAX_STARTS = 3   # столько раз один шаг начинается заново после перезапуска сервера (не хватило памяти, обновление), потом — ошибка
# повтор не поможет: дело в самом файле или в доступе к нему
PERMANENT = re.compile(r'нет видео или звука|в подпапке выпуска нет видео|нет исходника raw\.mp4|\b40[134]\b|notfound|not found for url|forbidden|insufficient', re.I)
_LOCK = threading.Lock()


def fp(*parts):
    """Отпечаток входа шага: одинаковый вход — одинаковая строка."""
    return hashlib.sha1(json.dumps(parts, sort_keys=True, ensure_ascii=False, default=str).encode('utf-8', 'replace')).hexdigest()[:20]


def sig(path):
    """Файл → [размер, время изменения]; нет файла — None."""
    try:
        s = os.stat(path)
    except OSError:
        return None
    return [s.st_size, int(s.st_mtime)]


def code_sig(folder):
    """Отпечаток кода сервера: после обновления старая сборка с тем же планом не считается готовой."""
    h = hashlib.sha1()
    for n in sorted(os.listdir(folder)):
        if n.endswith(('.py', '.json')):
            with open(os.path.join(folder, n), 'rb') as f:
                h.update(n.encode() + b'\0' + f.read())
    return h.hexdigest()[:12]


def permanent(err):
    return bool(PERMANENT.search(str(err or '')))


def read(d):
    try:
        with open(os.path.join(d, FILE), encoding='utf-8') as f:
            v = json.load(f)
        return v['steps'] if isinstance(v, dict) and isinstance(v.get('steps'), dict) else {}
    except (OSError, ValueError, KeyError):
        return {}


def _put(d, name, change):
    """Поправить запись шага: прочитать, изменить, записать целиком (замена файла — без полузаписанного)."""
    try:
        with _LOCK:
            s = read(d)
            s[name] = change(dict(s.get(name) or {}))
            p = os.path.join(d, FILE)
            with open(p + '.tmp', 'w', encoding='utf-8') as f:
                json.dump({'v': 1, 'steps': s}, f, ensure_ascii=False)
            os.replace(p + '.tmp', p)
    except Exception as e:  # noqa — отметка о шаге не должна ронять сам шаг
        print('отметка шага %s не записалась: %s' % (name, e), flush=True)


def begin(d, name, print_=None):
    """Шаг начался. Тот же вход, что и в прошлый раз, — следующая попытка; другой — счёт заново."""
    def ch(x):
        again = x.get('fp') == print_ and x.get('st') in ('run', 'err')
        return {'st': 'run', 'fp': print_, 'try': int(x.get('try') or 1) + 1 if again else 1, 'at': round(time.time(), 1),
                'fails': int(x.get('fails') or 0), 'last_err': x.get('err') or x.get('last_err')}
    _put(d, name, ch)


def done(d, name, res=None, files=(), note=''):
    def ch(x):
        x.update(st='done', end=round(time.time(), 1), res=res, note=note, files={os.path.relpath(f, d): sig(f) for f in files if sig(f)})
        x.pop('err', None)
        return x
    _put(d, name, ch)


def fail(d, name, err):
    def ch(x):
        x.update(st='err', end=round(time.time(), 1), err=str(err)[-400:], fails=int(x.get('fails') or 0) + 1)
        return x
    _put(d, name, ch)


def ready(d, name, print_):
    """Итог готового шага (копия) или None: вход тот же, шаг закончен, его файлы на месте и не менялись."""
    x = read(d).get(name) or {}
    if x.get('st') != 'done' or not print_ or x.get('fp') != print_ or not x.get('files'):
        return None
    if any(sig(os.path.join(d, f)) != s for f, s in x['files'].items()):
        return None

    def ch(y):
        y['reused'] = int(y.get('reused') or 0) + 1
        return y
    _put(d, name, ch)
    return copy.deepcopy(x.get('res')) or {}


def brief(d):
    """Сводка шагов без итогов — для «Хода выпуска» и базы Студии."""
    out = {}
    for k, x in read(d).items():
        end, at = x.get('end'), x.get('at')
        out[k] = {'st': x.get('st'), 'try': x.get('try') or 1, 'at': at, 'end': end if x.get('st') != 'run' else None, 'fp': x.get('fp'),
                  'secs': round(end - at, 1) if (end and at and x.get('st') != 'run') else None, 'err': x.get('err') or None,
                  'fails': x.get('fails') or 0, 'last_err': x.get('last_err') or None, 'reused': x.get('reused') or 0, 'note': x.get('note') or '',
                  'files': sorted(x.get('files') or {})}
    return out
