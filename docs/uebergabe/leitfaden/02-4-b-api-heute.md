# 2.4 Was die b-api heute bereitstellt

[Leitfaden](../leitfaden-dienste.md) · zurück: [2.3 Logging und Tracing](02-3-logging-tracing.md) · weiter: [3. Betrieb](03-betrieb.md)

Erst schauen, dann bauen: Was die b-api schon anbietet, nutzt ein neuer Dienst über die b-api, statt es nachzubauen. Die
Liste unten veraltet; die Quelle nicht.

**Quelle:** `GET {B_API_BASE_URL}/v3/api-docs/swagger-config` listet alle Gruppen, `/v3/api-docs/<gruppe>` beschreibt
jede davon. Beides ist ohne Schlüssel lesbar.

Momentaufnahme Staging, 16.11.2026 (Pfade gezählt, nicht einzeln ausprobiert):

| Gruppe | Pfade | Was |
|---|---|---|
| `openai`, `academiccloud` | je 245 | die vollständige OpenAI-Schnittstelle je Anbieter: Chat, Responses, Embeddings, Bilder, Audio, Assistants, Agents |
| `router` | 15 | dieselben Funktionen über Routennamen, dazu `routes` (verwalten) und `models` |
| `edu-sharing` | 18 | 10 Repository-Pfade (Suche, Metadaten lesen und schreiben, Inhalt, `textContent`, Download, Sammlung, Kind-Sammlungen, Referenzen, Referenz hinzufügen, Material anlegen) und 7 KI-Funktionen: `chat/completion`, `responses` und `images/generations`, je auch als `…/limited`, dazu `qas` und `suggestions` |
| `jobs` (Kestra) | 5 | Jobs auflisten, abfragen, löschen, Ergebnisdateien holen. Am 18.11.2026 angeboten: `edusharing.chatbot/node-metadata-write`, `edu-sharing.demo/node-url-metadata` und vier Prüf-Flows `edusharing.check.*` |
| Proxy-Dienste | – | `text-extraction` (2), `kidra` (9), `topic-tree` (2), `compendious-text-generator` (9), `metadata-agent-canvas` (16), `badboerdichat` (77), `photon_geocoding` (2) |
| `administration`, `loggers` | – / 2 | Verwaltung, Beschreibung nicht öffentlich lesbar; `/actuator/loggers` |

Am 18.11.2026 ist zusätzlich der Dienst `text2speech` eingetragen, aber deaktiviert.

Vorhanden sind damit schon Textextraktion, Fach- und Schlagwort-Erkennung (kidra), Themenbaum, Kompendium,
Metadaten-Agent und Geocoding. Die schreibenden Repository-Pfade sind per Delegation nicht erreichbar (Kapitel 2.2).
