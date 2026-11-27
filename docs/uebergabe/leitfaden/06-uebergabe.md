# 6. Übergabe und Wartung

[Leitfaden](../leitfaden-dienste.md) · zurück: [5. Dienste kombinieren](05-kestra.md) · weiter: [7. Anpassungen](07-anpassungen.md)

T6 übernimmt einen Dienst, wenn das Übergabepaket vollständig ist und der Steckbrief jede Zeile beantwortet. Vor der
Übergabe steht außerdem fest, wer Updates anstößt.

## Übergabepaket

- [ ] Repo-Link und CI, die getaggte, schlanke Images und das Chart je Version baut
- [ ] Pfad zur OpenAPI (bei MCP-Diensten zusätzlich `tools/list`), Anzeigename und Beschreibungstext für Endnutzende
- [ ] Port-Aufteilung (öffentlich / intern) bzw. Liste auszublendender Pfade
- [ ] Besondere Header, Content-Types, erwartete Antwortzeiten, gegebenenfalls Job-Endpunkte
- [ ] Mit b-api: Proxy-Eintrag mit `forwardDelegation` und `delegationScopes`, freigegebene Header und Inhaltstypen,
      Rechte am Schlüssel, Route mit Modellen. Ohne b-api: Env für LLM und Auth, Auth-Konzept
- [ ] Prometheus-Endpunkt, Applikationsmetriken, Alarmregeln
- [ ] Log-Format, Dienst-ID, Trace-Header
- [ ] Zustand, Skalierung und ihre Grenzen, kurze Architekturübersicht
- [ ] Ressourcen gemessen (RAM fest oder elastisch, CPU, Storage), Empfehlung mit Puffer
- [ ] Datenbankwahl, abschaltbare Komponenten, Bereitstellung großer Daten (Quelle, Volume-Größe)
- [ ] Updates der Daten (CronJobs, Zeitplan, Laufzeiten) und ihre Überwachung
- [ ] Env-Variablen mit Vorgaben, Helm-Values, Liste der Secrets, Dockerfile und Compose als Referenz
- [ ] Mit wem der Dienst spricht (für die NetworkPolicy); angefordert von T6: Namespaces von Ingress-Controller und
      Monitoring
- [ ] Kosten je Funktion (LLM-Tokens, externe APIs) und Laufzeit je Funktion
- [ ] Eintrag in der Kompatibilitätsmatrix
- [ ] Ansprechperson **und Vertretung**

## Steckbrief

Eine Seite nach der Vorlage von Team 6, je Zeile eine knappe Angabe mit Status. Die Vorlage wird um diese Zeilen
ergänzt:

| Zeile | Inhalt |
|---|---|
| Kurzbeschreibung | was der Dienst kann, in zwei Sätzen (gleich `info.description`) |
| Funktionen | je Endpunkt Laufzeit (P50/P90) und Kosten je Aufruf |
| b-api | Proxy-Eintrag, `forwardDelegation` mit `delegationScopes`, Rechte am Schlüssel, genutzte Route |
| Ruft selbst die b-api? | ja/nein; welche Endpunkte (LLM, edu-sharing, andere Dienste); braucht er eine verifizierte Person? |
| Abhängigkeiten | andere Dienste, externe APIs, Daten (Verweis auf die Kompatibilitätsmatrix) |
| Clusterfähigkeit | was mit mehreren Pods geht, was nicht; `Recreate` bei RWO-Volume |
| Updates und CronJobs | Zeitplan, Laufzeit, Überwachung |
| Ressourcen | gemessen, Empfehlung Request und Limit, Abweichungen begründet |
| Image-Größe | komprimiert, Anteil von Modellen oder Daten |
| Ansprechperson | mit Vertretung |

Kosten werden gemessen, nicht geschätzt: Die b-api bucht jeden Aufruf je Schlüssel in den Nutzungsdaten. Ein Testlauf
mit eigenem Schlüssel über typische Aufrufe liefert die Kosten je Funktion. Für Dienste ohne Modell und ohne
kostenpflichtige Drittdienste genügt „nur Betriebskosten“. Muster: [Steckbrief Kompendiale Texte](../steckbrief.md).

## Kompatibilitätsmatrix

Eine gemeinsame Tabelle aller Dienste, je Dienst-ID eine Zeile. Sie beantwortet, welche Dienste nur gemeinsam angeboten
werden können und welche Rechte ein Nutzer für welchen Dienst braucht.

| Dienst-ID | braucht Dienste | Rechte am Schlüssel | Delegations-Scopes | LLM-Route | Repository-Bezug | nur gemeinsam mit |
|---|---|---|---|---|---|---|
| `compendious-text-generator` | keine | Recht des Dienstes, LLM | `llm` | `kompendium` (oder `openai/gpt-6-luna`) | Hilfsendpunkt; liest heute direkt mit Gastkonto | – |

## Wartung und Lebenszyklus

- [ ] Vor der Übergabe klären, wer Updates anstößt und umsetzt (Abhängigkeiten, Sicherheitspatches, Modellwechsel).
- [ ] Modellwechsel über die Route der b-api, nicht über ein neues Image – innerhalb einer Parameterfamilie, mit „Cache
      leeren“.
- [ ] Changelog mit Hinweisen für den Betrieb je Release.
- [ ] Prototypen: festhalten, ob und wann über einen dauerhaften Betrieb entschieden wird, mit Aufwand und Kosten.
- [ ] Im Blick behalten, ob der Dienst verkaufbar ist und ob er bei Kunden ohne WLO-Metadaten oder ohne OpenAI
      funktioniert.
- [ ] Bei Änderungen an der b-api (wie der Umstellung auf Delegation am 10.11.2026) prüft die Ansprechperson des
      Dienstes, ob Kapitel 7 neue Nachrüstpunkte enthält.
- [ ] Bibliotheken, die Aufrufe an die b-api kapseln (etwa edu-sharing-python-client), bei solchen Änderungen
      mitprüfen und die genutzte Version im Steckbrief nennen.
