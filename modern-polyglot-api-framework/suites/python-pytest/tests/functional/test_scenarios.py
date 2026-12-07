"""Run the login and smoke calls declared in specs/scenarios.yaml."""

from conftest import ApiClient, TargetEnvironment
from contract import ContractCatalog


def test_login_matches_the_scenario(environment: TargetEnvironment) -> None:
    ContractCatalog.load().run_login(environment)


def test_smoke_calls_match_the_scenario(api: ApiClient, environment: TargetEnvironment) -> None:
    ContractCatalog.load().run_smoke(api, environment)
