"""Who is calling, and what may they do?

1. Authentication: current_user() checks the token. Bad token -> 401
2. RBAC:           allow_roles() checks the user's role. Wrong role -> 403
"""

import os

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

ISSUER = os.environ["KEYCLOAK_ISSUER"]
keycloak_keys = jwt.PyJWKClient(os.environ["KEYCLOAK_KEYS_URL"])  # Keycloak's public keys
read_bearer_token = HTTPBearer(auto_error=False)


def current_user(credentials: HTTPAuthorizationCredentials | None = Depends(read_bearer_token)) -> dict:
    """Authentication: is this token real, made by our Keycloak, and made for this API?"""
    if credentials is None:
        raise HTTPException(401, "Please sign in: no token was sent.")
    token = credentials.credentials
    try:
        return jwt.decode(
            token,
            keycloak_keys.get_signing_key_from_jwt(token).key,
            algorithms=["RS256"],
            issuer=ISSUER,
            audience="orders-api",
            options={"require": ["exp", "sub"]},
        )
    except jwt.PyJWKClientConnectionError:
        raise HTTPException(503, "The login server is not available. Try again soon.")
    except jwt.PyJWTError:
        raise HTTPException(401, "Please sign in: this token is not valid here.")


def allow_roles(*allowed: str):
    """RBAC: does this user have one of the allowed roles?"""

    def check(user: dict = Depends(current_user)) -> dict:
        roles = user.get("realm_access", {}).get("roles", [])
        if not set(roles) & set(allowed):
            raise HTTPException(403, f"Your role may not do this. Allowed: {', '.join(allowed)}.")
        return user

    return check
