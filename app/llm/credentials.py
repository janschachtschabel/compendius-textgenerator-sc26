"""The b-api key of the request being handled (D105).

Behind the b-api's proxy a service gets the key of its caller passed on - ``Authorization: Bearer <key>``, or
``X-API-KEY`` where the caller used that - and sends it back unchanged when it asks the b-api's LLM endpoints, so the
b-api books the call on the caller's key and applies that key's limits (b-api, "Authentifizierung über den
durchgereichten Authorization-Header", measured on staging 2026-10-13). With B_API_KEY_SOURCE=request the service
does so; without a key of its request it answers with B_API_KEY, as every call outside a request does.

A key belongs to its request alone: it lives in a context variable, which the threads of the LLM stages inherit
(app/concurrency.py), never in an object the requests share; it is never logged and goes to no host but the b-api.
Once the b-api refuses it - a limit reached, the LLM switched off for it, no right - the rest of the request runs
without the LLM (D106): the refusal is noted on the key, which all threads of the request see.
"""

from __future__ import annotations

import re
import threading
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Literal

AUTHORIZATION = "Authorization"
KeySource = Literal["auto", "env", "request", "delegation"]
# The b-api's delegation tokens start so (guide for services, chapter 2.2); its keys never do (D122)
DELEGATION_PREFIX = "bdt_"
X_API_KEY = "X-API-KEY"  # the b-api's name; HTTP headers ignore case, so the service's own X-API-Key is the same one
# A b-api key had 36 characters; its delegation tokens (bdt_, an encrypted JWE, D117) run to some hundred. Far longer
# is none, and a header is caller input: 8 KiB, the size most proxies allow a header line
MAX_KEY_CHARS = 8192
# Shorter is no key: a caller's "a" would have blanked every a of the b-api's answer in the log (review of D105)
MIN_TOKEN_CHARS = 16
# Visible ASCII, spaces only inside: what an HTTP header carries unchanged. The b-api takes "Bearer <key>" and refuses
# "bearer <key>" (2026-10-13); the service passes the value on as it came and leaves that judgement to the b-api
_SENDABLE = re.compile("^[!-~](?:[ -~]*[!-~])?$")


class UnusableKeyError(ValueError):
    """A key header holds nothing a header to the b-api could carry; the message names the header, never its value."""


@dataclass(eq=False)
class RequestKey:
    """The key of one request: the header it came in and its value, as it came. ``refused`` holds why the b-api
    refused it once it has (D106); ``route_missing`` that the router knows no route of B_API_ROUTE for it (D123)."""

    header: str
    value: str = field(repr=False)
    refused: str | None = None
    route_missing: bool = False
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def refuse(self, reason: str) -> bool:
        """Note why the b-api refused the key; ``True`` for the first refusal of the request, which is logged."""
        with self._lock:
            if self.refused is not None:
                return False
            self.refused = reason
            return True

    def note_route_missing(self) -> bool:
        """Note that the router knows no route of B_API_ROUTE for the key: the rest of the request goes to the model
        (D123). ``True`` the first time in the request, which is logged."""
        with self._lock:
            first = not self.route_missing
            self.route_missing = True
            return first


_current: ContextVar[RequestKey | None] = ContextVar("b_api_request_key", default=None)


def offered_key(
    headers: Mapping[str, str],
    *,
    own_x_api_key: bool = False,
    mode: KeySource = "request",
    delegation_header: str = "",
) -> RequestKey | None:
    """The b-api key a request brings, ``None`` without one.

    ``auto`` (D122, the default): a delegation token (``bdt_…``) in ``Authorization`` or in ``delegation_header``,
    nothing else - a request without one takes the service's own key. ``request`` (D105): ``Authorization`` with a
    bearer token, else ``X-API-Key``; ``own_x_api_key``: X-API-Key carries
    the service's own key (API_KEYS is set), so only Authorization can bring a b-api key. ``delegation`` (D117): the
    token of the b-api's proxy - the raw value of ``delegation_header`` where the proxy entry names one, sent back as a
    bearer, else a bearer token in ``Authorization``; never X-API-Key, which the proxy does not pass on and the b-api
    would read before the token. Raises ``UnusableKeyError`` for a value no header to the b-api could carry.
    """
    if mode in ("delegation", "auto"):
        if delegation_header and (raw := headers.get(delegation_header.lower(), "")):
            _check(delegation_header, raw)
            return RequestKey(AUTHORIZATION, f"Bearer {raw}")
        names: tuple[str, ...] = (AUTHORIZATION,)
    else:
        names = (AUTHORIZATION,) if own_x_api_key else (AUTHORIZATION, X_API_KEY)
    for name in names:
        value = headers.get(name.lower(), "")
        if not value:
            continue
        if name == AUTHORIZATION and value.split(maxsplit=1)[0].lower() != "bearer":
            # Basic credentials of a proxy in front of the service went to the b-api as the LLM key: only a bearer
            # token is one (D105 named the risk; review of 2026-10-17)
            continue
        if mode == "auto" and not value.split()[-1].startswith(DELEGATION_PREFIX):
            # auto takes only what the b-api's proxy hands over; any other bearer - a login of a proxy in front of the
            # service, a key of a direct caller - stays here, and the service's own key answers (D122)
            continue
        _check(name, value)
        return RequestKey(name, value)
    return None


def _check(name: str, value: str) -> None:
    """Refuse a value no header to the b-api could carry; the message names the header, never the value."""
    if len(value) > MAX_KEY_CHARS or not _SENDABLE.match(value) or len(value.split()[-1]) < MIN_TOKEN_CHARS:
        raise UnusableKeyError(f"Der Header {name} trägt keinen Schlüssel, den die b-api annehmen kann.")


def use_request_key(key: RequestKey | None) -> None:
    """Make ``key`` the b-api key of the request being handled (an app-wide dependency calls it, app/api)."""
    _current.set(key)


def request_key() -> RequestKey | None:
    """The b-api key of the request being handled, ``None`` without one or outside a request."""
    return _current.get()


@contextmanager
def own_key_only() -> Iterator[None]:
    """Calls within ask with the service's own key, whatever the request brought: the model check, whose result holds
    for all requests."""
    token = _current.set(None)
    try:
        yield
    finally:
        _current.reset(token)
