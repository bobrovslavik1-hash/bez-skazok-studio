"""Сборка данных для карты-локатора (05.12): области/штаты и реки/озёра из Natural Earth (public domain).
Запуск: python3 worker/tools/build_geo.py <папка geojson Natural Earth> worker/data
Нужны: ne_10m_admin_1_states_provinces.geojson, ne_10m_rivers_lake_centerlines.geojson, ne_10m_rivers_europe.geojson, ne_10m_lakes.geojson.
Крым и Севастополь — Украина (как countries.json, точка зрения Украины). Упрощение — Дуглас–Пекер ~1–2 км."""
import json, os, sys

SRC, DST = sys.argv[1], sys.argv[2]
TOL_A, TOL_H = 0.012, 0.008


def dp(pts, tol):
    if len(pts) < 3:
        return pts
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        ax, ay = pts[a]
        bx, by = pts[b]
        dx, dy = bx - ax, by - ay
        L = (dx * dx + dy * dy) ** .5
        best, bi = -1.0, -1
        for i in range(a + 1, b):
            px, py = pts[i]
            d = abs(dy * px - dx * py + bx * ay - by * ax) / L if L else ((px - ax) ** 2 + (py - ay) ** 2) ** .5
            if d > best:
                best, bi = d, i
        if best > tol:
            keep[bi] = True
            stack += [(a, bi), (bi, b)]
    return [p for p, k in zip(pts, keep) if k]


def rnd(pts):
    return [[round(x, 3), round(y, 3)] for x, y in pts]


def rings(geom, tol, min_pts=4):
    polys = geom['coordinates'] if geom['type'] == 'MultiPolygon' else [geom['coordinates']]
    out = []
    for poly in polys:
        r = dp(poly[0], tol)   # только внешний контур
        if len(r) >= min_pts:
            out.append(rnd(r))
    return out


def lines(geom, tol):
    ls = geom['coordinates'] if geom['type'] == 'MultiLineString' else [geom['coordinates']]
    return [rnd(dp(l, tol)) for l in ls if len(l) >= 2]


adm = json.load(open(os.path.join(SRC, 'ne_10m_admin_1_states_provinces.geojson'), encoding='utf-8'))
out = []
FIX = {'UA-32': 'Киевская область', 'UA-30': 'Киев', 'UA-43': 'Крым', 'UA-40': 'Севастополь'}
for f in adm['features']:
    p = f['properties']
    iso = p.get('iso_3166_2') or ''
    a2 = 'UA' if iso.startswith('UA-') else (p.get('iso_a2') or '')
    if not f.get('geometry') or a2 in ('', '-1', '-99'):
        continue
    rs = rings(f['geometry'], TOL_A)
    if not rs:
        continue
    out.append({'a2': a2, 'n': FIX.get(iso) or p.get('name_ru') or p.get('name') or '', 'lx': round(p.get('longitude') or 0, 3),
                'ly': round(p.get('latitude') or 0, 3), 'p': rs})
json.dump(out, open(os.path.join(DST, 'admin1.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))

riv = []
for fn in ('ne_10m_rivers_lake_centerlines.geojson', 'ne_10m_rivers_europe.geojson'):
    for f in json.load(open(os.path.join(SRC, fn), encoding='utf-8'))['features']:
        p = f['properties']
        if not f.get('geometry') or (p.get('scalerank') or 99) > 9:
            continue
        riv.append({'s': p.get('scalerank'), 'n': p.get('name_ru') or p.get('name') or '', 'l': lines(f['geometry'], TOL_H)})
lak = []
for f in json.load(open(os.path.join(SRC, 'ne_10m_lakes.geojson'), encoding='utf-8'))['features']:
    p = f['properties']
    if not f.get('geometry') or (p.get('scalerank') or 99) > 9:
        continue
    rs = rings(f['geometry'], TOL_H)
    if rs:
        lak.append({'n': p.get('name_ru') or p.get('name') or '', 'p': rs})
json.dump({'rivers': riv, 'lakes': lak}, open(os.path.join(DST, 'hydro.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
print('admin1', len(out), 'rivers', len(riv), 'lakes', len(lak))

# города (все населённые пункты Natural Earth): [название по-русски, lon, lat, население, 2 — столица страны, 1 — центр области]
pp = json.load(open(os.path.join(SRC, 'ne_10m_populated_places.geojson'), encoding='utf-8'))['features']
towns = []
for f in pp:
    p = f['properties']
    nm = p.get('NAME_RU') or p.get('NAME')
    if not nm:
        continue
    fc = str(p.get('FEATURECLA') or '')
    kind = 2 if fc.startswith('Admin-0 capital') else (1 if fc.startswith('Admin-1 capital') else 0)
    towns.append([nm, round(p['LONGITUDE'], 3), round(p['LATITUDE'], 3), int(p.get('POP_MAX') or 0), kind])
json.dump(towns, open(os.path.join(DST, 'towns.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
# дороги — только крупные (scalerank ≤ 6), Европа, Азия, Африка
roads = []
for f in json.load(open(os.path.join(SRC, 'ne_10m_roads.geojson'), encoding='utf-8'))['features']:
    p = f['properties']
    if not f.get('geometry') or (p.get('scalerank') or 99) > 6 or p.get('continent') not in ('Europe', 'Asia', 'Africa'):
        continue
    roads.append({'s': p.get('scalerank'), 'l': lines(f['geometry'], 0.01)})
# моря — подписи: название по-русски и точка (середина рамки самого большого кольца)
seas = []
for f in json.load(open(os.path.join(SRC, 'ne_10m_geography_marine_polys.geojson'), encoding='utf-8'))['features']:
    p = f['properties']
    if not f.get('geometry') or not p.get('name_ru'):
        continue
    polys = f['geometry']['coordinates'] if f['geometry']['type'] == 'MultiPolygon' else [f['geometry']['coordinates']]
    big = max((pl[0] for pl in polys), key=len)
    xs, ys = [q[0] for q in big], [q[1] for q in big]
    seas.append([p['name_ru'], round((min(xs) + max(xs)) / 2, 2), round((min(ys) + max(ys)) / 2, 2), p.get('scalerank') or 9])
h = json.load(open(os.path.join(DST, 'hydro.json'), encoding='utf-8'))
h['roads'], h['seas'] = roads, seas
json.dump(h, open(os.path.join(DST, 'hydro.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
print('towns', len(towns), 'roads', len(roads), 'seas', len(seas))
