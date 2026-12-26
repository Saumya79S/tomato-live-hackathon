from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from cryptography.hazmat.primitives.asymmetric import ec

from app.core import security
from app.core.config import settings


def test_supabase_access_token_uses_server_managed_role(monkeypatch):
    claims = {
        "sub": "user-1",
        "iss": "https://project.supabase.co/auth/v1",
        "aud": "authenticated",
        "app_metadata": {"tomato_role": "customer"},
        "user_metadata": {"tomato_role": "admin"},
    }

    class FakeJwksClient:
        def get_signing_key_from_jwt(self, token):
            assert token == "supabase-token"
            return type("SigningKey", (), {"key": "public-key"})()

    monkeypatch.setattr(settings, "supabase_url", "https://project.supabase.co")
    monkeypatch.setattr(security, "_jwks_client", lambda _: FakeJwksClient())
    monkeypatch.setattr(security.jwt, "decode", lambda *_args, **_kwargs: claims)

    assert security.decode_access_token("supabase-token") == {
        "id": "user-1",
        "role": "customer",
    }


def test_supabase_user_metadata_cannot_assign_application_role(monkeypatch):
    claims = {
        "sub": "user-1",
        "user_metadata": {"tomato_role": "admin"},
    }

    class FakeJwksClient:
        def get_signing_key_from_jwt(self, _token):
            return type("SigningKey", (), {"key": "public-key"})()

    monkeypatch.setattr(settings, "supabase_url", "https://project.supabase.co")
    monkeypatch.setattr(security, "_jwks_client", lambda _: FakeJwksClient())
    monkeypatch.setattr(security.jwt, "decode", lambda *_args, **_kwargs: claims)

    with pytest.raises(HTTPException) as error:
        security.decode_access_token("supabase-token")
    assert error.value.status_code == 403


def test_supabase_es256_access_token_verifies_with_jwks_key(monkeypatch):
    private_key = ec.generate_private_key(ec.SECP256R1())
    claims = {
        "sub": "user-1",
        "iss": "https://project.supabase.co/auth/v1",
        "aud": "authenticated",
        "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
        "app_metadata": {"tomato_role": "customer"},
    }
    token = security.jwt.encode(claims, private_key, algorithm="ES256")

    class FakeJwksClient:
        def get_signing_key_from_jwt(self, _token):
            return type("SigningKey", (), {"key": private_key.public_key()})()

    monkeypatch.setattr(settings, "supabase_url", "https://project.supabase.co")
    monkeypatch.setattr(security, "_jwks_client", lambda _: FakeJwksClient())

    assert security.decode_access_token(token) == {
        "id": "user-1",
        "role": "customer",
    }
