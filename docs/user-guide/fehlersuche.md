# Fehlersuche

## Beim Laden

**`DefinitionError` beim Aufruf von `load_definitions()`**
: Die Basisdefinition ist ungültig. Die Meldung listet alle Fehler einer Datei gemeinsam
  mit Pfad und Grund, z. B.
  `Fehler [duplicate-id] einstellungen.json · /a: Die ID „a“ wird bereits unter /a verwendet`.
  Häufige Ursachen: doppelte `id`, unbekannte Felder (eigene Zusatzangaben nur mit Präfix
  `x-`), falscher Typ einer Grenze, nicht deklarierter Adaptername. Eine fehlerhafte Basis
  ergibt nie einen teilweisen Dialog. Die Liste steht auch in `exc.diagnostics`.

**Der Override wirkt nicht**
: Prüfe `loaded.override_error`. Ein Fehler in einer Override-Datei verwirft alle
  Overrides; es gilt die Basis. Fachlich verbindliche Felder (`bind`, `datatype`,
  `permission` …) können nicht überschrieben und Grenzen nur verschärft werden.

**Ein unerwarteter Override wird angewendet**
: Die Umgebungsvariable `DYNAMIC_SETTINGS_OVERRIDE` ist gesetzt. Ein ausdrücklich
  übergebener Override ersetzt sie; `use_env=False` ignoriert sie ganz.

**Eine Datei wird nicht gefunden**
: Relative Pfade in `load_definitions()` beziehen sich auf das aktuelle
  Arbeitsverzeichnis. Verwende Pfade relativ zum eigenen Modul, z. B.
  `Path(__file__).resolve().parent / "einstellungen.json"`.

## In der Oberfläche

**Ein Wert ist schreibgeschützt („Nur lesen“)**
: Der Adapter meldet ihn nicht als beschreibbar. Beim `MemoryAdapter` muss
  `KeyMeta(..., writable=True)` gesetzt sein; bei eigenen Adaptern gilt dasselbe für die
  Metadaten aus `describe()`. Weitere Gründe: `read_only` in der Definition oder ein
  gesperrter übergeordneter Container. Den Grund nennen der Tooltip des Zustands und der
  Detailbereich der Zeile (Symbol ⓘ, Eintrag „Zugriff“).

**Eine Einstellung ist „nicht verfügbar“**
: Der Adapter bietet den gebundenen Schlüssel nicht an oder ist nicht erreichbar.
  `session.diagnostics` enthält dann z. B.
  `Warnung [binding] Adapter app: Parameter „b“ wird von „app“ nicht angeboten`.
  Prüfe die Schreibweise von `bind` und den Adapternamen.

**Ein Wert wird als ungültig markiert, obwohl er gespeichert ist**
: Der gemeldete Wert verletzt eine Grenze aus Definition oder Adaptermetadaten oder hat
  einen anderen Typ (`5.0` statt `5`). Werte werden nie still angepasst.

**Eine Auswahl zeigt einen Wert, der nicht in der Liste steht**
: Die Auswahlliste hat sich geändert. Der bisherige Wert bleibt sichtbar und ist als
  ungültig markiert, bis eine gültige Auswahl getroffen wird.

**Nach „Übernehmen“ steht der Wert auf „Ausstehend“**
: Der Adapter hat den Wert angenommen, er wird aber erst später wirksam (z. B. nach
  Neustart oder nächster Aktivierung). Das ist kein Fehler.

**„Konflikt“ beim Übernehmen**
: Der Wert wurde seit dem Lesen anderweitig geändert. Die Zeile nennt den dort jetzt
  geltenden Wert. Erneutes Übernehmen überschreibt ihn; **Abbrechen** verwirft den Entwurf.

**Ein Bereich bleibt gesperrt**
: Die erforderliche Berechtigung fehlt. Bei `protected_group` mit `mode: "credentials"`
  muss die Anmeldung im Bereich erfolgreich sein; bei `mode: "external"` muss der Adapter
  die Berechtigung melden (`MemoryAdapter.set_permission`).

**Änderungen gehen beim Schließen verloren**
: **Abbrechen**, Esc und das Schließen des Fensters verwerfen nicht übernommene Entwürfe.
  Bereits übernommene Werte bleiben erhalten.

## Soundauswahl

**Die Liste der Sounds ist leer oder eine Quelle „nicht verfügbar“**
: Relative Ordner werden gegen die Ressourcenbasis aufgelöst. Ohne
  `default_registry(resource_root=...)` (bzw. `resource_root` am Widget) sind relative
  Ordner in generierten Oberflächen nicht verfügbar. Das Arbeitsverzeichnis spielt keine
  Rolle.

**Der Play-Knopf ist deaktiviert („Vorschau benötigt QtMultimedia“)**
: Das Extra `audio` ist nicht installiert: `python -m pip install ".[audio]"`. Auch mit
  Extra hängt die Wiedergabe vom Qt-Multimedia-Backend, den Codecs und einem Audiogerät ab.

## Umgebung

**`qt.qpa.plugin: Could not load the Qt platform plugin …` auf einem Server/CI ohne Anzeige**
: Qt braucht eine Anzeige. Für automatisierte Läufe ohne Anzeige
  `QT_QPA_PLATFORM=offscreen` setzen (PowerShell: `$env:QT_QPA_PLATFORM = "offscreen"`).

**`ImportError` beim Import einer kopierten Einzeldatei**
: Nur Dateien aus `src/dynamic_settings_widget/standalone/` sind eigenständig. Die gleichnamigen
  Klassen unter `dynamic_settings_widget/widgets/` sind Framework-Anbindungen und benötigen das
  Paket.

**TestLab: Port bereits belegt**
: Läuft bereits ein Testserver, verwendet das TestLab ihn. Ein anderer Port:
  `python -m dynamic_settings_widget.testlab --port 9000`; ohne Server:
  `python -m dynamic_settings_widget.testlab --no-server`.

**Tastenkombination wird systemweit nicht ausgelöst**
: `HotkeyEditor` bearbeitet nur den Wert und registriert nichts global. Die Registrierung
  ist Aufgabe der Anwendung. „Kein bekannter Konflikt“ garantiert keine systemweite
  Verfügbarkeit.

## Weitere Hilfe

- [Referenz](../reference/index.md) für Signaturen, Ausnahmen und Signale
- [Entwicklerleitfaden](../developer-guide/index.md) für Datenfluss, Threading und Fehlermodell
- Das [TestLab](../TESTLAB.md) zeigt alle Zustände und Fehlerfälle zum Vergleich.
