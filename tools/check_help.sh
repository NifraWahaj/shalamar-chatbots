#!/usr/bin/env bash
# Help kept in step with the staff pages: fails when a change to a staff page, a chatbot's staff
# pages or the permissions touches no Help file, unless a commit in the range says, on a line of
# its own, "Help: unchanged" (the change does not alter what staff do).
#
#     tools/check_help.sh origin/integration...HEAD
set -euo pipefail
range="${1:?a commit range, such as origin/integration...HEAD}"

pages=() help=()
while IFS= read -r f; do
  case "$f" in
    *.test.ts | *.test.tsx | frontend/src/test/*) ;;
    frontend/src/features/help/* | frontend/src/bots/*/help.ts | help-videos/* | docs/user-manual.md) help+=("$f") ;;
    frontend/src/features/* | frontend/src/bots/* | frontend/src/components/layout/links.ts | src/shalamar/permissions.py) pages+=("$f") ;;
  esac
done < <(git diff --no-renames --name-only "$range")

if ((${#pages[@]} == 0)); then
  echo "No staff page changed."
elif ((${#help[@]} > 0)); then
  echo "Staff pages changed, and so did Help: ${help[*]}"
elif git log --format=%B "${range/.../..}" | grep -qx 'Help: unchanged'; then
  echo "Staff pages changed; a commit says Help is unchanged."
else
  echo "These staff pages changed, but Help did not:"
  printf '  %s\n' "${pages[@]}"
  echo "Update the lessons in frontend/src/features/help/content.ts or frontend/src/bots/<programme>/help.ts,"
  echo "and record again any video in help-videos/ that shows these pages. If what staff do is unchanged,"
  echo "add the line \"Help: unchanged\" to a commit message."
  exit 1
fi
