"""Load the shared target configuration and attach HTTP exchanges to failures."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import BaseModel

SECRET_PATTERN = re.compile(
    r'(?i)("(?:accessToken|refreshToken|password|token)"\s*:\s*")([^"]*)(")'
)


class AuthSettings(BaseModel):
    loginPath: str
    username: str
    password: str
    expiresInMins: int


class TargetEnvironment(BaseModel):
    name: str
    baseUrl: str
    auth: AuthSettings
    resources: dict[str, str]
    requestTimeoutMs: int


class ApiClient:
    """Small HTTPX wrapper that remembers the last call for the failure hook."""

    def __init__(self, environment: TargetEnvironment) -> None:
        self.environment = environment
        self.last_exchange = ""
        self._client = httpx.Client(
            base_url=environment.baseUrl.rstrip("/"),
            timeout=environment.requestTimeoutMs / 1000,
            headers={"Accept": "application/json"},
        )

    def request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        response = self._client.request(method, path, **kwargs)
        self.last_exchange = render_exchange(method, path, kwargs, response)
        return response

    def close(self) -> None:
        self._client.close()


def framework_root() -> Path:
    current = Path(__file__).resolve()
    for parent in current.parents:
        if (parent / "specs" / "environments.json").exists():
            return parent
    raise FileNotFoundError("Unable to locate specs/environments.json")


def load_environment() -> TargetEnvironment:
    document = json.loads((framework_root() / "specs" / "environments.json").read_text(encoding="utf-8"))
    selected = os.environ.get("API_ENV") or document["activeEnvironment"]
    try:
        raw = document["environments"][selected]
    except KeyError as exc:
        raise KeyError(f"Environment '{selected}' is not defined in specs/environments.json") from exc
    if os.environ.get("API_BASE_URL"):
        raw["baseUrl"] = os.environ["API_BASE_URL"]
    auth = raw.setdefault("auth", {})
    if os.environ.get("API_USERNAME"):
        auth["username"] = os.environ["API_USERNAME"]
    if os.environ.get("API_PASSWORD"):
        auth["password"] = os.environ["API_PASSWORD"]
    return TargetEnvironment.model_validate(raw)


def render_exchange(method: str, path: str, kwargs: dict[str, Any], response: httpx.Response) -> str:
    payload = kwargs.get("json", kwargs.get("params", ""))
    rendered = json.dumps(payload, default=str) if not isinstance(payload, str) else payload
    body = response.text[:2000]
    return (
        f"{method.upper()} {response.request.url}\n"
        f"request_body: {redact(rendered)}\n"
        f"status: {response.status_code}\n"
        f"response_body: {redact(body)}"
    )


def redact(value: str) -> str:
    return SECRET_PATTERN.sub(r"\1[redacted]\3", value)


@pytest.fixture(scope="session")
def environment() -> TargetEnvironment:
    return load_environment()


@pytest.fixture
def api(environment: TargetEnvironment, request: pytest.FixtureRequest) -> Any:
    client = ApiClient(environment)
    request.node.api_client = client
    yield client
    client.close()


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo[None]) -> Any:
    outcome = yield
    report = outcome.get_result()
    client = getattr(item, "api_client", None)
    if report.when != "call" or not report.failed or client is None or not client.last_exchange:
        return
    report.longrepr = f"{report.longrepr}\n\n----- HTTP exchange -----\n{client.last_exchange}"
