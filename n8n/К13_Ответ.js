// К13: ответы YouTube одним пакетом для Студии — {results: [{id, status, body}]} в том же порядке, что и запросы.
const reqs = $('Запрос').all();
return [{ json: { results: $input.all().map((it, i) => ({ id: (reqs[i] && reqs[i].json.id) || String(i), status: Number(it.json.statusCode) || 0, body: it.json.body })) } }];
