"""Replay the Playwright consumer pact against the live provider named in the scenario file."""

from __future__ import annotations

import json
import os
from urllib.parse import urlsplit

import pytest
from pact import Verifier

from conftest import TargetEnvironment, framework_root
from contract import ContractCatalog

os.environ.setdefault("PACT_DO_NOT_TRACK", "true")


def test_provider_honours_the_consumer_pact(environment: TargetEnvironment) -> None:
    provider = str(ContractCatalog.load().scenarios["provider"])
    pact_dir = framework_root() / "shared-data" / "pacts"
    pact_files = [
        path
        for path in sorted(pact_dir.glob("*.json"))
        if json.loads(path.read_text(encoding="utf-8")).get("provider", {}).get("name") == provider
    ]
    assert pact_files, (
        f"No consumer pact for provider '{provider}'. Run the Playwright contract suite first."
    )

    host = urlsplit(environment.baseUrl).hostname
    assert host, f"Target base URL has no host: {environment.baseUrl}"
    verifier = Verifier(provider, host=host).set_request_timeout(20_000)
    for pact_file in pact_files:
        verifier.add_source(str(pact_file))
    verifier.add_transport(url=environment.baseUrl.rstrip("/"))
    try:
        verifier.verify()
    except Exception as exc:
        logs = getattr(verifier, "logs", "")
        pytest.fail(f"{exc}\n\n{logs}")
