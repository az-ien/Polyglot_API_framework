"""Replay the Playwright consumer pact against the live Petstore provider."""

from __future__ import annotations

import os
from urllib.parse import urlsplit

import pytest
from pact import Verifier

from conftest import TargetEnvironment, framework_root
from contract import ContractCatalog

os.environ.setdefault("PACT_DO_NOT_TRACK", "true")


def test_petstore_honours_the_pets_pact(environment: TargetEnvironment) -> None:
    pact_dir = framework_root() / "shared-data" / "pacts"
    pact_files = sorted(pact_dir.glob("*.json"))
    assert pact_files, "No consumer pact found. Run the Playwright contract suite first."

    host = urlsplit(environment.baseUrl).hostname
    assert host, f"Target base URL has no host: {environment.baseUrl}"
    provider = str(ContractCatalog.load().scenarios["provider"])
    verifier = Verifier(provider, host=host).set_request_timeout(20_000)
    for pact_file in pact_files:
        verifier.add_source(str(pact_file))
    verifier.add_transport(url=environment.baseUrl.rstrip("/"))
    try:
        verifier.verify()
    except Exception as exc:
        logs = getattr(verifier, "logs", "")
        pytest.fail(f"{exc}\n\n{logs}")
