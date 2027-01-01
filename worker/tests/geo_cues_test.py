"""Мелочи, найденные репетицией 30.12: место на карте ищется по названию (раньше падало до сети), строка субтитров не висит, пока слов нет.
Запуск: python3 worker/tests/geo_cues_test.py"""
import io
import json
import os
import sys
import tempfile
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
os.environ.setdefault('MEDIA_DIR', tempfile.mkdtemp(prefix='geoc_'))
os.environ.setdefault('STATE_DIR', tempfile.mkdtemp(prefix='geoc_s_'))
import app  # noqa: E402

fails = 0


def check(cond, msg, extra=''):
    global fails
    print(('ОК  ' if cond else 'ОШИБКА ') + msg + (('  ' + str(extra)) if extra != '' else ''))
    fails += 0 if cond else 1


# ---------- место по названию ----------
asked, was = [], urllib.request.urlopen


def fake(req, timeout=0):
    asked.append(req.full_url)
    if 'q=Nowhere' in req.full_url:
        return io.BytesIO(b'[]')
    if 'Ivanovka' in req.full_url:
        return io.BytesIO(json.dumps([{'lat': '47.1', 'lon': '33.2', 'name': 'Ivanovka', 'importance': 0.27, 'address': {'country_code': 'ua'}}]).encode())
    if 'East' in req.full_url:
        return io.BytesIO(json.dumps([{'lat': '48.5', 'lon': '35.0', 'name': 'улица Восточный фронт', 'importance': 0.05, 'category': 'highway', 'address': {'country_code': 'ua'}}]).encode())
    return io.BytesIO(json.dumps([{'lat': '49.99', 'lon': '36.23', 'name': 'Kharkiv', 'importance': 0.73, 'namedetails': {'name:ru': 'Харьков'}, 'address': {'country': 'Украина', 'country_code': 'ua'}, 'addresstype': 'city'}]).encode())


urllib.request.urlopen = fake
g = app.geocode('Kharkiv')
check(g == {'lat': 49.99, 'lon': 36.23, 'name': 'Харьков', 'country': 'Украина', 'cc': 'UA', 'type': 'city'} and len(asked) == 1 and 'q=Kharkiv' in asked[0], 'место нашлось: запрос дошёл до карты', g)
app.geocode('Kharkiv')
check(len(asked) == 1 and app.geocode('Nowhere') is None and app.geocode('') is None, 'второй раз не спрашиваем; не нашлось — карточка, как раньше')
check(app.geocode('Ivanovka') is None and (app.geocode('Ivanovka, Херсонская область') or {}).get('lat') == 47.1, 'маленькое место без области — карточка: названий таких много; с областью — карта')
check(app.geocode('East front, Украина') is None, 'нашлась улица с таким названием, а не место — карточка')
sc = {'inserts': [{'kind': 'map', 'place': 'Kharkiv'}, {'kind': 'map', 'place': 'Киев', 'lat': 50.4, 'lon': 30.5}, {'kind': 'number', 'number': '5'}]}
app.geo_fill(sc)
check(sc['inserts'][0].get('lat') == 49.99 and sc['inserts'][1]['lat'] == 50.4 and 'lat' not in sc['inserts'][2], 'карте сценария без координат — координаты, остальные не тронуты')
urllib.request.urlopen = was

# ---------- строка субтитров ----------
W = [[69000, 69300, 'прямо'], [69350, 69700, 'говорят:'], [74000, 74200, 'В'], [74250, 74600, 'Кривом'], [74650, 75000, 'Роге']]
cues = app.wide_cues(W)
check([[w[2] for w in c] for c in cues] == [['прямо', 'говорят:'], ['В', 'Кривом', 'Роге']], 'слова ушли в сцену с цитатой — строка заканчивается, а не висит до следующего слова', cues)
check(len(app.wide_cues([[0, 400, 'раз'], [1500, 1900, 'два'], [2900, 3300, 'три']])) == 1, 'обычная пауза строку не рвёт')
print('ИТОГ:', 'всё прошло' if not fails else 'ошибок %d' % fails)
sys.exit(1 if fails else 0)
