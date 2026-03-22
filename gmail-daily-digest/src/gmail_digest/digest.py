"""Build digest text and LLM user prompt for Gmail summaries."""

from __future__ import annotations

from typing import Any


def build_digest_text(messages: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    for i, m in enumerate(messages, start=1):
        acc = m.get("account") or "?"
        from_ = m.get("from") or "?"
        subj = m.get("subject") or "(제목 없음)"
        snip = (m.get("snippet") or "").strip()
        lines.append(f"{i}. [{acc}] {from_}\n   제목: {subj}\n   {snip}")
    return "\n\n".join(lines)


def build_llm_user_prompt(digest_text: str, *, filter_summary: str) -> str:
    return f"""다음은 설정된 조건으로 수집된 이메일 목록이다. 한국어로 답한다.

수집 조건 요약: {filter_summary}

1) 전체 요약 (3~8문장)
2) 꼭 확인해야 할 메일 (회신 필요, 마감, 금융/보안, 상사/거래처 등) — bullet, 각 항목에 **[계정명]**·발신자·제목
3) 나머지는 한 줄로 묶어 "기타"에 개수만 또는 주제별 묶음

목록:
{digest_text}

형식:
📬 요약
...

⚠️ 꼭 확인
- ...

📎 기타
..."""


def filter_mode_summary(merged: dict[str, Any]) -> str:
    mode = str(merged.get("mode") or "unread_unlabeled")
    label = merged.get("analyzedLabel", "analyzed")
    extra = (merged.get("queryExtra") or "").strip()
    days = merged.get("days", 1)
    parts = [f"mode={mode}", f"analyzed 라벨 제외={label!r}"]
    if mode in ("days", "days_unread"):
        parts.append(f"days={days}")
    if extra:
        parts.append(f"추가 쿼리={extra!r}")
    return "; ".join(parts)
