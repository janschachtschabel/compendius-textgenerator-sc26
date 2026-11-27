"""B_API_KEY_SOURCE=auto, the default since D122: the service sees which way of the b-api a request comes by. A
delegation token (``Authorization: Bearer bdt_…``, or the header B_API_DELEGATION_HEADER names) goes back unchanged
and alone, as with ``delegation``; any other request takes the service's own B_API_KEY, as with ``env``. Other values
of Authorization stay with the service: a proxy's login in front of it never reaches the b-api.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from starlette.datastructures import Headers

from app.llm.client import BApiClient
from app.llm.credentials import offered_key, use_request_key
from app.main import create_app
from app.settings import Settings
from tests.conftest import make_settings
from tests.test_llm_client import FakeBApi

TOKEN = "Bearer bdt_" + "x" * 600
OWN = "service-key-1234"


@pytest.fixture(autouse=True)
def no_request_key() -> Any:
    use_request_key(None)
    yield
    use_request_key(None)


@pytest.fixture
def b_api(monkeypatch: pytest.MonkeyPatch) -> FakeBApi:
    fake = FakeBApi()

    def offline_client(*args: Any, **kwargs: Any) -> BApiClient:
        return BApiClient(*args, transport=httpx.MockTransport(fake), **kwargs)

    monkeypatch.setattr("app.wiring.BApiClient", offline_client)
    return fake


def headers(**values: str) -> Headers:
    return Headers({name.replace("_", "-"): value for name, value in values.items()})


def test_auto_is_the_default() -> None:
    assert Settings(_env_file=None).b_api_key_source == "auto"


def test_auto_takes_a_delegation_token_and_nothing_else() -> None:
    key = offered_key(headers(authorization=TOKEN, x_api_key="b-api-key-0123456789"), mode="auto")
    assert key is not None and (key.header, key.value) == ("Authorization", TOKEN)
    assert offered_key(headers(authorization="Bearer plain-b-api-key-0123456789"), mode="auto") is None
    assert offered_key(headers(x_api_key="b-api-key-0123456789"), mode="auto") is None
    assert offered_key(headers(authorization="Basic dXNlcjpwYXNzd29yZC0wMTIzNDU2Nzg5"), mode="auto") is None


def test_auto_reads_the_named_header_too() -> None:
    raw = "bdt_" + "y" * 100
    key = offered_key(headers(x_bapi_delegation=raw), mode="auto", delegation_header="X-Bapi-Delegation")
    assert key is not None and key.value == f"Bearer {raw}"


def compendium(sample_zims: dict[str, Path], tmp_path: Path, request_headers: dict[str, str]) -> int:
    settings = make_settings(sample_zims.values(), tmp_path / "state", llm_enabled=True, b_api_key=OWN)
    with TestClient(create_app(settings)) as client:
        answer = client.post(
            "/api/v2/compendium", json={"topic": "Optik", "preset": "best-quality-generated"}, headers=request_headers
        )
    return answer.status_code


def test_with_a_token_the_calls_carry_it_alone(sample_zims: dict[str, Path], tmp_path: Path, b_api: FakeBApi) -> None:
    assert compendium(sample_zims, tmp_path, {"Authorization": TOKEN}) == 200
    chats = [r for r in b_api.requests if r.url.path.endswith("/chat/completions")]
    assert chats and {r.headers["authorization"] for r in chats} == {TOKEN}
    assert not any("x-api-key" in r.headers for r in chats)


@pytest.mark.parametrize("sent", [{}, {"Authorization": "Bearer someone-elses-login-0123456789"}])
def test_without_a_token_the_calls_carry_the_services_own_key(
    sample_zims: dict[str, Path], tmp_path: Path, b_api: FakeBApi, sent: dict[str, str]
) -> None:
    assert compendium(sample_zims, tmp_path, sent) == 200
    chats = [r for r in b_api.requests if r.url.path.endswith("/chat/completions")]
    assert chats and all(r.headers.get("x-api-key") == OWN and "authorization" not in r.headers for r in chats)


def test_health_names_auto(sample_zims: dict[str, Path], tmp_path: Path, b_api: FakeBApi) -> None:
    settings = make_settings(sample_zims.values(), tmp_path / "state", llm_enabled=True, b_api_key=OWN)
    with TestClient(create_app(settings)) as client:
        llm = client.get("/health").json()["components"]["llm"]
    assert llm["key"] == {"source": "auto", "own_key": True}
