# Technischer Service-Steckbrief

[Übergabe](README.md) · Stand 28.11.2026 · Release 2.28.2 (GitLab-Tag 0.0.7) · Vorlage „Technischer Service-Steckbrief“
von Team 6. Ausführlich: [Antworten für das IT-Team](anforderungen.md), [Leitfaden für Dienste](leitfaden-dienste.md).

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
| Anzeigename und Beschreibung | **„Kompendiale Texte“** erzeugt zu einem Thema einen sachlichen, belegten Text für Lehrkräfte und Redaktionen; jeder Abschnitt nennt seine Quelle. Dazu: passende Lehrplanelemente, Überblick über eine edu-sharing-Sammlung, Frage-Antwort-Paare, Entitäten mit Wikidata- und GND-Kennung, Wissenstexte. Quellen liegen lokal (Wikipedia und Klexikon als Kiwix-Archive, Wikidata, GND, Lehrpläne); zur Laufzeit fragt er nur die b-api (KI) und bei Bedarf edu-sharing. Fünf Profile von ohne KI (wenige Sekunden, kostenlos) bis voll KI-geschrieben (rund 30 s, unter 1 Cent). | erfüllt |
| Kurzbeschreibung | = `info.summary` der OpenAPI: „Erstellt zu einem Thema einen kompendialen Text für Lehrende und Lernende: Weltwissen aus Wikipedia und Klexikon, Bezüge zu den Lehrplänen der Länder und die Materialien einer WLO-Sammlung, jede Aussage mit ihrer Quelle.“ | erfüllt |
| Repository-Link | [GitLab](https://scm.edu-sharing.com/edu-sharing/projects/wlo/compendious-text-generator) (Kopie für den Betrieb) · [GitHub](https://github.com/janschachtschabel/compendius-textgenerator-sc26) (Entwicklung) | erfüllt |
| OpenAPI Spec | `GET /openapi.json`, lesbar unter `/docs`, mit Beispielen | erfüllt |
| Pipeline und Git-Tags | GitHub: Tag `vX.Y.Z` → Image `:X.Y.Z` und Helm-Chart `X.Y.Z`, aktuell `v2.28.2` · GitLab: Tag `0.0.7` = `v2.28.2` | erfüllt |
| Endpunkte | Port **8000**: `/api/v2/…`, `/docs` · Port **9000**: `/health`, `/ready`, `/metrics` | erfüllt |
| Header und Content-Types | Ein: `Authorization: Bearer` (Delegations-Token), B3, `traceparent`, `tracestate`, `x-client-trace-id` · Aus: `X-Request-ID`, `X-B3-TraceId` · nur JSON | erfüllt |
| Asynchrone Job-Endpunkte | keine: synchron, Frist 300 s (Proxy ≥ 330 s), Standard 28 s · ein Job könnte nach der Antwort die b-api nicht mehr rufen, das Token endet mit ihr | Abweichung begründet |
| Fehlerantworten | JSON mit `detail` und `trace_id` · Konfigurationslücke 422, Archive laden noch 503 | erfüllt |
| Funktionen, Laufzeit, Kosten | siehe Grafik; Eingabe auch ohne Repository als Text | erfüllt |

![Funktionen: Sekunden je Aufruf, llm-free und Standard](bilder/steckbrief_funktionen.png)

## Architektur

| | | Status |
|---|---|---|
| Übersicht | ein Image: API plus vier Updater, zwei Volumes · [Diagramme](https://scm.edu-sharing.com/edu-sharing/projects/wlo/compendious-text-generator/-/blob/main/docs/entwicklung/10-architektur.md) | erfüllt |
| zustandslos oder zustandsbehaftet | API zustandslos (Caches je Pod); Daten auf Volumes, nur die Updater schreiben | erfüllt |
| Horizontale Skalierbarkeit | API-Pods beliebig, auch über Nodes (siehe Clusterfähigkeit) | erfüllt |

![Kompendiale Texte im Kontext](bilder/steckbrief_kontext.png)

![Systemübersicht: Zugang, API, Volumes, Updater und externe Dienste](bilder/steckbrief_architektur.png)

## Clusterfähigkeit

| | | Status |
|---|---|---|
| Geht | mehrere API-Pods und Nodes, HPA · Indexe als lokale Kopie je Pod · Volumes für die API nur lesend · Templates per ConfigMap | erfüllt |
| Braucht | Volumes `zim` und `state` als **ReadWriteMany** (NFSv4.1, CephFS) · `emptyDir` 2 Gi je Pod · `ADMIN_TOKEN` leer | Cluster-Wert |
| Geht nicht | Updater mehrfach (je **genau einer**) · Admin-Schreibpfade bei nur lesenden Volumes · mehrere Nodes ohne RWX | bewusst |
| Grenze | jeder Pod liest die ZIM-Archive (19 GB) übers Netz-Volume: eine Frage der Leistung | bekannt |

## Deployment und Infrastruktur

| | | Status |
|---|---|---|
| Docker-Files | mehrstufig, `python:3.13-slim`, nicht root, Dateisystem nur lesend | erfüllt |
| Image-Größe | **579 MB** komprimiert, davon Modelle 304 MB · ohne Modelle rund 275 MB (per Build-Args, Modelle dann per Volume) · im Image, damit jede Version fest geprüft ist | entscheiden |
| HELM-Chart | [`deploy/helm/compendious-text-generator`](https://scm.edu-sharing.com/edu-sharing/projects/wlo/compendious-text-generator/-/tree/main/deploy/helm/compendious-text-generator) · je Version `oci://ghcr.io/janschachtschabel/charts/compendious-text-generator` | erfüllt |
| Wichtige Values | `image.tag` · `api.resources` · `api.env` (`B_API_KEY_SOURCE`, `B_API_ROUTE`) · `api.secrets.existingSecret` · `persistence.*.storageClass` · `networkPolicy.*` · `ingress.hosts` · `updaters.*` · `tracing.otlpEndpoint` | erfüllt |
| Docker Compose | `docker-compose.yml` für einen Host, dasselbe Image | erfüllt |
| Abschaltbare Komponenten | Updater, LLM, Prüfansicht, API-Doku, Metriken, Tracing | erfüllt |
| Datenbank | keine; SQLite nur lesend und als Cache | erfüllt |
| Volumes | `zim` 60 Gi (Kiwix), `state` 5 Gi (Lehrpläne, Indexe) | erfüllt |
| Netz | NetworkPolicy im Chart, **standardmäßig aus**, bis T6 die Namespaces nennt · ein: b-api (8000), Monitoring (9000) · aus: DNS, 443, ggf. Trace-Sammler (4318) | Cluster-Wert |

## Updates und CronJobs

| | | Status |
|---|---|---|
| Updater im Chart | CronJobs nachts: GND und Wikidata täglich, Lehrpläne und Kiwix sonntags; einmal sofort bei `helm install` | im Cluster noch nicht gelaufen |
| Updater in Compose | Container mit Schleife (Kiwix 30 Tage, Lehrpläne 7 Tage, Wikidata und GND täglich) | läuft (Testserver) |
| Läuft er? | `/health` und `/metrics` nennen den Stand je Datenquelle; Alarm bei Fehlschlag | erfüllt |
| Update des Dienstes | neues Tag → Chart derselben Version; Abhängigkeiten per Dependabot | erfüllt |

## B-API

| | | Status |
|---|---|---|
| Authentifizierung | reicht das Delegations-Token `bdt_…` unverändert zurück, nie `X-API-Key` oder einen eigenen Schlüssel; prüft und loggt es nicht · Vorgabe `auto`: Token wenn vorhanden, sonst `B_API_KEY`, läuft also auch ohne b-api · Chart: streng `delegation` | erfüllt |
| Proxy-Eintrag | `compendious-text-generator` → Port 8000 · `forwardDelegation: true`, `delegationScopes: llm` · Header-Freigaben ein: `X-B3-*`, `b3`, `traceparent`, `tracestate`, `x-client-trace-id`, aus: `X-B3-TraceId` · `openApiPath` `/openapi.json` · Timeout ≥ 330 s | **offen, kritisch** |
| Rechte des Schlüssels | `chat/completions`, über das Token auf `llm` begrenzt · keine Routenverwaltung | erfüllt |
| Ruft selbst die b-api? | ja, nur LLM, mit dem Token der Anfrage · edu-sharing liest er direkt mit dem Gastkonto | erfüllt |
| Abhängigkeiten (Kompatibilitätsmatrix) | keine anderen Dienste · Scope `llm` · Route `kompendium` oder Modell `gpt-6-luna` | erfüllt |
| Modell heute | `gpt-6-luna` direkt; ist `B_API_ROUTE` gesetzt, geht jeder Aufruf an den Router, fehlt die Route, 10 min direkt | erfüllt |
| Routing | **Empfehlung:** Route `kompendium` mit Stufe 0 `gpt-6-luna` (Basis) und Stufe 1 `gpt-5.6-luna` (nur bei Ausfall) · fertig in [`route-kompendium.json`](https://scm.edu-sharing.com/edu-sharing/projects/wlo/compendious-text-generator/-/blob/main/deploy/b-api/route-kompendium.json) | Route anlegen |
| Limits | b-api lehnt ab (401/402/403/429) → der Dienst arbeitet ohne LLM weiter und nennt den Grund | Status-Codes bestätigen |

## Security und Konfiguration

| | | Status |
|---|---|---|
| Env-Variablen inklusive Defaults | 90, alle mit Vorgabe ([konfiguration.md](https://scm.edu-sharing.com/edu-sharing/projects/wlo/compendious-text-generator/-/blob/main/docs/uebergabe/konfiguration.md)) | erfüllt |
| Benötigte Secrets (ohne Werte) | `API_KEYS`, `ADMIN_TOKEN`, `METRICS_TOKEN`, `EDU_SHARING_USER`, `EDU_SHARING_PASSWORD`, alle optional · `B_API_KEY` nur ohne b-api | erfüllt |
| WLO / edu-sharing | Standardfelder; Repository nur für `node_id` und Teil 3, sonst Text-Input | erfüllt |

## Monitoring und Betrieb

| | | Status |
|---|---|---|
| Prometheus-Endpunkt | `GET /metrics` am Port 9000, optional `METRICS_TOKEN` | erfüllt |
| Applikationsmetriken und Alarmregeln | Anfragen, LLM, Tokens, Rückfälle, Daten · 25 Regeln mit Tests, im Chart als PrometheusRule | erfüllt |
| Log-Format und Trace-ID | JSON nach stdout mit `trace_id`, `span_id`, `request_id` · B3 an b-api und edu-sharing weitergegeben · Spans optional an Jaeger | erfüllt |

## Ressourcen und Kosten

| | | Status |
|---|---|---|
| RAM API | 3,3 GiB nach Start, 4,0 GiB warm, bis 4,7 GiB mit Seiten-Cache (2 Worker) · je weiterer Worker +2 GiB | gemessen |
| Grenzen im Container | über `WEB_CONCURRENCY` (Worker × 2 GiB + Grundbedarf ≤ Limit) · numpy/BLAS ein Thread je Worker | erfüllt |
| Empfehlung API | Request **2 CPU / 5 Gi**, Limit **4 CPU / 6 Gi** (Spitze 4,7 GiB + 28 %, CPU-Spitze 3,4 Kerne) | erfüllt |
| Updater | Request 128 Mi, Limit 1 Gi, Wikidata 2 Gi (geschätzt); nur während des Laufs | nachmessen |
| Storage | `zim` 60 Gi, `state` 5 Gi, `emptyDir` 2 Gi je API-Pod | erfüllt |
| LLM-Kosten | Standard rund 89.000 Tokens, unter 1 Cent je Kompendium · ohne KI 0 | erfüllt |
| Externe Kosten | keine | erfüllt |

## Übergabe

| | | Status |
|---|---|---|
| Ansprechperson in T4 | Jan Schachtschabel · Vertretung *offen* | offen |
| Einschränkungen | siehe Clusterfähigkeit und Offene Punkte | erfüllt |
| Links | [Übergabe](https://scm.edu-sharing.com/edu-sharing/projects/wlo/compendious-text-generator/-/blob/main/docs/uebergabe/README.md) · [Betrieb](https://scm.edu-sharing.com/edu-sharing/projects/wlo/compendious-text-generator/-/blob/main/docs/betrieb.md) · [Audit](https://scm.edu-sharing.com/edu-sharing/projects/wlo/compendious-text-generator/-/blob/main/docs/audits/2026-10-16-audit.md) · [Änderungen](https://scm.edu-sharing.com/edu-sharing/projects/wlo/compendious-text-generator/-/blob/main/CHANGELOG.md) | erfüllt |

## Offene Punkte

1. **Kritisch:** Proxy-Eintrag in der b-api mit `forwardDelegation`, `delegationScopes: llm` und Header-Freigaben – Team der b-api.
2. Status-Codes der b-api bei erreichtem Limit bestätigen – Team der b-api.
3. Route `kompendium` anlegen, im Chart `B_API_ROUTE=kompendium` setzen – Admin der b-api.
4. Cluster-Werte fürs Chart (StorageClass RWX, Namespaces für die NetworkPolicy, Ingress-Host, Secret); CronJobs im Cluster erstmals beobachten – T4 und T6.
5. Vertretung als Ansprechperson benennen.
6. Image-Größe: Modelle im Image lassen oder per Volume liefern – T4 und Owner.
7. Ende-zu-Ende-Test mit Delegations-Token über `/bapi/**` als Testnutzer – Owner mit dem Team der b-api.
