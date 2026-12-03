# 2.3 Logging und Tracing

[Leitfaden](../leitfaden-dienste.md) · zurück: [2.2 Dienst hinter der b-api](02-2-dienst-hinter-b-api.md) · weiter: [2.4 Was die b-api heute bereitstellt](02-4-b-api-heute.md)

![Eine Spur über alle Dienste (B3)](../bilder/leitfaden_tracing.png)

Jede Logzeile lässt sich einem Dienst und einer Anfrage über alle Dienste hinweg zuordnen: JSON nach stdout, mit
Dienst-ID und Trace-ID, die der Dienst übernimmt und weitergibt.

## Muss

- [ ] **Logs nach stdout**, nicht in Dateien im Container.
- [ ] **Tracing B3-konform:** B3-Header der eingehenden Anfrage lesen, an alle ausgehenden Aufrufe (b-api, andere
      Dienste) weitergeben, sonst eine neue Trace-ID anlegen.
- [ ] **Trace-Werte nur wohlgeformt übernehmen**, mit Länge und Zeichensatz geprüft; sonst schreibt jeder Aufrufer
      beliebigen Text in jede Logzeile.
- [ ] **B3 nur an eigene Abhängigkeiten** weitergeben (Repository, b-api), nicht an Dritte wie Wikipedia.
- [ ] **`x-client-trace-id` durchreichen:** die Vorgabe von T6; über diesen Wert filtert der Betrieb Logs
      dienstübergreifend. Ob T6 daneben die B3-Header auswertet, ist zu klären (Kapitel 8). `x-client-trace-id` nie
      selbst erzeugen, B3 schon.
- [ ] **Keine Schlüssel, Tokens, Assertions, Header-Werte oder personenbezogenen Inhalte** in Logs (Kapitel 2.2).

## Soll

- JSON-Format mit mindestens `timestamp`, `level`, `service` (Dienst-ID), `trace_id`, `span_id`, `message`; für die
  lokale Entwicklung auf Klartext umschaltbar. Log-Level per Env steuerbar (etwa `LOG_LEVEL`).
- OpenTelemetry für Spans und Weitergabe: FastAPI- und HTTP-Client-Instrumentierung, B3 als Propagator
  (`OTEL_PROPAGATORS`), `OTEL_SERVICE_NAME` gleich der Dienst-ID. Der Export der Spans (`config.tracing.otlpEndpoint`) ist im
  Chart abschaltbar.
- Eine Zeile je Anfrage mit Routenklasse, Status, Dauer und `trace_id`, statt des Access-Logs des Servers. Routenklasse
  statt rohem Pfad, weil der Pfad Text des Aufrufers ist.
- Personenbezogene Werte (Adresse, Kontoname, Suchbegriff) als Pseudonym loggen, gebildet mit einem Schlüssel je
  Prozess: innerhalb eines Laufs unterscheidbar, nach einem Neustart nicht mehr zuzuordnen. Klartext nur per Schalter.
- Metrik-Labels nur aus dem eigenen Code nehmen, etwa eine feste Klasse je Route; der rohe Pfad macht die Label-Menge
  unbegrenzt.

## Praxis aus „Kompendiale Texte“

- JSON-Logs nach stdout mit `service`, `trace_id`, `span_id` und `client_trace_id` (D109, D115); B3 und W3C werden
  geprüft gelesen, B3 geht vor; ausgehend nur an b-api und edu-sharing. `x-client-trace-id` geht unverändert weiter
  und wird nie erzeugt.
- Die Antwort nennt die Spur im Header `X-B3-TraceId`, seit 2.27.0 jede Fehlerantwort auch im JSON (`trace_id`, D119):
  Hinter dem Proxy kommt der Header nur an, wenn `allowedResponseHeaders` ihn freigibt, der Body immer.
- Das Access-Log von uvicorn ist aus; die eigene Zeile je Anfrage nennt keine Header. Metriken zählen nach Routenklasse;
  die Startzeile einer Anfrage nennt noch den rohen Pfad (offen).
- Der Export der Spans ist über den Helm-Wert `config.tracing.otlpEndpoint` einstellbar.

Muster: `app/tracing.py`, `app/api/request_log.py`, `app/logging.py`.
