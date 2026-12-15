SELECT 'CREATE ROLE chatter_web LOGIN'
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname='chatter_web') \gexec
ALTER ROLE chatter_web PASSWORD :'web_password';
GRANT USAGE ON SCHEMA public TO chatter_web;
GRANT SELECT, INSERT ON users, credentials, tweets, words TO chatter_web;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO chatter_web;
