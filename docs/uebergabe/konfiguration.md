# Konfiguration

[Übergabe](README.md) · Stand 27.11.2026 · Release 2.28.0

Der Dienst liest seine Einstellungen aus Umgebungsvariablen. Docker Compose nimmt sie aus der Datei `.env` neben der
`docker-compose.yml`: die Variablen des Dienstes für alle fünf Container, dazu fünf, die Compose selbst auswertet
(`IMAGE`, `API_BIND`, `INTERNAL_BIND`, `API_MEMORY`, `API_STOP_GRACE_PERIOD`). Eine fehlende Variable nimmt ihre
Vorgabe; die Vorlage [`.env.example`](../../.env.example) listet alle 87 des Dienstes mit ihrer Vorgabe. Die
ausführliche Beschreibung jeder Variable steht im [README](../../README.md), Abschnitt „Konfiguration“.

## Für den Betrieb

Die `.env` entsteht aus der Vorlage; für den Betrieb ändern sich diese Zeilen. Sie folgen dem, was der Testserver heute
nutzt: LLM gpt-6-luna über die b-api, edu-sharing der Staging, Archivprofil `standard`.

```bash
cp .env.example .env && chmod 600 .env
openssl rand -hex 32   # je Schlüssel und Token einmal
```

```dotenv
# Image mit fester Version aus der Registry des GitLab (ein Git-Tag v2.28.0 baut :2.28.0 und :2.28, wie auf GitHub).
IMAGE=<registry>/<pfad>/compendious-text-fastapi:<version>

# LLM
LLM_ENABLED=true
B_API_KEY=<Schlüssel der b-api>

# Zugang: je aufrufendem System ein eigener Schlüssel, kommagetrennt
API_KEYS=<Schlüssel System A>,<Schlüssel System B>
ADMIN_TOKEN=<Token>
METRICS_TOKEN=<Token>
UI_ENABLED=true

# nur hinter einem Reverse-Proxy auf demselben Host
API_BIND=127.0.0.1:8000
FORWARDED_ALLOW_IPS=<Gateway des Compose-Netzes>
```

Geheim sind `B_API_KEY`, `API_KEYS`, `ADMIN_TOKEN`, `METRICS_TOKEN` und, wenn gesetzt, `EDU_SHARING_USER` und
`EDU_SHARING_PASSWORD`: nur in der `.env` auf dem Server, nie im Repository. Die Sidecars bekommen keines davon
(`docker-compose.yml`, `x-no-secrets`). Wechselt der Dienst von der Staging auf die Produktion von edu-sharing, genügt
`EDU_SHARING_BASE_URL=https://redaktion.openeduhub.net/edu-sharing/rest`; die b-api folgt von selbst
(`b-api.prod.openeduhub.net`), solange `B_API_BASE_URL` leer ist.

Ein Update liest die `.env` neu; eine geänderte Variable wirkt nach `docker compose up -d`. Was sich je Release an den
Vorgaben ändert, steht in [betrieb.md](../betrieb.md) unter „Updates“.

## Alle Variablen

95 Variablen: 90 des Dienstes (88 in `.env.example`, dazu `OMP_NUM_THREADS` und `OPENBLAS_NUM_THREADS` im Image) und 5
von Compose. „Vorgabe“ ist der Wert der Vorlage `.env.example` beziehungsweise von
`docker-compose.yml`; „Betrieb“ nennt die Empfehlung, wo sie davon abweicht.

### Zugang und Sicherheit

| Variable | Vorgabe | Betrieb | Wofür |
|---|---|---|---|
| `API_KEYS` | leer | **je aufrufendem System ein Schlüssel** | Schlüssel der Aufrufer, kommagetrennt, je mindestens 16 Zeichen, im Header `X-API-Key`; leer beantwortet der Dienst jeden |
| `ADMIN_TOKEN` | leer | **gesetzt**; leer, wenn die API die Volumes nur lesend mountet (D113) | schützt die Admin-Endpunkte (ZIM-Sync, Harvest, Templates schreiben), mindestens 16 Zeichen; leer schaltet sie ab. Sie schreiben auf die Volumes und antworten auf einem nur lesenden mit 503; Sync und Harvest dann per Kommandozeile in den Updatern |
| `METRICS_TOKEN` | leer | **gesetzt** | verlangt `Authorization: Bearer <Token>` für `/metrics`; leer ist `/metrics` offen |
| `METRICS_ENABLED` | `true` | wie Vorgabe | `/metrics` für Prometheus ausliefern |
| `PUBLIC_PORT` | `8000` | wie Vorgabe; ohne Container je Dienst ein eigener | Port der API; mehrere Dienste auf einem Host trennen sonst `API_BIND` und `INTERNAL_BIND` (D111) |
| `INTERNAL_PORT` | `9000` | wie Vorgabe | Port für `/health`, `/ready`, `/metrics` und die Statusendpunkte; am Port der API antworten sie mit 404. `0`: alles am Port der API wie bis 2.21.0 (D110) |
| `API_DOCS_ENABLED` | `true` | wie Vorgabe | `/docs`, `/redoc` und `/openapi.json`; die Seiten laden Swagger UI und ReDoc von cdn.jsdelivr.net |
| `UI_ENABLED` | `false` | **`true`, nur mit `API_KEYS`** | Prüfansicht `/ui/` für die Redaktion; sie fragt mit dem Schlüssel, den der Leser einträgt. `/ui/options.json` nennt am Port der API, ob das LLM verfügbar ist und warum nicht, wie `/health`: darum im Cluster aus |
| `API_BIND` | `0.0.0.0:8000` | **hinter Reverse-Proxy `127.0.0.1:8000`** | Compose: woran der Port der API gebunden wird; Docker leitet an der Firewall des Hosts vorbei |
| `INTERNAL_BIND` | `127.0.0.1:9000` | wie Vorgabe; ein zweiter Dienst auf dem Host `127.0.0.1:9001` | Compose: woran der interne Port gebunden wird; die Vorgabe lässt ihn auf dem Host, Prometheus im Compose-Netz fragt `api:9000` (D110) |
| `FORWARDED_ALLOW_IPS` | `127.0.0.1,::1` | **hinter Reverse-Proxy auf dem Host das Gateway des Compose-Netzes** | Absender, deren `X-Forwarded-For` uvicorn glaubt; sonst teilen sich alle Clients ein Rate-Limit |
| `RATE_LIMIT` | `0` | wie Vorgabe | Anfragen je Minute und Aufrufer, je Worker gezählt; `0` setzt keine Grenze: die b-api begrenzt je Schlüssel, und hinter ihr kommen alle Anfragen von ihrer Adresse (D104) |
| `REQUEST_BODY_MAX_BYTES` | `1000000` | wie Vorgabe | größter Anfragekörper, sonst 413; `/compendium` nimmt bis 13.000.000 Byte (`existing_markdown`) |

### Server und Ressourcen

| Variable | Vorgabe | Betrieb | Wofür |
|---|---|---|---|
| `IMAGE` | `ghcr.io/janschachtschabel/compendius-textgenerator-sc26:latest` | **feste Version ab 2.6.0, etwa `…/compendious-text-fastapi:2.28.0`** | Compose: Image aller fünf Container |
| `API_MEMORY` | `6g` | wie Vorgabe | Compose: Speichergrenze des api-Containers, bis 29.09.2026 `4g`; gemessen am 16.10.2026 4,02 GiB Prozesse mit 2 Workern, dazu Seiten-Cache; mit 3 Workern `8g` |
| `WEB_CONCURRENCY` | `2` | wie Vorgabe | Worker der API; je Worker rund 2 GiB zur Planung (seit model2vec 0.10; im Leerlauf seit 2.24.0 1,41 GiB), mit 3 Workern `API_MEMORY=8g` |
| `OMP_NUM_THREADS`, `OPENBLAS_NUM_THREADS` | `1` (im Image) | wie Vorgabe | Threads von numpy/BLAS je Worker; ihre Pools folgen sonst den Kernen des Knotens, nicht dem CPU-Limit. Gemessen ohne Nachteil (M93, D121); ein gesetzter Wert geht vor |
| `API_STOP_GRACE_PERIOD` | `630s` | wie Vorgabe | Compose: Zeit für laufende Anfragen bei einem Update; deckt academiccloud (600 s) und OpenAI (300 s), über `REQUEST_TIMEOUT_S` plus 15 s halten |
| `REQUEST_TIMEOUT_S` | leer: `openai` 300, `academiccloud` 600, `router` 300 | wie Vorgabe | Frist je Anfrage für LLM und Repository; danach entsteht der Rest ohne LLM. Ein gesetzter Wert gilt für jeden Anbieter |
| `UVICORN_HTTP` | `h11` | wie Vorgabe | HTTP-Parser von uvicorn |
| `LOG_LEVEL` | `INFO` | wie Vorgabe | Protokollstufe der Zeilen des Dienstes und der Updater: `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL` (`WARN` gilt als `WARNING`); ein unbekannter Wert hält den Start an |
| `LOG_FORMAT` | `text` | `json`, wenn ein Log-Sammler die Zeilen liest | eine Zeile Text oder ein JSON-Objekt je Ereignis nach stdout (einmalige Befehle: stderr), mit Prozess- und Anfrage-ID, auch für die Zeilen von uvicorn und die Updater-Schleifen (docs/betrieb.md, Abschnitt „Logs“) |
| `OTEL_SERVICE_NAME` | `compendious-text-generator` | so lassen, außer der Betrieb verlangt einen anderen Namen | der Name im Feld `service` jeder JSON-Logzeile und in den Spans; damit filtert der Betrieb die Zeilen dieses Dienstes (D115) |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | leer | die Adresse des Sammlers, wenn es einen gibt, etwa `http://jaeger-collector:4318` | Spans über OTLP/HTTP an Jaeger, Tempo oder einen OpenTelemetry Collector; leer: kein Span verlässt den Dienst, die Logzeilen nennen `trace_id` und `span_id` trotzdem (D115) |
| `PROMETHEUS_MULTIPROC_DIR` | leer | wie Vorgabe | wo die Worker ihre Messwerte ablegen; leer lassen, das Image setzt `/tmp/prometheus` |

### LLM über die b-api

| Variable | Vorgabe | Betrieb | Wofür |
|---|---|---|---|
| `LLM_ENABLED` | `false` | **`true`** | Hauptschalter; ohne LLM laufen Anfragen ohne Profil mit `llm-free`, und eine, die selbst ein anderes Profil nennt, ist ein 422 (D68, D119) |
| `B_API_KEY` | leer | **Schlüssel der b-api** ohne b-api davor; hinter ihrem Proxy leer | geheim, nur in der `.env`; mit `B_API_KEY_SOURCE=request` nur für Anfragen ohne eigenen Schlüssel, mit `delegation` nie benutzt |
| `B_API_KEY_SOURCE` | `auto` | wie Vorgabe; im Cluster hinter der b-api **`delegation`** | `auto` (D122): ein Delegations-Token (`Bearer bdt_…`) der Anfrage geht zurück, sonst `B_API_KEY`; so ohne Einstellung hinter der b-api und ohne sie. `delegation` (D117), die strenge Form: die LLM-Aufrufe tragen das Delegations-Token, das der Proxy der b-api mit `forwardDelegation` mitschickt, unverändert, nie `X-API-Key` und nie `B_API_KEY`; eine Anfrage ohne Token läuft ohne LLM. `request` (D105, früherer Weg): der weitergereichte Schlüssel, sonst `B_API_KEY`. Dazu `API_KEYS` leer, `RATE_LIMIT=0`, der Dienst nur über die b-api erreichbar |
| `B_API_DELEGATION_HEADER` | leer | wie Vorgabe, sonst der `delegationHeader` des Proxy-Eintrags | nur mit `auto` oder `delegation`: der Header mit dem rohen Token; leer `Authorization: Bearer` |
| `B_API_BASE_URL` | leer | wie Vorgabe | leer: die b-api zum Repository (Staging oder Produktion); ein eigener Wert wird befolgt |
| `B_API_PROVIDER` | `openai` | wie Vorgabe | Anbieter ohne Route: `B_API_MODEL` geht an `/api/v1/llm/<provider>/`; die Vorgabe fragt `gpt-6-luna`. Mit gesetzter `B_API_ROUTE` ohne Wirkung (D118); `router` ohne Route nimmt eine Route, die wie `B_API_MODEL` heißt |
| `B_API_MODEL` | `gpt-6-luna` | wie Vorgabe | Modell; `/health` meldet, ob die b-api es führt. Mit einer Route die Parameterfamilie, die der Dienst schickt |
| `B_API_ROUTE` | leer (`.env.example`: `kompendium`) | **`kompendium`** | gesetzt: jeder LLM-Aufruf geht an den Router der b-api mit dieser Route, gleich welcher `B_API_PROVIDER` (D118); fehlt die Route in der b-api, geht `B_API_MODEL` direkt an `B_API_PROVIDER`, zehn Minuten lang, dann wieder die Route (D123); anlegen müssen sie Administratoren der b-api (Vorschlag `deploy/b-api/route-kompendium.json`); hinter dem Proxy eine globale |
| `B_API_RESPONSE_CACHE` | `false` | wie Vorgabe | aus: jeder LLM-Aufruf wird neu beantwortet, statt dass die b-api eine wortgleiche Anfrage aus ihrem Speicher wiederholt (D70); das Prompt-Caching des Anbieters bleibt |
| `LLM_REASONING_EFFORT` | `low` | wie Vorgabe | Denkaufwand von Reasoning-Modellen für jede Frage, die `LLM_REASONING_EFFORTS` nicht nennt |
| `LLM_REASONING_EFFORTS` | `topic_articles=none,article_choice=none,curriculum_check=none,topic_wording=none,qa_pairs=none` | wie Vorgabe | Fragen mit eigenem Denkaufwand; die fünf ausgelieferten antworteten ohne Denken gleich gut in der halben Zeit (D81) |
| `LLM_VERBOSITY` | `low` | wie Vorgabe | Ausführlichkeit von Reasoning-Modellen |
| `LLM_TEMPERATURE` | `0.2` | wie Vorgabe | nur klassische Modelle |
| `LLM_TIMEOUT_S` | `120` | wie Vorgabe | Frist je LLM-Aufruf |
| `LLM_MAX_CONCURRENCY` | leer: `openai` 20, `academiccloud` 2, `router` 20 | wie Vorgabe | gleichzeitige LLM-Aufrufe je Worker-Prozess; ein gesetzter Wert gilt für jeden Anbieter |
| `LLM_ATTEMPTS` | `3` | wie Vorgabe | Versuche je Aufruf |
| `LLM_MAX_TOKENS_PER_REQUEST` | `60000` | wie Vorgabe | Tokens je Anfrage in `llm-free` und `balanced` |
| `LLM_MAX_TOKENS_PER_REQUEST_BEST_QUALITY` | `200000` | wie Vorgabe | Tokens je Anfrage in den drei Profilen ab `best-quality` |
| `LLM_MAX_TOKENS_CURRICULUM_CHECK` | `400000` | wie Vorgabe | Tokens der KI-Prüfung von Teil 2 je Anfrage, neben denen der Anfrage (D94); was darüber hinausgeht, bleibt ungeprüft stehen |
| `LLM_UNSUPPORTED_SENTENCES` | `drop` | wie Vorgabe | Sätze ohne deckenden Beleg: `drop` verwirft, `mark` kennzeichnet sie |
| `LLM_EXTRACTION_CANDIDATES` | `8` | wie Vorgabe | Absätze je Baustein, die `extraction=llm` angeboten bekommt: die der Policy und bis zu dieser Zahl die nächstbesten |
| `LLM_FAST_SECTIONS` | `sc26_1,sc26_11` | wie Vorgabe | Bausteine, die `generation=llm-fast` schreibt |

### Profile und Text

| Variable | Vorgabe | Betrieb | Wofür |
|---|---|---|---|
| `PRESET_DEFAULT` | `best-quality-generated` | wie Vorgabe | Profil einer Anfrage ohne `preset`, solange ein LLM eingerichtet ist; ohne LLM läuft sie mit `llm-free` (D68). Werte: `llm-free`, `balanced`, `best-quality`, `best-quality-generated`, `best-coverage-generated` (D69). Ein Profil im Aufruf geht vor |
| `TEMPLATE_DEFAULT` | `sc26` | wie Vorgabe | Gliederung von Teil 1: `sc26` (13 Bausteine) oder `standard` (6); nennt es kein vorhandenes Template, gilt `sc26` (D68). `template_id` im Aufruf geht vor |
| `FACETS_LEVEL` | `minimal` | wie Vorgabe | Facetten im Frontmatter: `minimal` oder `full` |
| `FACETS_VISIBLE` | `false` | wie Vorgabe | Facetten zusätzlich sichtbar im Text |
| `MODEL2VEC_PATH` | `/models/m2v` | wie Vorgabe | Einbettungsmodell der lokalen Zuordnung, im Image; leer ordnet schlechter zu |
| `SPACY_MODEL` | `de_core_news_md` | wie Vorgabe | Sprachmodell für Entitäten und QA-Regeln, im Image |
| `POLICY_CONFIDENT_SCORE` | `0.65` | wie Vorgabe | ab dieser Trefferstärke gilt ein Absatz als Beleg für einen Baustein |
| `POLICY_SECTION_SMOOTHING` | `0.5` | wie Vorgabe | Anteil des Abschnittsmittels an jedem Score; `0` schaltet es ab |
| `CORPUS_MAX_ARTICLES` | `12` | wie Vorgabe | Artikel je Kompendium; Thema und Klexikon-Zwilling sind immer dabei |
| `CORPUS_MAX_CHUNKS` | `400` | wie Vorgabe | Absätze je Kompendium |
| `BLOCK_BUDGET_FACTOR` | `10` | wie Vorgabe | vervielfacht beim Zuschnitt das Budget jedes Bausteins, Absätze und Zeichen (D102, M86); `1` hält die Budgets der Vorlage |

### edu-sharing: Teil 3, Materialien, Knoten

| Variable | Vorgabe | Betrieb | Wofür |
|---|---|---|---|
| `EDU_SHARING_BASE_URL` | `https://repository.staging.openeduhub.net/edu-sharing/rest` | wie Vorgabe | Repository; heute die Staging, für Produktion `https://redaktion.openeduhub.net/edu-sharing/rest`; leer schaltet Sammlungen ab; Zugangsdaten in der Adresse lehnt der Start ab, mit Konto über `http://` warnt er |
| `EDU_SHARING_REPOSITORIES` | `repository.staging.openeduhub.net,redaktion.openeduhub.net` | wie Vorgabe | Hosts, die eine Anfrage als `repository` ihrer `node_id` nennen darf |
| `EDU_SHARING_USER` | leer | Gastkonto der WLO, wenn nicht öffentliche Sammlungen Kompendien bekommen sollen | Basic-Auth für alle Lesezugriffe auf das konfigurierte Repository, Knoten eingeschlossen (D112); leer liest anonym nur Öffentliches. Falsche Zugangsdaten: jeder Aufruf 401, kein Rückfall auf Öffentliches. Nur zusammen mit `API_KEYS` setzen oder, hinter der b-api, wenn der Dienst allein über sie erreichbar ist |
| `EDU_SHARING_PASSWORD` | leer | wie Vorgabe | Passwort dazu, geheim |
| `EDU_SHARING_TIMEOUT_S` | `30` | wie Vorgabe | Frist je Anfrage an das Repository |
| `WLO_CACHE_PATH` | leer | mehrere Pods oder `state` nur lesend: ein Pfad je Pod (`emptyDir`) | Datei des Repository-Caches; leer: `wlo_cache.db` in `STATE_DIR` (D109), auf einem nur lesenden Volume bleibt er dann ungeschrieben |
| `COLLECTION_CACHE_TTL_S` | `3600` | wie Vorgabe | wie lange eine gelesene Sammlung gilt, in Sekunden |
| `COLLECTION_MAX_ITEMS` | `0` | wie Vorgabe | Kappung der Inhalte je Sammlung; `0` listet alle |
| `MATERIAL_TEXT_CACHE_TTL_S` | `604800` | wie Vorgabe | wie lange ein geholter Materialtext gilt (sieben Tage) |
| `KNOWLEDGE_MAX_MATERIALS` | `30` | wie Vorgabe | Materialien, die `knowledge_collection_id` höchstens liest; mit `knowledge_depth` über alle Sammlungen zusammen, die reihum je eines abgeben |
| `KNOWLEDGE_MAX_CHARS` | `20000` | wie Vorgabe | Zeichen je Materialtext (mit `knowledge_fulltext`) |
| `KNOWLEDGE_CONCURRENCY` | `4` | wie Vorgabe | Materialtexte, die gleichzeitig geholt werden (mit `knowledge_fulltext`) |

### Archive: zim-updater

| Variable | Vorgabe | Betrieb | Wofür |
|---|---|---|---|
| `ZIM_DIR` | `/data/zim` | wie Vorgabe | Verzeichnis der Archive; Compose setzt `/data/zim` |
| `ZIM_PROFILE` | `standard` | wie Vorgabe | Archivbündel: `compact` (1,4 GB), `standard` (18,7 GB mit der Wikipedia 2026-10, vorher 14,7 GB), `extended` (22,8 GB; nicht empfohlen, D99) |
| `ZIM_REQUIRED` | leer | wie Vorgabe | Pflichtarchive für `/ready`; leer leitet sie aus dem Profil ab |
| `ZIM_PATHS` | leer | wie Vorgabe | feste Archivpfade statt `ZIM_DIR`, nur für die Entwicklung |
| `ZIM_BOOTSTRAP_DOWNLOAD` | `true` | wie Vorgabe | lädt beim Erststart die fehlenden Pflichtarchive; `false`, wenn sie von Hand kommen. `true` setzen `.env.example`, Compose und die Helm-Values; ein Container ohne die Variable nimmt `false` |
| `ZIM_SYNC_INTERVAL` | `30d` | wie Vorgabe | wie oft der zim-updater den Katalog prüft |
| `ZIM_RETENTION_HOURS` | `24` | wie Vorgabe | wie lange ein ersetztes Archiv liegen bleibt |
| `ZIM_CATALOG_URL` | leer | wie Vorgabe | eigener OPDS-Katalog; leer nimmt den von Kiwix |
| `ZIM_DOWNLOAD_HOSTS` | `download.kiwix.org,lb.download.kiwix.org,mirror.download.kiwix.org` | wie Vorgabe | Hosts, bei denen ein Download beginnen darf; Kiwix leitet von dort auf Spiegel um |

### Lehrpläne: lehrplan-updater

| Variable | Vorgabe | Betrieb | Wofür |
|---|---|---|---|
| `LEHRPLAN_ENDPOINT` | `https://sparql.mem.edufeed.org/sparql/` | wie Vorgabe | SPARQL-Endpunkt der MEM |
| `LEHRPLAN_CHECK_INTERVAL` | `7d` | wie Vorgabe | wie oft die Zählung geprüft wird |
| `LEHRPLAN_HARVEST_MAX_AGE` | `30d` | wie Vorgabe | spätestens nach dieser Zeit neu abziehen |
| `LEHRPLAN_REQUEST_PAUSE_S` | `0.5` | wie Vorgabe | Pause zwischen zwei Anfragen an die MEM |
| `LEHRPLAN_MAX_GROUPS_PER_LAND` | `0` | wie Vorgabe | Kappung der Lernbereiche je Land und Stufe; `0` nimmt alle |
| `LEHRPLAN_GENERIC_WORD_HITS` | `1000` | wie Vorgabe | Nebenwörter eines Themas mit mehr Treffern im Cache sucht Teil 2 nicht (D80); `0` sucht jedes |

### Kennungen: wikidata-updater und gnd-updater

| Variable | Vorgabe | Betrieb | Wofür |
|---|---|---|---|
| `WIKIDATA_DUMPS_URL` | `https://dumps.wikimedia.org` | wie Vorgabe | Quelle der Wikipedia-Dumps für den Wikidata-Index |
| `WIKIDATA_CHECK_INTERVAL` | `1d` | wie Vorgabe | wie oft der wikidata-updater prüft |
| `GND_DUMPS_URL` | `https://data.dnb.de/opendata` | wie Vorgabe | Quelle der GND-Abzüge der DNB |
| `GND_CHECK_INTERVAL` | `1d` | wie Vorgabe | wie oft der gnd-updater prüft |

### Verzeichnisse

| Variable | Vorgabe | Betrieb | Wofür |
|---|---|---|---|
| `STATE_DIR` | `/data/state` | wie Vorgabe | Zustandsvolume; Compose setzt `/data/state` |
| `INDEX_COPY_DIR` | leer | Kubernetes mit mehreren Nodes: ein `emptyDir`, etwa `/tmp/indexes` | Die API kopiert `lehrplan.db`, `wikidata.db` und `gnd.db` je Fassung dorthin und liest lokal (D113); leer liest vom Volume wie bisher |
| `TEMPLATES_DIR` | leer | Kubernetes: eine ConfigMap mit den eigenen Templates, etwa `/config/templates` | leer: `templates` in `STATE_DIR` (D113); wer umstellt, nimmt die vorhandenen Templates von dort mit, der Start nennt die, die dort liegen bleiben |
| `CONFIG_DIR` | `config` | wie Vorgabe | Facetten, Überschriften-Lexikon, Fächer und Archiv-Abos, im Image |
| `EVAL_GOLD_DIR` | `eval/gold` | wie Vorgabe | Goldstandard für `compendium eval`; im Image nicht enthalten |
