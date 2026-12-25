#!/bin/zsh
set -eu
cd "${0:A:h}"
umask 077
export PYTHONDONTWRITEBYTECODE=1
work="$PWD/../../work"
if [[ -x "$work/env/bin/python" && -f "$work/local.env" && -x "$work/LibreOffice.app/Contents/MacOS/soffice" ]]; then
  python_bin="$work/env/bin/python"
  if [[ ! -f .env && -z "${WIZARD_ENV:-}" ]]; then
    export WIZARD_ENV="$work/local.env"
    if [[ -f "$work/supabase-live.env" && -z "${WIZARD_DATABASE_ENV:-}" ]]; then
      export WIZARD_DATABASE_ENV="$work/supabase-live.env"
    fi
  fi
  export SOFFICE="$work/LibreOffice.app/Contents/MacOS/soffice"
  export DATA_DIR="$work/resumes"
else
  if [[ ! -x .venv/bin/python ]]; then
    python3.12 -m venv .venv
    .venv/bin/python -m pip install -r requirements.txt
  fi
  python_bin=".venv/bin/python"
fi
if [[ ! -e frontend/out/index.html ]]; then
  (cd frontend && npm ci && npm run build)
fi
echo "Open http://127.0.0.1:8765 in a browser. Press Control-C to stop."
exec "$python_bin" -m uvicorn backend.main:app --host 127.0.0.1 --port 8765
