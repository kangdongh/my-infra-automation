"""projects.json / spaces.json 구조·키 형식·중복 검증 + (선택) Atlassian 원격 존재 확인."""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import quote

import httpx
import pytest

from atlassian_services.config import (
    atlassian_auth_header,
    atlassian_base_url,
    coerce_brief_mode,
    parse_target_list_json,
)
from atlassian_services.paths import service_root
from tests.test_helpers import is_atlassian_configured, try_load_config

ATL_TIMEOUT = 20.0

# Jira 프로젝트 키·Confluence 스페이스 키: 대문자/숫자 위주, 2~32자 (일반적인 Cloud 관례)
_KEY_RE = re.compile(r"^[A-Z][A-Z0-9]{1,31}$")


def _load_target_entries(path_name: str) -> list[Any]:
    path = service_root() / path_name
    assert path.is_file(), f"{path_name} 없음: {path}"
    raw = path.read_text(encoding="utf-8")
    data = json.loads(raw)
    entries, _brief = parse_target_list_json(data, label=path_name)
    return entries


def _assert_entry(
    path_name: str,
    index: int,
    obj: Any,
    *,
    require_description: bool = True,
) -> str:
    assert isinstance(obj, dict), f"{path_name}[{index}]는 객체여야 합니다."
    key = obj.get("key")
    assert isinstance(key, str) and key.strip(), f"{path_name}[{index}].key는 비어 있지 않은 문자열이어야 합니다."
    key = key.strip().upper()
    assert _KEY_RE.match(key), (
        f"{path_name}[{index}].key={obj.get('key')!r} 형식이 올바르지 않습니다. "
        "대문자로 시작하고, 대문자·숫자만 2~32자 권장 (예: PROJ, SHDEV)."
    )
    name = obj.get("name")
    assert isinstance(name, str) and name.strip(), f"{path_name}[{index}].name은 비어 있지 않은 문자열이어야 합니다."
    if require_description:
        desc = obj.get("description")
        assert isinstance(desc, str), f"{path_name}[{index}].description은 문자열이어야 합니다."
    else:
        if "description" in obj and obj["description"] is not None:
            assert isinstance(obj["description"], str), (
                f"{path_name}[{index}].description은 문자열이어야 합니다."
            )
    if "brief" in obj:
        b = obj["brief"]
        assert isinstance(b, (bool, str)), (
            f"{path_name}[{index}].brief는 bool 또는 문자열이어야 합니다."
        )
        coerce_brief_mode(b)  # 허용 값이면 예외 없음
    return key


def test_projects_json_exists_and_valid():
    items = _load_target_entries("projects.json")
    assert len(items) > 0, "projects.json에 최소 1개 프로젝트가 있어야 합니다."
    seen: set[str] = set()
    for i, item in enumerate(items):
        k = _assert_entry("projects.json", i, item, require_description=True)
        assert k not in seen, f"projects.json에 중복 key: {k}"
        seen.add(k)


def test_spaces_json_exists_and_valid():
    items = _load_target_entries("spaces.json")
    assert len(items) > 0, "spaces.json에 최소 1개 스페이스가 있어야 합니다."
    seen: set[str] = set()
    for i, item in enumerate(items):
        k = _assert_entry("spaces.json", i, item, require_description=True)
        assert k not in seen, f"spaces.json에 중복 key: {k}"
        seen.add(k)


def _atl_headers(cfg: dict[str, Any]) -> dict[str, str]:
    return {
        "Authorization": atlassian_auth_header(cfg),
        "Accept": "application/json",
    }


@pytest.mark.skipif(
    not is_atlassian_configured(try_load_config()),
    reason="Atlassian 미설정 — 원격 프로젝트 검증 생략",
)
def test_projects_exist_in_jira_cloud():
    """projects.json의 각 key가 Jira Cloud에 존재하는지 GET /rest/api/3/project/{key} 로 확인."""
    cfg = try_load_config()
    assert cfg is not None
    base = atlassian_base_url(cfg)
    headers = _atl_headers(cfg)
    items = _load_target_entries("projects.json")
    missing: list[str] = []
    with httpx.Client(timeout=ATL_TIMEOUT) as client:
        for item in items:
            if not isinstance(item, dict):
                continue
            raw = item.get("key")
            if not isinstance(raw, str) or not raw.strip():
                continue
            key = raw.strip()
            enc = quote(key, safe="")
            url = f"{base}/rest/api/3/project/{enc}"
            r = client.get(url, headers=headers)
            if r.status_code != 200:
                missing.append(
                    f"{key} (HTTP {r.status_code}: {r.text[:200].replace(chr(10), ' ')})"
                )
    assert not missing, "Jira에 없거나 조회 권한이 없는 프로젝트:\n" + "\n".join(missing)


@pytest.mark.skipif(
    not is_atlassian_configured(try_load_config()),
    reason="Atlassian 미설정 — 원격 스페이스 검증 생략",
)
def test_spaces_exist_in_confluence_cloud():
    """spaces.json의 각 key가 Confluence Cloud에 존재하는지 GET /wiki/rest/api/space/{key} 로 확인."""
    cfg = try_load_config()
    assert cfg is not None
    base = atlassian_base_url(cfg)
    headers = _atl_headers(cfg)
    items = _load_target_entries("spaces.json")
    missing: list[str] = []
    with httpx.Client(timeout=ATL_TIMEOUT) as client:
        for item in items:
            if not isinstance(item, dict):
                continue
            raw = item.get("key")
            if not isinstance(raw, str) or not raw.strip():
                continue
            key = raw.strip()
            enc = quote(key, safe="")
            url = f"{base}/wiki/rest/api/space/{enc}"
            r = client.get(url, headers=headers)
            if r.status_code != 200:
                missing.append(
                    f"{key} (HTTP {r.status_code}: {r.text[:200].replace(chr(10), ' ')})"
                )
    assert not missing, "Confluence에 없거나 조회 권한이 없는 스페이스:\n" + "\n".join(missing)
