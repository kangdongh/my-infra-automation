"""통합 검사: config.accounts별 Gmail API 연결 (미설정·토큰 없으면 skip)."""

from __future__ import annotations

import pytest
from googleapiclient.errors import HttpError

from gmail_digest.gmail_client import build_gmail_service
from tests.test_helpers import (
    account_token_paths,
    is_gmail_accounts_api_ready,
    try_load_config,
)


@pytest.fixture(scope="module")
def cfg():
    return try_load_config()


def test_config_exists(cfg: dict | None) -> None:
    assert cfg is not None, "config.json이 없거나 파싱 실패. config.example.json을 복사해 채우세요."
    assert "oauth" in cfg, "config.oauth 필요"
    assert "accounts" in cfg, "config.accounts 필요"


@pytest.mark.skipif(
    not is_gmail_accounts_api_ready(try_load_config()),
    reason="OAuth 플레이스홀더·토큰 파일 없음 — gmail-digest-auth 로 발급",
)
def test_each_account_gmail_profile(cfg: dict) -> None:
    """각 계정 토큰으로 Gmail users.getProfile(userId=me) 호출."""
    pairs = account_token_paths(cfg)
    assert pairs, "accounts에 tokenFile이 있는 항목이 없습니다."

    errors: list[str] = []
    for label, token_path in pairs:
        try:
            service = build_gmail_service(token_path)
            prof = service.users().getProfile(userId="me").execute()
        except HttpError as e:
            errors.append(f"{label}: HTTP {e.resp.status} {e.reason} — {str(e)[:200]}")
            continue
        except Exception as e:
            errors.append(f"{label}: {type(e).__name__}: {e}")
            continue

        email = prof.get("emailAddress")
        if not isinstance(email, str) or not email.strip():
            errors.append(f"{label}: 프로필에 emailAddress 없음: {prof!r}")
            continue

    assert not errors, "Gmail API 계정별 오류:\n" + "\n".join(errors)


@pytest.mark.skipif(
    not is_gmail_accounts_api_ready(try_load_config()),
    reason="OAuth·토큰 미준비",
)
def test_each_account_labels_list(cfg: dict) -> None:
    """라벨 목록 조회(gmail.modify 권한·토큰 유효성 간접 확인)."""
    pairs = account_token_paths(cfg)
    for label, token_path in pairs:
        try:
            service = build_gmail_service(token_path)
            res = service.users().labels().list(userId="me").execute()
        except HttpError as e:
            pytest.fail(f"{label}: labels.list 실패 HTTP {e.resp.status}: {e.reason}")
        labels = res.get("labels")
        assert isinstance(labels, list) and len(labels) > 0, (
            f"{label}: labels 비어 있음"
        )
