#!/usr/bin/env bash
# Gmail 다이제스트 1회 실행. cron에서 호출용.
#
# 사용 예:
#   0 9 * * * /path/to/gmail-daily-digest/scripts/cron_gmail_digest.sh >>/tmp/gmail-digest.log 2>&1
#
# 환경 변수:
#   CRON_EXTRA_PATH — PATH 앞머리에 추가 (예: Cursor agent)
#   CRON_PARALLEL_ACCOUNTS — --parallel-accounts N (계정별 수집 동시 실행)

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT}"

if [[ -z "${HOME:-}" ]]; then
  HOME="$(eval echo "~$(id -un 2>/dev/null || echo root)")" || HOME="/root"
fi

export PATH="${HOME}/.local/bin:/usr/local/bin:/usr/bin:/bin${PATH:+:${PATH}}"
if [[ -d /home/kangdongh/.local/bin ]]; then
  export PATH="/home/kangdongh/.local/bin:${PATH}"
fi
if [[ -n "${CRON_EXTRA_PATH:-}" ]]; then
  export PATH="${CRON_EXTRA_PATH}:${PATH}"
fi

resolve_python() {
  local c
  for c in \
    "${ROOT}/.venv/bin/python" \
    "${ROOT}/venv/bin/python" \
    "${HOME}/venv/bin/python" \
    "/home/kangdongh/venv/bin/python"; do
    if [[ -x "$c" ]]; then
      printf '%s\n' "$c"
      return 0
    fi
  done
  if command -v python3 &>/dev/null; then
    command -v python3
    return 0
  fi
  printf '%s\n' python
}
PYTHON="$(resolve_python)"
export PYTHONPATH="${ROOT}/src${PYTHONPATH:+:${PYTHONPATH}}"

PARALLEL_ARGS=()
if [[ -n "${CRON_PARALLEL_ACCOUNTS:-}" ]]; then
  PARALLEL_ARGS=(--parallel-accounts "${CRON_PARALLEL_ACCOUNTS}")
fi

if [[ -x "${ROOT}/.venv/bin/gmail-digest" ]]; then
  exec "${ROOT}/.venv/bin/gmail-digest" "${PARALLEL_ARGS[@]}"
fi

exec "${PYTHON}" -m gmail_digest.main "${PARALLEL_ARGS[@]}"
