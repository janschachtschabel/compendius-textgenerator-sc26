# Technischer Service-Steckbrief

[Übergabe](README.md) · Stand 28.11.2026 · Release 2.28.2 · Vorlage „Technischer Service-Steckbrief“ von Team 6.
Ausführlich: [Antworten für das IT-Team](anforderungen.md), [Leitfaden für Dienste](leitfaden-dienste.md).

| | |
|---|---|
| **Service** | Kompendiale Texte (`compendious-text-generator`) |
| **Technischer Owner** | Jan Schachtschabel · Vertretung: *offen* |
| **Readiness Status** | Übergabeprüfung |
| **Offene Punkte** | 7 |
| **Kritische Offene Punkte** | 1 |
| **Jira** | [GEN-323](https://edu-sharing.atlassian.net/browse/GEN-323) & [GEN-346](https://edu-sharing.atlassian.net/browse/GEN-346) |

## Stammdaten & API

| | | Status |
|---|---|---|
| Anzeigename und Beschreibung | **„Kompendiale Texte“** erzeugt zu einem Thema einen sachlichen, belegten Text für Lehrkräfte und Redaktionen; jeder Abschnitt nennt seine Quelle. Dazu liefert der Dienst passende Lehrplanelemente, einen Überblick über eine edu-sharing-Sammlung, Frage-Antwort-Paare, erkannte Entitäten mit Wikidata- und GND-Kennung sowie die Wissenstexte eines Themas. Grundlage sind lokale Wissensquellen: Wikipedia und Klexikon als Kiwix-Archive, Wikidata und GND als Indexe, Lehrpläne aus dem MEM-Cache. Zur Laufzeit fragt er nur die b-api für die KI und bei Bedarf edu-sharing. Eingaben gehen als Thema, als Text oder als Knoten eines Repositorys. Fünf Qualitätsprofile wählen zwischen Tempo und Qualität: ohne KI (llm-free, wenige Sekunden, keine Kosten) bis zu vollständig von der KI geschriebenen Texten (rund 30 s, unter 1 Cent je Kompendium). | erfüllt |
| Kurzbeschreibung | gleich `info.summary` der OpenAPI: „Erstellt zu einem Thema einen kompendialen Text für Lehrende und Lernende: Weltwissen aus Wikipedia und Klexikon, Bezüge zu den Lehrplänen der Länder und die Materialien einer WLO-Sammlung, jede Aussage mit ihrer Quelle.“ | erfüllt |
| Repository-Link | GitLab (Produktion): `scm.edu-sharing.com/edu-sharing/projects/wlo/compendious-text-generator` · GitHub (Entwicklung): [compendius-textgenerator-sc26](https://github.com/janschachtschabel/compendius-textgenerator-sc26) | erfüllt |
| OpenAPI Spec | `GET /openapi.json`, lesbar unter `/docs`, Beispiele je Endpunkt | erfüllt |
| Pipeline und Git-Tags | Tag `vX.Y.Z` → Image `:X.Y.Z` und Helm-Chart `X.Y.Z` (GitHub Actions); aktuell `v2.28.2` | erfüllt |
| Endpunkte | Port **8000**: `/api/v2/…`, `/docs` · Port **9000**: `/health`, `/ready`, `/metrics` | erfüllt |
| Header und Content-Types | Ein: `Authorization: Bearer` (Delegations-Token), B3 (`X-B3-*`, `b3`), `traceparent`, `tracestate`, `x-client-trace-id` · Aus: `X-Request-ID`, `X-B3-TraceId` · nur JSON · im Proxy-Eintrag freizugeben (siehe B-API) | erfüllt |
| Asynchrone Job-Endpunkte | keine; synchron, Frist 300 s, Proxy-Timeout ≥ 330 s · begründet: Der Dienst ruft im Aufruf mit dem Delegations-Token die b-api (LLM), und das Token endet mit der Antwort; ein Job könnte nicht mehr zurückrufen (Leitfaden 1, 2.2). Im Standard 28 s, fünf zugleich bis 86 s | Abweichung begründet |
| Fehlerantworten | JSON mit `detail` und `trace_id` (D119) · Lücken der Konfiguration 422, 503 nur, solange Archive laden | erfüllt |
| Funktionen, Laufzeit, Kosten | siehe Grafik; Eingabe auch ohne Repository als Text (`material`, `collection_context`, `sources`) | erfüllt |

![Funktionen: Sekunden je Aufruf, llm-free und Standard](bilder/steckbrief_funktionen.png)

## Architektur

| | | Status |
|---|---|---|
| Übersicht | Ein Image, API plus vier Updater, zwei Volumes; [Diagramme](https://github.com/janschachtschabel/compendius-textgenerator-sc26/blob/main/docs/entwicklung/10-architektur.md) | erfüllt |
| zustandslos oder zustandsbehaftet | API zustandslos (nur Caches je Pod); Daten auf Volumes, geschrieben nur von den Updatern | erfüllt |
| Horizontale Skalierbarkeit | API-Pods beliebig, auch über Nodes; Grenzen siehe „Clusterfähigkeit“ | erfüllt |

![Kompendiale Texte im Kontext](bilder/steckbrief_kontext.png)

![Systemübersicht: Zugang, API, Volumes, Updater und externe Dienste (Release 2.28.0)](bilder/steckbrief_architektur.png)

## Clusterfähigkeit

| | | Status |
|---|---|---|
| Geht | mehrere API-Pods auf mehreren Nodes · HPA · Indexe als lokale Kopie je Pod (`INDEX_COPY_DIR`) · Volumes für die API nur lesend · Templates per ConfigMap | erfüllt |
| Braucht | Volumes `zim` und `state` als **ReadWriteMany** (NFSv4.1, CephFS) · `emptyDir` 2 Gi je Pod · `ADMIN_TOKEN` leer | Cluster-Wert |
| Geht nicht | Updater mehrfach (je **genau einer**) · Admin-Schreibpfade bei nur lesenden Volumes · ohne RWX über mehrere Nodes | bewusst |
| Grenze | ZIM-Archive (19 GB) liest jeder Pod über das Netz-Volume: Leistung, nicht Korrektheit; viele Pods: Objektspeicher (Stufe 2, nicht gebaut) | bekannt |

## Deployment und Infrastruktur

| | | Status |
|---|---|---|
| Docker-Files | Mehrstufig, `python:3.13-slim`, nicht root, Dateisystem nur lesend | erfüllt |
| Image-Größe | **579 MB** komprimiert (2.28.2; Anteile gemessen an 2.25.1: Modelle 304 MB, Python-Pakete 229 MB, Basis 44 MB) · ohne Modelle rund 275 MB (Build-Args `MODEL2VEC_ID=""`, `SPACY_MODEL=""`; Modelle dann per Volume) · API und Updater teilen das Image · Modelle im Image begründet: feste, geprüfte Version je Tag, kein Start, der an einer erreichbaren Modellquelle hängt | entscheiden |
| HELM-Chart | [`deploy/helm/compendious-text-generator`](https://github.com/janschachtschabel/compendius-textgenerator-sc26/tree/main/deploy/helm/compendious-text-generator) · je Tag `oci://ghcr.io/janschachtschabel/charts/compendious-text-generator` | erfüllt |
| Wichtige Values | `image.tag` · `api.resources` · `api.env` (B-API: `B_API_KEY_SOURCE=delegation`, `B_API_ROUTE`) · `api.secrets.existingSecret` · `persistence.*.storageClass` · `networkPolicy.enabled`/`publicFrom`/`internalFrom` · `ingress.hosts` · `updaters.mode` und `*.schedule` · `tracing.otlpEndpoint` | erfüllt |
| Docker Compose | `docker-compose.yml` für einen Host, dasselbe Image, weiter gepflegt | erfüllt |
| Abschaltbare Komponenten | Updater (`updaters.<name>Updater.enabled`), LLM, Prüfansicht, API-Doku, Metriken, Tracing | erfüllt |
| Datenbank | keine; SQLite nur lesend und als Cache | erfüllt |
| Volumes | `zim` 60 Gi (Kiwix), `state` 5 Gi (Lehrpläne, Indexe) | erfüllt |
| Netz | NetworkPolicy im Chart, **standardmäßig aus** (D120), bis T6 die Namespaces nennt: ein nur b-api (8000) und Monitoring (9000) · aus DNS, 443, ggf. Trace-Sammler (4318) | Cluster-Wert |

## Updates und CronJobs

| | | Status |
|---|---|---|
| Updater im Chart | CronJobs nachts (Europe/Berlin): GND 01:15 und Wikidata 02:15 täglich, Lehrpläne 03:15 und Kiwix 04:15 sonntags; einmalig sofort bei `helm install` | im Cluster noch nicht gelaufen |
| Updater in Compose | Container mit Schleife (Kiwix 30 Tage, Lehrpläne 7 Tage, Wikidata und GND täglich) | läuft (Testserver) |
| Läuft er? | `/health` und `/metrics` nennen Stand je Datenquelle; Alarm `KompendiumUpdaterRunFailed` (CronJob) bzw. `*Silent` (Schleife) | erfüllt |
| Update des Dienstes | neues Tag → Chart derselben Version; Abhängigkeiten per Dependabot | erfüllt |

## B-API

| | | Status |
|---|---|---|
| Authentifizierung | Mit b-api (empfohlen): Der Dienst reicht das Delegations-Token `bdt_…` unverändert zurück, nie `X-API-Key`, nie einen eigenen Schlüssel; er prüft es nicht und loggt es nie. Vorgabe `B_API_KEY_SOURCE=auto` (D122): erkennt das Token je Anfrage, ohne Token gilt `B_API_KEY` – derselbe Dienst läuft hinter der b-api und ohne sie; im Chart die strenge Form `delegation` (D117, ohne Token nie `B_API_KEY`) · ohne b-api: `API_KEYS` und eigener `B_API_KEY` | erfüllt |
| Proxy-Eintrag | `compendious-text-generator` → Port 8000 · `forwardDelegation: true`, `delegationScopes: llm` (`forwardApiKey` entfällt) · `allowedRequestHeaders` `X-B3-*`, `b3`, `traceparent`, `tracestate`, `x-client-trace-id` · `allowedResponseHeaders` `X-B3-TraceId` · `openApiPath` `/openapi.json` · Antwortzeit ≥ 330 s | **offen, kritisch** |
| Rechte des Schlüssels | Recht des Dienstes und `chat/completions` (Schlüssel des Aufrufers; das Token trägt nur diese, auf `llm` begrenzt) · keine Routenverwaltung | erfüllt |
| Ruft selbst die b-api? | ja, nur LLM (`/api/v1/llm/…`), mit dem Token der Anfrage; braucht keine verifizierte Person · edu-sharing liest er direkt mit dem Gastkonto (die b-api hat keine Kinderliste) | erfüllt |
| Abhängigkeiten (Kompatibilitätsmatrix) | braucht keine anderen Dienste · Scopes `llm` · Route `kompendium` oder `openai/gpt-6-luna` · Repository: Hilfsendpunkt `GET /api/v2/nodes/{id}`, liest direkt · nur gemeinsam mit: – | erfüllt |
| Modell heute | `B_API_MODEL=gpt-6-luna` über `B_API_PROVIDER=openai`, solange die Route fehlt; steht `B_API_ROUTE` drin, geht jeder Aufruf an den Router (D118), und fehlt die Route in der b-api, geht `gpt-6-luna` direkt, zehn Minuten lang, dann wieder die Route (D123) | erfüllt |
| Routing | **Empfehlung:** Route `kompendium` (global, Admin) mit Stufe 0 `gpt-6-luna` (Basis, läuft im Normalfall allein) und Stufe 1 `gpt-5.6-luna` (nur bei Ausfall), `maxAttempts` 2, beide GPT-Parameterfamilie · fertig in [`deploy/b-api/route-kompendium.json`](https://github.com/janschachtschabel/compendius-textgenerator-sc26/blob/main/deploy/b-api/route-kompendium.json) · `.env.example` trägt `B_API_ROUTE=kompendium` schon ein; bis die Route angelegt ist, läuft `gpt-6-luna` direkt · Qwen-Stufen gestrichen: der Dienst schickt GPT-Parameter | Route anlegen |
| Limits | b-api lehnt ab (401/402/403/429) → Dienst arbeitet ohne LLM weiter (`llm-free`) und nennt den Grund | Status-Codes bestätigen |

## Security und Konfiguration

| | | Status |
|---|---|---|
| Env-Variablen inklusive Defaults | 90, alle mit Vorgabe: 88 in `.env.example`, dazu `OMP_NUM_THREADS` und `OPENBLAS_NUM_THREADS` im Image ([konfiguration.md](https://github.com/janschachtschabel/compendius-textgenerator-sc26/blob/main/docs/uebergabe/konfiguration.md)) | erfüllt |
| Benötigte Secrets (ohne Werte) | `API_KEYS`, `ADMIN_TOKEN`, `METRICS_TOKEN`, `EDU_SHARING_USER`, `EDU_SHARING_PASSWORD` · alle optional · `B_API_KEY` nur ohne b-api davor | erfüllt |
| WLO / edu-sharing | Standardfelder von edu-sharing; Repository nur für `node_id` und Teil 3, sonst Text-Input | erfüllt |

## Monitoring und Betrieb

| | | Status |
|---|---|---|
| Prometheus-Endpunkt | `GET /metrics` am Port 9000, optional `METRICS_TOKEN` | erfüllt |
| Applikationsmetriken und Alarmregeln | Anfragen, LLM, Tokens, Rückfälle, Daten · 25 Regeln mit Tests, im Chart als PrometheusRule | erfüllt |
| Log-Format und Trace-ID | JSON nach stdout: `service`, `trace_id`, `span_id`, `request_id` · B3 mit OpenTelemetry, an b-api und edu-sharing weitergegeben · Spans optional an Jaeger | erfüllt |

## Ressourcen und Kosten

| | | Status |
|---|---|---|
| RAM API | **weitgehend fest**: 3,3 GiB nach Start, 4,0 GiB warm, unter Last +0,2 GiB, mit Seiten-Cache bis 4,7 GiB (2 Worker) · je weiterer Worker +2 GiB | gemessen |
| Grenzen im Container | Kubernetes setzt sie durch; der Dienst passt hinein über `WEB_CONCURRENCY` (2 Worker × 2 GiB + Grundbedarf ≤ Limit) · numpy/BLAS je Worker ein Thread (`OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1` im Image und im Chart, D121; gemessen ohne Nachteil, M93) | erfüllt |
| Empfehlung API | Request **2 CPU / 5 Gi**, Limit **4 CPU / 6 Gi** · Spitze mit Seiten-Cache 4,7 GiB + 28 % ≈ 6 Gi, also innerhalb „Spitze + 20 bis 30 %“ · CPU-Spitze 3,4 Kerne | erfüllt |
| Updater | Request 128 Mi, Limit 1 Gi, Wikidata 2 Gi (geschätzt, nach ersten Läufen senken); als CronJob nur während des Laufs | nachmessen |
| Storage | `zim` 60 Gi, `state` 5 Gi, `emptyDir` 2 Gi je API-Pod | erfüllt |
| LLM-Kosten | Standard rund 89.000 Tokens, < 1 Cent je Kompendium · `llm-free` 0 | erfüllt |
| Externe Kosten | keine (Kiwix, Wikimedia, DNB, MEM, edu-sharing) | erfüllt |

## Übergabe

| | | Status |
|---|---|---|
| Ansprechperson in T4 | Jan Schachtschabel · Vertretung *offen* | offen |
| Einschränkungen | siehe „Clusterfähigkeit“ und „Offene Punkte“ | erfüllt |
| Links | [Übergabe](https://github.com/janschachtschabel/compendius-textgenerator-sc26/blob/main/docs/uebergabe/README.md) · [Betrieb](https://github.com/janschachtschabel/compendius-textgenerator-sc26/blob/main/docs/betrieb.md) · [Audit](https://github.com/janschachtschabel/compendius-textgenerator-sc26/blob/main/docs/audits/2026-10-16-audit.md) · [Änderungen](https://github.com/janschachtschabel/compendius-textgenerator-sc26/blob/main/CHANGELOG.md) | erfüllt |

## Offene Punkte

1. **Kritisch:** Proxy-Eintrag in der b-api mit `forwardDelegation`, `delegationScopes: llm` und den Header-Freigaben – Team der b-api.
2. Status-Codes der b-api bei erreichtem Limit bestätigen – Team der b-api.
3. Route `kompendium` anlegen (`deploy/b-api/route-kompendium.json`); `B_API_ROUTE=kompendium` steht in `.env.example`, im Chart setzen – Administrator der b-api.
4. Cluster-Werte fürs Chart (StorageClass RWX, Namespaces für die NetworkPolicy, dann `networkPolicy.enabled=true`, Ingress-Host, Secret); CronJobs im Cluster erstmals beobachten – T4 und T6.
5. Vertretung als Ansprechperson benennen.
6. Image-Größe: Modelle im Image lassen oder per Volume liefern – T4 und Owner.
7. Ende-zu-Ende-Test mit Delegations-Token: Aufruf über `/bapi/**` des Repositorys als Testnutzer, danach `GET /api/v2/nodes/{id}` mit Person – Owner mit dem Team der b-api.
