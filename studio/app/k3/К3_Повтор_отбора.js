// 18.12: повтор отбора, когда в первом ответе меньше 5 сюжетов (один раз — «Проверка отбора» пускает повтор только с первой попытки)
const PO = $('Промпт отбора').first().json;
const body = JSON.parse(JSON.stringify(PO.body));
const n = $json._sel_n, want = $json._sel_want || 5;
const add = '\n\nВНИМАНИЕ: в прошлый раз на эти же материалы ты вернул только ' + n + ' сюжет(а). Для ежедневного выпуска это ошибка: в материалах сотни разных событий. '
  + 'Верни от ' + Math.max(8, want) + ' до 15 сюжетов в порядке важности.' + (PO.memory ? ' ПОВТОР без нового не бери, РАЗВИТИЕ и свежие события второго ряда — бери.' : '');
const msg = body.messages[0];
if (typeof msg.content === 'string') msg.content += add;
else if (Array.isArray(msg.content)) msg.content.push({ type: 'text', text: add });
return [{ json: { body } }];
