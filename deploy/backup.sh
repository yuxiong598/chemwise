#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
umask 077
backup_dir="deploy/backups/$(date +%Y%m%d-%H%M%S)"
mkdir -p "$backup_dir"
docker compose --env-file deploy/.env exec -T db sh -c 'MYSQL_PWD="$MYSQL_PASSWORD" mysqldump -u"$MYSQL_USER" --single-transaction --no-tablespaces "$MYSQL_DATABASE"' > "$backup_dir/database.sql"
container_id=$(docker compose --env-file deploy/.env ps -q backend)
docker cp "$container_id:/app/uploads" "$backup_dir/uploads"
docker cp "$container_id:/app/data" "$backup_dir/data"
printf '备份已保存到 %s\n' "$backup_dir"
