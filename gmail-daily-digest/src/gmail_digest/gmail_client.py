"""Gmail API: search, metadata, analyzed label."""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

SCOPES = ["https://www.googleapis.com/auth/gmail.modify"]

_log = logging.getLogger(__name__)


def build_gmail_service(token_path: Path) -> Any:
    if not token_path.is_file():
        raise FileNotFoundError(f"토큰 파일 없음: {token_path}")
    creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        token_path.write_text(creds.to_json(), encoding="utf-8")
    return build("gmail", "v1", credentials=creds, cache_discovery=False)


def get_or_create_label_id(service: Any, name: str) -> str:
    """사용자 라벨 이름으로 ID 조회, 없으면 생성."""
    res = service.users().labels().list(userId="me").execute()
    for lab in res.get("labels") or []:
        if lab.get("type") == "user" and lab.get("name") == name:
            return str(lab["id"])
    body = {
        "name": name,
        "labelListVisibility": "labelShow",
        "messageListVisibility": "show",
    }
    created = service.users().labels().create(userId="me", body=body).execute()
    return str(created["id"])


def _sanitize_label_query_token(name: str) -> str:
    """Gmail 검색용 라벨 토큰 (공백 등은 따옴표)."""
    n = name.strip()
    if re.search(r'[\s"]', n):
        return '"' + n.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return n


def build_gmail_query(flt: dict[str, Any]) -> str:
    mode = str(flt.get("mode") or "unread_unlabeled").strip().lower()
    label_name = str(flt.get("analyzedLabel") or "analyzed").strip() or "analyzed"
    token = _sanitize_label_query_token(label_name)
    extra = (flt.get("queryExtra") or "").strip()
    days_raw = flt.get("days", 1)
    try:
        days = max(1, int(days_raw))
    except (TypeError, ValueError):
        days = 1

    if mode == "custom":
        return extra

    parts: list[str] = []
    if mode == "unread_unlabeled":
        parts.extend(["is:unread", f"-label:{token}"])
    elif mode == "days":
        parts.extend([f"newer_than:{days}d", f"-label:{token}"])
    elif mode == "days_unread":
        parts.extend([f"newer_than:{days}d", "is:unread", f"-label:{token}"])
    else:
        parts.extend(["is:unread", f"-label:{token}"])

    if extra:
        parts.append(extra)
    return " ".join(parts)


def search_message_ids(service: Any, query: str, max_results: int) -> list[str]:
    ids: list[str] = []
    page_token: str | None = None
    while len(ids) < max_results:
        batch = min(100, max_results - len(ids))
        req = (
            service.users()
            .messages()
            .list(userId="me", q=query, maxResults=batch, pageToken=page_token)
        )
        res = req.execute()
        for m in res.get("messages") or []:
            mid = m.get("id")
            if mid:
                ids.append(str(mid))
        page_token = res.get("nextPageToken")
        if page_token:
            _log.debug(
                "Gmail messages.list 다음 페이지 (누적 %s건, max=%s)",
                len(ids),
                max_results,
            )
        if not page_token:
            break
    return ids


def get_message_metadata(service: Any, msg_id: str) -> dict[str, Any]:
    msg = (
        service.users()
        .messages()
        .get(
            userId="me",
            id=msg_id,
            format="metadata",
            metadataHeaders=["From", "Subject", "Date"],
        )
        .execute()
    )
    headers: dict[str, str] = {}
    for h in (msg.get("payload") or {}).get("headers") or []:
        name = (h.get("name") or "").lower()
        if name:
            headers[name] = h.get("value") or ""
    internal = int(msg.get("internalDate") or 0)
    snippet = (msg.get("snippet") or "")[:500]
    return {
        "id": msg_id,
        "from": headers.get("from", "?"),
        "subject": headers.get("subject", "(제목 없음)"),
        "date_header": headers.get("date", ""),
        "snippet": snippet,
        "internalDate": internal,
    }


def apply_label_batch(service: Any, message_ids: list[str], label_id: str) -> None:
    if not message_ids:
        return
    # batchModify 최대 1000 (문서 기준)
    chunk = 1000
    for i in range(0, len(message_ids), chunk):
        batch = message_ids[i : i + chunk]
        try:
            service.users().messages().batchModify(
                userId="me",
                body={"ids": batch, "addLabelIds": [label_id]},
            ).execute()
        except HttpError as e:
            raise RuntimeError(f"Gmail batchModify 실패: {e}") from e


def collect_account_messages(
    service: Any,
    flt: dict[str, Any],
    account_label: str,
    *,
    apply_labels: bool = True,
) -> tuple[list[dict[str, Any]], list[str]]:
    """
    검색 → 메타데이터 → (옵션) analyzed 라벨 부착.
    반환: (메시지 dict 목록, 적용한 message id 목록)
    """
    query = build_gmail_query(flt)
    max_n = int(flt.get("maxPerAccount") or 250)
    max_n = max(1, min(max_n, 2000))
    q_preview = query if len(query) <= 120 else query[:117] + "..."
    _log.info("[%s] Gmail 검색 중… (최대 %s건) 쿼리: %s", account_label, max_n, q_preview)
    ids = search_message_ids(service, query, max_n)
    _log.info("[%s] 검색 완료: %s건", account_label, len(ids))

    rows: list[dict[str, Any]] = []
    total = len(ids)
    step = max(1, total // 10) if total else 1
    for idx, mid in enumerate(ids, start=1):
        try:
            meta = get_message_metadata(service, mid)
            meta["account"] = account_label
            rows.append(meta)
        except HttpError:
            continue
        if total and (idx == 1 or idx == total or idx % step == 0):
            _log.info("[%s] 메일 메타데이터 조회 %s/%s", account_label, idx, total)

    apply = apply_labels and bool(flt.get("applyAnalyzedLabel", True))
    analyzed_name = str(flt.get("analyzedLabel") or "analyzed").strip() or "analyzed"
    labeled_ids: list[str] = []
    if apply and ids:
        _log.info("[%s] 라벨 '%s' 부착 중… (%s건)", account_label, analyzed_name, len(ids))
        lid = get_or_create_label_id(service, analyzed_name)
        apply_label_batch(service, ids, lid)
        labeled_ids = list(ids)
    elif ids and not apply:
        _log.info("[%s] 라벨 부착 생략 (dry-run 또는 설정)", account_label)

    rows.sort(key=lambda r: -int(r.get("internalDate") or 0))
    return rows, labeled_ids
