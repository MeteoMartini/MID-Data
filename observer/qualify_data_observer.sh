#!/usr/bin/env bash
# Read-only; no application repository, writes, environment or publication.
set -euo pipefail
case "${1:-}" in
  mid-ruc-availability-observer.yml|mid-ruc-observer-evidence-archive.yml) ;;
  *) exit 1 ;;
esac
test "${GITHUB_REPOSITORY}" = MeteoMartini/MID-Data
test "${GITHUB_REF}" = refs/heads/main
test "${GITHUB_REF_PROTECTED:-}" = true
test "${GITHUB_WORKFLOW_REF:-}" = "MeteoMartini/MID-Data/.github/workflows/$1@refs/heads/main"
test "${GITHUB_EVENT_NAME}" = workflow_dispatch || test "${GITHUB_EVENT_NAME}" = schedule
checked="$(git rev-parse HEAD)"
main="$(gh api repos/MeteoMartini/MID-Data/branches/main --jq 'select(.protected == true and .name == "main") | .commit.sha')"
[[ "$main" =~ ^[0-9a-f]{40}$ && "$checked" =~ ^[0-9a-f]{40}$ ]]
test "$main" != 0000000000000000000000000000000000000000
echo "checkout_sha=$checked" >> "$GITHUB_OUTPUT"
echo "main_sha=$main" >> "$GITHUB_OUTPUT"
echo "workflow_sha=${GITHUB_WORKFLOW_SHA:-}" >> "$GITHUB_OUTPUT"
test "$(git status --porcelain --untracked-files=no)" = ''
test "$checked" = "$main"
test "$checked" = "$GITHUB_SHA"
test "$checked" = "${GITHUB_WORKFLOW_SHA:-}"
test "$(gh api repos/MeteoMartini/MID-Data/branches/main --jq 'select(.protected == true and .name == "main") | .commit.sha')" = "$main"
python3 "$(dirname "$0")/schedule_handoff.py"
echo 'ready=true' >> "$GITHUB_OUTPUT"
