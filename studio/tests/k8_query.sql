SELECT id AS episode_id, youtube_id, created_at FROM k_episodes WHERE status IN ('published','partial') AND youtube_id IS NOT NULL AND youtube_id <> ''
UNION ALL
SELECT a.episode_id, a.dests->'youtube'->>'id', a.created_at FROM studio_stats_eps a
WHERE a.dests->'youtube'->>'id' IS NOT NULL AND NOT EXISTS (SELECT 1 FROM k_episodes e WHERE e.id = a.episode_id)
ORDER BY created_at DESC NULLS LAST LIMIT 100
