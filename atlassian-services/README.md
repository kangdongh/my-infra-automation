# Atlassian 서비스 (Jira / Confluence 24h 이벤트)

실행 시점 기준 **최근 N일**(기본 **1일** = 24시간 구간) 동안의 Jira·Confluence 활동을 수집해 **날짜별 JSON 로그**로 저장하고, **[profile.md](profile.md)** 페르소나에 맞춰 **Ollama(HTTP)** 또는 **Cursor Agent CLI**로 프로젝트/스페이스마다 **단발 요약**한 뒤 **Telegram Bot API**로 전송합니다. 기간은 `--days`로 변경합니다.

**구현:** Python 3.10+, [httpx](https://www.python-httpx.org/). 연결 확인은 `pytest`로 수행합니다.

## 디렉터리

| 경로 | 설명 |
|------|------|
| `config.json` | Atlassian·Telegram·Ollama 설정 (**커밋 금지**, `config.example.json` 복사) |
| `profile.md` | LLM 시스템 프롬프트용 페르소나 |
| `projects.json` | 모니터링할 Jira 프로젝트 목록 |
| `spaces.json` | 모니터링할 Confluence 스페이스 목록 |
| `src/atlassian_services/` | 설정·HTTP·Jira/Confluence 실행 로직 |
| `my-jira-event-service/logs/` | 날짜 폴더 `YYYY-MM-DD/`: `events.json`(크롤), `summary-*.md`, `summaries-index.md`(요약 목록) |
| `my-confluence-event-service/logs/` | 동일 구조(스페이스 키 기준 `summary-*.md`) |
| `tests/` | `pytest` 연결 테스트 |
| `scripts/cron_daily_events.sh` | cron용: Jira·Confluence 각 1회 `--days 1` |

## 1) 설치

```bash
cd /path/to/atlassian-services
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

의존성만 설치(패키지 editable 없이)할 때: `pip install -r requirements.txt` — 테스트는 `pip install pytest` 또는 `pip install -e ".[dev]"` 로 `pytest`를 추가하세요.

## 2) Atlassian API 토큰

1. [Atlassian 계정](https://id.atlassian.com/manage-profile/security/api-tokens)에서 **API 토큰** 생성.
2. `config.json`의 `atlassian.baseUrl`(예: `https://YOUR_DOMAIN.atlassian.net`), `email`, `apiToken` 입력.  
   Jira·Confluence Cloud는 **동일 토큰**으로 Basic 인증합니다.

## 3) Telegram

1. [@BotFather](https://t.me/BotFather)로 봇 생성 → `botToken`을 `config.telegram.botToken`에 입력.
2. 본인 채팅 ID를 `config.telegram.userId`에 입력 (숫자 문자열).
3. (선택) `config.telegram.parseMode`: 기본은 **`HTML`** — 요약의 `##` 제목·`**굵게**`를 텔레그램에서 실제 볼드로 보냅니다. 마크다운 기호를 그대로내려면 **`plain`**.

## 4) 요약 백엔드 (Ollama 또는 Cursor Agent)

- **`config.ollama.backend`**: `ollama`(기본) 또는 **`cursor`** / `cursor_agent` / `cursor-agent`.
  - **`ollama`:** `baseUrl`·`model` 사용 — `POST {baseUrl}/v1/chat/completions`.
  - **`cursor`:** **HTTP URL 없음** (`baseUrl`/`model`은 무시·생략 가능). PATH의 **`agent`** CLI로 단발 요약. `maxUserCharsPerRequest`, `parallelSummaries`, `requestTimeoutSeconds`(Cursor 타임아웃 폴백) 등은 그대로 쓸 수 있음.
- **Cursor Agent:** `config.cursorAgent.workspace`(선택, 기본 저장소 루트), `cursorAgent.agentTimeoutSeconds`(선택, 미설정 시 `ollama.requestTimeoutSeconds` 또는 600초). 서버/cron에서는 `agent` 설치·헤드리스 동작 여부를 확인하세요.

**프롬프트 크기:** Jira는 **프로젝트마다**, Confluence는 **스페이스마다** 별도 호출합니다. 한 블록이 너무 길면 `config.ollama.maxUserCharsPerRequest`로 잘라 냅니다. `brief` 모드(아래)에서는 다이제스트에서 본문·코멘트 등을 더 생략합니다.

**병렬 요약:** `--parallel-llm N`(1~32) 또는 `config.ollama.parallelSummaries`. CLI가 있으면 **설정보다 CLI 우선**. 외부 API/로컬 정책에 따라 429·부하가 날 수 있음.

**Ollama read 타임아웃:** 기본 **600초**. `config.ollama.requestTimeoutSeconds`로 조정(30~7200).

## 5) 대상 프로젝트 / 스페이스 (`brief`)

- **레거시:** 루트가 `[{ "key", "name", "description" }, ...]` 배열이면 그대로 사용 가능. 이때 **항목에 `brief`를 안 쓰면** 다이제스트 기본이 **ON(슬림)** — 설명·코멘트 본문·긴 필드 값 생략.
- **확장 형식:** 루트 `brief`는 **각 entry에 `brief`가 없을 때만** 쓰는 기본값입니다. 특정 프로젝트/스페이스만 풀 다이제스트로 쓰려면 그 항목에만 `"brief": false`를 넣습니다.

```json
{
  "brief": true,
  "entries": [
    { "key": "SHDEV", "name": "...", "description": "..." },
    { "key": "VT", "name": "...", "description": "...", "brief": false }
  ]
}
```

- **루트·항목 공통 `brief` 값:** `true`/`false` 또는 `"on"`/`"off"` 등(`coerce`와 동일). `false`면 해당 프로젝트/스페이스 구간만 풀 다이제스트(본문 스니펫·코멘트 일부 등 유지).
- **Jira:** [projects.json](projects.json) — **Confluence:** [spaces.json](spaces.json).

**후속 아이디어:** `brief`일 때 이슈/페이지를 **한 건씩** 골라 심층 요약하는 2단계는 현재 미구현.

**Cursor 전용 최소 `ollama` 블록 예시** (`baseUrl`/`model` 생략 가능):

```json
"ollama": {
  "backend": "cursor",
  "maxUserCharsPerRequest": 120000,
  "parallelSummaries": 1
}
```

### 날짜 폴더 레이아웃 (크롤 + 요약)

`logs/YYYY-MM-DD/` 아래에 한 번에 모읍니다.

| 파일 | 설명 |
|------|------|
| `events.json` | 해당 실행의 크롤·이벤트 원본(기존 루트의 `YYYY-MM-DD.json` 대체) |
| `summary-{키}.md` | 프로젝트/스페이스별 LLM 요약 |
| `summaries-index.md` | 위 요약 파일들의 목록(링크) + `events.json` 안내 |

예: `my-jira-event-service/logs/2026-03-22/events.json`, `summary-ST.md`, `summaries-index.md`

이벤트가 없어 요약을 건너뛰는 경우에도 `events.json`은 날짜 폴더에 저장됩니다. **예전** `logs/YYYY-MM-DD.json`(파일) 형태는 더 이상 쓰지 않습니다.

Telegram에는 기존처럼 전체 요약을 이어 붙인 메시지를 보냅니다.

## 6) 실행

```bash
cp config.example.json config.json
# config.json, profile.md, projects.json, spaces.json 편집

# 콘솔 스크립트 (pip install -e . 후)
atlassian-jira-events --dry-run
atlassian-confluence-events --dry-run

# 최근 7일 (Jira: `updated >= "yyyy/MM/dd HH:mm"` 하한은 윈도우 시작 UTC와 동일, Confluence: lastModified 윈도우)
atlassian-jira-events --days 7 --dry-run
atlassian-confluence-events --days 7 --dry-run

atlassian-jira-events
atlassian-confluence-events
```

`--days` 기본값은 **1**(일). 허용 범위 1~365.  
`--parallel-llm N`: 프로젝트/스페이스별 요약 동시 실행(1~32, 미지정 시 설정 또는 1).

모듈 직접 실행:

```bash
python -m atlassian_services.jira_events --dry-run
python -m atlassian_services.confluence_events --dry-run
```

## 7) 연결 테스트 (`pytest`)

`config.json`에 **실제 Atlassian 값**이 있으면 Jira/Confluence 검색 1건씩 호출합니다. **`backend`가 `ollama`이고 `baseUrl`이 있으면** HTTP LLM 테스트를 시도합니다. **`backend`가 `cursor`이면** URL이 없으므로 해당 테스트는 **건너뜁니다**. 플레이스홀더만 있으면 Atlassian 테스트는 **건너뜁니다**.  
Ollama에 연결할 수 없거나 응답이 없으면 LLM 테스트는 **skip** 처리되어 `pytest -q`는 통과할 수 있습니다(로컬에서 서버 없을 때).

```bash
pytest -q
```

- `tests/test_target_lists.py`: 로컬 스키마 검증 + **Atlassian 설정이 있으면** Jira `GET /rest/api/3/project/{key}`·Confluence `GET /wiki/rest/api/space/{key}`로 **실제 프로젝트/스페이스 존재** 확인(미설정·플레이스홀더면 원격 테스트는 skip).

## 8) 수집 이벤트 종류

**모델:** 최근 N일 동안 **수정·갱신된** 이슈(Jira)·콘텐츠(Confluence)를 JQL/CQL로 **후보 집합**으로 가져온 뒤, 이벤트는 **changelog / 버전 / 댓글** 등으로 분해해 로그에 넣습니다.

윈도우는 `window.from` ~ `window.to`(UTC) 및 `window.days`로 로그 JSON에 기록됩니다.

**Jira (이슈 단위)**

- `created`: 윈도우 내 이슈 생성(설명 필드 `description`은 ADF→평문, 최대 4000자까지 로그·다이제스트에 반영)
- `field_changed`: changelog 항목 중 화이트리스트 필드(`status`, `assignee`, `priority`, `summary`, `description`, `resolution`, `labels`) 변경. 스키마: `field`, `from`, `to`, `by`, `at`. (과거 로그에 남은 `status_changed`는 다이제스트에서 그대로 읽을 수 있음)
- `comment_added`: 윈도우 내 신규 코멘트

**Confluence (페이지·블로그)**

- `confluenceContentTypes`(선택, `config.json`): CQL에 쓰는 타입 목록. 기본 `["page"]`와 동일하게 생략 가능. 스페이스 블로그까지 보려면 예: `["page", "blogpost"]`. 알 수 없는 값은 무시되며, 결과가 비면 `page`만 사용합니다.
- `page_created`: 윈도우 내 생성(검색 시 `body.storage` 확장, 저장·다이제스트에 평문 스니펫, 상한 4000자)
- `page_updated`: 윈도우 내 수정(버전·시간 기준). 생성과 동일한 본문 스니펫을 `description`에 포함하고, API에 있으면 `version.message`를 `message`로 넣습니다(다이제스트에 반영).
- `comment_added`: 윈도우 내 페이지/블로그 댓글

이벤트가 하나도 없으면 로그 파일은 저장되지만 **Telegram은 보내지 않습니다.**

## 9) cron 예시 (매일 09:00, 서울)

**한 줄로 Jira + Confluence 각 1회(`--days 1` 기본):** 저장소의 [scripts/cron_daily_events.sh](scripts/cron_daily_events.sh) 를 실행합니다. 리포지터리 루트의 `.venv`에 `pip install -e .` 되어 있으면 해당 진입점을 쓰고, 없으면 `PYTHONPATH=src` 로 `python3 -m` 을 시도합니다.

```cron
0 9 * * * CRON_TZ=Asia/Seoul /home/USER/workspace/services-as-tools/atlassian-services/scripts/cron_daily_events.sh >>/tmp/atlassian-events.log 2>&1
```

다른 일수는 `CRON_DAYS=7` 처럼 환경 변수로 넘깁니다. 병렬 요약은 `CRON_PARALLEL_LLM=4` 처럼 설정(스크립트가 `--parallel-llm`에 전달).

개별 실행 예(venv 경로는 환경에 맞게):

```cron
0 9 * * * cd /path/to/atlassian-services && .venv/bin/atlassian-jira-events --days 1 >> /tmp/jira-events.log 2>&1
5 9 * * * cd /path/to/atlassian-services && .venv/bin/atlassian-confluence-events --days 1 >> /tmp/confluence-events.log 2>&1
```

`CRON_TZ=Asia/Seoul` 또는 서버 타임존에 맞게 조정하세요.

## 제한 사항

- Jira Cloud는 `/rest/api/3/search`(구 JQL 검색)가 제거되어 **`POST /rest/api/3/search/jql`**(enhanced search)를 사용합니다. JQL은 Atlassian 정책상 **bounded**여야 하며, 여기서는 `project = X`와 `updated >= "yyyy/MM/dd HH:mm"`(윈도우 시작 UTC, `window.fromMs`와 정합)로 하한을 둡니다. 정렬은 `ORDER BY updated DESC`입니다. 페이지네이션은 `nextPageToken`입니다([CHANGE-2046](https://developer.atlassian.com/changelog/#CHANGE-2046)).
- changelog 화이트리스트에 없는 필드는 이벤트로 내지 않습니다. 해당 필드를 쓰지 않는 사이트·이슈는 해당 이벤트가 없을 수 있습니다.
- Jira `expand=changelog`는 이슈당 히스토리가 매우 길면 일부가 잘릴 수 있습니다.
- Confluence CQL `lastModified` 형식이 사이트 설정에 따라 다를 수 있습니다. 오류 시 [CQL 문서](https://developer.atlassian.com/cloud/confluence/advanced-searching-using-cql/)를 참고하세요.
