#!/usr/bin/env bash
# Stop: before Claude finishes, run the test suites (with coverage gates) for any app with changes.
# Exit 2 sends failures back so Claude keeps working. On a second consecutive stop it lets go,
# so a failure it cannot fix is reported to the person instead of looping.
set -uo pipefail
cd "$CLAUDE_PROJECT_DIR"
active=$(python3 -c 'import json,sys; print(json.load(sys.stdin).get("stop_hook_active", False))')
changed=$(git status --porcelain -- backend frontend 2>/dev/null; git diff --name-only origin/main...HEAD -- backend frontend 2>/dev/null)
fail=""
if grep -q 'backend/' <<<"$changed"; then
  out=$(cd backend && uv run -q pytest -q 2>&1) || fail+=$'\n[backend tests]\n'"$(tail -n 40 <<<"$out")"
fi
if grep -q 'frontend/' <<<"$changed"; then
  out=$(cd frontend && pnpm -s test:coverage 2>&1) || fail+=$'\n[frontend tests]\n'"$(tail -n 40 <<<"$out")"
fi
if [[ -n "$fail" ]]; then
  echo "Tests or coverage gates failed. Fix them, or explain to the person why they cannot pass:$fail" >&2
  [[ "$active" == "True" ]] && exit 0
  exit 2
fi
exit 0
