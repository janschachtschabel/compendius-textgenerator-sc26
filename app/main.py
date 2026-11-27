"""FastAPI application factory. Start with ``python -m app.serve``: it opens the API on PUBLIC_PORT and the probes,
/metrics and the status on INTERNAL_PORT (D110). ``uvicorn app.main:create_app --factory`` opens no internal port; it
needs INTERNAL_PORT=0, or /health, /ready, /metrics and the status answer 404."""

from __future__ import annotations

import logging
import os
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from fastapi import Depends, FastAPI
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException

from app import __version__, revision
from app.api.active_archives import FollowActiveArchives
from app.api.b_api_key import take_b_api_key
from app.api.body_limit import BodySizeLimit
from app.api.docs import docs_router
from app.api.domain_errors import DOMAIN_ERRORS
from app.api.errors import JsonResponse, http_error, validation_error
from app.api.health import router as health_router
from app.api.internal_port import InternalOnly
from app.api.limits import RateLimiter
from app.api.metrics import name_the_route
from app.api.metrics import router as metrics_router
from app.api.request_log import RequestLog
from app.api.system_threads import system_limiter
from app.api.v2.collections import router as collections_router
from app.api.v2.entities import router as entities_router
from app.api.v2.knowledge import router as knowledge_router
from app.api.v2.lehrplan import admin as lehrplan_admin_router
from app.api.v2.lehrplan import router as lehrplan_router
from app.api.v2.lehrplan import status as lehrplan_status_router
from app.api.v2.matching import router as matching_router
from app.api.v2.nodes import router as nodes_router
from app.api.v2.qa import router as qa_router
from app.api.v2.routes import admin as v2_admin_router
from app.api.v2.routes import router as v2_router
from app.api.v2.zim import admin as zim_admin_router
from app.api.v2.zim import router as zim_router
from app.knowledge.recognise import load_spacy
from app.llm.call import listen_to_calls
from app.logging import configure_logging
from app.matching.registry import LOCAL_MATCHER, active_components
from app.memory import give_back_freed_memory
from app.observability.metrics import record_llm_call
from app.service import CompendiumService
from app.settings import Settings, get_settings
from app.sources.gnd.index import GndIndex
from app.sources.wikidata.index import WikidataIndex
from app.sources.zim.catalog import OPDS_DEFAULT_URL, KiwixCatalog
from app.sources.zim.refresh import RegistryRefresher
from app.templates.manager import SHIPPED_DEFAULT, TemplateManager, TemplateNotFoundError
from app.tracing import configure as configure_tracing
from app.ui.routes import ui_router
from app.wiring import build_registry, build_service, load_subscriptions, resolve_required_ids

log = logging.getLogger(__name__)

OPENAPI_PATH = "/openapi.json"
# What a catalogue shows of the service (Team 6, 2026-10-14: "Anzeigename und ein kurzer Beschreibungstext für
# Endnutzende"); the description below is for developers
DISPLAY_NAME = "Kompendiale Texte"
SUMMARY = (
    "Erstellt zu einem Thema einen kompendialen Text für Lehrende und Lernende: Weltwissen aus Wikipedia und Klexikon, "
    "Bezüge zu den Lehrplänen der Länder und die Materialien einer WLO-Sammlung, jede Aussage mit ihrer Quelle."
)
# The groups of /docs in this order. Internal endpoints - probes, metrics, status, admin - stay out of the document
# (Team 6 and Jan, 2026-10-14); docs/betrieb.md lists them under "Erreichbarkeit"
OPENAPI_TAGS = [
    {"name": "v2", "description": "Kompendium, Wissenstexte, Entitäten, Knoten, Frage-Antwort-Paare und Templates"},
    {"name": "collections", "description": "Sammlungen eines edu-sharing-Repositorys im Überblick (Teil 3)"},
    {"name": "lehrplan", "description": "Lehrplanelemente der Länder aus dem lokalen Cache (Teil 2)"},
    {"name": "matching", "description": "Verfahren, die Absätze den Bausteinen eines Templates zuordnen"},
]


def close_clients(app: FastAPI) -> None:
    """Close the outbound HTTP clients (Kiwix catalog, edu-sharing, b-api) when the process shuts down."""
    service = getattr(app.state, "service", None)
    if service is not None:
        service.close()  # the clients of other repositories a node was read from (D45)
    collections = getattr(app.state, "collections", None)
    llm = getattr(app.state, "llm", None)
    for client in (
        getattr(app.state, "catalog", None),
        collections.client if collections is not None else None,
        llm.client if llm is not None else None,
    ):
        if client is not None:
            client.close()


def close_indexes(app: FastAPI) -> None:
    """Close the Wikidata and the GND index, which hold a connection each for the life of the worker (audit
    2026-09-29, S1: the lifespan closed only the HTTP clients)."""
    for index in (getattr(app.state, "wikidata", None), getattr(app.state, "gnd", None)):
        if index is not None:
            index.close()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    yield
    close_clients(app)
    close_indexes(app)


# D33, D53, D57 and D104 removed these; unknown names are ignored, so a stale value would change nothing without a word
REMOVED_SETTINGS = ("LLM_MODE_DEFAULT", "LLM_ROUTER_ENABLED", "LLM_ROUTER_MAX_CHUNKS")
REMOVED_DEFAULTS = (
    "MATCHER_DEFAULT",
    "LLM_ARTICLE_CHOICE_DEFAULT",
    "LLM_EXTRACTION_DEFAULT",
    "LLM_GENERATION_DEFAULT",
    "LLM_ENRICHMENT_DEFAULT",
)
REMOVED_QA_MODELS = ("QG_MODEL_PATH", "QA_MODEL_PATH")
REMOVED_DAILY_BUDGET = "LLM_DAILY_TOKEN_BUDGET"


def warn_about_removed_settings() -> None:
    """Name settings of the environment that no longer do anything (only the process environment is visible here)."""
    stale = [name for name in REMOVED_SETTINGS if os.environ.get(name)]
    if stale:
        log.warning(
            "%s no longer exist (D33): part 1 follows the profile (PRESET_DEFAULT)",
            ", ".join(stale),
        )
    defaults = [name for name in REMOVED_DEFAULTS if os.environ.get(name)]
    if defaults:
        log.warning("%s no longer exist (D53): the profile decides (PRESET_DEFAULT)", ", ".join(defaults))
    models = [name for name in REMOVED_QA_MODELS if os.environ.get(name)]
    if models:
        log.warning("%s no longer exist (D57): /api/v2/qa asks with the rules or the LLM", ", ".join(models))
    if os.environ.get(REMOVED_DAILY_BUDGET):
        log.warning(
            "%s no longer exists (D104): the b-api sets the limits per key and switches the LLM off when one is "
            "reached; the service keeps only the cap per request",
            REMOVED_DAILY_BUDGET,
        )


def warn_about_templates_left_behind(settings: Settings) -> None:
    """With TEMPLATES_DIR the templates in STATE_DIR/templates are read no more: one left behind when they moved to a
    ConfigMap was gone without a word (audit 2026-10-16)."""
    if settings.templates_dir is None:
        return
    left = sorted(path.name for path in (Path(settings.state_dir) / "templates").glob("*.json"))
    if left:
        log.warning(
            "TEMPLATES_DIR=%s is set: the templates in STATE_DIR/templates are not read (%s); move them there",
            settings.templates_dir,
            ", ".join(left[:10]) + (f" and {len(left) - 10} more" if len(left) > 10 else ""),
        )


def describe_matching(settings: Settings) -> dict[str, Any]:
    """What the matcher really consists of, decided once at start; /health reports it.

    A Model2Vec model that is configured but does not load leaves the matcher weaker without saying so. The
    check happens here, so the answer costs nothing per request and the model is loaded before the first one.
    """
    components = active_components(LOCAL_MATCHER, settings.model2vec_path)
    if not settings.model2vec_path:  # empty is a choice; an entry emptied in a panel overrides the image's model (S5)
        log.warning(
            "MODEL2VEC_PATH is empty: hybrid_light matches without embeddings and finds less; an empty entry also "
            "switches off the model the image brings - leave the line out to keep it"
        )
    elif "model2vec" not in components:
        log.error(
            "MODEL2VEC_PATH=%s holds no usable model; the matcher runs without embeddings and finds less",
            settings.model2vec_path,
        )
    return {
        "matcher": LOCAL_MATCHER,
        "components": components,
        "embeddings": "model2vec" in components,
    }


def describe_entities(settings: Settings) -> dict[str, Any]:
    """Whether the recognition model is there, decided once at start; /health reports it with the Wikidata index.

    The model is optional: without it /api/v2/entities answers with the terms of the archives alone. That is a
    weaker answer, not an error, so it has to be visible rather than silent. The index is read at every /health
    call instead (``app.api.health``): the sync builds or replaces it while the service runs (D64).
    """
    ready = load_spacy(settings.spacy_model) is not None
    if not settings.spacy_model:  # empty is a choice; an entry emptied in a panel overrides the image's model (S5)
        log.warning(
            "SPACY_MODEL is empty: /api/v2/entities finds only the terms of the archives (no ner), and the QA rules "
            "fall back to four templates; an empty entry also switches off the model the image brings - leave the "
            "line out to keep it"
        )
    elif not ready:
        log.error("SPACY_MODEL=%r is not usable; entity recognition runs without it", settings.spacy_model)
    return {"ner": ready, "model": settings.spacy_model}


def log_defaults(settings: Settings, service: CompendiumService, templates: TemplateManager) -> None:
    """What a request that names no profile or template gets (D68): the profile follows the LLM, and a TEMPLATE_DEFAULT
    that names no template leaves the shipped one until a template of that id exists."""
    log.info(
        "a request without preset runs %s, without template_id %s", service.default_preset, settings.template_default
    )
    if service.default_preset != settings.preset_default:
        log.info(
            "PRESET_DEFAULT=%s applies once an LLM is configured (LLM_ENABLED and B_API_KEY or a key source of the "
            "request)",
            settings.preset_default,
        )
    try:
        templates.get(settings.template_default)
    except TemplateNotFoundError:
        log.warning(
            "TEMPLATE_DEFAULT=%s names no template: a request without template_id takes %s until one of that id "
            "exists (GET /api/v2/templates lists them)",
            settings.template_default,
            SHIPPED_DEFAULT,
        )


def _llm_target(settings: Settings) -> str:
    """What the start line names of the LLM: provider and model, with the router its route and the model family whose
    parameters the service sends (D97), and whose key the calls carry (D105)."""
    if settings.b_api_route_name:
        target = f"router {settings.b_api_route_name} (parameters of {settings.b_api_model})"
    else:
        target = f"{settings.b_api_provider} {settings.b_api_model}"
    if settings.b_api_key_source == "request":
        target += ", the key of each request" + (", else B_API_KEY" if settings.b_api_key else "")
    elif settings.b_api_key_source == "delegation":
        target += ", the delegation token of each request (D117)"
    elif settings.b_api_key_source == "auto":
        target += ", a delegation token where a request brings one" + (", else B_API_KEY" if settings.b_api_key else "")
    return target


def log_start(app: FastAPI, settings: Settings, service: CompendiumService) -> None:
    """One line with what this worker runs: the version and the commit, so the log of an error names the code that
    wrote it, and what is there - a first start says that part 2 has no cache yet or /entities no index (logging
    review of 2026-10-08). Secrets only as set or not, the keys by their number."""
    registry, required = app.state.registry, app.state.required_ids
    missing = registry.has_ids(required)
    if missing:
        log.warning("required archives missing: %s; /ready answers 503 until the sync has them", ", ".join(missing))
    curricula = service.curricula
    cache = "off" if curricula is None else curricula.store.state
    if curricula is not None and cache == "ok":
        cache += f" (harvested {curricula.store.meta().get('harvested_at', '?')})"
    log.info(
        "Kompendium-API %s (revision %s) started: archives %d (required %d of %d), LLM %s, embeddings %s, ner %s, "
        "lehrplan cache %s, wikidata index %s, gnd index %s, edu-sharing %s, API_KEYS %s, METRICS_TOKEN %s, admin %s",
        __version__,
        revision() or "local",
        len(registry.archives),
        len(required) - len(missing),
        len(required),
        _llm_target(settings) if service.llm is not None else "off",
        "yes" if app.state.matching["embeddings"] else "no",
        "yes" if app.state.entities["ner"] else "no",
        cache,
        "ready" if app.state.wikidata.available else "missing",
        "ready" if app.state.gnd.available else "missing",
        urlparse(settings.edu_sharing_base_url).hostname if service.collections is not None else "off",
        len(settings.api_key_list) or "not set",
        "set" if settings.metrics_token else "not set",
        "on" if settings.admin_token else "off",
    )


def create_app(settings: Settings | None = None, *, document_internal: bool = False) -> FastAPI:
    """Build the application; nothing happens at import time.

    The OpenAPI document describes the public endpoints only; the internal ones - probes, status, admin - answer
    all the same and are listed in docs/betrieb.md (D107). ``document_internal`` puts them into the document as well,
    /metrics excepted, for the tests of their documentation."""
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.log_format, stream=sys.stdout)  # the server logs to stdout (D109)
    configure_tracing(settings.otel_service_name, settings.otel_exporter_otlp_endpoint)  # per worker (D115)
    warn_about_removed_settings()
    registry = build_registry(settings)
    templates = TemplateManager(custom_dir=settings.custom_templates_dir)
    warn_about_templates_left_behind(settings)
    service = build_service(settings, registry, templates)
    if not registry.ready:
        log.warning(
            "no ZIM archives found (ZIM_PATHS=%r, ZIM_DIR=%s); /ready will report 503",
            settings.zim_paths,
            settings.zim_dir,
        )
    else:
        log.info("archives loaded: %s", ", ".join(a.file_name for a in registry.archives))
    log_defaults(settings, service, templates)

    app = FastAPI(
        title=DISPLAY_NAME,
        summary=SUMMARY,
        version=__version__,
        description=(
            "Kompendiale Texte aus Kiwix-ZIM-Wissen, Lehrplanbezügen und Sammlungsmetadaten. Fünf Profile (preset) "
            "legen fest, wo ein LLM mitarbeitet: llm-free nie, balanced bei der Wahl der Artikel eines Themas "
            "(Übersicht und Teile, unsichere Artikel) und beim Erkennen von Entitäten, best-quality zusätzlich bei "
            "der Zuordnung der Absätze und der Prüfung der Lehrplanelemente "
            "und bei mehrdeutigen Wörtern, best-quality-generated "
            "schreibt zudem den Text, best-coverage-generated schreibt jeden Baustein vollständig zum angefragten "
            "Thema, wo die Quellen nichts dazu sagen aus Modellwissen. Ohne preset gilt das Profil des Servers "
            "(PRESET_DEFAULT, ausgeliefert best-quality-generated, auf einem Server ohne LLM llm-free). "
            "Jeder Endpunkt sagt, was die Profile dort bewirken, und seine Beispiele reichen von der kürzesten Anfrage "
            "bis zu einer mit allen Parametern. Was ein LLM beigetragen hat, sagt die Antwort. Fehler kommen als "
            "Status, nie als Text mit HTTP 200. Mit UI_ENABLED zeigt der Server unter /ui/ eine Prüfansicht, auf der "
            "Menschen die Antworten ohne Kenntnis der API prüfen. Interne Endpunkte des Betriebs (Proben, Metriken, "
            "Stand, Admin) stehen nicht in diesem Dokument."
        ),
        openapi_tags=OPENAPI_TAGS,
        lifespan=lifespan,
        default_response_class=JsonResponse,
        dependencies=[Depends(name_the_route), Depends(take_b_api_key)],
        docs_url=None,  # /docs and /redoc with a policy of their own below (audit 2026-09-29, S12)
        redoc_url=None,
        openapi_url=OPENAPI_PATH if settings.api_docs_enabled else None,
    )
    app.state.settings = settings
    listen_to_calls(record_llm_call)  # every LLM call, by route and outcome (BE-04)
    app.state.registry = registry
    app.state.templates = templates
    app.state.service = service
    app.state.curricula = service.curricula
    app.state.collections = service.collections
    app.state.llm = service.llm
    manifest = load_subscriptions(settings)
    app.state.manifest = manifest
    app.state.required_ids = resolve_required_ids(settings, manifest)
    app.state.catalog = KiwixCatalog(settings.zim_catalog_url or OPDS_DEFAULT_URL)
    app.state.matching = describe_matching(settings)
    app.state.wikidata = WikidataIndex(settings.wikidata_db_path, copy_dir=settings.index_copy_dir)
    app.state.gnd = GndIndex(settings.gnd_db_path, copy_dir=settings.index_copy_dir)
    app.state.entities = describe_entities(settings)
    give_back_freed_memory()  # what loading the models freed: 1,790 -> 1,413 MB per worker (C11)
    app.state.rate_limiter = RateLimiter(settings.rate_limit) if settings.rate_limit > 0 else None
    app.state.system_limiter = system_limiter()
    app.include_router(health_router, include_in_schema=document_internal)
    app.include_router(v2_router)
    app.include_router(v2_admin_router, include_in_schema=document_internal)
    app.include_router(knowledge_router)
    app.include_router(entities_router)
    app.include_router(nodes_router)
    app.include_router(qa_router)
    app.include_router(matching_router)
    app.include_router(zim_router, include_in_schema=document_internal)
    app.include_router(zim_admin_router, include_in_schema=document_internal)
    app.include_router(lehrplan_router)
    app.include_router(lehrplan_status_router, include_in_schema=document_internal)
    app.include_router(lehrplan_admin_router, include_in_schema=document_internal)
    app.include_router(collections_router)
    if settings.metrics_enabled:
        app.include_router(metrics_router)
    if settings.api_docs_enabled:
        app.include_router(docs_router(OPENAPI_PATH, app.title))
    if settings.ui_enabled:
        app.include_router(ui_router())
        if not settings.api_key_list:
            # The page asks every endpoint for whoever opens it; a test server ran just so, in public
            log.warning(
                "UI_ENABLED is set but API_KEYS is not: anyone who reaches /ui/ calls every endpoint through it, and "
                "the profiles with an LLM spend b-api tokens for all callers (audit 2026-09-29, S2)"
            )
    app.add_exception_handler(HTTPException, http_error)
    app.add_exception_handler(RequestValidationError, validation_error)
    for error, answer in DOMAIN_ERRORS.items():
        app.add_exception_handler(error, answer)
    # Added first, so it runs innermost: the refusal of a body too large still gets its request id and its metric
    app.add_middleware(BodySizeLimit, max_bytes=settings.request_body_max_bytes)
    if not settings.zim_path_list:
        app.add_middleware(FollowActiveArchives, refresher=RegistryRefresher(registry, settings.zim_dir))
    if settings.internal_port:
        app.add_middleware(InternalOnly, port=settings.internal_port)  # probes, metrics, status (D110)
    # Added last, so it runs outermost: it names the request, times all of it, and answers an error nothing else
    # handled (app/api/request_log.py)
    app.add_middleware(RequestLog, routes=app.routes)
    log_start(app, settings, service)
    return app
