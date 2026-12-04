# 2.1 LLM und Routing

[Leitfaden](../leitfaden-dienste.md) · zurück: [1. API und Eingaben](01-api.md) · weiter: [2.2 Dienst hinter der b-api](02-2-dienst-hinter-b-api.md)

![LLM über die b-api: Name, Route, Stufen](../bilder/leitfaden_routing.png)

Dienste rufen LLMs nur über die b-api auf und schicken einen Routennamen statt eines Modellnamens. Welches Modell
antwortet, legt die Route fest, nicht der Dienst; ein Modellwechsel braucht so kein neues Image.

## So funktioniert es

- Der Dienst ruft `POST {B_API_BASE_URL}/api/v1/llm/router/chat/completions` (OpenAI-kompatibel) und schickt den
  Routennamen im Feld `model`, mit dem Delegations-Token aus Kapitel 2.2.
- Die b-api löst den Namen in dieser Reihenfolge auf: eigene Route des Kontos → globale Route → Muster
  `provider/modell` (etwa `openai/gpt-6-luna`, ohne Reserve, mit dem Cache des Anbieters) → sonst 400 „No route
  configured“. Ein bloßer Modellname ohne gleichnamige Route endet mit 400.
- Eine Route wählt nach Priorität (0 zuerst; in der Oberfläche „Stufe“): Eine höhere Stufe kommt nur zum Zug, wenn
  alle Deployments der niedrigeren ausgefallen, pausiert oder deaktiviert sind. Innerhalb einer Stufe wählt sie je
  Anfrage zufällig nach Gewicht (ganze Zahl ab 1; 3 und 1 heißt im Schnitt 75 und 25 Prozent), ohne feste Reihenfolge
  und ohne Blick auf Auslastung oder Kosten.
- Globale Routen pflegen Administratoren der b-api (Seite „LLM-Routing“); sie gelten für alle Konten. Eigene Routen
  gelten nur für die Schlüssel eines Kontos und gehen dort vor. Ist die eigene Route deaktiviert, gilt wieder die
  globale.
- Ausgewichen wird nur, solange die Antwort noch nicht begonnen hat (5xx, Timeout, 429), und höchstens so oft wie „Max.
  Versuche“. Ein Deployment mit wiederholten Fehlern oder Rate-Limit wird eine Zeit lang übersprungen; ein
  abgebrochener Stream wird nicht wiederholt. Fehler der Anfrage (etwa 400) und überschrittene Kontingente kommen
  direkt zurück. Sind alle Deployments erschöpft: 503 mit `Retry-After`.
- Der Router bedient nur zustandslose Aufrufe: `chat/completions`, `completions`, `embeddings`, `responses`,
  `images/*`, `audio/*` und `moderations`. Assistants, Threads oder Dateien lehnt er mit 404 ab; dafür den Anbieter
  direkt unter `/api/v1/llm/<provider>/` aufrufen.
- Welches Modell geantwortet hat, steht nur im Feld `model` der Antwort, ohne Anbieter und Kennung.

## Muss

- [ ] **LLM nur über die b-api.** Keine Anbieter-Schlüssel im Dienst.
- [ ] **Alles per Env, mit Vorgaben:** `B_API_BASE_URL`, `B_API_PROVIDER` (`router`), `B_API_ROUTE`, Timeout,
      Parallelität. Kein Modellname im Code.
- [ ] **Eine Parameterfamilie je Route** – oder ein geprobter gemeinsamer Anfrage-Körper (unten). Die b-api reicht den
      Körper unverändert weiter; passt er nicht, antwortet das Modell mit 400.
- [ ] **Erst die Route, dann die Anwendung.** Wer nur die Adresse auf `/router/` umstellt und weiter einen Modellnamen
      schickt, bekommt sofort 400.
- [ ] **`LLM_ROUTE_MANAGE`** nie im Schlüssel einer Anwendung, nur in Verwaltungsschlüsseln.

## Soll

- **Rückfall statt Abbruch:** Lehnt die b-api ab (401, 402, 403, 429), ohne LLM weiterarbeiten und den Grund nennen.
- **Modelle nur innerhalb ihrer Familie tauschen** und beim Speichern „Cache leeren“ setzen (`clearCache: true`).
- **`maxAttempts` nicht auf 1**, wenn die Route ausweichen soll; die Standardrouten nutzen 3.
- **Sprechende Kennungen je Deployment** (etwa `ac-qwen36-35b`, `oa-gpt6-luna`); sie stehen in Logs und
  Fehlermeldungen.
- Für Text, den Personen eintippen, die `…/limited`-Varianten der edu-sharing-KI-Funktionen nutzen: Sie nehmen nur
  Werte aus einem Wertebereich an, freier Text erreicht den Prompt dort nicht.

## Parameterfamilien

| Familie | Längengrenze | `temperature` | Beispiele |
|---|---|---|---|
| GPT-5 und GPT-6 (OpenAI) | `max_completion_tokens` | laut Routing-Test bei GPT-5 nur der Standardwert 1 | gpt-6-luna, gpt-5.6-luna, gpt-5.4-nano |
| ältere OpenAI-Modelle, AcademicCloud | `max_tokens` | frei wählbar | gpt-4o, Qwen, Gemma 4, DeepSeek V4 |

- **Ein Körper für beide Familien:** `max_completion_tokens` plus `reasoning_effort: "none"` verstehen gpt-6-luna und
  die Qwen-, Gemma- und DeepSeek-Modelle der GWDG; die GWDG-Modelle halten `max_completion_tokens` genau ein, und Qwen
  denkt dann nicht. Eine gemischte Route ist damit möglich, wenn jede Anwendung genau diesen Körper schickt – vorher
  proben.
- `reasoning_effort: "low"` wirkt gegensätzlich: Qwen denkt trotzdem (langsam), Gemma und DeepSeek beginnen erst damit
  zu denken. `chat_template_kwargs` schaltet das Denken bei Qwen ab, wird von OpenAI aber abgelehnt. GLM 5.3 Flash
  verträgt keinen der Schalter; sein Denktext landet in der Antwort.
- Tool-Calling klappt bei allen erreichbaren Modellen; gpt-6-luna verlangt dafür über `chat/completions`
  `reasoning_effort: "none"`.
- Denkende Modelle brauchen Budget: Qwen 3.5 397B verbrauchte für eine Ein-Satz-Antwort 800 Tokens Denken und lieferte
  nichts.

## Standardrouten

Nach der Auswertung vom 09.10.2026. Regeln: Modelle einer Stufe ähnlich in Qualität und Tempo, AcademicCloud und
OpenAI nur mit gemeinsamem Körper gemischt, Spezialmodelle (Coder) außen vor, GWDG nur dort, wo wenige Aufrufe
anfallen.

| Route | Stufe 0 (Gewicht) | Reserve | Anfrage-Körper | Gemessen | Wofür |
|---|---|---|---|---|---|
| `schnell-guenstig` | qwen3.6-35b-a3b (2), qwen3-30b-a3b-instruct-2507 (1) | qwen3.8-27b | `max_completion_tokens: 600`, `temperature: 0.2`, `reasoning_effort: "none"` | 100 % richtig; P50/P90 0,4/0,7 s; 0,014 € je 1.000 Anfragen | viele einfache Fragen, Daten bleiben in Göttingen; produktiv nur mit höherer GWDG-Quote |
| `schnell-guenstig-openai` | gpt-6-luna (1) | gpt-5.6-luna, gpt-5.4-nano | wie `schnell-guenstig` | 100 % richtig; P50/P90 1,4/2,0 s; 0,016 € je 1.000 Anfragen | dasselbe auf OpenAI, ohne Drosselung |
| `agentisch` | qwen3.5-397b-a17b (2), qwen3.6-35b-a3b (1) | qwen3.8-27b | `max_tokens: 16000`, `temperature: 0.6`, `stream: false`, `tools` | 100 % bestanden; P50/P90 12/54 s je Aufgabe; 0,0088 € je Aufgabe | Tool-Calling, mehrstufige Abläufe; ohne Streaming |
| `kompendium` | gpt-6-luna | gpt-5.6-luna | GPT-Parameter (`reasoning_effort` meist low, `verbosity`) | rund 20 LLM-Aufrufe je Kompendium | kompendiale Texte; Vorschlag in `deploy/b-api/route-kompendium.json` |

Bei kurzen Testaufgaben kosten beide günstigen Routen fast gleich viel. Bei 1.500 Eingabe-Tokens je Anfrage kostet
gpt-6-luna 0,25 € statt 0,17 € je 1.000 Anfragen (46 % mehr); über Azure in der EU-Datenzone weitere 20 %. Vor dem
Anlegen einer Route den aktuellen Stand der Modelle und Limits bei der GWDG prüfen.

## GWDG-Kontingent

- Alle Anwendungen hinter der b-api teilen sich bei der GWDG einen Schlüssel mit rund 10 Anfragen je Minute und 200 je
  Stunde. Ist er aufgebraucht, steht jede AcademicCloud-Route still; am Messtag erst 29 Minuten, dann über eine
  Stunde.
- Ausweichen innerhalb der GWDG hilft nicht; die Grenze setzt der Schlüssel, nicht das Modell. Ein Kompendium mit rund
  20 Aufrufen passt nicht einmal einmal je Minute hinein.
- `status` und `demand` der GWDG-Modellliste taugen nicht als Gesundheitsprüfung: Ein Modell stand auf `ready` und
  `demand` 0, beantwortete aber über eine Stunde jede Anfrage mit 500.
- Die Generierung selbst ist schnell (Qwen 3.6 rund 300 Tokens je Sekunde); lange Antwortzeiten kommen aus der
  Warteschlange vor dem ersten Token. Die GWDG rechnet Leerlauf in die Preise ein; selten genutzte, auch kleine Modelle
  können teurer sein als große.

## Cache

- Wortgleiche Anfragen kommen aus dem Cache der b-api: gleiche `id`, gleiche Tokens, ohne Kennzeichen.
  `cache-control: no-cache` steht auch auf Treffern und bedeutet nichts. Anfragen mit `tools`, `temperature` oder
  `top_p` werden nicht gecacht.
- Jede Route hat einen eigenen Cache; das Muster `provider/modell` teilt den des Anbieters. Nach dem Umstieg auf eine
  Route beginnt der Cache leer.
- Änderungen an einer Route leeren den Cache nicht. Beim Speichern `clearCache: true` setzen, sonst kommen weiter
  Antworten des alten Modells.
- Wer bewusst neu fragt (Varianten, Messungen), hängt `?ignore-caching=true` an oder macht den Körper je Aufruf
  eindeutig. `?clear-cache=true` löscht den gespeicherten Eintrag. Gespeicherte Antworten verfallen nicht von selbst;
  beim Löschen einer Route wird ihr Cache immer geleert.
- Prompt-Caching des Anbieters: Gleichbleibende Teile (Kataloge, Anweisungen) vorn in die System-Nachricht. OpenAI
  rechnet gecachte Eingabe günstiger ab; bei Anbietern mit Aufschlag für das Schreiben in den Cache (Anthropic +25 %)
  neu rechnen.

## Streaming

Die b-api bricht jeden Stream rund 30 s nach dem ersten Token ab, ohne `finish_reason`, ohne `[DONE]` und ohne
Fehlermeldung. Lange Antworten ohne Streaming abrufen.

## Fehlermeldungen

| Status | Meldung | Tun |
|---|---|---|
| 400 | `No route configured for model 'x'` | Namen prüfen (`GET …/router/models`) oder `provider/modell` schicken |
| 400 | `Unsupported parameter: 'max_tokens' …` | Parameter zur Modellfamilie passend schicken |
| 400 | `EDU_USER_REQUIRED` | edu-sharing-LLM-Endpunkt ohne verifizierte Person; der Ursprungsaufruf lief nicht über `/bapi/**` (Kapitel 2.2) |
| 401 | leer | Token fehlt, ist ungültig oder abgelaufen, Aufruf beendet, Pfad außerhalb der Scopes (Ursache im Log der b-api) oder `bearer` klein geschrieben |
| 403 | `LEGACY_HEADERS` | `X-Edu-User-Id` oder `X-Edu-App-*` bei einem Aufruf mit API-Schlüssel mitgeschickt; entfernen (ein Delegations-Token ignoriert sie) |
| 404 | Endpunkt über den Router (Assistants, Threads, Dateien) | Anbieter direkt unter `/api/v1/llm/<provider>/` aufrufen |
| 502 | mit `X-Upstream-Status` 429 oder 500 | Fehler beim Anbieter; Route mit Reserve nutzen |
| 503 | `Model pricing unavailable …` | Modellnamen prüfen, oft ein Tippfehler hinter `openai/…`; nicht wiederholen |
| 503 | `No deployment could serve model 'x'` | alle Deployments der Route erschöpft; Deployments prüfen, erst nach `Retry-After` wiederholen |
| 503 | `… NOT_ELIGIBLE (HTTP 403)` | Modell kann diesen Endpunkt nicht (etwa Chat-Modell an `embeddings`); nicht wiederholen |
| 503 | GWDG-Kontingent erschöpft | warten; Ausweichen auf andere GWDG-Modelle hilft nicht |

Regelverstöße kommen als `{"error": …}`, Feldprüfungen als `{"<feld>": …}`. Wer Antworten maschinell liest, erwartet
beide Formen.

## Praxis aus „Kompendiale Texte“

- **Route oder Modell (D118, 2.27.0):** Steht `B_API_ROUTE` drin, geht jeder LLM-Aufruf an
  `/api/v1/llm/router/…` mit der Route im Feld `model`, gleich welcher `B_API_PROVIDER`; `B_API_MODEL` nennt dann die
  Parameterfamilie. Ohne Route geht `B_API_MODEL` wie bisher an `/api/v1/llm/<B_API_PROVIDER>/…`. Parallelität, Frist
  und Modellprüfung richten sich nach dem gerufenen Endpunkt. So läuft der Dienst heute mit dem Modell und wechselt
  ohne neues Image auf die Route, sobald sie angelegt ist.
- **Route vor dem Anlegen (D123, 2.28.0):** Kennt die b-api die Route nicht (400 „No route configured“ oder
  kein Routing), schickt der Dienst denselben Aufruf an `B_API_MODEL` beim Anbieter und bleibt zehn Minuten
  dabei, dann versucht er die Route wieder; das Log sagt es einmal, `/health` zeigt `route_missing`. So steht
  `B_API_ROUTE=kompendium` schon in `.env.example`, bevor ein Administrator die Route anlegt. Trifft die
  Antwort den Schlüssel einer Anfrage (Delegations-Token), spricht sie nur von dessen Konto: Nur der Rest dieser
  Anfrage geht ans Modell, alle anderen Anfragen und der eigene Schlüssel behalten die Route (Audit 04.12.2026).
- Die vorgeschlagene Route `kompendium` (`deploy/b-api/route-kompendium.json`) enthält nur noch gpt-6-luna und
  gpt-5.6-luna; die Qwen-Stufen sind gestrichen, weil der Dienst GPT-Parameter schickt (`reasoning_effort` low,
  `verbosity`). Ein Test hält die Datei bei einer Familie.
- Jeder Aufruf trägt eine eigene Kennung (`safety_identifier`), der Cache der b-api greift deshalb nicht
  (`B_API_RESPONSE_CACHE=false`).

Muster: `app/llm/client.py` (Parameterfamilie, Kennung je Aufruf, Rückfall), `app/llm/routing.py`, `B_API_*` in
[konfiguration.md](../konfiguration.md).
