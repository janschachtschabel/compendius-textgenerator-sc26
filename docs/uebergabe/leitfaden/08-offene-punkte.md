# 8. Offene Punkte

[Leitfaden](../leitfaden-dienste.md) · zurück: [7. Anpassungen](07-anpassungen.md)

## Mit dem b-api-Team

Beantwortet (Stand 10.11.2026):

- Welche Kopfzeile kommt beim Dienst an? → Delegations-Token `bdt_…` in `Authorization` oder im `delegationHeader`,
  höchstens 6 h, nur solange der Aufruf läuft.
- Wie steht die vom Repository ausgewiesene Person in einer Anfrage? → eingefroren im Token, nachgewiesen über die
  User-Assertion des Repository-Proxys `/bapi/**`.
- Rechte im Flow: Person oder Dienstkonto? → immer die Person; kein Dienstkonto als Rückfall.
- Rückfall-Schlüssel: entfällt; der Dienst reicht bei allen Dienstaufrufen nur das empfangene Token durch.

Offen:

- **Job-Start durch Dienste:** Der Chatbot kann mit dem Delegations-Token keinen Flow starten. Empfohlen: Start durch die
  Person über `/bapi/**` aus Frontend oder Repository, der Chatbot liest höchstens Ergebnisse. Alternative: Der Flow
  ruft den Dienst per `proxy:<name>` auf. Entscheidung mit T6.
- **Gäste und Kosten:** Was dürfen Gast-Aufrufe ohne Person per Delegation? Landen die Kosten delegierter Aufrufe auf
  dem Schlüssel des Aufrufers?
- Lesen ohne Person für öffentliche Inhalte und die Kinderliste eines Knotens als nächster edu-sharing-Pfad.
- **Streams und lange Antworten:** Kommen `text/event-stream` und lange Antworten durch den Proxy für Dienste, und gilt
  dort der 30-s-Abbruch?
- **Schreiben über Kestra:** Funktioniert der freigegebene Flow `node-metadata-write` mit eingefrorener Person?
- **Lokale Entwicklung:** Gibt es auf Staging einen Weg, für einen Testnutzer ein Delegations-Token zu bekommen? Gilt
  ein eigener Dev-Schlüssel direkt an der b-api weiter für LLM-Pfade?
- **Start über den Repository-Proxy:** Wer trägt Kosten und Quota, an welchem Schlüssel wird ein Flow freigegeben, und
  teilen sich alle Benutzer die Grenze von 20 unfertigen Jobs?
- **Volltexte:** Welchen HTTP-Code und Body liefert `…/nodes/{id}/text` bei nicht unterstützten Formaten, Scans und
  Fehlern der Text-Extraktion? Gibt es eine Längengrenze, und bleibt der Pfad? Ist `url-fulltext` auf Staging und in
  Produktion aktiv?
- Ob die b-api Antworten eines Dienstes ohne Delegation zwischenspeichert.

## Mit T6 und in T4

- Namespaces von Ingress-Controller und Monitoring für die NetworkPolicy.
- Aufteilung beim Helm-Chart: T4 liefert, T6 prüft und testet auf Staging.
- Speicherort für strukturierte Volltexte (Markdown) entscheiden: wer entscheidet, wer setzt um (Kapitel 5).
- Ende-zu-Ende-Test PDF → Volltext → Metadaten → Schreiben mit Start über den Repository-Proxy bestätigen.
- Ob T6 neben `x-client-trace-id` die B3-Header auswertet (Kapitel 2.3).

## Änderungen dieser Fassung (17.–19.11.2026)

| Kapitel | Änderung |
|---|---|
| Kurzcheckliste | Token statt Schlüssel durchreichen; Readiness-Probe ohne Abhängigkeiten |
| 1 | Repository-Zugriff nur mit verifizierter Person; MCP-Dienste; Fehlerklassen; Pläne in Stücken; Nachlesen nach Schreiben |
| 2.1 | Token statt Schlüssel; Auswahl und Ausweichen im Router; unterstützte Endpunkte; Cache-Regeln; neue Fehlermeldungen; `…/limited`-Varianten |
| 2.2 | weitgehend neu: `forwardDelegation`, Delegations-Token, User-Assertion, Repository-Proxy, Fehlersuche, Testen in Stufen |
| 2.3 | Trace-Werte prüfen, Pseudonyme, Metrik-Labels |
| 2.4 | neu |
| 3 | Proben getrennt; Grenzen je Schlüssel; X-Forwarded-For; Ingress auf fremdem Host; RWO-Volumes; sauberes Beenden der API |
| 4 | Release-Lauf, Digest, lokale Prüfung, Windows |
| 5 | Start über den Repository-Proxy; Person im `bapi_token`; Dateikonvertierung und Volltexte |
| 6 | Delegation in Paket, Steckbrief und Matrix; „nur Betriebskosten“; Wartung bei Änderungen an der b-api |
| 7, 8 | Nachrüstpunkte; beantwortete und neue offene Punkte |

Entfallen: „Die b-api reicht den Schlüssel als `Authorization: Bearer <key>` an den Dienst weiter“; der
Rückfall-Schlüssel `B_API_KEY` für Aufrufe ohne Header; `forwardApiKey`; Start mit `X-API-KEY` plus `X-Edu-User-Id`
bei Repository-Zugriff; `/ready` als Kubernetes-Readiness-Probe; „Schreiben ins Repository ist noch nicht nutzbar“.

Quellen: Rückmeldung des b-api-Entwicklers zu Personen-Nachweis und Delegation (10. und 17.11.2026); Confluence-Seite
„(Update) B-API Personen Nachweis bei Delegation“; Messungen aus dem Betrieb von wlo-mcp (15./16.11.2026); OpenAPI der
Staging-b-api; Doku-Seiten der b-api-Oberfläche (18.11.2026); Kestra-Seite und Anlage zu Volltexten (10.11.2026).
