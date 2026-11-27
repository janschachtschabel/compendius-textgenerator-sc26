# 3. Betrieb

[Leitfaden](../leitfaden-dienste.md) · zurück: [2.4 Was die b-api heute bereitstellt](02-4-b-api-heute.md) · weiter: [4. Build und Helm](04-build-helm.md)

![Zwei Ports und eine NetworkPolicy](../bilder/leitfaden_ports.png)

T6 betreibt einen Dienst ohne Sonderwissen, wenn er zustandslos ist, seine Infrastruktur-Endpunkte intern hält, in die
gemessenen Grenzen seines Containers passt und große Daten von außen bezieht.

## Ports, Proben, Metriken, Alarme

- **Muss – zwei Ports:** öffentlich nur die API (über b-api oder Ingress); intern `/health`, `/ready` und `/metrics`
  (Prometheus). Geht das nicht, die auszublendenden Pfade benennen. Kritisch sind vor allem die Metriken.
- **Muss – Readiness-Probe ohne Abhängigkeiten:** Prüft die Readiness-Probe das Repository oder die b-api, nimmt
  Kubernetes bei deren Ausfall alle Pods aus dem Verkehr, und der Dienst kann nicht einmal mehr „vorübergehend nicht
  erreichbar“ melden. Bewährt: `/health` dient beiden Proben; die Liveness-Probe fragt den internen Port, die
  Readiness-Probe den öffentlichen, damit ein Pod mit kaputtem öffentlichem Listener aus der Rotation fällt. `/ready`
  prüft die Abhängigkeiten getrennt, höchstens einmal je 30 s, für Monitoring oder Circuit-Breaker.
- **Muss – Basis-Metriken** über die Prometheus-Bibliothek des Frameworks, nur am internen Port.
- **Muss – Applikationsmetriken** legt T4 je Dienst fest, etwa Warteschlange, Verarbeitungsdauer, Fehlerrate der
  LLM-Aufrufe. Tokens und Kosten erfasst die b-api bereits je Schlüssel.
- **Muss – Alarmregeln**, die über den Ready-Check hinausgehen, liefert der Dienst im Helm-Chart mit. Soll: mit Tests
  (`promtool test rules`).
- **Soll – mehrere Worker:** Mit mehr als einem Uvicorn- oder Gunicorn-Worker darf der interne Port nur einmal gebunden
  werden, und Prometheus braucht den Multiprozess-Modus (`PROMETHEUS_MULTIPROC_DIR`).
- **Muss – NetworkPolicy:** eingehend nur von der b-api (öffentlicher Port) und vom Monitoring (interner Port);
  ausgehend nur DNS und was der Dienst braucht. Eine NetworkPolicy kennt keine Hostnamen: Ziele per `ipBlock` oder
  FQDN-Regeln des CNI begrenzen. Sie braucht die Namespaces von Ingress-Controller und Monitoring; ein Chart kann die
  nicht raten. Daher im Chart ohne Vorgabe aus und die Namespaces im Übergabepaket als Plattform-Angabe von T6
  anfordern.
- **Soll – Ingress auf fremdem Host:** einen Pfad auf dem Host eines anderen Dienstes ohne `rewrite-target` bauen. Bei
  ingress-nginx schaltet die Annotation Regex-Pfade für alle Ingress-Objekte desselben Hosts ein. Besser den Pfad
  unverändert weiterreichen und im Dienst bedienen.

## Zustand und Skalierung

- **Muss – Aussage zur Skalierung:** Hält der Dienst Zustand (Sessions, Historien, Caches, Job-Status)? Liefern mehrere
  Pods dieselbe Antwort? Teilen sie ein Volume? Wo liegen Grenzen (Einzel-Worker, Locks, Rate-Limits externer APIs wie
  das GWDG-Kontingent)?
- **Soll – zustandslos:** Jeder Pod beantwortet jede Anfrage; Zustand liegt in einer Datenbank oder einem Cache
  außerhalb des Pods. Mit einer Datei auf einem ReadWriteOnce-Volume gibt es eine Instanz und die Strategie `Recreate`;
  jedes Update hat dann einen kurzen Ausfall, im Steckbrief nennen.
- **Soll – Hintergrundaufgaben** über eine Warteschlange (etwa Redis) mit eigenen Worker-Pods oder als CronJob. Sie
  können nicht im Namen der Person die b-api rufen (Kapitel 2.2).
- **Soll – Grenzen je Schlüssel statt je Adresse:** Hinter der b-api kommen alle Nutzer von einer Adresse; Begrenzungen
  je Adresse treffen dann alle zugleich.
- **Muss – X-Forwarded-For:** Wer es auswertet, liest nur den Eintrag des eigenen, vertrauten Proxys (etwa per
  `TRUST_PROXY`), sonst kann jeder seine Adresse erfinden.
- **Muss – kurze Architekturübersicht** mit Komponenten, Abhängigkeiten und Datenflüssen.

## Datenbanken

| Datenbank | Bei mehreren Pods | Einsatz |
|---|---|---|
| PostgreSQL | geeignet: Netzwerkzugriff, Transaktionen | relationale Daten |
| MongoDB | geeignet: Netzwerkzugriff, flexibles Schema | Dokumente |
| Redis | geeignet: schneller geteilter Speicher | Caches, Sessions, Warteschlangen, Locks |
| SQLite | nicht geeignet: dateibasiert, Schreibsperren | nur Entwicklung, Tests oder rein lesende, mitgelieferte Daten |

**Muss:** Zugang vollständig per Env, damit derselbe Dienst gegen eine mitgelieferte oder eine externe Instanz läuft;
im Chart abschaltbar (`postgresql.enabled: false` plus Verbindung zu einer externen Instanz).

## Ressourcen

- **Muss – messen statt schätzen:** RAM und CPU unter realistischer Last (`docker stats` oder die cgroup), jeweils
  Leerlauf, warm und Spitze; Speicher für Modelle gesondert ausweisen; GPU nennen, falls nötig.
- **Muss – fest oder elastisch?** Angeben, ob der Speicher mit der Last wächst, und Request und Limit mit Puffer
  empfehlen: Limit ≈ gemessene Spitze + 20 bis 30 %. Größere Puffer begründen.
- **Muss – passend zum Limit einstellen.** Kubernetes setzt Request und Limit, der Kernel setzt sie durch (Speicher
  darüber: OOMKill, CPU darüber: Drosselung). Der Dienst muss hineinpassen:
  - Worker-Zahl (`WEB_CONCURRENCY`) × Speicher je Worker + Grundbedarf ≤ Limit.
  - Threads von numpy/BLAS richten sich nach den Kernen des Knotens, nicht nach dem CPU-Limit: `OMP_NUM_THREADS` und
    `OPENBLAS_NUM_THREADS` setzen und unter Last messen.
  - Eigene Pools (Threads, parallele LLM-Aufrufe) und Caches mit festen Obergrenzen.
  - Redis oder eine JVM brauchen ihre Grenze ausdrücklich (`maxmemory`, `-Xmx`); Python liest das Limit nicht selbst.

## Große Daten

- **Muss:** Modelle, Indizes und Korpora nicht ins Image. Herunterladbar bereitstellen und über einen PVC einbinden,
  befüllt von einem Init-Container, Sidecar oder CronJob. Daten-Updates laufen dann ohne neues Image.
- **Soll:** Mehrere Pods teilen das Volume nur lesend oder per ReadWriteMany; schreiben darf genau ein Prozess.
- **Muss:** Quelle, Volume-Größe und erwartetes Wachstum angeben.

## Updates der Daten

- **Soll – CronJobs im Helm-Chart**, nachts gestaffelt, `concurrencyPolicy: Forbid`, eigene Ressourcen je Job.
  `Forbid` verhindert nur Überlappung desselben Jobs; dass verschiedene Jobs nicht zugleich laufen, sichern gemessene
  Laufzeiten mit Abstand oder eine gemeinsame Sperre.
- **Soll – ein Image mit mehreren Modi** (API, Updater per Kommandozeile) statt mehrerer Images.
- **Muss – sauber beenden**, für Updater und API: Der Lauf ist PID 1; SIGTERM abfangen, Status schreiben, Sperre
  freigeben. Die API lässt laufende Anfragen auslaufen; `terminationGracePeriodSeconds` darüber setzen.
- **Muss – überwachen:** Alarm, wenn seit dem letzten Termin kein Lauf gelang; Stand der Daten in `/health`.

## Praxis aus „Kompendiale Texte“

- RAM weitgehend fest: 3,3 GiB nach Start, 4,0 GiB warm, unter Last +0,2 GiB (2 Worker); je Worker rund 2 GiB.
  Empfohlen: Request 5 Gi, Limit 6 Gi – über der 30-%-Regel, begründet im Steckbrief.
- Mehr CPU je Worker hilft nicht (Interpreter-Sperre); skaliert wird über Worker und Pods. Threads von numpy/BLAS:
  siehe Messung M93 und Steckbrief.
- Proben: Start und Liveness auf `/health`, Readiness auf `/ready`, alle am internen Port. `/ready` prüft nur die
  lokalen Archive, keine b-api und kein Repository; am öffentlichen Port antwortet `/health` mit 404 (D110).
- SQLite-Indexe nur lesend, als lokale Kopie je Pod im `emptyDir` (`INDEX_COPY_DIR`). Die API hängt die Volumes nur
  lesend ein; schreiben nur die Updater, je genau einer.
- Vier Updater als CronJobs: GND 01:15 und Wikidata 02:15 täglich, Lehrpläne 03:15 und Kiwix 04:15 sonntags.
- NetworkPolicy im Chart seit 2.27.0 standardmäßig aus (D120); die Peers in den Values sind ein Beispiel.

Muster: [Steckbrief](../steckbrief.md), [README der Übergabe](../README.md), Lastmessung.
