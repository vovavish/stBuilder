#!/bin/sh
# Dedicated, local, REST-only site. No scheduler or email delivery.
set -eu
umask 077
key() { head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n'; }
if [ ! -e .env ]; then
  printf 'DB_SECRET=%s\nADMIN_SECRET=%s\n' "$(key)" "$(key)" > .env
fi
. ./.env
docker compose up -d --wait db redis
docker compose run --rm -T -e DB_SECRET="$DB_SECRET" -e ADMIN_SECRET="$ADMIN_SECRET" backend bash -ec '
  ls -1 apps > sites/apps.txt
  bench set-config -g db_host db
  bench set-config -gp db_port 3306
  for r in cache queue socketio; do bench set-config -g redis_$r redis://redis:6379; done
  if [ ! -f sites/vkr.local/site_config.json ]; then
    bench new-site --mariadb-user-host-login-scope=% --admin-password="$ADMIN_SECRET" --db-root-username=root --db-root-password="$DB_SECRET" --install-app erpnext --set-default vkr.local
  fi
  bench --site vkr.local list-apps
'
docker compose up -d backend
