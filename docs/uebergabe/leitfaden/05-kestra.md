# 5. Dienste kombinieren: Kestra-Flows über die b-api

[Leitfaden](../leitfaden-dienste.md) · zurück: [4. Build und Helm](04-build-helm.md) · weiter: [6. Übergabe](06-uebergabe.md)

![Kestra-Flows über die b-api](../bilder/leitfaden_kestra.png)

Mehrere Dienste nacheinander, mit Bedingungen, Schleifen oder langer Laufzeit, verbindet ein Kestra-Flow. Er wird
automatisch zum Endpunkt der b-api, die Authentifizierung, Rechte, Kosten und API-Doku übernimmt. Stand November 2026:
Lesen im Repository und Proxy-Dienste funktionieren auf Staging. Metadaten schreiben läuft ebenfalls (Flow
`edusharing.chatbot/node-metadata-write`); Inhalt ersetzen und Material anlegen sind ungeprüft, Multipart über den
Repository-Proxy liefert 415. Ob der Flow beim Schreiben mit der eingefrorenen Person schrieb, ist noch zu bestätigen
(Kapitel 8).

## Wann ein Flow, wann ein Dienst

| Situation | Weg |
|---|---|
| ein einzelner Dienstaufruf | Dienst direkt über die b-api (`/api/v1/proxy/<dienst>/…`) |
| mehrere Dienste, Bedingungen, Schleifen, lange Laufzeit, Ergebnisdateien | Kestra-Flow |
| eine Funktion mit Repository-Bezug, der Dienst bleibt repository-neutral | Flow liest den Knoten, Dienst bekommt Text (Kapitel 1) |
| Arbeit, die nach der Antwort eines Dienstes im Namen der Person weiterlaufen muss | Kestra-Flow; ein Dienst kann das mit seinem Delegations-Token nicht (Kapitel 2.2) |

## Was ein Dienst dafür mitbringt

- [ ] Proxy-Eintrag der b-api mit Dienst-ID (Kapitel 2.2); der Flow ruft ihn nur über die b-api auf.
- [ ] Texteingaben und neutrales JSON (Kapitel 1), damit Flows Ergebnisse weiterreichen können.
- [ ] Dokumentierte Antwortzeiten; der Flow setzt danach sein `readIdleTimeout`.
- Ruft ein Flow einen Dienst per `proxy:<dienst>` auf, bekommt der Dienst, sofern er `forwardDelegation` eingeschaltet
  hat, ein abgeleitetes Service-Token des Jobs: nur mit Scopes, die der Dienst listet und der Job hat, nie
  Schreib-Scopes. Es lebt und endet mit dem Job. Der Dienst reicht es wie das Delegations-Token unverändert zurück.
- Ein Dienst kann mit seinem Delegations-Token keinen Flow starten.

## In sechs Schritten zum Endpunkt

1. **Kestra:** Flow anlegen; `namespace` + `id` ergeben den Endpunkt und bleiben danach unverändert.
2. **Kestra:** Label `bapi.expose: "true"`. Ruft der Flow Dienste auf, zusätzlich Label `bapi.scopes` und Input
   `bapi_token` (Typ `SECRET`) – nur beide zusammen. Das gilt auch für Repository-Zugriff, etwa `bapi.scopes:
   edu-sharing-repo`.
3. **Kestra:** Tasks rufen die Dienste über die b-api mit `Authorization: Bearer {{ inputs.bapi_token }}`; Ergebnisse
   als `outputs` deklarieren. Keine Personen-Header setzen; die Person steckt im Token.
4. **b-api:** Der Sync (spätestens nach 2 Minuten) erzeugt `POST /api/v1/jobs/flows/<namespace>/<id>`, das Privileg
   `JOB_RUN_<NAMESPACE>_<ID>` und die Swagger-Doku.
5. **b-api-Admin:** am API-Schlüssel unter Berechtigungen → JOBS den Flow freigeben, dazu die Rechte aller aufgerufenen
   Dienste – sonst 403. Ein Schlüssel mit der ganzen Rolle JOBS bekommt neue Flows automatisch. Die Scopes aus
   `bapi.scopes` gelten sofort; eine Freigabe durch einen Admin gibt es dafür nicht. Admins selbst starten vorerst keine
   Flows (403).
6. **Aufrufer:** Braucht der Flow Repository-Scopes oder `edu-sharing-llm`, wird er über den Repository-Proxy `/bapi/**`
   im Kontext der angemeldeten Person gestartet; die b-api friert die Person im `bapi_token` ein. Ohne diese Scopes
   reicht ein Start direkt an der b-api mit `X-API-KEY`; mit ihnen ergibt ein solcher Start 400. → 202 mit `jobId` →
   `GET /api/v1/jobs/{jobId}` abfragen, bis `SUCCEEDED`.

```yaml
id: beispiel-flow
namespace: meine.firma
labels:
  bapi.expose: "true"
  bapi.scopes: "llm"
  bapi.maxRuntime: "PT2H"
inputs:
  - id: bapi_token
    type: SECRET
  - id: thema
    type: STRING
    description: Thema des Textes
    required: true
tasks:
  - id: text
    type: io.kestra.plugin.core.http.Request
    uri: "https://<b-api-host>/api/v1/llm/router/chat/completions"
    method: POST
    headers:
      Authorization: "Bearer {{ inputs.bapi_token }}"
    body: '{"model": "<route>", "messages": [{"role": "user", "content": "{{ inputs.thema }}"}]}'
outputs:
  - id: antwort
    type: STRING
    value: "{{ outputs.text.body }}"
```

## Regeln

- **Token statt Schlüssel:** Die b-api füllt `bapi_token` je Job; der echte Schlüssel erreicht Kestra nie. Das Token
  trägt die beim Start verifizierte Person. Kosten und Kontingent laufen auf den Schlüssel des Aufrufers.
- Im Flow gelten die Rechte der Person; ein Dienstkonto als Rückfall gibt es nicht.
- Scopes begrenzen das Token, sie erweitern nie die Rechte des Schlüssels: `llm`, `edu-sharing-llm`,
  `edu-sharing-repo` (lesen), `edu-sharing-repo-write`, `edu-sharing-repo-content`, `proxy:<dienst>` (je Dienst ein
  Eintrag, kein `proxy:*`).
- Nur Outputs sind sichtbar, keine Logs und keine Task-Ergebnisse. Keine Secrets in Outputs.
- Repository-Properties sind Listen: Zugriff mit `[0]`.
- Laufzeit: `bapi.maxRuntime` ist im Standard 24 h, das Token gilt höchstens 12 h. Flows, die Dienste aufrufen, setzen
  `bapi.maxRuntime` daher auf höchstens `PT12H`.
- Inputs immer mit `type` und `description`; daraus entsteht die Swagger-Doku.

## Grenzen

| Limit | Wert |
|---|---|
| Sync-Intervall | 2 Minuten |
| unfertige Jobs je Schlüssel | 20 (danach 429) |
| Laufzeit je Job | Standard 24 h, per `bapi.maxRuntime` änderbar |
| Lebensdauer `bapi_token` | bis Jobende, höchstens 12 h |
| Lebensdauer Delegations-Token eines Dienstaufrufs | bis Aufrufende, höchstens 6 h; per `delegationLifetimeSeconds` einstellbar (mindestens 60 s) |
| Datei-Inputs | 50 MB je Datei, 100 MB je Start, 10 Dateien |
| Aufbewahrung | Jobs 30 Tage, Dateien 7 Tage |
| Service-Token für einen per `proxy:<dienst>` gerufenen Dienst | lebt und endet mit dem Job; nur gemeinsame Scopes, nie Schreib-Scopes |

## Dateikonvertierung und Volltexte im Flow

Braucht ein Dienst den Text eines Materials, liest er ihn über `GET /api/v1/edu-sharing/repo/nodes/{id}/text`.
edu-sharing erzeugt den Volltext beim ersten Abruf, speichert ihn in `ccm:fulltextcontent` und liefert `{"text":
"…"}`; eine neue Datei oder URL verwirft ihn. Hat der Knoten eine URL, kommt der Text der Webseite, sonst der Text der
Datei. Der Aufrufer braucht dabei eine verifizierte Person, also das Delegations-Token oder den Weg über den
Repository-Proxy.

**Muss:** Lesen nur über `…/nodes/{id}/text` mit Scope `edu-sharing-repo` (ohne verifizierte Person 400
`EDU_USER_REQUIRED`). `POST …/textContent` nie nutzen: Es schreibt die Binärdatei, nicht den Volltext, und löscht
danach den Volltext-Cache. Leeren Text als normalen Fall behandeln und melden, statt abzubrechen.

**Soll:** Timeout großzügig (erster Abruf extrahiert; im Flow etwa `readIdleTimeout: PT2M`); lange Texte vor
LLM-Aufrufen kürzen oder teilen; je Material unterscheiden: Text, kein Text, Fehler.

| Der Knoten hat | Volltext |
|---|---|
| eine URL, auch zusätzlich eine Datei | Text der Webseite über die Text-Extraktion; die Datei wird ignoriert. Nur mit aktivem Feature `url-fulltext` |
| PDF mit Textebene, DOCX, PPTX, XLSX, ODT, HTML, RTF | flacher Text ohne Überschriften, Listen, Tabellen; bei Excel mit Blattnamen |
| `.txt`, `.csv`, Text als `application/octet-stream` | unverändert |
| Markdown, JSON, XML, SVG, EPUB, Bilder | kein Text (`TRANSFORM_ERROR_UNSUPPORTED`) |
| gescannte PDF | kein Text (`NO_CONTENT`), keine Texterkennung |
| ZIP | nur die Dateinamen im Archiv |

`?forceUpdate=true` (neu extrahieren) ist Admins vorbehalten. Einen selbst erzeugten Volltext, etwa Markdown aus
docling, kann ein Dienst nicht am Knoten ablegen: `ccm:fulltextcontent` schreiben nur Repository und b-api. Ein
besserer Konverter liefert sein Ergebnis deshalb an den Aufrufer zurück. Offen: der Speicherort für strukturierten Text
(Kapitel 8).

Warum ein Flow nicht angeboten wird, steht in der b-api auf der Seite „Flows“ unter „Letzter Sync“.
