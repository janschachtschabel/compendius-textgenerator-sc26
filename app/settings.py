"""Central configuration (environment variables or .env). See PLAN.md, section 3.5."""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

from pydantic import Field, ValidationInfo, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.domain.requests import Preset
from app.llm.credentials import KeySource
from app.llm.routing import endpoint_provider, route_name

Provider = Literal["openai", "academiccloud", "router"]
FacetsLevel = Literal["minimal", "full"]
ZimProfile = Literal["compact", "standard", "extended"]


# Which b-api belongs to which edu-sharing repository (hosts reachable on 2026-09-20). A service that reads
# staging collections must not quietly ask the production model, so the b-api follows the repository unless
# B_API_BASE_URL says otherwise. An installation outside these two names sets both addresses itself.
B_API_BY_REPOSITORY = {
    "repository.staging.openeduhub.net": "https://b-api.staging.openeduhub.net",
    "redaktion.openeduhub.net": "https://b-api.prod.openeduhub.net",
}


def b_api_for(repository_url: str) -> str:
    """The b-api belonging to this repository, or "" when the host is not one of the known environments."""
    return B_API_BY_REPOSITORY.get(urlparse(repository_url).hostname or "", "")


# Admin and metrics tokens and the API keys: a token of one character was accepted (audit 2026-09-27, SE-08). The
# minimum is 16 characters (Jan, 2026-09-28; the audit asked for 32): generated, that is 64 bits and more, out of
# reach of guessing under the rate limit, and it keeps an invented word like "geheim12" out. Longer stays welcome.
MIN_SECRET_CHARS = 16

# The model the service asks when B_API_MODEL names none (D44)
DEFAULT_B_API_MODEL = "gpt-6-luna"
# Per provider, where LLM_MAX_CONCURRENCY and REQUEST_TIMEOUT_S name none (Jan, 2026-10-08, M75): how many LLM calls a
# worker process sends at once, and how long a request may take. The OpenAI models take many calls at once: the
# assignment asks about 6 to 8 at once, the writing 10, the check of part 2 up to 14 for a wide topic, beside the
# assignment (D93), and requests may share a worker; academiccloud queues them on few GPUs, and with 2 at once
# best-coverage-generated needs about 120 s even at the speed of gpt-6-luna. Both limits sit well above what a request
# takes, so that a slow answer does not cost the LLM steps (Jan: "damit es nicht schief geht"); M75 measured 35 to 43 s
# for best-coverage-generated on OpenAI and once 126 s behind one slow answer. The router hands each call to a model
# of its route, and the routes of the service bundle OpenAI models of one family (D97): the limits of openai; a route
# of academiccloud models wants theirs, set in LLM_MAX_CONCURRENCY and REQUEST_TIMEOUT_S.
PROVIDER_CONCURRENCY: dict[str, int] = {"openai": 20, "academiccloud": 2, "router": 20}
PROVIDER_REQUEST_TIMEOUT_S: dict[str, int] = {"openai": 300, "academiccloud": 600, "router": 300}
# The questions that think otherwise than LLM_REASONING_EFFORT (M59): without the model's thinking these chose the same
# articles, rated the curriculum elements alike and wrote equal topics and question pairs, in about half the time; the
# writing, the paragraph assignment, the entities and the article of a material lost without it and keep thinking
DEFAULT_REASONING_EFFORTS = (
    "topic_articles=none,article_choice=none,curriculum_check=none,topic_wording=none,qa_pairs=none"
)
# The settings whose empty value is documented as a choice of its own: no collections, only the configured repository,
# no embeddings, no spaCy model. Every other setting left empty is its default (BE-13). The image sets the two models;
# an entry emptied in a panel overrides that and switches them off, which the start says (audit 2026-09-29, S5).
EMPTY_IS_A_CHOICE = frozenset({"edu_sharing_base_url", "edu_sharing_repositories", "model2vec_path", "spacy_model"})
DEFAULT_PUBLIC_PORT = 8000  # the default of PUBLIC_PORT, the port of the API (app/serve.py, Dockerfile)
LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")


def _split_csv(value: str) -> list[str]:
    return [part.strip() for part in value.split(",") if part.strip()]


def _blank(value: Any) -> bool:
    return isinstance(value, str) and not value.strip()


def parse_reasoning_efforts(value: str) -> tuple[dict[str, str], list[str]]:
    """LLM_REASONING_EFFORTS as prompt id -> effort, and the entries that are not prompt=effort."""
    efforts: dict[str, str] = {}
    malformed: list[str] = []
    for entry in _split_csv(value):
        name, sep, effort = (part.strip() for part in entry.partition("="))
        if sep and name and effort:
            efforts[name] = effort
        else:
            malformed.append(entry)
    return efforts, malformed


_HEADER_NAME = re.compile("[A-Za-z0-9-]+")


class Settings(BaseSettings):
    """Project-wide settings, loaded once (see ``get_settings``)."""

    # hide_input_in_errors: a setting the service refuses must not reach the log with its value - it may be a secret
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", case_sensitive=False, extra="ignore", hide_input_in_errors=True
    )

    log_level: str = Field("INFO", description="Python log level name")
    log_format: Literal["text", "json"] = Field(
        "text", description="text: one plain line per event; json: one JSON object per event, for a log collector"
    )
    otel_service_name: str = Field(
        "compendious-text-generator",
        min_length=1,
        max_length=100,
        pattern=r"^[A-Za-z0-9._-]+$",
        description="The service's name in its JSON log lines (field service) and spans, to filter its lines among "
        "those of all services (D115)",
    )
    otel_exporter_otlp_endpoint: str = Field(
        "",
        max_length=500,
        description="A collector for the spans over OTLP/HTTP, e.g. http://jaeger-collector:4318 (Jaeger, Tempo, the "
        "OpenTelemetry Collector); empty: no spans leave the service, the log lines name trace and span all the same "
        "(D115)",
    )

    # --- ZIM archives ------------------------------------------------------------------------
    zim_dir: Path = Field(Path("data/zim"), description="Directory with ZIM archives and active.json")
    zim_profile: ZimProfile = Field("standard", description="Subscription profile from config/zim_subscriptions.yaml")
    zim_required: str = Field(
        "",
        description="Comma separated archive ids that must be present before the service reports ready; "
        "empty derives them from the manifest for ZIM_PROFILE",
    )
    zim_paths: str = Field(
        "",
        description="Comma separated explicit ZIM paths (development and tests). Overrides ZIM_DIR discovery.",
    )
    zim_bootstrap_download: bool = Field(False, description="Sync job downloads missing required archives")
    zim_sync_interval: str = Field("30d", description="Catalog check interval of `compendium zim sync --loop`")
    zim_catalog_url: str = Field("", description="Kiwix OPDS entries URL; empty uses the built-in default")
    zim_download_hosts: str = Field(
        "download.kiwix.org,lb.download.kiwix.org,mirror.download.kiwix.org",
        description="Hosts a download may start from (redirects to mirrors are hash-verified)",
    )
    zim_retention_hours: int = Field(24, ge=0, description="Grace period before a replaced archive is deleted")

    # --- State, templates, matching ------------------------------------------------------------
    state_dir: Path = Field(Path("data/state"), description="SQLite databases, custom templates")
    config_dir: Path = Field(Path("config"), description="facets.yaml, heading_lexicon.yaml, ...")
    template_default: str = Field("sc26", description="Default template id")
    preset_default: Preset = Field(
        "best-quality-generated",
        description="Profile of a request that names none (D53, D82): llm-free, balanced, best-quality, "
        "best-quality-generated or best-coverage-generated (D69). Every profile but llm-free needs LLM_ENABLED and "
        "B_API_KEY: without them a request that names such a profile is a 503, and one that names none runs llm-free "
        "whatever this says (D68)",
    )
    policy_confident_score: float = Field(
        0.65,
        ge=0.0,
        le=1.0,
        description="Fused score from which a ranker hit counts; below it the default slot applies",
    )
    policy_section_smoothing: float = Field(
        0.5,
        ge=0.0,
        le=1.0,
        description="Weight of a section's mean score in every paragraph's score; 0 switches the smoothing off",
    )
    facets_level: FacetsLevel = Field("minimal", description="minimal or full facet annotation in part 1")
    facets_visible: bool = Field(False, description="Render visible [Facette: Wert] labels in Markdown")
    corpus_max_articles: int = Field(12, ge=1, le=50, description="Maximum articles per compendium corpus")
    corpus_max_chunks: int = Field(400, ge=20, le=5000, description="Maximum chunks per compendium corpus")
    block_budget_factor: float = Field(
        10.0,
        ge=1.0,
        le=100.0,
        description="Multiplies every content block's budget when the assignment is cut (D102): the paragraphs a "
        "block keeps (max_chunks of the template, rounded up) and the characters at which a block with enough "
        "paragraphs stops. The writer's target length stays the request's. M86 measured 1, 2, 4 and 10: the "
        "precision of what is printed stayed, the recall grew until every assigned paragraph was printed (from 30); "
        "1 keeps the templates' budgets",
    )
    model2vec_path: str = Field("", description="Local Model2Vec model path; empty disables the embedding matcher")
    spacy_model: str = Field(
        "",
        description="spaCy model for /api/v2/entities and the QA rules: installed name or path; empty disables the "
        "model-based recognition and leaves the terms of the archives, and the QA rules fall back to four templates",
    )
    eval_gold_dir: Path = Field(Path("eval/gold"), description="Gold standard files for compendium eval")

    # --- Wikidata index of /entities: title to Wikidata number from two dewiki dumps (D43, D64) ---------------
    wikidata_dumps_url: str = Field(
        "https://dumps.wikimedia.org", description="Where the Wikidata sync reads the dewiki dumps; a mirror works too"
    )
    wikidata_check_interval: str = Field(
        "1d", description="Wikidata sync loop: build a missing index, a newer one after a newer Wikipedia archive"
    )
    gnd_dumps_url: str = Field(
        "https://data.dnb.de/opendata", description="Where the GND sync reads the DNB's dumps and their checksums (D65)"
    )
    gnd_check_interval: str = Field("1d", description="GND sync loop: build a missing index, a newer one per release")

    # --- Curricula: MEM cache for part 2 (PLAN.md 5, decision D16) -----------------------------
    lehrplan_endpoint: str = Field(
        "https://sparql.mem.edufeed.org/sparql/", description="MEM SPARQL endpoint, used by the harvest only"
    )
    lehrplan_check_interval: str = Field("7d", description="Harvest loop: compare curriculum counts with MEM")
    lehrplan_harvest_max_age: str = Field("30d", description="Full harvest at the latest after this cache age")
    lehrplan_request_pause_s: float = Field(0.5, ge=0.0, description="Pause between SPARQL requests during a harvest")
    lehrplan_max_groups_per_land: int = Field(
        0, ge=0, description="Optional cap of part 2: Lernbereiche per state and level; 0 renders every match (D23)"
    )
    lehrplan_generic_word_hits: int = Field(
        1000,
        ge=0,
        description="Part 2 leaves out a search word of a topic other than its title that stands in more curriculum "
        "elements of the whole cache: too general (M58); 0 searches every word",
    )

    # --- Collections: edu-sharing repository for part 3 and the knowledge collection (PLAN.md 6) ---
    edu_sharing_base_url: str = Field(
        "https://repository.staging.openeduhub.net/edu-sharing/rest",
        description="REST root of the edu-sharing repository; empty disables collections",
    )
    edu_sharing_repositories: str = Field(
        "repository.staging.openeduhub.net,redaktion.openeduhub.net",
        description="Comma separated hosts a request may name as repository of its node_id (D45), besides the "
        "configured one; over https, and nodes of these are read without credentials",
    )
    edu_sharing_user: str = Field(
        "",
        description="Optional Basic-Auth user, such as a WLO guest account: every read of the configured repository "
        "carries it, nodes included (D112); anonymous reads otherwise",
    )
    edu_sharing_password: str = Field("", description="Optional Basic-Auth password")
    edu_sharing_timeout_s: float = Field(30.0, ge=1.0, description="Timeout per repository request")
    collection_cache_ttl_s: int = Field(3600, ge=0, description="Cache of collection metadata and listings")
    index_copy_dir: Path | None = Field(
        None,
        description="Directory on the pod's local disk the API copies lehrplan.db, wikidata.db and gnd.db into and "
        "reads them from, once per version: pods on several nodes then read no SQLite over the network and need the "
        "volumes for reading only (D113). Empty: the files are read in place, as with Compose on one host",
    )
    templates_dir: Path | None = Field(
        None,
        description="Directory of the custom templates, such as a ConfigMap; empty: templates in STATE_DIR (D113)",
    )
    wlo_cache_path: Path | None = Field(
        None,
        description="File of the repository cache; empty: wlo_cache.db in STATE_DIR. Several pods on one shared volume "
        "give each a path of its own, an emptyDir, so no two write one SQLite file over the network (D109)",
    )
    collection_max_items: int = Field(0, ge=0, description="Optional cap of listed materials per list; 0 = all (D23)")
    material_text_cache_ttl_s: int = Field(7 * 86_400, ge=0, description="Cache of extracted material texts")
    knowledge_max_materials: int = Field(30, ge=1, le=200, description="Materials read for the knowledge collection")
    knowledge_max_chars: int = Field(20_000, ge=500, description="Characters kept per material text")
    knowledge_concurrency: int = Field(4, ge=1, le=8, description="Parallel text fetches from the repository")

    # --- LLM (optional, via b-api) -------------------------------------------------------------
    llm_enabled: bool = Field(False, description="Enable b-api usage at all")
    llm_extraction_candidates: int = Field(
        8,
        ge=1,
        le=20,
        description="Paragraphs offered per block with extraction=llm: all the rules assigned, then the next best "
        "up to this number",
    )
    llm_fast_sections: str = Field("sc26_1,sc26_11", description="Slots the LLM writes with generation=llm-fast")
    b_api_key: str = Field(
        "",
        description="The service's own b-api key, sent as X-API-KEY header; with B_API_KEY_SOURCE=request only for a "
        "request that brings none",
    )
    b_api_key_source: KeySource = Field(
        "auto",
        description="Whose key the LLM calls carry: auto (D122, the default), the delegation token of a request that "
        "brings one from the b-api's proxy (Bearer bdt_…, or B_API_DELEGATION_HEADER), else B_API_KEY - both ways of "
        "running without a setting; env, the service's B_API_KEY, for a service the b-api does not "
        "front; delegation (D117), behind the b-api's proxy with forwardDelegation, the delegation token of the "
        "request (Authorization, or B_API_DELEGATION_HEADER) sent back unchanged, never X-API-Key and never "
        "B_API_KEY - a request without a token runs without the LLM; request (D105, the b-api's former way), the "
        "key the b-api passes on - Authorization, else X-API-Key (only Authorization while API_KEYS is set) - and "
        "B_API_KEY for a request without one",
    )
    b_api_delegation_header: str = Field(
        "",
        description="With B_API_KEY_SOURCE=auto or delegation: the header the b-api's proxy entry names as "
        "delegationHeader, "
        "which carries the raw token; empty takes Authorization: Bearer, the b-api's default",
    )
    b_api_base_url: str = Field(
        "", description="b-api host, no path; empty takes the one belonging to EDU_SHARING_BASE_URL"
    )
    b_api_provider: Provider = Field(
        "openai",
        description="b-api provider: openai, academiccloud, or router - the b-api's routing over a route set up "
        "beforehand, globally or for the key (B_API_ROUTE, D97)",
    )
    b_api_model: str = Field(
        DEFAULT_B_API_MODEL,
        description="Model id at the selected provider (D44); empty takes the default. With the router the model "
        "family of the route: its parameters are what the service sends",
    )
    b_api_route: str = Field(
        "",
        description="LLM route of the b-api (D97, D118): set, every LLM call goes to the router "
        "(/api/v1/llm/router/...) with this name in the field model, whatever B_API_PROVIDER says, and B_API_MODEL "
        "names the family of its parameters; empty, the model B_API_MODEL goes to B_API_PROVIDER "
        "(/api/v1/llm/<provider>/...) - with B_API_PROVIDER=router to a route named like the model. provider/model "
        "reaches that model without a route, without falling back",
    )
    b_api_response_cache: bool = Field(
        False,
        description="Let the b-api answer a request it has seen word for word from its store (D70). Off: every call "
        "carries a safety_identifier of its own, so the answer is new; the provider's prompt cache stays in use",
    )
    llm_timeout_s: int = Field(120, ge=10, description="Timeout per LLM request")
    llm_max_concurrency: int | None = Field(
        None,
        ge=1,
        le=64,
        description="Parallel LLM requests per worker process; empty takes the provider's default (openai 20, "
        "academiccloud 2, router 20)",
    )
    llm_attempts: int = Field(
        3, ge=1, le=6, description="Attempts per LLM request (429/502/503/504, connection errors)"
    )
    llm_reasoning_effort: str = Field(
        "low",
        description="Reasoning models (GPT-5, GPT-6, o-series): reasoning_effort of every question "
        "LLM_REASONING_EFFORTS does not name",
    )
    llm_reasoning_efforts: str = Field(
        DEFAULT_REASONING_EFFORTS,
        description="Reasoning models: the questions with a reasoning_effort of their own, as prompt=effort, comma "
        "separated; the shipped ones answered as well without thinking (M59)",
    )
    llm_verbosity: str = Field("low", description="Reasoning models (GPT-5, GPT-6, o-series): verbosity (D25)")
    llm_temperature: float = Field(0.2, ge=0.0, le=2.0, description="Classic models only (reasoning models reject it)")
    llm_max_tokens_per_request: int = Field(
        60_000,
        ge=100,
        description="Budget guard per request in the profiles llm-free and balanced - a compendium, or part 1 and "
        "the pairs of /qa together; both switches on llm spend up to about 37,000 tokens (D33)",
    )
    llm_max_tokens_per_request_best_quality: int = Field(
        200_000,
        ge=100,
        description="Budget guard per request in the profiles best-quality, best-quality-generated and "
        "best-coverage-generated (D59, D69, D102): article choice, matcher llm and the writing; the check of part 2 "
        "has its own (LLM_MAX_TOKENS_CURRICULUM_CHECK, D94). On the widest topic, Demokratie with about 400 "
        "paragraphs, part 1 took 109,100 tokens in best-quality-generated and 132,100 in best-coverage-generated with "
        "the tenfold block budget (M86; 74,200 and 96,000 with the template's)",
    )
    llm_max_tokens_curriculum_check: int = Field(
        400_000,
        ge=100,
        description="Budget guard of the LLM check of part 2 (curriculum_check=llm) per request, beside the request's "
        "own, in the compendium and the curriculum search (D94): the check rates every element the rules found, about "
        "70 to 85 tokens each (M76: Demokratie 819 elements, 66,200 tokens), so 400,000 hold about 4,800 - room for "
        "the curricula of more states and levels (Jan, 2026-10-08: 'möglichst nichts verlieren'). Elements beyond it "
        "stay in part 2 unrated, as the rules found them",
    )
    llm_unsupported_sentences: Literal["drop", "mark"] = Field(
        "drop",
        description="LLM sentences without a valid, covering citation: drop them, or keep them marked as conclusions",
    )

    # --- Service -------------------------------------------------------------------------------
    request_timeout_s: int | None = Field(
        None,
        ge=5,
        description="Time budget per request - a compendium, or part 1 and the pairs of /qa together - for LLM "
        "calls and every repository read: the collection and node of the request, part 3, the knowledge collection; "
        "empty takes the provider's default (openai 300 s, academiccloud 600 s, router 300 s)",
    )
    rate_limit: int = Field(
        0,
        ge=0,
        description="Requests per minute and client on the generating endpoints (per worker); 0, the default, sets "
        "none: the b-api limits per key, and behind it every request comes from its address (D104)",
    )
    request_body_max_bytes: int = Field(
        1_000_000,
        ge=10_000,
        description="Bound of a request body; a larger one is a 413 before it is read. POST /api/v2/compendium and "
        "PUT /api/v2/templates/{id} take up to 13,000,000 bytes (existing_markdown, a whole template)",
    )
    admin_token: str = Field("", description="Token for admin endpoints; empty disables them")
    api_keys: str = Field(
        "",
        description="Comma-separated keys; once set, every endpoint that works under a profile wants one of them "
        "in X-API-Key (401 otherwise). Empty: those endpoints answer everyone",
    )
    api_docs_enabled: bool = Field(True, description="Serve /docs, /redoc and /openapi.json")
    ui_enabled: bool = Field(
        False,
        description="Serve the review page at /ui/ (D66), where people check the answers of every endpoint in the "
        "browser. It calls the endpoints with the key its reader enters, so API_KEYS guards it as it guards them",
    )
    metrics_enabled: bool = Field(True, description="Serve GET /metrics for Prometheus")
    public_port: int = Field(
        DEFAULT_PUBLIC_PORT,
        ge=1,
        le=65535,
        description="Port of the API that python -m app.serve listens on. In a container the default is right: several "
        "services on one host differ in the host ports (API_BIND, INTERNAL_BIND); outside one each takes ports of its "
        "own. Not API_PORT: Kubernetes sets that name in every pod beside a Service called api (D111)",
    )
    internal_port: int = Field(
        9000,
        ge=0,
        le=65535,
        description="Port of /health, /ready, /metrics and the status endpoints, beside PUBLIC_PORT (D110): they "
        "answer there only, and the cluster reaches every path on it. 0 serves everything on PUBLIC_PORT, as before",
    )
    metrics_token: str = Field("", description="Bearer token GET /metrics requires; empty = no token")

    @field_validator("log_level")
    @classmethod
    def _known_level(cls, value: str) -> str:
        """A level of Python's logging in any case, WARN for WARNING. An unknown one passed: the updaters stopped at
        their start, and the API's workers raised while the app was built and were started again without end (logging
        review of 2026-10-08)."""
        level = value.strip().upper()
        level = "WARNING" if level == "WARN" else level
        if level not in LOG_LEVELS:
            raise ValueError(f"LOG_LEVEL kennt nur {', '.join(LOG_LEVELS)}")
        return level

    @field_validator("b_api_delegation_header")
    @classmethod
    def _header_name(cls, value: str) -> str:
        name = value.strip()
        if name and not _HEADER_NAME.fullmatch(name):
            raise ValueError("B_API_DELEGATION_HEADER muss ein Header-Name sein (Buchstaben, Ziffern, Bindestrich)")
        if name.lower() in ("authorization", "x-api-key"):
            # Authorization is the default: named, its "Bearer …" went back as "Bearer Bearer …". X-API-Key would take
            # a caller's key as the token, the path D117 closes (review of 2026-11-27)
            raise ValueError(f"B_API_DELEGATION_HEADER={name}: für Authorization leer lassen; X-API-Key ist kein Token")
        return name

    @field_validator("edu_sharing_base_url")
    @classmethod
    def _no_credentials_in_address(cls, value: str) -> str:
        # httpx sends a name and password written into the address, and the address reaches 404 texts, the links of
        # part 3 and the log (audit 2026-10-15)
        if "@" in urlparse(value.strip()).netloc:
            raise ValueError(
                "EDU_SHARING_BASE_URL nennt Zugangsdaten; sie gehören in EDU_SHARING_USER und EDU_SHARING_PASSWORD"
            )
        return value

    @field_validator("admin_token", "metrics_token", "api_keys")
    @classmethod
    def _long_enough(cls, value: str, info: ValidationInfo) -> str:
        if info.field_name != "api_keys":  # a secret file's line break matched no header (audit 2026-10-16)
            value = value.strip()
        secrets = _split_csv(value) if info.field_name == "api_keys" else [value] if value else []
        if any(len(secret) < MIN_SECRET_CHARS for secret in secrets):
            name = (info.field_name or "").upper()
            raise ValueError(
                f"{name} braucht mindestens {MIN_SECRET_CHARS} Zeichen je Wert, etwa aus openssl rand -hex 32"
            )
        return value

    @model_validator(mode="after")
    def _two_ports(self) -> Settings:
        if self.internal_port == self.public_port:
            raise ValueError(
                f"INTERNAL_PORT darf nicht der Port der API sein ({self.public_port}, PUBLIC_PORT); 0 schaltet ihn ab"
            )
        return self

    @model_validator(mode="before")
    @classmethod
    def _empty_is_the_default(cls, data: Any) -> Any:
        # A panel or a .env writes an entry left blank as VAR=, and whoever enters nothing gets the default (Jan,
        # 2026-09-28). Read as "", 34 of 67 settings refused it and stopped all five containers, 20 took it for their
        # value (audit 2026-09-28, BE-13). Not env_ignore_empty: that falls through to the .env file, and a secret
        # compose empties for the sidecars would come back from there.
        if not isinstance(data, dict):
            return data
        # Blanks entered for a choice are that choice: kept, "   " was a repository address or a model name
        return {
            name: "" if _blank(value) else value
            for name, value in data.items()
            if name in EMPTY_IS_A_CHOICE or not _blank(value)
        }

    @property
    def llm_concurrency(self) -> int:
        """LLM_MAX_CONCURRENCY, else the provider's default."""
        if self.llm_max_concurrency is not None:
            return self.llm_max_concurrency
        return PROVIDER_CONCURRENCY[self.b_api_endpoint_provider]

    @property
    def request_time_limit_s(self) -> int:
        """REQUEST_TIMEOUT_S, else the provider's default."""
        if self.request_timeout_s is not None:
            return self.request_timeout_s
        return PROVIDER_REQUEST_TIMEOUT_S[self.b_api_endpoint_provider]

    @property
    def b_api_endpoint_provider(self) -> str:
        """The provider part of the URL the LLM calls go to: router once B_API_ROUTE is set (D118), else
        B_API_PROVIDER. Concurrency and time limit follow it: a route of the service bundles OpenAI models."""
        return endpoint_provider(self.b_api_provider, self.b_api_route)

    @property
    def b_api_route_name(self) -> str:
        """The route the router gets (D97): B_API_ROUTE, else one named like B_API_MODEL; "" for the other providers,
        which take the model itself. The rule lives in app/llm/routing.py, which the client follows too (D98)."""
        return route_name(self.b_api_provider, self.b_api_model, self.b_api_route)

    @property
    def api_key_list(self) -> list[str]:
        return _split_csv(self.api_keys)

    @property
    def b_api_url(self) -> str:
        """The b-api to call: the configured one, otherwise the one belonging to the repository."""
        return self.b_api_base_url or b_api_for(self.edu_sharing_base_url)

    @property
    def zim_required_ids(self) -> list[str]:
        return _split_csv(self.zim_required)

    @property
    def zim_path_list(self) -> list[Path]:
        return [Path(p) for p in _split_csv(self.zim_paths)]

    @property
    def zim_download_host_list(self) -> list[str]:
        return _split_csv(self.zim_download_hosts)

    @property
    def zim_manifest_path(self) -> Path:
        return Path(self.config_dir) / "zim_subscriptions.yaml"

    @property
    def lehrplan_db_path(self) -> Path:
        return Path(self.state_dir) / "lehrplan.db"

    @property
    def edu_sharing_allowed_hosts(self) -> frozenset[str]:
        """Hosts a request may name as repository: the allowlist and the configured repository (D45)."""
        configured = urlparse(self.edu_sharing_base_url).hostname if self.edu_sharing_base_url else None
        return frozenset(host.lower() for host in [*_split_csv(self.edu_sharing_repositories), configured] if host)

    @property
    def wikidata_db_path(self) -> Path:
        """The local Wikidata index (D43), written by ``compendium wikidata sync`` (D64) or ``build``."""
        return Path(self.state_dir) / "wikidata.db"

    @property
    def gnd_db_path(self) -> Path:
        """The local GND index (D65), written by ``compendium gnd sync`` or ``build``."""
        return Path(self.state_dir) / "gnd.db"

    @property
    def subjects_path(self) -> Path:
        return Path(self.config_dir) / "subjects.yaml"

    @property
    def custom_templates_dir(self) -> Path:
        """TEMPLATES_DIR, else templates in STATE_DIR."""
        return self.templates_dir or Path(self.state_dir) / "templates"

    @property
    def collection_cache_path(self) -> Path:
        """The repository cache: WLO_CACHE_PATH, else wlo_cache.db in STATE_DIR."""
        return self.wlo_cache_path or Path(self.state_dir) / "wlo_cache.db"

    @property
    def llm_fast_section_ids(self) -> list[str]:
        return _split_csv(self.llm_fast_sections)

    @property
    def llm_reasoning_effort_by_prompt(self) -> dict[str, str]:
        """LLM_REASONING_EFFORTS as prompt id -> effort; an entry that is not prompt=effort is left out, the start
        names it."""
        return parse_reasoning_efforts(self.llm_reasoning_efforts)[0]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the cached settings instance."""
    return Settings()
