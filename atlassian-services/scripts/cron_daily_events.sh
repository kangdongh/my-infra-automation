#!/usr/bin/env bash
# Jira / Confluence 이벤트를 각각 1회 실행 (--days 기본 1). cron에서 호출용.
#
# 사용 예:
#   0 9 * * * CRON_DAYS=1 /path/to/atlassian-services/scripts/cron_daily_events.sh >>/tmp/atlassian-events.log 2>&1
#
# 환경 변수:
#   CRON_DAYS  — 기본 1 (최근 N일, jira_events / confluence_events 와 동일)
#   CRON_PARALLEL_LLM — 설정 시 --parallel-llm N (프로젝트/스페이스별 요약 동시 실행)
#   CRON_EXTRA_PATH — 콜론 구분 PATH 앞머리에 추가 (예: Cursor agent 설치 경로)
#
# cron은 로그인 셸이 아니므로 PATH가 최소화됨. 아래에서 .local/bin·venv python을 명시적으로 잡음.
# 실행 파일 우선순위: .venv 콘솔 스크립트 → .venv/venv 의 python -m → python3 -m
# (python -m 은 PYTHONPATH=src 로 동작)

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT}"

# HOME 이 비어 있는 cron 환경 대비 (run.sh / 일반 패턴)
if [[ -z "${HOME:-}" ]]; then
  HOME="$(eval echo "~$(id -un 2>/dev/null || echo root)")" || HOME="/root"
fi

# Cursor Agent CLI(agent) 등 사용자 바이너리 + 표준 경로
export PATH="${HOME}/.local/bin:/usr/local/bin:/usr/bin:/bin${PATH:+:${PATH}}"
# 동일 사용자 홈이 고정인 배포용 (my_home_bot/run.sh 와 동일 취지)
if [[ -d /home/kangdongh/.local/bin ]]; then
  export PATH="/home/kangdongh/.local/bin:${PATH}"
fi
if [[ -n "${CRON_EXTRA_PATH:-}" ]]; then
  export PATH="${CRON_EXTRA_PATH}:${PATH}"
fi

# 프로젝트 venv → 홈 venv → 시스템 python3 (run.sh 의 python 선택과 동일 순서)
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

DAYS="${CRON_DAYS:-1}"
export PYTHONPATH="${ROOT}/src${PYTHONPATH:+:${PYTHONPATH}}"

PARALLEL_ARGS=()
if [[ -n "${CRON_PARALLEL_LLM:-}" ]]; then
  PARALLEL_ARGS=(--parallel-llm "${CRON_PARALLEL_LLM}")
fi

log() {
  echo "[$(LC_ALL=C date -u '+%Y-%m-%dT%H:%M:%SZ')] $*"
}

run_jira() {
  if [[ -x "${ROOT}/.venv/bin/atlassian-jira-events" ]]; then
    "${ROOT}/.venv/bin/atlassian-jira-events" --days "${DAYS}" "${PARALLEL_ARGS[@]}"
    return
  fi
  if [[ -x "${ROOT}/.venv/bin/python" ]]; then
    "${ROOT}/.venv/bin/python" -m atlassian_services.jira_events --days "${DAYS}" "${PARALLEL_ARGS[@]}"
    return
  fi
  "${PYTHON}" -m atlassian_services.jira_events --days "${DAYS}" "${PARALLEL_ARGS[@]}"
}

run_confluence() {
  if [[ -x "${ROOT}/.venv/bin/atlassian-confluence-events" ]]; then
    "${ROOT}/.venv/bin/atlassian-confluence-events" --days "${DAYS}" "${PARALLEL_ARGS[@]}"
    return
  fi
  if [[ -x "${ROOT}/.venv/bin/python" ]]; then
    "${ROOT}/.venv/bin/python" -m atlassian_services.confluence_events --days "${DAYS}" "${PARALLEL_ARGS[@]}"
    return
  fi
  "${PYTHON}" -m atlassian_services.confluence_events --days "${DAYS}" "${PARALLEL_ARGS[@]}"
}

ec=0
log "Jira 이벤트 시작 (--days ${DAYS}, python=${PYTHON})"
run_jira || { log "Jira 이벤트 실패 ($?)"; ec=1; }

log "Confluence 이벤트 시작 (--days ${DAYS})"
run_confluence || { log "Confluence 이벤트 실패 ($?)"; ec=1; }

log "전체 완료 (exit ${ec})"
exit "${ec}"
