# Plan: Kompendium-API v2 (`compendious-text-fastapi`)

Stand: 2026-09-23, Fassung v22 (siehe Änderungsprotokoll) · Status: Phasen 0 bis 6 umgesetzt (Phase 2
teilweise), danach Umbau U1 bis U6 ([docs/umbau.md](docs/umbau.md); U1 hat den v1-Vertrag aus Phase 6 wieder
entfernt); Phase 7 teilweise (CI mit Image-Build, Image in der GitHub Container Registry, Release 2.0.0,
Prometheus-Überwachung, Betriebshandbuch; offen: Vergleichslauf und Umstellung); Code in `github.com/janschachtschabel/compendius-textgenerator-sc26`.
Abschnitte, die noch nicht Umgesetztes beschreiben, sind als „geplant“ markiert · Grundlage: Code-Analyse von
`alterCode/compendious` (alter Dienst), `../kompendium-test` (ZIM-/Matching-Prototyp),
`../mem-schule-optik` und `../mem-schule-abruf` (gezielter Abruf von Lehrplanelementen zu einem
Thema per MEM-SPARQL), `../lehrplan-ontologien` (nur die Notizen zum MEM-Import: RDF-Struktur,
gemessene Lehrplanzahlen, Landesklassen) sowie der WLO-Skills zu b-api und edu-sharing-REST.

---

## 0. Kurzfassung

**Empfehlung: sauberer Neubau in diesem Repo, aber nicht auf der grünen Wiese.**
Der fachliche Kern wird der in `kompendium-test` erprobte Offline-Pfad
(Kiwix-ZIM → Segmentierung → Slot-Matching → extraktive Synthese mit Zitationen).
Der alte Dienst bleibt ausschließlich als **Schnittstellen-Vertrag** erhalten
(Pfade, Request- und Response-Schemata), sein Innenleben (LLM-Linker → Wikipedia-Live-API →
ein großer LLM-Prompt) wird vollständig ersetzt.

Warum Neubau statt Überarbeitung:

1. Die alte Architektur ist um das LLM herum gebaut (Entities → Prompt → Freitext). Die
   Zielstruktur (drei Teile, 13 Bausteine, Facetten, Belegpflicht) hat mit diesem Datenmodell
   nichts gemeinsam.
2. Die Wikipedia-Live-API ist Single Point of Failure (Notschalter `WIKIPEDIA_ENABLED`, Commit
   `6b302ba "disable wikipedia requests via env (GEN-314)"`).
3. Das README erklärt die Codebasis selbst zum KI-generierten Proof of Concept.
4. Der Prototyp liefert bereits 7 s Laufzeit, 0 € LLM-Kosten und 100 % Belegquote — er muss
   gehärtet, entkoppelt und um Teil 2 und Teil 3 ergänzt werden, nicht neu erfunden.

| Kriterium | Alt (`alterCode`) | Neu (v2, Regelmodus) |
|---|---|---|
| Laufzeit je Kompendium | 45–90 s (README) | ca. 5–10 s (Prototyp: 7 s mit ZIM) |
| LLM-Aufrufe je Kompendium | 2–15 (Linker, Synonym-Fallbacks, Text, ggf. QA) | 0 im Standard; optional (D33) `extraction=llm` einer je Baustein, `generation` 2–3 (`llm-fast`) bis 10 (`llm`); beide auf `llm` bei Optik 20 |
| Externe Live-Abhängigkeit zur Inferenzzeit | Wikipedia-API, b-api | keine; edu-sharing (eigene Infrastruktur) und b-api nur optional |
| Quellenbindung | 10 Wikipedia-Extracts im Prompt, kein Nachweis je Aussage | jede Aussage mit Zitationsnummer, Quelle, Revisionsstand, Lizenz |
| Struktur | vom LLM frei gewählt | Template-gesteuert (SC26, 13 Bausteine, editierbar) |
| Teile | nur Weltwissen | Weltwissen + Lehrplanbezüge + Sammlungsüberblick |

Startkonfiguration: deutsche Wikipedia (`nopic`, ca. 14 GB) und Klexikon (ca. 130 MB); weitere
Kiwix-Archive sind über das Abo-Manifest zuschaltbar. Eingabe ist ein Thema oder die nodeId einer
Sammlung, deren Metadaten dann das Thema liefern. Lehrpläne werden wöchentlich, ZIM-Dumps monatlich
geprüft; zur Inferenzzeit wird nichts von Dritten abgerufen.

---

## 1. Ausgangslage und Befunde

### 1.1 Alter Dienst (`alterCode/compendious`)

Endpunkte: `GET /health`, `POST /api/v1/linker`, `POST /api/v1/compendium`, `POST /api/v1/qa`,
`POST /api/v1/pipeline`, `POST /api/v1/pipeline-compendium-only`,
`POST /api/v1/utils/{split,synonyms,translate}`, Swagger unter `/docs`.

Pipeline: Linker (LLM `generate`/`extract` → Wikipedia-Batch-API → Fallbacks: Namensvarianten,
LLM-Synonyme) → Compendium (ein LLM-Aufruf, System-Prompt 665–805 Tokens, `max_tokens=4000`,
`temperature=0.7`) → optional QA (LLM).

Befunde im Code:

- Fehler werden als Markdown `# Fehler bei der Generierung …` mit HTTP 200 zurückgegeben
  (`core/compendium.py`, `generate_compendium_via_llm`). Konsumenten können Fehler nicht erkennen.
- Themenheuristik `extract_topic_from_text` nimmt den ersten Satz bis zum Punkt (bricht bei
  „10. Klasse", eigener ToDo-Kommentar im Code).
- Synchroner OpenAI-Client in `async`-Endpunkten blockiert den Event-Loop.
- Rate-Limiter drosselt eingehende Requests pro IP, nicht die Upstreams (ToDo im Code).
- Logging auf DEBUG in Datei innerhalb des Containers.
- Tests decken nur gemockte LLM-Pfade ab; die Kernlogik (Prompting) ist nicht testbar.
- Kostentreiber laut `scripts/cost_report_compendium.py`: Output-Deckel 4.000 Tokens je Aufruf.

Erhaltenswert: Endpunkt-Vertrag und Pydantic-Modelle, uv-/Dockerfile-/GitLab-CI-Gerüst,
b-api-Anbindung per `X-API-KEY`, Hilfsfunktion `split_text`.

### 1.2 Prototyp `kompendium-test`

Funktioniert: ZIM-Adapter (libzim), Multi-ZIM (Wikipedia + Klexikon + Wikibooks + Wikiversity),
Segmentierung nach Überschriften, SQLite-FTS5-Wissensbasis, acht Matching-Strategien mit Registry
und Comparator, Template-Manager (`standard`, `sc26`, `mindmap16`, Custom-CRUD, LLM-Kurztexte),
extraktive Synthese mit Zitationen, Claim-Verifier, Markdown/HTML/JSON, ZIM-Manager
(OPDS-Katalog, Download mit Fortschritt, aktive Archive). Messwerte aus
`scratch/after_optimization_report.json`: 6,9–7,4 s mit ZIM gegenüber 12,6–28,9 s Live-API,
15–16 von 16 Slots belegt.

Was noch nicht trägt:

1. **Overfitting auf das Testthema Optik.** Harte Signalwörter in fünf Matchern, im Planner und
   in der Segmentierung („optotechniker", „feinoptiker", „ernst abbe", „kepler", „visby",
   „sehhilfen", „wellenoptik", „brechungsgesetz" …). Bei jedem anderen Thema greifen diese
   Regeln ins Leere oder verzerren die Zuordnung.
2. **Regel-Duplikation.** Dieselben Slot-Guardrails (Akteure, Beruf, Regularien) sind fünfmal
   kopiert. Sie gehören in einen einzigen, template-gesteuerten Policy-Layer.
3. **Matching-Qualität nicht belegt.** Eigener Befund (`user_msg_optik.txt`): Zuordnungen passen
   auch mit Cross-Encoder nicht zuverlässig zu den Überschriften. Es gibt keinen Goldstandard,
   nur Slot-Abdeckung und Jaccard zwischen Matchern.
4. **Dünne Abschnitte.** Fest `top_k=3` Chunks je Slot; Korpus nur Hauptartikel plus zwei bis drei
   verlinkte Artikel. Die Xapian-Volltextsuche des ZIM bleibt ungenutzt, obwohl sie in 49 ms
   passende Artikel liefert (Test am 14-GB-Dump: „Optik Brechung Linse" → „Linse (Optik)",
   „Brechung (Physik)", „Brennweite", „Matrizenoptik").
5. **Facetten** sind Heuristiken im Synthesizer, nicht deklariert und nicht prüfbar.
6. **Betriebsfähigkeit.** Globale Singletons beim Import (`ZimManager("data")`,
   `TemplateManager("data")`), `print()` statt Logging, keine Authentifizierung für Download
   und Löschen, `templates.json` wird bei jedem Start überschrieben, Hugging-Face-Modelle werden
   zur Laufzeit aus dem Netz geladen.
7. **Schwergewicht ohne Nachweis.** torch (507 MB) plus Modelle (rund 1,3 GB) für
   `extractive_qa` und `cross_encoder`, ohne Beleg, dass sie BM25 + Char-TF-IDF + Model2Vec
   schlagen.
8. **Generierte Bausteine** sind schwach: Glossar per Regex auf „ist ein/bezeichnet", kein
   Akteursverzeichnis.
9. **Satzsplitting** zerreißt Ordnungszahlen („Visby-Linsen aus dem 11. Einige dieser Linsen …",
   sichtbar in `output/optik_kompendium.md`).

### 1.3 Rahmenbedingungen (geprüft am 2026-09-17)

| Bereich | Befund |
|---|---|
| ZIM-Dumps lokal | `wikipedia_de_all_nopic_2026-01` 14 GB, 5,04 Mio. Artikel; `klexikon_de_all_maxi_2026-08` 129 MB, 5.664 Artikel; `wikibooks_de_all_nopic_2026-01` 2,7 GB; `wikiversity_de_all_nopic_2026-07` 1,2 GB. Alle mit Volltext- und Titelindex (`_ftindex:yes`). |
| libzim | Volltextsuche 49 ms, Titel-Suggestion 269 ms (kalt), Python 3.13 läuft. |
| b-api | Header `X-API-KEY`, Provider `academiccloud` und `openai`, Limits instabil (21.08.: ~6 req/s, 26 parallel; 12.08.: 2 parallel). Reasoning-Modelle brauchen `enable_thinking:false` bzw. `max_completion_tokens`. Modell-IDs ändern sich ohne Ankündigung. |
| MEM-Triplestore | `https://sparql.mem.edufeed.org/sparql/`, Virtuoso ohne Reasoning. 2.514 Lehrpläne: BY 1707, SN 532, RP 229, BB 46, BE im BB-Graphen (gemessen 2026-09-02). Client mit geprüften IRIs und 49 Offline-Tests liegt in `mem-schule-optik`. Fallen dokumentiert: keine `*`/`+`-Pfade (Speicherfehler), `BFO_0000051` transitiv über-asserted, Labels ohne Sprachtag. |
| edu-sharing | Kompendium-Property `ccm:oeh_collection_compendium_text` (Liste mit einem Markdown-Eintrag), Schreiben nur per `POST …/property?property=…` (PUT /metadata verwirft still). Sammlung: `GET /collection/v1/collections/-home-/{id}` (+ `childReferencesCount`), `…/children/references`, `…/children/collections`. Volltext: `GET /node/v1/nodes/-home-/{id}/textContent`, Median 4,6 s, max 9,2 s. Öffentliche Sammlungen anonym lesbar. |
| Zielstruktur bestätigt | Das WLO-MCP-Tool `get_compendium_text` beschreibt den Text bereits als „(1) Weltwissen in Facetten, (2) Kompetenzen und Lehrplanbezüge nach Bildungsstufe und Bundesland, (3) kurze Vorstellung der Sammlungsinhalte". |
| MEM-Import-Wissen | `lehrplan-ontologien/docs/mem-schule-rdf-struktur.md` und `docs/plans/2026-09-02-mem-import-und-export-konsistenz.md`: sieben CE-Basistypen mit Klassen- und Funktions-IRIs, Baumabruf mit Rekonstruktion der echten Eltern, Zuordnung Endpunkt-Klasse → CE-Typ (13 von 20 tatsächlich genutzten Landesklassen fehlten in der generierten Tabelle, z. B. `Kompetenzerwartung (BY)` 54.307, `Lernziel und Lerninhalt (SN)` 106.334, `Kompetenz (RP)` 20.694 Knoten). Nur dieser Import-Teil ist für v2 relevant. |
| Deployment | GitLab `scm.edu-sharing.com`, Image `…/projects/wlo/compendious-text-fastapi:<branch|tag>`, uv + Python 3.13, Ruff, mypy strict, pytest. |

---

## 2. Ziele und Nicht-Ziele

Ziele (prüfbar):

- **Z1 Drop-in.** Alle bisherigen Pfade antworten mit kompatiblem Schema. Nachweis: Contract-Tests
  gegen die alten Pydantic-Modelle.
- **Z2 Ohne KI vollständig.** Ein Kompendium mit allen drei Teilen entsteht im Regelmodus mit
  0 LLM-Tokens; Laufzeit p95 ≤ 15 s bei warmem Betriebssystem-Cache.
- **Z3 Keine Live-Abhängigkeit von Dritten zur Inferenzzeit.** Wikipedia, Kiwix-Katalog und MEM
  werden nur in Hintergrundjobs angesprochen. edu-sharing (eigene Infrastruktur) und b-api
  (optional) sind zur Inferenzzeit erlaubt.
- **Z4 Editierbare Kategorien.** Bausteine, Facetten, Ein-/Ausschlüsse und Überschriften-Muster
  liegen als versionierte Templates vor; einzelne Abschnitte lassen sich nachträglich neu erzeugen,
  redaktionell geprüfte bleiben erhalten.
- **Z5 Belegpflicht.** Jede Aussage in Teil 1 trägt Zitationsnummer, Quelle, Revisionsstand und
  Lizenz; das Dokument trägt Governance-Frontmatter.
- **Z6 Betrieb.** ZIM-Abonnement per Manifest, automatische Aktualisierung mit atomarem Wechsel,
  Volume-Sizing, Health- und Readiness-Endpunkte.
- **Z7 Messbare Qualität.** Goldstandard und Metriken existieren, bevor der Standard-Matcher
  festgelegt wird.

Nicht-Ziele (dieser Ausbaustufe): Web-Dashboard des Prototyps (nur Swagger; Redaktions-UI
gehört in die edu-sharing-Oberfläche), englische Kompendien (technisch über `wikipedia_en`-ZIM
später möglich), Bilder, QA-Generierung ohne LLM.

**Nachtrag 2026-09-23:** Z1 gilt nicht mehr. Umbau U1 hat den v1-Vertrag am 2026-09-20 entfernt (Fassung v20);
es gibt nur noch die Endpunkte unter `/api/v2` sowie `/health`, `/ready` und `/metrics`. Auch das Nicht-Ziel
„QA-Generierung ohne LLM“ ist überholt: `POST /api/v2/qa` erzeugt Paare ohne LLM (Stufe `rule-based`; die Stufen
`parse-based` und `models` gab es bis D57), `llm` ist eine Option ([docs/umbau.md](docs/umbau.md), Abschnitt 3).

---

## 3. Zielarchitektur

### 3.1 Übersicht

```
Client (edu-sharing KI-Workflow, Redaktion, Skripte)
  │  POST /api/v1/pipeline-compendium-only  (Legacy-Vertrag)
  │  POST /api/v2/compendium                 (strukturierter Vertrag)
  ▼
FastAPI ── Legacy-Adapter v1 ──► Orchestrator (3 Teile, Ergebnis-Cache)
  │
  ├─ Teil 1 Weltwissen   ZimRegistry ─► Korpus ─► Segmentierung ─► KnowledgeStore (SQLite FTS5)
  │                       ─► Slot-Matching (Lexikon → Ranking → Policy) ─► Synthese (extraktiv | LLM)
  │                       ─► Facetten + Lint ─► Sections
  ├─ Teil 2 Lehrpläne    LehrplanCache (SQLite, aus MEM-Harvest) ─► Themen-Match ─► Rendering
  ├─ Teil 3 Sammlung     edu-sharing REST (Sammlung, Referenzen, Untersammlungen) ─► Überblick
  │                       optional: Wissens-Sammlung ─► zusätzliche Quellen für Teil 1
  ▼
Assembler ─► Markdown (Frontmatter + Teil 1–3 + Quellen + Glossar) + JSON (outline, sources, audit)

Jobs (Sidecar oder CronJob, gleiches Image):
  compendium zim sync          monatlich: Kiwix-OPDS prüfen, laden, verifizieren, atomar aktivieren
  compendium lehrplan check    wöchentlich: Zählabfrage je Land und Fach gegen MEM, Vergleich mit Cache
  compendium lehrplan harvest  Vollabzug MEM-SPARQL in den LehrplanCache (bei Änderung, sonst monatlich)
  compendium cache prune       Ergebnis- und Volltext-Cache aufräumen

Volumes: /data/zim (Archive, active.json)   /data/state (SQLite: lehrplan.db, cache.db, templates/)
```

**Nachtrag 2026-09-23:** Den Legacy-Vertrag aus Diagramm und Paketstruktur (3.2: `api/v1/`, Tests `contract (v1)`,
`MIGRATION.md`) gibt es nicht mehr; Umbau U1 hat ihn am 2026-09-20 gelöscht (Fassung v20). Kompendien entstehen
nur noch über `POST /api/v2/compendium`, die Nachfolger der übrigen v1-Endpunkte nennt 8.1.

### 3.2 Paketstruktur

```
compendious-text-fastapi/
├── pyproject.toml            uv; Extras: [ml] (torch, sentence-transformers), [dev]
├── Dockerfile                Multi-Stage; Build-Arg PROFILE=base|ml; Modelle im Image
├── docker-compose.yml               api + zim-updater (Sidecar) + Volumes
├── config/
│   ├── zim_subscriptions.yaml   Abo-Manifest (Profile compact|full)
│   ├── facets.yaml              Facetten-Deklaration (11 Facetten, Zulässigkeit, Kardinalität)
│   ├── heading_lexicon.yaml     Wikipedia-Überschriften → Bausteine
│   └── subjects.yaml            WLO-Fach-Vokabular → MEM-Schulfach-Labels
├── app/
│   ├── main.py, settings.py, logging.py, deps.py
│   ├── api/v1/                Legacy-Router (Schemata unverändert) → Adapter auf Orchestrator
│   ├── api/v2/                compendium, templates, zim, lehrplan, matching, collections, admin
│   ├── domain/                Source, Chunk, Slot, Section, Facet, Compendium (Pydantic)
│   ├── sources/
│   │   ├── zim/               archive (libzim), html (HTML→Abschnitte), registry (Auflösung, Korpus), subscriptions, catalog, downloader, active, refresh
│   │   ├── wlo/               edu-sharing-Client (Sammlung, Referenzen, textContent), Lizenz-Policy
│   │   └── lehrplan/          vocab, sparql, queries, tree, store (SQLite+FTS5), harvest, stufen, matcher, render, subjects, part
│   ├── knowledge/             store (FTS5), segmentation, related (Linkranking), aliases
│   ├── matching/              lexicon, lexical (BM25, Char-TF-IDF), embeddings (Model2Vec), rerank (optional), policy, registry, eval
│   ├── templates/             manager, schema, builtin/{standard,sc26}.json, validation
│   ├── synthesis/             writer (Bausteine schreiben), extractive, extraction und selection (LLM-Satzauswahl, D33), llm (Evidenzblock, LLM-Baustein), citations (Belegprüfung), actors, glossary, sources_section, facets, lint
│   ├── compose/               assembler, frontmatter, markdown, partial_regeneration
│   ├── llm/                   client (b-api), prompts (IDs, Versionen), budget, budget_store (Tageszähler in STATE_DIR), deadline (Anfragefrist), gateway (Verfügbarkeit, Modi), report (Audit, Frontmatter)
│   ├── jobs/                  runner (--loop, Trigger-Datei), zim_sync; später lehrplan_harvest, cache_prune
│   └── cli.py, cli_zim.py, cli_eval.py, cli_lehrplan.py   argparse: generate, templates, zim …, eval …, lehrplan status|check|harvest|search
├── tests/                     unit, integration (Sample-ZIM offline), contract (v1), golden
├── eval/                      gold/*.jsonl, run_eval.py, reports/
└── docs/                      PLAN.md (dieses Dokument), MIGRATION.md, ADRs, RUNBOOK.md
```

### 3.3 Übernahme aus dem Prototyp

| Quelle (`kompendium-test`) | Ziel | Änderung |
|---|---|---|
| `zim_manager.py` (Katalog, Download, aktive Dateien) | `sources/zim/catalog.py`, `downloader.py`, `registry.py` | Manifest statt Kuratierungsliste im Code, Resume und Hash-Prüfung, `active.json` atomar, kein Singleton |
| `adapters/zim.py` (HTML-Parser, Linkranking) | `sources/zim/reader.py`, `knowledge/related.py` | Tabellen als Chunk-Typ, Boilerplate-Filter konfigurierbar, Volltextsuche ergänzt |
| `segmentation.py` | `knowledge/segmentation.py` | Optik-Keywords raus, Kategorie über Überschriften-Lexikon, Abkürzungsliste im Satzsplitter |
| `storage.py` | `knowledge/store.py` | unverändert im Kern, plus Metadaten-Spalten |
| `matching/{bm25,char_tfidf,model2vec}` | `matching/lexical.py`, `embeddings.py` | Guardrails entfernt, nur noch Scoring |
| `matching/hybrid_pipeline.py` | `matching/registry.py` + `policy.py` | RRF bleibt; Policy einmalig; Cross-Encoder und QA-Filter optional (Extra `ml`) |
| `matching/extractive_qa_matcher.py`, `cross_encoder_matcher.py`, `e5_onnx_matcher.py` | `matching/rerank.py` (optional) | nur wenn Evaluation Mehrwert zeigt |
| `matching/llm_matcher.py` | `synthesis/selection.py`, `synthesis/extraction.py` | über b-api-Client und Budget: das LLM wählt je Baustein Sätze unter den Kandidaten der Policy (`extraction=llm`, D33); der zuerst gebaute Router für Zweifelsfälle ist entfallen |
| `matching/comparator.py` | `matching/eval.py` | plus Goldstandard-Metriken |
| `template_manager.py` | `templates/` | JSON-Schema, Versionierung, Facetten, Budgets, Heading-Patterns |
| `synthesizer.py` | `synthesis/` | Facetten deklarativ, Akteure und Glossar neu |
| `verifier.py`, `formatter.py` | `synthesis/lint.py`, `compose/` | Lint-Regeln, Frontmatter, drei Teile |
| `llm_client.py` | `llm/client.py` | b-api-Eigenheiten (siehe Abschnitt 7) |
| `server.py` (Endpunkte ZIM, Templates, Matching) | `api/v2/*` | Admin-Token, Pydantic-Modelle |

### 3.4 Kern-Datenmodell

- **Source**: `source_id`, `project` (wikipedia, klexikon, wikibooks, wikiversity, wlo_material),
  `title`, `url` (Permalink-Rekonstruktion), `zim_file`, `zim_uuid`, `zim_date`, `entry_path`,
  `license`, `language`, `content`, `authority_score`, `role` (leitquelle, einfache_sprache,
  lehrbuch, hochschule, material).
- **Chunk**: `chunk_id`, `source_id`, `heading_path` (Liste), `heading_level`, `is_lead`,
  `is_section_lead`, `kind` (paragraph, table, list), `text`, `lexicon_slot` (aus Überschrift),
  `facets` (Dict).
- **Slot** (aus Template): `id`, `slot`, `title`, `description`, `inclusions`, `exclusions`,
  `sub_items`, `search_queries`, `heading_patterns`, `facets` {allowed, required, defaults},
  `budget` {min_chunks, max_chunks, target_chars, weight}, `generated`, `source_preference`.
- **Section**: `slot_id`, `chunks`, `text`, `citations`, `facets`, `governance` {status,
  generated_at, model, prompt_id, hash}.
- **Compendium**: `topic` (aufgelöst), `resolution` (Alternativen), `frontmatter`, `parts`
  (world, curricula, collection), `sources`, `audit` (matching, lint, timings, tokens).

### 3.5 Konfiguration

Die gültige Konfiguration mit Vorgaben und Bedeutung steht im README (Abschnitt „Konfiguration“) und in
`.env.example`; die Testsuite prüft, dass `.env.example` jede Einstellung aus `app/settings.py` nennt und das README
oder `docs/` jede erklärt (`tests/test_env_example.py`). Hier stand bis
2026-09-28 ein Auszug, der veraltet war: Er führte die mit D53 entfernten `MATCHER_DEFAULT` und `LLM_*_DEFAULT`,
andere Vorgaben für `B_API_BASE_URL` und `EDU_SHARING_BASE_URL` und weder `PRESET_DEFAULT` noch `API_KEYS`
(Audit 2026-09-28, DO-05).

---

## 4. Teil 1 — Weltwissen aus Kiwix-ZIM

### 4.1 ZIM-Verwaltung: Abonnieren, Laden, Aktualisieren

**Manifest** `config/zim_subscriptions.yaml`: je Eintrag `id` (= Katalogname plus Flavour, z. B.
`wikipedia_de_all_nopic`, identisch mit dem Dateinamen ohne Datum), `name`, `flavour`, `project`,
`required`, `profiles` (compact, standard, extended). Der Katalog wird nicht mehr im Code kuratiert
(`sources/zim/subscriptions.py`).

| Profil | Archive | Größe (Stand der geprüften Dumps) | Einsatz |
|---|---|---|---|
| `compact` | `wikipedia_de_top_nopic` (Top-Artikel, Volltext) + `klexikon_de_all_maxi` | ca. 1,1 GB + 0,13 GB | Entwicklung, CI, kleine Hosts |
| `standard` | `wikipedia_de_all_nopic` + `klexikon_de_all_maxi` | 14 GB + 0,13 GB ≈ 14,1 GB | **Produktion zum Start** (Entscheidung D9) |
| `extended` | `standard` + `wikibooks_de_all_nopic` + `wikiversity_de_all_nopic` + beliebige weitere Manifest-Einträge | + 2,7 GB + 1,2 GB ≈ 18,1 GB | optional, per Abo-Manifest zuschaltbar |

**Ablauf `zim sync`** (Updater-Sidecar mit demselben Image, `compendium zim sync --loop`, Intervall
**monatlich** (`ZIM_SYNC_INTERVAL=30d`, Entscheidung D16), Poll alle 60 s auf die Trigger-Datei
`sync.request`; umgesetzt in `jobs/zim_sync.py` und `jobs/runner.py`):

1. Lokale Dateien übernehmen (`adopt`): eine `*.zim`, deren Name ohne Datum einer Abo-ID entspricht
   und die nicht in `active.json` steht, wird registriert (neuester Dump gewinnt). Damit funktioniert
   auch der Weg „Dateien einmalig auf das Volume kopieren“.
2. Kiwix-OPDS-Katalog abfragen (`opds.library.kiwix.org/catalog/v2/entries?lang=deu&name=<name>`;
   `library.kiwix.org` leitet dorthin um). Der Filter `name` ist exakt (`klexikon_de_all`), der Filter
   `flavour` wird vom Server ignoriert und clientseitig angewendet; der Dump-Monat steht im Dateinamen
   (`_2026-08.zim`). Das Attribut `length` im Katalog ist nur gerundet.
3. Ist der Katalog-Dump neuer als der aktive (Vergleich `YYYY-MM` aus dem Dateinamen) oder fehlt ein
   Pflichtarchiv bei `ZIM_BOOTSTRAP_DOWNLOAD=true`: Metalink (`.meta4`) lesen, dort stehen exakte
   Größe, SHA-256 und Spiegel. Download von `lb.download.kiwix.org` (301/302 auf einen Spiegel, HTTP
   206 für Range) in eine `.part`-Datei mit Range-Resume; die SHA-256 wird beim Streamen gebildet,
   bei Abweichung wird die Datei verworfen. Geprüft am 2026-09-17 mit Abbruch bei 25 MB und
   Fortsetzung („resuming at 25165824 of 135008418 bytes“).
4. Archiv mit libzim öffnen und Metadaten lesen (UUID, Datum, Projekt, Größe).
5. `active.json` atomar per `rename` ersetzen; die abgelöste Datei wandert nach `retired` und wird
   nach `ZIM_RETENTION_HOURS` (24 h) gelöscht. Jede erfolgreiche Aktivierung wird sofort geschrieben,
   ein Abbruch hinterlässt einen gültigen Stand.
6. API-Prozesse prüfen `active.json` bei jeder Anfrage per `stat` (mtime, Größe) und öffnen neue
   Archive lazy (`sources/zim/refresh.py`, Middleware in `main.py`). Kein Download zur Inferenzzeit.
   `GET /ready` ist erst grün, wenn alle Pflichtarchive vorhanden sind; sie ergeben sich aus dem
   Manifest für `ZIM_PROFILE` (`ZIM_REQUIRED` übersteuert). Der Stand des Jobs steht in
   `sync_status.json` (`GET /api/v2/zim/status`, `GET /api/v2/zim/progress`).

**Plattenbedarf** = Summe der Archive + größtes Archiv als Update-Puffer: Profil `standard`
≈ 14,1 GB + 14 GB Puffer ≈ 28 GB; geplant wird mit **40 GB Volume** (Entscheidung D18), damit
Wachstum der Dumps und ein bis zwei zusätzliche Abo-Archive ohne Umzug Platz haben; `compact`
≈ 3 GB.

**Leseschicht** `ZimRegistry`: hält je aktivem Archiv ein `libzim.Archive` (lesend thread-safe
laut libzim; im Spike bestätigen), erzeugt `Searcher`/`SuggestionSearcher` je Anfrage, liefert
Metadaten für Frontmatter und Quellenangabe. Revisionsstand einer Quelle = ZIM-Datum + UUID +
Eintragspfad; Permalink rekonstruiert (`https://de.wikipedia.org/wiki/<Pfad>`) mit Hinweis
„Stand des Dumps".

Admin-Endpunkte (`X-Admin-Token` = `ADMIN_TOKEN`, ohne Token deaktiviert): `GET /api/v2/zim/catalog`,
`GET /api/v2/zim/progress`, `POST /api/v2/zim/sync` (legt die Trigger-Datei für den Updater ab, die
API lädt nie selbst, damit es nur einen Schreiber für das Archivverzeichnis gibt),
`DELETE /api/v2/zim/{datei}` (nur nicht aktive Dateien samt `.part`). Downloads starten nur von
Kiwix-Hosts (Allowlist `ZIM_DOWNLOAD_HOSTS`; die Weiterleitung auf Spiegel ist durch die Prüfsumme
abgesichert), Dateinamen ohne Pfadanteile (`validate_file_name`).

### 4.2 Themenauflösung und Korpusaufbau

Eingabe ist ein Thema (`topic` bzw. `text`) oder eine Sammlung (`collection_id`), auch beides
(Entscheidung D12).

0. **Normalisierung.** Kompendien sind bildungsbereichsübergreifend und bilden Weltwissen ab.
   Stufen-, Klassen- und Fachzusätze werden deshalb vor der Auflösung abgetrennt und nur als
   Kontext behalten: „Optik in Klasse 7" → Thema „Optik", Kontext `Klassenstufe 7`; „Physik:
   Optik (Sek I)" → „Optik", Kontext `Fach Physik`, `Sek I`. Muster: „in Klasse n", „Klasse n",
   „Jahrgang n", „Sek I/II", „Grundschule", „Primarstufe", „für die …", vorangestelltes Fach mit
   Doppelpunkt. Bei einer Sammlung liefert `cclom:title` das Thema (gleiche Normalisierung),
   `ccm:taxonid` das Fach (Auflösung über `config/subjects.yaml`, z. B. `discipline/460` → Physik),
   `ccm:educationalcontext`, Beschreibung und Schlagwörter den Kontext für die Disambiguierung.
   Kontext ist nie ein Filter auf den Inhalt.
1. Exakter Titel (`get_entry_by_title`), Redirect folgen.
2. Sonst Titel-Suggestion (Titelindex). Begriffsklärungsseiten erkennen (Titel „(Begriffsklärung)"
   oder BKL-Hinweis im Lead). Bei Mehrdeutigkeit mit `subject` (Fach aus Anfrage oder Sammlung)
   disambiguieren, sonst erster Nicht-BKL-Treffer. Alternativen werden im Ergebnis gemeldet
   (`resolution.alternatives`), damit die Redaktion korrigieren kann.
3. Aliase offline aus dem Lead-Absatz („auch Lehre vom Licht genannt", Klammerzusätze,
   Fettdruck-Synonyme) plus Suggestion-Treffer mit gleichem Ziel. Aliase fließen in Teil 2
   (Lehrplan-Stichwörter) und ins Glossar.
4. Korpus, budgetiert (max. 12 Artikel, max. 400 Chunks):
   - Hauptartikel aus jedem aktiven Archiv (Wikipedia, Klexikon, Wikibooks, Wikiversity).
   - Verlinkte Unterartikel per Linkranking (bestehende Blacklist für Sprachen, Jahre, Metaseiten).
   - **Neu:** Volltextsuche je Baustein: `<Thema> <search_queries des Slots>` → Top-Artikel; daraus
     nur Abschnitte, die das Thema oder einen Alias enthalten. Damit werden Bausteine gefüllt, die
     im Hauptartikel selten vorkommen (Beruf, Regularien, Bildung: „Augenoptiker", „Laserklasse",
     „Physikunterricht").
5. Quellenrollen nach Projekt: Wikipedia = Leitquelle; Klexikon = einfache Sprache (Facette
   `Bildungsstufe: Primarstufe/Sek I`, bevorzugt für Baustein 1 und 4); Wikibooks/Wikiversity =
   Lehrbuch/Hochschule (bevorzugt für 3, 8, 10).

**Nachtrag 2026-09-23 (Stand des Codes: `sources/zim/registry.py`, `service.py`):** Die Schritte 2 und 4 laufen
anders als oben beschrieben. Ist schon der exakte Titel eine Begriffsklärungsseite, wählt `resolve_topic` unter den
ersten zwölf Bedeutungen ihrer Liste (Links im Einleitungssatz zählen nicht) die mit den meisten Kontextwörtern in
Titel und Textanfang, bei Gleichstand die zuerst gelistete. Kontextwörter sind die Wörter ab vier Buchstaben aus den
Zusätzen, die Schritt 0 abtrennt („Klasse 7“, „Fach Physik“), und aus den Bildungsstufen der Sammlung
(`ccm:educationalcontext`); `subject` (aus Anfrage oder Sammlung), Beschreibung und Schlagwörter fließen nicht ein.
Eine Begriffsklärungsseite erkennt der Parser am Titel oder am Wort „Begriffsklärungsseite“ irgendwo im Text, nicht
nur im Lead. Die Volltextsuche je Baustein nimmt einen Treffer nur auf, wenn Titel oder Lead den Themenstamm
enthalten (`topic_stem`: erstes Titelwort, ab fünf Buchstaben ohne den letzten, „Optik“ → „opti“). Such- und
Link-Artikel ohne diesen Stamm im Titel liefern nur Absätze, deren Überschriftenpfad oder Text ihn enthält
(`_segment_corpus`); Aliase spielen dabei keine Rolle. Sie suchen den Zwilling in den anderen Archiven und fließen
in Teil 2 und ins Glossar.

**Nachtrag 2026-09-24 (D35, `sources/zim/topic_rules.py`, `registry.py`):** Die Bedeutung einer Begriffsklärung
entscheiden jetzt die Kontextwörter des Fachs aus `config/subjects.yaml` (`kontext`; das Fach kommt aus Anfrage,
Thema oder Sammlung), unter bis zu 40 gelisteten Bedeutungen, als Wortanfang verglichen, im Titel dreifach gewertet;
Wortformen eines Fachworts zählen einmal, Personen und Werke nach einer gewöhnlichen Bedeutung kommen zuletzt. Ein
exakter Titel ohne Fachbezug schickt zur Seite „Titel (Begriffsklärung)“. Vor Titelvorschlägen und Volltextsuche
kommen gebeugte Formen und Genitivwendungen. Jede Auflösung trägt `method` und `confident`; mit `article_choice=llm`
entscheidet das LLM die unsicheren und verwirft unpassende Volltexttreffer je Baustein. Die Sperrliste für Links setzt
nur das Muster aus, auf das der Titel des Hauptartikels selbst passt.

### 4.3 Segmentierung

- HTML → Abschnittsbaum (h2/h3/h4) mit vollständigem Überschriftenpfad; Boilerplate-Filter
  (Klexikon-Spendenhinweise, Wikibooks-Regalstatus) aus Konfiguration; ausgeschlossene
  Überschriften (Einzelnachweise, Weblinks, Literatur) wandern in Baustein 12 als Quellenhinweise
  statt verworfen zu werden.
- Tabellen werden eigene Chunks (`kind=table`) für Fachinhalte, Formeln, Klassifikationen.
- Satzsplitter mit Abkürzungs- und Ordnungszahl-Regel (behebt „aus dem 11. Einige …").
- Grobe Kategorie je Chunk über das Überschriften-Lexikon (4.4), nicht über Themen-Keywords.

### 4.4 Slot-Matching v2

Dreistufig und vollständig template-gesteuert. Kein themenspezifisches Vokabular im Code.

**Stufe 1 — Überschriften-Lexikon (deterministisch, hohe Präzision).** Wikipedia-Überschriften
bilden ein kleines Vokabular. Einmalig per Skript aus dem ZIM erhoben (Stichprobe 20.000 Artikel,
Top-1.000 H2/H3-Überschriften), die häufigsten ~300 werden manuell Bausteinen zugeordnet und in
`config/heading_lexicon.yaml` versioniert. Beispiele: Geschichte/Entwicklung → 5;
Anwendungen/Verwendung/Technik → 10; Einteilung/Teilgebiete/Klassifikation → 2;
Etymologie/Begriff/Definition → 3 (Aussagen über das Begriffssystem) bzw. Glossar-Kandidat;
Kritik/Kontroversen/Gesellschaft/Rezeption → 4; Berufe/Ausbildung/Studium → 7/8;
Rechtliches/Normen/Sicherheit/Vorschriften → 9; Siehe auch → 11 (Relationen); Literatur/Weblinks
→ 12. Templates ergänzen eigene `heading_patterns` (Regex) je Slot. Trifft der Überschriftenpfad
eines Chunks ein Muster, erhält er den Slot mit Score 0,9 ohne ML.

**Stufe 2 — Ranking für den Rest.** BM25 + Char-TF-IDF + Model2Vec gegen die
Slot-Repräsentation (Titel, Kurztext, Inklusionen, Unterpunkte, Suchbegriffe). Fusion über global
normierte Scores (Mittelwert plus kleiner Konsensbonus), nicht über Ränge: reine Rangfusion (RRF)
ließ in Phase 0 einen Absatz mit einem schwachen Treffer auf „Thema" mit einem Absatz mit vier
Treffern auf „Unterricht, Schule, Didaktik, Bildung" gleichziehen. Optionaler Cross-Encoder-Rerank,
wenn das Extra `ml` installiert ist.

**Stufe 3 — Policy-Layer (ein Modul, `matching/policy.py`).** Lead-Absatz → Baustein 1 (nur
Hauptartikel, Klexikon-Lead fester Rang 2); Einleitung eines Teilgebiets-Artikels (Titel trägt den
Themenstamm) → Baustein 2; Exklusions-Strafe aus `exclusions`; H2-Abschnittsleads → Boost für
Baustein 2; Quellenrollen-Boosts; Global-Best-Fit (jeder Chunk genau einem Slot). **Vertrauens-
schwelle** `POLICY_CONFIDENT_SCORE` (0,65, bis 2026-09-18 0,45; vorher glättet `POLICY_SECTION_SMOOTHING` jeden
Score mit dem Mittel seines Abschnitts, D28): erst ab dieser fusionierten Trefferstärke zählt ein
Ranker-Treffer als Beleg. Darunter erhalten themennahe Chunks (Hauptartikel, Zwilling, Teilgebiets-
Artikel, die weder Person noch Organisation noch Einzelwerk sind, `knowledge/entities.py`) den
**Standardbaustein** des Templates (`default_slot`, in sc26 Fachinhalte), alle anderen bleiben
unzugeordnet statt zu raten. Chunks unter Überschriften generierter Bausteine („Bekannte
Vertreter“) speisen die Generatoren und werden nicht klassifiziert. Slot-Budget (`min_chunks`,
`max_chunks`, `target_chars`, Gesamtlänge über `target_length` verteilt); `empty_slot_policy`.
Die Klassifikation vor dem Budget steht als `AssignmentResult.classified` für die Evaluation
bereit. Zweifelsfälle (kleiner Abstand zwischen den zwei besten Slots) gehen in Phase 5 optional an
den LLM-Router, budgetiert. **Umsetzung (2026-09-18):** Zweifelsfall ist ein Chunk, dessen bester Slot die
Vertrauensschwelle erreicht, unter einem Lexikontreffer liegt und weniger als 0,1 (`DOUBT_MARGIN`) vor dem
zweiten liegt; Leads nie. `AssignmentResult.doubtful` nennt je Chunk bis zu drei Kandidaten. Der Router
(`matching/router.py`) fragt in den Hybridmodi einmal je Kompendium für die knappsten Fälle (höchstens
`LLM_ROUTER_MAX_CHUNKS`) und erwartet ein JSON-Objekt; Antworten außerhalb der angebotenen Kandidaten werden
verworfen. `assign(..., overrides=…)` übernimmt die Entscheidungen als sichere Treffer in einem zweiten Lauf.
Gemessen (Optik): 3 Zweifelsfälle, 3 Entscheidungen, davon 2 abweichend von der Policy (`moved`), ein Aufruf mit
rund 1.200 Tokens in 3 s. Nur verschobene Chunks zählen als LLM-Beitrag zum Modus. **Abgelöst (D33,
2026-09-19):** Der Router ist entfernt; mit `extraction=llm` wählt das LLM die Sätze jedes Bausteins unter den
Kandidaten der Policy (4.7), die dafür je Baustein ihren Score jedes Absatzes meldet (`AssignmentResult.slot_scores`).

**Explizit entfernt:** alle Optik-Signalwörter, Slot-Guardrails in den Matchern,
`SLOT_ENHANCED_QUERIES` im Planner.

### 4.5 Evaluation als Gate vor der Matcher-Entscheidung

- **Was der Goldstandard ist:** eine kleine, von Hand geprüfte Referenz, in der für einige Themen
  jeder Textabschnitt (Chunk) dem Baustein zugeordnet ist, in den er gehört, oder „keinem". Erst
  damit lässt sich messen, wie oft ein Matcher richtig liegt, statt nur zu zählen, ob Slots
  gefüllt sind.
- **Umfang (Entscheidung D17):** zehn Themen, gestreut über Schulfächer: Physik (Optik), Biologie
  (Photosynthese), Chemie (Säuren und Basen), Mathematik (Bruchrechnung), Deutsch (Barock als
  Literaturepoche), Geschichte (Französische Revolution), Geographie (Klimawandel), Politik
  (Demokratie), Informatik (Programmiersprache), Musik (Sinfonie). Je Thema ~40 Chunks. Die
  Erstzuordnung erstellt das Entwicklungsteam (LLM-Vorschlag erlaubt, jede Zeile manuell
  geprüft); die Redaktion kann später korrigieren. Werkzeug: `compendium eval export` schreibt die
  Chunks als CSV, die geprüfte Spalte wird als `eval/gold/<thema>.jsonl` eingecheckt.
- **Metriken:** Precision/Recall/F1 je Baustein (macro), Anteil fehlbelegter Slots, Anteil ehrlich
  leerer Slots, Laufzeit, Speicher. Zielwert für die Freigabe: macro-F1 ≥ 0,70 und keine
  „Halluzinations-Slots" (ein Slot ohne passende Evidenz bleibt leer).
- **Umsetzung (2026-09-17):** Goldstandard in `eval/gold/*.jsonl` (10 Themen, 603 bewertete
  Chunks; Labels per Texthash an die Chunks gebunden, Erstzuordnung durch das Entwicklungsteam mit
  gelesener Zeile, Regeln in `eval/README.md`); Werkzeuge `compendium eval export|import|run`,
  Endpunkt `POST /api/v2/matching/compare`; Metriken je Baustein, macro- und micro-F1,
  Fehlbelegungen, Halluzinations-Slots, Verwechslungsmatrix; gemessen wird die **Klassifikation
  vor dem Budget**, die Auswahl nach Budget wird getrennt ausgewiesen.
- **Ergebnis:** Baseline (Phase 0/1) macro-F1 0,27 / micro-F1 0,32. Mit Standardbaustein,
  Teilgebiets-Regel, Fragmentfilter und Lexikon v3: 0,39 / 0,63. Mit Model2Vec
  (`JanSchachtschabel/m2v-gte-256-edu`, lokal, 256-dim statisch): **0,43 / 0,63**. Große
  Bausteine: Themendefinition 0,67, Systematik 0,60, Fachinhalte 0,69, Entwicklung 0,71,
  Gesellschaft 0,41; kleine Bausteine mit 2–18 Gold-Chunks (Beruf 0,22, Bildung 0,59, Regularien
  0,18, Praxis 0,22, Querschnitt 0,00) drücken den Mittelwert. Schwellenraster 0,35/0,45/0,55 →
  0,41/0,43/0,43 (auf demselben Gold gemessen, keine Hold-out-Menge).
- **Entscheidung (D20, D21):** `MATCHER_DEFAULT=hybrid_light` mit Model2Vec; das Modell wird zur
  Bauzeit ins `base`-Image gelegt (`/models/m2v`, `HF_HUB_OFFLINE=1`), das Extra `ml` (torch,
  Cross-Encoder, Electra-QA) kommt nicht ins Produktionsimage. Der Zielwert 0,70 ist **nicht
  erreicht**; die Freigabe des Regelmodus erfolgt trotzdem, weil micro-F1 0,63 (nach D28: 0,66) und die großen
  Bausteine tragen, kleine Bausteine ehrlich leer bleiben dürfen (`empty_slot_policy`) und der
  LLM-Router in Phase 5 genau die Zweifelsfälle adressiert (seit D33 die optionale LLM-Extraktion). Offen: Redaktionsprüfung der Labels,
  mehr Gold für die kleinen Bausteine, Hold-out-Themen für die Schwellen.
- Der Comparator-Endpunkt bleibt (`POST /api/v2/matching/compare`) und liefert die Metriken.

### 4.6 Facetten, Einmaligkeitsregeln, Governance

**Deklaration** `config/facets.yaml` — elf Facetten, je Facette Werteliste (Vorschlag, änderbar),
zulässige Bausteine, Kardinalität, Standardwert. Zulässigkeit folgt der Spezifikation
(⁺ = Pflicht):

| Baustein | Facetten |
|---|---|
| 1 Themendefinition | Bildungsstufe, Querschnittsthema |
| 2 Gliederung & Systematik | Bildungsstufe |
| 3 Fachinhalte | Bildungsstufe |
| 4 Gesellschaftlicher Kontext | Querschnittsthema, Evidenzgrad, Bildungsstufe |
| 5 Entwicklung & Ausblick | Zeitbezug⁺, Evidenzgrad, Haltbarkeit, Querschnittsthema |
| 6 Akteure | Akteursfunktion⁺ (1..n), Haltbarkeit |
| 7 Beruf & Wirtschaft | Haltbarkeit, Evidenzgrad, Bildungsstufe |
| 8 Bildung | Bildungsstufe⁺ (1..n), Haltbarkeit, Querschnittsthema |
| 9 Regularien & Rahmensetzung | Geltungsebene⁺ (1..n), Regelungsgegenstand, Haltbarkeit |
| 10 Praxis | Domäne, Evidenzgrad, Haltbarkeit, Bildungsstufe |
| 11 Querschnitt & Bezüge | Querschnittsthema |
| 12 Quellen | Zugang⁺, Vertrauensgrad⁺, Domäne |
| 13 Glossar | keine (generiert) |

Wertelisten (Vorschlag): Zeitbezug `historisch | gegenwärtig | prospektiv`; Evidenzgrad
`belegt | Schlussfolgerung | Annahme | Prognose`; Haltbarkeit `stabil | volatil`; Bildungsstufe
`Elementar | Primar | Sek I | Sek II | Hochschule | Berufliche Bildung | Erwachsenenbildung`;
Akteursfunktion `Rahmensetzung | Wissenschaft & Entwicklung | Bildung | Vernetzung &
Fachgebietsentwicklung`; Geltungsebene `EU | Bund | Land | Organisation | international`; Zugang
`frei | registrierungspflichtig | kostenpflichtig`; Vertrauensgrad `hoch | mittel | gering`;
Querschnittsthema, Domäne, Regelungsgegenstand als offene, gepflegte Listen.

**Annotatoren** (regelbasiert, je Facette ein kleines Modul mit Tests): Zeitbezug aus
Jahreszahlen, Epochenwörtern, Tempus- und Prognosemarkern; Evidenzgrad `belegt` für extraktive
Sätze, `Schlussfolgerung` für LLM-Synthese ohne direkte Belegstelle; Haltbarkeit `volatil` bei
Marktzahlen, Fristen, Stellenangeboten; Bildungsstufe aus Quellenrolle (Klexikon → Primar/Sek I)
oder Wikiversity (Hochschule); Vertrauensgrad und Zugang aus der Quelle; Akteursfunktion,
Geltungsebene, Regelungsgegenstand aus Lexika (EU/Bund/Land-Muster, DIN/ISO/Gesetz).

**Zweck und Umfang (Entscheidung D13).** Facetten dienen dazu, später gezielt Absätze aus dem
Text herauszuparsen, etwa alle Lehrplanbezüge eines Bundeslandes. Dieser Zweck wird in **Teil 2
verbindlich** erfüllt: jeder Absatz trägt maschinenlesbare Marker mit Bundesland, Bildungsstufe,
Klassenstufe, Schulart und Lehrplan-URI (siehe 5.4). In **Teil 1 sind Facetten Best Effort**:
`FACETS_LEVEL=minimal` (Standard) annotiert nur die zuverlässig ableitbaren Facetten Zeitbezug,
Bildungsstufe (aus der Quellenrolle) und Evidenzgrad; `full` schaltet alle elf zu. Unsichere
Annotationen in Teil 1 sind nicht kritisch und werden im Lint nur gemeldet.

**Notation.** Maschinenlesbar immer als HTML-Kommentar, unabhängig von der Anzeige:
`<!-- kompendium:section id=sc26_5 status=maschinell-extraktiv facets="Zeitbezug=historisch" hash=… -->`
je Abschnitt und `<!-- f: Bundesland=Sachsen; Bildungsstufe=Sek I -->` je Absatz. So hängen
Filterung, Parsing und Teil-Regeneration nicht am Fließtext. Die sichtbare Kurzform
`[Facette: Wert]` aus der Spezifikation (hinter der Überschrift für den Abschnitt, am Satzende für
den Satz) ist per `FACETS_VISIBLE` zuschaltbar, Standard aus, damit die Themenseite sauber rendert.

**Einmaligkeitsregeln als Lint** (Warnungen im `audit.lint`, keine harten Fehler): Definitionen
nur in 13, Aussagen über das Begriffssystem in 3; Personenname als Überschrift nur in 6, sonst
Anker-Link; Relevanzaussagen nur in 4; Facette nur in zulässigem Baustein; Pflichtfacette fehlt;
Teilgebiete werden nur in 2 aufgezählt; „Sonstiges" existiert nicht mehr.

**Governance je Abschnitt und im Frontmatter:** Quellenbeleg-IDs; Prüfstatus
`maschinell-extraktiv | ki-generiert | redaktionell-geprüft` (steuert den Standardfilter der
Themenseite); Aktualitätsdatum und Review-Intervall (Standard 12 Monate, 3 Monate bei
`volatil`); KI-Kennzeichnung nach Art. 50 EU AI Act (seit 08/2026 anzuwenden); Prompt-ID,
Modellversion, Parameter bei LLM-Beteiligung; Lizenz und TULLU je Quelle (Titel, Urheber, Lizenz,
Link, Ursprungsort). Die Quellenlizenz CC BY-SA 4.0 (Wikipedia, Klexikon) macht den Teil 1 zu
einem BY-SA-Werk — der Hinweis steht im Frontmatter und in Baustein 12.

**Teil-Regeneration:** `POST /api/v2/compendium` akzeptiert `existing_markdown` und
`regenerate_sections=[…]`. Abschnitte mit Marker `status=redaktionell-geprüft` bleiben wortgleich
erhalten, alle anderen werden neu erzeugt; was das Netz aller Schreiber entschärft (Tags, Bilder, Links außer
http(s), Referenzdefinitionen), wird auch in ihnen maskiert (Audit 2026-09-29, T6). Das ist der Mechanismus für „Kategorien später
nachbearbeiten".

### 4.7 Synthese

**Regelmodus (Standard).** Extraktiv: zwei bis vier Sätze je Chunk, Dedup über
Satz-Fingerabdruck, Zitationsmarker `[n]`, Absatz-Facetten. Quellenüberschriften erscheinen nie
als Fettdruck im Fließtext (Befund aus `user_msg_optik.txt`), sondern nur in der Belegtabelle.

Generierte Bausteine:

- **6 Akteure:** Akteursverzeichnis aus den verlinkten Artikeln des Korpus. Typ per Kaskade und
  Heuristik: Person (Lebensdaten-Muster „(* 1571", Überschrift „Leben"), Organisation
  (Rechtsform, „gegründet", „Sitz"), Vorhaben (Laufzeit, „Projekt", „Programm"), Netzwerk
  („Verbund", „Community"). Nur Name, Kurzbeschreibung aus dem Lead, Anker-Link, Facette
  Akteursfunktion aus Lexikon. Optional LLM-Klassifikation (geplant, nicht umgesetzt).
- **12 Quellen:** alle Quellen mit Publikationsform (Nachschlagewerk, Grundlagenwerk,
  Primärquelle …), TULLU, Zugang, Vertrauensgrad, Revisionsstand; dazu die aus den Artikeln
  extrahierten Literatur- und Weblink-Abschnitte als „weiterführende Quellen".
- **13 Glossar:** Begriffe = Thema, Aliase, Teilgebiete aus Baustein 2 und häufig verlinkte
  Fachbegriffe; Definition = erster Satz des Lead-Absatzes des verlinkten Artikels (Belegstelle);
  SKOS-Relationen `broader`/`narrower` aus der Gliederung in 2, `altLabel` aus Aliasen.

**Zwei LLM-Schalter (Entscheidung D33, löst die drei Modi aus D10 ab).**

| Schalter | Wert | Was das LLM tut | Aufrufe je Kompendium |
|---|---|---|---|
| `extraction` | `rule-based` (Standard) | nichts: die Policy ordnet ganze Absätze zu, der Baustein nimmt ihre ersten Sätze | 0 |
| | `llm` | wählt je Inhaltsbaustein die passenden Sätze unter den Kandidaten; antwortet nur mit Satznummern, der Wortlaut bleibt der der Quelle | einer je Baustein mit Kandidaten (Optik: 10) |
| `generation` | `rule-based` (Standard) | nichts: der Baustein besteht aus den gewählten Sätzen mit Belegnummer je Absatz | 0 |
| | `llm-fast` | formuliert die Bausteine aus `LLM_FAST_SECTIONS` (Vorschlag 1 Themendefinition und 11 Querschnitt) aus ihrem Evidenzblock | 2–3 |
| | `llm` | formuliert alle Inhaltsbausteine aus ihren Evidenzblöcken | 8–10 |

Die Schalter sind frei kombinierbar; beide auf `llm` heißt: das LLM wählt die Sätze, und dieselben Sätze sind der
Evidenzblock, aus dem es schreibt. Quellen, Belegtabelle, Glossar, Akteure und Marker bleiben deterministisch.
Für `generation` gilt: Prompt mit Evidenzblock, strikte Zitationspflicht, Nachprüfung, dass jede Zitationsnummer
existiert; Sätze ohne Beleg werden verworfen oder als `Evidenzgrad: Schlussfolgerung` markiert (konfigurierbar).
Fällt die b-api aus oder ist das Budget erschöpft, bleibt der Baustein regelbasiert, und der tatsächlich
verwendete Schalter steht im Frontmatter.

**Umsetzung (2026-09-18, `synthesis/llm.py`, `synthesis/citations.py`, `synthesis/writer.py`).** Evidenzblock je Baustein mit lokalen
Nummern `[1] (Quelle › Überschrift) Text`, höchstens 1.500 Zeichen je Absatz; Ausgabegrenze aus dem Bausteinbudget
(200 bis 1.500 Tokens). Nachprüfung in zwei Stufen: (1) ein Satz braucht mindestens eine gültige Belegnummer; eine
Nummerngruppe hinter dem Satzpunkt („Satz. Satz. [2]“) gilt als Absatzbeleg für die unmarkierten Sätze davor, weil
das Modell so zitiert (gemessen: ohne diese Regel gingen in einem Baustein 8 von 11 Sätzen verloren); (2)
Deckungsprüfung: mindestens 20 % der Inhaltswort-Stämme des Satzes müssen in den zitierten Absätzen vorkommen
(`MIN_SUPPORT`, Sätze mit weniger als drei Inhaltswörtern ausgenommen). Vor der Prüfung werden Mehrfachmarker
(`[1, 2]`, `[1; 2]`, `[1-3]`) in Einzelmarker zerlegt, weil sie sonst die Umnummerierung überleben und auf fremde
Quellen zeigen; Listenzeilen und Sätze nach einem schließenden Anführungszeichen zählen einzeln, ein Marker
hinter einer Abkürzung mitten im Satz („usw. [1] und …“) bleibt, wo er steht. Ein klein geschrieben
beginnender Satz wird als eigener Satz erkannt, wenn davor eine Belegnummer oder ein echtes Wort (keine Abkürzung,
mindestens fünf Buchstaben) steht, damit ein unbelegter Nachbar nicht mitläuft; die Abkürzungsliste des
Satztrenners kennt dafür jetzt auch „bspw.“, „einschl.“, „insbes.“ und weitere. HTML-Kommentare in der Antwort
werden entfernt, weil das Dokument über Kommentar-Marker geparst wird, und zwar auch nach dem Entfernen
ungültiger Nummern, weil aus `-[9]->` sonst `-->` würde. Der Satztrenner schützt Initialen in Namen („Max M.
Mustermann“); vorher wurde der Satzanfang als unbelegt verworfen und der Rest verstümmelt (live gemessen). Gemessen an 175 Sätzen mit Prompt v1:
Median 0,73, Schlussfolgerungen mit bloßer Nummer 0,00 bis 0,17, schwächste treue Paraphrasen ab 0,20. Verworfene
Sätze stehen als `dropped_sentences` und `unsupported_sentences` im Audit; mit `LLM_UNSUPPORTED_SENTENCES=mark`
bleiben sie ohne Nummer stehen, eingefasst in `<!-- f: Evidenzgrad=Schlussfolgerung -->` und `<!-- /f -->`
(`marked_sentences`, Facette Evidenzgrad ergänzt); ein Baustein ganz ohne belegten Satz entsteht trotzdem
extraktiv. **Nachtrag 2026-09-20 (U4):** `enrichment: model-knowledge` macht aus dem Ja/Nein der Markierung
einen Grad — `Schlussfolgerung` wie bisher, `Modellwissen` unter Veredlung — und schreibt mit einem eigenen
Prompt (`section_enrichment@v1`), der eigenes Fachwissen erlaubt, aber ohne Belegnummer verlangt. Die
Deckungsprüfung bleibt unverändert; nur ihre Folge ändert sich vom Verwerfen zum Kennzeichnen. Entwürfe entstehen parallel (`LLM_MAX_CONCURRENCY`) mit lokalen Nummern und werden beim
Zusammenbau in die eine globale Belegfolge verschoben. Jeder Baustein, den das LLM nicht liefert (Fehler, Budget,
leere Antwort, nichts Belegtes), entsteht extraktiv; der Grund steht in `audit.llm.fallbacks`. Eine leere Antwort
mit `finish_reason=stop` heißt: die Belege passen nach Urteil des Modells nicht zum Baustein. Frontmatter `generation`
nennt den tatsächlich verwendeten Schalter: ohne LLM-Baustein ist das `rule-based`, der Wunsch steht dann in
`generation_requested`. `target_length` wirkt über die skalierten Bausteinbudgets
auch auf Ziellänge und Ausgabegrenze der LLM-Bausteine. Unerwartete Fehler in der LLM-Schicht (nicht nur
b-api-Fehler) führen ebenfalls zum extraktiven Baustein und stehen mit Fehlertyp im Audit.

**LLM-Extraktion (D33, 2026-09-19, `synthesis/selection.py`, `synthesis/extraction.py`).** Kandidaten eines
Bausteins sind die Absätze, die ihm die Policy gibt (alle), danach die nächstbesten nach dem Score der Policy für
diesen Baustein (`AssignmentResult.slot_scores`), zusammen `LLM_EXTRACTION_CANDIDATES` (Standard 8). Jeder
Kandidat erscheint mit nummerierten Sätzen („2.3“ ist der dritte Satz des zweiten Absatzes): nur die brauchbaren
Sätze der Regeln (Mindestlänge, keine durch eine entfernte Formel abgeschnittenen Sätze), höchstens 1.000
Zeichen je Absatz; Listen und Tabellen sind eine Einheit. Das Modell antwortet mit `{"saetze": [...]}` (Prompt
`passage_selection` v1). Nicht angebotene Nummern werden verworfen und gezählt (`invalid_numbers`); Zahlen liest der Parser als Text, damit
`2.10` nicht zu `2.1` wird, und eine Antwort, in der keine einzige Nummer angeboten war, gilt als unlesbar (die
Absätze der Policy bleiben). Die gewählten
Sätze eines Absatzes stehen in Quellreihenfolge, die Absätze in der Reihenfolge, in der das Modell sie nennt;
über das 1,5-Fache der Ziellänge hinaus endet die Auswahl an einer Absatzgrenze (`cut_sentences`). Ein Absatz kann Kandidat mehrerer Bausteine sein; die Auswahlen werden daher in
Template-Reihenfolge entdoppelt (der frühere Baustein behält den Satz, `deduped_sentences`), bei Optik 20 Sätze.
Der Schreiber übernimmt alle gewählten Sätze (Regelmodus: die ersten drei, im Lead fünf); seine Dublettenprüfung
über Satzanfänge gilt weiter und fasst seit D33 auch Listen und Tabellen als eine Einheit. Eine leere Auswahl heißt: kein angebotener Absatz passt, der Baustein bleibt leer
(`emptied`, Status `leer`). Scheitert die Auswahl (b-api, Budget, Frist, unlesbare Antwort, unerwarteter Fehler),
behält der Baustein die Absätze der Policy (`fallbacks`). Die Aufrufe laufen parallel (`LLM_MAX_CONCURRENCY`) aus
demselben Anfragebudget wie das Schreiben. Status `ki-ausgewählt`; die KI-Kennzeichnung im Frontmatter nennt
wörtliche Quellenauszüge mit KI-gestützter Auswahl, `review.status` ist `ki-ausgewählt`. Der Router für
Zweifelsfälle (4.4) ist entfallen, weil die Extraktion alle Absätze eines Bausteins entscheidet, nicht nur die
knappen. Gemessen mit `gpt-5.6-luna` (Optik, 2026-09-19): `extraction=llm` 10 Aufrufe, 16.467 Tokens (12.760
Eingabe, 3.707 Ausgabe mit Denken), 10,9 s, 81 Sätze in 10 Bausteinen, keine ungültige Nummer; beide Schalter auf
`llm` 20 Aufrufe, 27.205 Tokens, 18 s, alle 10 Bausteine geschrieben, kein Satz verworfen. Dabei fiel auf:
Reasoning-Modelle zählen ihr Denken in `max_completion_tokens`; die Synthese hatte die Grenze nur nach der
Textlänge bemessen (Baustein 2: 555 Tokens) und bekam reproduzierbar eine leere Antwort mit
`finish_reason=length`. Seither kommen für Reasoning-Modelle 1.000 Tokens hinzu (`REASONING_ALLOWANCE`, auch in
der Reservierung), und `LLM_MAX_TOKENS_PER_REQUEST` steht auf 60.000: 20.000 wiesen bei beiden Schaltern sieben von zehn Bausteinen
ab, und über die zehn Gold-Themen kostet allein die Auswahl 14.056 bis 22.435 Tokens (Optik mit 16.216 im unteren
Drittel), das Schreiben 10.500 bis 14.500. Beobachtet: das Modell wählte in „Fachinhalte“ einen Satz, der auf eine entfernte Formel
verweist („Dabei ist der Laplace-Operator …“); der Prompt schließt solche Sätze nur allgemein aus. Gegen den
Goldstandard (10 Themen, `compendium eval run --llm-extraction`, Einzelheiten in `eval/README.md`): das LLM druckt
131 Absätze, 77 richtig und 54 falsch, die Regeln in derselben Konfiguration (ohne Model2Vec) 107, 63 und 44;
macro-F1 der gedruckten Absätze 0,273 zu 0,214, die Regeln mit Model2Vec (Produktion) 0,277. Gewinn in den großen
Bausteinen, Verlust in den kleinen (Querschnitt, Bildung, Beruf), halb so viele Absätze ohne Baustein; 189.975
Tokens für zehn Themen. Offen: Lauf mit Model2Vec, Prompt für die kleinen Bausteine, Richter-Vergleich der Texte.

---

## 5. Teil 2 — Lehrplanbezüge (MEM, gepuffert)

### 5.1 Quellen und Abdeckung

Einzige Quelle ist der MEM-Triplestore (FWU): 2.514 Lehrpläne aus BY, SN, RP, BB (BE im
BB-Graphen). Für die übrigen Länder gibt es derzeit keine strukturierte Quelle; der Text nennt
die Abdeckung deshalb ausdrücklich („Lehrplanbezüge liegen strukturiert für Bayern, Sachsen,
Rheinland-Pfalz, Brandenburg/Berlin vor, Stand <Harvest-Datum>") und wächst automatisch mit,
sobald MEM weitere Länder veröffentlicht (der Harvest fragt alle 16 Landesklassen ab). Die
Landes-Terminologie (Bildungsplan, Kerncurriculum, Kernlehrplan, Rahmenlehrplan, LehrplanPLUS …)
wird beim Rendering verwendet.

Fachlicher Ausgangspunkt ist der in `mem-schule-optik` getestete, gezielte Abruf von
Lehrplanelementen zu einem Thema (Stichwortfilter über Themenbereiche, Kompetenzen und Inhalte,
Verknüpfung mit Bildungsstufen aus Knoten oder Lehrplan, Wortgrenzen-Regel gegen Rauschen,
Stufenleiter aus Daten oder Lehrplantitel). v2 kehrt die Reihenfolge um: erst vollständiger
Abzug in einen lokalen Cache, dann derselbe Stichwortfilter lokal zur Inferenzzeit.

### 5.2 Harvest-Job (offline-first)

Lehrpläne werden **nie zur Inferenzzeit abgerufen**, sondern aus dem lokalen Cache gelesen
(Entscheidung D16). Der Cache wird **wöchentlich geprüft** (`compendium lehrplan check`: eine
Zählabfrage je Bundesland und Fach, Vergleich mit dem letzten Harvest) und nur bei Abweichung oder
spätestens monatlich vollständig neu gezogen (`compendium lehrplan harvest`; MEM veröffentlicht
keine Änderungsdaten, daher Vollabzug mit lokalem Diff):

1. Alle Lehrpläne mit Bundesland, Schulart, Schulfach, Stufen (Query `lehrplaene` ohne
   Fach-Filter, gegen alle 16 Landesklassen als begrenzte UNION).
2. Je Lehrplan alle Knoten (ein Hop `obo:BFO_0000051`, der wegen der Über-Assertion alle Nachfahren
   liefert) mit Label, Klassen, Rolle (Funktionsspezifikation und Klassenzuordnung), Stufen am
   Knoten; echte Eltern per `FILTER NOT EXISTS`.
3. Rate-Limit 1–2 Anfragen/s, Retry mit Backoff, Abbruch bei HTTP 500 mit Fehlerbericht;
   geschätzt ~7.500 Anfragen, Laufzeit rund eine Stunde.
4. Schreiben in `lehrplan.db` (SQLite): Tabellen `lehrplan`, `node` (mit `parent_uri`,
   `parent_label`, `rollen`, `stufen_json`, `stufen_quelle`), FTS5 über `label` und
   `parent_label`; Harvest-Metadaten (Datum, Endpoint, Zählung je Land) für das Frontmatter.
   Geschätzte Größe: ~200.000 Knoten, 100–200 MB.
5. Atomarer Austausch der Datenbankdatei (`.tmp` → `rename`).

Der SPARQL-Client wird aus `mem-schule-optik` übernommen (validierte IRIs in `vocab.py`,
Query-Templates ohne `*`/`+`, Regressionstest dagegen, 49 Offline-Tests) und um die Vollabzug-
Queries erweitert. Die Rollenbestimmung nutzt zusätzlich die Erkenntnis aus dem MEM-Import-Plan
in `lehrplan-ontologien`: die häufigsten Landesklassen (`Kompetenzerwartung (BY)`, `Lernziel und
Lerninhalt (SN)`, `Kompetenz (RP)`) hängen nicht unter einem CE-Elterntyp und brauchen eine
explizite Zuordnungstabelle Landesklasse → Rolle. Die Ontologie-Version (`lp` 1.0.0rc3) wird im
Harvest protokolliert.

**Umsetzung (2026-09-17, `sources/lehrplan/`):** Der Harvest fragt alle 16 Bundesland-Individuen
(`vocab.BUNDESLAENDER`, IRIs aus `lp.ttl`) und arbeitet in vier Abfrageformen, alle ohne transitive
Pfade: (1) `lehrplan_list` je Land über `?lp a lp:LP_0000438` (die Inferenzgraphen liegen im
Default-Graph, 0,2 s), (2) `lehrplan_heads` in VALUES-Blöcken zu 40 Lehrplänen mit dem Property-Pfad
`(lp:LP_0000537|obo:BFO_0000051/lp:LP_0000537)`, weil Bayern Schulfach, Schulart und Jahrgang am
Fachlehrplan-Kind führt (0,5 s je Block; dieselben Felder über ein ganzes Land aggregiert liefen in ein
Timeout), (3) `closure` je Lehrplan in einem Subselect über Virtuosos transitive Option mit `t_distinct`
(`t_max` = `MAX_TREE_DEPTH` 30): die schlichte Form `BFO_0000051+` brach beim ersten Lauf an einem RP-Lehrplan
mit 121 Knoten mit „Exceeded transitive temp memory“ ab, weil die Länder die Closure materialisieren und jeder
Pfad gezählt wurde; gebundene Pfadlängen 1–6 waren dort vollständig, weil alle Nachfahren direkte Teile sind,
brauchten bis Länge 9 aber 151 s statt 0,5 s und würden reine Baumkanten unterhalb des Bounds abschneiden;
`t_distinct` liefert 1.007 Knoten in 4 s; tiefster gemessener Baum 8 Ebenen, der Harvest warnt an der Grenze), (4) `class_roles` für neue
Knotenklassen (Funktions-Individuen und CE-Oberklassen, bounded UNION). Rollen: direkte CE-Klasse
(BY, BE) → Klassenindex (SN, RP) → Override-Tabelle (`Themenfeld`, `Element (BE)`, `Fachlehrplan (BY)`);
Inhaltsrollen schlagen Strukturrollen. Echte Eltern aus der materialisierten Closure: der Vorfahr mit den
meisten eigenen Vorfahren (`tree.build_nodes`). Cache: `lehrplan.db` mit Tabellen `lehrplan`, `node`,
`meta` und FTS5-Trigram-Index über `label`/`parent_label` (Teilstring, groß/klein unabhängig, auch
Umlaute), geschrieben als `.tmp` und per `os.replace` getauscht; Leser öffnen je Aufruf. Statusdatei
`lehrplan_status.json`, Trigger-Datei `lehrplan.request`, Sidecar `compendium lehrplan harvest --loop`
(Zählprüfung `LEHRPLAN_CHECK_INTERVAL`, Vollabzug bei Änderung oder `LEHRPLAN_HARVEST_MAX_AGE`).
**Gemessen:** 2.514 Lehrpläne (BY 1.707, SN 532, RP 229, BE 46), 295.184 Knoten, Dauer
25 Minuten, Datei 278 MB; Klassen ohne Rolle: 4 Knoten mit Leitperspektiven-Klassen (LP_0030325/LP_0030329), 2.605 Anfragen, keine übersprungenen IRIs.

### 5.3 Themen-Matching zur Inferenzzeit

- Stichwortsatz: Thema, Aliase (aus 4.2), Teilgebiete (Überschriften und Links aus Baustein 2),
  fachliche Synonyme aus dem Template (`curricula.keywords`, editierbar).
- Fach-Filter: `subject` aus der Anfrage oder aus `ccm:taxonid` der Sammlung, übersetzt über
  `config/subjects.yaml` (WLO-Fachvokabular → MEM-Schulfach-Labels). Ohne Fach wird über alle
  Fächer gesucht; die Wortgrenzen-Regel des Prototyps (`is_noise`: „Licht" in „Pflichtbereich"
  ist Rauschen) bleibt.
- Ranking: Rolle (Themenbereich > Kompetenz > Inhalt), Treffer im Label vor Treffer im Elternteil,
  Stufenangabe vorhanden vor abgeleitet.
- Läuft vollständig lokal in Millisekunden. **Gemessen (2026-09-17, Cache mit 295.184 Knoten):** zwölf Themen,
  Matching 6–154 ms, Rendering 0–13 ms, Median 48 ms, Maximum 163 ms je Thema („Licht“ ohne Fach: 1.109 Treffer,
  2.066 Wortfragment-Treffer ausgeschlossen). Ohne Kappung wird Teil 2 bei breiten Themen ohne Fach sehr lang
  (Demokratie/Politik 161.000 Zeichen, „Wasser“ ohne Fach 720.000); mit Fach bleiben Optik 34.000 und
  Photosynthese 57.000 Zeichen. Ohne Cache oder bei einem nicht lesbaren Cache enthält Teil 2 einen
  Hinweistext; SPARQL gibt es zur Inferenzzeit nicht (D22).

**Umsetzung (2026-09-17):** Stichwortsatz aus Titel, Aliasen und Teilgebieten (Titel verlinkter
Artikel mit Themenstamm), Bindestrich-Teile ohne Gattungswörter, höchstens zwölf (`matcher.build_keywords`);
Fach über `config/subjects.yaml` (36 WLO-Fächer → MEM-Schulfach-Teilstrings, Quelle: 299 Labels aus MEM)
aus `subject` der Anfrage oder dem Präfix der Themenangabe; Treffer aus dem FTS5-Index, Wortgrenzen-Regel
des Prototyps (`stufen.is_noise`), Rangfolge Themenbereich > Kompetenz > Inhalt, Label vor Elternteil,
Stufe aus Daten vor abgeleitet. Nur Knoten mit Inhaltsrolle werden getroffen; Fragmente und Hinweise
bleiben Kontext. `LEHRPLAN_LIVE_FALLBACK` ist gestrichen (D22): ohne Cache enthält Teil 2 einen
Hinweistext. Äquivalenzprüfung mit den 17 Optik-Stichwörtern des Prototyps über Physik-Lehrpläne
(Teilstring, ohne Wortgrenzen-Regel): Sachsen 218 (Prototyp 272), Rheinland-Pfalz
200 (200), Berlin 0 (0), dazu Bayern 278, das der Prototyp wegen
des Fachlehrplan-Kinds nicht sah.

**Treffsicherheit (M22, 2026-09-24):** 20 Themen je ohne und mit Fach, 175 Elemente von zwei Beurteilern
benotet (einig bei 93 %, Kappa 0,89): rund 60 % der Elemente gehören zum Thema, 13 bis 19 % passen nicht,
mit und ohne Fach fast gleich. Fehltreffer entstehen, wo das Stichwort in einem anderen Wort steckt
(„Herdplatten“, Bindestrich-Teil „affin“ eines Synonyms, „NICHT-LINEARE FUNKTIONEN“) und wo nur die
Überschrift das Thema nennt. Das Fach kürzt Teil 2 um ein Drittel und verwirft ein Viertel der passenden
Elemente (berufliche Lehrpläne ohne Schulfach, Sachunterricht, Nachbarfächer). Offen, welche der Optionen
aus `docs/entwicklung/05-messprotokoll.md` (schärfere Stichwortregeln, Überschriften-Treffer bündeln,
Fachfilter ergänzen, inhaltliche Prüfung) eingebaut werden.

### 5.4 Rendering

Struktur (Bildungsstufe → Bundesland → Lehrplan mit Schulart und Klassenstufe → Lernbereich →
Kompetenzen und Inhalte), übernommen aus `optik_uebersicht.render`, gekürzt für den
Kompendialtext:

1. Abdeckungshinweis und Kennzahlen (Lehrpläne, Länder, Treffer, Stand).
2. Übersichtstabelle Bundesland × Bildungsstufe (Anzahl Treffer).
3. Je Bildungsstufe und Land die wichtigsten Lernbereiche mit Kompetenzformulierungen als Zitat,
   Link auf die `lp`-Ressource; Klassenstufe mit Herkunftsvermerk (Daten oder aus dem Titel
   abgeleitet).
4. Längenbudget: maximal n Einträge je Land, danach „weitere k Einträge".
5. Marker je Absatz (verbindlich, siehe 4.6), damit sich Absätze später gezielt herausparsen
   lassen: `<!-- f: Bundesland=Sachsen; Bildungsstufe=Sek I; Klassenstufe=7; Schulart=Oberschule;
   Lehrplan=https://lp-sachsen.org/resource/522 -->`. Sichtbare Facetten `[Bildungsstufe: …]`,
   `[Geltungsebene: Land]` nur bei `FACETS_VISIBLE`.

Die Datenlage-Tabelle des Prototyps (Herkunft der Stufenzuordnung) wandert in den `audit`-Block
der JSON-Antwort, nicht in den Text.


**Umsetzung (2026-09-17, `render.py`):** Abdeckungssatz mit Ländern, Stand und Lehrplanzahl aus den
Cache-Metadaten; Kennzahlenzeile; Tabelle Bundesland × Bildungsstufe; je Stufe und Land die Lernbereiche
mit Kompetenzen und Inhalten als Zitat und Link auf die `lp`-Ressource, Landes-Terminologie
(`*LehrplanPLUS: …*`, `*Rahmenlehrplan: …*`); Marker je Gruppe
`<!-- f: Bundesland=Sachsen; Bildungsstufe=Sek I; Klassenstufe=7; Schulart=Gymnasium; Lehrplan=https://… -->`;
abgeleitete Stufen mit Herkunftsvermerk; jede Gruppe endet mit `<!-- /f -->`, damit sich Absätze samt Facetten
herausparsen lassen (D23). Standardmäßig werden alle Treffer ausgegeben; `LEHRPLAN_MAX_GROUPS_PER_LAND` kappt
optional mit „weitere k Einträge“.
Die Datenlage-Zählung liegt in `curricula.summary.datenlage` der JSON-Antwort. Realdaten: Optik
135 Lehrplanelemente in 14 Lehrplänen aus 3 Ländern (Fach Physik, 110 ms), Photosynthese 195 Lehrplanelemente in 22 Lehrplänen aus 3 Ländern (Fach Biologie, 23 ms).
---

## 6. Teil 3 — Sammlungsüberblick und Wissens-Sammlung

### 6.1 Sammlung lesen

Eingabe `collection_id` (nodeId einer Sammlung; bei Themenseiten die `collectionId`, erkennbar am
Property `ccm:page_config_ref`). Dieselben Metadaten liefern auch das Thema für Teil 1 (siehe
4.2): Titel, Beschreibung, Schlagwörter, Fach (`ccm:taxonid`), Bildungsstufe
(`ccm:educationalcontext`). Aufrufe gegen `EDU_SHARING_BASE_URL`:
`GET /collection/v1/collections/-home-/{id}` (Titel, Beschreibung, `childReferencesCount`,
`childCollectionsCount`), `…/children/references` paginiert (Titel, `cclom:general_description`,
`cclom:general_keyword`, `ccm:oeh_lrt`, `ccm:educationalcontext`, `ccm:taxonid`,
`ccm:commonlicense_key`, URL), `…/children/collections` (Untersammlungen, eine Ebene). Anonym,
wenn keine Zugangsdaten konfiguriert sind. Cache je Sammlung 1 h, Schlüssel `modifiedAt`.

**Umsetzung (2026-09-17, `sources/wlo/`):** `client.py` (httpx, anonym oder Basic, Node-IDs als UUID
validiert, Referenzen seitenweise mit `maxItems`/`skipCount` bis `pagination.total`, 404 → `CollectionNotFoundError`,
sonst `EduSharingError`, ein Wiederholungsversuch bei Verbindungsabbruch), `models.py` (Felder wie vom Repository
geliefert: `*_DISPLAYNAME`-Zwillinge für Vokabularwerte, `ccm:wwwurl` oder Render-URL, `originalId` am
Reference-Knoten), `cache.py` (SQLite-TTL-Cache). Gemessen gegen `redaktion.openeduhub.net`: Sammlung 0,2 s,
Referenzseite 0,4 s, Untersammlungen 0,2 s, `textContent` 0,1–2,3 s je Knoten; `childReferencesCount` ist an den
realen Sammlungen `null`, die Größe kommt aus `pagination.total`. Ohne `topic` liefert die Sammlung Thema
(`cm:title`, normalisiert nach 4.2), Fach (`ccm:taxonid`, über `config/subjects.yaml`) und Kontext
(`ccm:educationalcontext`); ein nicht erreichbares Repository bricht nur ab, wenn das Thema von der Sammlung abhängt.

### 6.2 Rendering (Kurzform)

Zweck und Beschreibung der Sammlung; Kennzahlen (Inhalte, Untersammlungen, Verteilung nach
Materialtyp, Bildungsstufe, Fach); je Untersammlung eine kompakte Liste „Titel — Ein-Satz-
Beschreibung — Schlagwörter — Link"; Kappung (Standard 40 Einträge, dann „weitere n Inhalte").
Keine Bewertung, keine Erfindung: fehlende Beschreibungen bleiben leer.

**Umsetzung (2026-09-17, `overview.py`):** Kopfblock (Titel, Link, Fach, Bildungsstufe, Sammlungstyp, Stand),
Beschreibung oder sichtbarer Hinweis auf die fehlende Beschreibung, Kennzahlen (Inhalte, Untersammlungen,
Materialtypen, Bildungsstufen, Fächer, Lizenzen), alle Inhalte als Zeile „Titel · erster Satz · Schlagwörter ·
Materialtyp · Bildungsstufe · Lizenz · Link“, Untersammlungen eine Ebene tief mit ihren eigenen Inhalten. Jeder
Block steht zwischen `<!-- f: Sammlung=<id>; Fach=…; Bildungsstufe=… -->` (Untersammlungen: `Übergeordnet=<id>`)
und `<!-- /f -->`. Keine Kappung (D23; `COLLECTION_MAX_ITEMS` optional). Gemessen, ungecacht: Optik 31.000 Zeichen
in 5,5 s (6 Blöcke), Geometrische Optik 63.000 in 6,8 s (8), Wellenoptik 34.000 in 5,5 s (6), Photosynthese 6.800
in 3,5 s (2), Vorgänge in der Zelle 13.700 in 4,1 s (5); gecacht 3 ms.

**Nachtrag (2026-09-23):** Jeder Knoten eine Zeile `- <Art>: <Titel> · … · nodeId: <id>` mit Art `Sammlung`,
`Untersammlung` oder `Inhalt`; der Titel eines Inhalts verlinkt das Material (kein eigenes „Link"-Feld mehr),
Schlagwörter auf fünf gekappt, eine Untersammlung als Zeile mit dem ersten Satz ihrer Beschreibung statt
Überschrift und Absatz, ihre Inhalte eingerückt darunter. Die nodeId eines Inhalts ist die `originalId`.
Vertrag und Parser-Ausdruck: README „Knotenzeilen in Teil 3". Gemessen an Optik (226 Inhalte): 5,3 % kürzer,
dieselben 226 nodeIds in derselben Reihenfolge. Die Beschreibung der Sammlung behält ihre Zeilen, aber jeder
Umbruch wird ein gewöhnlicher und ein Bindestrich am Zeilenanfang `\-`; Facettenmarker stehen immer auf einer
Zeile (`format_marker`, auch in Teil 1 und 2). So kann kein Wert aus dem Repository einen Knoten vortäuschen; eine
Aufzählung in einer Beschreibung wird dafür Fließtext (von den 16 Beschreibungen im Optik-Teilbaum hat keine eine).
Auch den Facettenblock-Vertrag kann kein Wert brechen: `<!--` aus dem Repository wird in Teil 3 zu `<\!--`
(CommonMark zeigt es gleich), und `format_marker` kodiert `;`, `=`, `|`, `<` und `>` in Werten als `%3B` usw.
Maskieren statt Entfernen wie bei Modellantworten (D27, 4.7), weil Redaktionstext nicht still verschwinden soll.
Kein Markerwert der 2.514 Lehrpläne im Cache enthält eines der Zeichen; Teil 2 (vier Themen, 306 Blöcke) und
Teil 3 (Optik, live) bleiben byte-identisch.

### 6.3 Wissens-Sammlung (optional, `knowledge_collection_id`)

Metadaten und Volltexte (`GET /node/v1/nodes/-home-/{id}/textContent`) der referenzierten
Materialien werden als zusätzliche `Source`s (`project=wlo_material`, Lizenz aus
`ccm:commonlicense_key`) segmentiert und nehmen am Slot-Matching teil, bevorzugt für 8 (Bildung),
10 (Praxis, Materialbezug als Relation `behandelt`) und 12 (Quellen).

- **Lizenz-Policy:** wörtliche Übernahme (extraktiv) nur bei CC0, PDM, CC BY, CC BY-SA; andere
  Lizenzen nur als Evidenz für LLM-Synthese oder als Verweis. Konfigurierbar.
- **Grenzen:** maximal 30 Materialien, 20.000 Zeichen je Text, vier bis sechs parallele Aufrufe
  (Latenz Median 4,6 s), Volltext-Cache je Knoten 7 Tage. Bei Zeitüberschreitung wird Teil 1
  ohne die fehlenden Materialien erzeugt und der Umstand im `audit` vermerkt.

**Umsetzung (2026-09-17, `knowledge.py`, D24):** Lizenz-Allowlist `CC_0`, `PDM`, `CC_BY`, `CC_BY_SA`
(`COPYRIGHT_FREE` heißt zugänglich, nicht nachnutzbar, und bleibt draußen); Texte über `textContent` parallel
(vier), Budget 30 Materialien und 20.000 Zeichen je Text, Cache 7 Tage; Zeilen unter 40 Zeichen und
Consent-Banner werden verworfen; Beschreibung als Lead-Absatz, Text als Abschnitt „Materialtext“; Quellen mit
`project=wlo_material`, Rolle `material`, Lizenzlabel. Fehler je Material stehen in `audit.knowledge`, nie
bricht Teil 1 ab. Policy: Absätze dieser Quellen sind Beleg für Bausteine mit `wlo_material` in
`source_preference` (sc26: Bildung, Praxis) mit Score 0,5 plus halber Rankerstärke, weil sie sonst gegen
Wikipedia-Absätze untergehen. Gemessen (Sammlung Optik, 16 Materialien): 8 lizenzkonform, 6 mit Text, 5
Chunks, ein zusätzlicher Beleg in Baustein 8 (Bildung); Abruf 3,7 s, danach 7 ms aus dem Cache.

**Nachtrag 2026-09-23:** Der Abschnitt hieß bis dahin „Inhalt“, und das Überschriften-Lexikon schließt diese
Überschrift aus (Inhaltsverzeichnis). Die Materialtexte wurden deshalb zu Quellenhinweisen, Teil 1 erreichten nur
die Beschreibungen; die 5 Chunks oben waren demnach nur Beschreibungen. Jetzt heißt der Abschnitt „Materialtext“
(trifft kein Muster des Lexikons, der Facetten oder der Ausschlüsse). Gemessen (Sammlung Optik auf Staging, 30
lizenzkonforme Materialien angefragt, 6 mit Text): vorher 6 Chunks und 82 Quellenhinweise aus den Texten, jetzt
73 Chunks, davon 67 aus den Texten; die Policy ordnet 64 dem Baustein Bildung zu, gedruckt wird einer („Finde alle
optischen Begriffe aus dem Unterricht (23).“ aus „Suchgitter Optik“).

### 6.4 Rückschreiben (optional, spätere Phase)

Geprüft am alten Code (Frage F2): die alte API kennt edu-sharing nicht, sie liefert nur Markdown
zurück; der aufrufende KI-Workflow speichert den Text in `ccm:oeh_collection_compendium_text`. v2
behält diese Arbeitsteilung bei (Entscheidung D11). `write_back: true` bleibt als optionale
Erweiterung vorgesehen: `POST /node/v1/nodes/-home-/{id}/property?property=…` mit dem Text als
JSON-Array, vorher `node.access` auf `Write` prüfen, danach Read-Back, weil edu-sharing bei
fehlendem Recht oder fehlendem MDS-Eintrag still `200 OK` liefert. Standard aus.

---

## 7. LLM-Schicht (optional, b-api)

Client nach den gemessenen Eigenheiten der b-api: Header `X-API-KEY`, Pfad
`/api/v1/llm/{academiccloud|openai}/chat/completions`, Semaphore (Standard 4), Retry mit
exponentiellem Backoff bei 429/502/503/504 (kein `retry-after`), Timeout ≥ 120 s,
`max_completion_tokens` statt `max_tokens` für `gpt-5*`/`o*`, `chat_template_kwargs:
{enable_thinking:false}` für Qwen3 (nicht für Mistral), Antwort aus `content` oder `reasoning`.
Beim Start wird das konfigurierte Modell gegen `/models` geprüft und bei Abweichung gewarnt,
bei `status != ready` oder hohem `demand` fällt der Dienst auf den Regelmodus zurück.

Einsatzorte (alle einzeln abschaltbar): Satzauswahl (`extraction=llm`, D33), Abschnittssynthese (`generation`),
Akteurs-Klassifikation, Glossar-Politur, Template-Kurztexte (Admin), QA-Endpunkt.
Jeder Prompt hat eine ID und Version in `llm/prompt_registry.py`; beide landen im Frontmatter.

Kostenmodell (Schätzung der Planung je Kompendium, historisch für die Modellklasse gpt-4.1-mini, die der Dienst nicht nutzt; Messwerte unten und in 4.7): `rule-based` 0;
`hybrid-fast` 2–3 Aufrufe × (1.500 Eingabe- + 400 Ausgabe-Tokens) ≈ 4.500/1.200;
`hybrid-quality` 13–15 Aufrufe ≈ 20.000/5.500. Zum Vergleich alt: ~1.500 Eingabe- + bis 4.000
Ausgabe-Tokens für den Text, plus 1–2 Linker-Aufrufe. Kostenschutz über
`LLM_MAX_TOKENS_PER_REQUEST` und ein Tagesbudget (seit D104 entfallen: die Limits setzt die b-api); Tokenverbrauch
steht in `pipeline_statistics` (Feld des alten
v1-Vertrags; im Neubau `audit.llm_tokens`).
**Vorkonfiguration (Entscheidung D19):** Provider `openai`, Modell `gpt-5.6-luna`. Provider,
Modell und Basis-URL sind Konfiguration (`B_API_PROVIDER`, `B_API_MODEL`, `B_API_BASE_URL`), der
Pfad `/api/v1/llm/{provider}/chat/completions` wird daraus gebildet, ein Wechsel auf
`academiccloud` (z. B. `deepseek-v4-flash-0731`, `openai-gpt-oss-120b`, Qwen3 mit
`enable_thinking:false`) braucht keinen Code. Der Client kennt beide Anfrageformen: GPT-5-Serie
mit `max_completion_tokens`, `reasoning_effort` und `verbosity` ohne `temperature`; klassische
Modelle mit `max_tokens` und `temperature`. Die konkrete Modell-ID wird beim Start gegen `/models`
geprüft, weil sie sich ohne Ankündigung ändert.

**Umsetzung (2026-09-18, `llm/`).** `client.py` spricht die b-api direkt über httpx (kein OpenAI-SDK): Header
`X-API-KEY`, Pfad aus Provider, beide Anfrageformen, `chat_template_kwargs` für Qwen3, Text aus `content` oder
`reasoning`, Semaphore, Backoff 1,5 s · 2ⁿ bei 429/502/503/504 und Verbindungsfehlern, andere Fehler ohne
Wiederholung; der Schlüssel erscheint in keiner Meldung. `check_model()` vergleicht mit `/models`: fehlt das Modell,
ist `status != ready` oder `demand ≥ 3`, gilt das LLM als nicht verfügbar; der Dienst prüft beim Start und, solange
nicht verfügbar, höchstens alle zehn Minuten erneut (`gateway.py`). Die Prüfung ist ein einzelner Versuch mit 10 s Timeout, `/health` liest nur den letzten
Stand und ruft die b-api nie selbst. Zeitüberschreitungen werden nicht wiederholt; nach einem Verbindungsfehler
oder Timeout setzt ein Schutzschalter die b-api 60 s aus, LLM-Anfragen laufen in dieser Zeit sofort im
Regelmodus. Der Schlüssel wird von Leerraum befreit, bei unzulässigen Zeichen abgelehnt (ohne ihn zu nennen) und
aus jeder Fehlermeldung geschwärzt, weil httpx unzulässige Header-Werte im Fehlertext zitiert; Fehlerkörper der
b-api stehen nur im Log, nie in `/health`, Audit oder Frontmatter. Antworten in unerwartetem Format werden zu
`LlmError`; fehlt `usage`, wird der Verbrauch aus den Textlängen geschätzt, damit das Budget weiterzählt.
`prompts.py`: `section_synthesis` v2 und
`passage_selection` v1 (D33; der frühere `slot_router` v1 ist mit dem Router entfallen); v2 entstand nach der ersten Messung, weil v1 die Ausschlussliste des Bausteins im Text
wiedergab und Schlussfolgerungen mit Belegnummer versah. `budget.py` und `budget_store.py`: Grenze je Kompendium und Tagesgrenze mit UTC-Wechsel; die verbrauchten Tokens
des Tages liegen in `STATE_DIR/llm_budget.db` (SQLite, UPSERT), gelten für alle Worker gemeinsam und überstehen
Neustarts, weil das Image mit zwei uvicorn-Workern läuft; Reservierungen laufender Aufrufe bleiben im Prozess,
ein Speicherfehler wird geloggt und der Prozesszähler trägt weiter. `deadline.py`: `REQUEST_TIMEOUT_S` begrenzt
die LLM-Arbeit einer Anfrage, jeder Aufruf bekommt das Minimum aus `LLM_TIMEOUT_S` und Restzeit, unter 5 s Rest
wird nicht mehr aufgerufen; ein so verkürzter Timeout löst den Schutzschalter nicht aus (erst ab 30 s Wartezeit).
Auch das Warten auf einen freien Aufruf-Platz (Semaphore) zählt gegen diese Frist. Tokens, die während eines
Speicherausfalls verbraucht wurden, trägt der Prozess mit der nächsten erfolgreichen Buchung nach.
Weiter in `budget.py`: jeder Aufruf reserviert vorab seine Obergrenze (Zeichen / 3 plus Ausgabegrenze) und
wird nach `usage` abgerechnet, atomar auch bei parallelen Entwürfen (Summe aller Reservierungen je Kompendium
gemessen: 12.000 bis 17.000 Tokens, unter der Standardgrenze); die Ablehnung nennt, ob die Anfrage- oder die
Tagesgrenze greift. Seit D39 wartet ein Aufruf, dem nur Reservierungen laufender Aufrufe derselben Anfrage im Weg
stehen, auf deren Abrechnung, solange danach noch ein Aufruf rechtzeitig starten kann; das Tagesbudget wies sofort ab.
Tagesgrenze und `budget_store.py` sind seit D104 entfallen: die Limits je Schlüssel setzt die b-api.
Gemessen am 2026-09-18 gegen `b-api.staging.openeduhub.net`: `/models` openai 138 Modelle ohne `status`/`demand`,
academiccloud 14 Modelle mit `status` und `demand` 0 bis 2; `gpt-5.6-luna` antwortet mit
`max_completion_tokens`, `reasoning_effort` und `verbosity` in 2,4 s; identische Anfragen beantwortet die b-api aus
einem Cache (0,2 s, gleiche `usage`). Kosten je Kompendium (Optik, Klimawandel, Photosynthese, Französische Revolution; die Modi heißen seit D33 `generation=llm-fast` und `generation=llm`): `hybrid-fast` 2 bis 3 Aufrufe
und 2.300 bis 4.000 Tokens (9 bis 15 s gesamt), `hybrid-quality` 8 bis 10 Aufrufe und 10.500 bis 14.500 Tokens
(16 bis 20 s gesamt bei vier parallelen Aufrufen), also unter der Schätzung oben, weil nur Bausteine mit Belegen geschrieben werden. Nicht umgesetzt:
Akteurs-Klassifikation und Glossar-Politur per LLM, Template-Kurztexte, QA-Endpunkt (Phase 6; Nachtrag 2026-09-23:
seit Umbau U5a `POST /api/v2/qa`, dessen Stufe `llm` die b-api nutzt).

---

## 8. API-Design und Kompatibilität

### 8.1 Legacy-Endpunkte (v1) — Verhalten im Neubau

**Nachtrag 2026-09-23:** Keinen der v1-Endpunkte dieser Tabelle gibt es mehr. Umbau U1 hat sie am 2026-09-20 samt
`app/api/v1/`, `MIGRATION.md` und den v1-Tests gelöscht (Fassung v20); Tabelle und „Stand Phase 6“ beschreiben den
Zwischenstand davor. Nachfolger nach [docs/umbau.md](docs/umbau.md): `POST /api/v2/compendium` für Kompendium und
Pipelines, `POST /api/v2/entities` für Linker und Synonyme, `POST /api/v2/qa` für QA, neu `POST /api/v2/knowledge`;
Split und Übersetzung entfallen ersatzlos. `GET /health` und `GET /ready` bleiben.

| Endpunkt | Alt | Neu | Hinweis |
|---|---|---|---|
| `GET /health` | status, service, version, timestamp | unverändert + `components` (zim, lehrplan_cache, llm, edu_sharing) | zusätzlich `GET /ready` |
| `POST /api/v1/pipeline-compendium-only` | Linker → LLM-Text | Themenauflösung → 3-Teile-Kompendium | Request unverändert; `compendium_output.markdown` = vollständiger Text, `bibliography` = Baustein 12, `statistics` erweitert; `linker_output.entities` aus den aufgelösten Artikeln (Label, url_de, Extract = Lead) als Kompatibilitäts-Shim; neue optionale Felder `config.compendium.{template_id, collection_id, knowledge_collection_id, subject, extraction, generation, parts}`; ein `text`, der eine nodeId (UUID) ist, wird als `collection_id` interpretiert |
| `POST /api/v1/compendium` | text oder linker_output → LLM | `text` → Themenauflösung; `linker_output` → Entity-Labels als Zusatzthemen | gleiche Response |
| `POST /api/v1/pipeline` | Linker → Text → QA | wie oben, QA nur mit `LLM_ENABLED` | ohne LLM: 503 mit klarem `detail` |
| `POST /api/v1/linker` | LLM-Entities + Wikipedia-API | ZIM-basiert und offline: Titel, Suggestion, Redirects, Lead als Extract, verlinkte Artikel als „generierte" Entities; `MODE=generate` zusätzlich mit LLM, wenn aktiviert | bleibt erhalten und wird verbessert (D14) |
| `POST /api/v1/qa` | LLM | mit LLM wie bisher; ohne LLM regelbasierter Rückfall: Frage-Antwort-Paare aus Glossardefinitionen und belegten Kernsätzen über Frage-Templates („Was versteht man unter …?", „Wann …?"), Bildungsstufen-Verteilung nur mit LLM | bleibt erhalten (D14) |
| `POST /api/v1/utils/split` | lokal | unverändert | — |
| `POST /api/v1/utils/synonyms` | LLM | ZIM-Suggestions/Redirects; LLM optional | — |
| `POST /api/v1/utils/translate` | LLM | mit LLM; ohne LLM 503 mit klarem Hinweis (eine Offline-Übersetzung wäre ein eigenes Modell und ist nicht eingeplant) | bleibt erhalten |

Grundsatz: keine Fehler als Markdown mit HTTP 200. Stattdessen 422 (Validierung), 404 (Thema
nicht auflösbar, mit Alternativen), 503 (ZIM fehlt, LLM erforderlich aber deaktiviert), 504
(Zeitbudget). Teilergebnisse werden als solche gekennzeichnet (`parts_status`). **Stand 2026-09-18:** 422, 404,
429 (`RATE_LIMIT`), 502 und 503 sind umgesetzt; 504 und `parts_status` sind geplant (Phase 6), Teilausfälle
stehen bis dahin als `available: false` im jeweiligen Teil.

**Stand Phase 6 (2026-09-20, `app/api/v1/`):** Alle Endpunkte der Tabelle antworten aus dem Neubau
(`routes.py` Kompendium und beide Pipelines, `linker.py`, `qa.py`, `utils.py` mit Split, Synonymen und
Übersetzung); Anfrageform, Standardwerte und Grenzen sind die alten, die Fehler die ehrlichen. Optionen ohne
Entsprechung (`enable_citations`, `educational_mode`, Linker-Feineinstellungen, `length` außerhalb des Bereichs)
stehen in `statistics.notes`, `config.compendium` nimmt zusätzlich `template_id`, `collection_id`,
`knowledge_collection_id`, `subject`, `parts`, `extraction` und `generation`. Der Linker liest die Archive
(stabile IDs, Lead als `extract`, keine Wikidata-, Kategorie- und Bildangaben), QA schreibt mit LLM und sonst aus
Fragevorlagen, `split` beachtet endlich `chunk_size`, `translate` braucht das LLM (sonst 503, bei Fehler 502).
Der Umstieg steht in `MIGRATION.md`. Jede Antwort trägt `parts_status` je angefragtem Teil (`ok`, `empty`,
`incomplete`, `unavailable`), auch im Audit und in den Statistiken von v1. Die Teil-Regeneration ist umgesetzt
(`compose/regeneration.py`): `existing_markdown` und `regenerate_sections` in der v2-Anfrage, geprüfte Bausteine
(`redaktionell-geprüft`) bleiben wörtlich erhalten, mit `regenerate_sections` bleibt alles außer den genannten.
Ein erhaltener Baustein behält seine Belegnummern, die neuen zählen darüber weiter; die Nummern eines Dokuments
sind damit eindeutig, aber nicht mehr aufsteigend, und die Belegtabelle führt beide. Bausteine, die im alten Text
fehlen (weil sie leer waren), entstehen neu; `audit.regenerated` nennt sie. Offen in Phase 6:
ein 504 bleibt offen, weil jede Phase bei erschöpfter Frist abbaut statt zu hängen (LLM-Arbeit und
Materialtexte enden, Teil 3 kürzt seine Listen), und ein fertiges Kompendium mit 504 zu verwerfen wäre
Verschwendung; sollte ein Aufrufer den Statuscode brauchen, ist das eine bewusste Entscheidung.

### 8.2 Neue Endpunkte (v2)

`POST /api/v2/compendium` — `topic` oder `collection_id`, mindestens eines; bei beiden gewinnt
`topic`, die Sammlung liefert Fach und Kontext.

```json
{
  "topic": "Optik",
  "language": "de",
  "template_id": "sc26",
  "parts": ["world", "curricula", "collection"],
  "collection_id": "a1b2c3…",
  "knowledge_collection_id": null,
  "subject": "Physik",
  "extraction": "rule-based",
  "generation": "rule-based",
  "matcher": null,
  "target_length": 12000,
  "empty_slot_policy": "omit",
  "existing_markdown": null,
  "regenerate_sections": null,
  "write_back": false
}
```

Antwort: `markdown`, `frontmatter`, `resolution` {title, path, alternatives}, `parts`
{world: {sections: [{slot_id, title, text, citations, facets, governance}]}, curricula: {…},
collection: {…}}, `sources`, `audit` {matching, lint, timings, tokens, cache_hit}.

**Stand Phase 3 (2026-09-17):** `parts` kennt `world` und `curricula` (Standard beide; `collection`
folgt in Phase 4), `subject` nimmt WLO-Fach-ID, Vokabular-URI, Label oder Alias. Die Antwort trägt
`curricula` {available, keywords, subject_terms, summary, entries, markdown}; ohne Cache `available: false`
mit Hinweistext. Neu: `GET /api/v2/lehrplan/status`, `GET /api/v2/lehrplan/search?q=&subject=&limit=`,
`POST /api/v2/lehrplan/harvest` (Admin, Trigger-Datei für den Sidecar).

**Stand Phase 4 (2026-09-17):** `collection_id` und `knowledge_collection_id` (UUID) sind umgesetzt; `topic`
ist optional, wenn `collection_id` gesetzt ist. Die Antwort trägt `collection` {available, collection_id, title,
summary, markdown, error} und `audit.knowledge`. Neu: `GET /api/v2/collections/{id}/overview` (422 ungültige ID,
404 unbekannt, 502 Repository nicht erreichbar). `write_back` bleibt außen vor (D11).

**Stand D33 (2026-09-19, vorher Phase 5 mit `mode`):** `extraction` nimmt `rule-based` oder `llm`,
`generation` nimmt `rule-based`, `llm-fast` oder `llm`; fehlt ein Feld, gilt `LLM_EXTRACTION_DEFAULT` bzw.
`LLM_GENERATION_DEFAULT`; das frühere Feld `mode` ergibt 422 mit Hinweis. Die Antwort trägt `extraction` und
`generation` (tatsächlich verwendet), je Baustein `status` (`ki-ausgewählt` für Sätze, die das LLM gewählt hat,
`ki-generiert` für LLM-Text) und bei LLM-Text `llm` {prompt, model, tokens, dropped_sentences,
unsupported_sentences, marked_sentences}, dazu `audit.llm` {note, extraction {requested, used, sections, emptied,
fallbacks, offered, sentences, invalid_numbers, deduped_sentences, cut_sentences}, generation {requested, used,
sections, fallbacks,
dropped_sentences, unsupported_sentences, marked_sentences}} und `audit.llm_tokens` {prompt, completion, total,
calls}. Frontmatter: `extraction` und `generation`, bei Abweichung `extraction_requested` bzw.
`generation_requested`, und `llm` {provider, model, prompts, extraction {sections, emptied, fallbacks},
generation {sections, fallbacks}, note}. Ein LLM-Wunsch ohne konfiguriertes oder verfügbares LLM ist kein Fehler,
sondern ein Kompendium im Regelmodus mit Hinweis. `GET /health` zeigt `components.llm` {enabled, provider, model,
available, check, budget}.

Weitere: `GET /api/v2/templates`, `GET /api/v2/templates/{id}` (geplant: `PUT|DELETE /api/v2/templates/{id}`,
`POST /api/v2/templates/{id}/descriptions` mit LLM, Admin); `GET /api/v2/zim/status`,
`GET /api/v2/zim/catalog`, `POST /api/v2/zim/sync`, `GET /api/v2/zim/progress`,
`DELETE /api/v2/zim/{file}` (Admin); `GET /api/v2/lehrplan/status`,
`POST /api/v2/lehrplan/harvest` (Admin), `GET /api/v2/lehrplan/search?q=&subject=`;
`GET /api/v2/matching/strategies` (der Comparator `POST /api/v2/matching/compare` entfiel am 2026-09-25, D50);
`GET /api/v2/collections/{id}/overview` (Teil 3 einzeln).

### 8.3 Laufzeitverhalten

Synchron mit Gesamtbudget `REQUEST_TIMEOUT_S` (Standard je Anbieter: OpenAI 300 s, academiccloud 600 s; bis 2.13
120 s, D93). Regelmodus liegt weit darunter;
Die LLM-Schalter parallelisieren ihre Aufrufe (Semaphore). Ein Job-Modell (`202 Accepted` +
`GET /api/v2/jobs/{id}`) ist vorgesehen, aber erst nötig, wenn Konsumenten es brauchen.

Ergebnis-Cache (geplant, nicht umgesetzt): Schlüssel aus aufgelöstem Titel, Template-ID und -Version, Teilen, LLM-Schaltern,
ZIM-UUIDs, Harvest-Datum, `collection_id` + `modifiedAt`; TTL 7 Tage; `force: true` umgeht ihn.

---

## 9. Templates und Redaktion

Template-Schema (JSON Schema, validiert beim Speichern): `id`, `version`, `name`,
`description`, `parts` (Konfiguration für curricula und collection, z. B. Stichwörter, Kappung),
`slots[]` mit den Feldern aus 3.4, `empty_slot_policy`, Verweis auf `facets.yaml`.

**Standard-Template `sc26`** wird aus der Spezifikation in dieses Repo übernommen; das
gleichnamige Template des Prototyps ist nur Vorlage und weicht ab (keine Facetten, Alltag/Hobby
fehlt in 4, Definitionen nicht auf 13 beschränkt, Quellen ohne Zugang/Vertrauensgrad). Zuordnung
Mindmap (16) → SC26 (13): 5 + 6 + 7 → 5 (Zeitbezug als Facette), 14 → 4 (Alltag, Hobby),
Definitionen 3 + 16 → 13, „angrenzende Themen" 2 → 11 (Relation Nachbargebiet),
„gesellschaftliche Erwartungshaltungen" 11 → 4, „Synergien" entfällt, „Material" wird Relation
in 10.

Speicherort: eingebaute Templates im Paket, redaktionelle Kopien und Custom-Templates unter
`STATE_DIR/templates/` (Volume). Jede Änderung erhöht `version`; die Version steht im
Frontmatter jedes erzeugten Textes. Eingebaute Templates sind schreibgeschützt, werden aber
kopierbar („Duplizieren und anpassen").

Redaktioneller Kreislauf: Redaktion passt Template (Kurztexte, Ein-/Ausschlüsse,
Überschriften-Muster, Budgets) an → erzeugt Kompendium → prüft und ändert Text in edu-sharing →
setzt Abschnittsstatus `redaktionell-geprüft` (Marker bleibt im Markdown) → spätere
Regeneration mit `existing_markdown` erneuert nur ungeprüfte Abschnitte.

---

## 10. Container, Deployment, Betrieb

**Image.** Geplant waren zwei Profile, `base` und `ml` (mit torch, Cross-Encoder und Electra-QA). Gebaut ist seit
der Entscheidung vom 2026-09-20 ein einziges Image, seit D57 ohne torch und die QA-Modelle: Python 3.13, libzim,
numpy, scikit-learn, Model2Vec mit eingebautem Modell (`JanSchachtschabel/m2v-gte-256-edu`) und spaCy
`de_core_news_md`, 1,1 GB. Modelle werden im Build ins Image geladen; zur Laufzeit findet kein Download statt
(`HF_HUB_OFFLINE=1`).

**Compose/Kubernetes.** Dienst `api` (1 Replica, 2–4 Uvicorn-Worker), Sidecars `zim-updater`
(`compendium zim sync --loop`), `lehrplan-updater` (`compendium lehrplan harvest --loop`), `wikidata-updater`
(`compendium wikidata sync --loop`, D64) und `gnd-updater` (`compendium gnd sync --loop`, D65), alle aus demselben
Image, Volumes `zim` (40 GB, Entscheidung D18) und
`state` (mindestens 5 GB: rund 0,45 GB Daten und rund 1,5 GB mehr während eines Wikidata-Laufs, dazu die 2 GiB,
unter denen `KompendiumVolumeFull` meldet). Ressourcen: 2 CPU und 6 GB RAM für die zwei Worker des Images,
empfohlen 4 CPU und 8 GB; gemessen rund 1,4 GB je Worker im Leerlauf und 1,7 GiB nach dem Aufwärmen (Lastmessung
vom 29.09.2026, docs/uebergabe/README.md), 2 GB tragen den Dienst nur mit einem (docs/installation.md,
Abschnitt 7a). libzim nutzt mmap, der
Betriebssystem-Cache profitiert von zusätzlichem RAM.

**Worker und Healthcheck (Fund vom 2026-09-20).** Der Elternprozess von uvicorn pingt jedes Kind und tötet
es, wenn es nicht binnen `--timeout-worker-healthcheck` antwortet (Standard fünf Sekunden). Ein Worker, der an
einem Kompendium arbeitet, antwortet nicht: Die Arbeit steckt in C-Code (ZIM-Lesen, Matching), der die
Interpreter-Sperre hält — gemessen 26 Sekunden am Stück in einer einzigen Anfrage. Mit mehr als einem Worker
endete deshalb **jede** Kompendium-Anfrage mit einem getöteten Worker und einer abgebrochenen Verbindung; mit
einem Worker (ohne Elternprozess) fiel es nicht auf, ebenso wenig in den Tests, die den Dienst im selben
Prozess aufrufen. Ob es zuschlägt, hängt an der Last: Auf einer leerlaufenden Maschine geht dieselbe Anfrage
durch, unter Knappheit stirbt der Worker. Gemessen mit `--cpus 0.4` und zwei gleichzeitigen Anfragen: ohne den
Fix ein getöteter Worker und eine Anfrage ohne Antwort, mit ihm zwei Antworten und kein Todesfall. Das trifft
also genau dann, wenn der Dienst am meisten zu tun hat. `app/serve.py` setzt das Fenster jetzt auf `REQUEST_TIMEOUT_S` plus 60 Sekunden, damit es
eine ganze Anfrage überdauert und ein wirklich hängender Worker trotzdem ersetzt wird.

**Erststart.** `GET /ready` bleibt rot, bis die Pflicht-Archive vorliegen. Mit
`ZIM_BOOTSTRAP_DOWNLOAD=true` lädt der Updater sie (14 GB bei 50 MB/s ≈ 5 min, bei 10 MB/s ≈
25 min). Alternativ werden die Dateien einmalig auf das Volume kopiert.

**CI (GitLab).** Vorhandene Pipeline übernehmen: Ruff, mypy strict, pytest offline (Sample-ZIM
aus eingecheckten HTML-Fixtures, SPARQL-Fixtures, edu-sharing per `respx` gemockt), Image-Build
und Push für `main`, `develop`, Tags; zusätzlicher Job für das `ml`-Tag. Der Kostenbericht-Job
wird auf die neuen Modi umgestellt (Regelmodus 0, Hybridszenarien).

**Beobachtbarkeit.** Strukturierte JSON-Logs mit Request-ID, Phasenzeiten je Anfrage in
`pipeline_statistics` (v1; im Neubau `audit.timings_ms`), optional `/metrics` (Prometheus): Latenz, Cache-Trefferquote, LLM-Tokens,
ZIM-Stand, Harvest-Alter. **Stand 2026-09-18:** `/metrics` umgesetzt (D31) mit Latenz, LLM-Tokens,
ZIM-Stand und Harvest-Alter, dazu Alarmregeln; die Cache-Trefferquote fehlt, weil es den Ergebnis-Cache
noch nicht gibt. Request-IDs sind seit Fassung v17 umgesetzt (OPS-03), JSON-Logs seit D94 (`LOG_FORMAT=json`,
ein JSON-Objekt je Zeile mit Zeit, Stufe, Logger, Anfrage-ID, Meldung und Traceback); seit D95 je Anfrage eine Zeile
mit Status und Dauer, je Kompendium eine mit KI-Anteil und Rückfällen, die Prozess-ID in jeder Zeile und das Log auf
stderr (docs/betrieb.md, Abschnitt „Logs“).

**Sicherheit.** Admin-Endpunkte hinter `ADMIN_TOKEN`; Download-URLs nur von Kiwix-Hosts;
Dateinamen ohne Pfadanteile; edu-sharing-Zugangsdaten als Secret; keine Nutzereingaben in
SPARQL ohne die Validatoren aus `queries.py`.

**Umstellung.** v2-Image parallel deployen, Contract-Tests und einen Vergleichslauf über 20
Themen fahren (alt vs. neu, Länge, Belegquote, Laufzeit), dann Image-Tag umschalten; altes Image
für Rollback behalten. Ablauf in `docs/MIGRATION.md`. `alterCode/` wird nach Abnahme entfernt
(Git-Historie reicht). **Nachtrag 2026-09-23:** Seit Umbau U1 spricht der Dienst keinen v1-Vertrag mehr; ein Tausch
des Images stellt bisherige Aufrufer deshalb nicht um, sie müssen auf `/api/v2` wechseln. Contract-Tests und
`MIGRATION.md` sind gelöscht; Vergleichslauf und Umstellung stehen noch aus.

---

## 11. Teststrategie

| Ebene | Inhalt | Netz |
|---|---|---|
| Unit | Segmentierung, Satzsplitter, Überschriften-Lexikon, Policy-Layer, Facetten-Annotatoren, Lint, Lehrplan-Matcher (`is_noise`, Stufenleiter), Renderer, Lizenz-Policy | nein |
| Integration | Sample-ZIM (10 Artikel aus eingecheckten HTML-Fixtures, mit `libzim.Creator` in der Test-Session gebaut, Volltextindex an) → komplette Teil-1-Pipeline; Harvest gegen aufgezeichnete SPARQL-Antworten; Teil 3 gegen `respx`-Mocks | nein |
| Contract | alte Request- und Response-Modelle aus `alterCode` als Fixtures; jeder v1-Endpunkt antwortet schemakonform (mit Umbau U1 samt v1 gelöscht, Fassung v20) | nein |
| Golden | Markdown-Ausgabe für drei Themen aus dem Sample-ZIM, Änderungen müssen bewusst bestätigt werden | nein |
| Evaluation | Goldstandard (4.5), nächtlich oder manuell, nicht blockierend | ZIM lokal |
| Live-Smoke (manuell, markiert) | echter ZIM-Dump, MEM-Endpoint, edu-sharing Staging, b-api Staging | ja |

---

## 12. Arbeitspakete, Reihenfolge, Aufwand

Aufwände sind Schätzungen in Personentagen (PT), Unsicherheit ±30 %.

| Phase | Inhalt | Abnahmekriterium | PT |
|---|---|---|---|
| 0 Fundament ✅ (2026-09-17) | Repo-Struktur, uv/pyproject, Settings, Logging, Kern aus dem Prototyp portiert, Optik-Keywords entfernt (Wächter-Test), Sample-ZIM-Fixture aus 20 eingecheckten Artikeln, CI-Konfiguration, CLI, minimale API (`/health`, `/ready`, `POST /api/v2/compendium`, Templates, Strategien, ZIM-Status) | erfüllt: Teil 1 im Regelmodus aus Sample-ZIM und aus den echten Dumps; 52 Tests offline grün, Ruff und mypy strict ohne Befund | 2 |
| 1 ZIM-Betrieb ✅ (2026-09-17) | Manifest, Kiwix-OPDS-Katalog, Downloader (Range-Resume, SHA-256 aus dem Metalink, Host-Allowlist), `active.json` mit Watcher und Reload ohne Neustart, Sync-Job (adopt, bootstrap, update, retire, prune) als CLI und `--loop`-Sidecar mit Trigger-Datei, Admin-Endpunkte (Katalog, Fortschritt, Sync-Anstoß, Löschen), Dockerfile `base`, `docker-compose.yml`, CI-Image-Jobs | erfüllt: Realdaten-Sync lädt fehlende Pflichtarchive selbst (Klexikon maxi und nopic; Abbruch bei 25 MB und Resume geprüft); `/ready` wechselt im Test ohne Neustart von 503 auf 200; 103 Tests offline grün, Ruff und mypy strict ohne Befund | 4 |
| 2 Matching und Template ⚠ teilweise (2026-09-17) | Überschriften-Lexikon aus 20.000 Dump-Artikeln erhoben und in Fassung 3 nachgeschärft, Policy kalibriert (Standardbaustein, Vertrauensschwelle, Teilgebiets-Einleitungen, Personen- und Werkartikel ausgenommen, Fragmentfilter), Goldstandard 10 Themen / 603 Chunks, Eval-Harness (CLI und `POST /api/v2/matching/compare`), Matcher-Entscheidung `hybrid_light` + Model2Vec im Image. Facetten-Annotatoren unverändert (Best Effort, D13) | macro-F1 0,43 (Ziel 0,70 nicht erreicht), micro-F1 0,63, nach D28 0,45 / 0,66, Baseline 0,27/0,32; Halluzinations-Slots bei kleinen Bausteinen vorhanden; Redaktionsprüfung steht aus | 7 |
| 3 Teil 2 Lehrpläne ✅ (2026-09-17) | Vokabular und Query-Builder (Closure über Virtuosos transitive Option mit `t_distinct`), SPARQL-Client mit Pacing und Retry, Vollabzug aller 16 Länder in `lehrplan.db` (SQLite, FTS5 trigram, atomarer Tausch), Rollen aus Ontologie plus Override-Tabelle, Fach-Mapping `config/subjects.yaml`, Themen-Matching mit Wortgrenzen-Regel, Rendering mit Markern, `compendium lehrplan status|check|harvest|search`, Endpunkte `/api/v2/lehrplan/*`, Sidecar in `docker-compose.yml` | Harvest 25 min für 2.514 Lehrpläne / 295.184 Knoten (Ziel < 2 h); Äquivalenz zum Prototyp: SN 218/272, RP 200/200, BE 0/0, BY 278 neu; Teil 2 Optik 135 Lehrplanelemente in 14 Lehrplänen aus 3 Ländern (Fach Physik, 110 ms); 204 Tests offline grün, Ruff und mypy strict ohne Befund | 4 |
| 4 Teil 3 Sammlung ✅ (2026-09-17) | edu-sharing-Client (anonym oder Basic, Paginierung, UUID-Validierung, 404/502-Abbildung), TTL-Cache, Überblick mit Untersammlungen in parsebaren Blöcken, Wissens-Sammlung mit Lizenz-Policy und Policy-Regel für Materialbelege, `collection_id` als Eingabe (Thema, Fach, Kontext), `GET /api/v2/collections/{id}/overview`, CLI `compendium collection overview` | Überblick für 5 reale Sammlungen (3,5–6,8 s ungecacht, 6.800–63.000 Zeichen, alle Blöcke parsebar); Wissens-Sammlung Optik: 6 Materialquellen, ein zusätzlicher Beleg (Bildung); 234 Tests offline grün, Ruff und mypy strict ohne Befund | 4 |
| 5 LLM-Schicht ✅ (2026-09-18) | b-api-Client (beide Anfrageformen, Retry, Semaphore, Modellprüfung gegen `/models`), Prompt-Registry mit Versionen, Token-Budget je Kompendium und Tag, Gateway mit Rückfall, `hybrid-fast` und `hybrid-quality` mit Belegprüfung je Satz (Nummer und Deckung), LLM-Router für Zweifelsfälle, `mode` in Anfrage und CLI, LLM-Status in `/health`, Audit und Frontmatter mit tatsächlich verwendetem Modus; seit D33 (2026-09-19) zwei Schalter `extraction` (LLM wählt Sätze) und `generation` statt `mode`, Router entfernt | Live mit `gpt-5.6-luna`: jeder Satz der LLM-Bausteine trägt eine gültige Belegnummer (Endmessung: 4 Läufe, 167 Sätze, 0 ohne gültige Nummer, Belegfolge lückenlos); nicht erreichbare b-api ergibt ein Kompendium im Regelmodus mit `mode_requested` (4,3 s); unabhängiges Review eingearbeitet, offene Punkte geschlossen (D27); Image gebaut und im Container mit zwei Workern geprüft (Hybridlauf, gemeinsamer Tageszähler, Schlüssel nicht im Log); 337 Tests offline grün, Ruff und mypy strict ohne Befund | 3 |
| 6 API-Vertrag ✅ (2026-09-20) | v1-Adapter, Contract-Tests, `collection_id`-Eingabe mit Themen-Normalisierung, Alt-Funktionen erhalten und verbessern (Linker offline, QA-Rückfall, Synonyme über ZIM), v2-Endpunkte, Teil-Regeneration, Fehlerverhalten, OpenAPI-Texte, `MIGRATION.md` | alle Contract-Tests grün; Teil-Regeneration erhält geprüfte Abschnitte; Linker und Synonyme laufen ohne LLM — umgesetzt mit Fassung v17 (8.1, „Stand Phase 6“), 504 bewusst offen; den v1-Teil (Adapter, Contract-Tests, Linker, Synonyme, Übersetzung, `MIGRATION.md`) hat Umbau U1 mit Fassung v20 wieder entfernt | 4 |
| 7 Betrieb und Umstellung ⚠ teilweise (Stand 2026-09-23) | CI-Jobs, Image `ml` optional, Runbook (Volume, Erststart, Update, Harvest), Vergleichslauf 20 Themen, Cutover | Image im Registry, Runbook geprüft, Umstellung durch Container-Tausch — erreicht: GitHub-Actions-CI mit Image-Build und Rauchtest, Image bei jedem Push auf `main` in der GitHub Container Registry, Release 2.0.0, Betriebshandbuch `docs/betrieb.md` und `docs/installation.md`, ein einziges Image statt `ml` (docs/umbau.md); offen: Vergleichslauf und Umstellung, die seit Umbau U1 kein bloßer Container-Tausch mehr ist (10) | 3 |
| | **Summe** | | **31** |

Reihenfolge: 0 → 1 → 2 (Gate) → 3 und 4 parallelisierbar → 5 → 6 → 7. Teil 2 und Teil 3 sind
unabhängig von der Matcher-Entscheidung und können vorgezogen werden, wenn das Labeling wartet.

---

## 13. Risiken und offene Fragen

### 13.1 Risiken

| Risiko | Wirkung | Gegenmaßnahme |
|---|---|---|
| Matching-Qualität bleibt unter Erwartung | dünne oder falsch belegte Bausteine | Überschriften-Lexikon als präzise erste Stufe, Goldstandard-Gate vor Festlegung, optionale LLM-Satzauswahl je Baustein (D33), ehrlich leere Slots |
| MEM deckt nur 4–5 Länder ab | Teil 2 lückenhaft | Abdeckung im Text nennen; Harvest fragt alle 16 Landesklassen ab und wächst mit, sobald MEM weitere Länder veröffentlicht |
| SPARQL-Endpoint instabil oder Schema ändert sich | Harvest schlägt fehl | Vollabzug mit Diff, alte Datenbank bleibt aktiv, Regressionstests gegen aufgezeichnete Antworten, Ontologie-Version protokolliert |
| MEM-Daten: am 2026-09-26 von Jan ohne Einschränkung freigegeben (D58; die FWU stellt den Zugang offen bereit, github.com/FWU-DE/mem-mcp); Wikipedia CC BY-SA färbt auf den Text (von Jan freigegeben, F6) | – | BY-SA-Attribution im Frontmatter und Baustein 12; Teil 2 nennt je Block Lehrplan, Land, Stufe und Klasse |
| Plattenplatz und I/O für 14 GB | langsame Kaltstarts | Profil `compact` als Rückfall, RAM für Page-Cache, Ergebnis-Cache |
| Image mit torch zu groß | Deploy-Zeit, Angriffsfläche | `ml` nur bei nachgewiesenem Mehrwert, sonst `base` |
| Konsumenten hängen an Details des alten Response (Entities) | Bruch beim Tausch | Shim für `linker_output`, Contract-Tests, Vergleichslauf, Rollback-Image; Nachtrag 2026-09-23: Shim und Contract-Tests sind mit Umbau U1 entfallen, bisherige Aufrufer müssen auf `/api/v2` umstellen |
| libzim-Thread-Sicherheit bei mehreren Workern | seltene Abstürze | Archive je Prozess, Searcher je Anfrage, Lasttest in Phase 1 |
| b-api-Limits und Modell-IDs ändern sich | LLM-Schalter fallen auf den Regelmodus zurück | Modellprüfung beim Start, Backoff, Rückfall auf Regelmodus |
| Zu häufige Abrufe externer Quellen (MEM, Kiwix) belasten Dritte oder führen zu Sperren | Harvest oder Sync scheitern, Teil 2 veraltet | Lehrpläne ausschließlich aus dem lokalen Cache; wöchentliche Zählprüfung, Vollabzug nur bei Änderung oder monatlich, Rate-Limit 1–2 Anfragen/s; ZIM-Katalog monatlich; keinerlei Abrufe zur Inferenzzeit (D16) |

### 13.2 Fragen: Antworten von Jan (2026-09-17) und Reststand

| Frage | Antwort | Konsequenz im Plan |
|---|---|---|
| F1 Konsumenten und Eingabe | Nicht genau bekannt, an der alten API orientieren. In der Regel wird die Sammlung hineingegeben. Eingabe per nodeId gewünscht, dann Metadaten der Sammlung nutzen. | v1-Vertrag bleibt unverändert (`text`); zusätzlich `collection_id` in v1 (`config.compendium`) und v2; eine UUID in `text` wird als Sammlung interpretiert; Thema aus dem Titel, Fach aus `ccm:taxonid`, Kontext aus Beschreibung, Schlagwörtern und `ccm:educationalcontext` (4.2, 6.1, D12). Beim Cutover Zugriffslogs der alten API auswerten, um die Konsumenten sicher zu identifizieren. Nachtrag 2026-09-23: Mit Umbau U1 sind v1 und die UUID-Deutung von `text` entfallen, die Sammlung kommt nur über `collection_id`; ihren Kontext liefert nur `ccm:educationalcontext` (4.2). |
| F2 Rückschreiben | Prüfen, wie es die alte API löst. | Geprüft: die alte API kennt edu-sharing nicht und liefert nur Markdown; der Aufrufer speichert. v2 behält das bei, `write_back` optional (6.4, D11). |
| F3 ZIM-Umfang | Zum Start nur deutsche Wikipedia (ca. 13–14 GB) und Klexikon (ca. 130 MB); weitere Archive abonnierbar. | Profil `standard` als Produktionsstandard, `extended` und beliebige Manifest-Einträge zuschaltbar; Volume 32 GB (4.1, 10, D9). |
| F4 Modus | Standard ohne LLM; schneller Hybridmodus mit wenig LLM; gute Qualität mit LLM. | Drei Modi `rule-based` (Standard), `hybrid-fast`, `hybrid-quality` (4.7, 7, D10), seit D33 zwei Schalter `extraction` und `generation`. Provider und Modell bleiben Konfiguration, Vorschlag in Abschnitt 7. |
| F5 Facetten | Idee war, später gezielt Absätze zu parsen (z. B. zum Bundesland eines Lehrplans); in Teil 1 nicht kritisch. | Marker je Absatz in Teil 2 verbindlich; Facetten in Teil 1 Best Effort mit `FACETS_LEVEL=minimal`; sichtbare Notation abschaltbar (4.6, 5.4, D13). |
| F6 Lizenz | CC BY-SA ist ok. | Attribution im Frontmatter und Baustein 12; die MEM-Daten sind seit D58 freigegeben (13.1). |
| F7 Goldstandard | Begriff unklar; selbst entscheiden; Themen über Schulfächer streuen. | Erklärung in 4.5; zehn Themen quer über Physik, Biologie, Chemie, Mathematik, Deutsch, Geschichte, Geographie, Politik, Informatik, Musik; Erstellung durch das Entwicklungsteam (D17). |
| F8 Alt-Funktionen | Erhalten und verbessern, da Bedarf unbekannt. | Keine Deprecation; Linker offline über ZIM, QA mit regelbasiertem Rückfall, Synonyme über ZIM, Übersetzung per LLM (8.1, D14). Phase 6 um einen Tag verlängert. Nachtrag 2026-09-23: mit Umbau U1 aufgehoben (D14). |
| F9 Sprache | Nur deutsche Kompendien. | Englisch gestrichen; der Sprachparameter bleibt im Schema für später (D15). |
| F10 Themen wie „Optik in Klasse 7" | Auf „Optik" normalisieren; Kompendien sind bildungsbereichsübergreifend und bilden Weltwissen ab. | Normalisierungsschritt vor der Titelauflösung; Stufen- und Fachzusätze werden Kontext, nie Filter (4.2, D12). |

**Nachträge von Jan (2026-09-17):** Plattenplatz 40 GB (D18); b-api mit Provider `openai` und
`gpt-5.6-luna` vorkonfigurieren, Provider und Modell konfigurierbar halten (D19).

**Noch offen:** Zielumgebung (Compose oder Kubernetes); Bestätigung der Modell-ID zum
Deploymentzeitpunkt; Identifikation der tatsächlichen Konsumenten über die Zugriffslogs der alten
API.

---

## 14. Entscheidungen (ADR-Kurzform)

- **D1 Neubau statt Überarbeitung**, Kern aus `kompendium-test`, Vertrag aus `alterCode`.
- **D2 Kiwix-ZIM statt Wikipedia-Live-API**; Wikipedia, Klexikon, Wikibooks, Wikiversity über ein
  Abo-Manifest, Updates im Sidecar, atomarer Wechsel.
- **D3 Regelmodus als Standard, LLM optional** über b-api mit Budget und Rückfall.
- **D4 Template-gesteuerte Bausteine**, `sc26` nach Spezifikation als Standard, Facetten
  deklarativ, Einmaligkeitsregeln als Lint, Teil-Regeneration mit Statusmarkern.
- **D5 Lehrplanbezüge offline-first** aus einem MEM-Harvest; Live-SPARQL nur ausdrücklich.
- **D6 ZIM auf Volume, Modelle im Image**, kein Download zur Laufzeit.
- **D7 Python 3.13 mit uv**, Ruff und mypy strict wie bisher; Extras `ml` und `dev`.
- **D8 Matcher-Entscheidung erst nach Evaluation** (Phase 2 ist Gate).
- **D9 Start-Archive: deutsche Wikipedia (`wikipedia_de_all_nopic`) und Klexikon**; weitere
  Kiwix-Archive nur über das Abo-Manifest.
- **D10 Drei Modi:** `rule-based` (Standard, 0 LLM), `hybrid-fast` (2–3 Aufrufe),
  `hybrid-quality` (alle Inhaltsbausteine per LLM; Quellen und Marker deterministisch). Abgelöst durch D33.
- **D11 Kein Rückschreiben durch den Dienst**; der Aufrufer speichert wie bisher, `write_back`
  optional.
- **D12 Eingabe per Thema oder Sammlungs-nodeId** mit Themen-Normalisierung („Optik in Klasse 7"
  → „Optik"); Stufen- und Fachzusätze nur als Kontext, Kompendien bleiben
  bildungsbereichsübergreifend.
- **D13 Facetten:** Marker je Absatz in Teil 2 verbindlich; Teil 1 Best Effort mit
  `FACETS_LEVEL=minimal`, sichtbare Notation abschaltbar.
- **D14 Alt-Funktionen erhalten und verbessern** (Linker, QA, Synonyme, Übersetzung), keine
  Deprecation. Aufgehoben durch Umbau U1 (2026-09-20, Fassung v20): Linker und Synonyme gehen in
  `POST /api/v2/entities` auf, QA in `POST /api/v2/qa`, Übersetzung und Split entfallen (docs/umbau.md).
- **D15 Nur Deutsch** in dieser Ausbaustufe.
- **D16 Aktualisierungsrhythmus:** Lehrpläne wöchentlich prüfen, Vollabzug bei Änderung oder
  monatlich; ZIM-Katalog monatlich; nichts davon zur Inferenzzeit.
- **D17 Goldstandard** durch das Entwicklungsteam, zehn Themen über zehn Schulfächer.
- **D18 Volume 40 GB** für das ZIM-Verzeichnis.
- **D19 b-api vorkonfiguriert mit Provider `openai` und Modell `gpt-5.6-luna`**; Provider, Modell
  und Basis-URL bleiben Konfiguration, Wechsel auf `academiccloud` ohne Codeänderung.

---

- **D20 (2026-09-17)** Model2Vec `JanSchachtschabel/m2v-gte-256-edu` ist Teil des Matchers und wird zur
  Bauzeit ins `base`-Image gelegt (kein Hub-Zugriff zur Laufzeit). Begründung: macro-F1 0,43 statt 0,39, Bildung
  0,59 statt 0,38, Kosten 4 s je zehn Themen bei gecachtem Modell.
- **D21 (2026-09-17)** Das Phase-2-Gate (macro-F1 ≥ 0,70) ist nicht erreicht; der Regelmodus geht trotzdem in
  Produktion, weil die großen Bausteine tragen und kleine Bausteine ehrlich leer bleiben. Zweifelsfälle bekommt
  der budgetierte LLM-Router in Phase 5 (seit D33 die optionale LLM-Extraktion); das Extra `ml` (torch, Cross-Encoder) bleibt draußen.
- **D22 (2026-09-17)** Kein SPARQL zur Inferenzzeit, auch nicht als Rückfall: `LEHRPLAN_LIVE_FALLBACK` entfällt,
  ohne Cache trägt Teil 2 einen Hinweistext. Begründung: ein Themenabruf ohne Fachfilter bräuchte Hunderte
  Anfragen je Kompendium, und die Abdeckungsfrage ist mit dem Harvest beantwortet. Ebenso: Closure-Abfragen über Virtuosos transitive Option mit `t_distinct` und `t_max`
  (`MAX_TREE_DEPTH`), nie über `+`/`*` (Speicherabbruch an materialisierten Closures) und nicht über gebundene
  Pfadlängen (vollständig nur bei materialisierter Closure, ab Länge 9 Minuten statt Sekunden); der Harvest warnt,
  wenn ein Baum die Grenze erreicht.
- **D23 (2026-09-17, Jan)** Kompendialtexte dürfen lang sein: Teil 2 enthält alle relevanten Lehrplanelemente
  zum Thema, ohne Längenbudget (Kappung nur optional per `LEHRPLAN_MAX_GROUPS_PER_LAND`). Jeder Block trägt
  Bundesland und Lehrplan-IRI im öffnenden Marker und endet mit `<!-- /f -->`, damit er sich später herausparsen
  lässt. Gemessen: Optik rund 28.000 Zeichen, Photosynthese rund 30.000.
- **D24 (2026-09-17)** Wissens-Sammlung: Nur CC0, PDM, CC BY und CC BY-SA werden wörtlich übernommen
  (`COPYRIGHT_FREE` ist nicht nachnutzbar). Materialabsätze gelten als Beleg für die Bausteine, die
  `wlo_material` in `source_preference` führen (Bildung, Praxis): Score 0,5 plus halbe Rankerstärke. Ohne diese
  Regel lieferte die Sammlung Optik trotz sechs Materialquellen keinen einzigen Beleg, weil Wikipedia-Absätze
  höher rangieren. Das Repository wird zur Inferenzzeit gelesen (Cache 1 h / 7 Tage), ein Ausfall bricht nur
  ab, wenn das Thema von der Sammlung abhängt; sonst trägt Teil 3 einen Hinweis.
- **D25 (2026-09-17, Jan)** Standardmodell ist `gpt-5.6-luna` mit `verbosity=low` und `reasoning_effort=low`;
  beides ist Konfiguration (`LLM_VERBOSITY`, `LLM_REASONING_EFFORT`).
- **D26 (2026-09-18)** „Belegt“ heißt im Hybridmodus: gültige Belegnummer und lexikalische Deckung von mindestens
  20 % der Inhaltswort-Stämme im zitierten Absatz; alles andere wird verworfen und gezählt. Begründung: In der
  ersten Messung trugen Schlussfolgerungen des Modells eine Belegnummer, ohne im Beleg zu stehen (Deckung 0,00
  bis 0,17). Das Frontmatter nennt den tatsächlich verwendeten Modus; ein Hybridwunsch ohne LLM-Beitrag ist
  `rule-based` mit `mode_requested` (seit D33 `extraction_requested` bzw. `generation_requested`). Leere Antworten des Modells führen zum extraktiven Baustein, nicht zu einem
  leeren. Das Tagesbudget zählte zunächst je API-Prozess; seit D27 liegt der Zähler in `STATE_DIR`.
- **D27 (2026-09-18)** Offene Punkte der Phase 5 geschlossen: gemeinsamer, neustartfester Tageszähler in
  `STATE_DIR/llm_budget.db` (das Image läuft mit zwei Workern); `REQUEST_TIMEOUT_S` als Frist für die LLM-Arbeit
  statt eines harten Abbruchs der ganzen Anfrage, weil der Regelpfad schnell ist und ein extraktiver Baustein
  besser ist als ein Fehler; `LLM_UNSUPPORTED_SENTENCES=mark` als Wahlmöglichkeit, Standard bleibt `drop` (D26);
  HTML-Kommentare aus Modellantworten entfernen, damit keine Antwort Abschnitts- oder Facettenmarker fälscht.
- **D28 (2026-09-18)** Zuordnung nachgeschärft: Vertrauensschwelle 0,65 statt 0,45 und Abschnitts-Glättung 0,5
  (Absätze unter derselben Überschrift stützen sich gegenseitig). Gemessen: auf dem Gold gleich viele richtige
  gedruckte Absätze (66 zu 67) bei einem Drittel weniger falschen (63 zu 43); ein blinder LLM-Richter bestätigt
  das auf vier fremden Themen (klar passend 46 zu 46, falsch 23 zu 14), drei von zwanzig Bausteinen verlieren
  dabei ihren Volltreffer. Begründung: Ein falscher Absatz in einem Baustein schadet mehr als ein ehrlich leerer
  Baustein (D21). Das Band 0,45 bis 0,65 bleibt in den Hybridmodi Sache des LLM-Routers (`DOUBT_FLOOR`; seit D33
  entfallen, die LLM-Extraktion bietet solche Absätze als Kandidaten an);
  die Materialregel (D24) startet an der konfigurierten Schwelle. Verworfen nach Messung: gelernte Zuordnung,
  Schwellen je Baustein, zentrierte Embeddings, Überschriften-Embedding, Füllregel für leere Bausteine. Der
  Vergleich mit der Testapp steht in `eval/README.md`.
- **D29 (2026-09-18)** Der Code liegt auf GitHub (`janschachtschabel/compendius-textgenerator-sc26`, Branch
  `main`) und steht unter Apache-2.0 (LICENSE von Jan, im Paket als `License-Expression` erklärt). Die
  Laufzeitabhängigkeit libzim steht unter GPL-3.0-or-later; ob die Weitergabe des Images daran etwas ändert,
  klärt edu-sharing vor einer Veröffentlichung. Die Historie des alten Dienstes bleibt im GitLab-Repo.
- **D30 (2026-09-18)** Nach dem Audit (`docs/audits/2026-09-18-audit.md`): Das Rate-Limit des alten Dienstes
  (`RATE_LIMIT`, 60 je Minute und Client) gilt wieder, aber nur für die erzeugenden Endpunkte, damit Proben
  nie gedrosselt werden. Der Matching-Vergleich ist ein Admin-Werkzeug. Eine Anmeldung für die öffentlichen
  Endpunkte gibt es nicht; ob der Dienst nur hinter dem WLO-Gateway steht oder eigene Schlüssel braucht, ist
  offen und Jans Entscheidung. Materialien der Wissens-Sammlung nennen Urheber und Lizenzversion so, wie das
  Repository sie führt; fehlt eine Angabe, wird nichts ergänzt.
- **D31 (2026-09-18)** Überwachung über Prometheus. `GET /metrics` liefert Zustandswerte, die bei jedem Abruf
  aus Registry, Cache und Statusdateien gelesen werden (in jedem Worker gleich bis auf `kompendium_llm_available`,
  den Stand des antwortenden Workers; unbekannte Werte fehlen statt 0), und Laufzeitmetriken, die über
  `PROMETHEUS_MULTIPROC_DIR` über alle Worker summiert werden. Labels nur aus festen Mengen. Die Kompendium-Metriken stammen aus dem Audit, der Service kennt Prometheus nicht. Alarmregeln
  mit promtool-Tests in `monitoring/`, Prometheus als Compose-Profil `monitoring`. Optionaler Schutz über
  `METRICS_TOKEN`, weil Budget- und Archivstand intern sind. Nicht Teil des Repos: Alertmanager und Dashboards.
  Neue Abhängigkeit prometheus-client (offizieller Client des Prometheus-Projekts, Apache-2.0/BSD-2).
- **D32 (2026-09-19)** Nach dem Review der Audit-Behebung (Nachtrag 2 in `docs/audits/2026-09-18-audit.md`):
  Proben, Archivprüfung und `/metrics` laufen in vier eigenen Threads je Worker (`app/api/system_threads.py`),
  damit Kompendium-Anfragen, die alle 40 Standard-Threads halten, weder einen Healthcheck noch einen Scrape
  aufhalten. Öffentliche Statusendpunkte fassen den Stand der Sidecars ohne Fehlertexte zusammen; die Texte
  bleiben in den Statusdateien, in `GET /api/v2/zim/progress` (Admin) und im Log. Ein ZIM-Sync hält die
  Sperrdatei `sync.lock` mit Lebenszeichen und Identität, endet bei einer Ausnahme mit `state: error` und wird
  nach einer Stunde wiederholt, ebenso wenn ein Download unterwegs stehen blieb (Netz, volles Volume); Hash- und
  Größenfehler und Archive, die libzim nicht öffnen kann, warten das normale Intervall ab, damit eine kaputte
  Datei nicht stündlich geladen wird. SIGTERM beendet Sync und Harvest sauber. `KompendiumZimSyncHangs` meldet
  einen laufenden Sync, der sechs Stunden nichts schreibt; ein gescheiterter Status-Abschnitt meldet sich über
  `KompendiumStatusIncomplete`, statt seine Alarme verstummen zu lassen.
  `KompendiumLlmUnavailable` stützt sich auf die über alle Worker summierten Kompendium-Zähler. `mode` (seit D33
  `extraction` und `generation`) und `matcher` betreffen nur Teil 1: ohne ihn ist ein Kompendium regelbasiert; Teil 3 allein braucht keinen
  Artikel in den Archiven; ein Auftrag ohne erzeugbaren Teil ist 422 (nur `collection` ohne `collection_id`)
  oder 503 (Teil nicht eingerichtet). Das Image baut auf dem per Digest gepinnten `python:3.13-slim-bookworm`
  (Dependabot schlägt neue Digests vor), uv gibt es nur im Builder, und der Start `python -m app.serve` löscht
  im Metrik-Verzeichnis nur die Dateien von prometheus_client.
- **D33 (2026-09-19)** LLM-Unterstützung als zwei unabhängige Schalter statt drei Modi (Jan): `extraction`
  (`rule-based` Standard, `llm`) entscheidet, wer die Textstellen eines Bausteins auswählt, `generation`
  (`rule-based` Standard, `llm-fast`, `llm`) entscheidet, wer den Baustein schreibt. `llm-fast` und `llm`
  entsprechen dem Schreiben der früheren Modi `hybrid-fast` und `hybrid-quality`. Die LLM-Extraktion wählt
  Sätze per Nummer (Jan: „Sätze wählen“ statt nur zuordnen oder frei zitieren), damit der Wortlaut der Quelle
  bleibt und nichts erfunden werden kann. Der Router für Zweifelsfälle geht darin auf und ist entfernt; `mode`
  entfällt ohne Übergang, weil v2 noch keine Nutzer hat, und eine Anfrage mit `mode` bekommt 422 mit Hinweis,
  statt stillschweigend regelbasiert zu laufen. Die Metrik `kompendium_compendium_requests_total` zählt nur
  noch, ob ein LLM-Schalter verlangt war und ob das LLM beigetragen hat (`llm_requested`, `llm_used`), damit die
  Alarmregeln für beide Schalter eine Bedingung behalten; `KompendiumHybridFallbacks` heißt jetzt
  `KompendiumLlmFallbacks`. Budget je Anfrage 40.000 statt 20.000 (4.7).
- **D34 (2026-09-23)** Zuordnung durch das LLM als wählbare Strategie `matcher=llm` (Jan: integrieren, wenn es
  deutlich besser ist). Im Ablauf des Dienstes am Goldstandard gemessen: macro-F1 0,66 statt 0,43 für `hybrid_light`
  mit Model2Vec auf denselben 603 Absätzen, 125 statt 205 Fehlzuordnungen, rund 240 Tokens je Absatz
  (`docs/entwicklung/03-matching.md`). Standard bleibt `hybrid_light`, weil ein Kompendium mit LLM im Median rund
  39.000 Tokens kostet. Das Modell ordnet jeden Absatz zu, 25 je Aufruf (seit D36 50), mit dem gemessenen Prompt
  `paragraph_assignment` v1; die sc26-Regeln stehen als `assignment_rules` im Template, nicht im Code. Die
  Standard-Strategie läuft vorher und bleibt je Absatz der Rückfall; `MATCHER_DEFAULT=llm` verweigert der Dienst beim
  Start. Bausteine mit LLM-zugeordneten Absätzen tragen `ki-ausgewählt`, der Vorspann die Kennzeichnung „Auswahl
  KI-gestützt“, und `kompendium_compendium_requests_total` zählt `matcher=llm` wie einen LLM-Schalter. Das Template
  sc26 bleibt Version 1, weil sich seine Bausteine nicht geändert haben.
- **D35 (2026-09-23)** Artikelwahl: schärfere Regeln und `article_choice=llm` für die unsicheren Fälle (Jan: die
  Artikelwahl ist wichtig, mehrere Artikel können passen; gpt-5.6-luna bleibt das Modell). Die Regeln nehmen die
  Kontextwörter des Fachs aus `config/subjects.yaml` (`kontext`), werten ein Fachwort im Titel einer Bedeutung
  dreifach, zählen Wortformen eines Fachworts einmal, stellen Personen und Werke hinter die übrigen Bedeutungen,
  wenn die Seite sie nicht zuerst nennt, und lösen Genitivwendungen über das Kompositum („Kreislauf des Wassers“ ->
  Wasserkreislauf) oder nach einem Aspektwort über den Rest auf („Ursachen der Französischen Revolution“). Jede
  Auflösung sagt, wie sie gefunden wurde und ob sie sicher ist (`method`, `confident`). Nur unsichere Auflösungen
  gehen mit `article_choice=llm` an das Modell, mit dem gemessenen Prompt `article_choice` v1. Gemessen an drei
  Goldsätzen in `eval/artikelwahl` (Haupt 59, Validierung 23, zurückgehaltener Test 12): alter Stand 45, 14 und 7
  richtig, die Regeln 55, 22 und 9, mit dem Modell 57, 23 und 11; der Testsatz lief zuerst mit 8 und 9 und ist seit
  zwei danach behobenen Fehlern nicht mehr unabhängig. Das Modell wurde bei 18 von 94 Anfragen gefragt, rund 950
  Tokens je Aufruf. Derselbe Schalter lässt das Modell die Volltexttreffer des Korpus prüfen, mit dem Prompt des
  M8-Richters (`hit_check` v1): Es benotet alle Korpusartikel eines Themas in einem Aufruf, und Volltexttreffer mit 0
  fallen heraus. An den blind vergebenen Noten der 20 Themen aus M1 verwarf es 11 von 16 unpassenden Treffern und
  keinen passenden; die Standard-Strategie druckte danach 10 statt 26 Absätze aus unpassenden Artikeln, 346 statt
  332 aus passenden und verwandten, bei zwei leeren Bausteinen mehr, die zuvor nur Unpassendes trugen. Einfache
  Filter (Themenstamm im Titel oder ersten Satz, Model2Vec-Ähnlichkeit) trennten nicht, und die Treffer allein, ohne
  die übrigen Korpusartikel zum Vergleich, benotete das Modell zu mild (6 von 16). Standard bleibt `rule-based`
  (`LLM_ARTICLE_CHOICE_DEFAULT`), weil jede LLM-Nutzung im Dienst ein Schalter ist; die gewählte Auflösung trägt
  `method: llm` und bleibt als unsicher markiert. In `kompendium_compendium_requests_total` zählt der Schalter nur,
  wo es etwas zu fragen gab (unsichere Auflösung oder Volltexttreffer): als Rückfall gezählt hätte ein sicheres Thema
  ohne Treffer die LLM-Alarme ausgelöst.
- **D36 (2026-09-24)** `matcher=llm` mit 50 Absätzen je Aufruf und 400 Zeichen je Absatz statt 25 und 700. Auf
  denselben 597 Absätzen des Goldstandards gab das macro-F1 0,72 statt 0,66, micro-F1 0,82 statt 0,79 und 113 statt
  127 Fehlzuordnungen, in keinem Baustein schlechter, bei 105.727 statt 144.062 Tokens (−27 %). Ein Lauf; frühere
  Wiederholungen derselben Einstellung streuten um etwa 0,03 macro-F1, ein zweiter unabhängiger Lauf kostet rund
  250.000 Tokens und steht aus. Übernommen, weil `matcher=llm` ohnehin gewählt werden muss und die Einstellung auch
  ohne den Qualitätsgewinn billiger ist. Verworfen: nur die Absätze an das LLM zu geben, bei denen die Policy kein
  sicheres Signal hat (47 % der Absätze, 71.173 Tokens): macro-F1 0,54 und so viele Fehlzuordnungen wie die Regeln,
  weil die Policy auch ihre „sicheren“ Absätze zu 39 % falsch zuordnet. Der Prompt bleibt `paragraph_assignment` v1.
  **Nachtrag 2026-09-24, zweiter Lauf:** Mit gedrehter Reihenfolge der Absätze, also anderen Stapeln und ohne
  Zwischenspeicher der b-api, kam 50 und 400 auf 0,694 und 25 und 700 auf 0,727 (micro-F1 0,820 und 0,826, 113 und
  110 Fehlzuordnungen, 103.368 und 144.758 Tokens). Der Qualitätsgewinn des ersten Laufs war Streuung; die kleinen
  Bausteine springen zwischen Läufen um bis zu 0,4. Es bleibt bei 50 und 400, weil die Einstellung gleich gut ist und
  27 bis 29 % weniger Tokens braucht. Teil 1 dauerte mit `matcher=llm` im Median 12,0 statt 1,2 s (fünf Themen ohne
  Zwischenspeicher). Dabei blieben bei 3 von 5 Themen die letzten Stapel bei der Standard-Strategie: Jeder Stapel
  reserviert vorab rund 13.000 Tokens (verbraucht rund 8.000), und parallele Stapel erschöpfen
  `LLM_MAX_TOKENS_PER_REQUEST=60.000`, bevor die ersten abrechnen. Behoben mit D39: Ein abgewiesener Stapel wartet
  auf die laufenden.
- **D37 (2026-09-24)** `article_choice=llm` ist Vorgabe (`LLM_ARTICLE_CHOICE_DEFAULT=llm`), aber nur wo ein LLM
  konfiguriert ist; ohne LLM wählen die Regeln, und das Audit schweigt, damit ein Dienst ohne b-api nicht in jeder
  Antwort ein fehlendes LLM meldet. Wer `llm` ausdrücklich anfragt, bekommt den Hinweis weiterhin. Grund: gemessen
  besser (D35) und billig. Zeit, gemessen an 30 Themen ohne Zwischenspeicher: Teil 1 im Median 1,7 s länger
  (90. Perzentil 3,4 s), rund 930 Tokens; die Trefferprüfung braucht im Median 1,4 s, eine unsichere Artikelwahl
  zusätzlich 1,0 bis 2,7 s. Die schärferen Regeln kosten gegenüber v2.0.0 keine Zeit (1,35 statt 1,37 s im Median,
  bei warmem Dateicache). `POST /api/v2/knowledge` bekommt denselben Schalter, damit Wissenstexte und Kompendium für
  ein Thema dieselben Artikel nennen. In `/docs` zeigen `matcher`, `article_choice`, `extraction`, `generation` und
  `enrichment` ihre erlaubten Werte mit Erklärung, Güte, Zeit und Kosten; `matcher` bleibt dabei ein String mit
  Werteliste im Schema, damit ein unbekannter Name weiter die deutsche 422 des Dienstes bekommt.
- **D38 (2026-09-24)** `hybrid_light` mit Model2Vec bleibt Standard der Zuordnung (`MATCHER_DEFAULT`), `matcher=llm`
  bleibt je Anfrage wählbar. `llm` ordnet klar besser zu (macro-F1 0,72 und 0,69 in zwei unabhängigen Läufen gegen
  0,43, 113 statt 201 Fehlzuordnungen auf denselben Absätzen), ist aber spürbar langsamer und teurer: Teil 1 im Median
  12,0 statt 1,2 s, die Zuordnung allein 10,8 statt 0,3 s, im Mittel 29.400 Tokens je Kompendium und hochgerechnet
  rund 36.000, wenn das Budget alle Absätze erlaubt; das ist mehr als der ganze alte Dienst (rund 7.900). Keine
  Codeänderung: `MATCHER_DEFAULT=llm` verweigert der Dienst ohnehin, weil die Standard-Strategie der Rückfall von `llm`
  ist. Güte, Zeit und Tokens aller Verfahren stehen in `docs/entwicklung/03-matching.md`, die Zusammenfassungen der
  Messungen in `docs/entwicklung/messung/ergebnisse/`.
- **D39 (2026-09-24)** Ein Aufruf, den das Token-Budget der Anfrage abweist, während andere Aufrufe derselben Anfrage
  laufen, wartet auf deren Abrechnung und versucht es danach erneut, statt sofort auf die Regeln zurückzufallen
  (`RequestBudget.reserve(wait_s)`, `budgeted_chat`). Grund (M13): Jeder Stapel von `matcher=llm` reserviert vorab
  rund 13.000 Tokens (Zeichen / 3 plus Ausgabegrenze samt Denkreserve) und verbraucht rund 8.000; bei 60.000 waren
  nach vier parallelen Stapeln alle Tokens verplant, und 194 von 1.053 Absätzen fielen zurück, obwohl die Themen nur
  32.000 bis 38.000 verbrauchten. Das Warten endet, sobald die Reservierung passt, sobald keine Abrechnung mehr Platz
  schaffen kann (Verbrauch plus Bedarf über der Grenze) oder wenn danach kein Aufruf mehr rechtzeitig starten könnte
  (`Deadline.wait_s`: Restzeit von `REQUEST_TIMEOUT_S` minus 5 s); ohne Frist, etwa in der Auswertung, begrenzen es
  die Timeouts der laufenden Aufrufe. Das Tagesbudget wartet nie: Es gehört allen Anfragen und Workern, und an seinem
  Ende soll ein Aufruf sofort zurückfallen. Keine der beiden Grenzen wird überschritten, weil Prüfen und Reservieren
  unter einer Sperre bleiben, und jede Reservierung wird abgerechnet, auch wenn das Warten die Zeit aufgebraucht hat.
  Das gilt für jeden budgetierten Aufruf, also auch für parallele Entwürfe (`generation=llm`) und Satzauswahlen
  (`extraction=llm`). Verworfen: eine knappere Schätzung, weil 3 Zeichen je Token die sichere Seite ist und selbst
  mit 4 nur fünf von sechs Stapeln Platz hätten; eine feste, am Budget ausgerichtete Parallelität, weil das Warten
  jede Abrechnung sofort nutzt. Gemessen an fünf neuen Themen (M14): 0 statt 151 von 1.005 Absätzen im Rückfall (das
  alte Verfahren nachgerechnet; dieselbe Rechnung ergibt für M13 genau die 194), im Mittel 34.500 Tokens je
  Kompendium, rund 172 je Absatz wie zuvor. Themen ab fünf Stapeln brauchen eine zweite Runde: 22 bis 25 s für die
  Zuordnung statt 15 bis 17 s bei drei Stapeln im selben Lauf, an einem Tag, an dem die b-api langsamer antwortete
  als in M13 (dort 10,8 und 11,7 s bei drei Stapeln). Das Budget muss für `matcher=llm` nicht mehr steigen; ein
  höheres spart großen Themen die zweite Runde und lässt Platz für `extraction=llm` oder `generation=llm` daneben.
- **D40 (2026-09-24)** Vorgabe ist der LLM-freie Modus, auch wo ein LLM konfiguriert ist:
  `LLM_ARTICLE_CHOICE_DEFAULT` wird mit `rule-based` ausgeliefert statt mit `llm` (D37). Die LLM-Stufen soll man
  bewusst einschalten, nicht mit einer konfigurierten b-api stillschweigend bekommen. Die Entscheidungsvorlage
  (`docs/entwicklung/07-entscheidungsvorlage.md`) empfiehlt für den Betrieb die Stufe „ausgewogen“; die Vorgabe
  bleibt vorerst LLM-frei. Wer die LLM-Artikelwahl global will, setzt `LLM_ARTICLE_CHOICE_DEFAULT=llm`; dass eine
  solche Vorgabe ohne LLM schweigt (D37), bleibt.
- **D41 (2026-09-24)** `preset` bündelt die Schalter von Teil 1 zu den drei Stufen der Entscheidungsvorlage:
  `llm-free` (`article_choice` rule-based, `matcher` hybrid_light, `extraction` und `generation` rule-based,
  `enrichment` sources-only), `balanced` (dazu `article_choice` llm) und `best-quality` (dazu `matcher` llm). Ein
  Schalter, den die Anfrage selbst setzt, geht vor; ohne `preset` entscheiden die Einstellungen wie bisher, und die
  sind ausgeliefert die Stufe `llm-free`. Gilt für `POST /api/v2/compendium`, für `POST /api/v2/knowledge` (dort nur
  `article_choice`) und `compendium generate --preset`; `audit.preset` nennt die Stufe. Verworfen: eine Vorgabe
  `PRESET_DEFAULT`, weil sie mit den Vorgaben der Einzelschalter konkurrierte. Keine Stufe schaltet `generation` ein:
  Die Lesbarkeit ist nicht gemessen, das Umformulieren bleibt eine bewusste Zusatzwahl.
- **D42 (2026-09-24)** laya wird nicht eingebaut, weder als Artikelwahl noch als Trefferprüfung. Ohne Nachtraining
  liegt laya-multilingual unter den Regeln (mit ihnen 81 statt 86 von 94) und trennt die Treffer nicht besser als
  Zufall (M16). Die Werte stehen in der Entwicklungsdoku nur zum Vergleich. Wiedervorlage erst mit einem Modell, das
  auf unsere Entscheidungen nachtrainiert ist und am selben Gold mindestens die Regeln schlägt; auch dann kostet es
  1,7 GB je Worker und rund 0,5 s je Entscheidung.
- **D43 (2026-09-24)** `POST /api/v2/entities` nennt zu jedem verknüpften Wikipedia-Artikel seine Kennungen, nur aus
  lokalen Daten, ohne Live-Abfrage: GND, Art des Datensatzes und VIAF aus dem Normdaten-Block, den der Kiwix-Dump
  behält (M18: 503 von 679 Artikeln, 30 von 30 geprüften Nummern passend); die Wikidata-Nummer aus einem SQLite-Index
  (`STATE_DIR/wikidata.db`), den `compendium wikidata build` aus den Dewiki-Dumps `page_props` und `page` baut
  (3,2 Mio. Titel, 107 MB, fünf bis acht Minuten; 674 von 679); die DBpedia-URI aus dem Titel, als konstruiert
  beschrieben. Alles zusammen unter `same_as` als URIs. Ohne Index fehlt nur die Wikidata-Nummer, `/health` meldet
  ihn unter `entities.wikidata`. Verworfen: Live-Abfragen (lobid-gnd, Entity Facts, Wikidata-API; widersprechen
  dem Betrieb ohne Netz), `wikimapper` (seit 2023 ohne Release, eigener Import sind rund 150 Zeilen),
  `spacy-entity-linker` (englischlastige Wissensbasis, 1,3 GB) und eine GND-Erkennung direkt aus den DNB-Dumps
  (Personen über den Namen nicht sicher; erst mit eigenem Gold). Weiterleitungen zählen, wenn Wikidata ihnen ein
  eigenes Objekt gibt: Das ZIM führt sie als eigene Seiten (*Nenner* → *Bruchrechnung#Nenner*, Q3044574). Ohne eigenes
  Objekt bleiben sie ohne Nummer (5 von 679); die Nummer des Zielartikels benennt einen anderen Begriff. Korrigiert
  nach dem Review; die erste Fassung ließ Weiterleitungen aus und hielt die Fehlstellen für Umbenennungen.
- **D44 (2026-09-24)** Vorgabemodell ist `gpt-6-luna` statt `gpt-5.6-luna` (`B_API_MODEL`). M19: gleiche Güte bei
  Artikelwahl (90 statt 91 von 94), Trefferprüfung (10 statt 11 von 16 unpassenden verworfen, kein passender) und
  LLM-Zuordner (macro-F1 0,703, zwischen 0,694 und 0,720), Tokens gleich bis 12 % höher, zum halben Preis je Token,
  bei fast doppelt so vielen Ausgabetokens; dafür je Aufruf ein Viertel bis drei Viertel länger (zwei abgelegte
  Läufe). Gemessen an der Staging-b-api; ob die Produktiv-b-api das Modell führt, ließ sich mit dem Schlüssel der
  Entwicklung nicht fragen. Der Client zählt `gpt-6` zu den Reasoning-Modellen
  (`max_completion_tokens`, `reasoning_effort`, keine Temperatur); ohne das antwortete die b-api mit HTTP 400. Wer die
  kürzeren Zeiten braucht, setzt `B_API_MODEL=gpt-5.6-luna`. `gpt-4.1-mini` wird nicht mehr verwendet.
- **D45 (2026-09-24)** Ein Knoten eines edu-sharing-Repositorys ist ein eigener Eingang: `node_id` und `repository` bei
  `POST /api/v2/compendium`, `/knowledge`, `/qa` und `/entities`, dazu `GET /api/v2/nodes/{node_id}` als Vorschau.
  Gelesen wird `/node/v1/nodes/-home-/{id}/metadata` (Titel, Beschreibung, Schlagwörter, Fach, Bildungsstufe), für
  Materialien wie für Sammlungen, gecacht wie Sammlungen. Der Titel wird zum Thema. Fächer und Stufen sind
  Mehrfachfelder, jeder Wert zählt gleich (Jan, 2026-09-24): Artikelwahl, LLM-Prompt und Teil 2 nehmen alle Fächer;
  Stufen und Schlagwörter werden Kontextwörter der Auflösung; ein `topic` oder ein Fach, das der Titel nennt, geht vor.
  Eine Ableitung (`derive_topic`) gilt für Kompendium, Wissen und Vorschau. Kontextwörter zählen an einer
  Begriffsklärung nur, wenn die Fächer keine eigenen Wörter haben, und die LLM-Artikelwahl sieht sie nicht; mit
  Fachwörtern lenken Stufen und Schlagwörter die Wahl also noch nicht. `repository` ist Eingabe des Aufrufers und damit
  ein Ziel serverseitiger Anfragen: nur https, nur Hosts aus `EDU_SHARING_REPOSITORIES` (Standard WLO-Staging und
  -Produktion) und der konfigurierte, keine Zugangsdaten, kein Port, als Pfad nur die REST-Wurzel; eine Adresse, die
  sich nicht zerlegen lässt, ist ebenso 422. Knoten werden aus jedem Repository ohne Zugangsdaten gelesen, auch aus dem
  konfigurierten: Die Endpunkte haben keine Anmeldung und geben nur Öffentliches weiter (bis D112; seither liest der
  Dienst das konfigurierte mit dessen Konto, wenn es eins hat); ein nicht öffentlicher Knoten (403) gilt als nicht
  gefunden (Review-Korrektur). `/entities` nimmt `text` oder `node_id`, nicht beides. Gemessen an echten Staging-Knoten:
  Sammlungstitel lösen auf („Optik“), Materialtitel nennen oft ihr Format und nicht („Stationsarbeit zur Optik“) oder
  falsch („Unterrichtsreihe zum Licht“ endete bei einem Lied); die Stationsarbeit trägt Biologie und Physik. Gemessen an
  40 echten WLO-Materialien (M21, Gold `eval/materialwahl`): der Titel trifft 7 von 38 Hauptartikeln, die Entitäten aus
  Titel und Beschreibung 16, ein LLM, das den Artikel aus Titel, Beschreibung und Schlagwörtern nennt, 34 (rund 470
  Tokens, 2,8 s). Offen, welcher Weg eingebaut wird; M21 empfiehlt das LLM, wo eines bereitsteht, sonst die Entitäten.
  Bis zum Kompendium gemessen (M23, 31 Materialien mit klarem Thema; brauchbar heißt, mindestens die Hälfte der
  gedruckten Absätze passt): Titel 5, `balanced` 10, Thema vom LLM 17, Begriff 18, die Entitäten des alten Linkers als
  Korpus 11, die lokalen als Korpus 5; als Hauptartikel allein träfen die lokalen 14. F1 des Hauptartikels: Titel 0,20,
  Thema vom LLM 0,97, Begriff 0,94; bei gleichem Hauptartikel druckt der Knoten dieselben Absätze wie der Begriff. Auch
  zu Materialien ohne Thema entsteht heute ein Kompendium. Ohne LLM findet auch ein statisches Embedding den Artikel
  nicht (M24: Suche mit dem Modell des Dienstes über alle 5,35 Mio. Archiveinträge, F1 höchstens 0,03); die Verlinkung
  mit dem Hauptartikel des LLM-Themas filtert die Entitäten des alten Linkers (zusammen Recall 0,89 statt 0,67 bei
  gleichem F1).
- **D46 (2026-09-24)** Entitäten: Ein Genitiv nennt seinen Artikel über die Grundform (`title_candidates` in
  `app/knowledge/recognise.py`). Nach einem Genitivartikel (*des*, *eines* …, ein Wort dazwischen) kommt die Grundform
  zuerst, sonst erst, wenn die wörtliche Form kein Titel ist; „-es“ vor „-s“ (*Reiches* → *Reich*). Ohne Artikel
  bleiben ein Wort am Satzanfang vor einem kleingeschriebenen Wort und Adverbien auf „-s“ wörtlich. Die Erwähnung
  behält ihren Text, der Titel steht getrennt (`Mention.title`); Namen des Modells versuchen die Grundform nach dem
  Text. M20 an den 20 Texten von M18: 30 neue Verknüpfungen, keine falsch, beide Genitivfehler von M18 behoben;
  Homonyme ohne Genitiv bleiben offen.
- **D47 (2026-09-25)** Der Artikel eines Materials (Jan, 2026-09-25: nach M21 bis M24 einbauen, dann messen). Für ein
  Material ohne `topic` ist der Titel nicht mehr das Thema, sondern der Anfang der Suche
  (`app/knowledge/main_article.py`, eine Stelle für Kompendium, `/knowledge` und die Vorschau). Ohne LLM nehmen die
  Regeln den Artikel des Titels, wenn die Begriffe aus Titel und Beschreibung ihn auch nennen, sonst den ersten Begriff,
  wenn der Titel ihn nennt, sonst keinen: 404, der nach einem `topic` fragt (`app/knowledge/node_article.py`; die
  Begriffe gewichtet wie M21: Titel 3, Beschreibung 1, Schlagwort 2 dazu, Formatwörter nie). Mit `article_choice llm`
  nennt das LLM den Artikel mit dem Prompt von M21 wortgleich (`node_topic`); "" heißt kein fachliches Thema, eine
  unbrauchbare Antwort überlässt es den Regeln. Ein genannter Titel zählt wie in der Artikelwahl nur, wenn das Archiv
  ihn hat (Weiterleitung eingeschlossen, eine Begriffsklärung entscheidet das Fach); Titelvorschläge und Volltexttreffer
  zählen nicht. Kommen `topic` und `node_id` zusammen (Jan: „beides als Wissen kombinieren“), führt das Thema; der
  Artikel des Materials kommt als eigene Quelle `node` dazu, wenn er mit dem Hauptartikel verlinkt ist (ohne
  Themenfilter auf seine Absätze, nicht in der Trefferprüfung, Priorität wie Materialien). Mit `article_choice llm` hört
  eine Frage Thema und Material zusammen (`node_topic_with_topic`) und nennt beide Artikel; das LLM darf das Thema
  überstimmen (Jan). Sammlungen behalten ihren Titel als Thema. `audit.node_article`, `/knowledge` und die Vorschau
  sagen, wie der Artikel gefunden wurde; die Tokens zählen in `audit.llm_tokens`. `/qa` übernimmt mit der Stufe `llm`
  die Bildungsstufen des Knotens, wenn keine gesendet sind, und fragt bevorzugt nach Titel und Schlagwörtern (`qa_pairs`
  v3; Jan: Stufen und Schlagwörter nachnutzen); `/qa` und `/knowledge` nehmen `subject`, `/qa` auch `preset` und
  `article_choice`. Gemessen (M25) an den Materialien mit klarem Thema, 31 von 40 aus M21 und 30 von 40 neuen, vor dem
  Lauf beschriftet: Regeln F1 0,56 und 0,63 (der Titel 0,20 und 0,00), LLM 0,98 und 0,88 bei rund 310 bis 340 Tokens und
  1,8 bis 2,0 s, Begriff mit Material über das LLM 1,00 und 0,87 (Begriff allein 0,94 und 0,83). Die zweite Stichprobe
  deckte zwei Fehler auf, die behoben sind: Ein exakter Titel ging an eine Bedeutung seiner Begriffsklärung, die das
  Fach nur im Text erwähnte (*Kreis* mit Mathematik → *Soziale Gruppe*); das tut sie nur noch, wenn die Bedeutung das
  Fach im Titel trägt (*Baum (Datenstruktur)*). Und genannte Namen fanden über die Volltextsuche Zufallsartikel.
- **D48 (2026-09-25)** Nebenartikel des Korpus (M24, M25). Volltexttreffer ohne Link zum oder vom Hauptartikel fallen in
  allen Stufen weg (`LinkedTo`: beide Richtungen, Weiterleitungen aufgelöst; ihre Plätze bleiben leer, wie gemessen).
  Die Trefferprüfung von `article_choice=llm` benotet weiter den ganzen Korpus und verwirft jetzt Volltexttreffer und
  verlinkte Unterartikel mit Note 0 (`CHECKED_ORIGINS`). An den 20 Themen des Begriffs-Golds druckte der Standard 12
  statt 25 Absätze aus unpassenden Artikeln ohne LLM und 5 statt 17 mit `balanced`, bei 263 und 264 statt 252 aus
  passenden und 118 und 117 statt 122 gefüllten Bausteinen; das LLM benotete keinen passenden oder verwandten Artikel
  mit 0, erkannte als Prüfer aber nur 7 der 14 unpassenden Treffer (gpt-5.6-luna in M10: 11 von 16). Die Prüfung läuft
  nun bei jedem Thema mit Nebenartikeln (20 statt 15 von 20); `balanced` kostet auf 30 neuen Themen im Median 935 Tokens
  und 2,0 s mehr als die Regeln (M13 mit gpt-5.6-luna: 930 und 1,7 s). Die Verlinkung kostet je Thema bis 0,5 s, bei
  sehr großen Artikeln mehr (*Deutschland*: 0,74 s); ein Zwischenspeicher der aufgelösten Links wäre der nächste
  Schritt.
- **D49 (2026-09-25)** Was eine Anfrage nicht versteht, ist eine 422, keine stille Übergehung (Durchsicht vom
  25.09.2026, Entscheidungsvorlage Punkt 8; Jan: „gemäß Empfehlung fortfahren“). Alle JSON-Anfragen verbieten unbekannte
  Felder. Ein `subject` außerhalb von `config/subjects.yaml` ist eine 422, die die 37 bekannten Fächer nennt
  (`SubjectCatalog.check`, vor jedem Lesen); die Fächer eines Knotens oder einer Sammlung prüft der Dienst nicht, dort
  zählt ein unbekanntes für nichts. `regenerate_sections` braucht `existing_markdown` und Namen, die das Template hat;
  die 422 nennt dessen Bausteine als `id (Schlüssel)`. `/qa` nimmt `text` nur allein und `subject`, `preset` und
  `article_choice` nur mit `topic` oder `node_id`. `knowledge_collection_id` braucht `world` in `parts`; eine unbekannte
  ist ein 404 wie eine unbekannte `collection_id`, geprüft an ihren Metadaten vor jedem LLM-Aufruf. Ein scheiterndes
  Repository bleibt im Audit und wird nicht ein zweites Mal gefragt. `/qa` mit der Stufe `llm` teilt ein Token- und ein
  Zeitbudget über Teil 1 und die Paare (vorher je eines, also bis zum Doppelten), und `note` nennt den Grund, wenn der
  Aufruf entfällt. Die CLI nimmt `--node-id` und `--repository`. Zurückgestellt: `/matching/compare` mit
  LLM-Artikelwahl, bis entschieden ist, ob Stufen die Einzelschalter ersetzen.
- **D50 (2026-09-25)** `POST /api/v2/matching/compare` entfällt (Jan: kann raus, wenn wir ihn nach den letzten Vorgaben
  nicht mehr produktiv brauchen, aber erst, wenn er für die Entwicklung nicht mehr gebraucht wird). Kein Messskript von
  M1 bis M25 rief ihn; `compendium eval` bewertet die Strategien auf dem Gold mit derselben Funktion `compare_topic`,
  die bleibt. Mit dem Endpunkt gehen der Admin-Router des Matchings, `CompareRequest` und die Übereinstimmung der
  Strategien untereinander, die nur er ausgab (entfernt nach der Durchsicht am selben Tag, mit `find_gold`);
  `GET /api/v2/matching/strategies` bleibt, bis die Profile entscheiden, welche Strategien es noch gibt.
- **D51 (2026-09-25)** Ein `subject` wird gegen die beiden Fachvokabulare geprüft, die edu-sharing in `ccm:taxonid`
  nutzt, nicht mehr gegen die 37 Fächer von `config/subjects.yaml` (Jan: die 422 für gültige Fächer war ein Fehler). Die
  Schulfächer (70) und die Hochschulfächer der Destatis-Systematik (344 in drei Ebenen) liegen als Schnappschüsse in
  `config/vocabs` (Stand 25.09.2026, Quelle und Auffrischen in der README dort); angenommen werden URI, Kennung,
  deutsches Label und Alternativlabel, die 422 nennt die Schulfächer. Lehrplan- und Kontextwörter haben weiter nur die
  37; ein anderes Fach zählt mit seinem Label (für das LLM der Artikelwahl) und lässt Teil 2 in allen Fächern suchen.
  Knoten und Sammlungen lesen ihre Fächer aus `ccm:taxonid` (Schul- und Hochschulfächer, Label in
  `ccm:taxonid_DISPLAYNAME`) und `ccm:oeh_taxonid_university` (nur Hochschulfächer); in einer Stichprobe von 13 lesbaren
  Hochschulmaterialien der Staging wiederholte das zweite Feld nur Fächer des ersten. Für eine Beurteilung durch das LLM
  taugt die Hochschulsystematik mit 344 Begriffen schlecht (Jan).
- **D53 (2026-09-25)** Profile statt Einzelvorgaben (Jan). Vier Profile (`preset`) wählen die Verfahren: `llm-free`,
  `balanced` (das LLM findet den Artikel), `best-quality` (es ordnet auch die Absätze zu) und neu
  `best-quality-generated` (dazu schreibt es jeden Baustein und darf eigenes Wissen ergänzen, gekennzeichnet als
  Evidenzgrad=Modellwissen; `extraction` bleibt regelbasiert, am Goldstandard ohne Gewinn). Ohne `preset` gilt
  `PRESET_DEFAULT`, ausgeliefert `balanced` (hebt D40 auf). Es ersetzt `MATCHER_DEFAULT`, `LLM_ARTICLE_CHOICE_DEFAULT`,
  `LLM_EXTRACTION_DEFAULT`, `LLM_GENERATION_DEFAULT` und `LLM_ENRICHMENT_DEFAULT`; damit entfällt der Einwand von D41
  gegen eine Profilvorgabe, und der Start nennt die alten Namen als veraltet. Ein Schalter der Anfrage geht dem Profil
  vor. Was ein LLM braucht, braucht ein konfiguriertes (`LLM_ENABLED`, `B_API_KEY`): sonst antworten `/compendium`,
  `/knowledge` und `/qa` mit 503 und nennen die Schalter, die CLI bricht ab (Jan: kein stiller Rückfall; hebt D37 auf).
  Ist die b-api nur gerade nicht erreichbar, laufen die Regeln wie bisher, und `audit.llm` sagt warum. `enrichment`
  allein braucht kein LLM, es wirkt nur mit `generation`. `audit.preset` nennt das wirksame Profil. Lokale Strategie der
  Profile und Rückfall von `matcher=llm` ist `hybrid_light`. Wie QA und Lehrplanzuordnung den Profilen folgen und was
  jedes Profil misst, halten die folgenden Einträge fest.
- **D54 (2026-09-25)** `/qa` wählt das Verfahren der Paare nach dem Profil, wenn die Anfrage kein `method` nennt:
  `llm-free` nimmt `parse-based` (ohne Modell und Netz, rund 4 ms je Satz, 26 von 33 Paaren mangelfrei am 2026-09-22),
  jedes Profil mit LLM nimmt `llm` (Jan: kostenfrei und schnell gegenüber KI mit besserer Qualität). `preset` geht
  deshalb auch mit einem `text` allein; `subject` und `article_choice` bleiben an `topic` oder `node_id` gebunden. `llm`
  ohne konfiguriertes LLM ist ein 503, bei einer gerade nicht erreichbaren b-api fällt die Stufe wie bisher auf die
  Vorlagen zurück. `rule-based` und `models` bleiben als Einzelschalter wählbar.
- **D55 (2026-09-25)** `/qa` nach Jans Prüfung der Stufen (Standard zu einseitig, fast nur Jahresfragen; `count` nicht
  eingehalten; `models` die beste Stufe ohne großes LLM). Teil 1 eines Themas entsteht immer ohne LLM (Jan: „über das
  non-llm Verfahren“), das Profil wählt nur das Verfahren der Paare: `llm-free` die Regeln, `balanced` die zwei kleinen
  Modelle, `best-quality` und `best-quality-generated` das LLM. Den Artikel eines Material-Knotens wählt in den Profilen
  mit LLM weiter das LLM, weil die Regeln ihn nur in etwa jedem zweiten Fall finden (D47). `rule-based` fragt neu aus
  dem spaCy-Parse (`app/synthesis/qa_rules.py`, `qa_questions.py`, `qa_clause.py`, `qa_words.py`): Zeit, Ort, Person,
  Sache, Präpositionalobjekt, Anzahl, Grund und Definition, dazu Glossar und Akteure des Kompendiums; die Arten wechseln
  sich ab, jeder Satz kommt einmal dran, bevor einer zweimal gefragt wird, Glossar-Nachbarn und Akteure füllen nur auf.
  Die Antwort bleibt der ganze Satz. `count` bleibt eine Obergrenze, aber `note` nennt jetzt, wie viele Paare der Text
  hergab. `parse-based` bleibt vorerst wählbar; welche Stufen bleiben, entscheidet Jan nach der Messung (M30).
  M30 (sechs Themen, je 20 Paare verlangt, zwei blinde Gutachter): Die Regeln liefern 96 von 120 Paaren in 0,3 s je
  Text und fragen zu 9 statt 82 % nach einer Zeit, 48 Paare sind bei beiden mangelfrei; die Modelle liefern 120 in
  rund 25 s, 25 mangelfrei; das LLM 120 mit rund 2.400 Tokens, 99 mangelfrei; `parse-based` 44, 16 mangelfrei.
  `balanced` hat damit die schwächste Stufe; die Entscheidungsvorlage legt die Frage Jan vor.
- **D56 (2026-09-26)** Modellwissen sichtbar und nur als Sachaussage (Jan: sichtbare Kennzeichnung, „falls dies möglich
  ist ja“; Schärfung des Prompts freigegeben). Ein Satz mit Modellwissen endet im Text sichtbar mit `[Modellwissen]`
  (seit D76 nur mit `model_knowledge_label`),
  innerhalb des Blocks `<!-- f: Evidenzgrad=Modellwissen -->` … `<!-- /f -->`, damit wer die Blöcke liest Satz und
  Kennzeichen zusammen bekommt; der Hinweis im Frontmatter nennt den Zusatz, und `without_markers` (etwa für `/qa`)
  nimmt ihn wie die Belegnummern heraus. Eine Schlussfolgerung (`LLM_UNSUPPORTED_SENTENCES=mark`) bleibt unsichtbar
  gekennzeichnet; danach war nicht gefragt. Der Prompt `section_enrichment` v2 verlangt eine konkrete, überprüfbare
  Sachaussage, die in den Belegen fehlt, und verbietet Sätze über Text, Baustein, Kompendium, Unterricht oder
  Lehrkräfte, Transfer-, Bedeutungs- und Bewertungsfloskeln sowie Zusammenfassungen; fällt dem Modell keine Sachaussage
  ein, ergänzt es nichts. M31 (die sechs Themen von M27, zwei blinde Gutachter): 50 statt 82 Sätze Modellwissen,
  davon 13 statt 50 Füllsätze und 32 statt 27 fachliche Sätze, keiner falsch (vorher zwei); Lesbarkeit gleich, in 8
  von 12 Urteilen vorgezogen, rund 3 % mehr Tokens. Die übrigen Füllsätze sind rhetorische Fragen, Zuordnungen zu
  Fachgebieten und Allgemeinplätze über Berufe; Fragen verbietet der Prompt noch nicht.
- **D57 (2026-09-26)** QA-Verfahren je Profil und Bereinigung (Jan nach M30: die Regeln für `llm-free`; der Standard
  soll schnell und ressourcenschonend fragen; was kein Profil braucht, kommt aus Code und Container). `llm-free` und
  `balanced` fragen mit den Regeln, `best-quality` und `best-quality-generated` mit dem LLM. Entfernt sind die Stufe
  `models`, in M30 die schwächste und langsamste (25 von 120 Paaren mangelfrei, rund 25 s je Text, 1,3 GB je
  Worker), und `parse-based` (16 von 44). `method` kennt nur noch `rule-based` und `llm`, die alten Werte sind eine
  422. Mit ihnen gehen `QG_MODEL_PATH` und `QA_MODEL_PATH` (der Start nennt sie, wenn sie noch gesetzt sind), die
  Komponente `qa_models` in `/health`, torch, transformers und die beiden Modelle im Image. Die vier Fragevorlagen
  bleiben nur als Rückfall, wenn das spaCy-Modell fehlt. Gemessen am 2026-09-26 auf dem Entwicklungsrechner: das
  Image 1,1 statt 2,74 GB, ein Worker im Ruhezustand 1.407 statt 1.559 MiB, beide Worker nach 34 statt 54 s bereit.
- **D58 (2026-09-26)** Lehrplanbezüge je Profil (Jan nimmt den Vorschlag an; er gibt die MEM-Daten ohne
  Einschränkung frei, die FWU stellt den Zugang offen bereit: github.com/FWU-DE/mem-mcp, Code unter Unlicense; eine
  Lizenz der Daten nennt das Repository nicht, Grundlage ist Jans Freigabe). Alle Profile: die schärferen
  Stichwortregeln aus M22 (A, `f5d8297`) und B - ein Element, das nur seine Überschrift zum Thema macht, steht nicht
  einzeln, sondern als Zahl mit Link bei seinem Bereich. `best-quality` und `best-quality-generated`: neuer Schalter
  `curriculum_check=llm`; das LLM bewertet jedes Element mit Bereich und Lehrplan nach den Noten von M22 (2 passt,
  1 berührt, 0 passt nicht), eine 0 fällt heraus, ein Überschriften-Treffer mit 2 steht einzeln; Stapel zu 60
  parallel auf Budget und Frist der Anfrage, ein gescheiterter Stapel behält die Regeln, `audit.llm.curriculum_check`
  sagt was und warum; ohne konfiguriertes LLM ein 503 (D53). Herkunft je Schnipsel (Jan): Jeder Block nennt in
  seiner sichtbaren Zeile Lehrplan mit Link, Land, Bildungsstufe, Schulart und Klasse, sein Marker dazu den
  Lehrplantitel; die JSON-Einträge tragen dieselben Angaben und `matched_in` und `note`. D1 (Model2Vec) nicht gebaut.
  M32 (20 Themen von M22): B 70 bis 81 % passend statt 62 bis 67 %, 5 bis 9 % unpassend statt 11 bis 17 %, ein
  Viertel der passenden nur gebündelt; die LLM-Prüfung 74 bis 79 % passend, 5 bis 9 % unpassend, kein passendes
  Element verworfen, im Median rund 8.000 bis 10.000 Tokens und 6 s je Anfrage; bei breiten Themen ohne Fach reicht
  das Budget von 60.000 Tokens nicht für alle Elemente (Entscheidungsvorlage, Zu entscheiden).
- **D59 (2026-09-26)** Budget je Anfrage nach Profil, Lehrplansuche mit Profilen, `/docs` je Endpunkt (Jan: „bei
  best qualität auf 120000 heben“, gebraucht für die Lehrplanabrufe in Teil 2 der Kompendium-Endpunkte und in der
  Lehrplansuche; Punkt 8 der Entscheidungsvorlage). `best-quality` und `best-quality-generated` rechnen je Anfrage mit
  `LLM_MAX_TOKENS_PER_REQUEST_BEST_QUALITY` (180.000, siehe M33), `llm-free` und `balanced` weiter mit
  `LLM_MAX_TOKENS_PER_REQUEST` (60.000); das Budget folgt dem Profil, nicht den Einzelschaltern, und gilt in jedem
  Endpunkt des Profils (Kompendium, Lehrplansuche, `/qa`, `/knowledge`). `GET /api/v2/lehrplan/search` nimmt `preset`
  und `curriculum_check` wie Teil 2: `balanced` wählt mit `mode=topic` den Artikel mit dem LLM, die
  `best-quality`-Profile lassen jedes Element prüfen, alle Treffer und nicht nur die ersten `limit`; die Antwort nennt
  `preset`, `llm` und `llm_tokens`, und ein Profil, das ein LLM braucht, ist ohne LLM ein 503. `/docs`: Jeder
  Endpunkt mit `preset` sagt, was die vier Profile dort bewirken, die anderen, dass keins wirkt; jeder Parameter und
  jeder Wert hat einen Hilfetext, und die Beispiele reichen von der kürzesten Anfrage bis zu einer mit allen Feldern
  (`tests/test_docs_profiles.py`). M33 (Demokratie ohne Fach, 382 Absätze, 819 Elemente): Bei 120.000 prüfte die
  Lehrplansuche alle 819 Elemente (75.016 Tokens), das Kompendium mit Teil 1 und 2 nur 579. Ohne Grenze brauchte
  es 137.398 Tokens in `best-quality` und 152.197 in `best-quality-generated`; Jan gab frei, das Budget zu erhöhen
  („du darfst das token budget erhöhen“). 180.000 lassen 28.000 Tokens Luft, und bei 180.000 prüften beide Profile
  alle 819 Elemente.
- **D60 (2026-09-26)** QA-Paare auffüllen und nachschärfen, keine Fragen als Modellwissen (Jan: „wenn ein Text
  wenig hergibt dann glossar und akteure auffüllen“, „eventuelle weitere todo umsetzen“; Punkte 3 und 7 der
  Entscheidungsvorlage). Die Regeln von `/qa` fragen jeden Satz einmal, füllen dann mit Glossar und Akteuren auf und
  fragen erst danach einen Satz ein zweites Mal (M30: 20 von 23 Füller-Paaren mangelfrei, 2 von 5 Wiederholungen).
  Drei Sperren ohne Modell: Der Satz endet vor einem zweiten, mit „und“ angehängten finiten Verb; ein Maßverb
  („dauern“, „beziffert sich auf“) fragt nicht „Was“ oder „Worauf“; eine Frage braucht ein Nomen, einen Namen oder
  eine Zahl ihres Satzes. Ein Glossareintrag mit Zahl am Ende gilt nicht mehr als abgeschnitten. Ein Text, der das
  Markdown eines Kompendiums ist, wird wie eines gelesen: Prosa der Bausteine, Glossar und Akteure als Füller, keine
  Quellen (`app/synthesis/qa_knowledge.py`). M34 (Texte und Bögen von M30, zwei blinde Gutachter): 58 statt 46 von
  95 Paaren mangelfrei bei beiden, bei etwas strengeren Gutachtern. Modellwissen: Ein Satz ohne Beleg, der eine Frage
  ist, fällt weg, statt markiert zu bleiben - in M31 drei der 50 Sätze, alle Füllsätze. Lehrplansuche und Teil 2
  folgen den Profilen wie empfohlen (D58, D59); die CLI-Suche `compendium lehrplan search` bleibt ein Werkzeug für den
  Cache ohne Profil.
  Zwei Reviews derselben Sitzung (6b39f9c, 56f2904 und die Korrekturen des zweiten): Seit D60 lesen die Regeln den
  Text des Aufrufers vor der Wahl der Stufe und ohne Anmeldung. Muster liefen auf präparierten Eingaben quadratisch
  bis kubisch: lange Folgen von Leerzeichen in Glossar, Akteuren und Prosa, Folgen von „(“ in Begriff und Name, und
  in `parse_document` „### “ oder abgebrochene Zitatzeilen über und über - das traf auch `existing_markdown` von
  `/compendium` (bis 2.000.000 Zeichen, rund eine Stunde je Anfrage), das älter ist als D60. Jetzt linear: zwölf
  präparierte Eingaben der Höchstlänge brauchen 1 bis 4 ms (`/qa`) und rund 40 ms (2.000.000 Zeichen Markdown), in
  einem eigenen Prozess mit Frist geprüft (tests/test_crafted_inputs.py). Ein leerer Baustein ist keine Prosa; ein
  Kompendium ohne Prosa, auch aus lauter leeren Bausteinen, hat nichts zu fragen (404, die vom Text spricht). Eine Zahl
  hinter einem Artikel oder „am“, „im“, „vom“, „zum“, „zur“, „beim“ beginnt eine Ordnungszahl, an der ein Satz
  abgeschnitten wurde. Das Objekt von „wiegen“ und „zählen“ bleibt immer eine Menge wie in D60 („wiegt ungefähr eine
  Tonne“, „zählt mehrere Tausend Mitglieder“ - spaCy sieht darin keine Zahl), das von „messen“ nur mit einer eigenen
  Zahl („Was messen Amperemeter?“ bleibt, „misst fast 50 Meter“ fällt; spaCy lemmatisiert „misst“ als „missen“). Ein
  Satz, der einen Fragetitel zitiert, ist keine Frage. Die Paare der sechs Themen von M30 bleiben in jedem Schritt
  gleich, M34 gilt weiter. Offen: `joined()` zählt das abgeschnittene „und“ mit (weniger Objektfragen, ungemessen);
  ein Block mit unbekanntem Status gilt `parse_document` als redaktionell geprüft und damit als Prosa (echte Kompendien
  schreiben keinen); „zählt über eine Million Einwohner“ fragt „Worüber zählt …?“, weil der Parse „über“ dort als
  Präposition liest.
- **D61 (2026-09-26)** Das LLM prüft in den `best-quality`-Profilen auch sichere Auflösungen mehrdeutiger Wörter
  (Jan: „mehrdeutige Wörter prüfen“; Punkt 5 der Entscheidungsvorlage, M35). `article_choice` hat einen dritten Wert
  `llm-thorough`: wie `llm`, und das LLM sieht auch eine sichere Auflösung eines Wortes mit mehreren Bedeutungen -
  eine Bedeutung, die die Regeln einer Begriffsklärung entnahmen, oder einen exakten Titel, zu dem es eine Seite
  „(Begriffsklärung)“ gibt, deren Bedeutungen es dann zur Wahl bekommt (`ZimRegistry.resolve_topic(thorough=True)`).
  Beide `best-quality`-Profile setzen ihn, wie mit M35 vorgeschlagen; `balanced` bleibt bei `llm`. Einzeln setzbar
  im Kompendium, in `/knowledge`, in `/qa` mit Thema oder Knoten, in der Lehrplansuche (`mode=topic`) und in der CLI;
  ohne LLM wie `llm` ein 503. Am Gold 93 statt 91 von 94, keine der 44 richtigen sicheren Auflösungen verdorben, 64
  statt 18 Fragen auf 94 Anfragen, je neuer Frage rund 800 Tokens und 1 s. Ein Trockenlauf des eingebauten Wegs fragt
  bei denselben 64 Anfragen mit derselben Zahl von Kandidaten wie die gemessene Variante.
- **D62 (2026-09-26)** `/entities` nimmt Profile (Jan: Methoden gemäß den Ergebnissen den Profilen zuordnen; Punkt 10
  der Entscheidungsvorlage, M36). `methods` hat einen dritten Wert `llm`: das LLM nennt die Entitäten des Textes mit
  dem Titel ihres Wikipedia-Artikels (Prompt `entity_extraction@v1`, wortgleich der von M36), jede an der ersten
  Stelle, an der ihr Wort als ganzes Wort steht, sonst in einem längeren; ein Titel ohne Artikel oder mit
  Begriffsklärung entfällt wie beim Wörterbuch (`app/knowledge/entities_llm.py`). `preset` setzt `methods`: `llm-free`
  `ner` und `dictionary`, `balanced` und beide `best-quality`-Profile `llm`; ohne `preset` gilt `PRESET_DEFAULT`, auf
  einem Server ohne LLM also ein 503. Fällt das LLM gerade aus, übernehmen `ner` und `dictionary`, `note` und
  `llm.fallback` sagen warum; die Antwort nennt unter `llm` Aufrufe und Tokens. `link_check: llm` lässt das LLM jede
  Verknüpfung benoten (`entity_check@v1`), nur Note 2 bleibt - in keinem Profil: Durch den Endpunkt gemessen hob die
  Prüfung die Präzision auf 0,94, kostete aber ein Drittel der passenden Entitäten (F1 0,76 statt 0,78); im Versuch von
  M36 sah sie auch den Beifang der Regeln und benotete milder (0,80). Nachgemessen mit den Noten von M36: `llm-free`
  in allen 40 Texten wie vorher (F1 0,38), `llm` F1 0,78 bei Präzision 0,70. Die Schemas des Endpunkts stehen seitdem
  in `entities_schemas.py`. Nach dem Review (frischer Subagent): Eine Prüf-Antwort ohne lesbare Note lässt alle
  Verknüpfungen stehen (vorher fielen alle still weg), eine Liste ohne lesbaren Eintrag lässt die Regeln entscheiden,
  eine von der Ausgabegrenze abgeschnittene Antwort behält ihre vollständigen Einträge, die Grenze wächst mit
  `max_entities` (24 Tokens je Entität, mindestens 1.200), auf demselben Wort gewinnt der Titel des LLM gegen die
  Regeln, ein kürzerer Name sucht an Stellen, die kein längerer belegt, und die Suche der Stellen läuft mit
  `str.find` in linearer Zeit (ein Wort über 100 Zeichen ist kein Name). Die Nachmessung ergab dieselben Artikel.
- **D63 (2026-09-27)** Die Frage N kommt in `balanced` und beide `best-quality`-Profile (Jan: „am balanced sollte
  gpt-6-luna die fragen stellen nach dem neuen verfahren“; Punkt 9 der Entscheidungsvorlage, Option C; M37, M39).
  Mit `article_choice` `llm` oder `llm-thorough` nennt das LLM bei jedem Thema den Übersichtsartikel und bis zu acht
  Artikel zu den wichtigsten Vertretern, Teilen oder Aspekten (Prompt `topic_articles@v1`, wortgleich M37;
  `app/knowledge/topic_articles.py`). Nachgeschlagen wie gemessen: im führenden Archiv, eine Weiterleitung als ihr
  Ziel, sonst in den Schreibvarianten des alten Dienstes; Begriffsklärungen und Doppelte entfallen. Die gefundenen
  Artikel ersetzen im Korpus die verlinkten Unterartikel und Volltexttreffer (`origin: named`: ohne Themenfilter der
  Absätze, im Rang und als Unterthemen für Teil 2 wie verlinkte); Hauptartikel und Klexikon-Zwilling bleiben, die
  Trefferprüfung entfällt. Die Übersicht ersetzt den Artikel der Regeln nur, wo diese das Thema verfehlen
  (`misses_topic`: Titelvorschlag, Volltexttreffer, Listenseite, kein Treffer), und dann wählt das LLM nicht mehr unter
  den Kandidaten der Regeln. Ohne brauchbare Antwort bleibt der Korpus wie vorher, mit Trefferprüfung;
  `audit.llm.article_choice` nennt `articles_found`, `articles_main` und `articles_fallback`. Ein Material ohne Thema
  behält seinen Weg (D47); `/knowledge` nennt dieselben Artikel wie das Kompendium, die Lehrplansuche nimmt die
  Unterthemen des neuen Korpus. Vor dem Bau geprüft: 5 der 94 Gold-Anfragen lösen die Übersicht aus, „Lichtlehre“
  wird richtig (*Optik*), „Ursachen des Ersten Weltkriegs“ falsch (*Julikrise*), die Artikelwahl bleibt bei 91 und 93
  von 94. Durch den Dienst nachgemessen (M39): in allen 45 Themen derselbe Hauptartikel wie der Prototyp, 87 % der
  Absätze aus passenden Artikeln bei den Sammelthemen und 93 % bei den gewöhnlichen, wie in M37; die Frage im Median
  3,6 s und 480 Tokens, `balanced` mit Teil 1 und 2 4,2 s. Das Gold der Zuordnung deckt den neuen Korpus nicht mehr
  ab: 243 statt 62 der 643 Labels veralten, an den übrigen macro-F1 0,50 statt 0,45. Vier Tests nahmen an, ein
  sicheres Thema ohne Nebenartikel koste keinen Aufruf; sie prüfen jetzt, dass N gefragt wird. Nach dem Review
  (frischer Subagent, vier schwere Befunde): N hört das Fach der Anfrage („Baum (Fach: Informatik)“), sonst hätten
  seine Teile die fachgerechten Nebenartikel ersetzt; findet N keinen Teil außer dem Hauptartikel, bleibt der Korpus
  wie vorher samt Trefferprüfung (vorher fielen die Nebenartikel still weg, `articles_fallback` sagt es jetzt); mit
  Thema und Material wird N auch gefragt, wenn die Frage zu beiden den Artikel nennt; die genannten Titel werden aus
  dem Archiv gelesen, in dem sie nachgeschlagen wurden. Dass bei fehlender Übersicht der erste Teil einspringt, bleibt
  wie gemessen (M37, M39: bei 8 der 19 ersetzten Hauptartikel, etwa *John Locke*, *Augustus* und bei allen vier
  Verbindungen zweier Themen), steht aber im Audit (`articles_overview` leer). Nach M40 bleibt `llm-free`, wie es
  ist (Jan, 27.09.2026, Weg (a) von Punkt 9): kein kleines lokales Modell, kein kleinerer Korpus; wer Sammelthemen
  braucht, nimmt `balanced`.
- **D64 (2026-09-27)** Neue Installationen bekommen den Wikidata-Index selbst (Jan: „stell sicher das
  neu-installationen diese daten auch bekommen oder syncen müssen“). Bis dahin lud ein Betreiber zwei Dumps von Hand
  und baute den Index (D43); ohne ihn fehlte jede Wikidata-Nummer, und der Dienst sah einen neuen Index erst nach
  einem Neustart. Das Kiwix-Archiv ersetzt die Dumps nicht (Jan fragte danach): Von den 188 richtigen Artikeln aus M41
  verlinken 14 ihr Wikidata-Objekt, keiner hat Sprachlinks. Der Sidecar `wikidata-updater`
  (`compendium wikidata sync --loop`, wie `lehrplan-updater`) baut den Index, wenn er fehlt oder unbrauchbar ist, und
  neu, wenn das aktive Wikipedia-Archiv jünger ist als der Dump des Index und dumps.wikimedia.org einen neueren
  fertigen Lauf hat - sonst lüde er täglich dieselben Dateien. Ein Lauf nimmt den neuesten Lauf, dessen Tabellen
  `page_props` und `page` fertig sind (`dumpstatus.json`), lädt beide mit dem Downloader der ZIM-Archive
  (fortsetzbar, SHA-1 wie veröffentlicht; Laufliste und Prüfsummen nur über https vom Host aus `WIKIDATA_DUMPS_URL`,
  ohne Umleitung), baut, tauscht, löscht die Dumps und schreibt `wikidata_status.json`; eine Sperrdatei hält einen
  zweiten Lauf fern, auch `compendium wikidata build` von Hand. Scheitert ein Lauf so, dass derselbe Lauf wieder
  scheitern würde (Prüfsumme, unlesbarer Dump), wartet die Schleife bis zur nächsten Prüfung statt einer Stunde. Der Dienst sieht höchstens einmal je
  Minute nach, ob die Datei eine andere ist, und öffnet sie ohne Neustart; `/health` liest den Index bei jedem Aufruf.
  Alarme `KompendiumWikidataIndexMissing` (zwei Stunden ohne Index) und `KompendiumWikidataSyncFailed`. Verworfen:
  den Index ins Image legen (er altert mit dem Image statt mit dem Archiv, das Image wüchse um 107 MB) und ihn beim
  Start der API bauen (die API lädt nie selbst, zwei Worker bauten doppelt).
- **D65 (2026-09-27)** Kennungen wie empfohlen (Punkt 11 der Entscheidungsvorlage; Jan: „wenn de.dbpedia.org
  dauerhaft nicht antwortet dann sollten wir dbpedia.org nehmen oder dies zumindest als fallback integrieren“), in
  allen Profilen gleich, weil lokal. *DBpedia:* `de.dbpedia.org` antwortet nicht mehr (M42; letzter deutscher Release
  2022), DBpedia benennt seine lebenden Ressourcen nach dem englischen Artikel. `dbpedia` ist deshalb
  `http://dbpedia.org/resource/<englischer Titel>`, ohne englischen Artikel weiter die deutsche IRI. Den englischen
  Titel liefert die dewiki-Tabelle `langlinks` aus demselben Lauf wie `page_props` und `page`: Der Wikidata-Index
  (Schema 2) führt ihn je Titel, der Sync lädt `langlinks` mit (zusammen rund 750 MB), ein Index des Schemas 1 gilt als
  unbrauchbar und wird neu gebaut. Das ZIM hat keine Sprachlinks (M41). Gemessen: 96 % der Artikel, die `balanced`
  verknüpft, haben einen englischen Artikel (M42). *GND:* Jan gab die GND-Abzüge für den Container frei. Hat ein
  Artikel keinen Normdaten-Block mit GND (ein Viertel der richtigen in M41), nimmt der Endpunkt sie aus dem lokalen
  GND-Index: zuerst den Satz, der das Wikidata-Objekt des Artikels mit `owl:sameAs` nennt, sonst den einen Satz, der
  den Titel als Namen trägt; was zwei Sätze teilen, zählt nicht (wie M42 gemessen: an bekannten Nummern 104 von 106
  und 88 von 89 gleich, von 49 Lücken 22 Vorschläge, 21 richtig). `gnd_source` nennt die Herkunft. Nur Sachbegriffe
  und Geografika (rund 65 MB): Alle Vorschläge der Lücke kamen aus den Sachbegriffen, die Körperschaften (205 MB,
  1,6 Mio. Namen) brachten keinen. Der Sidecar `gnd-updater` liest die Ausgabe samt SHA-256 aus
  `001_Pruefsumme_Checksum.txt` und baut neu, sobald eine neuere Ausgabe beide Abzüge hat. Lebende Dienste (lobid-gnd,
  Entity Facts, SPARQL der DNB) beruhen auf denselben GND-Daten; sie brächten vor allem eine unscharfe Suche, und der
  Dienst fragt nichts online (D43). Der Ablauf beider Syncs, der Leser, der eine neue Datei ohne Neustart öffnet, und
  die Befehle sind gemeinsame Teile (`app/jobs/dump_sync.py`, `app/sources/local_index.py`, `app/cli_sync.py`).
  Nach dem Review: Eine Prüfung ohne Neues hebt einen gescheiterten Lauf im Status auf (sonst hätte ein einziger
  503 den Alarm bis zur nächsten Ausgabe der DNB gehalten); ein Satz aus dem Index muss die Art haben, die der
  Normdaten-Block nennt, wenn er eine nennt; der Leser setzt Objektlisten fort, die die DNB nach einem Komma
  umbricht, und liest Turtle-Escapes (1.072.074 statt 933.131 eindeutige Namen); der Wikidata-Bau parst von
  `langlinks` nur die englischen Zeilen (Sync 619 statt 1.271 s, dieselben Zahlen). Im Dienst nachgemessen (M43):
  GND-F1 0,78 in `balanced` (M41: 0,77), 160 statt 139 der 188 richtigen Artikel mit richtiger GND, an bekannten
  Nummern 107 von 109 und 90 von 91 gleich, ein englischer Artikel für 96 % der Artikel von `balanced`.
- **D66 (2026-09-29)** Prüfansicht (Jan: „Die mit der API erzeugten kompendialen Texte müssen menschlich getestet
  werden … vielleicht als optional aktivierbares Sidecar. Alternativ eine Lösung die via env aktivierbar oder
  deaktivierbar ist“). Umgesetzt als Seite der API selbst, zugeschaltet mit `UI_ENABLED` (Vorgabe aus): Sie besteht
  nur aus Dateien (`app/ui/static`) und fragt die Endpunkte vom Browser aus mit dem Schlüssel des Lesers. Ein
  Sidecar hätte ein weiteres Image, einen Port und CORS oder einen Proxy gebraucht, für nichts, was die Seite so
  nicht auch kann. Kein Build-Schritt und keine Bibliothek: Das Markdown des Dienstes ist eine bekannte Teilmenge;
  ein eigener Leser (`markdown.mjs`) setzt jeden Text als Text und Links nur zu Webadressen, die
  Content-Security-Policy lässt nur die eigenen Dateien zu. Die Herkunft je Absatz kommt aus dem, was die Antwort
  schon trägt — Status in der Markierung jedes Bausteins, Belege mit Artikel, Abschnitt und Auszug, die Markierung
  `Evidenzgrad=Modellwissen` —, ohne neue Angabe der API. Auswahllisten, Grenzen und Beispiele liefert
  `/ui/options.json` aus den Modellen der Endpunkte, damit die Seite nie einen Wert anbietet, den sie ablehnen. Ein
  Vergleich stellt zwei Profile mit denselben Eingaben nebeneinander; die Methoden einzelner Schritte gelten dann
  nicht, damit sich die beiden Antworten nur im Profil unterscheiden. Kosten sind Tokens und Aufrufe, Preise kennt
  der Dienst nicht; `/api/v2/qa` meldete die Tokens des LLM anfangs nicht (siehe unten).
  Nach dem Review vom selben Tag (23 Befunde, 2.4.1): Der Leser ist dreigeteilt — `markdown.mjs` die Blöcke,
  `inline.mjs` den Text im Block, `inline_ends.mjs` die Enden der Konstrukte — und braucht für jeden Text Zeit
  proportional zu seiner Länge, weil der Dienst ein `*` mitten in der Zeile nicht maskiert und ein Modell eigenes
  Markdown schreibt: Das Ende einer Hervorhebung oder eines Kommentars sucht er weiter, wo die letzte Suche derselben
  Art stand, Klammerpaare und Linkziele liest er je Text einmal, ab 16 Ebenen Verschachtelung ist alles Text, und
  eine Tabelle füllt nicht mehr leere Zellen auf, als sie Zeichen hat (60 KB „*a “ vorher 5,8 s, jetzt unter 60 ms).
  Mit Absicht wie CommonMark: Ein Backtick-Lauf ohne gleich langen Schließer bleibt Text, U+2028 gehört zur Zeile.
  „Markdown kopieren“ geht ohne sicheren Kontext (http auf öffentlicher Adresse) über eine Auswahl. Die Tokens von
  `/qa` heißen „nicht gemeldet“, sobald ein LLM gefragt sein kann, auch für den Artikel eines Knotens, den das Profil
  wählt. Das Kästchen für leere Bausteine sendet immer `note` oder `omit` und beginnt wie die Vorgabevorlage;
  Lehrplan-Modi und -Grenzen, Themenlänge und Linkprüfung kommen jetzt wirklich aus `options.json`, und ein Test
  vergleicht es mit `/openapi.json`. Abbrechen behält fertige Antworten, sonst die vorige Anzeige. Die
  Darstellungsmodule prüft `node:test` mit einem Dokument-Ersatz (`tests/ui/dom_stub.mjs`), und GitLab führt die
  Skript-Tests in einem eigenen Job aus (`ui-scripts`), weil sein uv-Image kein Node hat. Danach (Jan: „die fertigen
  markdown texte der kompendien runter zu laden“): „Markdown speichern“ legt das Markdown der Antwort unverändert
  als `kompendium-<thema>-<profil>-<zeit>.md` ab, im Vergleich je Spalte. Danach meldet `/qa` selbst, was das LLM
  kostete (`llm_tokens`: Teil 1 mit seiner Artikelwahl und die Paare, ein Aufruf ohne verwertbares Paar
  eingeschlossen, in der Form von `audit.llm_tokens`), und die Seite zeigt die Tokens wie bei den anderen
  Endpunkten statt „nicht gemeldet“.
- **D67 (2026-09-29)** Keine Tagesgrenze ohne Eintrag (Jan: „die api sollte keinen festen wert für das tagesbudget
  haben wenn sie in produktion geht … da wir eventuelle eine größere anzahl von einträgen verarbeiten“, „standard
  sollte off sein für das tagesbudget“). `LLM_DAILY_TOKEN_BUDGET` bleibt einstellbar; die Vorgabe ist `0`, keine
  Grenze, wie bei `RATE_LIMIT`. Gezählt wird weiter (`/health`, `kompendium_llm_tokens_used_today`), die Grenze je
  Anfrage bleibt, die beiden Budget-Alarme gelten nur mit gesetztem Budget. Ohne Budget und ohne `API_KEYS` kann
  jeder, der den Dienst erreicht, Tokens ohne Grenze verbrauchen; der Start warnt dann.
- **D68 (2026-09-30)** Standardprofil nach dem LLM (Jan: „Wenn das LLM aus ist oder kein Profil angegeben ist -
  dann llm free als default … wenn das llm eingeschaltet ist und kein profil vom user genannt wird sollte standard
  balanced sein - außer ein anderes default ist via env parameter gesetzt“; für Templates ähnlich). Eine Anfrage
  ohne `preset` nimmt `PRESET_DEFAULT` (ausgeliefert `balanced`), solange ein LLM eingerichtet ist, sonst
  `llm-free`: Der Dienst antwortet immer mindestens mit den Regeln, statt eine Anfrage ohne Profil mit 503
  abzuweisen (hebt diesen Teil von D53 auf). Ein Profil, das die Anfrage selbst nennt, bleibt ihr Wunsch und ist
  ohne LLM weiter ein 503. `.env.example` setzt jetzt `balanced` statt `llm-free`; mit der alten Zeile hielt die
  Vorlage einen Server mit LLM bei `llm-free`. Templates: `template_id`, sonst `TEMPLATE_DEFAULT` (`sc26`); nennt
  `TEMPLATE_DEFAULT` kein vorhandenes Template, gilt `sc26`, und der Start warnt.
- **D69 (2026-10-01)** Fünftes Profil `best-coverage-generated` für Themen mit Aspekt (Jan: „ziel für das profil ist
  max. abdeckung der kategorien und max. nähe zum thema“, „im gegensatz zum max-quality-generated profil - wo ki die
  texte teils stark kürzt und zusammenfasst soll sie den kompendialen text möglichst nicht zu stark kürzen“). Anlass:
  Ein Praxistext zu „OER-Förderungen“ handelte von *Open Educational Resources*, dem Artikel der Artikelwahl. Alle
  LLM-Schritte und die Überschrift sprachen vom Artikel; `section_enrichment` erlaubt Modellwissen nur für jeden
  dritten Satz und verlangt einen belegten Satz je Baustein. Neu ist der Schalterwert `enrichment:
  model-knowledge-full` (Prompt `section_coverage`): Das LLM schreibt jeden Inhaltsbaustein über das Thema, wie es
  angefragt ist (`topic_as_asked`: nur ein allgemeines Präfix oder ein Fach vor dem Doppelpunkt fällt weg; die
  Normalisierung von D12 bleibt für Suche und Artikelwahl), Belege nur, wo sie das Thema treffen, sonst gesichertes
  Modellwissen, gekennzeichnet wie bisher, auch für einen Baustein ohne Belege. Die Ziellänge ist Untergrenze
  (Ausgabelimit rund ein Token je Zielzeichen, höchstens 4.000); Überschrift und `topic` nennen das angefragte
  Thema, sobald das LLM so geschrieben hat; die KI-Kennzeichnung sagt „zum angefragten Thema aus belegten Quellen und
  aus Modellwissen“. Das Profil ist `best-quality-generated` mit diesem Wert: Artikelwahl `llm-thorough` (Jan: „die
  artikelwahl von maxquality … für höchste qualität“), `matcher: llm`, `curriculum_check: llm`, 180.000 Tokens je
  Anfrage; `/entities`, `/qa` und die Lehrplansuche behandeln es wie `best-quality-generated`. Gemessen (M47, acht
  Aspektthemen, zwei blinde Gutachter): Passung 4,81 statt 1,81, Nutzen 4,81 statt 2,12, Vollständigkeit 5,0 statt
  1,7, keine schweren Fehler; Teil 1 rund 28 s und 91.000 bis 99.000 Tokens, rund 30.000 Zeichen; den größten Teil
  schreibt das Modell aus eigenem Wissen. Mit `matcher: hybrid_light` 4,56 und 4,31 für rund 35.000 Tokens und 16 s.
  Prompt-Caching (Jan: „prüfe ob sich kostenoptimierungen umsetzen lassen durch promptcaching“): Der Prompt-Cache
  des Anbieters, den die b-api durchreicht, hält nur die System-Nachricht, auch für gleichzeitige Aufrufe (M46).
  `Prompt.sharing` stellt deshalb, was alle
  Aufrufe einer Art teilen, hinter die Anweisungen dorthin: `paragraph_assignment` v2 den Bausteinkatalog,
  `section_coverage` v2 den Überblick aller Bausteine. `audit.llm_tokens.cached` und
  `kompendium_llm_tokens_total{type="cached"}` melden den Anteil: in `best-coverage-generated` rund 32.000 bis
  36.000 Eingabe-Tokens je Kompendium, in den anderen Profilen mit `matcher: llm` 8.600 bis 13.800; die Zuordnung
  blieb am Gold gleich gut. Sammlungen (Jan: Untersammlungen, ihre kompendialen Texte, rekursiv?): geprüft, nicht
  gebaut; die Wissens-Sammlung liest weiter nur die Materialien der Sammlung selbst.
- **D70 (2026-10-01)** Lange Texte, frische Antworten, mehr Modellwissen in `best-quality-generated`, eine
  Wissens-Sammlung ohne Lizenzfilter. (1) Länge (Jan: „generell können kompendiale texte etwas länger sein … aktuell
  aber alle auf 30000“, überschreibbar durch den Aufruf oder eine Profilvorgabe): `PRESET_TARGET_LENGTH` gibt jedem
  Profil 30.000 Zeichen, bis dahin 12.000; ein `target_length` der Anfrage geht vor, auch beim Profil des Servers.
  Kurztest an zwei Themen je Profil mit frischen Antworten: keine Rückfälle, längste Anfrage 37 s
  (`best-coverage-generated`, 100.000 bis 109.000 Tokens), deshalb nicht 20.000. `eval_runner` misst weiter mit
  12.000, vergleichbar mit dem Gold. (2) Antwort-Cache der b-api (Jan: „das caching sollte ausgeschaltet werden damit
  die antworten sauber kommen“): Die b-api beantwortete eine wortgleiche Anfrage aus einem eigenen Speicher, mit
  derselben Antwort-ID und Zeit, in 0,4 statt 3,8 s; `Cache-Control: no-cache` wirkt nicht, ein Feld `cache` lehnt
  OpenAI mit 400 ab. Ein eigenes `safety_identifier` je Aufruf macht jede Anfrage neu und lässt den Prompt-Cache des
  Anbieters bestehen; ein eigenes `user` hätte ihn zerstreut. `B_API_RESPONSE_CACHE` (Vorgabe `false`) erlaubt den
  Speicher wieder. Der Prompt-Cache von D69 ist der des Anbieters, den die b-api durchreicht. (3) Modellwissen in
  `best-quality-generated` (Jan: „der zulässige anteil könnte auch in diesem profil auf bis 50% erhöht werden“):
  `section_enrichment` v3 erlaubt es für höchstens die Hälfte der Sätze eines Bausteins, v2 für jeden dritten.
  (4) Wissens-Sammlung (Jan: „lizenzen generell nicht berücksichtigen … die api wird für redaktionen mit eigenen
  inhalten gebaut. kompendiale texte nicht einbeziehen … aber die volltexte der inhalte sollten wir mit einem
  schalter einbeziehbar machen“; „knowledge_depth ist ok“): Jedes Material zählt, gleich unter welcher Lizenz;
  `skipped_license` fällt aus Audit und Metrik. Ohne Schalter bringt ein Material seine Beschreibung mit,
  `knowledge_fulltext` holt den Volltext dazu; bis dahin las der Dienst immer die Volltexte, aber nur unter freien
  Lizenzen. `knowledge_depth` (0 bis 5) liest die Untersammlungen bis zu dieser Tiefe, jede einmal; die Sammlungen
  geben reihum je ein Material ab, sonst füllte eine große Sammlung die 30 Plätze von `KNOWLEDGE_MAX_MATERIALS`
  allein (Staging Optik: 168 Inhalte, mit Tiefe 1 kam nichts dazu). Kompendiale Texte
  (`ccm:oeh_collection_compendium_text`) liest der Dienst nie. Das Audit nennt `depth`, `fulltext` und
  `collections`; Prüfansicht und CLI haben beide Schalter. (5) Profilvergleich (M48, Jan: „wir wollen einfache und
  komplexe Fälle messen und vergleichen … wann wir welches profil einsetzen können“): neun Themen in drei Arten,
  zwei blinde Gutachter. Nur `best-coverage-generated` hält jedes Thema (Passung 5,0; die anderen bei Sammelthemen 1,3
  bis 3,0, bei Themen mit Aspekt 1,0 bis 1,7), Nutzen 4,5, Vollständigkeit 4,8, keine schweren Fehler, 84 %
  Modellwissen; Teil 1 im Median 1,6, 6,1, 18, 29 und 37 s und 0, 580, 61.060, 82.335 und 101.150 Tokens. Die Tokens
  wachsen mit der Zuordnung durch das LLM, nicht mit dem Schreiben. Tabelle, Grafik `profilvergleich.svg` und „Welches
  Profil wofür“ auf Seite 09. (6) Weitere KI-Stufen (Jan: „das neue profil kann nochmal ki nutzen“): Vorschlag in
  07, Punkt 12, offen: Prüfung des Modellwissens, Themenplan, unlesbare Antworten der Zuordnung neu fragen,
  Ausgleich über `hybrid_light`, Empfehlung des Profils in der Prüfung; die Länge in `best-coverage-generated`
  (57.000 Zeichen bei 30.000 Zielzeichen) ist Punkt 13. (7) Die anderen Profile an den Problemstellen von M48 (Jan,
  02.10.2026: „vorschlagen, testen und empfehlen“): M49 misst vier Vorschläge an einem Prototyp auf dem lokalen Zweig
  `m49-proben`; empfohlen sind der Hinweis auf das passende Profil in der Prüfung (V3), das Neufragen einer unlesbaren
  Antwort der Zuordnung (V4) und die Suche einer Übersicht ohne Klammerzusatz (V1a); die Entscheidung steht in 07,
  Punkt 14.
- **D72 (2026-10-02)** Das angefragte Thema in jedem Prompt, leere Bausteine in `best-quality-generated` aus
  Modellwissen, ein Thema aus Text oder Metadaten. (1) Thema (Jan: „das thema im prompt sollte bei best-quality
  generated auch das angefragte thema und nicht der gefundene artikel sein - das sollte eigentlich für alle profile
  gelten. eine verfälschung des themas ist generell nicht gut.“): Die Prüfung der Nebenartikel, die Zuordnung
  (`matcher: llm`), die Satzauswahl (`extraction: llm`), das Schreiben in `best-quality-generated` und die
  Lehrplanprüfung in Teil 2 hörten den gefundenen Artikel („Wiener Klassik“ statt „Komponisten der Klassik“), nur
  Artikelwahl, Frage N und `best-coverage-generated` das angefragte Thema. Jetzt hört jeder Prompt
  `PreparedTopic.prompt_topic`: das Thema, wie angefragt (`topic_as_asked`), für ein Material ohne Thema dessen
  Artikel (D47), für eine Sammlung ihren Titel. Die Suchen in Archiven und Lehrplänen bleiben beim Artikel. Die
  Überschrift nennt das Thema, über das das LLM geschrieben hat; ein Text der Regeln behält seinen Artikel. (2) Leere
  Bausteine (Jan: „bei best quality generated sollten auch leere bausteine aus modellwissen geschrieben werden -
  genau so war es mal gedacht gewesen - ki sollte ergänzen und texte glätten“): `section_enrichment` v4 schreibt über
  das angefragte Thema und einen Baustein ohne Belege ganz aus gesichertem Modellwissen, jeden Satz gekennzeichnet; die
  Grenze der Hälfte gilt für Bausteine mit Belegen. Damit ist V2 aus M49 entschieden und erweitert (07, Punkt 14).
  (3) Thema aus Text oder Metadaten (Jan: „wenn das thema zu lang ist oder eine texteingabe war sollte in den beiden
  profilen die ki das thema passend zum input formulieren“; „statt des inputs des themas … ist auch ein input über
  metadata via nodeid der sammlung möglich … ersatzweise zum thema oder gemeinsam mit dem thema“, so schon in Fassung
  v2 dieses Plans): In den schreibenden Profilen formuliert das LLM das Thema (Prompt `topic_wording`), wenn `topic`
  mehr als sechs Wörter oder 60 Zeichen hat oder ein Satz oder eine Frage ist, und wenn ein Knoten (Material oder
  Sammlung) oder die Sammlung von Teil 3 ohne Thema kommt, aus Titel, Fächern, Schlagwörtern und Beschreibung; neben
  einem Text als Thema zeigt ein Knoten, wie es gemeint ist, ein knappes Thema bleibt, wie angefragt. Die 123 Themen
  des Projekts (Goldanfragen, M37, M48) haben höchstens fünf Wörter und 37 Zeichen. Nur mit Teil 1; ohne brauchbare
  Antwort bleibt das Thema wie zuvor; `audit.llm.topic_wording`, die Kopfdaten und die Prüfansicht nennen Herkunft,
  Grund und Ergebnis. (4) Die Token-Zahl des alten Dienstes (Jan: „der tokenverbrauch von 7000 im alten dienst kann
  eigentlich nicht stimmen“) stimmt: Die API meldet je Aufruf ihren Verbrauch; ein Aufruf schreibt den ganzen Text aus
  rund zehn Einleitungen (2.400 bis 4.700 Tokens hinein, 2.500 bis 2.950 heraus), dazu die Begriffsfrage (rund 880)
  und Synonymfragen (rund 85 je Begriff); `gpt-4.1-mini` denkt nicht mit (M50). Gemessen in M51 (neun Themen, zwei
  blinde Gutachter): `best-quality-generated` Passung 4,83, 3,83 und 4,00 statt 4,67, 2,83 und 1,50 (einfach,
  Sammelthema, Aspekt), Nutzen 3,67 statt 2,72, Vollständigkeit 3,56 statt 2,06, Lesbarkeit 3,72 statt 3,00, keine
  schweren Fehler, 84.016 Tokens und 30 s wie zuvor, 62 statt 27 % Modellwissen (31 von 90 Bausteinen ohne Belege).
  Die Zuordnung, die das Thema hört, lässt bei Aspekten Absätze über den Oberbegriff weg (streut zwischen Läufen);
  `best-quality` druckt dort weniger. Die Formulierung: 26 Eingaben, jede ein knappes Thema, 432 Tokens und 1 s.
- **D73 (2026-10-02)** Die offenen Punkte nach dem Review von D72 (Jan: „die offenen punkten beheben“; Überschrift,
  Länge, Punkt 12a und Release erfragt). (1) Rückfall: Ein Baustein mit Belegen, dessen Antwort keinen davon zitierte,
  fiel in `best-quality-generated` auf wörtliche Absätze zurück (U4: ein Baustein braucht einen belegten Satz) - ein
  wörtlicher Baustein mitten im geschriebenen Text; er bleibt jetzt geschrieben, jeder Satz gekennzeichnet, wie seit
  D72 einer ohne Belege. (2) V4 (07, Punkte 12c und 14): Eine unlesbare Antwort der Zuordnung wird einmal neu gefragt
  (`audit.llm.matching.asked_again`). (3) V1a: Die Übersicht der Frage N wird auch ohne Klammerzusatz gesucht; V1b
  (drei Übersichten) nicht. (4) V3 (Punkte 12e und 14): Behandelt ein wörtlicher Text einen anderen Artikel als das
  angefragte Thema, nennt die Prüfung (`audit.lint`, Regel `topic-scope`) das Thema und die beiden schreibenden
  Profile; ab `balanced` sagt die Frage N in Version 2 dafür `deckt_ab` (`articles_covers`), ohne LLM entscheiden die
  Wörter des Themas, die dem Titel des Artikels fehlen. (5) Überschrift (Jan: „Artikel + Hinweis“): Ein wörtlicher
  Text behält den gedruckten Artikel (D12). (6) Länge in `best-coverage-generated` (Punkt 13; Jan: „so lassen“): die
  30.000 Zielzeichen bleiben Untergrenze. (7) Prüfung des Modellwissens (Punkt 12a; Jan: „bauen und messen“): Schalter
  `model_knowledge_check` (`rule-based`, `llm`), Prompt `model_knowledge_check` v1; nach dem Schreiben streicht oder
  berichtigt ein zweiter Aufruf je Baustein Sätze aus Modellwissen, die Kennzeichnung bleibt, ein Baustein nur aus
  Modellwissen, der jeden Satz verliert, fällt auf die Regeln zurück (wörtliche Absätze, wo er Belege hat, sonst
  leer); `audit.llm.model_knowledge_check` zählt
  Gelesenes, Gestrichenes und Berichtigtes. Gemessen in M53 (neun Themen, dieselben Läufe vor und nach der Prüfung,
  zwei blinde Gutachter): leichte Fehler je Text 1,1 statt 1,6, Passung, Nutzen und Vollständigkeit gleich, rund
  27.000 Tokens und 5 s mehr; nach der vereinbarten Regel in `best-coverage-generated` an, sonst `rule-based`.
- **D74 (2026-10-02)** Die Prüfung des Modellwissens in keinem Profil (Jan: „die prüfung scheint nicht viel zu
  bringen … wahrscheinlich sollten wir da erstmal keine ressourcen weiter rein stecken“). M53 senkte die leichten
  Fehler je Text von 1,6 auf 1,1, ließ den schweren stehen, strich meist richtige oder unklare Sätze und kostete rund
  27.000 Tokens und 5 s je Text. `best-coverage-generated` steht wieder auf `rule-based`; der Schalter
  `model_knowledge_check` bleibt für Anfragen, die ihn setzen. Keine weitere Arbeit daran.
- **D75 (2026-10-02)** Die Überschrift nennt in jedem Profil das angefragte Thema (Jan: „ich hatte vorher kommuniziert
  das dies in allen profilen ein problem wäre, wenn das thema verfälscht wird“, zu „OER-Förderungen“ mit `balanced`
  unter der Überschrift *Open Educational Resources*). Bis dahin behielt ein wörtlicher Text den gedruckten Artikel als
  Überschrift (D69, D72, D73 Punkt 5). Jetzt sind Überschrift, `topic` und `frontmatter.topic` in jedem Profil das
  Thema, das die Prompts hören (`PreparedTopic.prompt_topic`: wie angefragt, für ein Material ohne Thema sein Artikel,
  für eine Sammlung ihr Titel); der Artikel steht in `resolution.title`. Die Normalisierung von D12 bleibt für Suche und
  Artikelwahl. Der Hinweis `topic-scope` (V3) bleibt und sagt, welcher Artikel unter der Überschrift steht.
- **D76 (2026-10-02)** Der sichtbare Vermerk `[Modellwissen]` kommt nur auf Wunsch (Jan, zu einem Text „OER-Förderungen“
  aus der Prüfansicht: „die fertigen komendialen texte für endkunden sollten ohne die im text geschriebenen vermerke
  ‚modellwissen‘ ausgeliefert werden“, und „standardmäßig sollte es ausgschaltet sein und nur durch option im aufruf
  sichbar werden - das ui braucht dann einen schalter zum ein- und ausschalten der option“). Neues Anfragefeld
  `model_knowledge_label` (Vorgabe `false`), CLI-Option `--model-knowledge-label`, Kontrollkästchen „Vermerk
  [Modellwissen] im Text zeigen“ in der Prüfansicht.
  Ohne den Schalter nimmt der Zusammenbau den Vermerk aus dem Markdown und aus dem Text jedes Bausteins, auch aus
  Bausteinen aus `existing_markdown`. Die Kommentare `<!-- f: Evidenzgrad=Modellwissen -->` … `<!-- /f -->` bleiben,
  Zählung, Offenlegung (`ai_disclosure`) und die Prüfung des Modellwissens sind unverändert, und die Prüfansicht hebt
  die Sätze mit „Herkunft je Absatz“ hervor. Der Hinweis im Frontmatter nennt jetzt das Markup statt des Vermerks. Den
  Vermerk entfernt eine einfache Ersetzung vor dem schließenden Kommentar, linear auch auf fremdem Text. Jans
  Alternative, Absätze mit Markdown-Rollen zu markieren, hängt vom Renderer ab; die Kommentare reichen für jetzt.

- **D77 (2026-10-02)** Eine Sammlung, ein Feld (Jan: „Theoretisch sind es max. 2 verschiedene node id … für teil 3
  und für das thema muss es direkt die eigentliche sammlung sein … vielleicht reicht ein feld für die nodeid der
  sammlung dann optionsfelder zum wählen wie diese verwendet werden soll“; per Rückfrage entschieden: node_id gilt wie
  collection_id, die Prüfansicht bietet nur dieselbe Sammlung als Quelle, alle Bereiche mit Knoten). API: Steht eine
  Sammlung des eingestellten Repositorys in `node_id`, `collection_id` ist leer und Teil 3 angefragt, nimmt der Dienst
  sie zugleich als `collection_id` (`RepositoryReading.collection_from_node`, in `_admit` vor der Prüfung der Teile);
  bis dahin gab sie nur Teil 1 und 2, Teil 3 stand auf `unavailable`. Ein Material oder ein Knoten eines anderen
  Repositorys bleibt ein Knoten (Teil 3 liest nur das eingestellte), `parts: ["collection"]` mit einem Knoten prüft
  erst der Dienst (Material: 503). Prüfansicht: ein Feld „Sammlung oder Material“ statt „Sammlung für Teil 3“,
  „Sammlung als weitere Quelle“ und „Material oder Sammlung als Eingang“; die Seite liest den Knoten
  (`GET /api/v2/nodes/{id}`), nennt ihn und sagt darunter, wie er verwendet wird (`node_use.mjs`: Thema mit oder ohne
  `topic`, Stufe und Fach, Teil 3, Quelle). Eine gelesene Sammlung geht als `collection_id`, ihre Materialien als Quelle
  mit dem Kästchen als `knowledge_collection_id` (mit Volltexten und Untersammlungen), alles andere als `node_id`.
  `/ui/options.json` nennt den Host des eingestellten Repositorys (`repository`), damit die Seite einen Knoten eines
  anderen erkennt. Die Felder der API bleiben; eine andere Sammlung als Quelle geht weiter über
  `knowledge_collection_id`.
  Nachtrag (02.10., Jan: „prüfe ob das passt“, dann „ok dann folge ich deiner empfehlung“): Teil 3 unter „Teile“ ist
  gesperrt und geht nicht in die Anfrage, bis eine Sammlung des Server-Repositorys erkannt ist. Der Titel der Sammlung
  bleibt bei eingegebenem Thema außen vor: „Photosynthese“ mit der Optik-Sammlung als Quelle zöge er zur Optik und
  verfälschte das Thema; Stufe und Fach der Sammlung zählen weiter, ein Satz oder eine Frage als Thema wird in den
  schreibenden Profilen ohnehin mit ihren Angaben formuliert (D72).
- **D78 (2026-10-03)** Audit vom 02.10.2026 (Jan: „Prüfe diese und behebe Sie falls zutreffend“; elf Befunde A01–A11,
  alle elf Proben auf 7203100 nachgestellt). Behoben, je mit Test zuerst: A03 ein belegter Satz braucht jede Zahl, die
  er in Ziffern nennt, auch im zitierten Absatz (Schreibweisen gleichgesetzt; an 30 Bausteinen von
  `best-quality-generated` zu drei Themen nannten 72 belegte Sätze Zahlen, keiner eine fehlende, die Prüfung ändert dort
  nichts); Verneinungen prüft der Dienst nicht, eine Regel dafür träfe Umschreibungen wie „nicht nur … sondern auch“.
  A04 die Quellen einer Stufe von `ORIGIN_PRIORITY` teilen sich, was `CORPUS_MAX_CHUNKS` lässt (gemessen: bei
  Deutschland, Vereinigte Staaten und Zweiter Weltkrieg 9 statt 3 oder 4 Quellen); der Hauptartikel behält den Vorrang,
  auch über 400 Absätze (R04), denn er ist das Thema selbst. A07 ein Materialtext hält `KNOWLEDGE_MAX_CHARS` auch im ersten
  Absatz, Zeilen über 2.000 Zeichen (etwa p97 der Archivabsätze) werden an Satzenden geteilt. A08 die ersten
  Lesezugriffe aufs Repository bekommen die Restzeit. A09 Quellen ohne freie Lizenz (frei: gemeinfrei, CC BY, CC BY-SA)
  machen Teil 1 nicht mehr zu „freien Wissensbeständen“ unter CC BY-SA 4.0; der Hinweis nennt sie, Eintrag und Baustein
  tragen keine Facette `Zugang`, die der Dienst nicht kennt, und der Lint meldet sie. A10 ein schreibendes Profil mit
  Rückfall in einzelnen Bausteinen nennt sie im Hinweis `topic-scope`. A11 ein unlesbarer Cache-Eintrag ist ein
  Fehltreffer. Offen und Jans Entscheidung, weil sie Profile verändern und Messungen brauchen: A01 (ausdrückliches „kein
  Kandidat passt“ der Artikelwahl lässt bisher den Artikel der Regeln stehen, wie im Modul beschrieben), A02 (die
  Artikel der Frage N gehen ohne Trefferprüfung in den Korpus, D63, gemessen in M37/M39), A05 (ohne Hauptartikel kein
  Kompendium, auch nicht aus der Wissens-Sammlung) und A06 (Teil 2 sucht mit Artikeltitel und Untertiteln, die seinen
  Stamm tragen, nicht mit den Gruppenmitgliedern). Die Betriebshinweise O01–O03 beschreiben bewusste Vorgaben (D67,
  `API_KEYS`) und Grenzen je Worker; keine Änderung.
- **D79 (2026-10-03)** Audit-Nachgang (Jan: „A02 ja, A05 und A06 umsetzen mit Prüfungen ob dies Verbesserungen
  bringt. Generell bei Funktionsänderungen prüfen bevor wir was einbauen.“). Gemessen im Ablauf des Dienstes, LLM über
  OpenAI direkt mit `gpt-6-luna` (Jan: gleiches Verhalten wie über die b-api, andere Abrechnung; das Messskript leitet die
  Anfragen um, der Dienst bleibt unverändert). Keine der drei Änderungen bringt eine Verbesserung, keine ist gebaut:
  A02 ein Link-Filter für die Artikel der Frage N nähme 33 passende Teile, um einen unpassenden zu entfernen (M54); A06
  die Teile von N als Suchwörter für Teil 2 brächten zu 27 % passende Treffer und verdrängten zu 44 % passende (M55);
  A05 ein Teil 1 nur aus der Wissens-Sammlung druckte für vier verschiedene Themen dasselbe, darunter Werbung und
  Seitenreste, und ohne Hauptartikel bleibt ohnehin nur `llm-free`, die LLM-Profile finden über N einen Artikel (M56).
  Gebaut: Die Facette `Zugang` gilt für jede CC-Lizenz, ein gemeinfreies Werk und „frei zugänglich (keine OER-Lizenz)“;
  der Lizenzhinweis bleibt (D78), die Warnung der fehlenden Facette nur bei unbekanntem Zugang (Jan folgt der
  Empfehlung). Ebenfalls von Jan: kein Tagesbudget als Schutz empfehlen (bei starker Nutzung wäre der Dienst
  unerreichbar; `LLM_DAILY_TOKEN_BUDGET` bleibt abschaltbar, Vorgabe aus), die Abrechnung der Modelle läuft in der
  b-api und nicht in der App, der Testserver ist bewusst offen. Offen bleibt A01 mit dem Nebenbefund von M56: In
  `llm-free` landete die Volltextsuche bei 8 von 30 Themen auf einem fremden Artikel.
- **D80 (2026-10-03)** Teil 2 zeigt nach der KI-Prüfung nur einzeln, was passt, und sucht nicht mit zu allgemeinen
  Nebenwörtern (Jan zu den Vorschlägen aus M57/M58: „lehrpläne mit ki note 2, häufigkeit mit schwelle … usw.“).
  (1) Mit `curriculum_check=llm` (die `best-quality`-Profile) steht nur einzeln, was die Prüfung mit 2 bewertet; was
  sie mit 1 bewertet, berührt das Thema nur am Rand und zählt in der Bündelzeile seines Bereichs („das Thema wird dort
  nur am Rand berührt“; ohne Bewertung bleibt die Regel von D58). Gepoolt über M57/M58 steigt der passende Anteil der
  einzeln gezeigten Elemente bei gewöhnlichen Themen von 76 auf 88 %, bei Gruppen von 50 auf 67 %, bei Aspekten von 21
  auf 26 %; in die Bündelzeile rücken 6 bzw. 12 % der passenden. (2) Ein Suchwort aus Alias, Untertitel oder
  Bindestrich-Teil des Artikels, das im ganzen Lehrplan-Cache mehr als `LEHRPLAN_GENERIC_WORD_HITS` Elemente trifft
  (Vorgabe 1.000; „Verfahren“ 4.296, „Musik“ 3.978, „Teile“ 2.567, „Gruppe“ 2.291), sucht Teil 2 nicht; der Titel
  selbst bleibt immer, `0` sucht jedes Wort. Offline an M57 senkte das das Unpassende bei Gruppen von 35 auf 19 %
  (`llm-free`), 18 auf 14 % (`balanced`) und 9 auf 5 % (`best-quality`), ohne ein passendes Element zu verlieren; mit
  500 fielen „Säure“ und „Strom“ und 17 bis 22 % der passenden Elemente gewöhnlicher Themen weg. Teil 2 und die
  Lehrplan-Suche im Themenmodus nennen solche Wörter unter `generic_keywords`; Wörter, die ein Aufrufer im Modus
  `keyword` schickt, sucht sie wie gesendet. Kosten im echten Cache: im Median 7 ms je Anfrage (eine Zählung je
  Nebenwort); ein allgemeines Wort 0,1 bis 0,4 s, die die eigentliche Suche danach nicht mehr für es ausgibt.
- **D81 (2026-10-03)** Der Denkaufwand gilt je KI-Frage (Jan: „prüfe wo man das reasoning überall abschalten kann um
  zeit und kosten zu sparen … wenn der qualitätsverfall gering ist könnten wir reasoning deaktivieren“). Gemessen in M59:
  Ohne das Denken des Modells (`reasoning_effort=none`) wählten die Frage N und die Artikelwahl dieselben Artikel (91 und
  93 von 94 Gold-Anfragen), die Lehrplanprüfung bewertete gleich (Note 2 passt 81 statt 82 bis 86 %), Themenformulierung
  und QA-Paare blieben gleichwertig, in etwa der halben Zeit (N 2,4 statt 4,4 s, Lehrplanprüfung 4,6 statt 10 s je
  Anfrage). Das Schreiben verlor deutlich (`best-quality-generated`: Vollständigkeit 2,50 statt 3,56, bei Aspekten 1,50
  statt 3,67; `best-coverage-generated` 4,39 statt 5,00), die Zuordnung 4 bis 8 Punkte F1, `/entities` ein Viertel der
  passenden Verknüpfungen (gefunden 63 statt 84 %), die Artikelwahl eines Materials drei bis acht von 31 klaren
  Fällen. Deshalb kein generelles Abschalten: `LLM_REASONING_EFFORT` bleibt `low` für jede Frage, die
  `LLM_REASONING_EFFORTS` nicht nennt; ausgeliefert nennt sie die fünf gleich guten mit `none`
  (`topic_articles`, `article_choice`, `curriculum_check`, `topic_wording`, `qa_pairs`). Jeder Aufruf nennt dafür seinen
  Prompt; eine neue oder ungemessene Frage denkt also weiter. Der Start warnt bei einer Frage, die der Dienst nicht
  stellt, und bei einem unbekannten Aufwand. Die Absatzauswahl (Jans Vorschlag: Kategorienschema zeigen, mehrere Absätze
  je Aufruf) ist der KI-Zuordner von D34 schon; er bekommt 250 statt 400 Zeichen je Absatz: gleiche Güte mit `low`
  (micro-F1 0,796 statt 0,794) bei 13 % weniger Tokens, und ohne Denken stabiler (macro-F1 0,676 statt 0,609).
  `paragraph_assignment=none` in `LLM_REASONING_EFFORTS` halbiert seine Zeit für 4 Punkte micro-F1.
- **D82 (2026-10-03)** `best-quality-generated` ist das Standardprofil (Jan: „im ui und den muster env bitte das profil
  best-quality-generated zum standard machen“). Die Prüfansicht wählt vor, was der Server ohne Profil nimmt
  (`PRESET_DEFAULT`), also gelten Code-Vorgabe und `.env.example` gemeinsam (D68: Muster und Code bleiben gleich); ohne
  LLM läuft eine Anfrage ohne Profil weiter mit `llm-free`. Eine Anfrage ohne Profil schreibt damit jeden Baustein mit
  dem LLM und braucht in M59 rund 37 s und 77.000 Tokens statt 4 s und 600 Tokens (`balanced`); wer das nicht will,
  setzt `PRESET_DEFAULT=balanced`. Die Profilbeschreibungen der API markieren `best-quality-generated` als Vorgabe.
- **D83 (2026-10-03)** Formeln, die das LLM in LaTeX schreibt, stehen als Text im Kompendium (Jan, mit einem
  Bildschirmfoto der Prüfansicht: „prüfe im ui auch die darstellung von formeln“; dort stand
  `\(n_1\sin\theta_1=n_2\sin\theta_2\)`). Das Modell schreibt Formeln zwischen `\(` `\)`, und das Escapen
  für Markdown zeigte jeden Backslash. `app/synthesis/formulas.py` macht daraus vor der Belegprüfung lesbaren Text mit
  Unicode: Indizes und Exponenten als Tief- und Hochzeichen, wo Unicode sie hat, griechische Buchstaben, Operatoren
  mit Abständen, Funktionen, Brüche, Wurzeln, `\,` als schmales geschütztes Leerzeichen - „n₁ sin θ₁ = n₂ sin θ₂“,
  „6 CO₂ + 6 H₂O + Lichtenergie → C₆H₁₂O₆ + 6 O₂“. So liest es sich in der Prüfansicht, im Markdown für Endkunden und
  im JSON ohne Formelsatz. Geprüft an den 36 Texten von M59 (M60): 48 Formeln in vier Texten zu Optik und
  Photosynthese, alle ohne LaTeX-Rest. Eckige Klammern um Text („[ababbcbc]“) bleiben Text; Dollarzeichen werden nicht
  als Formel gelesen. Formeln aus Wikipedia nimmt der Dienst weiter nicht in den Korpus (MathML wird verworfen).
- **D84 (2026-10-03)** Formeln aus Wikipedia stehen als Text im Korpus (Jan: „formeln aus wikipedia sollten erhalten
  bleiben - bitte integrieren“). Das Archiv hält jede Formel als MathML mit ihrem LaTeX als alttext; der Parser verwarf
  beides, und im Text blieben Löcher („Übliches Formelzeichen ist .“, eine leere Formelspalte in der Tabelle der
  Körper bei *Volumen*). `plain_latex` (`app/synthesis/formulas.py`) schreibt den alttext mit dem Leser von D83 als
  Text und kennt dafür mehr: Umgebungen (ausgerichtete Gleichungen, Matrizen, Fallunterscheidungen) als eine Zeile mit
  Semikolons, die Zahlbereiche (ℝ, ℕ), Akzente (v̄, M̅X̅), die Chemie von mhchem, „over“ und „choose“ und die Zeichen
  der Artikel. Eine Formel mit einem Befehl, den er nicht kennt, bleibt wie bisher draußen, statt einen Namen ohne
  Backslash zu drucken: 45 von 10.006 Formeln aus 80 Schulartikeln (M61), meist mit Anmerkungsklammern
  (`underbrace`, `overset`). Der Parser (`app/sources/zim/html.py`) setzt die Formel dort ein, wo der Artikel sie hat;
  eine Formel auf eigener eingerückter Zeile hängt er an den Absatz davor („Das Gesetz lautet: …“), denn allein war sie
  für die Segmentierung zu kurz und die Einleitung mit Doppelpunkt ein Fragment; mehrere solche Zeilen trennt ein
  Semikolon. In den 80 Artikeln fallen die Löcher von 1.593 auf 124, 3.331 von 3.847 Gleichungen stehen in Absätzen,
  die in den Korpus kommen (vorher keine), und diese Artikel geben 5.770 statt 4.624 Absätze in den Korpus, weil ihre
  Einleitungen jetzt ganze Sätze sind.
- **D85 (2026-10-03)** Audit A01: Sagt die KI-Artikelwahl, dass keiner der Kandidaten passt, fällt auch der Artikel
  der Regeln weg (Jan: „wenn die ki sagt der artikel passt nicht sollten sie wahrscheinlich raus weil wir sonst falsche
  artikel risikieren oder ? prüfe das mit tests nach“). Gemessen an 215 Themen (M63, `balanced` und `best-quality`,
  OpenAI direkt): Das Urteil fiel bei 4 und 5 Themen, nur bei mehrdeutigen Einzelwörtern ohne Fach, und der behaltene
  Artikel war eine zufällige erste Bedeutung - dreimal unpassend („Stamm (Familienname)“, „Funktion (Objekt)“, „Netz
  (Textilie)“), viermal vertretbar („Leiter (Gerät)“, „Elektrische Spannung“, „Schloss (Architektur)“, „Bank“). Jetzt
  nimmt die Übersicht der Frage N den Platz ein, wenn das Archiv sie als Artikel hat („Funktion (Mathematik)“,
  „Kreditinstitut“); sonst hat das Thema keinen Artikel, und die 404 sagt, dass nach dem LLM keiner passt, rät zu einem
  Fach oder einem genaueren Thema und nennt die verworfenen Artikel unter `resolution.alternatives`. Der Bericht der
  Artikelwahl hat dafür `rejected`. Keine Gold-Anfrage bekam das Urteil (91 und 92 von 94 richtig wie zuvor).
  Nachtrag (Release 2.12.1): Dasselbe gilt, wenn das LLM statt eines Kandidaten einen Titel nennt, den das Archiv
  nicht als Artikel hat; der Prompt verlangt einen Titel nur zusammen mit „wahl“: 0. Live über die b-api nannte es
  bei „Funktion“ den Namen der Begriffsklärung, und *Funktion (Objekt)* blieb; jetzt nimmt *Funktion (Mathematik)*,
  die Übersicht der Frage N, den Platz.
- **D86 (2026-10-03)** Der KI-Zuordner denkt weiter (Jan: „ki zuordner wäre ein großer zeitgewinn - aber wir sollten
  den qualitätsverlust nochmal genauer prüfen“). Ohne Denken liegt er am Gold in jedem von vier Läufen unter jedem mit
  (micro-F1 0,745 statt 0,788, Intervall der Differenz −7,8 bis −1,5 Punkte), legt mehr Absätze als „keiner“ ab und
  verwechselt *Entwicklung & Ausblick* mit *Fachinhalte*; in den Texten von `best-quality-generated` sinkt die Passung
  um 0,28 (Intervall −0,47 bis −0,06), bei Aspekt-Themen auch Nutzen und Vollständigkeit um 0,3 (M62). Eine Anfrage
  wäre 5,4 s schneller (28 → 23 s). `paragraph_assignment` bleibt in `LLM_REASONING_EFFORTS` auf `low`; wer Tempo
  vorzieht, setzt es dort auf `none`.
- **D87 (2026-10-03)** Eine Regel für die Stämme eines Themas (Audit KO-11, Jan: „restliche todo aus den audits mit
  abarbeiten“). Drei Regeln bildeten sie: `topic_stem`/`TopicMention` für die Prüfung, ob ein Absatz oder ein Treffer
  vom Thema handelt, `_stems` in `related.py` für die Rangfolge der verlinkten Nebenartikel (jedes Titelwort, bis fünf
  Buchstaben ganz, ein „eine“ am Anfang als Stamm) und `title[:5]` im Glossar („Der Prozess“ gab „der p“, und *Der Pate*
  wurde ein Unterbegriff). Jetzt gilt `word_stem` überall: ein Artikel am Anfang zählt nicht, ab fünf Buchstaben fällt
  der letzte weg. Die Rangfolge nimmt die Stämme aller Titelwörter (`title_stems`, der Klammerzusatz zählt mit, ein
  Stamm im Kompositum zählt, *Mondfinsternis* für „Mond“), die Prüfung im Absatz das erste Titelwort mit der Regel für
  kurze Wörter (KO-29), das Glossar den Themenstamm ab vier Buchstaben. Gemessen (M66): An 81 Themen änderte sich ein
  Korpus (*Zelle (Biologie)*: *Zellteilung* statt *Membran*), am Gold nichts (macro-F1 0,460, micro-F1 0,672).
- **D88 (2026-10-03)** Drei Faktoren der Zuordnungsregeln sind gestrichen (Audit WA-02; Jan: „restliche todo aus
  den audits mit abarbeiten“). M44 fand am Gold zwei ohne Wirkung und einen, der kostet; an 81 weiteren Themen (M65)
  verschoben `SUBAREA_BOOST` und `PREFERRED_SOURCE_BOOST` 3 von 11.799 Absätzen, `EXCLUSION_FACTOR` (ein Wort aus
  „gehört nicht hinein“ eines Bausteins in Überschrift oder Text) 55, von denen zwei blinde Gutachter 25 ohne ihn
  besser und 17 mit ihm besser zugeordnet fanden. Mit ihnen gehen die Ausschlusswörter (`exclusion_terms`); das
  LLM liest „gehört nicht hinein“ weiter in seinem Prompt (D34). Am Gold steigt macro-F1 vor dem Budget von 0,460 auf
  0,467, im gedruckten Text von 0,288 auf 0,299.
- **D89 (2026-10-03)** Teil 2 sucht weiter mit Titel, Aliassen und Untertiteln des Hauptartikels (Jan: „suchbegriffe
  und themen für teil 2 testen“). Gemessen (M64) an den 57 Themen von M57, gepoolt mit M57 und M58: Die Schreibweise der
  Schule für den Titel nennt N fast nie anders; die Suchbegriffe von N, als ganze Wörter und auf ihre Fächer begrenzt,
  verschlechtern gewöhnliche Themen und Gruppen (`best-quality`, Gruppen: passend −12 Punkte) und helfen Aspekten nur
  im Rauschen; das angefragte Thema als weiteres Suchwort ändert gewöhnliche Themen und Gruppen nicht und hebt Aspekte
  um 3 bis 9 Punkte, mit Intervallen bis 0. Nichts davon ist gebaut; der Engpass der Aspekt-Themen bleibt der
  Oberbegriff als Hauptartikel.
- **D90 (2026-10-03)** Themenauflösung und Korpusbau liegen in `app/knowledge` (Audit AR-03 und WA-01; Jan:
  „restliche todo aus den audits mit abarbeiten“). `ZimRegistry` hält nur noch die Archive; `resolve_topic` steht in
  `app/knowledge/resolution.py`, `build_corpus` in `app/knowledge/corpus_sources.py`, beide als Funktionen, die die
  Registry bekommen. `app/sources/zim` importiert `app/knowledge` nicht mehr, die Richtung ist eine. `build_corpus`
  (Komplexität 26, die einzige über 20) ist in Schritte geteilt: Hauptartikel, Zwilling, verlinkte Nebenartikel,
  Volltexttreffer, je höchstens 10; dabei ging auch `handle_starttag` des Parsers, durch D84 auf 21 gestiegen, auf 18
  zurück. Verhalten gleich: Auflösung, Quellen und Absätze von 200 Themen in `llm-free` und die Zuordnung am Gold sind
  vor und nach dem Umzug byteweise dieselben.
- **D91 (2026-10-04)** Externes Audit vom 03.10. (Stand 2.11.0) geprüft (Jan: „falls befunde bestätigt werden bitte
  selbstständig … beheben. bei verbesserungsvorschlägen prüfen und bewerten und dann entscheidungsgrundlage
  darstellen“); Bericht mit Prüfstand und Entscheidungsgrundlage in `docs/audits/2026-10-03-audit.md`, Abschnitt 14.
  Behoben: Ein Satz der Modellwissensprüfung zählt nur noch als geprüft, wenn die Antwort ihn behält, streicht oder
  berichtigt, sonst als `unchecked` (F06); eine am Seitenlimit oder an einer doppelten Seite gekürzte Sammlungsliste und
  eine nicht lesbare Untersammlung nennt Teil 3 mit Grund, auch aus dem Cache und in `summary.incomplete_reasons` (F07);
  der Filter der Materialtexte erkennt Einwilligungstexte daran, dass die Seite Cookies einsetzt oder wie ein Dialog
  spricht, und an den Formeln eines Einwilligungsdialogs statt am Wort „cookie“; ein Einzeiler verliert nur die Sätze
  des Hinweises (F08, M68: 154 statt 1 Zeile in 151 Texten, kein Fachtext); eine Teilregeneration prüft den Alttext vor
  den Archiven und jedem LLM-Aufruf, lässt die Sätze nur für neue Bausteine wählen und zählt, was behaltene Bausteine
  drucken, als gedruckt (F13); die CI prüft mit `ruff check .` wie dokumentiert (F16). Gemessen und nicht gebaut: Regeln
  für Verneinung und Vorzeichen in der Belegprüfung (F01, M67: 0,3 % der belegten Sätze widersprechen ihrem Beleg, die
  enge Regel traf nur richtige Sätze, die weite für etwa 9 Widersprüche rund 290 richtige), ein Anteil des Korpusdeckels
  für Nebenquellen (F02, M69: der Deckel greift bei 8 von 210 Themen und trifft dann Volltexttreffer, nie den
  Hauptartikel), die Themenformulierung vor der Artikelwahl (F05, M70: in best-quality-generated kein 404, 18 von 20
  Artikeln gleich). Dokumentiert: Ausfall des Budgetspeichers (F10), Kandidaten der Satzauswahl (F14), Reichweite von
  `REQUEST_TIMEOUT_S` (F15); F09 und F11 sind Verhalten wie gewollt, F03, F04, F12, F17 und die Vorschläge der
  Abschnitte 5 bis 9 liegen bei Jan. Ein unabhängiger Review der Korrekturen fand drei Mängel der ersten Fassungen (F06,
  F08, F13), alle behoben; Bericht, Abschnitt 14.
- **D92 (2026-10-08)** Die Empfehlungen der Entscheidungsgrundlage zum Audit vom 03.10. gemessen und, wo sie trugen,
  gebaut (Jan: „deine empfehlungen testen und dann umsetzen“), dazu der Ort einer Sammlung im Themenbaum (Jan: eine
  Sammlung heißt im Themenbaum oft nur „Grundlagen“; Kontext ja, aber „trennscharf … und nicht zuviel reingebracht
  wird, was eher bei anderen sammlungen im baum liegt“). Gebaut: Gibt eine Sammlung das Thema (`node_id` oder
  `collection_id` ohne `topic`), liest der Dienst die Sammlungen darüber bis unter das Fachportal und, wo ein LLM sie
  hört, ihre Untersammlungen, die Titel ihrer ersten acht Materialien und ihre Nachbarn; den Baum eines Knotens ohne
  Zugangsdaten wie den Knoten selbst. Die Frage N hört diesen Ort nach dem Titel, die Nachbarn ausdrücklich als nicht
  gemeint (M71: Note 3,5 bis 4,0 statt 1,9 bei neutralen Titeln, 3,9 bis 4,3 statt 2,8 bis 2,9 bei sprechenden), und
  die schreibenden Profile formulieren das Thema mit ihm (3,8 statt 3,4 bis 3,5 und 4,7 statt 4,4). Ein Titel aus
  Wörtern, die keinen Gegenstand nennen („Grundlagen“, „Einführung“, „Methoden“, „Anwendungen“ …), steht für die
  nächste sprechende Sammlung darüber, ohne Zusätze in Klammern, sonst für das Fach: Die Regeln lösen sie auf (gebaut
  3,3 statt 1,2 bei den Sammlungen, wo das von der ersten Messung abwich), mit LLM führt die Übersicht, die N nennt,
  und die Überschrift heißt „Grundlagen (Kernphysik)“ (2,4 statt 1,1). Bei sprechendem Titel bleibt der Titel, denn
  dort schadete die Sammlung darüber; Formate von Material („Experimente“) gelten nicht als neutral, und eine
  Formulierung, die selbst keinen Gegenstand nennt, verwirft der Dienst. `audit.topic_tree` zeigt, was gelesen wurde,
  was das Repository nicht gab und was für den Titel stand; die Prüfansicht nennt es unter „Thema und Artikel“. Ohne
  LLM findet eine Frage oder ein Satz ihren Artikel über die Stichwörter, wo die Regeln nur raten oder nichts finden
  (M73: 43 bis 45 statt 22 bis 24 von 60 Fragen passend). Antworten von edu-sharing und der b-api liest der Dienst nur
  bis zu einer Größe (F12), der Filter der Materialtexte erkennt Cookie-Hinweise auch mit dem Verb vor der Website
  (M74), und eine Knoten-ID mit einem Zeilenumbruch dahinter gilt nicht mehr als Knoten-ID. Gemessen und nicht gebaut:
  eine Passungsprüfung der Artikel, die N nennt (F04, M72: 4 bis 5 von 277 passen nicht), ein eigener Weg für
  Aspekt-Themen (M72: zum Aspekt fehlt meist der Artikel; dort bleibt `best-coverage-generated`), ein Filter
  wiederholter Absätze in Materialtexten (M74: kein Seitenrest gedruckt). F09 (If-Match) bleibt offen, solange keine
  gleichzeitigen Bearbeiter von Templates genannt sind. Ein unabhängiger Review des Baus fand sieben kleinere Mängel und
  vier Kleinigkeiten, alle behoben: die Übersicht führte bei neutralem Titel nur mit Ersatz, die schreibenden Profile
  hörten den Baum nicht, der Baum eines Knotens kam mit dem Konto, die Eltern-ID ließ einen Zeilenumbruch durch, der Pfad
  wurde auch gelesen, wo nichts ihn brauchte, fehlende Teile standen nur im Log, ein Test konnte nicht scheitern.
- **D93 (2026-10-08)** Zeit, Tokens und Ausfälle des LLM (Punkt 15 der Entscheidungsvorlage, M75 bis M78; Jan: „die
  empfehlungen kann man umsetzen“, die Teil-2-Prüfung „nochmal genauer nachmessen“, die Zuordnung der schreibenden
  Profile nicht auf Regeln umstellen, weil das die Güte senkt, aber „zumindest beim zeitfaktor sollten doch auch mit
  llm verbesserungen möglich sein“, „zeitgrenzen anheben … generell damit es nicht schief geht“, und „fälle einplanen
  bei denen eine llm rückmeldung fehlschlägt oder nicht sauber geparst werden kann“). Gebaut: Wie viele LLM-Aufrufe ein
  Worker zugleich stellt und wie lange eine Anfrage dauern darf, hängt am Anbieter (openai 20 und 300 s, academiccloud
  2 und 600 s); `LLM_MAX_CONCURRENCY` und `REQUEST_TIMEOUT_S` überschreiben beide, leer gilt die Vorgabe des Anbieters,
  `API_STOP_GRACE_PERIOD` folgt mit 330 s. Teil 3 beginnt mit der Anfrage, Teil 2, sobald das Thema vorbereitet ist,
  beide neben Teil 1; eine Anfrage, die in Teil 1 scheitert, wartet nicht auf sie, und `audit.duration_ms` nennt die
  Dauer der ganzen Anfrage, weil die Schritte sich nun überlappen. Die Zuordnung antwortet in Zeilen
  (`p12 fachinhalte 8`) statt in einem JSON-Objekt (Prompt Version 3; M77: Güte in der Streuung, 16 % weniger Ausgabe,
  ein Fünftel bis knapp ein Drittel weniger Zeit, kein ausgelassener Absatz); ein JSON-Objekt liest der Dienst weiter.
  Nach dem Bau (M78) braucht `best-quality` 15,1 statt 20,4 s, `best-quality-generated` 29,8 statt 33,9 s;
  `best-coverage-generated` gewinnt in Zuordnung und Teil 2 rund 6 s, die ein langsamerer Anbieter beim Schreiben in
  M78 fast aufbrauchte. Beim Schreiben gilt eine Antwort, die ein JSON-Objekt oder eine Liste ist, nicht als Text, und
  eine Antwort, die das Ausgabelimit abschnitt, verliert den Satz, in dem sie abbrach (`cut_off` im Audit); in den
  Profilen mit Modellwissen standen beide bisher als gekennzeichnete Sätze im Text. Ein Test beantwortet jede Frage des
  Dienstes in jedem Profil mit LLM und an jedem Endpunkt, der fragt, mit acht Arten kaputter Antworten: nie ein Fehler,
  jeder Rückfall mit Grund im Audit. Nicht gebaut: ein Deckel für die Teil-2-Prüfung (M76: jedes Element, das er
  strich, hatte die Note „passt“), kleinere Stapel der Zuordnung (M75: schlechter und teurer), die Regel-Zuordnung in
  den schreibenden Profilen (Jan), eine längere Haltezeit des Caches (M75: wirkte nicht), Absagen des Modells an
  Wörtern zu erkennen (unzuverlässig; in den gespeicherten Messtexten kam keine vor). Ein unabhängiger Review des Baus
  fand einen schweren Mangel und sechs kleinere, alle behoben: Beim Kürzen einer abgeschnittenen Antwort gingen
  Belegnummern nach dem Punkt verloren („Satz. [1]“), und eine vollständige Antwort galt als abgebrochen; JSON in einem
  Code-Zaun, `null` und eine abgeschnittene Liste galten als Text; die Tests der kaputten Antworten prüften nur den
  Status; bei academiccloud verbrauchte das Warten auf einen der 2 Plätze das eigene Fenster eines Aufrufs
  (`LLM_TIMEOUT_S`), und ein Timeout danach sperrte die b-api im Worker für 60 s - jetzt wartet ein Aufruf so lange,
  wie seine Anfrage Zeit hat, und der Schutzschalter zählt nur die Zeit, die er wirklich hatte; nach einem Fehler in
  Teil 1 arbeiteten Teil 2 und 3 weiter, jetzt endet ihre Zeit mit der Anfrage, und ihre Fehler stehen im Log; die
  Zuordnung las von „0.8“ nur die erste Ziffer; das Dauer-Histogramm endete bei 120 s, 14 Messskripte lasen die
  Einstellungen, die jetzt leer sein dürfen. Gemessen (M79): Teil 1 und 2 teilen sich das Budget auch beim breitesten
  Thema ohne Rückfall.
- **D94 (2026-10-08)** Offene Befunde und ein Review aller Änderungen des Tages (Jan: „beachte das bei vorliegen von
  lehrplänen anderer bildungsbereiche oder bundesländer das budget für teil 2 eventuell nicht reicht - aber wir
  möglichst nichts verlieren wollen. behebe alle offenen befunde“, `API_STOP_GRACE_PERIOD` 630 s, „mach bitte nochmal
  ein review aller heutigen codeänderungen“). Gebaut: Die KI-Prüfung von Teil 2 rechnet aus einem eigenen Budget,
  `LLM_MAX_TOKENS_CURRICULUM_CHECK` (400.000), neben dem der Anfrage. Unbewertet ging nie ein Element verloren, es
  blieb nach den Regeln stehen; die Gefahr war, dass Teil 2 neben Teil 1 dessen Budget aufbrauchte. Die Prompts
  blieben, eine Messung braucht es nicht, Tests decken die Erschöpfung ab. `API_STOP_GRACE_PERIOD` hat die Vorgabe
  630 s. Aus den Audits: If-Match für Templates (F09), eine Antwort der Trefferprüfung ohne Note als Rückfall, „seit dem
  17.“ als unvollendet, JSON-Logs (OPS-03), keine Pakete mehr, die einander importieren (A-01), der Dienst wird in
  `app/wiring.py` gebaut (A-03), die Quellen schreiben ihr Markdown mit `app/markup` (A-04), Tests der Fehlerpfade der
  Kommandozeile (T-03, die CLI-Module zu 99 bis 100 % abgedeckt), Änderungsprotokoll und CONTRIBUTING (DOC-06), die
  letzten Zahlen ohne Messung gemessen (WA-02, M80, ohne Änderung: `MIN_CHAR_SIMILARITY` 0,1 und `MAX_MENTIONS` 16 heben
  das Gold und werden erst blind beurteilt, `TOPIC_WORD_IN_TITLE` wirkt nie, `MAX_LOOKUPS` 80 verdoppelte die Akteure
  für rund 2 s). Das Review lief mit sechs unabhängigen Prüfern über alle Änderungen von D92 bis D94, jeder Befund am
  Quelltext nachgeprüft und mit zuerst rotem Test behoben: Eine komprimierte Antwort wurde vor ihrer Grenze entpackt
  (gestapeltes gzip 558 MiB aus 590 Byte); die Stichwörter einer Frage liefen durch Vorschläge und Volltextsuche, deren
  Treffer nie zählten (1.462 Suchen für ein langes Thema); JSON-Logs erfassten weder uvicorn noch die Updater; eine
  abgeschnittene Antwort verlor den fertigen Satz vor einem, der klein oder fett begann; ein Skript importierte einen
  verschobenen Pfad, und `mypy app scripts tests` war rot. Dazu: If-Match über Löschen und Neuanlage, ein wartender
  Aufruf, dessen Anfrage endete, die Frist der Knotenvorschau, der Leser der Zuordnung (mehrere Angaben je Zeile,
  Tabellen, Bemerkungen), JSON hinter einer Einleitung und in Codezäunen, unsichtbare Zeichen, Cookie-Hinweise in
  umgedrehter Wortfolge, der Themenbaum ohne Pfad, Architekturtests, die relative Importe und Ringe nicht sahen. Aus
  den Altbefunden der Prüfer: Ein unerwarteter Fehler in Teil 2 oder 3 verwirft Teil 1 nicht mehr, „im 18. Jh.“ ist
  ein Satz, tief verschachteltes JSON bricht keine Wissens-Anfrage, der JSON-Leser der Antworten ist linear. Offen bei
  Jan: die beiden Werte von M80 zum blinden Urteil, `MAX_LOOKUPS`, die Antwortgrenzen (gemessen an einer Sammlung).
- **D95 (2026-10-08)** Die letzten Audit-Befunde und eine Prüfung des Loggings (Jan: „offene audit befunde lösen“,
  „prüfen wie gut und vollständig das logging app ist und ob es nachbesserungen braucht - wenn ja selbstständig
  umsetzen“). Aus dem Audit vom 18.09.: Über der Treffergrenze der Lehrplansuche kommen die Lehrpläne innerhalb einer
  Rolle reihum dran (D-03; M81: keines der 81 Themen erreicht die Grenze, „Arbeit“ behält 1.778 statt 1.762 von 1.878
  Lehrplänen); `uvicorn` ohne das Extra `standard` (DEP-02); die README der Messskripte sagt, wie man nachmisst (T-02);
  libzim unter Last geprüft (M81: 162 parallele Anfragen, kein Text anders als nacheinander); API-02 und M-03 sind durch
  AP-01 und WA-06 entschieden, die Wartezeiten von T-04 nachgeprüft. Damit ist aus den Audits nichts mehr offen außer
  dem, was bei Jan liegt. Das Logging prüften drei unabhängige Prüfer (29 verschiedene Befunde,
  [Bericht](docs/audits/2026-10-08-logging.md)); alle sind behoben, jeder mit zuerst rotem Test, bis auf vier, die mit
  Grund im Bericht stehen. Am wichtigsten: uvicorns Zeilen tragen auch im Format `text` Zeit, Logger und Anfrage-ID,
  jede Anfrage schreibt eine Zeile mit Status und Dauer (Proben nicht), jedes Kompendium eine mit Profil, KI-Anteil
  und Rückfällen nach Ursache (WARNING bei Zeit oder Budget), der Schutzschalter meldet seine Wechsel statt jedes
  Aufrufs, ein unerwarteter Fehler steht einmal mit seiner Ursache im Log, jede Antwort mit 5xx nennt ihre Ursache, die
  Updater melden Fehlschläge mit Namen und Ursache, Downloads ihren Fortschritt, und das Log geht nach stderr.
- **D96 (2026-10-09)** Die Ergebniszeile eines Kompendiums auch für `/qa`, `/entities`, `/knowledge` und die
  Lehrplansuche (Jan: „wie empfohlen umsetzen“; im Logging-Bericht als H2 zunächst nicht gebaut). Dafür: Jans Regel,
  einen Rückfall mit Grund sichtbar zu machen, gilt so auch im Log und für jeden Endpunkt gleich; seit D95 steht ein
  Aufruf, den der Schutzschalter zurückhält, nur auf DEBUG, und eine schwache Antwort dieser Endpunkte ließ sich dem
  Schutzschalter nur über die Uhrzeit zuordnen. Dagegen: eine Zeile mehr je Anfrage mit KI, teils doppelt zur Antwort
  und zu Prometheus. Gebaut schlank: eine gemeinsame Funktion in der Form der Kompendium-Zeile, ohne Teile und ohne
  Dauer (die nennt die Zeile der Anfrage), nur für Anfragen, die ein LLM verlangten; sie ersetzt die Rückfallzeile von
  `/qa`, und jede Ergebniszeile trägt im JSON das Feld `answer`. Dabei zwei Lücken der Kompendium-Zeile geschlossen:
  Von der Artikelwahl las sie nur deren eigenen Rückfall, nicht die der Trefferprüfung und der Artikelfrage (D63), und
  ein fehlendes LLM, das nur eine Stufe nannte, zählte als Fehler der b-api und blieb eine INFO; es ist jetzt die
  Ursache `unavailable` und macht die Zeile zur WARNING mit dem Grund.
- **D97 (2026-10-09)** Das Routing der b-api als Provider `router` (Jan: „die b-api unterstützt ab sofort ein optionales
  provider übergreifendes routing … als extra provider … die verwaltung der routen selbst wollen wir nicht integrieren –
  wir gehen davon aus das später eine globale route oder eine schlüsselbezogene route im vorfeld angelegt wurde“).
  `B_API_PROVIDER=router` schickt jede KI-Frage an `/api/v1/llm/router/chat/completions`, mit dem Namen der Route im
  Feld `model`: `B_API_ROUTE`, ohne Eintrag eine Route, die wie `B_API_MODEL` heißt (der Umstiegsweg der b-api-Doku).
  Der Router reicht die Anfrage unverändert an ein Modell der Route; darum bestimmt weiter `B_API_MODEL` die Parameter,
  und eine Route muss Modelle dieser Familie bündeln. Die Modellprüfung sucht die Route in `/router/models`;
  `provider/modell` ohne Route steht dort nie und gilt ungeprüft. Was keine Wiederholung heilt, stoppt die Aufrufe mit
  dem Grund, statt jede Frage einzeln scheitern zu lassen oder sie bei 503 bis zu dreimal zu versuchen (im Test der
  b-api kam dieselbe Antwort nach 15 s): eine unbekannte oder abgeschaltete Route (400) und ein Modell ohne Preis oder
  ohne Chat (503) für zehn Minuten, kein aktives oder erreichbares Modell (503) für eine Minute. Das Log nennt einmal je
  Modell, wer hinter der Route antwortet, und bei einer Route aus einer anderen Parameterfamilie die Ursache; `/health`
  und Frontmatter nennen die Route. Vorgaben je Provider wie `openai` (20 Aufrufe, 300 s). Verworfen: die Familie aus
  `GET /router/routes` lesen (braucht das Recht `LLM_ROUTE_MANAGE`, das nicht in Schlüssel von Anwendungen gehört) und
  ein eigener Schalter für die Familie (doppelt zu `B_API_MODEL`). Geprüft auf Staging mit Jans Schlüssel und einer
  eigenen Route `kompendium-test` (`gpt-6-luna`, Reserve `gpt-5.6-luna`, M83): praktisch dieselben Tokens wie direkt
  über `openai`, je Aufruf kein messbarer Aufschlag (Median 0,82 gegen 0,86 s), die Reserve antwortet bei abgeschaltetem
  Hauptmodell, und eine fehlende Route meldet sich beim Start und in jeder Ergebniszeile mit Grund und Abhilfe.
- **D98 (2026-10-09)** Die Befunde eines Reviews der Routing-Anpassungen behoben (Jan: „mach bitte nochmal ein review
  über die anpassungen für das routing“, dann „die befunde alle beheben“). Zwei Prüfer ohne Vorwissen fanden 14 kleine
  Befunde und 3 Kleinigkeiten, keinen schweren. Das Wissen über den Router steht jetzt in `app/llm/routing.py` (Name der
  Route, Antworten, die keine Wiederholung heilt, Hinweis zur Familie), aus dem Client und Einstellungen lesen. Eine 503
  mit Versuchen, die nur vorübergehend scheiterten, wird wiederholt wie jede 503; vorher hielt sie alle Aufrufe eine
  Minute an. Zehn Minuten hält nur eine Liste aus lauter `NOT_ELIGIBLE`; das Format der Liste stammt aus der b-api-Doku,
  M83 sah keine solche Liste. Ein Stopp verkürzt keinen längeren mehr, auch beim Schutzschalter ohne Routing. `/health`
  nennt den Grund (`components.llm.reason`), den das README schon versprach. Die Familie eines Modells mit Provider
  davor ist die des Modells, und der Start warnt bei `B_API_ROUTE=provider/modell` aus einer anderen Familie. Eine b-api
  ohne Routing (404) sagt das. Der Name des antwortenden Modells kommt bereinigt und höchstens 32-mal je Worker ins Log,
  der Familienhinweis nur bei `unsupported_parameter`. Dazu die Doku: Wiederholung, Stopps, Rückweg, was `/health` bei
  Erfolg zeigt, und die Zeiten der Antworten des Routers in M83.
- **D99 (2026-10-09)** Quellen: bei Wikipedia und Klexikon bleiben (Jan nach M84: „empfehlungen bitte umsetzen. nicht
  mehr benötigte archive nach den tests wieder entfernen sofern die empfehlung ergibt nicht benutzen“). Kein weiteres
  deutsches Archiv von Kiwix bringt den Kompendien passenden Text: Wikibooks und Wikiversity treffen über den gleichen
  Titel 1 von 40 Themen, Wiktionary, Wikiquote, Wikisource und Wikivoyage nur mit Wörterbucheinträgen, Zitaten,
  Linklisten und einem Reiseführer; im Ablauf mit den Regeln setzten sie Tabellen, Zitate und Listen in den Text und
  verdrängten Absätze der Wikipedia. Projekt Gutenberg hat keinen Volltextindex. Das Profil `extended` bleibt
  einstellbar, das Manifest nennt es nicht empfohlen; die sechs gemessenen Archive sind wieder gelöscht
  (`mc_kiwix_laden.py` holt sie für eine Wiederholung). Die Wikipedia bleibt über den `zim-updater` aktuell: Die Ausgabe
  2026-10 (18,6 statt 14,6 GB, mwoffliner 2.0.1) las der Parser bei drei Stichproben gleich; geprüft wird sie online auf
  dem Testserver, lokal fehlt der Platz für zwei Ausgaben. Weil beim Update zwei Ausgaben dieser Größe nebeneinander
  liegen, braucht der Betrieb jetzt mindestens 50 GB Platte. Offen: der Klexikon-Zwilling über einen Alias („Strom“,
  „Zelle“; eigene Messung) und ein Archiv aus ZUM-Unterrichten oder dem MiniKlexikon.
- **D100 (2026-10-09)** Der Klexikon-Zwilling kommt nur noch über den exakten Titel des Hauptartikels (Jan nach M85:
  „klexikon fehler bitte mit better coding workflow skill wie empfohlen fixen“). Über einen Alias nahm der Dienst oft
  eine andere Bedeutung, deren erster Absatz unter „Themendefinition“ stand: Flüsse bei „Elektrischer Strom“,
  Gefängniszellen bei „Zelle (Biologie)“, Arbeitsplätze bei „Arbeit (Physik)“, Grammatik bei „Satz (Mathematik)“. M85
  maß vier Varianten in `llm-free` und `balanced`: Nur der Titel senkte die unpassenden Klexikon-Absätze an den 59
  Gold-Anfragen von 12 auf 2 (`balanced`: 13 und 10 auf 2), an 35 zurückgehaltenen von 10 auf 2 und von 7 auf 1; er
  kostet 4 passende Zwillinge (6 Absätze) und an den zurückgehaltenen keinen. Eine Weiterleitung des Titels im Klexikon
  gilt weiter. Die übrigen 2 unpassenden Absätze stammen von *Welle*, einer Seite mit genau dem Titel und mehreren
  Bedeutungen; das wäre eine eigene Messung. Eine Zeile in `_add_twins`, Release 2.18.2.
- **D101 (2026-10-09)** Kein Vektorindex über die Absätze der Wikipedia (Jan nach M87: „wir verwerfen die idee - auch
  die genannten 1,4 tage sind nicht akzeptabel“). Gefragt war, ob ein Index aller Absätze Artikelwahl und Korpusbau
  steuern könnte. Die rund 28 Mio. Absätze ab 100 Zeichen der 3,2 Mio. Artikel bettet Model2Vec in gut einer Stunde ein,
  sucht aber schlecht (M24); `multilingual-e5-small` bräuchte auf dem Entwicklungsrechner ohne GPU 11 Tage, nur für die
  Artikelanfänge 1,2 Tage, `bge-m3` rund 4 Monate, und das bei jeder neuen Ausgabe der Wikipedia. Eine Einbettungs-API
  mit Workern kostete Geld. Jan baut ein besseres Model2Vec-Modell und misst es später im Ablauf des Dienstes.
- **D102 (2026-10-09)** Das Bausteinbudget wächst beim Zuschnitt mit `BLOCK_BUDGET_FACTOR`, Vorgabe 10, und die
  `best-quality`-Profile dürfen 200.000 statt 180.000 Tokens je Anfrage brauchen (Jan nach M86: „bei llm free
  steigt die fehlerquote nicht. bei balanced scheint sie leicht zu steigen. der tokenanstieg scheint zwar spürbar
  zu sein aber sich in grenzen zu halten … wahrscheinlich sollten wir das 10 fachebudget als default wert
  setzen“; „du kannst die default token grenze auf 200000 setzen“). Ein env-Parameter für das Budget gab es
  nicht, es stand nur in der Vorlage; Jan wählte eine neue Einstellung statt höherer Zahlen in `sc26`. Der Faktor
  gilt wie gemessen für die Absätze, die ein Baustein behält (aufgerundet), und für die Zeichen, ab denen er
  schließt, nach den Regeln wie nach dem LLM; die Ziellänge des Schreibers bleibt. `/qa` baut seinen Teil 1
  weiter mit den Budgets der Vorlage: Die Paare lesen den ganzen Teil 1 und reservieren ihn nach Bytes, und im
  Test fielen sie mit dem Zehnfachen auf die Regeln zurück. Am breitesten Thema, Demokratie, brauchte Teil 1
  bei ×10 in `best-quality-generated` 109.100 und in `best-coverage-generated` 132.100 Tokens, in keinem
  Profil mehr Zeit; `best-quality` druckte dort 105.000 statt 15.500 Zeichen. Release 2.19.0.
- **D103 (2026-10-09)** Die Prüfansicht zeigt die Satzauswahl der KI (`extraction=llm`) als Kästchen „KI wählt die
  Sätze“ direkt unter dem Profil statt unter „Erweitert“ (Jan: „haben wir im ui einen gut sichtbaren schalter im
  bereich der profilauswahl um das aktivieren?“ - „jetzt einbauen“). Das Kästchen gilt für jedes Profil und im
  Vergleich für beide Profile; die übrigen Schritte unter „Erweitert“ bleiben im Vergleich bei den Profilen. Ohne
  KI auf dem Server ist es gesperrt. Am Dienst ändert sich nichts; gemessen wird der Schalter in M89.
- **D104 (2026-10-14)** Kein Tagesbudget im Dienst, und `RATE_LIMIT` begrenzt ohne Eintrag nichts (Jan: „wir brauchen
  für die api kein daily cost limit - diese kontrolle macht die b-api - kann raus“; „die b-api macht die limits. wir
  gehen von default ratelimit 0 aus lassen die option aber drin“). Die b-api setzt Limits je Schlüssel
  (`dailyCostLimit`, `weeklyCostLimit`) und schaltet das LLM ab, wenn eines erreicht ist. Mit dem Tagesbudget gehen
  `llm_budget.db`, der einzige Zähler, den alle Worker gemeinsam schreiben mussten (mehrere Pods hätten ihn auf einem
  geteilten Volume gebraucht), die Gauges des Tages und ihre zwei Alarme; die Tokens eines Tages zählt Prometheus über
  `kompendium_llm_tokens_total`. Die Grenze je Anfrage bleibt, sie schützt vor einem einzelnen ausufernden Kompendium.
  Hinter der b-api kommen alle Anfragen von ihrer Adresse: Ein Limit je Client hielte dort für alle zusammen, darum die
  Vorgabe 0; die Einstellung bleibt für einen Dienst, der direkt erreichbar ist.
- **D105 (2026-10-14)** Der Dienst kann für die LLM-Aufrufe einer Anfrage den Schlüssel ihres Aufrufers nehmen
  (`B_API_KEY_SOURCE=request`, Vorgabe `env`; Jan: „es gibt eine neue optional auth über die b-api … das würde ich gern
  optional zur aktuellen methode unterstützen“). Hinter dem Proxy der b-api reicht die b-api `Authorization` (und
  `X-API-Key`) an den Dienst weiter; der Dienst schickt genau diesen Header unverändert zurück, nur an die b-api, und
  hält ihn nur in der Anfrage. Ein Schalter statt Automatik: `X-API-Key` ist mit `API_KEYS` der Schlüssel des Dienstes,
  und ein vorgeschalteter Proxy mit Basic-Auth hätte seinen `Authorization`-Header als LLM-Schlüssel weitergegeben. Ohne
  Schlüssel der Anfrage gilt `B_API_KEY`, die Empfehlung des Technik-Teams („liegt in der Anfrage ein virtueller Key
  vor, wird er genutzt, sonst der Key aus der Env“). Die Modellprüfung fragt nur mit `B_API_KEY`: ihr Ergebnis gilt für
  alle Anfragen.
- **D106 (2026-10-14)** Lehnt die b-api einen Schlüssel ab, fällt der Dienst auf die Regeln zurück und sagt es deutlich
  (Jan: „die b-api wird limits setzen und danach das llm abschalten wenn es erreicht ist. wir sollten dies loggen und
  dann auf llm free zurück fallen. der log solle es aber klar zeigen“). Welchen Status die b-api bei einem erreichten
  Limit schickt, dokumentiert ihre Spezifikation nicht (geprüft am 14.10.2026); als Ablehnung gelten 401, 402 und 403,
  beim Schlüssel einer Anfrage auch ein 429 nach den möglichen Versuchen und eine Route, die für ihn nicht aktiv ist. Beim
  Schlüssel einer Anfrage verliert nur sie das LLM, eine WARNING je Anfrage mit der Antwort der b-api; der
  Schutzschalter bleibt den anderen Schlüsseln offen. Beim Schlüssel des Dienstes setzt der Dienst wie bisher die
  Aufrufe mit ihm zehn Minuten aus, nun auch bei 402; Anfragen mit eigenem Schlüssel behalten das LLM (Review).
- **D107 (2026-10-14)** `/openapi.json` beschreibt nur die öffentlichen Endpunkte, als Katalogeintrag; die internen sind
  im Repository dokumentiert (Jan: „es darf eine openapi.json geben und die angabe dieser ist sogar gewünscht - das
  dokument sagt nur das man die endpunkte für die öffentlichkeit und nutzung von denen trennen muss die intern fürs
  reporting sind“; „ins repo gehören die endpunkte (interne) aber auch dokumentiert“). Titel „Kompendiale Texte“ statt
  „Kompendium-API v2“, `info.summary` für Endnutzende, deutsche Kurztitel statt der aus Funktionsnamen erzeugten („Zim
  Sync Now“), Beschreibungen der Gruppen. Intern und nicht in der Spezifikation: `/health`, `/ready`, `/metrics`, die
  Statusendpunkte von Archiven und Lehrplänen und die Admin-Pfade; docs/betrieb.md listet sie, und ein Test hält die
  Liste vollständig; `create_app(document_internal=True)` nimmt sie für die Tests ihrer Dokumentation ins Dokument auf.
  Die Beschreibungen der Endpunkte bleiben die Docstrings, englisch wie der Code. Ein zweiter Port ist nicht gebaut:
  uvicorn startet über seine Kommandozeile, die nur einen Socket bindet.
- **D108 (2026-10-14)** Der Dienst reicht die Spur einer Anfrage weiter (Technik-Team: „Tracing ist B3-konform. Der
  Header x-client-trace-id wird durchgereicht, damit Logs dienstübergreifend gefiltert werden können“). Er liest
  `x-client-trace-id`, die B3-Header und `traceparent`/`tracestate`, schickt sie mit `X-Request-ID` unverändert mit
  jedem Aufruf an die b-api und an edu-sharing und nennt in JSON-Zeilen `trace_id`. Eigene Spans erzeugt er nicht: Das
  übernimmt die Plattform (Sidecar), der Dienst hält nur die Kette zusammen. Werte sind Eingaben des Aufrufers: Einer
  mit Zeichen, die keine Trace-ID hat, oder über 256 Zeichen bleibt weg statt verändert, denn eine veränderte Spur
  verbindet nichts; `tracestate` darf, wie W3C es zulässt, Leerzeichen und bis 512 Zeichen haben, mehrfach gesendet wird
  es verbunden. `trace_id` nimmt `x-client-trace-id`, sonst eine B3-Trace-ID aus 16 oder 32 Hexzeichen (ein `b3: 0`
  allein ist eine Entscheidung über das Sampling, keine Spur), sonst die von `traceparent` (Review). Die Textzeilen
  bleiben, wie sie sind; dort steht die Anfrage-ID.
- **D109 (2026-10-15)** Logs nach stdout, der Repository-Cache je Pod (Jan: „bei logs nach b-3 standard und geeignet für
  kubernetes machen“, „wäre eine optimierung der datenbanklösung aufwendig“; Technik-Team: „Logs gehen nach stdout“,
  SQLite nur für lesende, mitgelieferte Daten). Der Server und die Updater-Schleifen schreiben nach stdout; einmalige
  Befehle bleiben bei stderr, damit ihr Bericht auf stdout lesbar bleibt (Review der Logs vom 08.10.2026, D95). Die
  einzige SQLite-Datei, die die API selbst schreibt, ist der Repository-Cache: `WLO_CACHE_PATH` legt ihn je Pod in ein
  `emptyDir`, so schreiben mehrere Pods nicht eine Datei über das Netz; die Indexe schreiben nur die Sidecars, die API
  liest sie. Redis oder PostgreSQL brächten nichts, was diese Aufteilung nicht schon leistet: Der Cache spart nur Zeit,
  und jeder Pod füllt seinen eigenen.
- **D110 (2026-10-15)** Ein interner Port für Proben, Metriken und Stand (Technik-Team: „Port 1 ist die öffentliche API
  und wird über den Ingress freigegeben; Port 2 ist intern und liefert /health, /ready und /metrics“; Jan: „prometheus
  und entsprechende status endpunkte sollte über den internen port laufen“). `INTERNAL_PORT` (Vorgabe 9000) nimmt
  `/health`, `/ready`, `/metrics`, `/api/v2/zim/status` und `/api/v2/lehrplan/status`; am Port 8000 antworten sie mit
  404, als gäbe es sie nicht. Die Admin-Pfade bleiben am Port 8000 hinter `ADMIN_TOKEN`: Sie werden von Hand aufgerufen,
  und wer sie aufruft, erreicht den Cluster sonst nicht. uvicorn bindet auf der Kommandozeile nur einen Port; der Start
  liest deshalb denselben Befehl mit uvicorns eigenem Parser, bindet beide Sockets und gibt sie den Workern, wie uvicorn
  es mit seinem einen tut. Der Port richtet sich nach dem Socket, an dem die Verbindung ankam, nicht nach dem
  Host-Header. `INTERNAL_PORT=0` lässt alles am Port 8000 wie bis 2.21.0; Folge für Hostinger: `/health` von außen
  antwortet mit 404, der Docker-Healthcheck fragt im Container weiter.
- **D111 (2026-10-15)** Beide Ports sind Einstellungen (Jan: „es kann sein das ich mehrere api mit internen port auf
  einem system betreibe“). `PUBLIC_PORT` kommt neben `INTERNAL_PORT`; die beiden dürfen nicht gleich sein. Mit Docker
  trennen die Host-Ports (`API_BIND`, `INTERNAL_BIND`) mehrere Dienste, denn jeder Container hat eigene Ports; die
  Einstellungen braucht, wer ohne Container oder im Netz des Hosts startet. In `docker-compose.yml` folgt der
  Container-Port der API dem Wert, der interne bleibt 9000: Compose nimmt keinen Container-Port 0 an, und 0 ist der
  Wert, der den internen Port abschaltet. Der Name ist `PUBLIC_PORT`, nicht `API_PORT`: Kubernetes setzt
  `API_PORT=tcp://…` in jeden Pod eines Namespace mit einem Service namens `api` (Service-Links), und der Start aller
  Container scheiterte daran (Review vom 15.10.2026).
- **D112 (2026-10-15)** Knoten mit dem Konto des Dienstes lesen (Jan: „nicht-öffentliche sammlungen … zu denen sollte es
  aber auch möglich sein kompendiale texte zu erzeugen. die idee wäre daher die optionale integration eines wlo guest
  users … wenn diese gesetzt sind sollte es diesen nutzen und sonst so arbeiten wie bisher“). Ein Gastkonto der WLO ist
  ein Konto mit HTTP-Basic-Auth, wie es `EDU_SHARING_USER` und `EDU_SHARING_PASSWORD` schon für Teil 3 und die
  Materialtexte tragen; neue Variablen braucht es nicht. Bisher las der Dienst Knoten bewusst anonym (D45, Audit A02);
  jetzt tragen alle Lesezugriffe auf das konfigurierte Repository das Konto, Knoten und der Themenbaum ab einem Knoten
  eingeschlossen, und der Cache führt Knoten wie Sammlungen unter dem Konto. Andere Repositorys aus
  `EDU_SHARING_REPOSITORIES` liest er weiter ohne Zugangsdaten, und der Client hält keine Sitzung. Folge: Wer
  Zugangsdaten setzt und den Dienst offen betreibt, gibt die Metadaten nicht öffentlicher Knoten heraus wie schon die
  Sammlungen; der Start warnt ohne `API_KEYS` (SE-06). In den LLM-Profilen gehen Titel, Beschreibung und Schlagwörter
  eines nicht öffentlichen Knotens wie die einer Sammlung an das Modell (über die b-api). Falsche Zugangsdaten geben bei
  jedem Aufruf 401 und fallen nicht auf Öffentliches zurück (wlo-edu-sharing-api).
- **D113 (2026-10-16)** Stufe 1 der Skalierung (Jan: „dann plane und setze stufe 1 um“). Über mehrere Nodes lasen die
  API-Pods die SQLite-Dateien der Sidecars über das Netzwerk-Dateisystem, und eine Anfrage konnte im Moment eines Tauschs
  scheitern. Gebaut: `INDEX_COPY_DIR` (leer = wie bisher): `LocalCopy` kopiert `lehrplan.db`, `wikidata.db` und `gnd.db`
  je Fassung in ein lokales Verzeichnis, benannt nach Inode, Größe und Änderungszeit der Quelle, und tauscht lokal;
  scheitert die Kopie, liest der Dienst wie bisher vom Volume. `TEMPLATES_DIR` für eigene Templates aus einer ConfigMap.
  Verworfen: ein eigener Spiegel-Container je Pod (mehr Container, dieselben Änderungen an den Lesern) und PostgreSQL
  (andere Rangfolge der Volltextsuche, ein Dienst mehr, 1 bis 2 Wochen). Bleibt: ZIM-Archive vom geteilten Volume
  (Leistung, nicht Korrektheit); Stufe 2 mit Objektspeicher und CronJobs nur bei breiter Skalierung. Review und Audit
  vom 16.10.2026: Die vorige Kopie bleibt bis zur nächsten Fassung, und ein Leser mit ihr wartet nicht auf eine laufende
  Kopie; eine gescheiterte Kopie versucht der Dienst nach 15 Minuten wieder (derweil liest er vom Volume), und die
  Proben (`/health`, `/ready`, `/api/v2/lehrplan/status`) kopieren nie, sie lesen die Kopie, die da ist.
- **D114 (2026-11-04)** Alles auch über Text-Input (Jan: „optimal wäre es wenn alle funktionen wie kompendiale texte, qa
  paare usw. auch nur über textinput laufen können“; Anmerkungen von T4/T6 vom 03.11.: WLO ist nicht edu-sharing,
  Abhängigkeiten zwischen Diensten mitdenken). Gebaut: `material` (Titel, Beschreibung, Schlagwörter, Fächer, Stufen)
  und `collection_context` (Titel, `path` = die Sammlungen darüber, die nächste zuletzt, `children`, `materials`,
  `neighbours`, Fächer, Stufen) statt `node_id` für Kompendium, `/knowledge` und `/qa`; `sources` (Titel, Text, URL,
  Lizenz, Autoren) statt oder neben `knowledge_collection_id` für Teil 1. Der Dienst liest sie als die Datensätze, die
  er sonst aus dem Repository liest (`NodeInfo`, `TreeContext`, Quelle der Rolle Material), darum keine neue Messung,
  sondern Gleichheit: ohne LLM derselbe Text, mit LLM dieselbe Frage N (tests/test_text_input.py). `GET
  /api/v2/nodes/{id}` liefert den Knoten als `text_input`, fertig zum Senden (die Extraktion vor dem Dienst); die
  Prüfansicht hat ein Feld dafür und übernimmt einen gelesenen Knoten auf Knopfdruck. Verworfen: ein freier
  Kontext-Text (die Regeln brauchen `path` als Liste, M71) und ein eigener Import-Endpunkt (dasselbe wie
  `/nodes`). Bleibt: Teil 3 braucht weiter `collection_id`, er ist ein Überblick über das Repository.
- **D115 (2026-11-04)** Tracing nach B3 mit OpenTelemetry (Anmerkungen der Technik vom 03.11.: die Trace-ID kommt mit
  und wird mitgeloggt, ein Framework schreibt die Header, einzeln; wo keine kommt, erzeugt sie der erste Dienst). Bis
  2.25.1 las der Dienst die Header (D108), schrieb `x-client-trace-id` vor der B3-ID ins Log und reichte die Header
  unverändert weiter, ohne eigene ID. Gebaut: je Anfrage ein Span (OpenTelemetry SDK) als Kind des Aufrufers, B3 in
  beiden Formen und W3C gelesen, B3 geht vor; ohne Spur eine neue; ausgehend `X-B3-TraceId`, `X-B3-SpanId`,
  `X-B3-Sampled` und `traceparent` mit dem eigenen Span; die Antwort nennt die Spur in `X-B3-TraceId`. Logzeilen:
  `service` (`OTEL_SERVICE_NAME`), `trace_id` wie der Aufrufer sie schickte (16 oder 32 Zeichen), `span_id`,
  `client_trace_id`. Spans gehen nur mit `OTEL_EXPORTER_OTLP_ENDPOINT` an einen Sammler (Jaeger, OTLP/HTTP, Extra
  `otlp`, im Image). Die Proben tracen nichts. Verworfen: Instrumentierungspakete für FastAPI und httpx (mehr
  Abhängigkeiten, die Middleware und die zwei Clients hatte der Dienst schon).
- **D116 (2026-11-04)** Ein Helm-Chart je Tag im Repository (Anmerkungen von T4 vom 03.11.: Helm ist die Basis, je Tag
  ein passendes Chart, Muster-Values mit Kommentaren, Network Policy liefert der Dienst, Updates gestaffelt nachts).
  Gebaut: `deploy/helm/compendious-text-generator`, Version gleich der App, bei jedem Tag als OCI-Paket nach
  `ghcr.io/janschachtschabel/charts`; API mit zwei Ports, NetworkPolicy je Workload, PVCs, ServiceMonitor und
  PrometheusRule wahlweise; die Updater als CronJobs (GND täglich 01:15, Wikidata 02:15, Lehrplan sonntags 03:15, ZIM
  sonntags 04:15, Europe/Berlin) oder wie bisher als Deployments mit `--loop`. Compose bleibt unverändert und wird
  weiter gepflegt; beide Wege nutzen dasselbe Image.
- **D117 (2026-11-26)** `B_API_KEY_SOURCE=delegation` (Leitfaden für Dienste, Fassung 17.–19.11.: die b-api gibt
  Diensten seit dem 10.11. statt des Schlüssels ein Delegations-Token `bdt_…` mit der Person des Aufrufers,
  `forwardDelegation`). Der Dienst nimmt das Token aus `Authorization: Bearer` oder roh aus `B_API_DELEGATION_HEADER`
  und schickt genau diesen Header unverändert an die b-api; nie ein `X-API-Key` der Anfrage, nie `B_API_KEY`, auch wenn
  er gesetzt ist (der Client bekommt in diesem Modus keinen eigenen Schlüssel, also auch keine Modellprüfung). Eine
  Anfrage ohne Token läuft ohne LLM und nennt den Grund. Tokens bis 8 KiB (vorher 1.024 Zeichen, auch für `request`).
  Abwärtskompatibel: `env` und `request` unverändert; Vorgabe im Chart `delegation`, in Compose `env`. Verworfen: die
  Regel nur per Konfiguration (`request` mit leerem `B_API_KEY`) – dann hinge „nie ein eigener Schlüssel“ an der Env.
- **D118 (2026-11-26)** Route oder Modell: Steht `B_API_ROUTE` drin, geht jeder LLM-Aufruf an
  `/api/v1/llm/router/…` mit der Route im Feld `model`, gleich welcher `B_API_PROVIDER` (bis 2.26 nur mit
  `B_API_PROVIDER=router`); sonst `B_API_MODEL` an `/api/v1/llm/<B_API_PROVIDER>/…`. `B_API_MODEL` nennt hinter einer
  Route die Parameterfamilie. Parallelität, Frist und Modellprüfung folgen dem gerufenen Endpunkt. Die vorgeschlagene
  Route `kompendium` hat nur gpt-6-luna und gpt-5.6-luna: Die Qwen-Stufen hätten GPT-Parameter bekommen (Jan, 26.11.).
- **D119 (2026-11-26)** Dauerhafte Lücken der Konfiguration (kein LLM, kein Repository, kein erzeugbarer Teil)
  antworten mit 422 statt 503 (Leitfaden Kapitel 1: dauerhafte Fehler nie als 503, Jan, 26.11.); 503 bleibt für
  Archive, die noch laden, für Admin-Sperren und `/entities` ohne laufendes Verfahren. Jede Fehlerantwort trägt
  `trace_id`, denselben Wert wie `X-B3-TraceId`.
- **D120 (2026-11-26)** NetworkPolicy im Helm-Chart standardmäßig aus: Sie braucht die Namespaces von b-api, Ingress
  und Monitoring, die ein Chart nicht raten kann (Leitfaden Kapitel 3); die Peers in den Values sind ein Beispiel.
- **D121 (2026-11-27)** `OMP_NUM_THREADS=1` und `OPENBLAS_NUM_THREADS=1` im Image und sichtbar im Chart, per Env
  überschreibbar. M93: gleiche CPU-Sekunden mit und ohne Grenze (zwei Worker, neun Themen, fünf zugleich); die Grenze
  verhindert, dass jeder Worker auf großen Knoten einen Pool je Kern startet.
- **D122 (2026-11-27)** `B_API_KEY_SOURCE=auto` als Vorgabe (Jan: die App soll den Stand der b-api selbst erkennen).
  Die b-api hat keinen Endpunkt, der ihren Stand nennt; das Token selbst tut es: Delegations-Tokens beginnen mit
  `bdt_`. `auto` nimmt ein solches Token (aus `Authorization` oder `B_API_DELEGATION_HEADER`) und dann nur dieses;
  jede andere Anfrage nimmt `B_API_KEY` wie `env`. Andere `Authorization`-Werte bleiben beim Dienst (kein Login
  eines Proxys an die b-api). Abwärtskompatibel: `bdt_`-Tokens kommen nur über die b-api. Der alte Weg mit
  weitergereichtem Schlüssel bleibt `request`. Im Helm-Chart bleibt `delegation` (ohne Token nie `B_API_KEY`).
- **D123 (2026-11-27)** Fehlt die Route aus `B_API_ROUTE` in der b-api (400 „No route configured“, 404 ohne
  Routing), geht derselbe Aufruf an `B_API_MODEL` bei `B_API_PROVIDER`, zehn Minuten lang, dann wieder die Route;
  einmal im Log, in `/health` `route_missing`. Damit steht `B_API_ROUTE=kompendium` in `.env.example`, bevor die
  Route angelegt ist (Jan, 27.11.); die Vorgabe im Code bleibt leer, damit bestehende Installationen ohne Eintrag
  nicht still umschalten. Mit `B_API_PROVIDER=router` gibt es keinen Rückfall.
- **D124 (2026-12-03)** Helm-Chart und GitLab-Pipeline nach den Deployment-Vorgaben der IT (Stand 02.12.2026; Jan
  bat, den Dienst kompatibel zu machen). Chart: edu-sharing Common Lib 1.x.x als Abhängigkeit (Namen, Labels, Image,
  NetworkPolicy; das Paket liegt in `charts/`, damit Tests ohne Netz laufen), Values im einheitlichen Aufbau
  (`global.*`, `nameOverride`, `image.name`, `service.port.api.internal`/`external`, `service.port.management`,
  `config.*`, `config.existingSecret`, `terminationGracePeriod`), Namen ohne Release-Präfix (`compendious-text-generator`,
  `…-zim-updater`), `global.image.pullPolicy: Always`, Service fest `ClusterIP`, kein `fail` mehr (ohne Values
  ausrollbar), Updater-Pods ohne Label `app`, NetworkPolicy der Lib nur eingehend (Port `api` für
  `networkPolicy.clients: [bildungs-api]`, `management` für Prometheus; die eigenen Egress-Regeln entfallen, offener
  Punkt 5 der IT), ServiceMonitor und PrometheusRule über `global.metrics.*` und nur, wenn der Cluster
  `monitoring.coreos.com/v1` kennt, je Regel `config.metrics.rules.<Regel>` mit `enabled`, `for`, `labels`.
  `B_API_BASE_URL` im Chart `http://bildungs-api:8080` (b-api im selben Namespace, Annahme der IT). Bewusst
  abweichend: uid 10001 (Image) statt 1000, Readiness auf `/ready` am Port `management` (der API-Port kennt die Probe
  nicht), Image bis zur Registry der IT weiter von GHCR. Pipeline wie die b-api: Stufen test, build, deploy; Image
  unter dem Branch-Slug oder der Version des Tags, nie ein Commit-SHA; Charts `0.0.0-<slug>` und `X.Y.Z` als Artefakt
  (Ablage offen, Punkt 10); delete-pod rollt Staging, sobald `K8S_STAGING_ENABLED` gesetzt ist; der Humanitec-Platzhalter
  entfällt. Compose bleibt unverändert.

## Anhang A — Beispiel-Skelett der Ausgabe

```markdown
---
kompendium_version: 2
topic: Optik
topic_input: {collection_id: "a1b2c3…", raw_text: "Optik in Klasse 7", normalized: "Optik", subject: Physik, context: ["Klassenstufe 7"]}
topic_resolution: {title: Optik, project: wikipedia, path: Optik, alternatives: ["Optik (Begriffsklärung)"]}
template: {id: sc26, version: 3}
parts: [world, curricula, collection]
generated_at: 2026-09-17T10:12:00+02:00
mode: rule-based
ai_disclosure: "Maschinell erstellter Text (regelbasiert-extraktiv) nach Art. 50 EU AI Act"
review: {status: maschinell-extraktiv, interval_months: 12}
sources_snapshot:
  - {id: wikipedia_de_all_nopic, date: 2026-01-15, uuid: "…"}
  - {id: klexikon_de_all_maxi, date: 2026-08-07, uuid: "…"}
curricula_snapshot: {endpoint: sparql.mem.edufeed.org, harvested_at: 2026-09-14, laender: [BY, SN, RP, BB]}
license: "Teil 1 enthält Inhalte aus Wikipedia und Klexikon (CC BY-SA 4.0); TULLU je Quelle in Baustein 12"
---

# Kompendium: Optik

## Teil 1 · Weltwissen

### 1 · Themendefinition [Bildungsstufe: Sek I]
<!-- kompendium:section id=sc26_1 status=maschinell-extraktiv hash=… -->
Die Optik … [1] …

### 2 · Gliederung & Systematik
…

### 13 · Glossar
| Begriff | Definition | Relation | Beleg |
…

## Teil 2 · Lehrplanbezüge
Strukturierte Lehrplandaten liegen für Bayern, Sachsen, Rheinland-Pfalz und Brandenburg/Berlin vor (Stand 2026-09-14). …

### Sekundarstufe I
#### Sachsen — Physik Oberschule, Klassenstufe 7 [Geltungsebene: Land]
- Lernbereich 2: Optik → „Lichtbrechung an Linsen und Prismen" (Kompetenz, Inhalt) [lp:7053]
…

## Teil 3 · Die Sammlung im Überblick
Die Sammlung „…" bündelt 48 Inhalte in 4 Untersammlungen …
```

## Anhang B — Ausschnitt `sc26.json` (ein Slot vollständig)

```json
{
  "id": "sc26", "version": 1, "name": "SC26 (13 Bausteine)",
  "empty_slot_policy": "omit",
  "parts": {
    "curricula": {"max_entries_per_land": 12, "keywords_from": ["topic", "aliases", "subfields"]},
    "collection": {"max_items": 40}
  },
  "slots": [
    {
      "id": "sc26_5", "slot": "entwicklung_ausblick", "title": "5 · Entwicklung & Ausblick",
      "description": "Alle drei Zeitscheiben in einem Baustein: Epochen, Ereignisse und Meilensteine, aktuelle Themen und Herausforderungen, Trends und Prognosen sowie die Wirkung von Arbeiten auf das Fachgebiet.",
      "inclusions": "Epochen, Meilensteine, Entdeckungen, gegenwärtige Herausforderungen, Trends, Prognosen, Wirkung von Arbeiten",
      "exclusions": "Biografien (nur Anker-Link auf 6), Begriffsdefinitionen (13), Berufsbeschreibungen (7)",
      "sub_items": ["Epochen", "Ereignisse und Meilensteine", "Aktuelle Themen und Herausforderungen", "Trends, Prognosen, erwartete Entwicklungen", "Wirkung von Arbeiten auf das Fachgebiet"],
      "search_queries": ["Geschichte", "Entwicklung", "Meilenstein", "aktuell", "Zukunft", "Trend", "Forschung"],
      "heading_patterns": ["^Geschichte", "^Entwicklung", "^Historisch", "^Forschung", "^Zukunft", "^Ausblick"],
      "facets": {"required": ["Zeitbezug"], "allowed": ["Zeitbezug", "Evidenzgrad", "Haltbarkeit", "Querschnittsthema"], "defaults": {"Evidenzgrad": "belegt"}},
      "budget": {"min_chunks": 1, "max_chunks": 6, "target_chars": 1800, "weight": 1.2},
      "generated": false,
      "source_preference": ["wikipedia", "wikiversity"]
    }
  ]
}
```

---

## Änderungsprotokoll

- **2026-09-17, Fassung v1:** Erstfassung nach Analyse von `alterCode`, `kompendium-test`,
  `mem-schule-optik`, `mem-schule-abruf`, `lehrplan-ontologien` (nur MEM-Import) sowie der
  b-api- und edu-sharing-Skills.
- **2026-09-17, Fassung v2:** Antworten von Jan eingearbeitet: Start-Archive Wikipedia DE +
  Klexikon mit Abo-Manifest für weitere; drei Modi statt zwei; Eingabe per Sammlungs-nodeId mit
  Themen-Normalisierung; kein Rückschreiben durch den Dienst (am alten Code geprüft); Facetten in
  Teil 1 Best Effort, Marker in Teil 2 verbindlich; Alt-Funktionen erhalten und verbessern; nur
  Deutsch; Prüfrhythmus Lehrpläne wöchentlich und ZIM monatlich; Goldstandard erklärt und über
  Schulfächer gestreut. Neue Entscheidungen D9–D17, neue Risikozeile zu externen Abrufen, Phase 6
  auf 4 PT (Summe 31 PT).
- **2026-09-17, Fassung v3:** Volume 40 GB (D18); b-api-Vorkonfiguration `openai` /
  `gpt-5.6-luna` mit umschaltbarem Provider (D19); Phase 0 gestartet.
- **2026-09-17, Fassung v4 (Phase 0 abgeschlossen):** Umsetzung im Repo (`app/`, `tests/`,
  `config/`). Zwei Abweichungen vom Plan, beide zugunsten der Einfachheit: (1) keine
  SQLite-FTS5-Wissensbasis für Teil 1, BM25 rechnet über höchstens 400 Chunks im Speicher (der
  Store kommt erst mit dem Lehrplan-Cache in Phase 3); (2) Fusion der Ranker über global normierte
  Scores statt RRF (Begründung in 4.4). Erkenntnisse aus dem echten Dump: mwoffliner-HTML trägt
  Klassen wie `vector-toc-not-available` am `<html>`-Element, Klassenfilter müssen tokengenau
  arbeiten; Fußnoten und eingebettete `<style>`-Blöcke stehen im Absatztext und werden entfernt;
  Links tragen den dekodierten Titel im `title`-Attribut; MathML-Formeln werden verworfen, Satzreste
  („Fouriertransformierte von .") gefiltert. Policy-Regeln aus dem Lauf: Baustein 1 speist sich
  ausschließlich aus dem Lead des Hauptartikels, dessen ausdrücklichen Definitionsabschnitten und dem
  Lead des Zwillings aus dem zweiten Archiv (Klexikon, einfache Sprache, fester Rang 2); Einleitungen
  und „Allgemeines"-Abschnitte von Nebenartikeln gehören nie dorthin, Leads von Teilgebieten (Titel
  mit Themenstamm) neigen zu Baustein 2;
  nachgeladene Artikel ohne Themenstamm im Titel liefern nur Absätze, die das Thema nennen;
  Ranker-Gewichte BM25 1,0 und Char-TF-IDF 0,7. Ergebnis für „Optik" aus dem 14-GB-Dump: 12 Quellen,
  13 von 13 Bausteinen gefüllt, 34 Belege, 0,7 s Kern-Laufzeit plus Prozessstart.
- **2026-09-17, Fassung v5 (Phase 1 abgeschlossen):** ZIM-Betrieb umgesetzt (`sources/zim/subscriptions.py`,
  `catalog.py`, `downloader.py`, `active.py`, `refresh.py`, `jobs/runner.py`, `jobs/zim_sync.py`,
  `api/v2/zim.py`, `api/admin.py`, `cli_zim.py`, Dockerfile, `docker-compose.yml`, CI-Image-Jobs). Befunde gegen
  den echten Katalog: `library.kiwix.org` leitet auf `opds.library.kiwix.org` um; der OPDS-`name` ist der
  Katalogname ohne Flavour (`klexikon_de_all`), die Abo-ID daher `name_flavour`; der `flavour`-Filter wird
  serverseitig ignoriert; `length` im Katalog ist gerundet, Größe und SHA-256 kommen aus dem Metalink;
  Download-URLs leiten 301/302 auf Spiegel (ftp.fau.de u. a.), die Range-Anfragen mit 206 beantworten.
  Abweichungen vom Plan: die API lädt nie selbst, `POST /api/v2/zim/sync` legt eine Trigger-Datei für den
  Updater ab (ein Schreiber für das Archivverzeichnis); die Allowlist gilt für die Start-URL, die Integrität
  sichert die Prüfsumme; `active.json` wird per `stat`-Signatur (mtime, Größe) überwacht; `ZIM_REQUIRED` ist
  standardmäßig leer und kommt aus dem Manifest. Realdaten-Lauf: Abbruch bei 25 MB, Fortsetzung, Prüfsumme,
  Aktivierung in 17 s inklusive Prozessstart; zweiter Lauf erkennt „aktuell“ in 0,2 s. Noch offen aus 13.1:
  der Lasttest zu libzim mit mehreren Uvicorn-Workern (Phase 7). Testsuite 103 Tests, Ruff und mypy strict grün.
- **2026-09-17, Fassung v6 (Phase 2 teilweise abgeschlossen):** Goldstandard (`eval/gold`, 10 Themen über
  Schulfächer, 603 bewertete Chunks, Regeln in `eval/README.md`), Eval-Harness (`matching/gold.py`, `eval.py`,
  `eval_runner.py`, CLI `compendium eval …`, `POST /api/v2/matching/compare` mit Übereinstimmungsmaß),
  Überschriften-Erhebung aus 20.000 Dump-Artikeln (`scripts/harvest_headings.py`, `eval/headings_top.csv`;
  Top 1000 decken 74 % der Vorkommen, davon 54 % bewusst ausgeschlossen, 14 % klassifiziert), Lexikon
  Fassung 3 mit Präfix-Mustern aus den Verwechslungen. Policy: Standardbaustein (`default_slot` im Template),
  Vertrauensschwelle als Einstellung, Teilgebiets-Einleitungen → Baustein 2, Personen-, Organisations- und
  Werkartikel (`knowledge/entities.py`, aus `synthesis/actors.py` herausgelöst) nie in den Standardbaustein,
  Überschriften generierter Bausteine nicht klassifiziert, Verweiszeilen und Formel-/Bildunterschriften-Fragmente
  verworfen, Listenartikel aus Suchtreffern ausgeschlossen. Der Orchestrator ist in `prepare`, `match` und
  `generate` geteilt, damit Evaluation und Dienst dieselbe Pipeline nutzen. Messwerte: Baseline 0,27/0,32 →
  0,39/0,63 → mit Model2Vec 0,43/0,63 (macro/micro-F1); Ziel 0,70 nicht erreicht (D21). Lehren: die Bewertung muss
  die Klassifikation vor dem Budget messen, Labels per Texthash binden und ein Label nie zweimal vergeben (ein
  Positionsversatz nach einem Filter hatte eine Messung verunreinigt); Schwellen wurden auf demselben Gold
  gewählt. Model2Vec wird zur Bauzeit ins Image gelegt (D20); Image `base` mit Modell 879 MB (ohne 542 MB), Modell lädt im Container offline. Testsuite 143 Tests, Ruff und mypy strict grün.
- **2026-09-17, Fassung v7 (Phase 3 abgeschlossen):** Teil 2 Lehrplanbezüge umgesetzt (`sources/lehrplan/`: `vocab`,
  `sparql`, `queries`, `tree`, `store`, `harvest`, `stufen`, `matcher`, `render`, `subjects`, `part`; `api/v2/lehrplan.py`;
  `cli_lehrplan.py`; `config/subjects.yaml`; Sidecar `lehrplan-updater` in `docker-compose.yml`). Gemessen am Endpunkt: 2.514
  Lehrpläne in vier Ländern, 295.184 Knoten, Harvest 25 Minuten, tiefster Baum 8 Ebenen.
  Lehren: der transitive Pfad `BFO_0000051+` sprengt Virtuosos Speicher an materialisierten Closures (erster Lauf nach
  13 Minuten abgebrochen), gebundene Pfadlängen sind nur bei materialisierter Closure vollständig und ab Länge 9 langsam (151 s),
  Virtuosos transitive Option mit `t_distinct` antwortet in 0,4–4 s; Kopffelder eines ganzen Landes in einer Abfrage
  laufen in ein Timeout, VALUES-Blöcke zu 40 nicht; Bayern hängt Schulfach, Schulart und Jahrgang am Fachlehrplan-Kind,
  weshalb der Prototyp Bayern nicht sah. Äquivalenz zum Prototyp (17 Stichwörter, Physik): SN 218/272,
  RP 200/200, BE 0/0, BY 278 neu. `LEHRPLAN_LIVE_FALLBACK` gestrichen (D22).
  Anfrage: `parts` und `subject`; Antwort: `curricula`. Testsuite 204 Tests, Ruff und mypy strict grün.
  Nachtrag (D23): Teil 2 ohne Kappung, Blöcke mit `<!-- /f -->` abgeschlossen; Antwortzeit von Teil 2 gemessen
  (siehe 5.3).
- **2026-09-17, Fassung v8 (Phase 4 abgeschlossen):** Teil 3 Sammlungsüberblick und Wissens-Sammlung umgesetzt
  (`sources/wlo/`: `models`, `client`, `cache`, `overview`, `knowledge`, `part`; `api/v2/collections.py`;
  `cli_collection.py`; `collection_id`/`knowledge_collection_id`/`parts` in der Anfrage, `collection` und
  `audit.knowledge` in der Antwort; Offline-Fixtures aus dem echten Repository in `tests/fixtures/wlo`). Gemessen:
  Überblick für fünf reale Sammlungen in 3,5–6,8 s ungecacht; Wissens-Sammlung Optik 6 Quellen, ein zusätzlicher
  Beleg. Lehren: die Sammlungs-`childReferencesCount` sind `null`, die Größe steht in `pagination.total`;
  Materialtexte sind oft Arbeitsblatt-Fragmente oder Cookie-Banner, deshalb Zeilenfilter und Lizenz-Allowlist;
  ohne Policy-Regel (D24) bleiben Materialien unbelegt. Testsuite 234 Tests, Ruff und mypy strict grün.
- **2026-09-18, Fassung v9 (Phase 5 abgeschlossen):** LLM-Schicht über die b-api umgesetzt (`llm/`: `client`,
  `prompts`, `budget`, `gateway`, `report`; `synthesis/llm.py`, `synthesis/citations.py`, `synthesis/writer.py` aus `service.py`
  herausgelöst; `matching/router.py`, `Doubt` und `overrides` in der Policy; `mode` in Anfrage und CLI;
  `components.llm` in `/health`). Gemessen mit `gpt-5.6-luna`: `hybrid-fast` 2.300 Tokens und 15 s,
  `hybrid-quality` 10.500 bis 12.400 Tokens und rund 20 s je Kompendium. Lehren: das Modell zitiert auch
  absatzweise („Satz. Satz. [2]“); eine Belegnummer allein beweist nichts, deshalb die Deckungsprüfung (D26);
  Prompt v1 gab die Ausschlussliste des Bausteins wieder, v2 verbietet das; leere Antworten sind ein Urteil über
  unpassende Belege; die b-api beantwortet identische Anfragen aus einem Cache. Ein unabhängiges Review fand
  ein Schlüssel-Leck (httpx zitiert einen Schlüssel mit Zeilenumbruch im Fehlertext, der bis `/health` und ins
  Frontmatter lief), überlebende Mehrfachmarker, ein Budget mit Prüfen-dann-Handeln, ein wirkungsloses
  `target_length` und eine `/health`-Probe, die auf Chat-Timeouts warten konnte; alles behoben und mit Tests
  belegt. Testsuite 317 Tests, Ruff und mypy strict grün.
- **2026-09-18, Fassung v10 (offene Punkte der Phase 5 geschlossen, D27):** gemeinsamer, neustartfester
  Tageszähler in `STATE_DIR/llm_budget.db` (`llm/budget_store.py`), weil das Image mit zwei Workern läuft;
  `REQUEST_TIMEOUT_S` als Frist für die LLM-Arbeit (`llm/deadline.py`, Aufruf-Timeout = Minimum aus `LLM_TIMEOUT_S`
  und Restzeit, Semaphore-Wartezeit eingerechnet); `LLM_UNSUPPORTED_SENTENCES=mark`; HTML-Kommentare aus
  Modellantworten entfernt; Satzgrenzen: klein beginnende Sätze, Auslassungspunkte, weitere Abkürzungen,
  Initialen in Namen. Live gemessen: Frist 5 s ergibt 9 Rückfälle „Zeitbudget“ ohne Aufruf; Markier-Modus an
  „Klimawandel“ 2 Blöcke ohne Nummern; Initialen-Korrektur senkt „ohne Beleg“ von 2 auf 1 bei identischen
  Modellantworten. Container: `/health` nach 5 s, Hybridlauf 3.498 Tokens, Zähler über beide Worker gleich. Das
  zweite unabhängige Review brach am Nutzungslimit ab; seine Prüfaufträge wurden mit gezielten Angriffsskripten
  selbst abgearbeitet (Fund: Nummern-Entfernen setzte `-->` neu zusammen). Testsuite 337 Tests, Ruff und mypy
  strict grün.
- **2026-09-18, Fassung v11 (Matching nachgeschärft, D28):** Vergleich mit den Original-Matchern der Testapp auf
  drei Maßstäben (Gold, Testapp-Metrik, blinder LLM-Richter) und Nachschärfung der Policy: Schwelle 0,65,
  Abschnitts-Glättung 0,5 (`matching/fusion.py: smooth_sections`), `DOUBT_FLOOR` 0,45 für den Router,
  schwellenrelative Materialregel. Gold macro-F1 0,430 → 0,447, micro-F1 0,632 → 0,656, fehlbelegt 212 → 189;
  Richter auf vier fremden Themen: falsche gedruckte Absätze 23 → 14 bei gleich vielen klar passenden.
  Testsuite 340 Tests, Ruff und mypy strict grün.
- **2026-09-18, Fassung v12 (Audit und Behebung, D29, D30):** Audit über den ganzen Code (Bericht in
  `docs/audits/2026-09-18-audit.md`, 71 von 100, bedingt produktionsreif), danach Behebung in einzelnen
  Commits auf GitHub: `parts` ohne `world` wird eingehalten, unbekannte Matcher sind 422 und interne Fehler
  500, ein nicht lesbarer Lehrplan-Cache ergibt den Hinweis statt 500, Downloads sind auf die angekündigte
  Größe begrenzt und nur per https von der Allowlist, der Matching-Vergleich braucht das Admin-Token, keine
  Serverpfade und Repository-Antworten in Fehlermeldungen, Materialien mit Urheber und Lizenzversion, Cache
  räumt Abgelaufenes weg und übersteht Fehler, Templates robust gegen defekte Dateien, LRU für geparste
  Artikel, Korpus-Kappung nach Herkunft, Frist für Materialtexte, Router ohne zweiten Ranker-Lauf,
  `.part`-Bereinigung, `RATE_LIMIT`, Lifespan schließt die HTTP-Clients, Tests ohne Shell-Variablen, Model2Vec
  getestet, Abdeckungsschwelle 90 %, GitHub-Actions-CI mit pip-audit, Image mit fester uv-Version und
  Modell-Revision, `WEB_CONCURRENCY`, Betriebshandbuch `docs/betrieb.md`. Offen: Zugriffsschutz (D30),
  v1-Vertrag und Fehlermodell (Phase 6), Observability (Phase 7), Sperre gegen parallele Sync-Läufe,
  Aufteilung von Policy und Korpusbau. Testsuite 376 Tests, Ruff und mypy strict grün.
- **2026-09-18, Fassung v13 (Überwachung, D31):** Prometheus-Endpunkt `/metrics` mit Zustandswerten (Archive,
  Sync-Läufe, Lehrplan-Cache und Harvest, edu-sharing, LLM und Tagesbudget) und Laufzeitmetriken (Anfragen je
  Routen-Template, Modi, Phasen, Teile, Wissens-Sammlung, LLM-Verbrauch und Belegprüfung), summiert über die
  Worker; zwölf Alarmregeln mit promtool-Tests, Compose-Profil `monitoring`, `METRICS_ENABLED` und `METRICS_TOKEN`.
- **2026-09-19, Fassung v14 (Review der Behebung, D32):** Review von `3e6dd10..c0fe5fd` (0 kritisch, 4 schwer,
  21 klein, 7 geringfügig, dazu 9 ältere Punkte), behoben in 44 Commits (Code-Korrekturen mit zuerst rotem
  Test, Build-Änderungen am gebauten Image geprüft): Unterthemen von Teil 2 vor der Chunk-Kappung, eigene Threads für Proben und `/metrics`, ZIM-Sync mit Endstatus, Sperre,
  Wiederholung und `KompendiumZimSyncHangs`, Templates robust gegen JSON ohne Objekt und verschwindende
  Dateien, öffentliche Status ohne Fehlertexte, Metalink-Host nach Weiterleitungen geprüft und auf 1 MiB
  begrenzt, Start ohne `rm -rf`, Sidecars ohne API-Metriken, Methode als Label begrenzt, Fehlerquote ohne
  Proben, LLM-Alarm aus Zählern, 13 Alarmregeln mit je einem auslösenden und einem ruhigen promtool-Fall und
  Abgleich aller Metriknamen gegen einen echten Abruf (die Angabe „zwölf Alarmregeln mit promtool-Tests“ in
  v13 war zu hoch gegriffen: fünf Regeln hatten keinen Testfall), Lehrplan-Cache mit Zustand, edu-sharing-Cache
  mit Index, Formatversion und Start ohne lesbare Datei, Auflistung in der Frist und ohne Endlosseiten,
  Teile-Semantik (D32), Basis-Image per Digest mit Dependabot, Tests ohne lokale `.env`. Testsuite 449 Tests,
  93,2 % Zweigabdeckung, Ruff und mypy strict grün.
- **2026-09-19, Fassung v15 (Nachprüfung, D32):** drei weitere Prüfer auf `c0fe5fd..0e806ca` (1 schwer, 14 klein,
  10 geringfügig), behoben in 16 Commits: kein Abbruch und keine Download-Schleife bei einem Archiv, das libzim
  nicht öffnen kann, frühe Wiederholung nur für fortsetzbare Fehler, letzter abgeschlossener Lauf bleibt sichtbar,
  SIGTERM in den Schleifen, Sperre mit Identität, `KompendiumStatusIncomplete`, Metalink-Host vor dem Lesen geprüft
  und Grenze 8 MiB, Teile-Prüfung vollständig, Hinweistext für einen unlesbaren Lehrplan-Cache, Dependabot nur für
  Digests und Image-Build in der GitHub-CI (Nachtrag 3 im Audit-Bericht). Testsuite 478 Tests, 93,5 %
  Zweigabdeckung, Ruff und mypy strict grün.
- **2026-09-23, Fassung v22 (Abgleich mit dem Code):** Datierte Nachträge, wo der Plan dem Code widersprach,
  statt den Text umzuschreiben. Kopf und 12: Phase 6 ist mit Fassung v17 umgesetzt, ihren v1-Teil hat Umbau U1
  wieder entfernt; Phase 7 teilweise. 2, 3.1, 7, 8.1, 10, 11, 13 und 14 (D14, D26): v1-Vertrag und `mode` sind
  entfallen, die Nachfolger stehen dabei. 4.2: Die Begriffsklärung wählt über Kontextwörter statt über `subject`,
  der Absatzfilter prüft den Themenstamm statt Aliase, und der Kontext einer Sammlung kommt nur aus
  `ccm:educationalcontext` (`sources/zim/registry.py`, `service.py`). Code unverändert.
- **2026-09-20, Fassung v21 (Umbau U2 und U3):** Zwei neue Endpunkte, beide ohne generative KI.
  `POST /api/v2/knowledge` gibt die Artikel des Korpus mit ihren Abschnitten heraus, wahlweise nur aus
  bestimmten Archiven (`ZimRegistry.only`), gedeckelt über `max_chars`. `POST /api/v2/entities` erkennt
  Entitäten in **zwei Schichten, die unabhängig voneinander ausfallen dürfen**: das spaCy-Modell findet Namen
  und braucht keine Archive, der Titelindex der Archive findet Begriffe, die einen Artikel haben
  (`ZimArchive.has`, ein Titelblick ohne Entpacken). Die Verknüpfung hängt Artikel, Lead und die Art aus dem
  Lead an (`classify_entity`). Der erste Entwurf band die Erkennung an die Archive; ohne Wikipedia-ZIM hätte
  sie fast nichts gefunden, und dieselbe Eingabe hätte je Installation etwas anderes ergeben — deshalb der
  Schnitt. spaCy ist der optionale Extra `entities`, das Modell `de_core_news_md` steckt mit fester Fassung im
  Image, und `/health` meldet unter `entities`, ob es geladen ist. Die Kompendium-Erzeugung ist unberührt.
  Testsuite 571 Tests.
- **2026-09-20, Fassung v20 (Umbau U1: der alte Vertrag ist weg):** `app/api/v1/` mit seinen acht Endpunkten,
  `MIGRATION.md`, `knowledge/chunking.py`, `synthesis/translate.py` samt Prompt und die vier v1-Testdateien sind
  gelöscht. Der Dienst hat noch 16 Endpunkte, alle unter `/api/v2` plus `/health` und `/ready`. Grund: Der
  Neubau soll schlank bleiben und ohne generative KI auskommen; die Übersetzung ging nur mit LLM, die Zerlegung
  war ein internes Detail als Endpunkt. Der Plan für die weiteren Schritte steht in
  [docs/umbau.md](docs/umbau.md) (Entitäten, Wissenstexte, QA ohne LLM, `enrichment`, Verwaltung). Testsuite
  548 Tests (von 573; die 25 gelöschten prüften v1).
- **2026-09-20, Fassung v19 (Umgebung, Sichtbarkeit):** Repository und b-api gehören zusammen und sind beide
  frei einstellbar. `EDU_SHARING_BASE_URL` steht jetzt auf Staging (`repository.staging.openeduhub.net`), die
  Produktion (`redaktion.openeduhub.net`) daneben auskommentiert; `B_API_BASE_URL` ist leer und heißt dann: die
  b-api des eingestellten Repositories (`b-api.staging` bzw. `b-api.prod`, beide am 2026-09-20 erreichbar
  geprüft). Ein ausdrücklicher Wert wird befolgt, ein Wert aus der anderen Umgebung beim Start benannt — vorher
  mischte der Standard Produktions-Repository mit Staging-b-api, ohne dass es jemand sah. Sichtbar ist beides
  nun in `/health` (`edu_sharing.repository`, `llm.host`), ebenso der Matcher mit seinen Komponenten
  (`matching.components`, `matching.embeddings`): Ein konfiguriertes, aber nicht ladbares Model2Vec-Modell ließ
  den Dienst bisher still schwächer rechnen und stand nur als Warnung im Log. Auch `/docs` zeigt jetzt für beide
  Kompendium-Endpunkte ein Beispiel, das der Endpunkt annimmt (Test dazu). Testsuite 573 Tests.
- **2026-09-20, Fassung v18 (lauffähiges Image, Installation):** Das Image wurde lokal gebaut und gefahren, und
  dabei zeigte sich ein Fehler, den weder Tests noch CI sehen konnten: Mit der Standardeinstellung zwei Worker
  tötete der Elternprozess von uvicorn bei **jeder** Kompendium-Anfrage den arbeitenden Worker, weil dieser
  während der Arbeit in C-Code die Interpreter-Sperre hält und den Healthcheck nicht beantwortet (Abschnitt 10).
  Wie oft es zuschlägt, hängt an der Last der Maschine — auf einer leerlaufenden fällt es nicht auf.
  `app/serve.py` setzt das Fenster jetzt auf `REQUEST_TIMEOUT_S` plus 60 Sekunden; belegt rot/grün unter
  `--cpus 0.4`: ohne den Fix ein getöteter Worker, mit ihm keiner. `scripts/smoke_image.py` fährt das gebaute
  Image und lässt es ein Kompendium erzeugen — die Lücke, durch die der Fehler kam: die CI baute das Image,
  fuhr es aber nie. Außerdem: `.env.example` dokumentiert jede Einstellung und
  jede Prozessvariable (neuer Test `tests/test_env_example.py`), die tote Einstellung `APP_NAME` ist entfernt
  (`/health` nennt den Dienst fest, so verlangt es der v1-Vertrag), `ZIM_BOOTSTRAP_DOWNLOAD` steht in der
  Vorlage auf `true` — sonst schaltete ein kopiertes `.env` den Erststart-Download still ab —, das
  Embedding-Modell wird im Dockerfile vor dem Quelltext geladen (Schicht bleibt über Code-Änderungen im Cache),
  und `docs/installation.md` führt von einem frischen Debian 13 bis zum ersten Kompendium.
- **2026-09-20, Fassung v17 (Phase 6 und Request-IDs):** Der Vertrag des alten Dienstes läuft auf dem Neubau
  (`app/api/v1/`: Kompendium, beide Pipelines, Linker, QA, Split, Synonyme, Übersetzung), mit ehrlichen
  Statuscodes, `statistics.notes`, `parts_status` je Teil und der Teil-Regeneration
  (`compose/regeneration.py`); `MIGRATION.md` beschreibt den Umstieg. Neu außerdem: jede Antwort trägt
  `X-Request-ID`, jede Logzeile der Anfrage nennt sie, und ein unerwarteter Fehler wird geloggt und als 500 mit
  `request_id` beantwortet (Audit OPS-03). Behoben außerdem ein Fehler, den erst die Linux-CI zeigte: Linux gibt
  die Inode einer gelöschten Datei an die nächste weiter, deshalb hielt ein pausierter Lauf die übernommene
  Sperre für seine eigene; die Sperre vergleicht jetzt auch ihren Text. Die CI war seit Fassung v15 rot, ohne
  dass es jemand sah (`gh` war nicht angemeldet); seit `1b475dd` ist sie grün. Testsuite 554 Tests, Ruff und
  mypy strict grün.
- **2026-09-19, Fassung v16 (LLM-Schalter, D33):** `extraction` und `generation` ersetzen `mode` (4.7, 8.2):
  LLM-Satzauswahl je Baustein (`synthesis/selection.py`, Prompt `passage_selection` v1), Steuerung über alle
  Bausteine (`synthesis/extraction.py`), Kandidaten aus den Scores der Policy (`slot_scores`), Status
  `ki-ausgewählt`, Frontmatter und Audit mit Blöcken je Schalter, CLI `--extraction` und `--generation`,
  Metriken `llm_requested`/`llm_used` und `kompendium_llm_selections_total`, Router entfernt. Gemeinsamer
  budgetierter Aufruf für Auswahl und Synthese (`llm/call.py`). Behoben: leere Antworten von Reasoning-Modellen
  (`finish_reason=length`) durch `REASONING_ALLOWANCE`; Budget je Anfrage 40.000. Live gemessen (Optik): Auswahl
  16.467 Tokens in 11 s, beide Schalter 27.205 Tokens in 18 s. Eval `--llm-extraction` mit getrennten Sichten
  Klassifikation und gedruckt; Goldstandard: LLM 77 richtige und 54 falsche gedruckte Absätze gegen 63 und 44 der
  Regeln (ohne Model2Vec). Ein Review ohne Kontext fand danach zwei schwere Fehler (eine Antwort mit Zahlen statt
  Zeichenketten leerte Bausteine; Listen und Tabellen konnten in zwei Bausteinen stehen) und zehn kleinere; alle
  behoben, dazu Entdoppelung über die Bausteine, Warnung für entfallene Umgebungsvariablen und Budget 60.000.
  Bewusst offen: die Kostenbuchung liegt doppelt in `ExtractionReport` und `LlmReport`; der Schreiber trennt die
  Auszüge erneut in Sätze (Nahtstellen können anders fallen, seit der Entdoppelung ohne bekannte Wirkung);
  `predictions_from_selection` zählt bei zurückgefallenen Bausteinen alle Sätze eines Absatzes. Testsuite 518 Tests,
  Ruff und mypy strict grün.
