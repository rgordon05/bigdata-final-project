-- Skip synthetic seeding after a successful real-data import.
SELECT to_regnamespace('before_2021') IS NOT NULL AS real_data \gset
\if :real_data
\echo Keeping the imported 2021 dataset.
\else
\set ON_ERROR_STOP on
\if :{?n}
\else
\set n 1000000
\endif
BEGIN;
SELECT pg_advisory_xact_lock(1134001);
SELECT count(*) < :n AS need_users FROM users \gset
\if :need_users
INSERT INTO users(id_users, username, created_at)
SELECT -i, 'user_' || i, '2020-01-01'::timestamptz
FROM generate_series(1,:n) g(i)
ON CONFLICT DO NOTHING;
\endif
SELECT count(*) < :n AS need_tweets FROM tweets \gset
\if :need_tweets
INSERT INTO tweets(id_tweets, id_users, created_at, text)
SELECT -i, -i, '2024-01-01'::timestamptz + i * interval '1 second',
  (ARRAY['Dodgers win at home', 'Learning SQL with friends',
  'The baseball season starts today', 'Hello world from California',
  'College basketball highlights', 'Python and database design',
  'New music on the radio', 'Sunset at the beach',
  'Testing a search engine', 'Fresh pizza after class',
  'Dodgers baseball in Los Angeles', 'Claremont students study statistics',
  'Morning coffee in the park', 'Playoff tickets sold out',
  'Watching a movie together', 'A long walk downtown'])[1 + i % 16]
  || ' · ' || (ARRAY['Monday','Tuesday','Wednesday','Thursday','Friday',
  'Saturday','Sunday'])[1 + i % 7] || ' · ' || i
FROM generate_series(1,:n) g(i)
ON CONFLICT DO NOTHING;
\endif
-- Preserve original spellings for suggestions. Ignore numbers and very long strings.
INSERT INTO words(word, ndoc)
SELECT word, ndoc FROM ts_stat($$SELECT to_tsvector('simple', text) FROM tweets$$)
WHERE word ~ '^[[:alpha:]]{3,48}$'
ON CONFLICT DO NOTHING;
COMMIT;
ANALYZE users;
ANALYZE credentials;
ANALYZE tweets;
ANALYZE words;
SELECT count(*) AS users FROM users;
SELECT count(*) AS tweets FROM tweets;
SELECT count(*) AS words FROM words;

\endif
