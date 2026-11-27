# Plan: Delegations-Token, Route oder Modell, Leitfaden-Stand November 2026

Stand 26.11.2026 · Basis `main` @ `3563da4` (Release 2.26.1) · Ziel Release 2.27.0 · Entscheidungen D117 bis D121

## Ziel

Der Dienst läuft hinter der umgestellten b-api (Delegations-Token `bdt_…`, `forwardDelegation`), weiter auch ohne
b-api mit eigenem Schlüssel, und nimmt eine LLM-Route, sobald eine eingetragen ist, sonst wie bisher ein Modell.

## Kontext

Die b-api reicht seit dem 10.11.2026 keinen Schlüssel mehr an Dienste weiter, sondern ein Delegations-Token mit der
eingefrorenen Person (Leitfaden für Dienste, Confluence-Fassung 17.–19.11.2026, Kapitel 2.2 und 7). Der Dienst
reicht heute mit `B_API_KEY_SOURCE=request` weiter, was in `Authorization` ankommt, nimmt aber auch `X-API-Key` der
Anfrage und fällt auf den eigenen `B_API_KEY` zurück; eine Route nimmt er nur mit `B_API_PROVIDER=router`. Die Prüfung
vom 26.11.2026 nannte dazu: Längengrenze 1.024 Zeichen, NetworkPolicy standardmäßig an, keine Thread-Grenzen, Qwen-Stufen
in der Route bei GPT-Parametern, 503 für dauerhafte Fehler, `trace_id` nur im Header, Doku mit `forwardApiKey`.

## Entscheidungen (mit Jan, 26.11.2026)

| Nr. | Entscheidung |
|---|---|
| D117 | Neuer Modus `B_API_KEY_SOURCE=delegation`: nur `Authorization: Bearer …` (oder `B_API_DELEGATION_HEADER`), nie `X-API-Key` der Anfrage, nie `B_API_KEY`. `env` und `request` bleiben unverändert (abwärtskompatibel). Vorgabe im Helm-Chart `delegation`, in Compose und `.env.example` weiter `env` |
| D118 | Route oder Modell: Steht `B_API_ROUTE` drin, geht jeder LLM-Aufruf an den Router (`/api/v1/llm/router/…`, `model` = Route), gleich welcher `B_API_PROVIDER`; sonst an `/api/v1/llm/<B_API_PROVIDER>/…` mit `B_API_MODEL`. `B_API_MODEL` nennt auch hinter einer Route die Parameterfamilie. `B_API_PROVIDER=router` ohne Route bleibt wie bisher (Route gleich `B_API_MODEL`). Route-Datei nur noch mit gpt-6-luna und gpt-5.6-luna |
| D119 | Dauerhafte Lücken der Konfiguration antworten mit 422 statt 503 (kein LLM eingerichtet, kein Repository, kein erzeugbarer Teil); jede Fehlerantwort trägt `trace_id` im JSON |
| D120 | NetworkPolicy im Chart standardmäßig aus; die Peers bleiben als Beispiel, bis T6 die Namespaces nennt |
| D121 | `OMP_NUM_THREADS` und `OPENBLAS_NUM_THREADS` nach Messung M93 setzen (Chart, Compose, Image); bis zur Messung kein Wert |

## Umfang

Im Umfang:
- Modus `delegation` mit optionalem `B_API_DELEGATION_HEADER`, Längengrenze des Tokens 8.192 Zeichen
- Route vor Modell, Endpunkte und Grenzen nach dem tatsächlich gerufenen Endpunkt
- Route-Datei ohne Qwen
- 422 für Konfigurationslücken, `trace_id` in Fehlerantworten
- Chart: `delegation`, `B_API_KEY` nicht mehr im Secret-Beispiel, NetworkPolicy aus, Thread-Grenzen nach M93
- Doku: Leitfaden aus Confluence übernommen (Kapitel 1 bis 8), Steckbrief mit neuen Zeilen, aufrufe, konfiguration,
  betrieb (Updates 2.27.0), anforderungen, README, `.env.example`, Beschreibungen in `/docs`, Grafiken, Architektur

Nicht im Umfang (bleibt offen, im Steckbrief genannt):
- Lesen im Repository über die b-api mit Person (heute direkt mit Gastkonto; die b-api hat keine Kinderliste)
- Ein echter Test mit Token über `/bapi/**` (braucht den Proxy-Eintrag und Jans edu-sharing-Sitzung)
- Asynchrone Jobs, P50/P90 je Funktion, Modelle aus dem Image, Routenklasse in der Startzeile des Request-Logs

## Ansatz

Bestehende Bausteine erweitern, keine neue Schicht:
- Der Schlüssel der Anfrage bleibt `RequestKey` in der Kontextvariablen (`app/llm/credentials.py`); `delegation` ist
  ein dritter Weg in `offered_key`, der nur `Authorization` (oder den eingestellten Header) liest.
- Die Garantie „nie der eigene Schlüssel“ entsteht in `build_llm`: im Modus `delegation` bekommt `BApiClient` keinen
  eigenen Schlüssel. Ohne Schlüssel der Anfrage meldet der Client `NO_KEY`, die Anfrage läuft nach D106 ohne LLM.
- Route vor Modell: eine Funktion `endpoint_provider(provider, route)` in `app/llm/routing.py`, die `router` liefert,
  sobald eine Route steht; `route_name` nimmt die Route unabhängig vom Anbieter. Client-URLs, Parallelität und Frist
  folgen dem Endpunkt.

## Architektur

### Dateien

| Datei | Änderung |
|---|---|
| `app/settings.py` | `b_api_key_source` um `delegation`; neu `b_api_delegation_header`; `b_api_endpoint_provider`; Parallelität und Frist nach Endpunkt; Beschreibungen |
| `app/llm/routing.py` | `route_name` (Route vor Modell), neu `endpoint_provider` |
| `app/llm/credentials.py` | `offered_key(..., mode, delegation_header)`; `MAX_KEY_CHARS` 8.192 |
| `app/api/b_api_key.py` | Modus und Header an `offered_key` |
| `app/llm/client.py` | `provider` = Endpunkt; Meldungen nennen Route oder Modell |
| `app/wiring.py` | `build_llm` ohne eigenen Schlüssel in `delegation`; Startwarnungen; `NO_KEY`-Text je Modus |
| `app/api/health.py` | `key.source` zeigt `delegation`; `endpoint` (router oder Anbieter) |
| `app/api/domain_errors.py`, `app/api/v2/collections.py` | 422 statt 503 für Konfigurationslücken |
| `app/api/errors.py`, `app/api/domain_errors.py` | `trace_id` im JSON |
| `deploy/b-api/route-kompendium.json` | zwei Stufen, `maxAttempts` 2 |
| `deploy/helm/…/values.yaml`, Templates | `delegation`, Secrets, NetworkPolicy aus, Threads |
| `Dockerfile`, `docker-compose.yml`, `.env.example` | Threads (nach M93), neue Variablen |
| Doku | siehe Phase 4 |

### Datenfluss Schlüssel (Modus `delegation`)

```
b-api-Proxy ──Authorization: Bearer bdt_…──▶ take_b_api_key ─▶ offered_key(mode="delegation")
                                                         │  RequestKey("Authorization", "Bearer bdt_…")
                                                         ▼
LLM-Aufruf ─▶ BApiClient._key_header() ─▶ {"Authorization": "Bearer bdt_…"}  (eigener Schlüssel: keiner)
ohne Token ─▶ request_key() None, self._key "" ─▶ NO_KEY ─▶ Anfrage ohne LLM (D106), Hinweis im Audit
```

### Schnittstellen

```python
# app/llm/routing.py
def route_name(provider: str, model: str, route: str) -> str:
    """B_API_ROUTE whenever set (D118); with the router and no route one named like the model; "" otherwise."""


def endpoint_provider(provider: str, route: str) -> str:
    """The provider segment of the URL: "router" once a route is set (D118), else the configured provider."""


# app/llm/credentials.py
KeySource = Literal["env", "request", "delegation"]


def offered_key(
    headers: Mapping[str, str],
    *,
    own_x_api_key: bool = False,
    mode: KeySource = "request",
    delegation_header: str = "",
) -> RequestKey | None: ...
```

Settings (Env): `B_API_KEY_SOURCE` = `env` | `request` | `delegation`; `B_API_DELEGATION_HEADER` (leer = Authorization).

## Nichtfunktionales

- Sicherheit: In `delegation` verlässt kein eigener Schlüssel den Dienst (Test prüft jeden ausgehenden Header). Das Token
  wird nie geloggt (bestehende Schwärzung `_redact` gilt weiter), nie geparst, nur pro Anfrage gehalten.
- Abwärtskompatibel: `env` und `request` verhalten sich wie in 2.26.1. Einzige Verhaltensänderungen für Betreiber:
  eine gesetzte `B_API_ROUTE` gilt jetzt auch ohne `B_API_PROVIDER=router`; 422 statt 503 für Konfigurationslücken;
  Chart ohne NetworkPolicy. Alle drei stehen in `docs/betrieb.md` (Updates) und im Änderungsprotokoll.
- Beobachtbarkeit: `/health` nennt `key.source` und den Endpunkt; Startlog nennt Modus und Ziel (Route oder Modell).

## Risiken

| Risiko | Gegenmittel |
|---|---|
| Echtes `bdt_…`-Token länger als gedacht oder mit Zeichen außerhalb von ASCII | Grenze 8.192, Zeichenprüfung bleibt; Test mit 2.000 Zeichen; Probe auf Staging, sobald der Proxy-Eintrag steht |
| Betreiber hat `B_API_ROUTE` ohne `router` gesetzt und erwartete das Modell | Startlog nennt das Ziel; Updates-Zeile in `betrieb.md` |
| `delegation` ohne Proxy davor: nie ein LLM | Startwarnung, wenn `B_API_KEY` gesetzt ist und unbenutzt bleibt; `NO_KEY`-Text nennt `forwardDelegation` |
| Thread-Grenze macht Teil 1 langsamer | erst M93, dann setzen (Jans Regel: erst messen, dann einbauen) |
| Leitfaden-Übernahme verliert Repo-eigene Inhalte (Grafiken, Praxis) | Grafiken behalten und anpassen, Praxis-Abschnitte je Kapitel neu gegen den Code schreiben |

## Offene Fragen

Keine für die Umsetzung. Offen außerhalb des Codes (Steckbrief, Kapitel 8 des Leitfadens): Proxy-Eintrag mit
`forwardDelegation` und `delegationScopes: llm`, freigegebene Header (Anfrage: `X-B3-*`, `traceparent`, `tracestate`,
`x-client-trace-id`; Antwort: `X-B3-TraceId`), Namespaces für die NetworkPolicy, echter Token-Test.

---

## Aufgaben

### Phase 1 – Schlüssel und Delegation (D117)

Schritt 0: `/better-coding-workflow` laden.

**Aufgabe 1: `delegation` in `offered_key`**
- Dateien: `app/llm/credentials.py`, Test `tests/test_b_api_request_key.py`
- Tests zuerst (müssen scheitern):
  - `delegation` nimmt `Authorization: Bearer bdt_<2.000 Zeichen>` unverändert
  - `delegation` übergeht `X-API-Key` (Ergebnis `None`)
  - `delegation` mit `delegation_header="X-Bapi-Delegation"` liest den rohen Wert und liefert
    `RequestKey("Authorization", "Bearer <wert>")`; fehlt er, gilt `Authorization`
  - `Basic …` in `Authorization` bleibt kein Schlüssel; über 8.192 Zeichen → `UnusableKeyError`
- Umsetzung: `MAX_KEY_CHARS = 8192`; Parameter `mode`, `delegation_header`; in `delegation`
  `names = (AUTHORIZATION,)`, vorher der eingestellte Header (Wert ohne Schema, gleiche Zeichen- und Längenprüfung,
  gesendet als `Bearer <wert>`).
- Prüfen: `HOST=127.0.0.1 .venv/Scripts/python -m pytest -q tests/test_b_api_request_key.py`

**Aufgabe 2: Einstellungen**
- Dateien: `app/settings.py`, `.env.example`, Test `tests/test_settings*.py` (vorhandene Datei finden)
- Tests: `B_API_KEY_SOURCE=delegation` wird angenommen; `B_API_DELEGATION_HEADER` nur Zeichen eines Header-Namens
  (`[A-Za-z0-9-]+`), sonst Startfehler; leer = Authorization.
- Umsetzung: `Literal["env", "request", "delegation"]`, Beschreibung je Modus; Feld `b_api_delegation_header`.

**Aufgabe 3: Abhängigkeit der App**
- Datei: `app/api/b_api_key.py`, Test `tests/test_b_api_request_key.py` (App-Ebene)
- Test: Anfrage mit Token im Modus `delegation` → ausgehender LLM-Aufruf trägt genau `Authorization` mit demselben
  Wert und kein `X-API-KEY` (bestehenden Fake-Transport der Tests nutzen).
- Umsetzung: Modus `request` oder `delegation` → `offered_key(..., mode=…, delegation_header=…)`.

**Aufgabe 4: nie der eigene Schlüssel**
- Dateien: `app/wiring.py`, Test `tests/test_wiring*.py` bzw. `tests/test_b_api_request_key.py`
- Tests: `delegation` mit gesetztem `B_API_KEY` → `BApiClient` ohne eigenen Schlüssel, keine Modellprüfung beim
  Start, Warnung „B_API_KEY bleibt in delegation unbenutzt“; Anfrage ohne Token → Antwort ohne LLM mit `NO_KEY`-Hinweis,
  kein ausgehender Aufruf.
- Umsetzung: `build_llm`: `own_key = "" if settings.b_api_key_source == "delegation" else settings.b_api_key`;
  Bedingung „ohne Schlüssel kein LLM“ nur noch für `env`; `warn_about_request_keys` für beide Modi, Texte je Modus;
  `NO_KEY` in `delegation`: „kein Delegations-Token: Aufruf nicht über den Proxy der b-api oder forwardDelegation aus“.

**Aufgabe 5: `/health`**
- Datei: `app/api/health.py`, Test `tests/test_health*.py`
- Test: `components.llm.key.source == "delegation"`, `own_key` false auch bei gesetztem `B_API_KEY`.

### Phase 2 – Route oder Modell (D118)

Schritt 0: `/better-coding-workflow` laden.

**Aufgabe 6: Regel**
- Dateien: `app/llm/routing.py`, Test `tests/test_llm_routing.py`
- Tests: `route_name("openai", "gpt-6-luna", "kompendium") == "kompendium"`; `route_name("openai", m, "") == ""`;
  `route_name("router", "gpt-6-luna", "") == "gpt-6-luna"`; `endpoint_provider("openai", "kompendium") == "router"`;
  `endpoint_provider("academiccloud", "") == "academiccloud"`.
- Umsetzung:
  ```python
  def route_name(provider: str, model: str, route: str) -> str:
      if route.strip():
          return route.strip()
      return model if provider == ROUTER else ""


  def endpoint_provider(provider: str, route: str) -> str:
      return ROUTER if route.strip() else provider
  ```

**Aufgabe 7: Client und Einstellungen folgen dem Endpunkt**
- Dateien: `app/llm/client.py` (Konstruktor: `self.provider = endpoint_provider(provider, route)`),
  `app/settings.py` (`b_api_endpoint_provider`; `llm_concurrency` und `request_time_limit_s` danach), Tests
  `tests/test_llm_client.py`, `tests/test_settings*.py`
- Tests: Route gesetzt → Chat an `…/api/v1/llm/router/chat/completions` mit `model` = Route, Modellprüfung an
  `…/router/models`; ohne Route → `…/api/v1/llm/openai/…` mit `model` = `B_API_MODEL`; Parameterfamilie in beiden
  Fällen nach `B_API_MODEL` (`max_completion_tokens`, `reasoning_effort`).
- Startlog: „LLM über Route kompendium (Parameter wie gpt-6-luna)“ bzw. „LLM über openai/gpt-6-luna“.

**Aufgabe 8: Route-Datei**
- Datei: `deploy/b-api/route-kompendium.json`
- Umsetzung: Stufe 0 `oa-gpt6-luna`, Stufe 1 `oa-gpt56-luna`, `maxAttempts` 2, Beschreibung ohne Qwen; ein Test liest
  die Datei und prüft: nur Modelle der GPT-Familie, `maxAttempts` gleich Zahl der Deployments.

### Phase 3 – Fehler, Chart, Threads (D119 bis D121)

Schritt 0: `/better-coding-workflow` laden.

**Aufgabe 9: 422 für Konfigurationslücken**
- Dateien: `app/api/domain_errors.py` (`LlmNotConfiguredError`, `RepositoryUnavailableError`,
  `PartsUnavailableError` → 422), `app/api/v2/collections.py:65` → 422; `responses=` der Routen und `docs`-Texte;
  Tests `tests/test_domain_errors.py` und die Tests, die heute 503 erwarten (per `grep -rn "503" tests` finden).
- Bleiben 503 (vorübergehend): Archive nicht geladen, Admin-Sperren, `/ready`, `/entities` ohne laufende Methode.

**Aufgabe 10: `trace_id` in Fehlerantworten**
- Dateien: `app/api/errors.py` (`http_error`, `validation_error`, `_unreadable_body`), `app/api/domain_errors.py`;
  Test neu `tests/test_error_trace_id.py`
- Test: 404, 422, 413 und eine Domänenfehler-Antwort tragen `{"detail": …, "trace_id": "<32 hex>"}`, gleich dem
  Header `X-B3-TraceId`; mit eingehendem `X-B3-TraceId` dessen Wert.
- Umsetzung: kleine Hilfe `error_body(detail) -> dict` mit `app.tracing.trace_id()`; `trace_id` nur, wenn vorhanden.

**Aufgabe 11: Helm-Chart**
- Dateien: `deploy/helm/compendious-text-generator/values.yaml`, Templates, `README.md` des Charts,
  Test `tests/test_helm_chart.py`
- Tests: Standard-Rendering ohne NetworkPolicy; mit `networkPolicy.enabled=true` wie bisher; `api.env` enthält
  `B_API_KEY_SOURCE: delegation`; das Secret-Beispiel listet `B_API_KEY` nicht mehr (Kommentar: nur ohne b-api);
  `B_API_ROUTE` als Kommentar mit Erklärung „steht eine Route drin, gilt sie“.
- Umsetzung: `networkPolicy.enabled: false`, Kommentar „erst einschalten, wenn T6 die Namespaces nennt“.

**Aufgabe 12: Messung M93 und Thread-Grenzen**
- Messung (vor jeder Änderung): Image bauen, Einmal-Container mit zwei Workern, je Lauf dieselben 9 Themen
  (`--fixed-corpus`), `llm-free` und gleichzeitig 5 Anfragen; Varianten `OMP_NUM_THREADS`/`OPENBLAS_NUM_THREADS`
  ungesetzt, `1`, `2`; Reihenfolge einmal getauscht (Reihenfolge-Effekt). Messwerte: Dauer je Anfrage (Median, P90),
  CPU-Kerne, RSS. Ergebnis als M93 ins Messprotokoll.
- Danach: Wert mit dem besten Verhältnis aus Zeit und CPU als Vorgabe in Chart (`api.env`), Compose (`environment`)
  und Steckbrief; ohne Vorteil `1` je Worker (Leitfaden: Threads passend zum Limit). Entscheidung D121.

### Phase 4 – Doku, Grafiken, Release-Vorbereitung

Schritt 0: `/better-coding-workflow` laden.

**Aufgabe 13: Leitfaden aus Confluence**
- Dateien: `docs/uebergabe/leitfaden-dienste.md`, `docs/uebergabe/leitfaden/*.md` (neu dazu `02-4-b-api-heute.md`,
  `07-anpassungen.md`, `08-offene-punkte.md`)
- Inhalt: Text der Confluence-Fassung vom 17.–19.11.2026 je Kapitel; Praxis-Abschnitte neu gegen 2.27.0 (Modus
  `delegation`, Route vor Modell, 422, NetworkPolicy aus); Kapitel 7 markiert die Punkte von Kompendiale Texte als
  erledigt, soweit gebaut.

**Aufgabe 14: Grafiken**
- Datei: `docs/uebergabe/steckbrief_grafiken.py`, PNG per Edge headless (Faktor 2)
- `leitfaden_proxy`: Weg über `/bapi/**`, Token `bdt_…` statt Schlüssel, Rückruf mit demselben Token, gültig bis zur
  Antwort; `leitfaden_bapi`: `forwardDelegation` statt `forwardApiKey`; `leitfaden_routing`: zwei Stufen.
- Architektur: `systemuebersicht.json` (b-api-Proxy „reicht Token weiter“, Karte „b-api-Schlüssel“ → Delegation),
  neu erzeugen (archify, Klon mit GitHub-origin), helles PNG für den Steckbrief.

**Aufgabe 15: Übrige Doku**
- `docs/uebergabe/steckbrief.md`: Proxy-Eintrag `forwardDelegation`, `delegationScopes: llm`, freigegebene Header;
  neue Zeilen „Kurzbeschreibung“ (zwei Sätze, gleich `SUMMARY`), „Ruft selbst die b-api?“ (ja, nur LLM, keine Person
  nötig), „Abhängigkeiten“ mit Eintrag für die Kompatibilitätsmatrix; Begründungen für 300 s synchron, 6 Gi und
  Modelle im Image; Routing-Zeile mit zwei Stufen; Threads nach M93.
- `docs/uebergabe/aufrufe.md` (Über die b-api: Token), `konfiguration.md`, `anforderungen.md` (Abschnitt 2),
  `README.md` (D105-Abschnitt um D117), `docs/betrieb.md` (Updates 2.27.0, Fehlersuche), `.env.example`,
  `PLAN.md` (D117 bis D121), `CHANGELOG.md` (2.27.0), Beschreibungen in `/docs` (Settings und Fehlerantworten).

**Aufgabe 16: Version 2.27.0 vorbereiten** (Tag erst auf Jans Wort)
- `app/__init__.py`, `pyproject.toml`, `uv.lock`, `Chart.yaml`, Chart-README, Steckbrief-Kopf.

## Prüfplan

| Anforderung | Nachweis | Erfolg |
|---|---|---|
| `delegation` reicht nur das Token weiter | Tests Aufgaben 1, 3, 4 | ausgehend genau ein `Authorization`, nie `X-API-KEY`, nie `B_API_KEY` |
| abwärtskompatibel | bestehende Tests zu `env` und `request` unverändert grün | keine geänderte Erwartung in diesen Tests |
| Route vor Modell | Tests Aufgaben 6, 7 | URL `router` mit Route, sonst Anbieter mit Modell |
| 422 und `trace_id` | Tests Aufgaben 9, 10 | Status und Feld wie erwartet |
| Chart | `tests/test_helm_chart.py`, CI-Job `chart` (helm lint, kubeconform) | grün |
| Image | `docker build`, `scripts/smoke_image.py --hardened --embeddings`, `/health` im Container | Model2Vec an, Modus und Endpunkt in `/health` |
| gesamte Suite | `HOST=127.0.0.1 .venv/Scripts/python -m pytest -q` (Summenzeile lesen, keine Pipe), `ruff check`, `ruff format --check`, `mypy` | alles grün |
| echter Weg | Aufruf über `/bapi/**` auf Staging (Jan, nach Proxy-Eintrag) | Antwort mit LLM, Kosten auf dem Schlüssel des Aufrufers |

Regressionsrisiken: Tests zu `request` (`tests/test_b_api_request_key.py`), Routing (`tests/test_llm_routing.py`),
Fehlerstatus 503 (alle Tests, die 503 für Konfigurationslücken erwarten), Chart-Tests, Doku-Tests
(`tests/test_docs_*.py`, Erklärung jeder Einstellung).

Review: nach Phase 3 ein Review der Codeänderungen durch einen Subagenten (better-coding-review), nach Phase 4 ein
Abgleich Doku gegen Code; Befunde vor dem Release beheben.
