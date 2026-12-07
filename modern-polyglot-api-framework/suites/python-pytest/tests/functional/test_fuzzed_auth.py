"""Run the shared fuzz corpus against DummyJSON authentication."""

from __future__ import annotations

import json
from typing import Any

import pytest
import requests
from pydantic import BaseModel, ConfigDict

from conftest import ApiClient, TargetEnvironment, framework_root


class LoginSuccess(BaseModel):
    model_config = ConfigDict(extra="allow")

    accessToken: str
    refreshToken: str
    id: int
    username: str
    email: str


def payload_cases() -> list[dict]:
    directory = framework_root() / "shared-data" / "generated-payloads"
    files = sorted(directory.glob("*.json"))
    if not files:
        pytest.fail("No generated payloads found. Run: python ai-generator/generate_payloads.py")
    return [json.loads(path.read_text(encoding="utf-8")) for path in files]


def response_object(response: Any) -> dict:
    content = getattr(response, "content", b"")
    if not content:
        return {}
    try:
        parsed = response.json()
    except (json.JSONDecodeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def test_known_user_can_login(environment: TargetEnvironment) -> None:
    response = requests.post(
        environment.baseUrl.rstrip("/") + environment.auth.loginPath,
        json={
            "username": environment.auth.username,
            "password": environment.auth.password,
            "expiresInMins": environment.auth.expiresInMins,
        },
        timeout=environment.requestTimeoutMs / 1000,
    )
    assert response.status_code == 200, response.text
    session = LoginSuccess.model_validate(response.json())
    assert session.username == environment.auth.username
    assert len(session.accessToken) > 20


@pytest.mark.parametrize("case", payload_cases(), ids=lambda case: case["id"])
def test_fuzzed_auth_payload_is_rejected(api: ApiClient, case: dict) -> None:
    response = api.request(case["method"], case["path"], json=case["payload"])
    body = response_object(response)

    if case["path"] == "/auth/login":
        allowed = case["expect"]["statusCodes"]
        assert response.status_code in allowed, (
            f"{case['id']} ({case['category']}) returned {response.status_code}, expected one of {allowed}"
        )
        assert "accessToken" not in body, f"{case['id']} issued a token for an invalid login"
        return

    assert response.status_code < 500, (
        f"{case['id']} caused a server error at {case['method']} {case['path']}"
    )
