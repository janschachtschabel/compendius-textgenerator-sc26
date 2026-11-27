"""B_API_KEY_SOURCE=delegation (D117): behind the b-api's proxy the service gets a delegation token ``bdt_…`` in
Authorization (or in the header the proxy entry names) and passes exactly that one back with its LLM calls - never an
X-API-Key of the request, never its own B_API_KEY, whatever is set (guide for services, chapter 2.2, November 2026).
A request without a token runs without the LLM and says why.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from starlette.datastructures import Headers

from app.llm.client import BApiClient
from app.llm.credentials import MAX_KEY_CHARS, UnusableKeyError, offered_key, use_request_key
from app.main import create_app
from app.settings import Settings
from app.wiring import build_llm
from tests.conftest import make_settings
from tests.test_llm_client import FakeBApi

# The b-api's tokens are encrypted (JWE): far longer than the keys of 36 signs the first limit was made for
TOKEN = "Bearer bdt_" + "x" * 2000
RAW = "bdt_" + "y" * 600


@pytest.fixture(autouse=True)
def no_request_key() -> Any:
    use_request_key(None)
    yield
    use_request_key(None)


@pytest.fixture
def b_api(monkeypatch: pytest.MonkeyPatch) -> FakeBApi:
    """An offline b-api behind every client the service builds (as in tests/test_b_api_request_key.py)."""
    fake = FakeBApi()

    def offline_client(*args: Any, **kwargs: Any) -> BApiClient:
        return BApiClient(*args, transport=httpx.MockTransport(fake), **kwargs)

    monkeypatch.setattr("app.wiring.BApiClient", offline_client)
    return fake


def headers(**values: str) -> Headers:
    return Headers({name.replace("_", "-"): value for name, value in values.items()})


def delegation(sample_zims: dict[str, Path], tmp_path: Path, **overrides: Any) -> Settings:
    options: dict[str, Any] = {"llm_enabled": True, "b_api_key_source": "delegation", "b_api_key": "service-key-1234"}
    options.update(overrides)
    return make_settings(sample_zims.values(), tmp_path / "state", **options)


# --- What a request brings ---------------------------------------------------------------------------------------


def test_a_long_token_comes_as_it_was_sent() -> None:
    key = offered_key(headers(authorization=TOKEN), mode="delegation")
    assert key is not None and (key.header, key.value) == ("Authorization", TOKEN)


def test_an_x_api_key_of_the_request_is_no_token() -> None:
    assert offered_key(headers(x_api_key="b-api-key-0123456789"), mode="delegation") is None
    key = offered_key(headers(authorization=TOKEN, x_api_key="b-api-key-0123456789"), mode="delegation")
    assert key is not None and key.header == "Authorization"


def test_basic_credentials_are_no_token() -> None:
    assert offered_key(headers(authorization="Basic dXNlcjpwYXNzd29yZC0wMTIzNDU2Nzg5"), mode="delegation") is None


def test_the_named_header_brings_the_raw_token_and_it_goes_back_as_a_bearer() -> None:
    key = offered_key(
        headers(x_bapi_delegation=RAW, authorization=TOKEN), mode="delegation", delegation_header="X-Bapi-Delegation"
    )
    assert key is not None and (key.header, key.value) == ("Authorization", f"Bearer {RAW}")


def test_without_the_named_header_authorization_brings_it() -> None:
    key = offered_key(headers(authorization=TOKEN), mode="delegation", delegation_header="X-Bapi-Delegation")
    assert key is not None and key.value == TOKEN


@pytest.mark.parametrize("value", ["y" * (MAX_KEY_CHARS + 1), "bdt_schlüssel-0123456789", "short"])
def test_a_named_header_no_b_api_could_take_is_refused_without_echo(value: str) -> None:
    with pytest.raises(UnusableKeyError) as refused:
        offered_key(headers(x_bapi_delegation=value), mode="delegation", delegation_header="X-Bapi-Delegation")
    assert "X-Bapi-Delegation" in str(refused.value) and value not in str(refused.value)


def test_the_request_mode_takes_a_long_token_too() -> None:
    """The old way of the b-api passes a key, the new one a token, both as a bearer: request keeps working."""
    key = offered_key(headers(authorization=TOKEN))
    assert key is not None and key.value == TOKEN


# --- Settings -----------------------------------------------------------------------------------------------------


def test_the_delegation_header_has_to_be_a_header_name() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, b_api_delegation_header="X Bapi: token")
    assert Settings(_env_file=None, b_api_delegation_header="X-Bapi-Delegation").b_api_delegation_header


@pytest.mark.parametrize("name", ["Authorization", "authorization", "X-API-Key", "x-api-key"])
def test_the_delegation_header_is_neither_authorization_nor_x_api_key(name: str) -> None:
    """Authorization is the default already (named, it went back as "Bearer Bearer …"); X-API-Key would reopen the
    path D117 closes (review of 2026-11-27)."""
    with pytest.raises(ValidationError, match="leer"):
        Settings(_env_file=None, b_api_delegation_header=name)


# --- The service ----------------------------------------------------------------------------------------------------


def test_the_service_never_builds_a_client_with_its_own_key(
    tmp_path: Path, b_api: FakeBApi, caplog: pytest.LogCaptureFixture
) -> None:
    settings = make_settings(
        [], tmp_path, llm_enabled=True, b_api_key_source="delegation", b_api_key="service-key-1234"
    )
    with caplog.at_level(logging.WARNING):
        gateway = build_llm(settings)
    assert gateway is not None and gateway.check is None and b_api.requests == []
    assert not gateway.client.has_own_key
    assert "B_API_KEY" in caplog.text and "delegation" in caplog.text


def test_a_compendium_passes_the_token_on_and_nothing_else(
    sample_zims: dict[str, Path], tmp_path: Path, b_api: FakeBApi
) -> None:
    with TestClient(create_app(delegation(sample_zims, tmp_path))) as client:
        answer = client.post(
            "/api/v2/compendium",
            json={"topic": "Optik", "preset": "best-quality-generated"},
            headers={"Authorization": TOKEN, "X-API-Key": "other-key-0123456789"},
        )
    assert answer.status_code == 200
    assert b_api.requests and {r.headers["authorization"] for r in b_api.requests} == {TOKEN}
    assert not any("x-api-key" in r.headers for r in b_api.requests)


def test_a_request_without_a_token_spends_no_key_and_says_why(
    sample_zims: dict[str, Path], tmp_path: Path, b_api: FakeBApi
) -> None:
    with TestClient(create_app(delegation(sample_zims, tmp_path))) as client:
        answer = client.post(
            "/api/v2/compendium",
            json={"topic": "Optik", "preset": "balanced"},
            headers={"X-API-Key": "b-api-key-0123456789"},
        )
    assert answer.status_code == 200 and b_api.requests == []
    assert "forwardDelegation" in str(answer.json()["audit"]["llm"])


def test_health_names_delegation_and_no_key_of_its_own(
    sample_zims: dict[str, Path], tmp_path: Path, b_api: FakeBApi
) -> None:
    with TestClient(create_app(delegation(sample_zims, tmp_path))) as client:
        llm = client.get("/health").json()["components"]["llm"]
    assert llm["key"] == {"source": "delegation", "own_key": False}


def test_a_token_in_the_named_header_goes_out_as_a_bearer_and_alone(
    sample_zims: dict[str, Path], tmp_path: Path, b_api: FakeBApi
) -> None:
    settings = delegation(sample_zims, tmp_path, b_api_delegation_header="X-Bapi-Delegation")
    with TestClient(create_app(settings)) as client:
        answer = client.post(
            "/api/v2/compendium",
            json={"topic": "Optik", "preset": "best-quality-generated"},
            headers={"X-Bapi-Delegation": RAW},
        )
    assert answer.status_code == 200
    assert b_api.requests and {r.headers["authorization"] for r in b_api.requests} == {f"Bearer {RAW}"}
    assert not any("x-api-key" in r.headers or "x-bapi-delegation" in r.headers for r in b_api.requests)
