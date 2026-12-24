#!/usr/bin/env bash
# Is everything on this server well? Prints OK, or each problem on a line of its own (and exits 1).
#
#     deploy/server-check.sh                (by hand, and by cron: docs/installation-guide.md, section 6)
#
# It sees what /health cannot: a chatbot that did not load, a full disk, a late or broken backup, a
# WhatsApp token Meta no longer accepts, a stopped maintenance container, a wrong clock. With
# HEARTBEAT_CHECK_URL in ~/.triage-ops, that address is opened only when all is well, so the
# monitoring service raises the alarm when it stops hearing from this server. No patient data is sent.
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
# shellcheck disable=SC1091
if [ -f "$HOME/.triage-ops" ]; then . "$HOME/.triage-ops"; fi
DISK_LIMIT=80 # per cent used

problems=""
bad() { problems="$problems$*"$'\n'; }

for service in web whatsapp maintenance proxy; do
  id="$(docker compose ps -a -q "$service" 2>/dev/null)"
  state="$([ -n "$id" ] && docker inspect -f '{{.State.Status}}{{if .State.Health}} {{.State.Health.Status}}{{end}}' "$id" 2>/dev/null)"
  case "$state" in
    running | "running healthy") ;;
    *) bad "$service: ${state:-not there}" ;;
  esac
done

used="$(docker compose exec -T web df -P /data </dev/null 2>/dev/null | awk 'NR==2 {sub("%", "", $5); print $5}')"
if [ -z "$used" ]; then
  bad "disk: could not be read"
elif [ "$used" -ge "$DISK_LIMIT" ]; then
  bad "disk: $used% used (limit $DISK_LIMIT%)"
fi

# The app's own checks, and whether every chatbot in CHATBOTS loads on this database.
if ! found="$(docker compose exec -T web python - 2>/dev/null <<'PY'
import logging

from shalamar import health, plug, settings
from shalamar.store import PlatformStore

logging.disable(logging.CRITICAL)
s = settings.get()
for name, check in health.checks():
    if name == "Message delivery":
        continue  # staff are alerted to each one on the staff pages
    state, detail = check()
    if state == "fail":
        print(f"{name}: {detail}")
modules = plug.listed(s.chatbots)
if not modules:
    print("chatbots: none is listed (CHATBOTS in .env is empty)")
with PlatformStore() as store:
    for left in plug.load(modules, s.triage_db.parent, platform=store)[1]:
        print(f"chatbots: {left.module} did not load ({left.problem})")
PY
)"; then
  bad "the app's own checks could not run"
fi
if [ -n "$found" ]; then bad "$found"; fi

if command -v timedatectl >/dev/null && [ "$(timedatectl show -p NTPSynchronized --value)" != yes ]; then
  bad "clock: not synchronised"
fi

if [ -n "$problems" ]; then
  echo "$(date '+%F %T')  PROBLEMS"
  printf '%s' "$problems"
  exit 1
fi
echo "$(date '+%F %T')  OK (disk $used% used)"
if [ -n "${HEARTBEAT_CHECK_URL:-}" ]; then curl -fsS -m 10 -o /dev/null "$HEARTBEAT_CHECK_URL"; fi
