#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
docker compose --env-file deploy/.env --profile tools run --rm certbot renew --webroot -w /var/www/certbot --quiet
docker compose --env-file deploy/.env exec -T web nginx -t
docker compose --env-file deploy/.env exec -T web nginx -s reload
