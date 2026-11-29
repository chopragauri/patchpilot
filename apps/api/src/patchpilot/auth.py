from __future__ import annotations

from dataclasses import dataclass

import jwt

from patchpilot.config import Settings

DEV_ISSUER = "patchpilot-dev"


class AuthError(Exception):
    pass


@dataclass(frozen=True)
class Principal:
    github_user_id: str
    github_login: str
    subject: str


def issue_dev_token(settings: Settings, github_user_id: str, github_login: str) -> str:
    if not settings.dev_auth_allowed():
        raise AuthError("dev tokens are disabled")
    payload = {
        "iss": DEV_ISSUER,
        "sub": f"dev:{github_user_id}",
        "github_user_id": github_user_id,
        "github_login": github_login,
    }
    token = jwt.encode(payload, settings.dev_auth_secret, algorithm="HS256")
    return token if isinstance(token, str) else token.decode()


def principal_from_token(token: str, settings: Settings) -> Principal:
    try:
        unverified = jwt.decode(token, options={"verify_signature": False})
    except jwt.PyJWTError as exc:
        raise AuthError("invalid token") from exc
    issuer = str(unverified.get("iss", ""))
    if issuer == DEV_ISSUER:
        if settings.environment == "production":
            raise AuthError("dev tokens are disabled")
        claims = jwt.decode(token, settings.dev_auth_secret, algorithms=["HS256"], issuer=DEV_ISSUER)
        return Principal(
            github_user_id=str(claims["github_user_id"]),
            github_login=str(claims.get("github_login", "")),
            subject=str(claims["sub"]),
        )
    if settings.environment != "production":
        raise AuthError("unsupported token")
    if not settings.supabase_url:
        raise AuthError("supabase is not configured")
    jwks_url = settings.supabase_url.rstrip("/") + "/auth/v1/.well-known/jwks.json"
    signing_key = jwt.PyJWKClient(jwks_url).get_signing_key_from_jwt(token)
    claims = jwt.decode(
        token,
        signing_key.key,
        algorithms=["RS256", "ES256"],
        audience=settings.supabase_jwt_aud,
        options={"require": ["sub", "exp"]},
    )
    user_id = str(claims.get("github_user_id") or claims.get("user_metadata", {}).get("provider_id") or "")
    if not user_id:
        raise AuthError("token has no GitHub user")
    return Principal(
        github_user_id=user_id,
        github_login=str(claims.get("user_metadata", {}).get("user_name", "")),
        subject=str(claims["sub"]),
    )
