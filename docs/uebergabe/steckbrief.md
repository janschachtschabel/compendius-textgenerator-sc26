# Technischer Service-Steckbrief

[Übergabe](README.md) · Stand 04.12.2026 · Vorlage „Technischer Service-Steckbrief“ von Team 6 · Details:
[Antworten für das IT-Team](anforderungen.md), [Leitfaden für Dienste](leitfaden-dienste.md)

🟢 vorhanden / geprüft · 🔴 nicht vorhanden · 🔵 in Klärung / in Nacharbeit

## Stammdaten

| | |
|---|---|
| **Service** | Kompendiale Texte (`compendious-text-generator`) |
| **Funktionalität** | Erstellt zu einem Thema einen belegten Sachtext aus Wikipedia, Klexikon, Lehrplänen und WLO-Sammlung; dazu Lehrplanbezüge, Sammlungsüberblick, Frage-Antwort-Paare, Entitäten (Wikidata, GND) |
| **Stabile Version** | 🟢 vorhanden (3.0.2 · GitLab-Tag 0.0.10) |
| **Technischer Owner** | Jan Schachtschabel (Vertretung offen) |
| **Jira** | 🟢 vorhanden ([GEN-323](https://edu-sharing.atlassian.net/browse/GEN-323), [GEN-346](https://edu-sharing.atlassian.net/browse/GEN-346)) |
| **Deployment Status** | 🟢 extern (Testserver) · 🔴 staging · 🔴 prod |
| **Repository** | 🟢 vorhanden ([GitLab](https://scm.edu-sharing.com/edu-sharing/projects/wlo/compendious-text-generator); Entwicklung auf [GitHub](https://github.com/janschachtschabel/compendius-textgenerator-sc26)) |
| **OpenAPI Spec** | 🟢 vorhanden (`GET /openapi.json`, `/docs`) |
| **Pipeline und Git-Tags** | 🟢 vorhanden (Branch → `:<slug>`, Tag → `:X.Y.Z`, je mit Chart; delete-pod für Staging, eingeschaltet mit `K8S_STAGING_ENABLED`) |
| **Endpunkte** | 🟢 vorhanden (öffentlich: `/api/v2/…`; Infrastruktur: `/health`, `/ready`, `/metrics`) |
| **Endpunkte auf zwei Ports** | 🟢 vorhanden (8000 öffentlich, 9000 Infrastruktur) |
| **Header / Content-Types** | 🟢 geprüft (ein: `Authorization`, B3, `traceparent`; aus: `X-B3-TraceId`; nur JSON) |
| **Asynchrone Job-Endpunkte** | 🟢 geprüft (keine, alles synchron) |
| **Timeout für Requests** | 🟢 geprüft (Dienst 300 s, Proxy ≥ 330000 ms = 5,5 min) |
| **Readiness Status** | 🔵 In Nacharbeit (Proxy-Eintrag, Route, Cluster-Werte) |

## Architektur

| | |
|---|---|
| **Überblick** | FastAPI-Anwendung; ein Image für API und vier Updater (CronJobs); zwei Volumes ([Diagramme](https://scm.edu-sharing.com/edu-sharing/projects/wlo/compendious-text-generator/-/blob/main/docs/entwicklung/10-architektur.md)) |
| **Horizontale Skalierbarkeit** | 🟢 geprüft (ja; Volumes RWX, Updater je genau einer) |
| **Integriert in B-API** | 🔵 In Klärung (Proxy-Eintrag mit `forwardDelegation` offen) |
| **Schreibt Suggestions** | 🟢 geprüft (nein) |
| **Nutzt Routing** | 🟢 geprüft (ja: Route `kompendium`, noch anzulegen; bis dahin `gpt-6-luna` direkt) |
| **Nutzt API Keys** | 🟢 geprüft (nein: Delegations-Token der Anfrage; eigener Schlüssel nur ohne b-api) |
| **Repo über B-API** | 🟢 geprüft (nein: liest edu-sharing direkt mit dem Gastkonto) |
| **Benötigte Dienste** | 🟢 geprüft (b-api für LLM; edu-sharing optional) |

## Deployment und Infrastruktur

| | |
|---|---|
| **HELM** | 🟢 vorhanden ([`deploy/helm/compendious-text-generator`](https://scm.edu-sharing.com/edu-sharing/projects/wlo/compendious-text-generator/-/tree/main/deploy/helm/compendious-text-generator); nach IT-Vorgaben 02.12., Common Lib) |
| **Docker-Files** | 🟢 vorhanden (`Dockerfile`, `docker-compose.yml`) |
| **Abschaltbare Komponenten** | 🟢 geprüft (ja: Updater, LLM, Prüfansicht, Metriken, Tracing) |
| **Datenbank** | 🟢 geprüft (nein; SQLite nur lesend) |
| **Große Daten** | 🟢 geprüft (ja: Kiwix-Archive 19 GB auf Volume RWX, 60 Gi) |

## Security und Konfiguration

| | |
|---|---|
| **Authentifizierung** | 🟢 geprüft (über die b-api; ohne b-api optional `API_KEYS`) |
| **Network Policy** | 🟢 vorhanden (Common Lib, nur eingehend; aus wie vorgegeben) |
| **ENV Variablen** | 🟢 geprüft (90, alle mit Vorgabe: [konfiguration.md](https://scm.edu-sharing.com/edu-sharing/projects/wlo/compendious-text-generator/-/blob/main/docs/uebergabe/konfiguration.md)) |
| **Benötigte Secrets** | 🟢 geprüft (keine Pflicht; optional `API_KEYS`, `ADMIN_TOKEN`, `METRICS_TOKEN`, edu-sharing-Konto) |
| **Sicherheitsaudit** | 🟢 geprüft (04.12., security-audit-skill von Cloudflare, nur Quellen: [Bericht](https://scm.edu-sharing.com/edu-sharing/projects/wlo/compendious-text-generator/-/blob/main/docs/audits/2026-12-04-security-audit-skill.md); zwei Hinweise in 3.0.2 behoben, einer offen für die Pipeline) |

## Monitoring und Betrieb

| | |
|---|---|
| **Prometheus** | 🟢 vorhanden (`/metrics`, Port 9000) |
| **Alarmregeln** | 🟢 vorhanden (25 Regeln, PrometheusRule im Chart, je Regel abschaltbar) |
| **B3-Tracing** | 🟢 vorhanden (B3 und `traceparent`, an b-api und edu-sharing weitergegeben; `trace_id` in Logs und Fehlern) |

## Ressourcen und Kosten

| | |
|---|---|
| **CPU, RAM und Storage** | 🟢 vorhanden (API: Request 2 CPU / 5 Gi, Limit 4 CPU / 6 Gi; Volumes 60 Gi + 5 Gi) |
| **Kostenschätzung** | 🟢 vorhanden (unter 1 Cent je Text mit KI, ohne KI 0; keine externen Kosten) |

## Abweichungen von den IT-Vorgaben

- uid/gid 10001 statt 1000 (Nutzer des Images)
- Readiness auf `/ready` am Port `management` (am API-Port gibt es keine Proben)
- Image bis zur Registry der IT von GHCR (`image.registry`, `image.repository`)

## Offene Punkte

1. **Kritisch:** Proxy-Eintrag mit `forwardDelegation`, `delegationScopes: llm` und Header-Freigaben – b-api-Team
2. Route `kompendium` anlegen – Admin der b-api
3. Cluster-Werte fürs Chart (StorageClass RWX, Secret) – T4 und T6
4. IT: Registry-Pfad (Nr. 11), Ablage der Charts (Nr. 10), delete-pod-Agent, Komponente und Namespace (Nr. 7, 8), Egress (Nr. 5)
5. Status-Codes der b-api bei erreichtem Limit bestätigen – b-api-Team
6. Vertretung benennen; Image-Größe (579 MB, Modelle im Image) entscheiden
7. Ende-zu-Ende-Test mit Delegations-Token über `/bapi/**`
8. Registry-Zugang der Pipeline: `DOCKER_PASSWORD` nur für geschützte Refs, Tags `X.Y.Z`, `main` und `buildcache` geschützt (Audit NV-4) – IT
