# 1. API und Eingaben

[Leitfaden](../leitfaden-dienste.md) · weiter: [2.1 LLM und Routing](02-1-llm-routing.md)

![Eingaben ohne Repository: Thema, Text oder Knoten-ID, Ergebnis als neutrales JSON](../bilder/leitfaden_eingaben.png)

Ein Dienst beschreibt seine öffentliche API vollständig in OpenAPI, bietet jede Funktion auch ohne Repository an und
antwortet entweder schnell oder asynchron.

## Muss

- [ ] **OpenAPI liefern**, Pfad dokumentiert (etwa `/openapi.json`, lesbar unter `/docs`). Ohne Spec keine
      Einbindung in die b-api. **MCP-Dienste:** Die Schnittstelle ist `POST /mcp`, beschrieben durch `tools/list` mit
      Ein- und Ausgabeschemata; dort gilt `tools/list` als Spezifikation, die OpenAPI-Pflicht nur für die übrigen
      REST-Pfade.
- [ ] **Anzeigename und Beschreibung** für Endnutzende in `info.title` und `info.description`: was der Dienst kann.
      Grundlage für den künftigen Produktkatalog.
- [ ] **Nur öffentliche Endpunkte in der Spec.** `/health`, `/ready` und `/metrics` stehen nicht darin und sind von
      außen nicht erreichbar (Kapitel 3). Was in der Spec steht, erscheint in der öffentlichen Doku der b-api; interne
      Pfade (Konfiguration, Debug, Backup) gehören nicht hinein. Die b-api kann Pfade zusätzlich per `pathToIgnore`
      ausblenden.
- [ ] **Header:** Standard ist keiner vom Client und keiner zurück. Benötigte Header benennen und begründen. Hinter
      der b-api kommen sie nur durch, wenn der Proxy-Eintrag sie freigibt (`allowedRequestHeaders`,
      `allowedResponseHeaders`, Kapitel 2.2).
- [ ] **Content-Types:** Standard `application/json`. Streaming (SSE), Dateien und Bilder vorab mit T6 abstimmen;
      Freigabe im Proxy-Eintrag über `allowedResponseContentTypes`. MCP hinter einem Proxy: `Accept:
      application/json, text/event-stream` muss durchkommen, Pufferung am Proxy abschalten. Offen: Ob der Proxy für
      Dienste Streams nach rund 30 s abbricht wie bei LLM-Aufrufen, ist ungeprüft; bis dahin JSON statt SSE.
- [ ] **Antwortzeiten** je Endpunkt angeben, damit Proxy und Ingress passende Timeouts bekommen.

## Soll

- **Spec aus dem Code erzeugen** (FastAPI, Springdoc …). Eine veraltete Spec ist schlimmer als eine fehlende. Je
  Endpunkt ein kurzes und ein vollständiges Beispiel, jeder Parameter erklärt.
- **Lang laufende Verarbeitung asynchron** (ab etwa 30 s): Job anlegen, ID zurückgeben, Status abfragen. Oder als
  Kestra-Flow anbieten (Kapitel 5). Wer länger synchron antwortet, begründet das im Steckbrief und nennt das nötige
  Proxy-Timeout.
  - Ruft der Dienst dabei im Namen der Person die b-api zurück, muss er im Aufruf fertig werden: Das
    Delegations-Token endet mit dem Aufruf (Kapitel 2.2). Ein eigener Job im Dienst kann nach der Antwort nicht mehr
    zurückrufen; dafür ist ein Kestra-Flow nötig.
  - Dritte Form ohne Job-Endpunkt: Pläne in Stücken. Jeder Aufruf erledigt einen begrenzten Teil und gibt ein
    Fortsetzungs-Token zurück; im Hintergrund läuft nichts.
- **Fehler als JSON** mit verständlicher Meldung und der `trace_id` (Kapitel 2.3). 4xx für Fehler des Aufrufers, 5xx
  nur für eigene. Dauerhafte Fehler nie als 503 melden, sonst wiederholen Clients umsonst.
- „Nicht erreichbar“, „nichts vorhanden“ und „für diese Anmeldung abgelehnt“ sind drei verschiedene Antworten. Nur 429
  und 5xx einer Abhängigkeit werden als vorübergehend gemeldet, mit `retryAfter`. Fehlt eine Anmeldung ganz, antwortet
  der Dienst anonym; 401 nur für eine vorgelegte, aber unbrauchbare Anmeldung.

## Unabhängig vom Repository

Jede Funktion nimmt auch Text als Eingabe, nicht nur eine Knoten-ID, und liefert neutrales JSON (oder Markdown im
JSON) ohne Annahmen über den Metadatensatz eines Kunden. WLO ist nicht jedes edu-sharing: WLO-eigene Felder (etwa
`ccm:oeh_*`, Fachportale) nur optional nutzen. Feste Adressen einer edu-sharing-Instanz im Code oder in der Env
entfallen.

Braucht eine Funktion trotzdem Inhalte aus dem Repository, gibt es drei Wege:

| Weg | Wann | Zu beachten |
|---|---|---|
| Text als Eingabe, der Aufrufer liest den Knoten selbst | Standard | Ein Hilfsendpunkt „Knoten als Text“ im Dienst ist erlaubt, wenn er dieselben Felder liefert wie die Texteingabe |
| Ein Kestra-Flow liest den Knoten und übergibt Text an den Dienst | Repository-Bezug ohne Repository-Code im Dienst | Der Flow wird über den Repository-Proxy `/bapi/**` im Kontext der angemeldeten Person gestartet; die b-api hält die Person im `bapi_token` fest (Kapitel 5) |
| Der Dienst liest über die edu-sharing-Endpunkte der b-api | wenn der Dienst selbst lesen muss | Nur mit dem Delegations-Token eines Aufrufs, der über `/bapi/**` begann (Kapitel 2.2), und nur lesend. Ohne verifizierte Person 400 `EDU_USER_REQUIRED`, auch für öffentliche Inhalte. Metadatensätze unterscheiden sich je Instanz; fehlende Endpunkte an T6 melden |

Die b-api bietet zehn Repository-Pfade unter `/api/v1/edu-sharing/repo/…` (Kapitel 2.4). Es fehlen unter anderem die
Kinderliste eines Knotens, Eltern, Verwendungen, Workflow, Rechte, Löschen und Verschieben; Pfade außerhalb der zehn
antworten 404. Ein Dienst, der mehr braucht, liest heute direkt aus dem Repository.

- **Wer direkt mit Personenkontext liest:** Ein unbekanntes oder beendetes Ticket bzw. eine beendete Sitzung antwortet
  200 als Gast `esguest`. Entscheidend ist der ausgewiesene Name, nicht der Status. Mit `DisableGuest: true` antwortet
  edu-sharing dann 401; ein abgelaufenes Ticket antwortet an der Identitätsabfrage 404.
- **Wer ins Repository schreibt:** Das Repository antwortet in mehreren Fällen 200 und verwirft trotzdem. Nach jedem
  Schreiben nachlesen und mit dem Gesendeten vergleichen. Ein 5xx beim Schreiben bleibt „offen“ und wird vor einem
  erneuten Senden nachgelesen.

## Praxis aus „Kompendiale Texte“

- Die Spec entsteht aus FastAPI, je Endpunkt mit Beispielen vom kürzesten bis zum vollständigen Aufruf; ein Test
  prüft, dass jedes Feld in einem Beispiel vorkommt und jeder Wert erklärt ist.
- Eingaben ohne Repository: `topic`, `material` (Titel, Beschreibung, Schlagwörter), `collection_context` und
  `sources`. `GET /api/v2/nodes/{id}` gibt einen Knoten als genau diese Felder aus (`text_input`); Tests zeigen, dass
  Text und Knoten-ID dasselbe Ergebnis liefern.
- Seit 2.27.0 (D119): Lücken der Konfiguration (kein LLM, kein Repository, kein erzeugbarer Teil) antworten 422 statt
  503; 503 bleibt nur für Archive, die noch laden. Jede Fehlerantwort trägt `trace_id` im JSON.
- Synchron mit Frist 300 s: im Standard 28 s, bei fünf Anfragen zugleich bis 86 s. Proxy-Timeout mindestens 330 s;
  das weicht von der 30-s-Empfehlung ab und ist im Steckbrief begründet.
- `node_id`, `collection_id` und Teil 3 lesen heute direkt aus dem Repository, mit dem Gastkonto der WLO; die b-api hat
  keine Kinderliste. Künftig liest `GET /api/v2/nodes/{id}` mit Delegations-Token und verifizierter Person (Kapitel 7).

Muster: [aufrufe.md](../aufrufe.md), `app/api/v2/`.
