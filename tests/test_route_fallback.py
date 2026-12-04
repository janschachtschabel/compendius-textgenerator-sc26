"""A route not yet set up in the b-api (D123): with B_API_ROUTE set and B_API_PROVIDER a provider, a router answer
"No route configured" (or a router the b-api does not have, 404) sends the same call to the provider with B_API_MODEL;
for ten minutes every call goes there directly, then the route is tried again. So B_API_ROUTE can stand in the example
env before an administrator has created the route.
"""

from __future__ import annotations

import json
import logging
from typing import Any

import httpx
import pytest

from app.llm.client import BApiClient, LlmError
from app.llm.credentials import RequestKey, use_request_key
from tests.test_llm_client import BASE, KEY, MESSAGES, completion

ROUTE = "kompendium"
NO_ROUTE = {"error": f"No route configured for model '{ROUTE}'"}
ROUTES_WITHOUT = {"object": "list", "data": [{"id": "andere-route", "object": "model"}]}
MODELS = {"object": "list", "data": [{"id": "gpt-6-luna", "object": "model"}]}


class BApi:
    """The router knows no route ``kompendium`` (400, or 404 with ``router=False``); the provider answers."""

    def __init__(self, *, router: bool = True, route_exists: bool = False) -> None:
        self.router = router
        self.route_exists = route_exists
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
        if "/llm/router/" in path:
            if not self.router:
                return httpx.Response(404, json={"error": "Not Found"})
            if path.endswith("/models"):
                return httpx.Response(
                    200, json={"object": "list", "data": [{"id": ROUTE}]} if self.route_exists else ROUTES_WITHOUT
                )
            if self.route_exists:
                return httpx.Response(200, json={**completion("OK"), "model": "gpt-6-luna"})
            return httpx.Response(400, json=NO_ROUTE)
        if path.endswith("/models"):
            return httpx.Response(200, json=MODELS)
        return httpx.Response(200, json={**completion("OK"), "model": "gpt-6-luna"})

    def paths(self) -> list[str]:
        return [r.url.path for r in self.requests if r.url.path.endswith("/chat/completions")]


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture(autouse=True)
def no_request_key() -> Any:
    use_request_key(None)
    yield
    use_request_key(None)


def client(b_api: BApi, clock: Clock, key: str = KEY, **kwargs: Any) -> BApiClient:
    options: dict[str, Any] = {"provider": "openai", "model": "gpt-6-luna", "route": ROUTE, "timeout_s": 30.0}
    options.update(kwargs)
    return BApiClient(
        BASE,
        key,
        transport=httpx.MockTransport(b_api),
        sleep=lambda s: None,
        clock=clock,
        jitter=lambda: 0.5,
        **options,
    )


def test_a_missing_route_sends_the_call_to_the_model_and_the_next_ones_directly(
    caplog: pytest.LogCaptureFixture,
) -> None:
    b_api, clock = BApi(), Clock()
    llm = client(b_api, clock)

    with caplog.at_level(logging.WARNING):
        first = llm.chat(MESSAGES, max_output_tokens=10)
        second = llm.chat(MESSAGES, max_output_tokens=10)

    assert first.text == "OK" and second.text == "OK"
    assert b_api.paths() == [
        "/api/v1/llm/router/chat/completions",
        "/api/v1/llm/openai/chat/completions",
        "/api/v1/llm/openai/chat/completions",
    ]
    direct = next(r for r in b_api.requests if r.url.path.endswith("/openai/chat/completions"))
    assert json.loads(direct.read())["model"] == "gpt-6-luna"
    assert sum("kompendium" in r.getMessage() and "gpt-6-luna" in r.getMessage() for r in caplog.records) == 1
    assert not llm.suspended


def test_after_ten_minutes_the_route_is_tried_again() -> None:
    b_api, clock = BApi(), Clock()
    llm = client(b_api, clock)
    llm.chat(MESSAGES, max_output_tokens=10)
    b_api.route_exists = True
    clock.now += 601

    llm.chat(MESSAGES, max_output_tokens=10)

    assert b_api.paths()[-1] == "/api/v1/llm/router/chat/completions"


def test_a_b_api_without_a_router_falls_back_too() -> None:
    b_api, clock = BApi(router=False), Clock()
    assert client(b_api, clock).chat(MESSAGES, max_output_tokens=10).text == "OK"
    assert b_api.paths()[-1] == "/api/v1/llm/openai/chat/completions"


def test_a_missing_route_met_with_the_token_of_a_request_keeps_its_llm() -> None:
    """Before D123 a route the key lacked held back that request (D106); with a model to fall back to it answers."""
    b_api, clock = BApi(), Clock()
    llm = client(b_api, clock, key="")
    token = "Bearer bdt_" + "t" * 40
    use_request_key(RequestKey("Authorization", token))

    assert llm.chat(MESSAGES, max_output_tokens=10).text == "OK"
    assert {r.headers["authorization"] for r in b_api.requests} == {token}


class RouteOfTheService(BApi):
    """The route belongs to the service's account (b-api: account routes): its key gets the route, a caller's token of
    another account a 400 "No route configured"."""

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.route_exists = "authorization" not in request.headers
        return super().__call__(request)


def test_a_missing_route_met_with_the_token_of_a_request_leaves_the_route_to_every_other_request() -> None:
    """A caller's key speaks of its own account's routes (D106): its 400 sends only that request to the model, while
    the service's key and later requests keep the route (audit 2026-12-04)."""
    b_api, clock = RouteOfTheService(), Clock()
    llm = client(b_api, clock)
    token = RequestKey("Authorization", "Bearer bdt_" + "t" * 40)

    use_request_key(token)
    assert llm.chat(MESSAGES, max_output_tokens=10).text == "OK"
    assert llm.chat(MESSAGES, max_output_tokens=10).text == "OK"
    use_request_key(None)
    assert llm.chat(MESSAGES, max_output_tokens=10).text == "OK"

    assert b_api.paths() == [
        "/api/v1/llm/router/chat/completions",  # the token: no route for its account
        "/api/v1/llm/openai/chat/completions",  # ... so this call goes to the model,
        "/api/v1/llm/openai/chat/completions",  # ... and so does the rest of that request,
        "/api/v1/llm/router/chat/completions",  # while the service's key keeps its route
    ]
    assert not llm.route_fallback.active()
    assert {r.headers.get("authorization") for r in b_api.requests[:3]} == {token.value}


def test_the_router_as_provider_has_nothing_to_fall_back_to() -> None:
    """B_API_PROVIDER=router: the route is all there is; its absence stays an error as before."""
    b_api, clock = BApi(), Clock()
    llm = client(b_api, clock, provider="router")

    with pytest.raises(LlmError):
        llm.chat(MESSAGES, max_output_tokens=10)
    assert all("/router/" in path for path in b_api.paths())


def test_the_model_check_names_the_fallback_and_counts_the_llm_available() -> None:
    b_api, clock = BApi(), Clock()
    llm = client(b_api, clock)

    check = llm.check_model()

    assert check.ok and "gpt-6-luna" in check.message and "kompendium" in check.message
    assert llm.route_fallback.active()


def test_a_route_that_exists_is_used_and_no_fallback_is_noted() -> None:
    b_api, clock = BApi(route_exists=True), Clock()
    llm = client(b_api, clock)

    assert llm.check_model().ok and llm.chat(MESSAGES, max_output_tokens=10).text == "OK"
    assert b_api.paths() == ["/api/v1/llm/router/chat/completions"] and not llm.route_fallback.active()


def test_health_names_the_provider_that_answers_while_the_route_is_missing() -> None:
    from app.compendium.gateway import LlmGateway, LlmOptions
    from app.llm.budget import TokenBudget

    b_api, clock = BApi(), Clock()
    gateway = LlmGateway(client(b_api, clock), TokenBudget(per_request=1000), LlmOptions(fast_sections=("sc26_1",)))
    gateway.check_model()

    status = gateway.status()

    assert status["available"] is True and status["route_missing"] is True and status["provider"] == "openai"
