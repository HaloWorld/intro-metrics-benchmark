#!/bin/bash
set -eu
cd "$(dirname "$0")/../.."
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="local/reliability-audit-v1/deps:local/history-expand/h5lib:${PYTHONPATH:-}"
py=${STAGE0_PYTHON:-.venv/bin/python}
# The original research environment cached the Arrow wheel separately.
if ! "$py" -c 'import pyarrow.parquet' >/dev/null 2>&1; then
    for record in "${UV_CACHE_DIR:-$HOME/.cache/uv}"/archive-v0/*/pyarrow-26.0.1.dist-info; do
        if [ -d "$record" ] && PYTHONPATH="$PYTHONPATH:${record%/*}" "$py" -c 'import pyarrow.parquet' >/dev/null 2>&1; then
            export PYTHONPATH="$PYTHONPATH:${record%/*}"
            break
        fi
    done
fi
if [ "${1:-}" = test ]; then
    exec "$py" -B -m pytest -q -p no:cacheprovider evaluation/fulltext_ruler/test_stage0.py
fi
exec "$py" -B -m evaluation.fulltext_ruler.run "$@"
