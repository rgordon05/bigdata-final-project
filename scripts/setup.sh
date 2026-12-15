#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
python3 - <<'PY'
from pathlib import Path
import secrets
env = Path('.env')
env.touch(mode=0o600)
env.chmod(0o600)
existing = env.read_text().splitlines()
with env.open('a') as f:
    for key in ['POSTGRES_PASSWORD','WEB_PASSWORD','SECRET_KEY']:
        if not any(line.startswith(key+'=') for line in existing):
            f.write('\n'+key+'='+secrets.token_hex(32)+'\n')
PY
# Keep database and web passwords separate. Never echo .env values.
export WEB_PASSWORD="$(sed -n 's/^WEB_PASSWORD=//p' .env | tail -1)"
export WEB_PORT="${WEB_PORT:-$(sed -n 's/^WEB_PORT=//p' .env | tail -1)}"
export WEB_PORT=${WEB_PORT:-1134}
n=${SEED_ROWS:-1000000}
[[ "$n" =~ ^[1-9][0-9]*$ && "$n" -ge 500 ]]
mkdir -p "$HOME/bigdata/final_project_pg"
umask 022
compose=(docker compose -f docker-compose.prod.yml)
"${compose[@]}" config --quiet
docker compose config --quiet
if ! "${compose[@]}" images -q db | grep -q .; then
    "${compose[@]}" build db
fi
"${compose[@]}" up -d --wait db
sql() {
    "${compose[@]}" exec -T db psql -X -v ON_ERROR_STOP=1 -U postgres -d twitter "$@"
}
# Initialization scripts only run automatically on an empty volume.
sql -1 < services/postgres/schema.sql
[[ "$WEB_PASSWORD" =~ ^[a-f0-9]{64}$ ]] || { echo "Check generated WEB_PASSWORD in .env"; exit 1; }
{ printf '\\set web_password %s\n' "$WEB_PASSWORD"; cat scripts/role.sql; } | sql -1
echo "Checking seed data and vocabulary. A new million-row load can take several minutes."
sql -v n="$n" < scripts/load_data.sql
test "$(sql -Atc 'SELECT least((SELECT count(*) FROM users),(SELECT count(*) FROM tweets))')" -ge "$n"
"${compose[@]}" up -d --build --no-deps web nginx
"${compose[@]}" restart nginx
bash test.sh "http://127.0.0.1:$WEB_PORT"
echo "PASS production on port $WEB_PORT with at least $n users and tweets"
