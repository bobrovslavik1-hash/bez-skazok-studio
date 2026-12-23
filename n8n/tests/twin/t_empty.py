"""Делать нечего: каждый процесс, который запускается по часам, — на пустой базе и с пустыми ответами сервисов. Движок обязан остановиться там же, где n8n.
Нашлось 23.12 на репетиции: запрос с «;» в комментарии движок счёл «не SELECT», и КН2 шёл дальше с пустотой."""
from scen import *
from app.flow import engine, plan
FL = {p[:-5]: engine.Flow(graph(p[:-5])) for p in os.listdir(GR) if p.endswith('.json')}
def fam(i, got=None):
    got = got if got is not None else []
    if i in got or i not in FL:
        return got
    got.append(i)
    for n in FL[i].nodes.values():
        if n['type'].endswith('.executeWorkflow'):
            w = n['parameters'].get('workflowId'); fam(str(w.get('value') if isinstance(w, dict) else w), got)
    return fam(str(FL[i].settings.get('errorWorkflow') or ''), got)
F = [i for i in plan.META if FL[i].find('scheduleTrigger') and i != '0aWz0CSfFBY6NWZ7']      # копия базы — с двумя расписаниями, она в t_rest
ORD = []          # n8n включает процесс, только если уже включены те, кого он зовёт
def put(i):
    if i in ORD or i not in FL: return
    for x in fam(i)[1:]:
        if i not in fam(x): put(x)
    ORD.append(i)
for i in F: put(i)
T = Twin(ORD); T.calm = 3
tg = TG()
def rest(r):
    p = r['path']
    if p == '/gtoken': return 200, {'access_token': 'gtoken', 'expires_in': 3599}
    if p == '/worker/drive/list': return 200, {'files': []}
    if p.startswith('/ytr'): return 200, {'jobs': []}
    if p.startswith(('/studio', '/worker', '/google', '/yta')): return 200, {}
T.mock.routes += [tg, rest]
D = [row('studio_directions', **NEWS), row('studio_directions', **AUTO), row('studio_directions', **SHORT)]
TB = ['k_episodes', 'k_inserts', 'k_files', 'studio_outbox']
NORM = [(r'\n?https?://\S+/executions/\d+', ''), (r'\n\S*/#/(runs\?id|logs\?run)=\d+', '')]
for i in F:
    T.case(plan.META[i]['title'] + ': делать нечего', i, [{'timestamp': 'x'}], D, tables=TB, norm=NORM, order=False, skip_nodes=('Ошибка в процессе', 'Монтаж упал'), reset=tg.reset)
print('итог', T.good, T.bad); T.n.stop(); os._exit(0)
