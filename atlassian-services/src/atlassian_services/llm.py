"""Ollama OpenAI-compatible /v1/chat/completions."""

from __future__ import annotations

from typing import Any

import httpx

# 게이트웨이/프록시 413 방지: 사용자 메시지(다이제스트) 상한 기본값
_DEFAULT_MAX_USER_CHARS = 120_000
# Ollama/게이트웨이: 긴 컨텍스트·느린 GPU에서 read 타임아웃이 120초를 넘기는 경우가 많음
_DEFAULT_OLLAMA_READ_SECONDS = 600.0
_DEFAULT_OLLAMA_CONNECT_SECONDS = 60.0


def ollama_http_timeout(cfg: dict[str, Any]) -> httpx.Timeout:
    """
    Ollama chat 전용. read는 길게(기본 600초), connect는 짧게.
    config.ollama.requestTimeoutSeconds 가 있으면 read 타임아웃으로 사용(최소 30).
    """
    o = cfg.get("ollama") or {}
    v = o.get("requestTimeoutSeconds")
    read_s = _DEFAULT_OLLAMA_READ_SECONDS
    if isinstance(v, (int, float)) and float(v) >= 30.0:
        read_s = float(min(float(v), 7200.0))
    conn = _DEFAULT_OLLAMA_CONNECT_SECONDS
    return httpx.Timeout(
        connect=conn,
        read=read_s,
        write=conn,
        pool=conn,
    )


def max_user_content_chars(cfg: dict[str, Any]) -> int:
    """한 번의 chat 요청에 넣을 user content 최대 길이(문자). config.ollama.maxUserCharsPerRequest."""
    o = cfg.get("ollama") or {}
    v = o.get("maxUserCharsPerRequest")
    if isinstance(v, int) and v >= 8_000:
        return min(v, 400_000)
    return _DEFAULT_MAX_USER_CHARS


def llm_backend(cfg: dict[str, Any]) -> str:
    """
    config.ollama.backend:
    - ollama(기본): HTTP /v1/chat/completions
    - cursor / cursor_agent / cursor-agent: Cursor Agent CLI (cursor_agent 모듈)
    """
    b = str((cfg.get("ollama") or {}).get("backend") or "ollama").strip().lower()
    if b in ("cursor", "cursor_agent", "cursor-agent"):
        return "cursor_agent"
    return "ollama"


def parallel_summaries_count(cfg: dict[str, Any], cli_override: int | None) -> int:
    """프로젝트/스페이스별 요약 동시 실행 개수. CLI가 있으면 우선."""
    if cli_override is not None:
        return max(1, min(int(cli_override), 32))
    v = (cfg.get("ollama") or {}).get("parallelSummaries")
    if isinstance(v, int) and v >= 1:
        return min(v, 32)
    return 1


def truncate_user_content(text: str, max_chars: int) -> str:
    """프롬프트가 max_chars를 넘으면 잘라내고 안내 문구를 붙입니다."""
    s = str(text)
    if len(s) <= max_chars:
        return s
    return s[:max_chars].rstrip() + "\n\n... (이하 생략: 프롬프트 길이 제한)"


def chat_completions(
    cfg: dict[str, Any],
    messages: list[dict[str, str]],
    *,
    timeout: float | httpx.Timeout | None = None,
) -> str:
    if llm_backend(cfg) != "ollama":
        raise RuntimeError(
            "chat_completions는 ollama HTTP 백엔드에서만 사용합니다. "
            "backend가 cursor이면 URL이 없으며, 요약은 summarize_with_profile을 쓰세요."
        )
    base = str(cfg.get("ollama", {}).get("baseUrl") or "http://127.0.0.1:11434").rstrip("/")
    model = cfg.get("ollama", {}).get("model") or "auto"
    url = f"{base}/v1/chat/completions"
    payload = {"model": model, "messages": messages, "stream": False}
    eff_timeout = timeout if timeout is not None else ollama_http_timeout(cfg)
    with httpx.Client(timeout=eff_timeout) as client:
        r = client.post(
            url,
            headers={
                "Content-Type": "application/json",
                "Authorization": "Bearer dummy-key",
            },
            json=payload,
        )
    if r.status_code != 200:
        raise RuntimeError(f"Ollama chat failed {r.status_code}: {r.text[:500]}")
    data = r.json()
    content = data.get("choices", [{}])[0].get("message", {}).get("content")
    if not isinstance(content, str):
        raise RuntimeError("Ollama 응답에 choices[0].message.content 없음")
    return content.strip()


def summarize_with_profile(cfg: dict[str, Any], profile_markdown: str, user_content: str) -> str:
    system = "\n".join(
        [
            "당신은 Atlassian(Jira/Confluence) 활동을 정리해 알려주는 어시스턴트입니다.",
            "아래 페르소나·선호에 맞춰 답합니다.",
            "",
            profile_markdown or "(페르소나 파일 비어 있음)",
        ]
    )
    if llm_backend(cfg) == "cursor_agent":
        from atlassian_services.cursor_agent import run_cursor_agent_summarize

        full_prompt = "\n\n".join(
            [
                "## 시스템 역할 및 페르소나",
                system,
                "## 사용자 제공 로그 (요약 대상)",
                user_content,
            ]
        )
        return run_cursor_agent_summarize(cfg, full_prompt)

    return chat_completions(
        cfg,
        [
            {"role": "system", "content": system},
            {"role": "user", "content": user_content},
        ],
    )
