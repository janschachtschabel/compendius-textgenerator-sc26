# Aufrufe: alter und neuer Dienst

[Übergabe](README.md) · Stand 27.11.2026 · Release 2.28.0

Diese Seite zeigt, wie die aufrufenden Systeme vom alten Dienst (`/api/v1`) auf den neuen (`/api/v2`) umsteigen: die
Aufrufe vorher und nachher, die Profile, die Wahl der drei Teile und wie man aus der Antwort nur den fertigen Text
oder nur die QA-Paare holt, dazu den Aufruf über die b-api und Eingaben ohne Repository. Die Anfragen an den neuen
Dienst sind am 30.09.2026 gelaufen; die Beispiele mit Text statt Knoten (D114) und zu `X-B3-TraceId` am 05.11.2026
gegen 2.26.1 (mit `llm-free`), und alle Anfragekörper sind gegen das Schema von 2.28.0 geprüft. Den Weg über die b-api
beschreibt diese Seite nach ihrer Dokumentation; er geht, sobald der Proxy-Eintrag besteht
([Steckbrief](steckbrief.md), B-API). Die Aufrufe des alten Dienstes sind aus seinem Code abgeleitet (compendious
0.2.0), denn er läuft hier nicht mehr. Alle Felder mit Beispielen je Profil zeigt `/docs` des Dienstes.

## Was sich ändert

![Die drei Teile des Kompendiums im alten und im neuen Dienst](../entwicklung/bilder/alt_neu_teile.svg)

| Zweck | alter Dienst | neuer Dienst |
|---|---|---|
| Kompendium zu einem Thema | `POST /api/v1/pipeline-compendium-only` (Linker, dann Kompendium) oder `POST /api/v1/compendium` mit `input_type: "text"` | `POST /api/v2/compendium` mit `topic` |
| QA-Paare zu einem Text | `POST /api/v1/qa` | `POST /api/v2/qa` mit `text` |
| QA-Paare zu einem Thema | `POST /api/v1/pipeline` (Kompendium und Paare in einem Aufruf) | `POST /api/v2/qa` mit `topic`: erzeugt Teil 1 selbst und fragt ihn ab |
| Begriffe mit Wikipedia-Artikel | `POST /api/v1/linker` (live bei Wikipedia) | `POST /api/v2/entities` (lokal, mit Wikidata- und GND-Nummer) |
| Länge | `config.length`, Vorgabe 6.000 Zeichen | `target_length`, Vorgabe des Profils, in allen 30.000 (D70, bis dahin 12.000); eine Richtgröße, der Text wird so lang, wie die Quellen tragen; seit 2.19.0 in den wörtlichen Profilen oft deutlich länger (D102) |
| Eingang | ein Text, aus dem ein LLM Begriffe zieht | `topic`, ein Material oder eine Sammlung als Text (`material`, `collection_context`), eigene Quellen (`sources`) oder ein Knoten des Repositorys (`node_id`, `collection_id`) |
| Zugang | ohne Schlüssel | direkt: Header `X-API-Key`, sobald `API_KEYS` gesetzt ist; über die b-api: der Schlüssel der b-api als `Authorization: Bearer <Schlüssel>`; der Dienst bekommt von ihr ein Delegations-Token (siehe [Über die b-api](#über-die-b-api)) |
| Grenze | 60 Anfragen je Minute und IP | keine im Dienst (`RATE_LIMIT`, Vorgabe 0, D104); die b-api begrenzt je Schlüssel |
| Fehler | HTTP 200 mit „# Fehler bei der Generierung“ als Text | HTTP-Status mit JSON (siehe [Fehler](#fehler)) |
| Nachverfolgung | keine | B3-Header (`X-B3-TraceId`) werden gelesen und weitergegeben; die Antwort nennt die Spur in `X-B3-TraceId` |

## Profile

Eine Anfrage ohne `preset` läuft mit `PRESET_DEFAULT` des Servers, ausgeliefert `best-quality-generated`, und auf einem Server ohne
LLM mit `llm-free`; ein anderes Profil wählt `preset` im Aufruf. Die Aufrufe auf dieser Seite nennen deshalb nur dann
ein Profil, wenn sie ein anderes zeigen. Das Profil bestimmt, wo das LLM mitarbeitet; alles andere rechnet der Dienst
lokal. Ebenso das Template von Teil 1: `template_id`, sonst `TEMPLATE_DEFAULT`, ausgeliefert `sc26`.

![Güte, Zeit und Kosten des alten Dienstes und der vier Profile vor D69 (M45; die Tabelle nennt alle fünf nach M91)](../entwicklung/bilder/qualitaet_zeit_kosten.svg)

| Profil | Was das LLM tut | Teil 1 und 2 allein | Tokens | wofür |
|---|---|---|---|---|
| `llm-free` | nichts | 2,9 s | 0 | Massenabrufe; **Standard ohne LLM** |
| `balanced` | wählt unsichere Hauptartikel, nennt Übersicht und Teile des Themas | 3,8 s | rund 320 | schnelle Abrufe mit wenig LLM |
| `best-quality` | dazu: ordnet die Absätze den Bausteinen zu, prüft die Lehrplanbezüge | 15 s | rund 52.000 | Vorbereitung durch die Redaktion |
| `best-quality-generated` | dazu: schreibt den Text neu zum angefragten Thema, Bausteine ohne Belege aus Modellwissen (seit D72), Modellwissen markiert (sichtbar mit `model_knowledge_label`, D76) | 28 s | rund 89.000 | lesbarer Fließtext; **Standard mit LLM** (`PRESET_DEFAULT`, D82) |
| `best-coverage-generated` | wie `best-quality-generated`, aber jeder Baustein vollständig zum angefragten Thema: aus den Belegen, wo sie das Thema treffen, sonst aus Modellwissen (markiert) | 33 s | rund 112.000 | Sammelthemen und Themen mit Aspekt („OER-Förderungen“), alle Bausteine gefüllt |

Zeit und Tokens: Median, Teil 1 und 2 eines Kompendiums allein an neun Themen, mit dem zehnfachen Bausteinbudget
(D102), Release 2.20.0 im Einmal-Container mit `gpt-6-luna` über OpenAI (Messung M91,
[Entscheidungsvorlage](../entwicklung/07-entscheidungsvorlage.md)). Der alte Dienst brauchte im besten Fall 35 s und
7.900 Tokens (M45, [01-alt-und-neu.md](../entwicklung/01-alt-und-neu.md)). In jedem Profil hört jeder Prompt das
angefragte Thema (D72); in den beiden schreibenden Profilen formuliert das LLM es zuerst, wenn `topic` ein Text ist
(mehr als sechs Wörter oder 60 Zeichen, ein Satz, eine Frage) oder ein Knoten (`node_id`) oder eine Sammlung
(`collection_id`) ohne Thema kommt. Gleichzeitig mit anderen dauert es länger ([Lastmessung](README.md#lastmessung-vom-29092026)). Bei `/api/v2/qa` schreiben `llm-free`
und `balanced` die Paare mit Regeln aus dem Satzbau, die drei Profile ab `best-quality` mit dem LLM.

## Vorbereitung

```bash
export KOMPENDIUM=https://kompendium.example.org   # Adresse des Dienstes
export API_KEY=...                                 # einer der Schlüssel aus API_KEYS
export ALT=https://alt.example.org                 # der alte Dienst, nur für die Vergleiche
```

Die Beispiele brauchen `curl` und `jq`. Ein Kompendium kann mit `best-quality` unter Last 40 s dauern; `--max-time 180`
lässt dafür genug Zeit. Die Frist des Dienstes ist länger (`REQUEST_TIMEOUT_S`: mit OpenAI 300 s, mit academiccloud
600 s): Wer nie vor dem Dienst abbrechen will, nimmt `--max-time 630`. Unter Windows (Git Bash, PowerShell) schickt curl Umlaute aus `-d` nicht als UTF-8, der Dienst
antwortet dann mit 422: dort den Körper aus einer UTF-8-Datei senden (`--data-binary @anfrage.json`).

### Über die b-api

Hinter der b-api ruft man den Dienst über ihren Proxy, mit dem Schlüssel der b-api statt `X-API-Key`. Die Pfade
hinter dem Proxy-Namen sind dieselben wie direkt. Die b-api prüft den Schlüssel, begrenzt und bucht je Schlüssel und
gibt dem Dienst ein Delegations-Token `bdt_…` mit (`forwardDelegation`); der Dienst reicht es für seine eigenen
LLM-Aufrufe unverändert zurück, so laufen auch deren Kosten auf den Schlüssel des Aufrufers
(`B_API_KEY_SOURCE=auto`, die Vorgabe, oder streng `delegation`; `API_KEYS` bleibt leer, D117, D122). Soll die Person dabei sein, ruft man
über den Repository-Proxy `/bapi/**` des Repositorys mit einer edu-sharing-Sitzung ([Leitfaden 2.2](leitfaden/02-2-dienst-hinter-b-api.md)).
Lehnt die b-api das Token für das LLM ab, läuft die Anfrage mit den Regeln weiter wie `llm-free`, statt zu scheitern
(D106).

```bash
export BAPI=https://b-api.staging.openeduhub.net   # die b-api (hier Staging)
export BAPI_KEY=...                                 # ein Schlüssel der b-api: Nutzer, Gast oder Anwendung

curl -sS --max-time 330 -X POST "$BAPI/api/v1/proxy/compendious-text-generator/api/v2/compendium" \
  -H "Authorization: Bearer $BAPI_KEY" -H 'Content-Type: application/json' \
  -d '{"topic": "Photosynthese", "parts": ["world"]}' \
  | jq -r '.markdown' > photosynthese.md
```

`Bearer` mit großem B und genau ein Schlüssel-Header: ein kleines `bearer` oder ein zusätzlicher ungültiger
`X-API-Key` beantwortet die b-api mit 401. Der Proxy-Eintrag braucht ein Timeout von mindestens 330 s (Frist des
Dienstes 300 s plus Reserve). Die übrigen Beispiele dieser Seite gehen ebenso: `$KOMPENDIUM` durch
`$BAPI/api/v1/proxy/compendious-text-generator` ersetzen und `X-API-Key` durch `Authorization: Bearer`.

### Anfragen verfolgen

Wer eine Anfrage über mehrere Dienste verfolgt, schickt die B3-Header mit (`X-B3-TraceId`, `X-B3-SpanId`, oder W3C
`traceparent`); ohne sie beginnt der Dienst eine neue Spur (D115). Die Antwort nennt die Spur im Header
`X-B3-TraceId`, die Logzeilen des Dienstes in `trace_id`, und an b-api und edu-sharing geht sie weiter. Mit dieser
Kennung findet der Betrieb eine Anfrage im Log:

```bash
curl -sS --max-time 180 -D - -o antwort.json -X POST "$KOMPENDIUM/api/v2/compendium" \
  -H "X-API-Key: $API_KEY" -H 'Content-Type: application/json' \
  -d '{"topic": "Photosynthese", "parts": ["world"]}' \
  | grep -i '^x-b3-traceid'
```

## Alt und neu im Vergleich

Der alte Dienst schrieb nur Teil 1, das Weltwissen; Lehrplanbezüge und Sammlung gab es nicht.

**Kompendium mit Teil 1, 2 und 3**, Teil 3 aus der Sammlung mit der `collection_id`:

```bash
# alt: ein LLM nennt Begriffe, dann schreibt ein LLM das Weltwissen (6.000 Zeichen)
curl -sS -X POST "$ALT/api/v1/pipeline-compendium-only" -H 'Content-Type: application/json' \
  -d '{"text": "Optik"}' \
  | jq -r '.compendium_output.markdown' > optik.md

# neu: Weltwissen, Lehrplanbezüge und die Sammlung Optik der WLO-Staging
curl -sS --max-time 180 -X POST "$KOMPENDIUM/api/v2/compendium" \
  -H "X-API-Key: $API_KEY" -H 'Content-Type: application/json' \
  -d '{"topic": "Optik", "collection_id": "9e7ae956-e9df-430f-bace-f3db4b910013"}' \
  | jq -r '.markdown' > optik.md
```

**Kompendium mit Teil 1 und 2**, ohne Sammlung:

```bash
# alt: derselbe Aufruf
curl -sS -X POST "$ALT/api/v1/pipeline-compendium-only" -H 'Content-Type: application/json' \
  -d '{"text": "Photosynthese"}' \
  | jq -r '.compendium_output.markdown' > photosynthese.md

# neu: ohne collection_id entfällt Teil 3
curl -sS --max-time 180 -X POST "$KOMPENDIUM/api/v2/compendium" \
  -H "X-API-Key: $API_KEY" -H 'Content-Type: application/json' \
  -d '{"topic": "Photosynthese"}' \
  | jq -r '.markdown' > photosynthese.md
```

**QA-Paare** zu einem Thema:

```bash
# alt: Kompendium und Paare in einem Aufruf
curl -sS -X POST "$ALT/api/v1/pipeline" -H 'Content-Type: application/json' \
  -d '{"text": "Photosynthese", "config": {"qa": {"num_pairs": 10}}}' \
  | jq '.qa_output.qa'

# neu: der Dienst erzeugt Teil 1 und fragt ihn ab
curl -sS --max-time 180 -X POST "$KOMPENDIUM/api/v2/qa" \
  -H "X-API-Key: $API_KEY" -H 'Content-Type: application/json' \
  -d '{"topic": "Photosynthese", "count": 10}' \
  | jq '.pairs'
```

Ohne Profil gilt `PRESET_DEFAULT`, ausgeliefert `best-quality-generated`: Das LLM schreibt die Paare (ohne LLM
`llm-free`). Mit `"preset": "balanced"` oder `"llm-free"` schreiben Regeln sie aus dem Satzbau, ohne Tokens. Paare zu
einem vorhandenen Text, alt und neu, stehen unter [QA-Paare](#qa-paare).

## Die Antwort

Den fertigen Text trägt `.markdown`, im alten Dienst `.compendium_output.markdown`: YAML-Frontmatter (Quellen, Stand
der Archive, KI-Kennzeichnung nach Art. 50 AI Act), dann `# Kompendium: Photosynthese`, `## Teil 1 · Weltwissen`,
`## Teil 2 · Lehrplanbezüge` und `## Teil 3 · Die Sammlung im Überblick`, soweit angefordert. Die Antwort, gekürzt:

```
{
  "topic": "Optik",
  "markdown": "---\nkompendium_version: 2\n…\n---\n\n# Kompendium: Optik\n\n## Teil 1 · Weltwissen\n…",
  "frontmatter": {"parts": ["world", "curricula", "collection"], "ai_disclosure": "Maschinell erstellter Text …", …},
  "sections": [{"slot_id": "sc26_1", "title": "1 · Themendefinition", "text": "…", "status": "maschinell-extraktiv", …}, …],
  "curricula": {"available": true, "summary": {…}, "entries": [{"label": "…", "lehrplan": "…", …}, …],
                "markdown": "## Teil 2 · Lehrplanbezüge\n…"},
  "collection": {"available": true, "summary": {"materials": 168, …}, "markdown": "## Teil 3 · Die Sammlung im Überblick\n…"},
  "sources": [{"source_id": "wikipedia:Optik", "title": "Optik", "url": "…", "license": "CC BY-SA 4.0", …}, …],
  "parts_status": {"world": "ok", "curricula": "ok", "collection": "ok"},
  "audit": {"preset": "balanced", "llm_tokens": {"prompt": 206, "completion": 262, "total": 468, "calls": 1}, …},
  …
}
```

Was die Antwort sonst trägt:

| Ausdruck | liefert |
|---|---|
| `jq -r '.markdown'` | das ganze Kompendium als Markdown |
| `jq -r '.sections[] \| select(.text != "") \| "## \(.title)\n\n\(.text)\n"'` | nur Teil 1, Baustein für Baustein |
| `jq -r '.curricula.markdown'` | nur Teil 2 |
| `jq -r '.collection.markdown'` | nur Teil 3 |
| `jq '.parts_status'` | je Teil `ok`, `empty`, `incomplete` oder `unavailable` (ohne `collection_id` steht Teil 3 auf `unavailable`) |
| `jq '.audit.llm_tokens'` | Tokens und LLM-Aufrufe dieser Anfrage; `cached` ist der Teil der Eingabe aus dem Prompt-Cache, den der Anbieter niedriger abrechnet |
| `jq -r '.audit.preset'` | das Profil, mit dem die Anfrage lief |
| `jq -r '.topic, .resolution.title'` | das Thema der Überschrift und den Artikel, auf den es sich auflöste: `.topic` ist in jedem Profil das angefragte Thema („Inklusion im Sportunterricht“), `.resolution.title` der Artikel („Inklusive Pädagogik“, D75) |
| `jq '.sources[] \| {title, url, license}'` | die Belege hinter den Nummern im Text |
| `jq '.frontmatter'` | die Angaben des Vorspanns als Objekt, auch wenn der Text ohne Vorspann kommt |
| `jq '.curricula.entries[] \| {label, lehrplan, bundesland, klassenstufe}'` | Teil 2 als Liste, je Element Text, Lehrplan, Land und Klasse |

Ein Baustein in `.sections[]` trägt `slot_id` (`sc26_1` bis `sc26_13` im Template `sc26`), `title`, `text` (Markdown mit
Belegnummern) und `status`: `maschinell-extraktiv` (wörtlich aus den Quellen), `ki-ausgewählt` (wörtlich, die Auswahl
traf das LLM), `ki-generiert` (vom LLM formuliert), `maschinell-generiert` (vom Dienst zusammengestellt: Akteure,
Quellen, Glossar), `redaktionell-geprüft` (aus `existing_markdown` behalten) oder `leer`.

**Marker im Text.** Das Markdown trägt unsichtbare HTML-Kommentare, jeden auf einer eigenen Zeile:
`<!-- kompendium:section … -->` unter jeder Überschrift eines Bausteins und `<!-- f: … -->` … `<!-- /f -->` um die
Blöcke von Teil 2 und 3 (Land, Stufe, Lehrplan, Sammlung) und um Sätze aus Modellwissen. Ein `<!--` aus fremdem Text
steht maskiert als `<\!--` da, jedes echte ist also ein Marker. Gerendert sieht man sie nicht, auch nicht, welcher Satz
aus Modellwissen stammt: Den sichtbaren Vermerk `[Modellwissen]` dahinter gibt es nur mit
`"model_knowledge_label": true` (D76), ohne ihn geht ein fertiger Text an Endkunden. Die Bausteinmarker braucht
ein späterer Aufruf, der geprüfte Bausteine mit `existing_markdown` behält; wer ein Kompendium dafür aufhebt, speichert
`.markdown` unverändert. Reinen Text ohne Marker liefert:

```bash
jq -r '.markdown | gsub("<!--[^>]*-->\n?"; "")' antwort.json > kompendium.md
```

Der Ausdruck trifft nur die Marker: Keiner enthält ein `>`, denn ihre Werte sind feste Wörter, Hashes oder
prozentkodiert, und jeder steht allein auf seiner Zeile. In drei Antworten vom 30.09.2026 mit 80 bis 135 Markern blieb
danach keiner übrig.

Ohne Frontmatter beginnt der Text mit der Überschrift: `"frontmatter_in_markdown": false` in der Anfrage. Die Daten des
Frontmatters stehen dann weiter in `.frontmatter`.

Ein anderes Profil als das des Servers wählt `preset` im Aufruf:

```bash
# best-quality: das LLM ordnet zusätzlich die Absätze zu und prüft die Lehrplanbezüge
curl -sS --max-time 180 -X POST "$KOMPENDIUM/api/v2/compendium" \
  -H "X-API-Key: $API_KEY" -H 'Content-Type: application/json' \
  -d '{"topic": "Photosynthese", "preset": "best-quality"}' \
  | jq -r '.markdown' > photosynthese-best.md

# best-coverage-generated: jeder Baustein vollständig zum angefragten Thema, aus den Belegen, wo sie es treffen, sonst
# aus Modellwissen (im Markup markiert, sichtbar als [Modellwissen] nur mit "model_knowledge_label": true)
curl -sS --max-time 240 -X POST "$KOMPENDIUM/api/v2/compendium" \
  -H "X-API-Key: $API_KEY" -H 'Content-Type: application/json' \
  -d '{"topic": "Inklusion im Sportunterricht", "parts": ["world"], "preset": "best-coverage-generated"}' \
  | jq -r '.markdown' > inklusion-sport.md
```

## Die drei Teile wählen

![Welche Felder der Anfrage welchen Teil speisen und wo er in der Antwort steht](bilder/anfrage_teile.svg)

`parts` nennt die Teile; ohne das Feld sind es alle drei. Teil 3 beschreibt eine Sammlung: die aus `collection_id` oder,
wenn das Feld leer ist, eine Sammlung des eingestellten Repositorys in `node_id` (D77). Ohne Sammlung enthält das
Kompendium Teil 1 und 2, auch wenn `knowledge_collection_id` gesetzt ist, und `parts_status` meldet Teil 3 als
`unavailable`; `parts: ["collection"]` allein ist dann ein 422, mit einem Material in `node_id` ebenso (D119).

Eine Sammlung kann drei Rollen haben, meist mit derselben ID:

| Rolle | Feld | Was geschieht |
|---|---|---|
| Thema und Kontext | `collection_id` oder `node_id` | ohne `topic` ist ihr Titel das Thema, mit `topic` führt das Thema; ihre Stufen und Fächer kommen dazu |
| Teil 3 | `collection_id` oder `node_id` | beschreibt die Sammlung, wenn `parts` Teil 3 enthält |
| Quelle für Teil 1 | `knowledge_collection_id` | ihre Materialien sind Quellen (siehe unten) |

```bash
# Teil 1 und 2, ohne Teil 3 und ohne Frontmatter
curl -sS --max-time 180 -X POST "$KOMPENDIUM/api/v2/compendium" \
  -H "X-API-Key: $API_KEY" -H 'Content-Type: application/json' \
  -d '{"topic": "Photosynthese", "parts": ["world", "curricula"], "frontmatter_in_markdown": false}' \
  | jq -r '.markdown' > photosynthese.md

# nur Teil 1 (rund 26.000 Zeichen bei Photosynthese; Teil 2 bringt weitere 70.000)
curl -sS --max-time 180 -X POST "$KOMPENDIUM/api/v2/compendium" \
  -H "X-API-Key: $API_KEY" -H 'Content-Type: application/json' \
  -d '{"topic": "Photosynthese", "parts": ["world"], "frontmatter_in_markdown": false}' \
  | jq -r '.markdown' > photosynthese-teil1.md
```

### Teil 3: die Sammlung

`collection_id` ist die Knoten-ID einer Sammlung in edu-sharing. Teil 3 beschreibt sie: Kennzahlen (Materialtypen,
Stufen, Fächer, Lizenzen), dann je Inhalt eine Zeile mit Link, Beschreibung, Schlagwörtern, Typ, Stufe, Lizenz und
`nodeId`, danach die Untersammlungen mit ihren Inhalten. Fehlt `topic`, ist der Titel der Sammlung das Thema.

```bash
# Kompendium zur Sammlung Optik der WLO-Staging, alle drei Teile
curl -sS --max-time 180 -X POST "$KOMPENDIUM/api/v2/compendium" \
  -H "X-API-Key: $API_KEY" -H 'Content-Type: application/json' \
  -d '{"collection_id": "9e7ae956-e9df-430f-bace-f3db4b910013"}' \
  > optik.json
jq -r '.topic' optik.json                  # Optik, der Titel der Sammlung
jq -r '.collection.markdown' optik.json    # nur Teil 3
jq '.collection.summary.materials' optik.json
```

Ohne Zugangsdaten liest der Dienst nur Öffentliches; mit `EDU_SHARING_USER` und `EDU_SHARING_PASSWORD`, etwa einem
Gastkonto der WLO, alles, was dieses Konto lesen darf, Knoten und Sammlungen (D112). Eine Sammlung liest er höchstens
alle `COLLECTION_CACHE_TTL_S` (eine Stunde) neu.

### Eine Sammlung als Quelle für Teil 1

`knowledge_collection_id` nennt eine Sammlung, deren Materialien Teil 1 als weitere Quellen nutzt, neben Wikipedia und
Klexikon, gleich unter welcher Lizenz (D70). Der Dienst nimmt bis zu 30 Materialien (`KNOWLEDGE_MAX_MATERIALS`); ihre
Absätze stehen im Text mit Belegnummer wie die der Wikipedia. Teil 1 muss dabei sein, sonst 422. Zwei Schalter, beide
nur mit `knowledge_collection_id` (sonst 422):

| Feld | Vorgabe | Wirkung |
|---|---|---|
| `knowledge_fulltext` | `false` | `false`: je Material seine Beschreibung aus den Metadaten (ab 40 Zeichen), kein Text wird geholt. `true`: dazu sein Volltext (`textContent`, bis `KNOWLEDGE_MAX_CHARS` Zeichen, eine Woche gecacht) |
| `knowledge_depth` | `0` | `0`: nur die Materialien der Sammlung selbst. `1` bis `5`: dazu die ihrer Untersammlungen bis zu dieser Tiefe; die Sammlungen geben reihum je ein Material ab, bis die 30 erreicht sind, ein Material in mehreren zählt einmal |

Kompendiale Texte (`ccm:oeh_collection_compendium_text`) liest der Dienst nie, auch nicht die von Untersammlungen: Sie
sollen aus ihm erst entstehen.

```bash
# Thema Optik, Materialien der Sammlung und ihrer Untersammlungen mit Volltext als Quellen, dieselbe Sammlung als Teil 3
curl -sS --max-time 180 -X POST "$KOMPENDIUM/api/v2/compendium" \
  -H "X-API-Key: $API_KEY" -H 'Content-Type: application/json' \
  -d '{"topic": "Optik", "collection_id": "9e7ae956-e9df-430f-bace-f3db4b910013", "knowledge_collection_id": "9e7ae956-e9df-430f-bace-f3db4b910013", "knowledge_depth": 1, "knowledge_fulltext": true}' \
  > optik.json
jq '.audit.knowledge | {considered, sources, empty, failed: (.failed | length), collections, depth, fulltext}' optik.json
jq '.sources[] | select(.project == "wlo_material") | {title, license, url}' optik.json
```

Bei der Sammlung Optik der Staging (anonym gelesen, 168 Inhalte, sechs Untersammlungen, 01.10.2026):

| Aufruf | Sammlungen | Quellen von 30 | ohne Text | nicht lesbar | Zeichen | Absätze |
|---|---|---|---|---|---|---|
| nur Beschreibungen (Vorgabe) | 1 | 25 | 5 | 0 | rund 15.500 | 25 |
| `knowledge_fulltext: true` | 1 | 22 | 1 | 7 | rund 41.000 | 181 |
| `knowledge_depth: 1` | 7, Quellen aus 5 | 20 | 10 | 0 | rund 6.500 | 20 |
| `knowledge_depth: 1` und Volltext | 7, Quellen aus 5 | 21 | 1 | 8 | rund 41.800 | 209 |

Viele Materialien der Untersammlungen haben keine Beschreibung; mit Tiefe lohnt deshalb der Volltext. Nicht lesbar
heißt: Das Repository gibt den Text anonym nicht heraus (mit `EDU_SHARING_USER` liest der Dienst, was das Konto lesen
darf). `collection_id` und `knowledge_collection_id` können auch verschiedene Sammlungen sein.

### Ein Material oder eine Sammlung als Eingang

`node_id` nennt einen Knoten im Repository. Der Dienst leitet Thema, Fach und Stufe aus seinen Metadaten ab;
`GET /api/v2/nodes/{node_id}` zeigt vorher, was er liest. Ein `topic` dazu geht vor.

```bash
curl -sS --max-time 180 -X POST "$KOMPENDIUM/api/v2/compendium" \
  -H "X-API-Key: $API_KEY" -H 'Content-Type: application/json' \
  -d '{"node_id": "ac66224b-42b0-4676-a53d-71b058dc780b", "parts": ["world"]}' \
  | jq '{thema: .topic, material: .node.title}'
```

### Ohne Repository: der Knoten als Text

Dasselbe geht ohne Zugang zum Repository (D114): `material` nennt Titel, Beschreibung, Schlagwörter, Fächer und
Stufen eines Materials, `collection_context` eine Sammlung mit ihrem Ort im Themenbaum. `path` sind die Sammlungen
darüber, von oben nach unten, die nächste zuletzt (ohne Fachportal); `children` die Untersammlungen, `materials` die Titel der ersten
Materialien und `neighbours` die anderen Untersammlungen der Elternsammlung, die das LLM als nicht gemeint hört.
Der Dienst liest die Felder wie die eines gelesenen Knotens und kommt zum selben Kompendium; `GET
/api/v2/nodes/{node_id}` liefert sie fertig unter `text_input`. `/knowledge` und `/qa` nehmen dieselben Felder.

Alle Felder außer `title` sind optional; je mehr der Ort im Themenbaum sagt, desto sicherer trifft vor allem das LLM
den gemeinten Artikel:

| Feld | `material` | `collection_context` | Wirkung |
|---|---|---|---|
| `title` | Pflicht | Pflicht | Titel des Materials oder der Sammlung; bei der Sammlung das Thema. Ein Titel ohne Sachbegriff („Grundlagen“, „Einführung“) steht mit dem nächsten aussagekräftigen Titel aus `path` |
| `description` | ja | – | Beschreibung; die Regeln suchen den Artikel in Titel und Beschreibung (D47) |
| `keywords` | ja | – | Schlagwörter; Kontextwörter für die Wahl des Artikels |
| `path` | – | ja | Sammlungen **darüber**, von oben nach unten, die nächste zuletzt, ohne Wurzel und Fachportal, höchstens drei Ebenen. Ohne LLM nehmen die Regeln den nächsten aussagekräftigen Titel daraus; mit LLM hört die Artikelwahl den ganzen Pfad |
| `children` | – | ja | eigene Untersammlungen (**darunter**); mit LLM sagen sie, was die Sammlung umfasst |
| `materials` | – | ja | Titel der ersten Materialien; mit LLM sagen sie, worum es geht |
| `neighbours` | – | ja | die anderen Untersammlungen der Elternsammlung; das LLM hört sie als **nicht** gemeint, nie als Inhalt |
| `subjects` | ja | ja | Fächer aus dem Vokabular von edu-sharing (Name, Alias oder URI), alle gleich gewichtet; ein unbekanntes ist ein 422 mit der Liste der Schulfächer. `subject` der Anfrage geht vor |
| `levels` | ja | ja | Bildungsstufen, etwa `Sekundarstufe I`; Kontextwörter wie die Stufen eines Knotens |
| `missing` | – | ja | die Teile des Orts, die das Repository nicht lieferte (`path`, `children`, `materials`, `neighbours`), wie `GET /api/v2/nodes/{id}` sie nennt; ein Text aus `text_input` übernimmt das Feld unverändert |
| `url` | ja | – | Adresse des Materials; wird angezeigt, nie abgerufen |

Wer `text_input` aus `GET /api/v2/nodes/{id}` einsetzt, übernimmt es samt `missing` unverändert; dann liest der Dienst
den Text genau wie den Knoten.

```bash
curl -sS --max-time 180 -X POST "$KOMPENDIUM/api/v2/compendium" \
  -H "X-API-Key: $API_KEY" -H 'Content-Type: application/json' \
  -d '{"collection_context": {"title": "Grundlagen", "path": ["Kernphysik"],
       "children": ["Atomaufbau", "Radioaktivität"], "neighbours": ["Kernspaltung", "Kernfusion"]},
       "parts": ["world"]}' \
  | jq '{thema: .topic, artikel: .resolution.title}'
```

Ein Material als Text, wie es in seinen Metadaten steht; der Titel nennt oft ein Format, den Artikel suchen die
Regeln in Titel und Beschreibung, mit LLM nennt ihn das LLM (D47). Ein Fach muss eines aus dem Vokabular von
edu-sharing sein (Name, Alias oder URI), sonst 422 mit der Liste der Schulfächer:

```bash
curl -sS --max-time 180 -X POST "$KOMPENDIUM/api/v2/compendium" \
  -H "X-API-Key: $API_KEY" -H 'Content-Type: application/json' \
  -d '{"material": {"title": "Stationsarbeit zur Optik",
       "description": "An sechs Stationen untersuchen die Lernenden, wie Licht an Linsen und Spiegeln gelenkt wird.",
       "keywords": ["Licht", "Linse", "Spiegel"], "subjects": ["Physik"], "levels": ["Sekundarstufe I"]},
       "parts": ["world"]}' \
  | jq '{thema: .topic, artikel: .resolution.title}'
```

Wer Knoten eines Repositorys hat, aber dem Dienst keinen Zugang geben will, liest sie selbst und schickt sie als
Text; die Felder liefert `GET /api/v2/nodes/{node_id}` (auf einem Dienst mit Zugang) fertig zum Einsetzen:

```bash
curl -sS "$KOMPENDIUM/api/v2/nodes/ac66224b-42b0-4676-a53d-71b058dc780b" -H "X-API-Key: $API_KEY" \
  | jq '.text_input'
```

Eigene Texte kommen mit `sources` (Titel, Text, URL, Lizenz, Autoren) als weitere Quellen in Teil 1, wie die
Materialien einer Wissens-Sammlung: je Zeile ein Absatz ab 40 Zeichen, zitiert wie ein Material und im
Quellenverzeichnis mit seiner Lizenz genannt; weitergegeben unter CC BY-SA 4.0 nur aus freier Lizenz (CC0, PDM,
CC BY, CC BY-SA). Teil 1 muss dabei sein. `audit.text_sources` zählt, was ankam (`sent`, `sources`, `empty`, `cut`):

```bash
curl -sS --max-time 180 -X POST "$KOMPENDIUM/api/v2/compendium" \
  -H "X-API-Key: $API_KEY" -H 'Content-Type: application/json' \
  -d '{"topic": "Lochkamera", "parts": ["world"],
       "sources": [{"title": "Lochkamera im Unterricht", "license": "CC BY 4.0", "authors": ["Beispiel-Autorin"],
         "url": "https://example.org/lochkamera",
         "text": "Mit einer Lochkamera sehen die Lernenden, dass sich Licht geradlinig ausbreitet: Das Bild steht auf dem Kopf.\nJe kleiner das Loch, desto schärfer und dunkler wird das Bild auf dem Pergamentpapier."}]}' \
  | jq '.audit.text_sources'
```

## Parameter der Anfrage

Alle Felder von `POST /api/v2/compendium` im Überblick; jedes ist optional, eine Anfrage braucht nur einen Eingang.
`/docs` erklärt jedes Feld mit Beispielen und Messwerten. Was der Betreiber einstellt (Vorgaben wie
`PRESET_DEFAULT`, `TEMPLATE_DEFAULT`, Grenzen, Zugang), steht in [konfiguration.md](konfiguration.md).

| Gruppe | Feld | Werte, Vorgabe | Wirkung |
|---|---|---|---|
| Eingang | `topic` | Text | Thema; geht vor dem Thema aus Knoten oder Sammlung |
| | `material`, `collection_context` | Objekt (oben) | Material oder Sammlung als Text statt `node_id` (D114) |
| | `node_id`, `repository` | Knoten-ID, Adresse der REST-API | Material oder Sammlung im Repository; `repository` nur, wenn es nicht das eingestellte ist |
| | `sources` | Liste von Texten | eigene Quellen für Teil 1 |
| | `subject` | Fach (Name, Alias, URI, WLO-ID) | entscheidet ein mehrdeutiges Thema und grenzt Teil 2 auf die Lehrpläne des Fachs ein; ohne: ein Fach im Thema („Physik: Optik“), sonst die Fächer des Knotens |
| Teile | `parts` | `world`, `curricula`, `collection`; alle drei | Teil 1 Weltwissen, Teil 2 Lehrplanbezüge, Teil 3 Sammlung |
| | `collection_id` | Sammlungs-ID | Sammlung für Teil 3; ohne `topic` auch das Thema |
| | `knowledge_collection_id`, `knowledge_depth`, `knowledge_fulltext` | ID; `0` bis `5`; `false` | Materialien einer Sammlung als Quellen für Teil 1 (oben) |
| Gestalt | `template_id` | `sc26` (13 Bausteine) oder `standard` (6), eigene per `PUT` | Gliederung von Teil 1 |
| | `target_length` | 2.000 bis 60.000, Vorgabe 30.000 | Richtgröße für Teil 1, kein Deckel: der Text wird so lang, wie die Quellen tragen |
| | `max_articles` | 1 bis 50, Vorgabe `CORPUS_MAX_ARTICLES` | Wikipedia-Artikel im Korpus; Thema und Klexikon-Zwilling immer dabei |
| | `empty_slot_policy` | `omit` oder `note`; Vorgabe des Templates | Baustein ohne Quellen weglassen oder mit Hinweis stehen lassen |
| | `frontmatter_in_markdown` | `true` | YAML-Vorspann mit KI-Kennzeichnung im Markdown; die Angaben stehen immer auch in `.frontmatter` |
| | `facets_visible` | `false` (Server: `FACETS_VISIBLE`) | Facetten als sichtbare `[Facette: Wert]` im Text statt nur in den Markern |
| | `model_knowledge_label` | `false` | Sätze aus Modellwissen enden sichtbar mit `[Modellwissen]` (für die Redaktion, nicht für Endkunden, D76) |
| | `language` | `de` | nur Deutsch |
| Profil | `preset` | `llm-free`, `balanced`, `best-quality`, `best-quality-generated`, `best-coverage-generated`; Vorgabe `PRESET_DEFAULT` | setzt alle Schalter darunter (siehe [Profile](#profile)) |
| Schalter (gehen dem Profil vor) | `article_choice` | `rule-based`, `llm`, `llm-thorough` | wer die Artikel des Themas wählt: die Regeln; das LLM nennt Übersichtsartikel und bis zu acht Teilartikel; dazu prüft es auch sichere Wahlen mehrdeutiger Wörter (D61) |
| | `matcher` | `hybrid_light`, `bm25`, `char_tfidf`, `lexicon_only`, `llm` | wie die Absätze ihren Baustein finden; `hybrid_light` nutzt Model2Vec |
| | `extraction` | `rule-based`, `llm` | wer die Stellen für Teil 1 auswählt |
| | `generation` | `rule-based`, `llm-fast`, `llm` | wörtliche Auszüge, einige Bausteine vom LLM geschrieben, alle vom LLM geschrieben |
| | `enrichment` | `sources-only`, `model-knowledge`, `model-knowledge-full` | ob das schreibende LLM eigenes Wissen ergänzen darf (markiert) |
| | `model_knowledge_check` | `rule-based`, `llm` | ob das LLM seine Sätze aus Modellwissen nachprüft |
| | `curriculum_check` | `rule-based`, `llm` | wer die gefundenen Lehrplanelemente beurteilt |
| Wiederverwendung | `existing_markdown`, `regenerate_sections` | früheres Kompendium; Baustein-IDs | redaktionell geprüfte Bausteine bleiben wörtlich, nur die genannten entstehen neu |

Ein Schalter, der ein LLM braucht, ist auf einem Server ohne LLM ein 422 (D119). `/api/v2/qa` nimmt die Eingänge `text`,
`topic`, `node_id` (mit `repository`), `material`, `collection_context`, dazu `subject`, `preset`, `article_choice`, `method`
(`rule-based` oder `llm`), `count`, `max_answer_length` und `levels` (siehe [QA-Paare](#qa-paare)).

## QA-Paare

```bash
# zu einem vorhandenen Text, etwa Teil 1 von oben; alt:
jq -Rs '{text: ., num_pairs: 10}' photosynthese-teil1.md \
  | curl -sS -X POST "$ALT/api/v1/qa" -H 'Content-Type: application/json' --data-binary @- \
  | jq '.qa'

# neu (höchstens 50.000 Zeichen):
jq -Rs '{text: ., count: 10}' photosynthese-teil1.md \
  | curl -sS --max-time 180 -X POST "$KOMPENDIUM/api/v2/qa" \
      -H "X-API-Key: $API_KEY" -H 'Content-Type: application/json' --data-binary @- \
  | jq '.pairs'

# zu einem Thema, die Paare vom LLM: best-quality (Teil 1 entsteht auch dann ohne LLM)
curl -sS --max-time 180 -X POST "$KOMPENDIUM/api/v2/qa" \
  -H "X-API-Key: $API_KEY" -H 'Content-Type: application/json' \
  -d '{"topic": "Photosynthese", "count": 10, "preset": "best-quality"}' \
  | jq '.pairs'
```

Die Antwort, gekürzt (zu einem Thema; zu einem `text` sind `topic` und `resolution` leer):

```
{
  "method": "rule-based",
  "topic": "Photosynthese",
  "resolution": {…},
  "node": null,
  "chars": 6347,
  "pairs": [{"question": "Was ist die Photosynthese?", "answer": "Die Photosynthese ist ein physiologischer Prozess …",
             "level": null}, …],
  "note": null,
  "llm_tokens": null
}
```

Die Paare stehen in `.pairs[]`, im alten Dienst in `.qa` (`/api/v1/qa`) oder `.qa_output.qa` (`/api/v1/pipeline`), je
mit `question`, `answer` und `level` (nur mit `levels` und dem LLM gesetzt, sonst `null`). `method` sagt, wer fragte
(`rule-based` oder `llm`), `note`, warum es weniger Paare als verlangt sind oder die Regeln einsprangen, `llm_tokens`
den Verbrauch (`null` ohne LLM-Aufruf) und `chars`, wie lang der Text war, aus dem die Paare entstanden. Nur die Paare
als Text: `jq -r '.pairs[] | "F: \(.question)\nA: \(.answer)\n"'`; als Liste ohne `level`:
`jq '[.pairs[] | {question, answer}]'`.

| alter Dienst | neuer Dienst |
|---|---|
| `num_pairs` 1 bis 200, Vorgabe 15 | `count` 1 bis 50, Vorgabe 5; eine Obergrenze: ein kurzer Text trägt weniger, `note` sagt dann, wie viele |
| `max_answer_length` 50 bis 1.000, Vorgabe 400 | `max_answer_length` 50 bis 2.000, Vorgabe 300 |
| `level_property` und `level_values` | `levels`, etwa `["Sekundarstufe I", "Sekundarstufe II"]`; nur das LLM ordnet Stufen zu |
| Antwort `.qa[]` mit `question`, `answer`, `level_value` | Antwort `.pairs[]` mit `question`, `answer`, `level`, dazu `method`, `note`, `llm_tokens` |

Gemessen am 29.09.2026: zehn Paare zu Photosynthese mit `best-quality` in 7 s für rund 2.000 Tokens, zu Teil 1 mit
`balanced` (Regeln) in unter 1 s; am 30.09. zum Thema ohne Profil (damals `balanced`, Regeln) in 3 s ohne Tokens.

## Weitere Funktionen

| Endpunkt | was er liefert |
|---|---|
| `POST /api/v2/entities` | Personen, Orte, Begriffe in einem Text, je mit Wikipedia-Artikel und Kennungen (Wikidata, GND, VIAF, DBpedia); `llm-free` mit Regeln, sonst nennt das LLM sie |
| `POST /api/v2/knowledge` | die Artikel zu einem Thema mit Einleitung und Abschnitten, ohne Zuordnung: Rohstoff für eigene Verarbeitung |
| `GET /api/v2/lehrplan/search?q=…` | Lehrplanelemente der MEM zu Stichwörtern (Teil 2 allein) |
| `GET /api/v2/collections/{id}/overview` | Teil 3 allein |
| `GET /api/v2/nodes/{id}` | Metadaten eines Materials oder einer Sammlung, das daraus abgeleitete Thema und unter `text_input` dieselben Angaben als Text für Aufrufe ohne Repository |
| `GET /api/v2/templates` | die Gliederungen von Teil 1: `sc26` (13 Bausteine, Vorgabe) und `standard` (6); eigene mit `PUT` und `ADMIN_TOKEN` |
| `existing_markdown`, `regenerate_sections` | ein früheres Kompendium mitschicken: redaktionell geprüfte Bausteine bleiben wörtlich, nur die genannten entstehen neu |
| `/ui/` | Prüfansicht für die Redaktion (`UI_ENABLED`): die Antworten aller Endpunkte im Browser, mit Herkunft je Absatz, Qualität, Zeit und Kosten |
| `/docs`, `/redoc` | die API mit Beispielen je Profil (`API_DOCS_ENABLED`) |
| `/health`, `/ready`, `/metrics` | Zustand, Bereitschaft, Messwerte für Prometheus; nur am internen Port 9000 (D110) |

```bash
# Entitäten in einem Text (unter Windows den Körper aus einer UTF-8-Datei senden)
curl -sS -X POST "$KOMPENDIUM/api/v2/entities" \
  -H "X-API-Key: $API_KEY" -H 'Content-Type: application/json' \
  -d '{"text": "Albert Einstein entwickelte in Bern die spezielle Relativitätstheorie."}' \
  | jq '.entities[] | {text, artikel: .article.title, wikidata: .article.ids.wikidata, gnd: .article.ids.gnd}'
```

## Fehler

Fehler kommen als HTTP-Status mit JSON in `detail`, dazu `trace_id`, dieselbe Kennung wie im Header `X-B3-TraceId`
und in den Logzeilen (D119; damit findet der Betrieb die Anfrage), etwa bei einem unbekannten Thema:
`{"detail": {"message": "Thema in den Archiven nicht gefunden", "resolution": {…, "alternatives": []}}, "trace_id": "…"}`.

| Status | wann |
|---|---|
| 401 | `API_KEYS` ist gesetzt und der Header `X-API-Key` fehlt oder passt nicht; über die b-api: ihr Schlüssel fehlt, ist ungültig oder steht nicht als `Bearer` da |
| 404 | Thema nicht in den Archiven (`resolution.alternatives` schlägt andere vor), oder nach dem LLM passt keiner der Artikel, die die Regeln fanden (dann ein Fach oder ein genaueres Thema angeben; D85), Sammlung, Knoten oder Template unbekannt |
| 413 | Körper größer als erlaubt (`REQUEST_BODY_MAX_BYTES`) |
| 422 | ein Feld oder eine Kombination ist nicht erlaubt, etwa `knowledge_collection_id` ohne Teil 1; Körper kein UTF-8-JSON; oder dieser Server kann es nicht, wie er eingerichtet ist: ein Profil oder Schalter braucht ein LLM und keins ist eingerichtet (ohne Angabe läuft `llm-free`), kein Repository, kein erzeugbarer Teil (D119, bis 2.26 ein 503) |
| 429 | mehr als `RATE_LIMIT` Anfragen je Minute |
| 502 | edu-sharing antwortet fehlerhaft |
| 503 | auf diesem Server gerade nicht möglich: Archive noch nicht geladen; ein späterer Versuch kann gelingen |

In Skripten Fehler abfangen: `set -o pipefail` und `jq -e`, das mit Status 1 endet, wenn `.markdown` fehlt:

```bash
set -o pipefail
curl -sS --fail-with-body --max-time 180 -X POST "$KOMPENDIUM/api/v2/compendium" \
  -H "X-API-Key: $API_KEY" -H 'Content-Type: application/json' \
  -d '{"topic": "Photosynthese"}' \
  | jq -er '.markdown' > photosynthese.md || echo "Kompendium fehlgeschlagen" >&2
```
