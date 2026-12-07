"""Build negative and fuzz payloads from the shared OpenAPI document.

When OPENAI_API_KEY is set, the script asks an OpenAI-compatible chat model for
extra cases. Any model error, or a missing key, still leaves the deterministic
offline cases on disk so the suites can run.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

import httpx
import yaml

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SPEC = ROOT / "specs" / "openapi.yaml"
DEFAULT_ENV = ROOT / "specs" / "environments.json"
DEFAULT_OUT = ROOT / "shared-data" / "generated-payloads"
PROMPT_PATH = Path(__file__).resolve().parent / "prompts" / "security_fuzzing.txt"

REJECTED = [400, 401, 403, 415, 422]
SQLI_STRINGS = ("' OR '1'='1", "admin'--", "1; DROP TABLE users")
XSS_STRINGS = ("<script>alert(1)</script>", '"><img src=x onerror=alert(1)>')
TRAVERSAL_STRINGS = ("../../../../etc/passwd", "..\\..\\windows\\win.ini")
ID_PATTERN = re.compile(r"[^a-z0-9]+")


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate API fuzz payloads from OpenAPI")
    parser.add_argument("--spec", type=Path, default=DEFAULT_SPEC)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--operation", default="", help="Only generate for this path, for example /auth/login")
    args = parser.parse_args()

    spec = yaml.safe_load(args.spec.read_text(encoding="utf-8"))
    operations = json_operations(spec)
    if args.operation:
        operations = [item for item in operations if item["path"] == args.operation]
    if not operations:
        print("No JSON request bodies matched the OpenAPI document.", file=sys.stderr)
        return 1

    blocked_secrets = published_credentials(DEFAULT_ENV)
    cases = [case for operation in operations for case in offline_cases(operation)]
    mode = "offline"
    if os.environ.get("OPENAI_API_KEY"):
        try:
            generated = request_llm_cases(spec, operations)
            cases.extend(generated)
            mode = "llm+offline"
        except Exception as exc:
            print(f"LLM generation failed ({exc}). Wrote the offline payloads instead.", file=sys.stderr)
            mode = "offline-fallback"

    safe_cases = []
    seen: set[str] = set()
    for case in cases:
        cleaned = scrub_case(case, blocked_secrets)
        if cleaned is None:
            continue
        case_id = unique_id(str(cleaned["id"]), seen)
        cleaned["id"] = case_id
        seen.add(case_id)
        safe_cases.append(cleaned)

    args.out.mkdir(parents=True, exist_ok=True)
    for existing in args.out.glob("*.json"):
        existing.unlink()
    for case in safe_cases:
        destination = args.out / f"{case['id']}.json"
        destination.write_text(json.dumps(case, indent=2) + "\n", encoding="utf-8")

    print(f"Wrote {len(safe_cases)} payload file(s) to {args.out} ({mode}).")
    return 0


def json_operations(spec: dict[str, Any]) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for path, methods in (spec.get("paths") or {}).items():
        if not isinstance(methods, dict):
            continue
        for method, operation in methods.items():
            if method.lower() not in {"post", "put", "patch"} or not isinstance(operation, dict):
                continue
            schema = request_schema(spec, operation)
            if schema is None:
                continue
            found.append(
                {
                    "method": method.upper(),
                    "path": path,
                    "operation_id": operation.get("operationId") or slug(f"{method}-{path}"),
                    "schema": schema,
                }
            )
    return found


def request_schema(spec: dict[str, Any], operation: dict[str, Any]) -> dict[str, Any] | None:
    content = (operation.get("requestBody") or {}).get("content") or {}
    media = content.get("application/json")
    if not isinstance(media, dict) or "schema" not in media:
        return None
    resolved = resolve_ref(spec, media["schema"])
    return resolved if isinstance(resolved, dict) else None


def resolve_ref(spec: dict[str, Any], node: Any) -> Any:
    seen: set[str] = set()
    while isinstance(node, dict) and "$ref" in node:
        ref = str(node["$ref"])
        if ref in seen or not ref.startswith("#/"):
            break
        seen.add(ref)
        current: Any = spec
        for part in ref[2:].split("/"):
            current = current[part]
        node = current
    return node


def offline_cases(operation: dict[str, Any]) -> list[dict[str, Any]]:
    schema = operation["schema"]
    properties: dict[str, Any] = schema.get("properties") or {}
    required = [name for name in schema.get("required") or [] if name in properties]
    string_fields = [name for name, field in properties.items() if (field or {}).get("type") == "string"]
    baseline = baseline_payload(properties)
    cases: list[dict[str, Any]] = []

    target_field = string_fields[0] if string_fields else (required[0] if required else None)
    if target_field:
        samples = (
            [("sqli", value) for value in SQLI_STRINGS]
            + [("xss", value) for value in XSS_STRINGS]
            + [("boundary", value) for value in TRAVERSAL_STRINGS]
        )
        for category, value in samples:
            payload = dict(baseline)
            payload[target_field] = value
            cases.append(make_case(operation, category, f"{category} in {target_field}", payload))

        payload = dict(baseline)
        payload[target_field] = "x" * 2048
        cases.append(make_case(operation, "boundary", f"oversized {target_field}", payload))

        payload = dict(baseline)
        payload[target_field] = "   "
        cases.append(make_case(operation, "boundary", f"whitespace {target_field}", payload))

        payload = dict(baseline)
        payload[target_field] = ""
        cases.append(make_case(operation, "boundary", f"empty {target_field}", payload))

    for name, field in properties.items():
        for category, value in mismatch_values(name, field if isinstance(field, dict) else {}):
            if category == "null" and name not in required:
                continue
            payload = dict(baseline)
            payload[name] = value
            label = f"{name} as {json_kind(value)}"
            cases.append(make_case(operation, category, label, payload))

    for name in required:
        payload = dict(baseline)
        payload.pop(name, None)
        cases.append(make_case(operation, "missing-field", f"missing {name}", payload))

    extra = dict(baseline)
    extra["unexpectedField"] = "<script>alert(1)</script>"
    cases.append(make_case(operation, "unexpected-field", "unexpected field", extra))
    return cases


def mismatch_values(name: str, field: dict[str, Any]) -> list[tuple[str, Any]]:
    """Wrong JSON types for a field.

    DummyJSON answers a non-numeric expiresInMins with HTTP 500, so that
    optional field is only sent as a boolean or null. Other integers still
    receive a string.
    """
    field_type = field.get("type")
    if field_type == "string":
        return [
            ("type-mismatch", 1),
            ("type-mismatch", ["bad"]),
            ("type-mismatch", {"nested": True}),
            ("null", None),
        ]
    if field_type in {"integer", "number"}:
        values: list[tuple[str, Any]] = [("type-mismatch", True), ("null", None)]
        if name != "expiresInMins":
            values.insert(0, ("type-mismatch", "not-a-number"))
        return values
    if field_type == "array":
        return [
            ("type-mismatch", "bad"),
            ("type-mismatch", 1),
            ("type-mismatch", {"nested": True}),
            ("null", None),
        ]
    return [("null", None)]


def baseline_payload(properties: dict[str, Any]) -> dict[str, Any]:
    payload: dict[str, Any] = {}
    for name, field in properties.items():
        field_type = (field or {}).get("type")
        if name == "password":
            payload[name] = "invalid-password"
        elif name == "username":
            payload[name] = "not-a-user"
        elif field_type == "string":
            payload[name] = "sample"
        elif field_type == "integer":
            payload[name] = 1
        elif field_type == "number":
            payload[name] = 1
        elif field_type == "boolean":
            payload[name] = False
        elif field_type == "array":
            payload[name] = []
    return payload


def make_case(operation: dict[str, Any], category: str, title: str, payload: dict[str, Any]) -> dict[str, Any]:
    slug_source = f"{operation['operation_id']}-{category}-{title}"
    return {
        "id": slug(slug_source),
        "category": category,
        "title": title,
        "method": operation["method"],
        "path": operation["path"],
        "payload": payload,
        "expect": {"rejected": True, "statusCodes": REJECTED},
        "source": "offline",
    }


def request_llm_cases(spec: dict[str, Any], operations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    system_prompt = PROMPT_PATH.read_text(encoding="utf-8")
    user_prompt = json.dumps(
        {
            "openapi": {
                "paths": {
                    item["path"]: {item["method"].lower(): {"schema": item["schema"]}}
                    for item in operations
                }
            },
            "title": spec.get("info", {}).get("title", ""),
        },
        indent=2,
    )
    content = chat_completion(system_prompt, user_prompt)
    parsed = parse_model_json(content)
    raw_cases = parsed.get("cases") if isinstance(parsed, dict) else None
    if not isinstance(raw_cases, list):
        raise ValueError("model response did not contain a cases array")

    allowed = {(item["method"], item["path"]) for item in operations}
    accepted: list[dict[str, Any]] = []
    for raw in raw_cases:
        if not isinstance(raw, dict) or not isinstance(raw.get("payload"), dict):
            continue
        method = str(raw.get("method", "POST")).upper()
        path = str(raw.get("path", ""))
        if (method, path) not in allowed:
            continue
        case_id = slug(str(raw.get("id") or f"llm-{path}-{len(accepted)}"))
        if not case_id.startswith("llm-"):
            case_id = f"llm-{case_id}"
        accepted.append(
            {
                "id": case_id,
                "category": str(raw.get("category") or "boundary"),
                "title": str(raw.get("title") or "model generated invalid payload"),
                "method": method,
                "path": path,
                "payload": raw["payload"],
                "expect": {"rejected": True, "statusCodes": REJECTED},
                "source": "llm",
            }
        )
    if not accepted:
        raise ValueError("model response contained no usable cases")
    return accepted


def chat_completion(system_prompt: str, user_prompt: str) -> str:
    api_key = os.environ["OPENAI_API_KEY"]
    base_url = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    model = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
    response = httpx.post(
        f"{base_url}/chat/completions",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json={
            "model": model,
            "temperature": 0,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        },
        timeout=60.0,
    )
    response.raise_for_status()
    body = response.json()
    return str(body["choices"][0]["message"]["content"])


def parse_model_json(content: str) -> Any:
    text = content.strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)\s*```", text, flags=re.DOTALL)
    if fenced:
        text = fenced.group(1).strip()
    return json.loads(text)


def published_credentials(path: Path) -> set[tuple[str, str]]:
    if not path.exists():
        return set()
    document = json.loads(path.read_text(encoding="utf-8"))
    pairs: set[tuple[str, str]] = set()
    for environment in (document.get("environments") or {}).values():
        auth = environment.get("auth") or {}
        username = auth.get("username")
        password = auth.get("password")
        if isinstance(username, str) and isinstance(password, str):
            pairs.add((username, password))
    return pairs


def scrub_case(case: dict[str, Any], blocked: set[tuple[str, str]]) -> dict[str, Any] | None:
    payload = case.get("payload")
    if not isinstance(payload, dict):
        return None
    username = payload.get("username")
    password = payload.get("password")
    if isinstance(username, str) and isinstance(password, str) and (username, password) in blocked:
        payload = dict(payload)
        payload["password"] = "invalid-password"
        case = dict(case)
        case["payload"] = payload
    return case


def unique_id(value: str, seen: set[str]) -> str:
    base = slug(value) or "payload"
    candidate = base
    index = 2
    while candidate in seen:
        candidate = f"{base}-{index}"
        index += 1
    return candidate


def slug(value: str) -> str:
    lowered = value.lower().replace("_", "-")
    cleaned = ID_PATTERN.sub("-", lowered).strip("-")
    return re.sub(r"-{2,}", "-", cleaned)[:80].strip("-")


def json_kind(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    if isinstance(value, (int, float)):
        return "number"
    return "string"


if __name__ == "__main__":
    raise SystemExit(main())
