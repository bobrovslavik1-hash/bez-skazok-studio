-- «🚨 Алерт об ошибках» → узел «В очередь Студии (без повторов)». 18.12, Главный план 3 (задача 59).
-- $1 — текст из «Собрать текст»: 1-я строка «🚨 Сбой: процесс · узел», 2-я «Ошибка: …».
-- Не кладём, если за 3 часа уже было сообщение с той же 1-й строкой (тот же процесс и узел)
-- или за 10 минут — с той же 2-й строкой (та же ошибка пришла и от под-процесса, и от того, кто его звал).
-- Ушло в очередь — вернётся id; пропущено как повтор — пусто, и дальше ничего не идёт.
WITH m AS (SELECT $1::text AS t, split_part($1::text, E'\n', 1) AS head, split_part($1::text, E'\n', 2) AS err)
INSERT INTO studio_outbox (text, kind)
SELECT m.t, 'n8n_error' FROM m
WHERE NOT EXISTS (
  SELECT 1 FROM studio_outbox o
  WHERE o.kind = 'n8n_error'
    AND ((o.created_at > now() - interval '3 hours' AND split_part(o.text, E'\n', 1) = m.head)
      OR (o.created_at > now() - interval '10 minutes' AND split_part(o.text, E'\n', 2) = m.err)))
RETURNING id
