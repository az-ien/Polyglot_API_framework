"""Load the shared OpenAPI document and scenario file."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import requests
import yaml

from conftest import ApiClient, TargetEnvironment


def framework_root() -> Path:
    current = Path(__file__).resolve()
    for parent in current.parents:
        if (parent / "specs" / "environments.json").exists():
            return parent
    raise FileNotFoundError("Unable to locate specs/environments.json")


class ContractCatalog:
    def __init__(self, spec: dict[str, Any], scenarios: dict[str, Any]) -> None:
        self.spec = spec
        self.scenarios = scenarios
        self.operations = index_operations(spec)

    @classmethod
    def load(cls) -> "ContractCatalog":
        root = framework_root()
        spec = yaml.safe_load((root / "specs" / "openapi.yaml").read_text(encoding="utf-8"))
        scenarios = yaml.safe_load((root / "specs" / "scenarios.yaml").read_text(encoding="utf-8"))
        return cls(spec, scenarios)

    def operation(self, operation_id: str) -> dict[str, str]:
        try:
            return self.operations[operation_id]
        except KeyError as exc:
            raise KeyError(f"OpenAPI operationId '{operation_id}' was not found") from exc

    def run_login(self, environment: TargetEnvironment) -> None:
        login = self.scenarios["login"]
        operation = self.operation(login["operationId"])
        response = requests.request(
            operation["method"],
            environment.baseUrl.rstrip("/") + operation["path"],
            params=credentials(self.spec, operation, environment),
            timeout=environment.requestTimeoutMs / 1000,
        )
        success = login["success"]
        assert response.status_code == success["status"], response.text
        if "bodyContains" in success:
            assert success["bodyContains"].lower() in response.text.lower()

    def run_smoke(self, api: ApiClient) -> None:
        saved: dict[str, Any] = {}
        for step in self.scenarios["smoke"]:
            operation = self.operation(step["operationId"])
            path_params = substitute(step.get("path") or {}, saved)
            query = substitute(step.get("query") or {}, saved)
            body = substitute(step.get("body"), saved) if "body" in step else None
            response = api.request(
                operation["method"],
                apply_path(operation["path"], path_params),
                params=query,
                json=body,
            )
            expectation = step["expect"]
            assert response.status_code == expectation["status"], f"{step['id']} returned {response.status_code}"
            if "bodyContains" in expectation:
                assert expectation["bodyContains"].lower() in response.text.lower()
                continue
            parsed = response.json()
            assert_shape(expectation, parsed, saved)
            for name, expression in (step.get("save") or {}).items():
                saved[name] = read_path(parsed, expression)


def index_operations(spec: dict[str, Any]) -> dict[str, dict[str, str]]:
    found: dict[str, dict[str, str]] = {}
    for template, methods in (spec.get("paths") or {}).items():
        for method, operation in methods.items():
            if isinstance(operation, dict) and operation.get("operationId"):
                found[str(operation["operationId"])] = {
                    "operationId": str(operation["operationId"]),
                    "method": method.upper(),
                    "path": template,
                }
    return found


def credentials(spec: dict[str, Any], operation: dict[str, str], environment: TargetEnvironment) -> dict[str, str]:
    parameters = spec["paths"][operation["path"]][operation["method"].lower()].get("parameters") or []
    names = {parameter["name"] for parameter in parameters if parameter.get("in") == "query"}
    query: dict[str, str] = {}
    if "username" in names:
        query["username"] = environment.auth.username
    if "password" in names:
        query["password"] = environment.auth.password
    return query


def substitute(value: Any, saved: dict[str, Any]) -> Any:
    if isinstance(value, str):
        exact = re.fullmatch(r"\{\{\s*([\w.]+)\s*\}\}", value)
        if exact:
            return saved[exact.group(1)]
        return re.sub(r"\{\{\s*([\w.]+)\s*\}\}", lambda match: str(saved[match.group(1)]), value)
    if isinstance(value, list):
        return [substitute(item, saved) for item in value]
    if isinstance(value, dict):
        return {key: substitute(item, saved) for key, item in value.items()}
    return value


def read_path(body: Any, expression: str) -> Any:
    current = body
    for part in expression.replace("[", ".").replace("]", "").split("."):
        if not part:
            continue
        current = current[int(part)] if isinstance(current, list) else current[part]
    return current


def apply_path(template: str, path_params: dict[str, Any]) -> str:
    resolved = template
    for key, value in path_params.items():
        resolved = resolved.replace("{" + key + "}", str(value))
    return resolved


def assert_shape(expectation: dict[str, Any], parsed: Any, saved: dict[str, Any]) -> None:
    if expectation.get("kind") == "array":
        assert isinstance(parsed, list)
        assert len(parsed) >= int(expectation.get("minItems", 1))
        for field in expectation.get("itemsRequired") or []:
            assert field in parsed[0]
    if expectation.get("kind") == "object":
        assert isinstance(parsed, dict)
        for field in expectation.get("required") or []:
            assert field in parsed
        for field, value in (substitute(expectation.get("equals") or {}, saved)).items():
            assert str(parsed[field]) == str(value)


def provider_name() -> str:
    return str(ContractCatalog.load().scenarios["provider"])
