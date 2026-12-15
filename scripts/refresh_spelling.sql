-- Refresh vocabulary statistics only. The tweets table is read-only here.
\set ON_ERROR_STOP on
\timing on
BEGIN;
CREATE TEMP TABLE counts AS
SELECT word, ndoc FROM ts_stat($$SELECT to_tsvector('simple', text) FROM public.tweets$$)
WHERE word ~ '^[[:alpha:]]{3,48}$' AND ndoc >= 2;
CREATE UNIQUE INDEX ON counts(word);
ANALYZE counts;
DO $$
BEGIN
 IF NOT EXISTS (SELECT FROM counts) THEN RAISE EXCEPTION 'Empty word statistics'; END IF;
END $$;
SET LOCAL lock_timeout='10s';
ALTER TABLE public.words ADD COLUMN IF NOT EXISTS ndoc integer NOT NULL DEFAULT 1;
COMMIT;
-- The existing website stays usable while frequency values are written.
INSERT INTO public.words(word, ndoc)
SELECT word, ndoc FROM counts ORDER BY word
ON CONFLICT (word) DO UPDATE SET ndoc=excluded.ndoc
WHERE words.ndoc IS DISTINCT FROM excluded.ndoc;
ANALYZE public.words;
SELECT word, ndoc FROM public.words WHERE word IN
('baseball','basebal','baseballl','basketball','basketballl','coronavirus','coronavirsu','football','footbalzz')
ORDER BY word;
