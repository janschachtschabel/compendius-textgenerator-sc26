"""Every error answer names its trace in the JSON body (D119; guide for services, chapter 1): behind the b-api's proxy
the header X-B3-TraceId only arrives where the proxy entry lets it through, the body always does. The value is the one
of the header and of the log lines, so a caller's report finds the request in the log.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.conftest import make_settings

TRACE = "4bf92f3577b34da6a3ce929d0e0e4736"
_HEX32 = re.compile("[0-9a-f]{32}")


@pytest.fixture
def client(sample_zims: dict[str, Path], tmp_path: Path) -> Iterator[TestClient]:
    with TestClient(create_app(make_settings(sample_zims.values(), tmp_path / "state"))) as test_client:
        yield test_client


@pytest.mark.parametrize(
    ("method", "path", "body", "status"),
    [
        ("get", "/api/v2/templates/gibt-es-nicht", None, 404),
        ("post", "/api/v2/compendium", {"topic": "Optik", "unknown_field": 1}, 422),
        ("post", "/api/v2/compendium", {"topic": "Optik", "generation": "llm", "parts": ["world"]}, 422),
    ],
)
def test_an_error_answer_names_the_trace_of_its_header(
    client: TestClient, method: str, path: str, body: dict[str, object] | None, status: int
) -> None:
    answer = client.request(method, path, json=body)
    assert answer.status_code == status
    trace = answer.json()["trace_id"]
    assert _HEX32.fullmatch(trace) and trace == answer.headers["x-b3-traceid"]


def test_an_error_answer_names_the_trace_the_caller_sent(client: TestClient) -> None:
    answer = client.get("/api/v2/templates/gibt-es-nicht", headers={"X-B3-TraceId": TRACE, "X-B3-SpanId": "a" * 16})
    assert answer.status_code == 404 and answer.json()["trace_id"] == TRACE


def test_a_body_too_large_names_its_trace_too(client: TestClient) -> None:
    answer = client.post("/api/v2/entities", content=b"x" * 2_000_000, headers={"content-type": "application/json"})
    assert answer.status_code == 413 and _HEX32.fullmatch(answer.json()["trace_id"])
