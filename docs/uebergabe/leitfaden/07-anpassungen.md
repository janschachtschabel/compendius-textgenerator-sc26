# 7. Anpassungen an bestehenden Diensten

[Leitfaden](../leitfaden-dienste.md) · zurück: [6. Übergabe](06-uebergabe.md) · weiter: [8. Offene Punkte](08-offene-punkte.md)

Wegen der Umstellung der b-api am 10.11.2026 müssen alle Dienste hinter der b-api nachrüsten:

- [ ] Token aus `Authorization` (oder `delegationHeader`) übernehmen und unverändert zurückgeben (Kapitel 2.2).
- [ ] `X-Edu-User-Id`, `X-Edu-App-*`, `X-API-KEY` und den eigenen Dienstschlüssel samt Rückfall auf `B_API_KEY` aus
      allen Rückrufen entfernen; ein mitgeschickter `X-API-KEY` hätte Vorrang vor dem Token.
- [ ] Hintergrundarbeit prüfen, die nach der Antwort die b-api ruft; sie geht mit dem Token nicht mehr und muss in den
      Aufruf oder in einen Kestra-Flow.
- [ ] Im Proxy-Eintrag `forwardApiKey` durch `forwardDelegation` mit `delegationScopes` ersetzen lassen (b-api-Admin).
- [ ] Readiness-Probe auf `/health` ohne Abhängigkeiten umstellen (Kapitel 3).
- [ ] Prüfen, ob die OpenAPI interne Pfade (Konfiguration, Debug, Backup) zeigt, und sie entfernen oder per
      `pathToIgnore` sperren.
- [ ] Lokalen Dev-Modus einbauen: Basis-URL und Anmeldung für ausgehende Aufrufe per Env umschaltbar, nur lokal aktiv
      (Kapitel 2.2, Testen).
- [ ] **Chatbot (Sammlungsassistent):** Job-Start klären (Kapitel 8), weil das Delegations-Token keine Flows starten kann.
- [ ] **edu-sharing-python-client:** `BildungsAPI` schickt den Schlüssel als `X-API-KEY`, der Vorrang vor dem Token hat.
      Für Dienste hinter der b-api auf das Durchreichen von `Authorization: Bearer` umstellen; den Hinweis zum
      Gateway-Konto im Template-Modus anpassen (es gibt kein Dienstkonto mehr).
- [ ] **Kestra-Seite:** Start mit `X-Edu-User-Id` streichen; Flows mit Repository-Scopes nur noch über den
      Repository-Proxy starten.

## Stand „Kompendiale Texte“ (Release 2.28.0)

| Punkt | Stand |
|---|---|
| Token durchreichen | erledigt: `B_API_KEY_SOURCE=delegation` (D117), Vorgabe im Helm-Chart; nie `X-API-Key`, nie `B_API_KEY`. Seit 2.28.0 erkennt die Vorgabe `auto` das Token ohne Einstellung (D122) |
| Rückfall auf `B_API_KEY` | in `delegation` aus; `env` bleibt für den Betrieb ohne b-api und die lokale Entwicklung (Dev-Modus) |
| Hintergrundarbeit | keine: jede Anfrage antwortet synchron, kein Rückruf nach der Antwort |
| Proxy-Eintrag | offen beim Admin der b-api: `forwardDelegation`, `delegationScopes: llm`, Header-Freigaben (Steckbrief) |
| Readiness | erfüllt: `/ready` prüft nur die lokalen Archive, keine b-api und kein Repository (am internen Port, Abweichung vom bewährten Muster im Steckbrief) |
| Interne Pfade in der OpenAPI | erfüllt: `/health`, `/ready`, `/metrics`, Status und Admin stehen nicht darin (D110) |
| Route statt Modellname | vorbereitet: `B_API_ROUTE=kompendium` in `.env.example` → Router (D118); bis die Route angelegt ist, geht `gpt-6-luna` von selbst direkt (D123) |
| `GET /api/v2/nodes/{id}` mit Person | offen: liest heute direkt mit dem Gastkonto; mit Person erst über die b-api-Pfade (fehlende Kinderliste) |
