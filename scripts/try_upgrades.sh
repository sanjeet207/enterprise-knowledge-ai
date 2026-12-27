#!/usr/bin/env bash
# Try newer FastAPI / Starlette / pypdf / python-multipart in a throwaway environment, run every test there, and print
# the versions that worked. Your real venv and requirements.txt are not touched. If it passes, copy the printed
# lines into requirements.txt.
set -euo pipefail
cd "$(dirname "$0")/.."
TMP=$(mktemp -d)
python3 -m venv "$TMP/venv"
. "$TMP/venv/bin/activate"
pip install -q --upgrade pip
grep -viE '^(fastapi|starlette|pypdf|python-multipart)==' requirements.txt > "$TMP/req.txt"
pip install -q -r "$TMP/req.txt" fastapi starlette pypdf python-multipart pytest httpx
echo "==> versions chosen"
pip freeze | grep -iE '^(fastapi|starlette|pypdf|python-multipart)=='
echo "==> tests"
python -m pytest -q tests > "$TMP/tests.log" 2>&1 || true
tail -3 "$TMP/tests.log"
grep -E "^(FAILED|ERROR)" "$TMP/tests.log" | head -20 || true
echo "==> known vulnerabilities in the full set"
pip install -q pip-audit && pip-audit > "$TMP/audit.log" 2>&1 || true
awk 'NR>2 {print $1, $2, "->", $NF}' "$TMP/audit.log" | sort -u
echo "Temporary environment: $TMP (safe to delete)"
