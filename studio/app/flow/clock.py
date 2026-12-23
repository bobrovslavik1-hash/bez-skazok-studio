"""Расписание процессов: правило узла «Schedule Trigger» → «пора ли в эту минуту» по часам Софии. Раз в минуту — точнее процессам не надо."""
import datetime as dt
import zoneinfo

RU_DAYS = ('Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday')


def crons(node: dict) -> list:
    """Правила узла → строки cron из 5 полей. Незнакомое правило — ошибка сразу, а не «никогда не запустится»."""
    out = []
    for r in ((node.get('parameters') or {}).get('rule') or {}).get('interval') or [{}]:
        f = r.get('field') or 'days'
        minute, hour = int(r.get('triggerAtMinute') or 0), int(r.get('triggerAtHour') or 0)
        if f == 'cronExpression':
            e = str(r.get('expression') or '').split()
            if len(e) == 6:            # с секундами: секунды отбрасываем
                e = e[1:]
            if len(e) != 5:
                raise ValueError(f'расписание «{r.get("expression")}» не разобралось')
            out.append(' '.join(e))
        elif f == 'minutes':
            out.append(f'*/{int(r.get("minutesInterval") or 5)} * * * *')
        elif f == 'hours':
            out.append(f'{minute} */{int(r.get("hoursInterval") or 1)} * * *')
        elif f == 'days' and int(r.get('daysInterval') or 1) == 1:
            out.append(f'{minute} {hour} * * *')
        else:
            raise ValueError(f'расписание «{f}» движок не знает')
    for e in out:
        due(e, dt.datetime(2026, 12, 23, 0, 0))   # проверка записи
    return out


def _field(spec: str, lo: int, hi: int) -> set:
    got = set()
    for part in spec.split(','):
        rng, _, step = part.partition('/')
        s = int(step) if step else 1
        if rng in ('*', '?', ''):
            a, b = lo, hi
        elif '-' in rng:
            a, b = (int(x) for x in rng.split('-'))
        else:
            a = int(rng)
            b = hi if step else a
        if s < 1 or not lo <= a <= hi or not lo <= b <= hi:
            raise ValueError(f'расписание «{spec}» вне границ')
        got |= set(range(a, b + 1, s))
    return got


def due(cron: str, t: dt.datetime) -> bool:
    """Подходит ли минута t (местное время процесса) под cron."""
    m, h, dom, mon, dow = cron.split()
    days = {d % 7 for d in _field(dow, 0, 7)}
    dm, dw = t.day in _field(dom, 1, 31), (t.isoweekday() % 7) in days
    day = (dm or dw) if dom != '*' and dow != '*' else (dm and dw)
    return t.minute in _field(m, 0, 59) and t.hour in _field(h, 0, 23) and t.month in _field(mon, 1, 12) and day


def human(cron: str) -> str:
    """«*/2 * * * *» → «каждые 2 мин», «40 3 * * *» → «в 03:40»."""
    m, h, dom, mon, dow = cron.split()
    if (h, dom, mon, dow) == ('*', '*', '*', '*'):
        if m in ('*', '*/1'):
            return 'каждую минуту'
        if m.startswith('*/'):
            return f'каждые {m[2:]} мин'
        if '/' in m:
            return f'каждые {m.split("/")[1]} мин'
        if ',' in m:
            return f'каждые {60 // len(m.split(","))} мин'
        return f'каждый час в :{int(m):02d}'
    if dow != '*' and dom == '*':
        d = {'0': 'по воскресеньям', '1': 'по понедельникам', '2': 'по вторникам', '3': 'по средам', '4': 'по четвергам', '5': 'по пятницам', '6': 'по субботам', '7': 'по воскресеньям'}.get(dow, 'по дням ' + dow)
        return f'{d} в {int(h):02d}:{int(m):02d}'
    if h.startswith('*/'):
        return f'каждые {h[2:]} ч'
    if ',' in h:
        return f'{len(h.split(","))} раза в сутки'
    return f'в {int(h):02d}:{int(m):02d}' if h.isdigit() and m.isdigit() else m + ' ' + h


def item(now: dt.datetime, tz: str) -> dict:
    """Что отдаёт узел расписания дальше — поля как у n8n."""
    t = now.astimezone(zoneinfo.ZoneInfo(tz))
    off = t.strftime('%z')
    return {'timestamp': t.isoformat(timespec='milliseconds'), 'Readable date': f'{t.strftime("%B")} {t.day}{"th" if 4 <= t.day <= 20 or 24 <= t.day <= 30 else {1: "st", 2: "nd", 3: "rd"}[t.day % 10]} {t.year}, '
            + t.strftime('%I:%M:%S %p').lstrip('0').lower(), 'Readable time': t.strftime('%I:%M:%S %p').lstrip('0').lower(), 'Day of week': RU_DAYS[t.weekday()], 'Year': str(t.year),
            'Month': t.strftime('%B'), 'Day of month': f'{t.day:02d}', 'Hour': f'{t.hour:02d}', 'Minute': f'{t.minute:02d}', 'Second': f'{t.second:02d}', 'Timezone': f'{tz} (UTC{off[:3]}:{off[3:]})'}
