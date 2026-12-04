# TestLab-Abgrenzung

`dynamic_settings_widget.testlab` ist eine **Anwendung**, um die Bibliothek interaktiv zu
erproben. Sie ist kein öffentliches API-Modul, keine Testsuite und kein Vorschlag für eine
produktive Serverarchitektur. Diese Abgrenzung ist wichtig, weil das TestLab bewusst
Szenarien simuliert, die im echten Betrieb anders aussehen.

## Was TestLab ist

- Ein grafisches Labor, das ausschließlich die echte Bibliothek verwendet: Loader, Parser,
  Sitzung, Renderer und dieselben Standalone-Widgets.
- Eine Sammlung von Beispieldefinitionen (Demo, Galerie, Voice-V2, fehlerhafte und
  Override-Beispiele) unter `dynamic_settings_widget/testlab/definitions/`.
- Ein HTTP-Testserver, der nur an `127.0.0.1` bindet, Daten im Speicher hält und ein
  schmales Testprotokoll spricht.
- Ein Ort, um Zustände gezielt auszulösen: Verzögerung, Ablehnung, Störung, unklarer
  Ausgang, Konflikt, Teilfehler, Fremdänderung, Listenwechsel, ungültiger Wert, Entzug,
  externe Rolle, neuer Parameter, neue Serverinstanz.

## Was TestLab nicht ist

- **Keine API-Zusage.** Die Module unter `dynamic_settings_widget.testlab` werden im Inventar als
  Anwendung geführt. Ihre Namen, Signaturen und Dateiformate können sich ohne
  Stabilitätszusage ändern.
- **Keine Produktionsreferenz.** Der HTTP-Server ist ein Testdouble. Er hat keine
  Authentifizierungs-, Verschlüsselungs- oder Mehrbenutzerarchitektur und ist nicht für
  den Betrieb außerhalb von `localhost` gedacht.
- **Keine vollständige Testsuite.** Die automatisierte Prüfung liegt in `tests/`. TestLab
  zeigt Zustände visuell; es ersetzt keine Assertions und keine CI.
- **Keine echte Hardware.** Sound, Hotkeys, Verbindungen und Aktionen sind simuliert. Ein
  „funktioniert im TestLab“ belegt nicht, dass ein Gerät, ein Betriebssystem-Hotkey oder
  ein echter Dienst funktioniert.
- **Keine Sprachumschaltung.** Die Oberfläche ist deutsch, wie die Bibliothek.

## Start und Betrieb

```powershell
python -m dynamic_settings_widget.testlab
python -m dynamic_settings_widget.testlab --no-server --theme dark
python -m dynamic_settings_widget.testlab --profile voice-v2
```

Der Testserver separat:

```powershell
python -m dynamic_settings_widget.testlab.http_server --port 8765
```

Details zu Bereichen, Szenarien und HTTP-Endpunkten: [TESTLAB.md](../TESTLAB.md).

## Verhältnis zur Dokumentation

Die TestLab-Definitionen sind **Beispiele**, keine Verträge. Wenn ein Beispiel und die
Referenz voneinander abweichen, gilt die Referenz bzw. das Schema. Die
Voice-V2-Definitionen sind eine historische, simulierte Integrationsprobe; sie sind kein
allgemeines API-Versprechen und keine Aussage über einen produktiven Voice-STT-Dienst.

Für eigene Prüfungen gilt: Zuerst die Format- und Sitzungsregeln aus
[Formate](../reference/formate.md) und [Sitzung](../reference/session.md) lesen, dann das
TestLab als Anschauung nutzen – nicht umgekehrt.
