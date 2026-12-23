"""Проверка прогноза диска (studio/app/hostwatch.py, 12.12, пункт 4 разбора «Аналитика») на настоящей Postgres.
Записи выпусков живут 7 дней, поэтому рост считаем неделя к неделе: первая неделя (окно заполняется, диск «тает»)
не должна пугать, когда дальше запас стоит. Запаса меньше 14 дней — сообщение в Telegram (один раз за 12 часов).
Запуск: PGHOST=/tmp PGPORT=54329 PGUSER=postgres PGDATABASE=studio python3 studio/tests/hostwatch_check.py"""
import datetime as dt, importlib.util, os

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('live_check', os.path.join(HERE, 'live_check.py'))
lc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lc)   # заглушки пакетов и база через psql — как в live_check
from studio.app import db, hostwatch  # noqa: E402

psql, check = lc.psql, lc.check
_q1 = db.q1


def q1_dt(sql, params=None):   # заглушка базы отдаёт время строкой — настоящий psycopg отдаёт datetime
    r = _q1(sql, params)
    for k in ('a', 'b', 'at', 'since'):
        if r and isinstance(r.get(k), str):
            r[k] = dt.datetime.fromisoformat(r[k])
    return r


db.q1 = q1_dt
SENT, SETTINGS = [], {}
db.notify = lambda text, kind='': SENT.append(text)
db.get_setting = lambda k, d=None, *a: SETTINGS.get(k, d)
db.set_setting = lambda k, v, *a: SETTINGS.__setitem__(k, v)
FREE = {'v': 60.0}
hostwatch.live = lambda: {'disk_free_gb': FREE['v'], 'disk_total_gb': 95.8}


def seed(points):
    """points: [(часов назад, свободно ГБ)] — замер каждые 30 мин вокруг точки (±3 ч)."""
    psql('DELETE FROM studio_metrics')
    rows = []
    for h, v in points:
        for m in range(-180, 181, 30):
            rows.append(f"(now() - interval '{h} hours' + interval '{m} minutes', {v})")
    psql('INSERT INTO studio_metrics (at, disk_free_gb) VALUES ' + ','.join(rows))


def main():
    # 9 дней: первые сутки-двое окно 7 дней заполнялось (75 → 65 ГБ), дальше уборка К7 держит ~64 ГБ
    seed([(9 * 24 - 3, 75.0), (8 * 24, 68.0), (7 * 24 + 3, 64.5), (5 * 24, 64.2), (3 * 24, 64.5), (24, 64.0), (3, 64.0)])
    r = hostwatch._disk_rate(64.0)
    check(r is not None and r < 0.2, 'неделя к неделе: запас почти не меняется, скорость %.2f ГБ/сут (по-старому было бы ~1,3)' % (r or -1))
    FREE['v'] = 64.0
    s = hostwatch.summary()
    check(s.get('disk_days_left') is None or s['disk_days_left'] > 60, 'прогноз не пугает: %s' % s.get('disk_days_left'))
    hostwatch.check_disk_days()
    check(not SENT, 'запаса много — в Telegram ничего')

    # диск реально тает: 64 → 34 ГБ за неделю (≈4,3 ГБ/сут) → запаса ≈ 6 дней
    seed([(7 * 24 + 3, 64.0), (4 * 24, 50.0), (3, 34.0)])
    FREE['v'] = 34.0
    r = hostwatch._disk_rate(34.0)
    check(r is not None and 4.0 < r < 4.6, 'скорость неделя к неделе ≈4,3 ГБ/сут: %.2f' % (r or -1))
    hostwatch.check_disk_days()
    check(len(SENT) == 1 and 'хватит примерно на' in SENT[0], 'запаса < 14 дней — сообщение в Telegram: %s' % SENT[:1])
    hostwatch.check_disk_days()
    check(len(SENT) == 1, 'второй раз за 12 часов не шлём')

    # истории меньше недели — по-старому (от первого замера)
    seed([(3 * 24, 70.0), (3, 67.0)])
    r = hostwatch._disk_rate(67.0)
    check(r is not None and 0.9 < r < 1.2, 'меньше недели истории — от первого замера: %.2f' % (r or -1))
    seed([(30, 70.0)])
    check(hostwatch._disk_rate(70.0) is None, 'меньше 2 суток — прогноза нет')
    psql('DELETE FROM studio_metrics')

    # 23.12 (задача 80): память самой Студии и её обрывы
    import tempfile
    d = tempfile.mkdtemp()
    def cg(anon_mb, top='536870912'):
        open(d + '/memory.stat', 'w').write(f'anon {anon_mb * 1048576}\nfile 900000000\nkernel 10485760\n')
        open(d + '/memory.max', 'w').write(top + '\n')
    hostwatch.CGROUP = d
    cg(200)
    check(hostwatch.own() == {'mb': 210, 'limit_mb': 512}, 'память Студии: файловый кэш не считаем: %s' % hostwatch.own())
    SENT.clear(); SETTINGS.clear()
    hostwatch.came_up()
    hostwatch._own_sample()
    check(SETTINGS['studio:up']['mb'] == 210 and not SETTINGS['studio:up'].get('crashes') and not SENT, 'первый запуск — не обрыв, памяти хватает — молчим')
    cg(450)
    hostwatch._own_sample(); hostwatch._own_sample()
    check(len(SENT) == 1 and '460 из 512' in SENT[0], 'занято больше 85%% — одно сообщение: %s' % SENT)
    hostwatch.came_up()          # не попрощалась
    c = SETTINGS['studio:up']['crashes']
    check(len(c) == 1 and c[0]['mb'] == 460 and c[0]['limit_mb'] == 512, 'Студия оборвалась — видно когда и сколько памяти было: %s' % c)
    hostwatch._own_sample()
    hostwatch.went_down()        # обновление: выключилась сама
    hostwatch.came_up()
    check(len(SETTINGS['studio:up']['crashes']) == 1, 'обычное обновление — не обрыв')
    cg(100, 'max')
    check(hostwatch.own()['limit_mb'] is None, 'потолка нет — не выдумываем')
    hostwatch.CGROUP = '/нет'
    check(hostwatch.own() == {}, 'не контейнер — молчим')
    print('всё в порядке')


if __name__ == '__main__':
    main()
