# Chatter • CSCI 143

Flask, Gunicorn, Nginx and PostgreSQL 18. Run from the repository root with Docker Compose v2, Bash, curl and Python 3. No host Python packages are needed.

## First run

Run `bash scripts/setup.sh` to generate secrets, start PostgreSQL, apply the repeatable schema and grants, load synthetic data, build production and run tests. Leave .env private. Keep it for later starts. The example file lists settings, and the setup script generates real values. Use an empty dedicated directory at ~/bigdata/final_project_pg on a new machine. On lambda this is the existing final project database. No database port is published. Never run two stacks pointing at the same data directory simultaneously.

Production publishes Nginx on port 1134. To change it, set WEB_PORT in .env before setup. Verify access from a second device on the course network using http://lambda.compute.cmc.edu:1134/ before the demo. Use throwaway passwords for this HTTP classroom demo.

## Daily commands

- Production start after setup — `docker compose -f docker-compose.prod.yml up -d --build`
- Status — `docker compose -f docker-compose.prod.yml ps`
- Stop — `docker compose -f docker-compose.prod.yml down`
- Development after stopping production — `docker compose up -d --build` on localhost port 8505. Run `docker compose down` before restarting production.
- Full checks — `bash test.sh` or `bash test.sh http://127.0.0.1:8505` for development. Each successful run creates one random disposable account and one visible test message. Post your own message before presenting.
- SQL plans — `docker compose -f docker-compose.prod.yml exec -T web python - < scripts/plans.py`
- Interactive database — `docker compose exec db psql -U postgres -d twitter`

The synthetic fallback seeds negative IDs only if counts are short and no archive has been imported. Positive identity values are reserved for real signups and posts. Generated accounts have no credentials. Register a fresh username, log in, post, search and log out. CI runs both stacks with a reduced dataset. Use `SEED_ROWS=2000 bash scripts/setup.sh` for a quick first test on an empty development machine. Repeat with the default before grading. The installer never commits or pushes changes. Review the staged files and push to run Actions.

## Real 2021 course data

After the initial setup on lambda, run `python3 scripts/switch_2021.py` from the project root.
The importer reads the January 2021 geoTwitter course ZIP files, falling back to the
read-only tweets_jsonb homework database when no ZIP files exist. It stops at one
million distinct eligible authors, retaining their messages encountered up to that point.
This is a sample in input order. It is not a random sample or the complete archive.
The source data stays on lambda. Original tweet and author IDs are negated to keep
positive IDs available for local posts and logins. Repeated handles receive a suffix
when needed. Only manually registered accounts have passwords.
The old tables stay in the restricted before_2021 schema. Rerunning the migration
checks the result without switching twice. The development and production stacks
use the same data directory. CI uses synthetic data on its own machine.
