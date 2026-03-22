# Gmail 다이제스트 (Python)

여러 Gmail 계정에서 조건에 맞는 메일을 수집하고, LLM으로 요약한 뒤 Telegram으로 보냅니다.  
**읽음 처리 대신** `analyzed` 사용자 라벨을 붙여 같은 메일을 다시 다루지 않습니다.

([atlassian-services](../atlassian-services/)와 동일하게 `config.json` + `profile.md` + `httpx` / Ollama / Cursor Agent 패턴.)

## 기능

- **다중 계정**: `config.accounts[]` — 계정마다 OAuth 토큰 파일
- **계정별 filter 오버라이드**: 글로벌 `filter`에 `accounts[].filter`로 덮어쓰기
- **필터 모드** (`config.filter.mode`):
  - `unread_unlabeled` (기본): `is:unread` 이고 `analyzed` 라벨 없음 + `queryExtra`
  - `days`: `newer_than:Nd` + `analyzed` 제외 + `queryExtra`
  - `days_unread`: 위 + `is:unread`
  - `custom`: `queryExtra`만 검색어로 사용
- **로그**: `logs/YYYY-MM-DD/messages.json`, `summary.md`

## 1) Google Cloud Console

### Gmail API & OAuth 클라이언트

1. 프로젝트 → **Gmail API** 사용 설정  
2. **API 및 서비스** → **사용자 인증 정보** → **OAuth 클라이언트 ID** → 앱 유형 **데스크톱 앱**  
3. 데스크톱 앱은 콘솔에서 **승인된 리디렉션 URI를 직접 입력하지 않아도** 됩니다. Google이 루프백(로컬) 리디렉션을 허용합니다.  
4. 생성 직후 표시되는 **클라이언트 ID** / **클라이언트 보안 비밀번호**를 `config.json`의 `oauth`에 입력합니다.

### OAuth 동의 화면 & 테스트 사용자 (403 방지)

앱이 **테스트** 상태이면, 로그인하는 **모든 Google 계정**을 동의 화면에 **테스트 사용자**로 등록해야 합니다. 등록하지 않으면 다음과 같은 메시지가 뜹니다.

- `403: access_denied`
- 「인증 절차를 완료하지 않았습니다」「테스터만 앱에 액세스할 수 있습니다」

**설정 방법**

1. **API 및 서비스** → **OAuth 동의 화면**  
2. 사용자 유형(외부/내부) 설정 및 앱 이름 등 필수 항목 저장  
3. **범위**에 Gmail 관련 범위가 보이도록 하거나(또는 클라이언트 생성 시 요청되는 범위 사용), `gmail.modify`에 해당하는 범위가 동의 화면과 맞는지 확인  
4. **테스트 사용자** → **+ ADD USERS** → 로그인에 쓰는 주소(예: `kangdonghyun93@gmail.com`) **추가**  
5. **저장** 후 `gmail-digest-auth`를 다시 실행해 로그인

여러 Gmail 계정으로 토큰을 따로 받을 경우, **각 계정마다** 테스트 사용자에 추가되어 있어야 합니다.

**프로덕션:** 동의 화면을 **앱 게시**(검증 필요할 수 있음)하면 테스트 사용자 제한 없이 사용할 수 있지만, 내부·개인용이면 테스트 사용자만 추가하는 편이 간단합니다.

### 인증 방식 (기본: 로컬 서버)

기본 동작은 **임시 HTTP 서버(임의 포트, `localhost`)**를 띄운 뒤, 터미널에 나온 URL을 브라우저에서 여는 방식입니다. Google이 `http://localhost:<포트>/` 로 리다이렉트하면 **서버가 `code`를 받은 뒤 소켓을 닫고** 토큰을 저장합니다.

- **WSL + Windows 브라우저:** 최신 Windows는 `localhost`를 WSL로 넘겨 주는 경우가 많습니다. 동의 후 브라우저에 「인증 완료」가 보이면 터미널로 돌아가면 됩니다.
- **리다이렉트가 전혀 안 될 때:** `gmail-digest-auth --manual --out tokens/....json` — URL만 열고, 주소창에 잠깐이라도 나온 **전체 URL**을 터미널에 붙여넣습니다.

## 2) 설치

```bash
cd gmail-daily-digest
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
cp config.example.json config.json
# config.json 편집: oauth, telegram, accounts
```

## 3) 계정별 토큰 발급

```bash
gmail-digest-auth --out tokens/personal.json --account 개인
gmail-digest-auth --out tokens/work.json --account 회사
```

포트 3000 충돌·SSH만 있는 환경 등에서는 **수동 붙여넣기**:

```bash
gmail-digest-auth --manual --out tokens/personal.json
```

`config.accounts[].tokenFile`과 경로를 맞춥니다.  
`refresh_token`이 비면 [Google 계정 → 보안 → 타사 앱](https://myaccount.google.com/permissions)에서 앱 제거 후 다시 시도.

**Google `400 redirect_uri`:** `--manual` 모드는 고정 `redirect_uri`를 씁니다. 기본(로컬 서버) 모드는 Google이 허용하는 루프백 주소로 자동 맞춥니다.

## 4) 실행

```bash
gmail-digest                    # 수집 → 라벨 → 요약 → Telegram
gmail-digest --dry-run          # 수집만 (라벨/요약/전송 없음)
gmail-digest --parallel-accounts 4
gmail-digest -v                 # DEBUG (Gmail 검색 페이지 등)
```

### 진행 로그

실행 시 **표준 에러(stderr)**에 단계별 로그가 나갑니다.

- 시작: 계정 수·순차/병렬·`dry_run`
- 계정별: Gmail 검색·건수·메타데이터 조회 진행(대략 10% 간격)·라벨 부착
- 수집 후: 정렬·`messages.json` / `summary.md` 저장·LLM 요약 시작/완료·Telegram 전송

`-v` / `--verbose` 를 주면 Gmail `messages.list` **다음 페이지** 등 DEBUG가 추가됩니다.

## 5) cron

[scripts/cron_gmail_digest.sh](scripts/cron_gmail_digest.sh) — [atlassian-services cron_daily_events.sh](../atlassian-services/scripts/cron_daily_events.sh)와 동일한 PATH/venv 패턴.

```cron
0 9 * * * /path/to/gmail-daily-digest/scripts/cron_gmail_digest.sh >>/tmp/gmail-digest.log 2>&1
```

환경 변수: `CRON_EXTRA_PATH`, `CRON_PARALLEL_ACCOUNTS`

## 설정 요약

| 항목 | 설명 |
|------|------|
| `telegram.botToken` / `userId` | Telegram Bot API |
| `telegram.parseMode` | `HTML`(기본) 또는 `plain` |
| `ollama.backend` | `ollama` 또는 `cursor` / `cursor_agent` |
| `ollama.parallelAccounts` | 계정별 Gmail 수집 동시 실행 수 (기본 4) |
| `filter.analyzedLabel` | 기본 라벨 이름 (없으면 생성) |
| `filter.applyAnalyzedLabel` | `false`면 라벨만 생략 (디버그용) |

## 레거시 Node 스크립트

이 저장소에 기존 `run-digest.mjs` / `auth.mjs`가 있을 수 있습니다. **권장 진입점은 Python** (`gmail-digest`) 입니다.

## 테스트

```bash
pytest -q
```
