#!/usr/bin/env bash
# 구독 크롤러 1회 실행 (cron용)
#
# 예: 0 * * * * /path/to/my-own-subscribes/scripts/cron_subscribe.sh >>/tmp/subscribe-tracker.log 2>&1
#
# 환경 변수:
#   CRON_EXTRA_PATH — PATH 앞에 추가 (예: Cursor agent)

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT}"

log() {
  printf '[%s] [subscribe-cron] %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*"
}

if [[ -z "${HOME:-}" ]]; then
  HOME="$(eval echo "~$(id -un 2>/dev/null || echo root)")" || HOME="/root"
fi

export PATH="${HOME}/.local/bin:/usr/local/bin:/usr/bin:/bin${PATH:+:${PATH}}"
if [[ -n "${CRON_EXTRA_PATH:-}" ]]; then
  export PATH="${CRON_EXTRA_PATH}:${PATH}"
  log "CRON_EXTRA_PATH 적용: ${CRON_EXTRA_PATH}"
fi

resolve_python() {
  local c
  for c in \
    "${ROOT}/.venv/bin/python" \
    "${ROOT}/venv/bin/python" \
    "${HOME}/venv/bin/python"; do
    if [[ -x "$c" ]]; then
      printf '%s\n' "$c"
      return 0
    fi
  done
  if command -v python3 &>/dev/null; then
    command -v python3
    return 0
  fi
  printf '%s\n' python3
}

PYTHON="$(resolve_python)"
export PYTHONPATH="${ROOT}/src${PYTHONPATH:+:${PYTHONPATH}}"

log "시작 (cwd=${ROOT})"
log "Python: ${PYTHON}"

if [[ -x "${ROOT}/.venv/bin/subscribe-run" ]]; then
  CMD=("${ROOT}/.venv/bin/subscribe-run")
  log "진입점: .venv/bin/subscribe-run $*"
else
  CMD=("${PYTHON}" -m subscribe_tracker.main)
  log "진입점: ${PYTHON} -m subscribe_tracker.main $*"
fi

set +e
"${CMD[@]}" "$@"
exit_code=$?
set -e

if [[ "${exit_code}" -eq 0 ]]; then
  log "종료: 성공 (exit 0)"
else
  log "종료: 실패 (exit ${exit_code})"
fi

exit "${exit_code}"
