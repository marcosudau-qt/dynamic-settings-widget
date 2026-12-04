# Entwicklerleitfaden

Dieser Leitfaden erklärt, wie Dynamic Settings Widget 2.0.0 aufgebaut ist, wie Daten
fließen und wo eigene Erweiterungen ansetzen. Er richtet sich an Entwickler, die das Paket
einbetten, eigene Adapter oder Editoren schreiben oder Fehler eingrenzen müssen. Die
vollständigen Signaturen stehen in der [Referenz](../reference/index.md); die
Anwendungssicht im [Benutzerhandbuch](../user-guide/index.md).

## Kapitel

| Kapitel | Inhalt |
|---|---|
| [Komponenten](komponenten.md) | Schichten, Module, Baukasten und ihre Grenzen |
| [Zuständigkeiten](zustaendigkeiten.md) | Wer darf was: Definition, Sitzung, Adapter, Ansicht, Editor |
| [Datenfluss und Lifecycle](datenfluss.md) | Laden, Start, Bearbeiten, Übernehmen, Schließen |
| [Erweiterungspunkte](erweiterung.md) | Adapter, Editoren, Container, Elemente, Aktionen |
| [Invarianten](invarianten.md) | Regeln, die auch bei Erweiterungen gelten müssen |
| [Fehler- und Threading-Modell](fehler-threading.md) | Threads, Timeouts, Ausnahmen, Redaktion |
| [TestLab-Abgrenzung](testlab.md) | Was TestLab ist und was es nicht zusichert |

## Grundidee

Eine JSON-Definition beschreibt den Elementbaum. Ein `SettingsAdapter` liefert Werte,
Metadaten, Auswahllisten und Aktionen. Die `SettingsSession` verbindet beides, hält
Entwürfe und Zustände und ist die einzige Stelle, die schreibt. Die Ansicht rendert den
Baum über ein `TypeRegistry`; Editoren kennen weder Adapter noch Sitzung.

```text
Definition ─► core (Parser, Overrides, Baum) ─► SettingsSession ◄─► Adapter
                                                     ▲
                                                     ▼
                          ui (View, Row, Container) ─► widgets (Bridge) ─► standalone
```

Diese Trennung ist keine Formsache: Sie macht die Kernlogik ohne Qt testbar, erlaubt
autarke Einzelwidgets und verhindert, dass ein Editor fachliche Regeln dupliziert.

## Empfohlener Einstieg

1. [Komponenten](komponenten.md) lesen, um die Schichten zu kennen.
2. [Datenfluss](datenfluss.md) lesen, bevor eine Sitzung eingebettet wird.
3. Für eigene Anbindungen: [Adapter](erweiterung.md#adapter) und
   [Fehler- und Threading-Modell](fehler-threading.md).
4. Für eigene Oberflächen: [Erweiterungspunkte](erweiterung.md#editoren-container-und-elemente)
   und den [Editorvertrag](../EDITOR_VERTRAG.md).
5. Für Fehlersuche: [Invarianten](invarianten.md) und
   [Offene Punkte](../reference/offene-punkte.md).

## Verhältnis zu den autarken Editoren

Die Dateien unter `dynamic_settings_widget/standalone/` sind vollständige, kopierbare Widgets.
Das Framework verwendet **dieselben** Dateien; `dynamic_settings_widget.widgets` enthält nur
dünne Unterklassen, die `Constraints`, `Option` und Geheimwertmarken übersetzen. Es gibt
keine zweite Implementierung. Ein Host kann einzelne Dateien ohne das Paket kopieren oder
das Framework mit allen Vorteilen von Sitzung und Adapter nutzen.

Die frühere VoiceSTT-Bridge ist eine private Integrationsschicht und kein Bestandteil
dieses Vertrags. Die öffentlichen Editoren und die Bridge funktionieren ohne sie.
