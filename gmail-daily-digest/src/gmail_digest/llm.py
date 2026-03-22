"""Ollama OpenAI-compatible chat / Cursor Agent summarization."""

from __future__ import annotations

import logging
from typing import Any

import httpx

_log = logging.getLogger(__name__)

_DEFAULT_MAX_USER_CHARS = 120_000
_DEFAULT_OLLAMA_READ_SECONDS = 600.0
_DEFAULT_OLLAMA_CONNECT_SECONDS = 60.0


def ollama_http_timeout(cfg: dict[str, Any]) -> httpx.Timeout:
    o = cfg.get("ollama") or {}
    v = o.get("requestTimeoutSeconds")
    read_s = _DEFAULT_OLLAMA_READ_SECONDS
    if isinstance(v, (int, float)) and float(v) >= 30.0:
        read_s = float(min(float(v), 7200.0))
    conn = _DEFAULT_OLLAMA_CONNECT_SECONDS
    return httpx.Timeout(connect=conn, read=read_s, write=conn, pool=conn)


def max_user_content_chars(cfg: dict[str, Any]) -> int:
    o = cfg.get("ollama") or {}
    v = o.get("maxUserCharsPerRequest")
    if isinstance(v, int) and v >= 8_000:
        return min(v, 400_000)
    return _DEFAULT_MAX_USER_CHARS


def llm_backend(cfg: dict[str, Any]) -> str:
    b = str((cfg.get("ollama") or {}).get("backend") or "ollama").strip().lower()
    if b in ("cursor", "cursor_agent", "cursor-agent"):
        return "cursor_agent"
    return "ollama"


def truncate_user_content(text: str, max_chars: int) -> str:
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
            "backend가 cursor이면 summarize_with_profile을 쓰세요."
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
    backend = llm_backend(cfg)
    _log.info(
        "LLM 요약 요청 시작 (backend=%s, user_chars≈%s)",
        backend,
        len(user_content),
    )
    system = "\n".join(
        [
            "당신은 여러 Gmail 계정의 수신 메일을 정리해 알려주는 어시스턴트입니다.",
            "아래 페르소나·선호에 맞춰 답합니다.",
            "",
            profile_markdown or "(페르소나 파일 비어 있음)",
        ]
    )
    if llm_backend(cfg) == "cursor_agent":
        from gmail_digest.cursor_agent import run_cursor_agent_summarize

        full_prompt = "\n\n".join(
            [
                "## 시스템 역할 및 페르소나",
                system,
                "## 수집된 메일 목록 (요약 대상)",
                user_content,
            ]
        )
        out = run_cursor_agent_summarize(cfg, full_prompt)
        _log.info("LLM 요약 완료 (backend=cursor_agent, output_chars≈%s)", len(out))
        return out

    out = chat_completions(
        cfg,
        [
            {"role": "system", "content": system},
            {"role": "user", "content": user_content},
        ],
    )
    _log.info("LLM 요약 완료 (backend=ollama, output_chars≈%s)", len(out))
    return out
