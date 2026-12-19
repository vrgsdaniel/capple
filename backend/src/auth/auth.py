from __future__ import annotations

import base64
import hashlib
import json
import time
from weakref import WeakKeyDictionary

from src.errors import InternalServerException, NotFoundException
from src.utils.logger import logger as log
from supabase import AsyncClient
from supabase_auth.errors import AuthApiError
from supabase_auth.types import User

_AUTH_CACHE_TTL_SECONDS = 60.0
_AUTH_CACHE_MAX_SIZE = 2048
_EXPIRY_BUFFER_SECONDS = 5.0

# Scoped per Supabase client so the shared app client caches across requests while
# isolated test clients do not leak state across test cases.
_AUTH_CACHE: WeakKeyDictionary[object, dict[str, tuple[User, float]]] = WeakKeyDictionary()


def _token_cache_key(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _extract_jwt_exp(token: str) -> float | None:
    """Read the numeric `exp` claim from a JWT payload without verifying the signature."""
    parts = token.split(".")
    if len(parts) != 3:
        return None
    payload_b64 = parts[1]
    padding = "=" * (-len(payload_b64) % 4)
    try:
        payload = json.loads(base64.urlsafe_b64decode(payload_b64 + padding))
    except (ValueError, TypeError):
        return None
    exp = payload.get("exp") if isinstance(payload, dict) else None
    return float(exp) if isinstance(exp, (int, float)) else None


def _get_client_cache(client: object) -> dict[str, tuple[User, float]] | None:
    try:
        cache = _AUTH_CACHE.get(client)
        if cache is None:
            cache = {}
            _AUTH_CACHE[client] = cache
        return cache
    except TypeError:
        return None


def _compute_cache_expiry(token: str, now_mono: float, now_wall: float) -> float | None:
    ttl = _AUTH_CACHE_TTL_SECONDS
    exp = _extract_jwt_exp(token)
    if exp is not None:
        remaining = exp - now_wall - _EXPIRY_BUFFER_SECONDS
        if remaining <= 0:
            return None
        ttl = min(ttl, remaining)
    return now_mono + ttl


class Auth:
    def __init__(self, client: AsyncClient, token: str):
        self.client = client
        self.token = token

    async def get_current_user(self) -> User:
        cache = _get_client_cache(self.client)
        cache_key = _token_cache_key(self.token) if cache is not None else None
        now_mono = time.monotonic()

        if cache is not None and cache_key is not None:
            cached = cache.get(cache_key)
            if cached is not None:
                user, expires_at = cached
                if now_mono < expires_at:
                    return user
                cache.pop(cache_key, None)

        try:
            response = await self.client.auth.get_user(self.token)
            if not response.user:
                raise NotFoundException("No user found for the provided token.")

            if cache is not None and cache_key is not None:
                expires_at = _compute_cache_expiry(self.token, time.monotonic(), time.time())
                if expires_at is not None:
                    if len(cache) >= _AUTH_CACHE_MAX_SIZE:
                        expired_keys = [k for k, (_, exp_at) in cache.items() if exp_at <= now_mono]
                        for k in expired_keys:
                            cache.pop(k, None)
                        if len(cache) >= _AUTH_CACHE_MAX_SIZE:
                            cache.pop(next(iter(cache)), None)
                    cache[cache_key] = (response.user, expires_at)

            return response.user
        except NotFoundException:
            log.error("No user found for the provided token.")
            raise
        except AuthApiError:
            log.exception("Invalid or expired token")
            raise NotFoundException("Invalid token")
        except Exception as e:
            log.exception("Failed to fetch user information")
            raise InternalServerException("Failed to fetch user information.") from e
