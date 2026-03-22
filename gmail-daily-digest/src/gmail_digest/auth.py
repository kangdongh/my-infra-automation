"""OAuth2 desktop flow → token JSON (Gmail modify scope)."""

from __future__ import annotations

import argparse
import socket
import sys
import time
import wsgiref.simple_server
import wsgiref.util
from pathlib import Path
from typing import Any

from google_auth_oauthlib.flow import InstalledAppFlow, WSGITimeoutError

from gmail_digest.config import load_accounts, load_config, resolve_token_path

SCOPES = ["https://www.googleapis.com/auth/gmail.modify"]
# --manual 붙여넣기 전용 (브라우저만 열고 리다이렉트 URL을 터미널에 붙일 때)
REDIRECT_URI_MANUAL = "http://127.0.0.1:3000/oauth2callback"


class _OAuthRedirectApp:
    """리다이렉트 한 번 저장 (google_auth_oauthlib.flow._RedirectWSGIApp 와 동일 역할)."""

    def __init__(self, success_message: str) -> None:
        self.last_request_uri: str | None = None
        self._success_message = success_message

    def __call__(
        self,
        environ: dict[str, Any],
        start_response: Any,
    ) -> list[bytes]:
        start_response("200 OK", [("Content-type", "text/plain; charset=utf-8")])
        self.last_request_uri = wsgiref.util.request_uri(environ)
        return [self._success_message.encode("utf-8")]


class _ReuseWSGIServer(wsgiref.simple_server.WSGIServer):
    """포트 해제 지연·재사용 문제 완화 (라이브러리 기본은 allow_reuse_address=False)."""

    allow_reuse_address = True


class _QuietWSGIRequestHandler(wsgiref.simple_server.WSGIRequestHandler):
    def log_message(self, _format: str, *_args: Any) -> None:
        return


def _oauth_local_server(
    flow: InstalledAppFlow,
    *,
    timeout_seconds: float = 300.0,
) -> Any:
    """
    run_local_server 대체: code= 이 올 때까지 요청을 처리하고 항상 server_close.
    (favicon 등 부가 요청은 무시하고 다음 요청 대기)
    """
    wsgi_app = _OAuthRedirectApp("인증 완료. 이 탭을 닫아도 됩니다.")
    server = wsgiref.simple_server.make_server(
        "0.0.0.0",
        0,
        wsgi_app,
        server_class=_ReuseWSGIServer,
        handler_class=_QuietWSGIRequestHandler,
    )
    port = server.server_address[1]
    flow.redirect_uri = f"http://localhost:{port}/"
    try:
        auth_url, _ = flow.authorization_url(
            access_type="offline",
            prompt="consent",
            include_granted_scopes="true",
        )
        print(
            "\n[로컬 서버] 아래 URL을 브라우저에서 여세요. "
            f"(리다이렉트: localhost:{port})\n",
            file=sys.stderr,
        )
        print(auth_url, "\n", file=sys.stderr)

        deadline = time.monotonic() + timeout_seconds
        server.socket.settimeout(1.0)
        while time.monotonic() < deadline:
            try:
                server.handle_request()
            except socket.timeout:
                continue
            uri = wsgi_app.last_request_uri
            if uri and "code=" in uri:
                break
        else:
            raise WSGITimeoutError("Timed out waiting for OAuth redirect")

        # oauthlib 이 https 스킴을 기대하는 경우가 있어 http:// 만 https:// 로 교체
        u = wsgi_app.last_request_uri or ""
        authorization_response = (
            "https://" + u[7:] if u.startswith("http://") else u
        )
        flow.fetch_token(authorization_response=authorization_response)
        return flow.credentials
    finally:
        server.server_close()


def _client_config(cfg: dict[str, Any], *, manual: bool) -> dict[str, Any]:
    oauth = cfg.get("oauth") or {}
    cid = oauth.get("clientId")
    sec = oauth.get("clientSecret")
    if not isinstance(cid, str) or not cid.strip():
        print("config.oauth.clientId 필요.", file=sys.stderr)
        sys.exit(1)
    if not isinstance(sec, str) or not sec.strip():
        print("config.oauth.clientSecret 필요.", file=sys.stderr)
        sys.exit(1)
    installed: dict[str, Any] = {
        "client_id": cid.strip(),
        "client_secret": sec.strip(),
        "auth_uri": "https://accounts.google.com/o/oauth2/auth",
        "token_uri": "https://oauth2.googleapis.com/token",
    }
    if manual:
        installed["redirect_uris"] = [REDIRECT_URI_MANUAL]
    return {"installed": installed}


def _list_accounts_hint(cfg: dict[str, Any]) -> None:
    try:
        accs = load_accounts(cfg)
    except SystemExit:
        return
    print("등록된 계정 (tokenFile 예시):", file=sys.stderr)
    for a in accs:
        lab = a.get("label", "?")
        tf = a.get("tokenFile", "?")
        print(f"  - label={lab!r}  →  --out {tf}", file=sys.stderr)


def run_auth(*, out_path: Path, manual: bool = False) -> None:
    cfg = load_config()
    client_cfg = _client_config(cfg, manual=manual)

    if manual:
        flow = InstalledAppFlow.from_client_config(
            client_cfg,
            scopes=SCOPES,
            redirect_uri=REDIRECT_URI_MANUAL,
        )
        auth_url, _ = flow.authorization_url(
            access_type="offline",
            prompt="consent",
            include_granted_scopes="true",
        )
        print(
            "\n브라우저에서 열고 로그인 후, 리다이렉트된 주소창 URL 전체를 복사해 붙여넣으세요.\n",
            file=sys.stderr,
        )
        print(auth_url, "\n")
        pasted = input("리다이렉트 URL 전체: ").strip()
        if not pasted:
            print("URL 없음.", file=sys.stderr)
            sys.exit(1)
        if not pasted.startswith("http"):
            pasted = REDIRECT_URI_MANUAL + ("&" if "?" in pasted else "?") + pasted
        try:
            flow.fetch_token(authorization_response=pasted)
        except Exception as e:
            print(f"토큰 교환 실패: {e}", file=sys.stderr)
            sys.exit(1)
        creds = flow.credentials
    else:
        flow = InstalledAppFlow.from_client_config(client_cfg, scopes=SCOPES)
        try:
            creds = _oauth_local_server(flow)
        except WSGITimeoutError:
            print(
                "\n타임아웃: localhost가 WSL까지 도달하지 못했을 수 있습니다.\n"
                "• `gmail-digest-auth --manual --out ...` 로 주소창 URL 직접 붙여넣기\n",
                file=sys.stderr,
            )
            raise
        except OSError as e:
            if "Address already in use" in str(e) or getattr(e, "errno", None) == 98:
                print(
                    "포트 사용 충돌. `gmail-digest-auth --manual --out ...` 를 시도하세요.",
                    file=sys.stderr,
                )
            raise

    if not creds.refresh_token:
        print(
            "경고: refresh_token 없음. Google 계정 → 보안 → 타사 앱에서 해당 앱 제거 후 다시 시도하세요.",
            file=sys.stderr,
        )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(creds.to_json(), encoding="utf-8")
    print("저장됨:", out_path)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Gmail OAuth — 계정당 한 번 실행 후 token 파일 생성"
    )
    parser.add_argument(
        "--out",
        required=True,
        help="저장할 토큰 경로 (예: tokens/personal.json, config.accounts[].tokenFile과 맞출 것)",
    )
    parser.add_argument(
        "--account",
        help="안내용 라벨 (실제 OAuth 계정은 브라우저 로그인으로 결정됨)",
    )
    parser.add_argument(
        "--manual",
        action="store_true",
        help="로컬 서버 없이: 인증 URL만 출력 후, 리다이렉트 URL을 터미널에 붙여넣기",
    )
    args = parser.parse_args()
    if args.account:
        print(f"계정 힌트: {args.account}", file=sys.stderr)
    out = resolve_token_path(args.out)
    try:
        cfg = load_config()
        _list_accounts_hint(cfg)
    except SystemExit:
        pass
    run_auth(out_path=out, manual=args.manual)


if __name__ == "__main__":
    main()
