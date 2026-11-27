# 2.2 Dienst hinter der b-api

[Leitfaden](../leitfaden-dienste.md) · zurück: [2.1 LLM und Routing](02-1-llm-routing.md) · weiter: [2.3 Logging und Tracing](02-3-logging-tracing.md)

![Dienst hinter der b-api: ein Delegations-Token vom Repository über den Dienst bis zum LLM](../bilder/leitfaden_proxy.png)

Die b-api prüft den Schlüssel des Aufrufers und bucht Nutzung und Kosten darauf. Der Schlüssel verlässt die b-api nicht
mehr: Statt seiner bekommt der Dienst ein **Delegations-Token `bdt_…`**, standardmäßig als `Authorization: Bearer`. Das
Token trägt die eingefrorene, verifizierte Person des ursprünglichen Requests. Der Dienst braucht keine eigene
Auth-Schicht und keinen eigenen LLM-Schlüssel: Er gibt das Token für seine Rückrufe unverändert an die b-api zurück, so
läuft jeder Aufruf im Kontext der tatsächlichen Person.

Das gilt für alle Dienstaufrufe über die b-api. Voraussetzung beim Aufrufer: Der Request an die b-api läuft über den
Repository-Proxy `/bapi/**` und trägt damit die User-Assertion; sonst enthält das Token keine Person.

| Wer | Was |
|---|---|
| Entwickler des Dienstes | Token aus `Authorization` nehmen und bei jedem Aufruf an die b-api genau so mitschicken; keine Schlüssel- oder Personen-Header; Token nicht speichern, nicht loggen |
| b-api-Admin | im Proxy-Eintrag `forwardDelegation` einschalten und `delegationScopes` setzen; `forwardApiKey` entfällt |
| Frontend oder Repository | die b-api über den Repository-Proxy `/bapi/**` aufrufen; nur dann ist die angemeldete Person dabei |
| Autor eines Kestra-Flows | Flow über `/bapi/**` starten lassen und darin nur `bapi_token` nutzen (Kapitel 5) |

Beispiel: edu-sharing ruft über den Repository-Proxy einen Dienst auf. Der Dienst ruft mit demselben Token die
Text-Extraktion über die b-api auf und beantwortet danach den ersten Aufruf. Das Token gilt, bis der Dienst den ersten
Aufruf beantwortet hat. Schreiben, Hochladen und Jobs starten geht damit nicht.

edu-sharing wählt den Schlüssel: einen für eingeloggte Nutzer, einen für Gäste. Kosten werden je Schlüssel begrenzt
(`dailyCostLimit`, `weeklyCostLimit`): Tages- und Wochenlimit in USD, je API-Schlüssel und je Konto, berechnet nach den
Modellpreisen der b-api, die ein Admin je Modell per Override ersetzen kann. Offen: Was Gast-Aufrufe ohne Person per
Delegation noch dürfen und ob die Kosten delegierter Aufrufe auf dem Schlüssel des Aufrufers landen (Kapitel 8).

## Personen-Nachweis über die User-Assertion

- Die b-api nimmt eine Person nur an, wenn das Repository für sie bürgt: über den b-api-Proxy des Repositorys
  (`BApiProxyService`, REST `/bapi/**`). Er arbeitet im Kontext der angemeldeten Person, entfernt alle `x-edu-*`- und
  `x-api-key`-Header des Clients, setzt seinen eigenen Schlüssel und signiert eine User-Assertion mit dem
  Home-Application-Key des Repositorys.
- Adresse auf Staging: `https://repository.staging.openeduhub.net/edu-sharing/rest/bapi` plus b-api-Pfad. Angemeldet
  wird mit einer edu-sharing-Sitzung; der Aufruf trägt nur das Sitzungs-Cookie. Beispiel: erst `GET
  …/edu-sharing/rest/authentication/v1/validateSession` mit Basic Auth, dann `POST
  …/edu-sharing/rest/bapi/api/v1/proxy/text-extraction/from-url` mit dem Cookie. Multipart-Uploads über diesen Proxy
  liefern 415.
- Ein Dienst oder Chatbot kann die Person nicht selbst setzen. `X-Edu-User-Id` und `X-Edu-App-*` werden abgelehnt
  (403 `LEGACY_HEADERS`), auch neben einer Assertion, sofern der Aufruf einen normalen API-Schlüssel trägt. Mit einem
  Delegations-Token werden sie ignoriert.
- Die Assertion gilt für genau einen Request, 30 s lang, gebunden an Methode, Pfad plus Query und den Hash des
  API-Schlüssels; sie lässt sich weder fälschen noch wiederverwenden.
- Es gibt keinen Rückfall auf ein Dienstkonto (`registration.user`) mehr; der Body-Parameter `user` ist entfallen. Alle
  Repository-Aufrufe brauchen eine verifizierte Person, sonst 400 `EDU_USER_REQUIRED`. Es gelten immer die Rechte der
  Person.
- Format: `X-Edu-User-Assertion: <kompaktes JWS>`, Header `alg` RS256 oder RS512, `typ` = `bapi-user+jwt`, `kid` =
  Thumbprint des Repository-Keys. Claims: `iss` (App-ID des Repositorys), `aud` (`bildungs-api`), `sub`
  (Benutzername, normalisiert), `iat`, `exp` (= `iat` + 30 s), `jti`, `htm`, `hpq`, `ath`.

## Muss

- [ ] **Das Token aus `Authorization` lesen.** Ist ein `delegationHeader` konfiguriert, steht das rohe Token dort.
      `X-API-KEY` kommt über den Proxy nicht an.
- [ ] **Unverändert weitergeben**, als `Authorization: Bearer bdt_…`: nicht parsen, nichts davorsetzen, nichts
      umformatieren. Kleines `bearer` → 401.
- [ ] **Genau ein Header an die b-api.** Kein `X-API-KEY`: Die b-api liest `X-API-KEY` vor `Authorization`; steht
      beides im Request, gilt `X-API-KEY` und das Token wird nicht benutzt. Kein `X-Edu-User-Id` und keine
      `X-Edu-User-Assertion`: Mit einem gültigen Token werden sie ignoriert, die Person kommt aus dem Token.
- [ ] **Nur pro Anfrage:** nicht speichern, nicht loggen, nicht in einem Singleton ablegen, nur an die b-api. Das
      Token gehört zu genau einem Aufruf und gilt nur, solange er läuft, höchstens 6 h; Body gelesen, Fehler oder
      Abbruch beenden es. Hintergrundarbeit nach der Antwort kann damit nicht mehr zurückrufen.
- [ ] **Nur Pfade im Scope aufrufen:** `/api/v1/llm/**`, die LLM-Pfade des edu-sharing-Endpunkts und die lesenden
      Repository-Pfade.
- [ ] **Der bisherige Dienstschlüssel entfällt**, für alle Dienstaufrufe. Ein eigener Schlüssel ist nur für die
      lokale Entwicklung vorgesehen (Testen).
- [ ] **Keine eigene Prüfung des Tokens**; dafür ist der Dienst nur über die b-api erreichbar (NetworkPolicy,
      Kapitel 3).

```python
import os

from fastapi import HTTPException, Request

DELEGATION_HEADER = os.environ.get("B_API_DELEGATION_HEADER")  # nur wenn der Admin einen delegationHeader setzt


def b_api_auth(request: Request) -> dict[str, str]:
    if DELEGATION_HEADER:
        token = request.headers.get(DELEGATION_HEADER)  # rohes Token
        if token:
            return {"Authorization": f"Bearer {token}"}
    auth = request.headers.get("authorization")  # Standard: Bearer bdt_…, unverändert durchreichen
    if auth:
        return {"Authorization": auth}
    raise HTTPException(401, "Kein Delegations-Token empfangen; Aufruf nur über die b-api")
```

## Soll

- Kommt kein Token an, fehlt meist `forwardDelegation` im Proxy-Eintrag, oder der Aufruf lief nicht über
  `/api/v1/proxy/<name>`.
- Fehler zuordnen: **401** Token ungültig, abgelaufen, Aufruf beendet, Schlüssel oder Konto deaktiviert oder Pfad
  außerhalb der Scopes (nach außen nicht unterschieden, Ursache im Log der b-api, etwa „Delegation token … used outside
  its scopes“); **403** Token gültig, dem Schlüssel fehlt das Recht für den Endpunkt; **400 `EDU_USER_REQUIRED`** der
  Ursprungsaufruf hatte keine verifizierte Assertion – das Problem liegt davor, nicht im Dienst.

## Einmalig: den Dienst anbinden (Administrator der b-api)

1. Als Proxy-Dienst eintragen: Name gleich der Dienst-ID (`/api/v1/proxy/<name>`), Anzeigename, `baseUrl` auf den
   öffentlichen Port, Antwortzeit (`responseTimeout`, in ms) = längste Antwort plus Reserve. Aus dem Namen entstehen
   auch die Rechte des Dienstes. Ein deaktivierter Dienst behält seine Konfiguration, antwortet aber 404.
2. `forwardDelegation: true` setzen und `delegationScopes` festlegen (Pflicht): `llm`, `edu-sharing-llm`,
   `edu-sharing-repo`; nie Schreib-Scopes. Optional `delegationHeader` und `delegationLifetimeSeconds` (mindestens
   60 s, Standard = Antwort-Timeout des Dienstes). `forwardApiKey` entfällt.
3. Benötigte Rechte am Schlüssel festlegen (etwa das Recht des Dienstes, LLM-Rechte).
4. Header und Inhaltstypen freigeben (`allowedRequestHeaders`, `allowedResponseHeaders`,
   `allowedResponseContentTypes`), den Pfad zur OpenAPI angeben (`openApiPath`) und interne Pfade unter „Pfade
   verwalten“ (`pathToIgnore`) ausblenden. Ein Endpunkt-Mapping (`pathMappings`) ordnet kurze öffentliche Pfade den
   Pfaden des Dienstes zu; sobald es eines gibt, werden nur noch gemappte Pfade bedient, die Rechte gelten für den
   Kurzpfad, die OpenAPI muss die Kurzpfade beschreiben. Mit `forwardDelegation` werden Antworten des Dienstes nicht
   gecacht.
5. Sicherstellen, dass der Dienst nur über die b-api erreichbar ist.

## Testen

Ein Delegations-Token gibt es nur, wenn die b-api den Dienst aufruft; ein Dienst auf localhost bekommt keines.

| Stufe | Wo | Anmeldung für Aufrufe an die b-api | Prüft |
|---|---|---|---|
| Logik | lokal, ohne b-api | keine; Aufrufe an die b-api gemockt | Eingaben, Verarbeitung, Antwortformat |
| Mit echten Daten | lokal | LLM und Proxy-Dienste: eigener Dev-Schlüssel direkt an der b-api; Repository-Pfade: über den Repository-Proxy mit edu-sharing-Sitzung | echte Modelle und Inhalte, gleiche Pfade und Bodies wie später |
| Echter Weg | Staging, Proxy-Eintrag mit `forwardDelegation` | durchgereichtes Token; Aufruf als Testnutzer über `/bapi/**` | Token kommt an, Person im Token, Scopes reichen, Rückweg klappt |
| Produktion | Produktion | wie Stufe 3 | mit angemeldeter Person und als Gast |

Der Dienst braucht dafür nur eine einstellbare Basis-URL und eine Stelle, die die Anmeldung für ausgehende Aufrufe
liefert. Der Dev-Modus ist nur lokal per Env aktiv und nie im Image. Schlüssel prüfen: `GET
$B/api/v1/llm/openai/models` mit `Authorization: Bearer …` → 200. Grenzen der Stufe 2: Über den Proxy gelten die
Rechte des Repository-Schlüssels, mit Token die des Aufrufers, begrenzt auf die Scopes; ein fehlender Scope und
Rückrufe nach der Antwort fallen erst in Stufe 3 auf. Offen: ein offizieller Weg zu Test-Tokens (Kapitel 8).

## Sicherheit

- Nicht direkt aus dem Internet erreichbar; nur die b-api und das Monitoring am internen Port.
- Schlüssel, Tokens und Assertions nie loggen, auch nicht in Access-Logs, Fehlerseiten oder Debug-Ausgaben.
- Keine Session-Cookies weiterreichen. Ausnahme mit Bedingungen: Ein Widget in einer edu-sharing-Seite kann die Sitzung
  gegen ein eigenes, befristetes und widerrufbares Token tauschen (Pfad auf dem Repository-Host unter `/edu-sharing`,
  Origin des Repositorys Pflicht, nur JSON, keine CORS-Header, nur `JSESSIONID` und `INGRESSCOOKIE`, jeder
  Repository-Aufruf mit `DisableGuest: true`). Für Crawler bleibt es verboten.
- `Authorization` ist hinter dem Proxy belegt. Ein Dienst mit eigener Personen-Anmeldung (MCP-Clients mit OAuth) braucht
  eine zweite, in `allowedRequestHeaders` freigegebene Kopfzeile.
- Der Gast-Schlüssel gilt als öffentlich: Limits eng setzen.

## Fehlersuche

| Symptom | Ursache |
|---|---|
| 401 ohne Text | Header fehlt, ist falsch oder `bearer` klein geschrieben |
| 401 trotz gültigem Bearer | zusätzlich ein `X-API-KEY` im Request: Die b-api liest ihn vor `Authorization` |
| 401 oder 403 beim Rückruf | 401: Token ungültig, abgelaufen, Aufruf beendet, Schlüssel deaktiviert oder Pfad außerhalb der Scopes; 403: dem Schlüssel fehlt das Recht |
| 403 `LEGACY_HEADERS` | `X-Edu-User-Id` oder `X-Edu-App-*` bei einem Aufruf mit API-Schlüssel; Logzeile der b-api: `edu-sharing user header refused: reason=…` |
| 400 `EDU_USER_REQUIRED` | Ursprungsaufruf nicht über `/bapi/**`, keine verifizierte Person im Token |
| Dienst bekommt keinen Header | `forwardDelegation` nicht gesetzt oder Aufruf nicht über `/api/v1/proxy/<name>` |
| eigener Header oder Inhaltstyp kommt nicht an | nicht in `allowedRequestHeaders` bzw. `allowedResponseHeaders` / `allowedResponseContentTypes` freigegeben |
| 400 `Proxy <name> not found` | Dienst nicht eingetragen oder falscher Name |
| 403 auf `/administration/*` | Schlüssel ohne Admin-Recht – erwartet |

## Ausnahme: Betrieb ohne b-api

Nur mit Begründung. Der Dienst ist dann direkt erreichbar und regelt Authentifizierung und LLM-Zugang selbst:
LLM-Schlüssel und Endpunkte als Secrets in der Env; eine eigene Auth-Schicht nach dem Schlüsselmodell der b-api; zwei
Ports (einer mit Auth für den externen Zugang, einer ohne für den Clusterverkehr); für T6 dokumentieren, welche
Env-Variablen Auth und LLM brauchen und wie Schlüssel getauscht werden.

## Praxis aus „Kompendiale Texte“

- **`B_API_KEY_SOURCE=delegation` (D117, 2.27.0)**, die Vorgabe im Helm-Chart: Der Dienst nimmt das Token aus
  `Authorization` (oder aus dem Header in `B_API_DELEGATION_HEADER`), schickt genau diesen einen Header unverändert an
  die b-api, nie `X-API-Key` der Anfrage und nie den eigenen `B_API_KEY`, auch wenn er gesetzt ist. Eine Anfrage ohne
  Token läuft ohne LLM weiter und nennt den Grund („forwardDelegation im Proxy-Eintrag prüfen“). Tokens bis 8 KiB.
- **`B_API_KEY_SOURCE=auto` (D122, 2.28.0), die Vorgabe:** erkennt den Weg je Anfrage am Token. Bringt sie
  `Bearer bdt_…`, gilt nur das Token; sonst `B_API_KEY`. Derselbe Dienst läuft so hinter der b-api und ohne sie,
  ohne Einstellung; ein anderer `Authorization`-Wert (etwa der Login eines vorgeschalteten Proxys) bleibt beim
  Dienst. `delegation` bleibt die strenge Form für den Cluster.
- **Abwärtskompatibel:** `env` (eigener `B_API_KEY`, Betrieb ohne b-api) und `request` (der
  frühere Weg der b-api mit weitergereichtem Schlüssel) bleiben unverändert. Auch der alte Weg kam als
  `Authorization: Bearer <Schlüssel>` an; `delegation` reicht ihn genauso weiter.
- Lehnt die b-api das Token einer Anfrage ab, läuft diese Anfrage ohne LLM weiter; andere Anfragen behalten es.
- Das Access-Log von uvicorn ist aus; die eigene Zeile je Anfrage nennt keine Header.
- Proxy-Eintrag für den Dienst: `forwardDelegation: true`, `delegationScopes: llm` (der Dienst liest das Repository
  heute direkt, Kapitel 1), `allowedRequestHeaders` `X-B3-*`, `traceparent`, `tracestate`, `x-client-trace-id`,
  `allowedResponseHeaders` `X-B3-TraceId`, Antwortzeit mindestens 330 s.

Muster: `app/api/b_api_key.py`, `app/llm/credentials.py`, [anforderungen.md, Abschnitt 2](../anforderungen.md#2-b-api-integration-und-authentifizierung).
