"""Send the generated payloads and require each response to stay below HTTP 500."""

from __future__ import annotations

import json
from typing import Any

import pytest

from conftest import ApiClient, framework_root


def payload_cases() -> list[dict]:
    directory = framework_root() / "shared-data" / "generated-payloads"
    files = sorted(directory.glob("*.json"))
    if not files:
        pytest.fail("No generated payloads found. Run: python ai-generator/generate_payloads.py")
    return [json.loads(path.read_text(encoding="utf-8")) for path in files]


@pytest.mark.parametrize("case", payload_cases(), ids=lambda case: case["id"])
def test_fuzzed_payload_does_not_crash_the_api(api: ApiClient, case: dict) -> None:
    kwargs: dict[str, Any] = {}
    if case["method"] in {"POST", "PUT", "PATCH"}:
        kwargs["json"] = case["payload"]
    elif case.get("query"):
        kwargs["params"] = case["query"]
    response = api.request(case["method"], case["path"], **kwargs)
    assert response.status_code < 500, (
        f"{case['id']} caused a server error at {case['method']} {case['path']}"
    )
