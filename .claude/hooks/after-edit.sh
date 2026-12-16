#!/usr/bin/env bash
# PostToolUse: fast checks on the file Claude just changed. Exit 2 feeds the errors back to Claude.
set -uo pipefail
cd "$CLAUDE_PROJECT_DIR"
file=$(python3 -c 'import json,sys; print(json.load(sys.stdin).get("tool_input",{}).get("file_path",""))')
rel=${file#"$CLAUDE_PROJECT_DIR"/}
out=""
case "$rel" in
  backend/*.py)
    f=${rel#backend/}
    out=$(cd backend && uv run -q ruff format "$f" 2>&1 >/dev/null; uv run -q ruff check "$f" 2>&1 && uv run -q mypy . 2>&1) || {
      echo "Backend checks failed after editing $rel:" >&2; echo "$out" >&2; exit 2; }
    ;;
  frontend/src/*.ts|frontend/src/*.tsx)
    f=${rel#frontend/}
    out=$(cd frontend && pnpm -s exec oxlint "$f" 2>&1 && pnpm -s exec tsc -b 2>&1) || {
      echo "Frontend checks failed after editing $rel:" >&2; echo "$out" >&2; exit 2; }
    ;;
esac
exit 0
