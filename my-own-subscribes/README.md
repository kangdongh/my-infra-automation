# my-own-subscribes (subscribe-tracker)

등록한 URL을 주기적으로 가져와 **이전 실행에 없던 항목**만 골라 LLM으로 짧게 요약한 뒤 Telegram으로 보냅니다.  
[atlassian-services](../atlassian-services/)·[gmail-daily-digest](../gmail-daily-digest/)와 동일하게 `config.json` + `profile.md` + Ollama / Cursor Agent 패턴을 사용합니다.

## 구독 타입 (`subscriptions.json`의 `type`)

| type | 용도 | 식별 키 |
|------|------|---------|
| `anthropic_research` | [Anthropic Research](https://www.anthropic.com/research) | `/research/{slug}` (팀 페이지 제외) |
| `deepmind_blog` | [Google DeepMind Blog](https://deepmind.google/blog/) | 글 URL 마지막 slug |
| `rss_feed` | RSS 2.0 피드 URL (예: [Google Developers Blog RSS](https://developers.googleblog.com/feeds/posts/default?alt=rss)) | `<link>` 경로 slug |
| `rss_feed` + `rss_category_filter` | OpenAI 연구 글만 ([뉴스 RSS](https://openai.com/news/rss.xml) + `"Research"` 등) | 위와 동일 |
| `cursor_blog` | [Cursor Blog](https://www.cursor.com/blog) | `/blog/{slug}` |
| `anthropic_news` | [Anthropic News](https://www.anthropic.com/news) | `/news/{slug}` |
| `gemini_changelog` | [Gemini API release notes](https://ai.google.dev/gemini-api/docs/changelog) | `h2` id (`MM-DD-YYYY`) |
| `openai_changelog` | [OpenAI API Changelog](https://developers.openai.com/api/docs/changelog) | 월 + 일자 + 종류 + 태그 |
| `cursor_changelog` | [Cursor Changelog](https://cursor.com/en-US/changelog) | `/changelog/{slug}` |

`rss_feed`에 선택 필드 `rss_category_filter`(문자열)를 두면, 해당 RSS의 `<category>` 값이 **정확히 일치**하는 항목만 사용합니다 (OpenAI 뉴스 RSS에서 Research만 구독할 때 등).

기본 예시 `subscriptions.example.json`은 연구·블로그·RSS 조합입니다. Changelog 전용 타입은 그대로 사용할 수 있습니다.

## 설치

```bash
cd my-own-subscribes
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp config.example.json config.json
cp subscriptions.example.json subscriptions.json
# config.json: telegram, ollama
```

선택: `profile.md`에 요약 톤을 적습니다.

## 실행

```bash
subscribe-run              # 전체 활성 구독
subscribe-run --dry-run    # Telegram·state 갱신 없이 stdout
subscribe-run --only cursor-blog
subscribe-run -v           # DEBUG 로그
subscribe-run --test-telegram   # 봇·채팅 ID만 검증 (테스트 메시지 1통)
python -m subscribe_tracker.main --help
```

**최초 실행:** `state`가 비어 있으면 페이지에서 파싱한 항목 중 **가장 최근 1건**(목록의 첫 항목)만 LLM 요약 후 Telegram으로 보내고, 같은 페이지에서 읽은 **전체 항목 id**를 `state/{id}.json`에 기준선으로 저장합니다.  
이후 실행부터는 기준선에 없던 id만 신규로 요약·전송합니다. (각 파서는 **최신 항목이 앞**에 오도록 HTML 순서를 따릅니다.)

### Telegram에 아무것도 안 올 때

1. **정상 동작일 수 있음** — 첫 실행 이후에는 changelog에 **새 글이 없으면** 보내지 않습니다. 로그 끝에 `Telegram 알림 0건 전송`이 나오면 이 경우입니다.
2. **연결 확인** — `subscribe-run --test-telegram` 으로 테스트 메시지가 오는지 확인하세요. 안 오면 `botToken`·`userId` 오타, 봇에게 `/start` 미전송, `chat not found`(채팅 ID 불일치) 등을 점검하세요.
3. **다시 “첫 실행” 동작을 보고 싶다면** — 해당 구독의 `state/{id}.json`을 지우면 다음 실행에서 다시 **최신 1건** 알림 + 전체 기준선 저장이 수행됩니다.

## 로그

- `logs/YYYY-MM-DD/{구독id}.md` — 요약 + 발췌

## cron

[scripts/cron_subscribe.sh](scripts/cron_subscribe.sh)

```cron
0 * * * * /path/to/my-own-subscribes/scripts/cron_subscribe.sh >>/tmp/subscribe-tracker.log 2>&1
```

## 테스트

```bash
pytest tests/test_parsers.py -q    # 오프라인
pytest tests/test_connectivity.py -q  # 실제 HTTP (네트워크 필요)
```

## 새 파서 추가

1. `src/subscribe_tracker/parsers/your_parser.py`에 `parse_*(html, page_url) -> list[ParsedItem]` 구현  
2. `parsers/__init__.py`의 `PARSER_BY_TYPE`에 등록  
3. `tests/test_parsers.py`에 fixture HTML 테스트 추가  
