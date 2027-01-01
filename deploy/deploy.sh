#!/usr/bin/env bash
# Install a release on this server: the update of docs/installation-guide.md, section 8, in one go.
#
#     deploy/deploy.sh v1.2.0 < (registry token on the first line, then the release's files as a tar)
#
# GitHub runs it after it has built the image of a version tag (.github/workflows/image.yml, job
# "deploy"), through the deploy key, which may run nothing else (section 8, "Automatic updates"). The
# token is GitHub's own for that run: it can read the image and it expires when the run ends.
#
# On a failed step it stops and exits 1. If that happens after `prepare`, new checks stay paused until
# someone fixes the server and runs `docker compose exec web python tools/update.py finish`.
set -euo pipefail

cd "$(dirname "$0")/.."

tag="${1:-${SSH_ORIGINAL_COMMAND:-}}"
tag="${tag##* }" # through the key, the command is "deploy/deploy.sh <tag>": keep the tag
if [[ ! "$tag" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  echo "deploy: not a release tag: '$tag'" >&2
  exit 2
fi

IFS= read -r token
release="$(mktemp -d)"
trap 'rm -rf "$release"; docker logout ghcr.io >/dev/null 2>&1 || true' EXIT
tar -x -C "$release" # the rest of the input
[[ -f "$release/compose.yaml" && -f "$release/deploy/server-check.sh" ]] || {
  echo "deploy: the release's files did not arrive" >&2
  exit 2
}

current="$(sed -n 's/^IMAGE_TAG=//p' .env)"
echo "deploy: $current -> $tag"
if [[ "$current" == "$tag" ]]; then
  echo "deploy: already running $tag"
  exit 0
fi

# Download first: if the image cannot be fetched, nothing has stopped yet.
image="$(sed -n 's/^IMAGE=//p' .env)"
printf '%s\n' "$token" | docker login ghcr.io -u deploy --password-stdin >/dev/null
docker pull "$image:$tag"
docker logout ghcr.io >/dev/null

docker compose exec -T web python tools/update.py prepare
docker compose stop web whatsapp maintenance
docker compose run --rm --no-deps web python tools/maintenance.py --backup
docker compose run --rm --no-deps web sh -c \
  "cp \"\$(ls /data/backups/triage-*.db | sort | tail -1)\" /data/backups/before-update-$tag.db"

cp -R "$release/compose.yaml" "$release/compose.proxy.yaml" "$release/deploy" "$release/.env.example" .
sed -i.bak "s/^IMAGE_TAG=.*/IMAGE_TAG=$tag/" .env && rm -f .env.bak
docker compose up -d --no-build

sleep 20 # the services start and bring the database up to date
deploy/server-check.sh
docker compose exec -T web python tools/update.py finish
echo "deploy: $tag is running"
