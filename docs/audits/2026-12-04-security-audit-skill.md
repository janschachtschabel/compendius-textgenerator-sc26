# Sicherheitsaudit compendius-textgenerator-sc26 – Release 3.0.1

Methode: [cloudflare/security-audit-skill](https://github.com/cloudflare/security-audit-skill) @ `c1c8a8c`, Durchlauf `run-1`, 04.12.2026.

> **Stand 3.0.2:** NV-1 (Route-Rückfall nur noch je Anfrage) und NV-2 (linearer Entschärfer, gemessen: 64.000
> Zeichen offene Marker 4,1 s → 4 ms, nur die Regex) sind behoben, mit Tests in `tests/test_route_fallback.py` und
> `tests/test_hostile_text.py`. NV-3 und NV-4 hängen an Einstellungen von GitHub und GitLab und bleiben offen.

## 1. Lauf

| | |
|---|---|
| Quelle | `25b42f2` (v3.0.1), Schnappschuss per `git archive`, ganzes Repository im Umfang |
| Profil | **quick**: eine Prüferwelle, ein abschließender Abdeckungskritiker, je Kandidat ein frischer Verifizierer |
| Budget | ohne festes Budget; eingesetzt: 10 Prüfer, 1 Kritiker, 4 Verifizierer (15 Agenten, wie geplant) |
| Ausführung | **nur Quellen.** Der Betreiber hat jede lokale Ausführung abgelehnt, auch die Container-Probe. Kein Zielcode lief. Deshalb kann kein Eintrag `confirmed` sein. |
| Frühere Läufe | keine kompatiblen (`docs/audits/` im Repo hat andere Formate); nichts übernommen |
| Zurückgestellt | 1 Einheit (Kritiker, Grund `quick_profile_final_critic`), siehe Abschnitt 7 |
| Außerhalb des Umfangs | keine; ausgeschlossene Begleitkataloge: Speichersicherheit (reines Python), RPC/Messaging, Desktop/Mobil |

**Das ist ein Teildurchlauf.** Quick-Profil und reine Quellprüfung: Der Lauf behauptet keine vollständige Abdeckung, und die Hinweise unten sind nicht bestätigt.

## 2. Lage in Kürze

Die Zugriffsgrenzen halten im Quelltext:

- **Schlüsselprüfung:** API-Schlüssel und Admin-Token werden vor dem Lesen des Bodys geprüft, mit konstantzeitigem Vergleich.
- **Interner Port:** Er hängt am Socket-Port, nicht an Headern.
- **Schlüsseltrennung:** Der b-api-Schlüssel des Aufrufers bleibt in seiner Anfrage.
- **Fremde Repositorien:** Sie bekommen kein Konto, und der Cache ist nach Herkunft getrennt.
- **Ausgabe:** Sie ist gegen Markup aus Quellen und Modell entschärft, und die Prüfansicht hat eine strikte CSP.
- **Updater:** Sie prüfen Hash und Host.

Es bleiben vier Hinweise. Zwei betreffen geteilten Zustand im Dienst:

- die Route-Umschaltung durch den b-api-Schlüssel eines Aufrufers;
- einen quadratischen Regex-Pfad.

Zwei betreffen Release-Wege in CI, deren Sicherheit an Host-Einstellungen hängt, die der Quelltext nicht zeigt. Der größte Hebel im Betrieb bleibt: `API_KEYS` überall setzen, wo der Dienst öffentlich erreichbar ist.

## 3. Bestätigte Befunde

Keine. Ohne Ausführung kann der Skill nichts bestätigen; verworfen wurde kein Kandidat.

## 4. Einzelbefunde

Entfällt (keine bestätigten Einträge). `FINDINGS-DETAIL.md` im Laufordner vermerkt das.

## 5. NEEDS VALIDATION

Ohne Schweregrad. Details, Spur und Prüfpläne in [2026-12-04-security-audit-skill-needs-validation.md](2026-12-04-security-audit-skill-needs-validation.md).

| # | Hinweis | Spur (Kern) | Offene Frage | Nächster lokaler Schritt | Prüfung durch den Betreiber |
|---|---|---|---|---|---|
| NV-1 | Der b-api-Schlüssel eines Aufrufers schaltet die LLM-Route für alle Aufrufer 10 Minuten auf den Direktanbieter um | `app/llm/client.py:561-562` wirft RouteMissingError vor dem Request-Key-Zweig (566), dann `chat()` → `_route_missing()` → `app/llm/routing.py:100` (geteilter Zeitstempel, 600 s) | Antwortet der b-api-Router einem fremden Schlüssel ohne Route mit 400 „No route configured“/404 statt 401? | Offline-Test im Stil von `tests/test_route_fallback.py`: Aufrufer-Token bekommt 400, danach Aufruf ohne Schlüssel; erwartet bei Fehler: Pfad `/api/v1/llm/openai/…` | Auf Staging einmal ein Delegations-Token ohne Route senden; Antwortcode und `/health` (route_missing) für ~10 min ansehen |
| NV-2 | Ein anonymer POST `/api/v2/compendium` kann einen Worker binden: `defuse()` scannt einen behaltenen `existing_markdown`-Block quadratisch | `app/markup/safe_markdown.py:43` (`_OWN`, ungebremstes `[^\n]*?`), erreicht über `app/compose/regeneration.py:150` und `app/synthesis/writer.py:204`; Hash im Marker wird nie geprüft | Wachstumskurve nicht gemessen; Wirkung hängt an `API_KEYS`, `RATE_LIMIT`, Body-Grenze am Gateway, Worker- und Probe-Zeiten | `defuse('<!-- f: ' * k)` für k = 1000…8000 mit Zeitlimit timen; erwartet etwa ×4 je Verdopplung | `API_KEYS`/`RATE_LIMIT`, Body-Grenze von Ingress/Proxy, Worker-Zahl und Probe-Timeouts nachsehen |
| NV-3 | Jeder gepushte `v*`-Tag veröffentlicht den getaggten Commit als Image und Chart, ohne Prüfung, dass er auf main liegt | `.github/workflows/ci.yml:11`, `96`, `161`, `212`, `223` | Gibt es eine Tag-Regel für `v*` und Review-Pflicht auf main? Wer hat Schreibrechte? | Wegwerf-Repo, Publish-Schritte durch `echo` ersetzt, Tag auf Commit außerhalb von main | GitHub → Rules/Rulesets, Branch-Schutz, Environments lesen (keine Tags pushen) |
| NV-4 | GitLab-Branch-Pipelines melden sich mit dem Push-Zugang der Registry an und schreiben ins selbe Repository, auf `:main` und in den Build-Cache, den Releases lesen | `.gitlab-ci.yml:13`, `75`, `182`, `214`, `222`; `_helpers.tpl:9`; ein Branch namens `buildcache` überschreibt den Cache-Tag | Sind `DOCKER_PASSWORD`/`DOCKER_USERNAME` geschützte Variablen? Sind Tags in der Registry geschützt? Wer darf Branches pushen? | `.gitlab-ci.yml` offline auflösen (extends), TAG-Ausdruck für `feature-x` und `buildcache` berechnen | GitLab → CI/CD-Variablen (Protected), geschützte Branches, Tag-Schutz in docker.edu-sharing.com |

## 6. Härtungshinweise und gute Muster

Härtungshinweise (keine Befunde, aus den Prüfernotizen, zusammengefasst):

**Betrieb und Zugang**
- `docker-compose.yml` veröffentlicht `0.0.0.0:8000` mit leeren `API_KEYS`/`METRICS_TOKEN`; mit `B_API_KEY_SOURCE=auto` zahlt der Dienstschlüssel für Aufrufer ohne Token. Dieselbe Datei dient Hostinger. Startwarnung vorhanden; erwägen: Start verweigern oder an 127.0.0.1 binden.
- Mit `EDU_SHARING_USER` liest jeder Aufrufer hinter dem Schlüsseltor, was das Dienstkonto sieht (D112, dokumentiert). Konto auf Gastniveau halten oder `API_KEYS` dann verlangen.
- Helm: Delegation mit leeren `API_KEYS`, NetworkPolicy aus, Ingress ohne Schutz möglich; Chart-Warnung oder Abbruch erwägen.
- `GET /ui/options.json` ist ungeschützt und wiederholt die LLM-Prüfmeldung; schützen oder auf einen Wahrheitswert kürzen.
- `/docs`, `/redoc`, `/openapi.json` sind standardmäßig offen und teilen die Herkunft mit dem Schlüssel in `sessionStorage` der Prüfansicht.

**LLM und Schlüssel**
- Geteilter Ausfallschalter (`app/llm/client.py:541-542,616-637`) und Fehlerzähler (620) zählen auch Fehler und Erfolge mit Aufruferschlüsseln. Das gehört zur selben Klasse wie NV-1.
- `app/llm/credentials.py:84-86`: Der Delegations-Header ist im auto-Modus ohne `bdt_`-Prüfung.
- `_redact` maskiert nur exakte Treffer (`client.py:838-845`).
- Bei `http://` in `B_API_BASE_URL` fehlt eine Warnung (`wiring.py:100-117`). Bei `EDU_SHARING_BASE_URL` mit Konto wird nur gewarnt (277-281).
- Indirekte Anweisungen in ZIM- oder edu-sharing-Texten können den Wortlaut der Modellwissen-Sätze steuern; diese bleiben markiert.
- Admin-Vorlagentext steht wörtlich in der Systemnachricht; das ist unkritisch, solange nur Admins Vorlagen bearbeiten.

**Ressourcen**
- `_SITE_USES_COOKIES` (`knowledge.py:68`) arbeitet linear, aber mit großer Konstante.
- Die Deadline ist kooperativ und unterbricht keine CPU-gebundene Regex-Arbeit.
- Dem `/docs`-Beispiel für `existing_markdown` fehlt `hash=` (Korrektheit).

**Updater und Dateien**
- `KiwixCatalog.entries` hat keine Byte-Grenze und keine Prüfung des Endhosts (`catalog.py:174-189`).
- Dateinamen aus `active.json` werden beim Lesen nicht geprüft.
- Wikidata: Name und URL sind nicht aneinander gebunden.
- `_adopt` übernimmt lokale `*.zim` ohne Hash-Prüfung.

**Lieferkette**
- `helm dependency update` statt `build` (`.gitlab-ci.yml:147`).
- Die delete-pod-Komponente hängt an `@main`.
- `$DIND_IMAGE` und `apk add` sind ungepinnt im Job mit Registry-Zugang.
- kubeconform-CRDs kommen von `@main`.
- Der uv-Cache wird zwischen Branches und Tags geteilt.
- `.gitignore` deckt `.env.*`, `*.pem`, `*.key` nicht ab.
- Ein CVE-Abgleich (OSV/pip-audit) lief mangels Ausführung nicht; das gehört in die CI.

**Prüfansicht und Repositorien**
- Die Überschriftsebene vor `createElement` begrenzen (`view_knowledge.mjs:43`, `render.mjs:51`).
- Ein Regressionstest sollte zeigen, dass jeder Cache-Schlüssel `client.scope` enthält.

Gute Muster im Quelltext:

- **Tore und Ports:** `GatedRoute` prüft vor dem Body. Das Admin-Tor antwortet 404, solange kein Token gesetzt ist, und vergleicht mit `hmac.compare_digest`. Der interne Port hängt am Socket.
- **Schlüssel:** Aufruferschlüssel stehen in einer ContextVar, Modellprüfungen laufen unter `own_key_only()`. Die Keksdose nimmt keine Cookies an, `follow_redirects=False`.
- **Repositorien:** Allowlist mit frisch gebauter URL; Fremdhosts bekommen kein Konto.
- **Ausgabe:** Zitate werden geprüft, Modelltext wird escaped. Die Prüfansicht hat eine CSP `default-src 'none'` und kein `innerHTML`.
- **Updater:** ZIM, Wikidata und GND laufen mit Allowlist, SHA-256 und atomarem Austausch. Die Updater bekommen keine Geheimnisse.
- **Build:** Basisimages per Digest gepinnt, `uv sync --locked`, spaCy-Rad mit Prüfsumme.
- **Helm:** non-root, Root-Dateisystem nur lesbar, `drop ALL`, kein Service-Account-Token.

## 7. Abdeckung

Ledger: 15 Einheiten, davon **11 covered, 3 candidate, 0 blocked, 1 deferred**.

- Die drei `candidate`-Einheiten führen zu NV-1 bis NV-4 (die CI-Einheit trägt zwei).
- Der Abschlusskritiker meldete eine fehlende Einheit, keine Neuzuweisung. Sie ist `deferred` mit Grund `quick_profile_final_critic`: **Fairness geteilter Kapazität und Worker-Aushungerung.** Sie betrifft:
  - das prozessweite LLM-Semaphor (`app/llm/client.py:265-266`);
  - `PROVIDER_CONCURRENCY` 2;
  - die kooperative Deadline ohne Disconnect-Prüfung;
  - die Ratenbegrenzung, die aus ist und am `client.host` hängt;
  - die Vervielfachung je Anfrage (`BLOCK_BUDGET_FACTOR`, `MAX_LOOKUPS`, Tokenobergrenzen).

  Diese Einheit hat kein Prüfer bearbeitet. Ein `standard`-Lauf sollte sie aufnehmen.
- Wichtige Ausschlüsse: Speichersicherheit (reines Python, libzim als Abhängigkeit), RPC/Messaging, Desktop/Mobil. Ein CVE-Abgleich der Abhängigkeiten fand nicht statt.

Validatoren (Container `node:24-alpine`, ohne Netz): `validate-coverage-ledger.cjs` PASS (15 Einheiten), `validate-findings.cjs` PASS (4 Einträge).
