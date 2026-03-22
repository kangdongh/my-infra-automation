"""Integration checks: Jira/Confluence search + LLM (optional skip)."""

from __future__ import annotations

import pytest
import httpx

from atlassian_services.config import atlassian_auth_header, atlassian_base_url
from atlassian_services.llm import chat_completions
from tests.test_helpers import (
    is_atlassian_configured,
    is_ollama_http_configured,
    try_load_config,
)

ATL_TIMEOUT = 20.0
# 짧은 connect + 충분한 read; Ollama 미기동/느림 시 skip (실패로 두지 않음)
LLM_TIMEOUT = httpx.Timeout(5.0, read=90.0)


@pytest.fixture(scope="module")
def cfg():
    return try_load_config()


def test_config_exists(cfg):
    assert cfg is not None, "config.json이 없거나 파싱 실패. config.example.json을 복사해 채우세요."
    assert "atlassian" in cfg, "config.atlassian 필요"
    assert "ollama" in cfg, "config.ollama 필요"


@pytest.mark.skipif(not is_atlassian_configured(try_load_config()), reason="Atlassian 플레이스홀더 또는 미설정")
def test_jira_search(cfg):
    # GET/POST /rest/api/3/search 는 Cloud에서 410 — enhanced JQL API 사용 (CHANGE-2046).
    # JQL은 bounded 여야 함 (예: 시간/프로젝트 제약 + order by).
    base = atlassian_base_url(cfg)
    url = f"{base}/rest/api/3/search/jql"
    body = {
        "jql": "updated >= -1d order by updated DESC",
        "maxResults": 1,
        "fields": ["summary"],
    }
    headers = {
        "Authorization": atlassian_auth_header(cfg),
        "Accept": "application/json",
        "Content-Type": "application/json",
    }
    with httpx.Client(timeout=ATL_TIMEOUT) as client:
        r = client.post(url, json=body, headers=headers)
    assert r.status_code == 200, f"Jira search/jql 실패 HTTP {r.status_code}: {r.text[:400]}"
    data = r.json()
    assert isinstance(data.get("issues"), list), "응답에 issues 배열 없음"


@pytest.mark.skipif(not is_atlassian_configured(try_load_config()), reason="Atlassian 플레이스홀더 또는 미설정")
def test_confluence_search(cfg):
    base = atlassian_base_url(cfg)
    url = f"{base}/wiki/rest/api/content/search"
    params = {"cql": "type=page", "limit": "1"}
    headers = {
        "Authorization": atlassian_auth_header(cfg),
        "Accept": "application/json",
    }
    with httpx.Client(timeout=ATL_TIMEOUT) as client:
        r = client.get(url, params=params, headers=headers)
    assert r.status_code == 200, (
        f"Confluence search 실패 HTTP {r.status_code}: {r.text[:400]}"
    )
    data = r.json()
    assert isinstance(data.get("results"), list), "응답에 results 배열 없음"


@pytest.mark.skipif(
    not is_ollama_http_configured(try_load_config()),
    reason="Ollama HTTP 미사용(backend=cursor 등) 또는 baseUrl 없음",
)
def test_llm_chat_completions(cfg):
    try:
        reply = chat_completions(
            cfg,
            [{"role": "user", "content": '한 단어로만 답하세요: "ok"'}],
            timeout=LLM_TIMEOUT,
        )
    except (httpx.ConnectError, httpx.ReadTimeout, httpx.ConnectTimeout) as e:
        pytest.skip(f"Ollama 연결/응답 불가: {e}")
    assert isinstance(reply, str) and len(reply) > 0, f"빈 응답: {reply!r}"
