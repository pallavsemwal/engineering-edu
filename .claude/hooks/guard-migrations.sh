#!/usr/bin/env bash
# PreToolUse: block edits to a migration that is already committed.
# Applied migrations must never change; write a new revision instead.
set -euo pipefail
cd "$CLAUDE_PROJECT_DIR"
file=$(python3 -c 'import json,sys; print(json.load(sys.stdin).get("tool_input",{}).get("file_path",""))')
rel=${file#"$CLAUDE_PROJECT_DIR"/}
case "$rel" in
  backend/alembic/versions/*.py)
    if git ls-files --error-unmatch "$rel" >/dev/null 2>&1; then
      echo "Blocked: $rel is a committed migration. Never edit an applied migration; create a new revision with 'uv run alembic revision --autogenerate -m ...' and have a human review it." >&2
      exit 2
    fi
    ;;
esac
exit 0
