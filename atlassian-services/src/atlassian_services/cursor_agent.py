"""Cursor Agent CLI 단발 호출(요약용). toy_agent agent_core._run_cursor_agent_turn 패턴."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from contextlib import suppress
from pathlib import Path
from typing import Any

from atlassian_services.paths import service_root
from atlassian_services.telegram import strip_agent_status_lines


def cursor_agent_workspace(cfg: dict[str, Any]) -> Path:
    ca = cfg.get("cursorAgent") or {}
    w = ca.get("workspace")
    if isinstance(w, str) and w.strip():
        return Path(w).expanduser().resolve()
    return service_root()


def cursor_agent_subprocess_timeout(cfg: dict[str, Any]) -> int:
    ca = cfg.get("cursorAgent") or {}
    v = ca.get("agentTimeoutSeconds")
    if isinstance(v, (int, float)) and float(v) >= 30.0:
        return int(min(float(v), 7200.0))
    o = cfg.get("ollama") or {}
    v2 = o.get("requestTimeoutSeconds")
    if isinstance(v2, (int, float)) and float(v2) >= 30.0:
        return int(min(float(v2), 7200.0))
    return 600


def agent_cli_available() -> bool:
    return bool(shutil.which("agent"))


def run_cursor_agent_summarize(
    cfg: dict[str, Any],
    full_prompt: str,
    *,
    instruction: str | None = None,
) -> str:
    """
    agent CLI 한 번 실행. --output-format json 바깥 envelope의 result를 평문으로 반환.
    """
    if not agent_cli_available():
        raise RuntimeError(
            "Cursor Agent CLI(agent)가 PATH에 없습니다. "
            "Cursor 설치 후 agent 명령이 PATH에 있어야 합니다."
        )
    workspace = cursor_agent_workspace(cfg)
    workspace.mkdir(parents=True, exist_ok=True)
    timeout = cursor_agent_subprocess_timeout(cfg)
    instr = instruction or (
        "위 파일(프롬프트)을 읽고 요청대로 활동 요약만 작성하세요. JSON 불필요. "
        "접두로 '파일 내용 읽는 중', 'Reading file' 같은 상태 문구를 쓰지 마세요. "
        "제목은 ## 한 줄, 강조는 **텍스트** 마크다운을 사용해도 됩니다."
    )

    with tempfile.NamedTemporaryFile(
        mode="w",
        suffix=".txt",
        delete=False,
        encoding="utf-8",
        dir=workspace,
    ) as f:
        f.write(full_prompt)
        path = f.name
    try:
        cmd = [
            "agent",
            "-p",
            "--trust",
            "--output-format",
            "json",
            "--workspace",
            str(workspace),
            instr,
            path,
        ]
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=str(workspace),
        )
        raw = (result.stdout or "").strip()
        if not raw:
            err = (result.stderr or "")[:800]
            raise RuntimeError(f"Cursor Agent 응답 없음 (stderr 일부): {err}")
        try:
            outer = json.loads(raw)
        except json.JSONDecodeError as e:
            raise RuntimeError(f"Cursor Agent 외부 JSON 파싱 실패: {e}") from e
        result_text = outer.get("result") if isinstance(outer, dict) else None
        if result_text is None:
            raise RuntimeError("Cursor Agent 응답에 result 필드 없음")
        if isinstance(result_text, str):
            return strip_agent_status_lines(result_text).strip()
        if isinstance(result_text, dict):
            return json.dumps(result_text, ensure_ascii=False)
        return str(result_text).strip()
    finally:
        with suppress(OSError):
            os.unlink(path)
