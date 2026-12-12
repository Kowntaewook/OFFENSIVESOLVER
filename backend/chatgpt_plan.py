"""Sign in with ChatGPT for local ChatGPT plan usage.

OAuth credentials stay in the operating system keychain. The settings file only
contains the non-secret host identifier required by the open-source flow.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import html
import json
import logging
import secrets
import time
import webbrowser
from collections.abc import Callable
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx
import jwt
import keyring
from jwt import PyJWK

logger = logging.getLogger(__name__)

ISSUER = "https://auth.openai.com"
AUTHORIZE_URL = f"{ISSUER}/api/accounts/authorize"
TOKEN_URL = f"{ISSUER}/api/accounts/oauth/token"
RESOURCE = "https://api.openai.com/v1"
MODELS_URL = f"{RESOURCE}/models"
SERVICE_NAME = "offensivesolver-chatgpt-plan"
PROFILE_NAME = "active-profile"
REQUIRED_SCOPES = {
    "openid",
    "profile",
    "email",
    "offline_access",
    "resource.invoke",
    "chatgpt.tokens.use.direct",
}


class ChatGPTPlanAuthError(RuntimeError):
    """An actionable, safe-to-display sign-in or token error."""


class ChatGPTPlanAuth:
    def __init__(self, host_id: Callable[[], str]) -> None:
        self._host_id = host_id
        self._refresh_lock = asyncio.Lock()
        self._openid_config: dict[str, Any] | None = None

    def _keyring(self):
        backend = keyring.get_keyring()
        if getattr(backend, "priority", 0) <= 0:
            raise ChatGPTPlanAuthError(
                "이 기기에서 사용할 OS 키체인을 찾지 못했습니다. macOS 키체인 또는 Windows 자격 증명 관리자에 연결한 뒤 다시 시도해 주세요."
            )
        return backend

    def _read_credentials(self) -> dict[str, Any] | None:
        try:
            value = self._keyring().get_password(SERVICE_NAME, PROFILE_NAME)
        except ChatGPTPlanAuthError:
            raise
        except Exception as exc:
            raise ChatGPTPlanAuthError("OS 키체인에서 ChatGPT 연결 정보를 읽지 못했습니다.") from exc
        if not value:
            return None
        try:
            result = json.loads(value)
        except json.JSONDecodeError as exc:
            raise ChatGPTPlanAuthError("저장된 ChatGPT 연결 정보가 손상되었습니다. 다시 연결해 주세요.") from exc
        return result if isinstance(result, dict) else None

    def _write_credentials(self, credentials: dict[str, Any]) -> None:
        try:
            self._keyring().set_password(
                SERVICE_NAME,
                PROFILE_NAME,
                json.dumps(credentials, ensure_ascii=False, separators=(",", ":")),
            )
        except ChatGPTPlanAuthError:
            raise
        except Exception as exc:
            raise ChatGPTPlanAuthError("ChatGPT 연결 정보를 OS 키체인에 저장하지 못했습니다.") from exc

    def status(self) -> dict[str, Any]:
        try:
            credentials = self._read_credentials()
        except ChatGPTPlanAuthError as exc:
            return {"connected": False, "email": "", "usage_enabled": False, "message": str(exc)}
        if not credentials:
            return {"connected": False, "email": "", "usage_enabled": False, "message": "ChatGPT 플랜을 연결해 주세요."}
        scopes = set(credentials.get("scopes") or [])
        usage_enabled = "chatgpt.tokens.use.direct" in scopes
        return {
            "connected": bool(credentials.get("access_token") or credentials.get("refresh_token")),
            "email": str(credentials.get("email") or ""),
            "usage_enabled": usage_enabled,
            "message": "" if usage_enabled else "ChatGPT 플랜 사용 권한이 승인되지 않았습니다. 다시 연결하고 플랜 사용에 동의해 주세요.",
        }

    async def sign_in(self) -> None:
        existing = self._read_credentials()
        issued_client_id = str(existing.get("client_id", "")) if existing else ""
        state = secrets.token_urlsafe(32)
        nonce = secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(64)
        challenge = _b64url(hashlib.sha256(verifier.encode("ascii")).digest())

        callback_result: asyncio.Future[dict[str, str]] = asyncio.get_running_loop().create_future()

        async def handle_callback(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
            try:
                header = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=5)
                if len(header) > 16_384:
                    await _send_callback_page(writer, False)
                    return
                request_line = header.split(b"\r\n", 1)[0].decode("ascii", "replace")
                parts = request_line.split(" ")
                if len(parts) < 2 or parts[0] != "GET":
                    await _send_callback_page(writer, False)
                    return
                target = urlsplit(parts[1])
                if target.path != "/auth/callback":
                    await _send_callback_page(writer, False)
                    return
                params = parse_qs(target.query, keep_blank_values=True)
                returned_state = (params.get("state") or [""])[0]
                if not secrets.compare_digest(returned_state, state):
                    await _send_callback_page(writer, False)
                    return
                result = {
                    "code": (params.get("code") or [""])[0],
                    "error": (params.get("error") or [""])[0],
                    "client_id": (params.get("client_id") or [""])[0],
                }
                if not callback_result.done():
                    callback_result.set_result(result)
                await _send_callback_page(writer, True)
            except (asyncio.IncompleteReadError, TimeoutError, ValueError):
                await _send_callback_page(writer, False)
            finally:
                writer.close()
                try:
                    await writer.wait_closed()
                except OSError:
                    pass

        try:
            server = await asyncio.start_server(handle_callback, host="127.0.0.1", port=0, limit=16_384)
        except OSError as exc:
            raise ChatGPTPlanAuthError("로그인 콜백용 로컬 포트를 열지 못했습니다.") from exc

        try:
            port = int(server.sockets[0].getsockname()[1])
            redirect_uri = f"http://127.0.0.1:{port}/auth/callback"
            client_id = issued_client_id or "dynamic_agent_client"
            params = {
                "client_id": client_id,
                "ext_agent_host_id": self._host_id(),
                "response_type": "code",
                "redirect_uri": redirect_uri,
                "scope": "openid profile email offline_access resource.invoke chatgpt.tokens.use.direct",
                "resource": RESOURCE,
                "state": state,
                "nonce": nonce,
                "code_challenge_method": "S256",
                "code_challenge": challenge,
            }
            if issued_client_id:
                if existing and existing.get("id_token"):
                    params["id_token_hint"] = str(existing["id_token"])
                if existing and existing.get("email"):
                    params["login_hint"] = str(existing["email"])
            else:
                params["agent_name_hint"] = "OFFENSIVESOLVER"
            authorization_url = f"{AUTHORIZE_URL}?{urlencode(params)}"
            opened = await asyncio.to_thread(webbrowser.open, authorization_url, 2, True)
            if not opened:
                raise ChatGPTPlanAuthError("기본 브라우저를 열지 못했습니다. 기본 브라우저를 설정한 뒤 다시 시도해 주세요.")
            try:
                callback = await asyncio.wait_for(callback_result, timeout=360)
            except TimeoutError as exc:
                raise ChatGPTPlanAuthError("ChatGPT 로그인 대기 시간이 초과되었습니다. 다시 연결해 주세요.") from exc

            if callback["error"]:
                if callback["error"] == "access_denied":
                    raise ChatGPTPlanAuthError("ChatGPT 플랜 사용 승인이 거부되었습니다. 다시 연결해 플랜 사용 권한에 동의해 주세요.")
                raise ChatGPTPlanAuthError("ChatGPT 로그인이 완료되지 않았습니다. 브라우저에서 승인 상태를 확인해 주세요.")
            code = callback["code"]
            if not code:
                raise ChatGPTPlanAuthError("OAuth 콜백에 승인 코드가 없습니다. 로그인을 다시 시도해 주세요.")

            issued_client_id = callback["client_id"] or issued_client_id
            if not issued_client_id or issued_client_id == "dynamic_agent_client":
                raise ChatGPTPlanAuthError("ChatGPT 등록에서 발급된 client ID를 받지 못했습니다. 다시 연결해 주세요.")
            if existing and callback["client_id"] and callback["client_id"] != existing.get("client_id"):
                raise ChatGPTPlanAuthError("ChatGPT 계정 등록 정보가 달라 연결을 중단했습니다. 같은 계정으로 다시 시도해 주세요.")

            token_data = await self._post_token({
                "grant_type": "authorization_code",
                "client_id": issued_client_id,
                "code": code,
                "code_verifier": verifier,
                "redirect_uri": redirect_uri,
                "resource": RESOURCE,
            })
            scopes = _scope_set(token_data.get("scope"))
            if "chatgpt.tokens.use.direct" not in scopes:
                raise ChatGPTPlanAuthError("ChatGPT 계정 로그인은 됐지만 플랜 사용 권한은 승인되지 않았습니다. 다시 연결해 해당 권한에 동의해 주세요.")
            id_token = str(token_data.get("id_token", ""))
            if not id_token:
                raise ChatGPTPlanAuthError("ChatGPT 응답에 ID 토큰이 없습니다. 로그인을 다시 시도해 주세요.")
            identity = await self._validate_id_token(id_token, issued_client_id, nonce)
            if existing and identity["subject"] != existing.get("subject"):
                raise ChatGPTPlanAuthError("기존과 다른 ChatGPT 계정이 선택되어 연결을 중단했습니다. 다시 시도해 주세요.")
            access_token = str(token_data.get("access_token", ""))
            refresh_token = str(token_data.get("refresh_token", ""))
            if not access_token or not refresh_token:
                raise ChatGPTPlanAuthError("ChatGPT 응답에 갱신 가능한 토큰이 없습니다. offline_access 권한으로 다시 연결해 주세요.")
            now = int(time.time())
            self._write_credentials({
                "client_id": issued_client_id,
                "email": str(identity.get("email") or ""),
                "subject": identity["subject"],
                "issuer": identity["issuer"],
                "id_token": id_token,
                "access_token": access_token,
                "refresh_token": refresh_token,
                "token_type": str(token_data.get("token_type") or "Bearer"),
                "scopes": sorted(scopes),
                "expires_at": now + int(token_data.get("expires_in") or 3600),
                "saved_at": now,
            })
        finally:
            server.close()
            await server.wait_closed()

    async def access_token(self) -> str:
        async with self._refresh_lock:
            credentials = self._read_credentials()
            if not credentials:
                raise ChatGPTPlanAuthError("먼저 연동 설정에서 ChatGPT 플랜을 연결해 주세요.")
            if "chatgpt.tokens.use.direct" not in set(credentials.get("scopes") or []):
                raise ChatGPTPlanAuthError("ChatGPT 플랜 사용 권한이 없습니다. 연동 설정에서 ChatGPT를 다시 연결해 주세요.")
            access_token = str(credentials.get("access_token") or "")
            if access_token and int(credentials.get("expires_at", 0)) > int(time.time()) + 120:
                return access_token
            refresh_token = str(credentials.get("refresh_token") or "")
            client_id = str(credentials.get("client_id") or "")
            if not refresh_token or not client_id:
                raise ChatGPTPlanAuthError("ChatGPT 연결이 만료되었습니다. 연동 설정에서 다시 로그인해 주세요.")
            try:
                refreshed = await self._post_token({
                    "grant_type": "refresh_token",
                    "client_id": client_id,
                    "refresh_token": refresh_token,
                    "resource": RESOURCE,
                })
            except ChatGPTPlanAuthError as exc:
                raise ChatGPTPlanAuthError("ChatGPT 세션을 갱신하지 못했습니다. 연동 설정에서 다시 로그인해 주세요.") from exc
            scopes = _scope_set(refreshed.get("scope")) or set(credentials.get("scopes") or [])
            if "chatgpt.tokens.use.direct" not in scopes:
                raise ChatGPTPlanAuthError("갱신된 ChatGPT 세션에 플랜 사용 권한이 없습니다. 다시 연결해 주세요.")
            new_access = str(refreshed.get("access_token") or "")
            new_refresh = str(refreshed.get("refresh_token") or "")
            if not new_access or not new_refresh:
                raise ChatGPTPlanAuthError("ChatGPT 세션 갱신 응답이 올바르지 않습니다. 다시 연결해 주세요.")
            credentials.update({
                "access_token": new_access,
                "refresh_token": new_refresh,
                "id_token": str(refreshed.get("id_token") or credentials.get("id_token") or ""),
                "scopes": sorted(scopes),
                "expires_at": int(time.time()) + int(refreshed.get("expires_in") or 3600),
                "saved_at": int(time.time()),
            })
            self._write_credentials(credentials)
            return new_access

    async def model_catalog(self) -> list[dict[str, Any]]:
        token = await self.access_token()
        try:
            async with httpx.AsyncClient(timeout=15, follow_redirects=False) as client:
                response = await client.get(MODELS_URL, headers={"Authorization": f"Bearer {token}"})
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            code = _api_error_code(exc.response)
            raise ChatGPTPlanAuthError(f"ChatGPT 계정 모델 목록을 확인하지 못했습니다 (HTTP {exc.response.status_code}{', ' + code if code else ''}).") from exc
        except httpx.HTTPError as exc:
            raise ChatGPTPlanAuthError("api.openai.com에서 ChatGPT 계정 모델 목록을 불러오지 못했습니다.") from exc
        payload = response.json()
        raw_models = payload.get("models") or payload.get("data") or []
        options: list[dict[str, Any]] = []
        for model in raw_models:
            if not isinstance(model, dict):
                continue
            if model.get("visibility") not in (None, "list"):
                continue
            slug = str(model.get("slug") or model.get("id") or "").strip()
            if not slug:
                continue
            modalities = model.get("input_modalities") or model.get("inputModalities") or ["text"]
            options.append({
                "spec": f"codex/{slug}",
                "provider": "codex",
                "model": slug,
                "name": str(model.get("display_name") or model.get("displayName") or slug),
                "description": str(model.get("description") or ""),
                "default": bool(model.get("is_default") or model.get("isDefault")),
                "vision": "image" in modalities,
                "context_window": model.get("context_window") or model.get("contextWindow"),
            })
        return options

    async def _post_token(self, form: dict[str, str]) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(timeout=20, follow_redirects=False) as client:
                response = await client.post(TOKEN_URL, data=form)
        except httpx.HTTPError as exc:
            raise ChatGPTPlanAuthError("ChatGPT OAuth 서버에 연결하지 못했습니다.") from exc
        if not response.is_success:
            code = _api_error_code(response)
            message = "ChatGPT 로그인이 만료되었습니다. 다시 연결해 주세요." if response.status_code == 400 else "ChatGPT OAuth 요청이 실패했습니다."
            raise ChatGPTPlanAuthError(f"{message} (HTTP {response.status_code}{', ' + code if code else ''})")
        try:
            data = response.json()
        except ValueError as exc:
            raise ChatGPTPlanAuthError("ChatGPT OAuth 서버가 올바르지 않은 응답을 반환했습니다.") from exc
        if not isinstance(data, dict):
            raise ChatGPTPlanAuthError("ChatGPT OAuth 응답 형식이 올바르지 않습니다.")
        return data

    async def _validate_id_token(self, token: str, audience: str, nonce: str) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(timeout=10, follow_redirects=False) as client:
                if not self._openid_config:
                    response = await client.get(f"{ISSUER}/.well-known/openid-configuration")
                    response.raise_for_status()
                    metadata = response.json()
                    if metadata.get("issuer") != ISSUER:
                        raise ChatGPTPlanAuthError("ChatGPT ID 토큰 발급자 정보가 예상과 다릅니다.")
                    self._openid_config = metadata
                jwks_uri = str(self._openid_config.get("jwks_uri") or "")
                jwks_url = urlsplit(jwks_uri)
                if jwks_url.scheme != "https" or jwks_url.hostname != "auth.openai.com":
                    raise ChatGPTPlanAuthError("ChatGPT 서명 키 주소가 올바르지 않습니다.")
                response = await client.get(jwks_uri)
                response.raise_for_status()
                jwks = response.json().get("keys", [])
            header = jwt.get_unverified_header(token)
            algorithm = str(header.get("alg") or "")
            if algorithm not in {"RS256", "ES256"}:
                raise ChatGPTPlanAuthError("ChatGPT ID 토큰 서명 알고리즘이 허용되지 않습니다.")
            key_data = next((entry for entry in jwks if entry.get("kid") == header.get("kid")), None)
            if not key_data:
                raise ChatGPTPlanAuthError("ChatGPT ID 토큰 확인용 서명 키를 찾지 못했습니다.")
            key = PyJWK.from_dict(key_data, algorithm=algorithm).key
            claims = jwt.decode(
                token,
                key=key,
                algorithms=[algorithm],
                audience=audience,
                issuer=ISSUER,
                options={"require": ["exp", "iat", "iss", "sub", "aud", "nonce"]},
                leeway=60,
            )
            if not secrets.compare_digest(str(claims.get("nonce") or ""), nonce):
                raise ChatGPTPlanAuthError("ChatGPT 로그인 nonce 확인에 실패했습니다.")
            if not claims.get("sub"):
                raise ChatGPTPlanAuthError("ChatGPT ID 토큰에 계정 식별 정보가 없습니다.")
            return {"subject": str(claims["sub"]), "issuer": str(claims["iss"]), "email": str(claims.get("email") or "")}
        except ChatGPTPlanAuthError:
            raise
        except (httpx.HTTPError, jwt.PyJWTError, ValueError, KeyError, TypeError) as exc:
            raise ChatGPTPlanAuthError("ChatGPT 계정 ID 토큰 검증에 실패했습니다. 다시 연결해 주세요.") from exc


async def _send_callback_page(writer: asyncio.StreamWriter, accepted: bool) -> None:
    title = "승인 정보 전달됨" if accepted else "연결을 확인할 수 없음"
    message = "이 창을 닫고 OFFENSIVESOLVER로 돌아가세요." if accepted else "OFFENSIVESOLVER에서 연결을 다시 시작하세요."
    body = (
        "<!doctype html><html lang='ko'><meta charset='utf-8'>"
        f"<title>{html.escape(title)}</title>"
        "<body style='font:16px system-ui;background:#111113;color:#f4f1f2;padding:40px'>"
        f"<h1>{html.escape(title)}</h1><p>{html.escape(message)}</p></body></html>"
    ).encode("utf-8")
    status = "200 OK" if accepted else "400 Bad Request"
    writer.write(
        f"HTTP/1.1 {status}\r\nContent-Type: text/html; charset=utf-8\r\n".encode("ascii")
        + f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode("ascii")
        + body
    )
    try:
        await writer.drain()
    except OSError:
        pass


def _b64url(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def _scope_set(value: Any) -> set[str]:
    if isinstance(value, str):
        return set(value.split())
    if isinstance(value, list):
        return {str(item) for item in value}
    return set()


def _api_error_code(response: httpx.Response) -> str:
    try:
        payload = response.json()
    except ValueError:
        return ""
    error = payload.get("error", {}) if isinstance(payload, dict) else {}
    if isinstance(error, dict):
        return str(error.get("code") or error.get("type") or "")[:80]
    return str(error)[:80] if error else ""
