import base64
import json
import time
from types import SimpleNamespace

import pytest

from src.auth import auth as auth_module
from src.auth.auth import Auth
from src.errors import InternalServerException, NotFoundException


class FakeAuthApiError(Exception):
    pass


class FakeClient:
    def __init__(self, *, user=None, side_effect=None):
        self.auth = self
        self._user = user
        self._side_effect = side_effect
        self.calls = 0

    async def get_user(self, _token):
        self.calls += 1
        if self._side_effect:
            raise self._side_effect
        return SimpleNamespace(user=self._user)


def _make_jwt(exp: float) -> str:
    header = base64.urlsafe_b64encode(b'{"alg":"HS256","typ":"JWT"}').decode().rstrip("=")
    payload = base64.urlsafe_b64encode(json.dumps({"sub": "user-1", "exp": exp}).encode()).decode().rstrip("=")
    return f"{header}.{payload}.sig"


async def test_get_current_user_returns_user():
    fake_user = SimpleNamespace(id="user-1")
    auth = Auth(FakeClient(user=fake_user), "token")

    user = await auth.get_current_user()

    assert user == fake_user


async def test_get_current_user_caches_verified_token_per_client():
    fake_user = SimpleNamespace(id="user-1")
    client = FakeClient(user=fake_user)
    token = _make_jwt(time.time() + 300)

    first = await Auth(client, token).get_current_user()
    second = await Auth(client, token).get_current_user()

    assert first == fake_user
    assert second == fake_user
    assert client.calls == 1


async def test_get_current_user_does_not_cache_near_expiry_jwt():
    fake_user = SimpleNamespace(id="user-1")
    client = FakeClient(user=fake_user)
    token = _make_jwt(time.time() + 2)

    await Auth(client, token).get_current_user()
    await Auth(client, token).get_current_user()

    assert client.calls == 2


async def test_cached_authentication_is_revalidated_after_ttl(monkeypatch):
    clock = SimpleNamespace(monotonic=100.0)
    monkeypatch.setattr(auth_module.time, "monotonic", lambda: clock.monotonic)
    client = FakeClient(user=SimpleNamespace(id="user-1"))

    await Auth(client, "token").get_current_user()
    clock.monotonic += auth_module._AUTH_CACHE_TTL_SECONDS
    await Auth(client, "token").get_current_user()

    assert client.calls == 2


async def test_get_current_user_does_not_share_cache_across_clients():
    first_user = SimpleNamespace(id="user-1")
    second_user = SimpleNamespace(id="user-2")

    assert await Auth(FakeClient(user=first_user), "shared-token").get_current_user() == first_user
    assert await Auth(FakeClient(user=second_user), "shared-token").get_current_user() == second_user


async def test_get_current_user_raises_not_found_when_user_missing():
    auth = Auth(FakeClient(user=None), "token")

    with pytest.raises(NotFoundException, match="No user found"):
        await auth.get_current_user()


async def test_get_current_user_raises_not_found_for_invalid_or_expired_token(monkeypatch):
    monkeypatch.setattr(auth_module, "AuthApiError", FakeAuthApiError)

    auth = Auth(FakeClient(side_effect=FakeAuthApiError("token is expired")), "expired-token")

    with pytest.raises(NotFoundException, match="Invalid token"):
        await auth.get_current_user()


async def test_get_current_user_raises_internal_server_for_unexpected_errors():
    auth = Auth(FakeClient(side_effect=RuntimeError("boom")), "token")

    with pytest.raises(InternalServerException, match="Failed to fetch user information"):
        await auth.get_current_user()
