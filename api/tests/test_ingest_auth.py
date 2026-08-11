"""Tests for story #35: ingest auth, body size limit, and rate limit."""

import logging
import os
from unittest.mock import AsyncMock, patch

import pytest

# Must be set before any app module import because settings = Settings() runs at import time.
_TEST_TOKEN = "test-secret-token-for-unit-testing-32c"
os.environ["INGEST_TOKEN"] = _TEST_TOKEN
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://user:pass@localhost/testdb")

from fastapi.testclient import TestClient  # noqa: E402
from pydantic import ValidationError  # noqa: E402

from app.config import Settings  # noqa: E402
from app.db.deps import get_db  # noqa: E402
from app.main import app  # noqa: E402

# ── minimal valid InferenceEvent payload ──────────────────────────────────────

_EVENT = {
    "event_id": "550e8400-e29b-41d4-a716-446655440000",
    "conversation_id": "550e8400-e29b-41d4-a716-446655440001",
    "message_id": "550e8400-e29b-41d4-a716-446655440002",
    "provider": "anthropic",
    "model": "claude-opus-4-8",
    "status": "success",
    "started_at": "2026-08-11T10:00:00Z",
    "ended_at": "2026-08-11T10:00:01Z",
    "latency_ms": 1000,
    "input_preview": "Hello",
    "output_preview": "World",
    "sdk_version": "1.0.0",
}

_AUTH = {"Authorization": f"Bearer {_TEST_TOKEN}"}


# ── helpers ───────────────────────────────────────────────────────────────────


async def _mock_db():
    yield AsyncMock()


def _redis(count: int = 1) -> AsyncMock:
    r = AsyncMock()
    r.incr = AsyncMock(return_value=count)
    r.expire = AsyncMock(return_value=True)
    return r


def _client(count: int = 1) -> TestClient:
    """Return a TestClient with mocked Redis and DB. Lifespan is not triggered."""
    app.state.redis = _redis(count)
    app.dependency_overrides[get_db] = _mock_db
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def _cleanup():
    yield
    app.dependency_overrides.clear()


# ── Config guard ──────────────────────────────────────────────────────────────


def test_settings_missing_token(monkeypatch):
    monkeypatch.delenv("INGEST_TOKEN", raising=False)
    with pytest.raises(ValidationError):
        Settings()


def test_settings_empty_token(monkeypatch):
    monkeypatch.setenv("INGEST_TOKEN", "")
    with pytest.raises(ValidationError):
        Settings()


def test_settings_whitespace_token(monkeypatch):
    monkeypatch.setenv("INGEST_TOKEN", "   ")
    with pytest.raises(ValidationError):
        Settings()


# ── Auth behaviour ────────────────────────────────────────────────────────────


def test_missing_auth_returns_401():
    with patch("app.routes.ingest.logs_repo.upsert_inference_log", new_callable=AsyncMock) as mock:
        resp = _client().post("/ingest", json=_EVENT)
    assert resp.status_code == 401
    assert resp.json() == {"detail": "Unauthorized"}
    mock.assert_not_called()


def test_wrong_scheme_returns_401():
    with patch("app.routes.ingest.logs_repo.upsert_inference_log", new_callable=AsyncMock) as mock:
        resp = _client().post("/ingest", json=_EVENT, headers={"Authorization": f"Token {_TEST_TOKEN}"})
    assert resp.status_code == 401
    mock.assert_not_called()


def test_wrong_token_returns_401():
    with patch("app.routes.ingest.logs_repo.upsert_inference_log", new_callable=AsyncMock) as mock:
        resp = _client().post("/ingest", json=_EVENT, headers={"Authorization": "Bearer wrongtoken"})
    assert resp.status_code == 401
    assert resp.json() == {"detail": "Unauthorized"}
    mock.assert_not_called()


def test_correct_token_returns_204():
    with patch("app.routes.ingest.logs_repo.upsert_inference_log", new_callable=AsyncMock) as mock:
        resp = _client().post("/ingest", json=_EVENT, headers=_AUTH)
    assert resp.status_code == 204
    mock.assert_called_once()


def test_prefix_match_rejected():
    """verify_ingest_token must not accept a token that is merely a prefix of the real token."""
    short = _TEST_TOKEN[: len(_TEST_TOKEN) // 2]
    with patch("app.routes.ingest.logs_repo.upsert_inference_log", new_callable=AsyncMock) as mock:
        resp = _client().post("/ingest", json=_EVENT, headers={"Authorization": f"Bearer {short}"})
    assert resp.status_code == 401
    mock.assert_not_called()


# ── Logging guardrail ─────────────────────────────────────────────────────────


def test_token_not_logged_on_auth_failure(caplog):
    with caplog.at_level(logging.WARNING, logger="app.security"):
        with patch("app.routes.ingest.logs_repo.upsert_inference_log", new_callable=AsyncMock):
            _client().post(
                "/ingest",
                json=_EVENT,
                headers={"Authorization": f"Bearer {_TEST_TOKEN[:8]}wrongsuffix"},
            )
    for record in caplog.records:
        msg = record.getMessage()
        assert _TEST_TOKEN not in msg, f"token found in log: {msg!r}"
        assert _TEST_TOKEN[:8] not in msg, f"token prefix found in log: {msg!r}"


# ── Body size ─────────────────────────────────────────────────────────────────


def test_body_at_limit_passes():
    with patch("app.routes.ingest.logs_repo.upsert_inference_log", new_callable=AsyncMock):
        resp = _client().post(
            "/ingest",
            json=_EVENT,
            headers={**_AUTH, "Content-Length": "65536"},
        )
    assert resp.status_code == 204


def test_body_over_limit_rejected():
    resp = _client().post(
        "/ingest",
        json=_EVENT,
        headers={**_AUTH, "Content-Length": "65537"},
    )
    assert resp.status_code == 413
    assert resp.json() == {"detail": "Request body too large"}


# ── Rate limit ────────────────────────────────────────────────────────────────


def test_within_rate_limit_passes():
    with patch("app.routes.ingest.logs_repo.upsert_inference_log", new_callable=AsyncMock):
        resp = _client(count=60).post("/ingest", json=_EVENT, headers=_AUTH)
    assert resp.status_code == 204


def test_rate_limit_exceeded_returns_429():
    resp = _client(count=61).post("/ingest", json=_EVENT, headers=_AUTH)
    assert resp.status_code == 429
    assert resp.json() == {"detail": "Too many requests"}
    assert resp.headers.get("Retry-After") == "60"


def test_rate_limit_redis_failure_allows_request():
    """Redis error must not block legitimate traffic."""
    broken_redis = AsyncMock()
    broken_redis.incr = AsyncMock(side_effect=ConnectionError("redis down"))
    app.state.redis = broken_redis
    app.dependency_overrides[get_db] = _mock_db
    with patch("app.routes.ingest.logs_repo.upsert_inference_log", new_callable=AsyncMock):
        resp = TestClient(app, raise_server_exceptions=False).post(
            "/ingest", json=_EVENT, headers=_AUTH
        )
    assert resp.status_code == 204
