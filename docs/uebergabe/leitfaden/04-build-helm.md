# 4. Build und Helm

[Leitfaden](../leitfaden-dienste.md) · zurück: [3. Betrieb](03-betrieb.md) · weiter: [5. Dienste kombinieren](05-kestra.md)

![Vom Tag zur Plattform: Image und Helm-Chart in derselben Version](../bilder/leitfaden_build.png)

Jede getaggte Version eines Dienstes ergibt ein schlankes Image und ein Helm-Chart in derselben Version, gebaut und
geprüft von der CI. So passt bei Updates die Konfiguration immer zum Image.

## Repository und CI

- [ ] **Muss:** Code in einem Repository, auf das T6 Zugriff hat; die CI baut die Images automatisch.
- [ ] **Muss:** Produktion nur mit getaggten Versionen (SemVer, `vX.Y.Z`), damit Rollbacks möglich sind; `latest` nur
      für Test und Staging.
- **Soll:** Die CI prüft Lint, Typen, Tests und Abhängigkeiten auf bekannte Lücken. Abhängigkeiten aktuell halten
  (Dependabot oder Renovate), Basis-Image mit Digest pinnen; weitere Pipelines (etwa GitLab neben GitHub) auf denselben
  Digest ziehen.
- **Soll – Release-Lauf:** Der Tag muss gleich der Version in der Projektdatei sein, der Commit muss auf `main` liegen,
  und jede Version wird nur einmal veröffentlicht. Die Prüfung läuft in einem Job ohne Schreibrecht; erst der
  Veröffentlichungs-Job bekommt `packages: write`.
- **Soll – lokale Prüfung:** lokal dieselbe Typprüfung wie in der CI fahren, einschließlich der Tests.

## Kleine Images

- [ ] **Muss:** keine Daten und Modelle im Image (Kapitel 3). Wer Modelle im Image lässt, begründet es und nennt die
      Größe.
- [ ] **Muss:** nicht als root laufen.
- **Soll:** schlankes Basis-Image (`python:3.x-slim`), Multi-Stage-Build, `.dockerignore` für Tests, Notebooks und
  lokale Daten, nur Laufzeit-Abhängigkeiten; Dateisystem nur lesend, beschreibbar nur `/tmp` (emptyDir).
- Prüfen: `docker image ls` (entpackt) und die Summe der Schichten in der Registry (Download).

## Helm-Chart je Version

T4 liefert das Chart im Repository des Dienstes; T6 prüft es und testet es auf Staging, bevor es als übernommen gilt.
Die Aufteilung ist mit T6 noch abzustimmen (Kapitel 8).

- [ ] **Muss:** Chart unter `deploy/helm/<dienst-id>`, `version` = `appVersion` = Version des Dienstes; ein Test hält
      beide gleich.
- [ ] **Muss:** jede Einstellung als Env-Variable mit Vorgabe; `values.yaml` bildet sie ab und kommentiert jeden Wert
      (`## @param …`): Image (Tag, `imagePullSecrets`), Ressourcen, Proben, Ingress mit Beispiel-Host, Secrets (nur
      Namen, nie Werte), Env, Volumes, NetworkPolicy, ServiceMonitor, PrometheusRule, CronJobs, Autoscaling.
- [ ] **Muss:** Secrets (API-Schlüssel, Datenbank-Passwörter) getrennt von der übrigen Konfiguration gekennzeichnet.
- [ ] **Muss:** optionale Teile abschaltbar: Datenbank, Redis, Worker, Updater, Tracing.
- [ ] **Muss:** NetworkPolicy mitliefern: wer den Dienst erreichen darf und was er selbst erreichen muss. Ohne Vorgabe
      aus, bis T6 die Namespaces von Ingress und Monitoring nennt (Kapitel 3).
- [ ] **Muss:** Docker Compose als Referenz für einen Host, mit demselben Image, weiter gepflegt. Was Compose nicht
      enthält (Ressourcen, Skalierung, Secrets), steht im Chart und im Steckbrief.
- **Soll:** Die CI prüft das Chart (`helm lint --strict`, `helm template`, kubeconform) und veröffentlicht zu jedem
  Tag Image und Chart in derselben Version (OCI-Registry).
- **Soll:** Pod Security „restricted“: `runAsNonRoot`, `readOnlyRootFilesystem`, `drop: [ALL]`, `seccompProfile:
  RuntimeDefault`.
- Windows: In Git Bash verbiegt die Pfadumwandlung Werte wie `--set path=/edu-sharing/…` bei `helm template`; davor
  `MSYS_NO_PATHCONV=1` setzen.

## Registry und Pull-Secrets

- Nach dem ersten Push prüfen, ob Image und Chart ohne Login abrufbar sind (neue Pakete sind oft privat); sonst
  `imagePullSecrets` im Chart vorsehen.
- Für die Produktion spiegelt die Plattform die Images in ihre Registry (Harbor); der Pfad ist im Chart einstellbar.

## Praxis aus „Kompendiale Texte“

- Ein Tag `vX.Y.Z` baut `:X.Y.Z`, `:X.Y` und das Chart `X.Y.Z`; die CI prüft danach, dass beide ohne Login abrufbar
  sind, und bricht ab, wenn Tag und `Chart.yaml` nicht passen.
- Wichtige Values (Aufbau nach den Deployment-Vorgaben der IT, D124): `image.tag`, `resources`, `config.apiEnv`
  (b-api: `B_API_KEY_SOURCE=delegation`, `B_API_ROUTE`, `B_API_BASE_URL`), `config.existingSecret`,
  `global.cluster.storage.data.spec` oder `persistence.*.storageClass`, `networkPolicy.clients`/`extraIngress`,
  `ingress.hosts`, `updaters.mode`, `config.tracing.otlpEndpoint`.
- Image 577 MB komprimiert, davon 304 MB Modelle; ohne Modelle rund 275 MB. Die Modelle im Image weichen von der Regel
  ab; die Begründung steht im Steckbrief.

Muster: `deploy/helm/compendious-text-generator`, Job `chart` in `.github/workflows/ci.yml`.
