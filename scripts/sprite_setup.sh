#!/usr/bin/env bash
# One-time setup for Elf on the Sprite on a Fly.io Sprite (Sprites 2).
# Run the `fly sprites ...` lines from your own machine (flyctl v0.5.34+).
#
#   ./scripts/sprite_setup.sh elf
#
set -euo pipefail

SPRITE="${1:-elf}"
REPO="https://github.com/Hoya1203/elf-on-the-sprite.git"
APP_DIR="/home/sprite/${SPRITE}"

echo "==> 1/5 create Sprite (skipped if it already exists)"
fly sprites create "${SPRITE}" --skip-console --idle-timeout 2m --max-cpus 2 --max-ram-gb 2 \
  --label app:elf || true

echo "==> 2/5 clone the repo onto the Sprite's durable disk"
fly sprites exec -s "${SPRITE}" -- sh -lc \
  "if [ -d ${APP_DIR}/.git ]; then git -C ${APP_DIR} pull --ff-only; else git clone ${REPO} ${APP_DIR}; fi"

echo "==> 3/5 run the web app as the 'http' service (port 8080)"
fly sprites exec -s "${SPRITE}" -- sprite-env services create http \
  --http-port 8080 --restart always -- \
  /usr/bin/python3 "${APP_DIR}/app/server.py"

echo "==> 4/5 schedule the 07:00 KST (22:00 UTC) morning dispatch"
fly sprites exec -s "${SPRITE}" -- sprite-env automation create morning-dispatch \
  --cron '0 22 * * *' --exec -- \
  /usr/bin/python3 "${APP_DIR}/app/dispatch_job.py" || \
  fly sprites exec -s "${SPRITE}" -- sprite-env automation resume morning-dispatch || true

echo "==> 5/5 make the Sprite URL public"
fly sprites config update -s "${SPRITE}" --url-auth public || true

echo
echo "Next: connect GitHub in the Fly.io dashboard → Sprites → Connectors → Add connector → GitHub"
echo "      with name prefix '${SPRITE}', then check:  fly sprites exec -s ${SPRITE} -- sprite-env connectors find github"
