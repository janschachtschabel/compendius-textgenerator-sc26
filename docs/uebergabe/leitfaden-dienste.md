# Leitfaden: Dienste für die Plattform bauen

[Übergabe](README.md) · Stand 27.11.2026, nach der Confluence-Fassung vom 17.–19.11.2026 · für Entwicklerinnen und
Entwickler von Diensten, auch für Dritte. **Ungeprüft und in Arbeit.**
Helle HTML-Fassung zum Lesen außerhalb von GitHub: [leitfaden-html/](leitfaden-html/leitfaden-dienste.html), erzeugt mit
`docs/uebergabe/leitfaden_html.py`.

![Die b-api: Proxy für Dienste und für LLM](bilder/leitfaden_bapi.png)

## Überblick

Ein Dienst ist übergabereif, wenn Team 6 ihn ohne Rückfragen betreiben kann: hinter der b-api, mit Helm-Chart je
Version, gemessenen Ressourcen und einem Steckbrief. Der Leitfaden dient während der Entwicklung als Gestaltungshilfe
und bei der Übergabe als Checkliste.

Grundlage: Vorgaben von Team 6 (Seite „Dienste an den Maschinenraum übergeben“), die b-api-Dokumente zu Routing,
Delegation und Flows, die GWDG-Auswertung vom 09.10.2026, die Liste der Nacharbeiten von T4 und die Erfahrungen aus
dem Dienst „Kompendiale Texte“ (dieses Repository). Noch nicht abgestimmte Punkte stehen in Kapitel 8.

## Muss und Soll

- **Muss:** Vorgabe von Team 6 oder technisch zwingend. Ohne sie übernimmt T6 den Dienst nicht.
- **Soll:** bewährte Empfehlung. Wer abweicht, begründet es im Steckbrief.

## Kapitel

| Kapitel | Worum es geht |
|---|---|
| [1. API und Eingaben](leitfaden/01-api.md) | OpenAPI, öffentliche und interne Endpunkte, Header, Antwortzeiten, Jobs, Unabhängigkeit vom Repository |
| **2. Die b-api** | |
| [2.1 LLM und Routing](leitfaden/02-1-llm-routing.md) | LLM nur über die b-api, Routen, Parameterfamilien, Cache, Standardrouten, GWDG-Kontingent |
| [2.2 Dienst hinter der b-api](leitfaden/02-2-dienst-hinter-b-api.md) | Delegations-Token, Personen-Nachweis, Proxy-Eintrag, Betrieb ohne b-api |
| [2.3 Logging und Tracing](leitfaden/02-3-logging-tracing.md) | JSON-Logs, Dienst-ID, Trace-Header |
| [2.4 Was die b-api heute bereitstellt](leitfaden/02-4-b-api-heute.md) | vorhandene Funktionen und Dienste, Quelle der aktuellen Liste |
| [3. Betrieb](leitfaden/03-betrieb.md) | Ports, Metriken, Alarme, Zustand, Datenbanken, Ressourcen, große Daten, Daten-Updates |
| [4. Build und Helm](leitfaden/04-build-helm.md) | Repository, CI, kleine Images, Helm-Chart je Version, Registry |
| [5. Dienste kombinieren](leitfaden/05-kestra.md) | Kestra-Flows über die b-api; Dateikonvertierung und Volltexte im Flow |
| [6. Übergabe und Wartung](leitfaden/06-uebergabe.md) | Übergabepaket, Steckbrief, Kompatibilitätsmatrix, Lebenszyklus |
| [7. Anpassungen an bestehenden Diensten](leitfaden/07-anpassungen.md) | was bestehende Dienste nachrüsten müssen |
| [8. Offene Punkte](leitfaden/08-offene-punkte.md) | was noch mit T6 oder dem b-api-Team zu klären ist; Änderungen dieser Fassung |

## Kurzcheckliste

- [ ] OpenAPI aus dem Code, mit Anzeigename, Beschreibung und Beispielen; nur öffentliche Pfade darin.
- [ ] Jede Funktion auch ohne Repository nutzbar (Text statt Knoten-ID); Ergebnisse als neutrales JSON.
- [ ] LLM nur über die b-api, mit Routennamen statt Modellnamen; eine Parameterfamilie je Route.
- [ ] Delegations-Token aus `Authorization` (oder dem `delegationHeader`) unverändert an die b-api weitergeben; nie
      loggen, nie speichern, keine eigenen Personen-Header, kein eigener Dienstschlüssel; gilt für alle Dienstaufrufe.
- [ ] JSON-Logs nach stdout mit `service`, `trace_id`, `span_id`; Trace-Header lesen, weitergeben, sonst anlegen.
- [ ] Zwei Ports: öffentlich die API, intern `/health`, `/ready`, `/metrics`; Readiness-Probe ohne Abhängigkeiten.
- [ ] Zustandslos; keine SQLite für geteilte Daten; große Daten auf Volumes, nicht im Image.
- [ ] Ressourcen gemessen; Worker und Threads passend zum Limit des Containers.
- [ ] Getaggte Images und Helm-Chart je Version, mit NetworkPolicy und Alarmregeln; Docker Compose als Referenz.
- [ ] Steckbrief mit Laufzeit, Kosten, Ressourcen, Abhängigkeiten, Ansprechperson und Vertretung.

## Die Dienst-ID

Ein Name für alles, klein, mit Bindestrichen, etwa `compendious-text-generator`. So findet der Betrieb Logs,
Metriken, Spans, Kosten und Chart desselben Dienstes unter einem Namen.

| Wo | Beispiel |
|---|---|
| Proxy-Eintrag der b-api | `/api/v1/proxy/compendious-text-generator` |
| Feld `service` jeder Logzeile, Spans | `OTEL_SERVICE_NAME=compendious-text-generator` |
| Helm-Chart und Release | `oci://…/charts/compendious-text-generator` |
| Image | `…/compendious-text-generator:X.Y.Z` |
| Steckbrief, Kompatibilitätsmatrix | Zeile `compendious-text-generator` |
| Route der b-api, falls eigene | `kompendium` (sprechend, je Dienst oder geteilt) |
| Delegations-Scope eines Flows | `proxy:compendious-text-generator` |
