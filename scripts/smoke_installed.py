"""Rauchtest gegen ein *installiertes* Wheel – außerhalb des Quellbaums ausführen.

Aufruf (in einer frischen Umgebung mit installiertem Wheel)::

    python -I scripts/smoke_installed.py [--expect-version 1.2.3] [--require-extra dev] [--expect-audio]

Prüft ohne Netz, ohne Geräte und offscreen:

* ``dynamic_settings_widget`` stammt aus der Installation (nicht aus einem Quellbaum), Version stimmt,
* mitgelieferte Ressourcen: JSON-Schemas, Beispielkatalog/-layout, TestLab-Definitionen,
  Sounds und ``py.typed`` (PEP 561),
* Schemas sind gültige Draft-2020-12-Schemas und validieren die Beispiele (falls ``jsonschema``
  installiert ist; mit ``--require-extra dev`` Pflicht),
* Extras-/Abhängigkeitsmetadaten und Einstiegspunkte,
* jede autarke Einzeldatei lässt sich aus der Installation kopiert allein importieren,
* öffentliche API: Katalog laden, Sitzung mit Speicheradapter, Widget offscreen erzeugen,
* ``dynamic-settings-testserver --help`` läuft.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from importlib import metadata, resources
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
DIST = "dynamic-settings-widget"
SCHEMAS = ("definition", "catalog", "layout", "override")
failures: list[str] = []


def check(condition: bool, text: str) -> None:
    print(("OK     " if condition else "FEHLER ") + text, flush=True)
    if not condition:
        failures.append(text)


def isolated_import(source: Path, module: str, classes: tuple[str, ...]) -> subprocess.CompletedProcess:
    """Importiert eine kopierte Einzeldatei in einem eigenen Prozess; Paketimporte sind gesperrt."""
    code = (
        "import sys, importlib.abc\n"
        "class Block(importlib.abc.MetaPathFinder):\n"
        "    def find_spec(self, name, path=None, target=None):\n"
        "        if name.split('.')[0] == 'dynamic_settings_widget':\n"
        "            raise ImportError('Paketimport in Einzeldatei: ' + name)\n"
        "sys.meta_path.insert(0, Block())\n"
        f"import {module}\n"
        "from PySide6.QtWidgets import QApplication\n"
        "app = QApplication([])\n"
        "print('ok')\n"
    )
    with tempfile.TemporaryDirectory(prefix="dsw_single_") as folder:
        shutil.copy2(source, Path(folder) / source.name)
        return subprocess.run(
            [sys.executable, "-I", "-B", "-c", f"import sys; sys.path.insert(0, {folder!r})\n" + code],
            cwd=folder, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
            env={**os.environ, "QT_QPA_PLATFORM": "offscreen", "PYTHONUTF8": "1"},
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Rauchtest für das installierte Wheel")
    parser.add_argument("--expect-version")
    parser.add_argument("--require-extra", action="append", default=[], help="Extra, dessen Abhängigkeiten importierbar sein müssen")
    parser.add_argument("--expect-audio", action="store_true", help="QtMultimedia (Extra audio) muss verfügbar sein")
    args = parser.parse_args(argv)

    import dynamic_settings_widget

    location = Path(dynamic_settings_widget.__file__).resolve().parent
    check(not any((p / "pyproject.toml").exists() for p in location.parents), f"Import aus Installation: {location}")
    installed = metadata.version(DIST)
    check(installed == dynamic_settings_widget.__version__, f"Metadatenversion {installed} == __version__ {dynamic_settings_widget.__version__}")
    if args.expect_version:
        check(installed == args.expect_version, f"Version {installed} == erwartet {args.expect_version}")

    package = resources.files("dynamic_settings_widget")
    check(package.joinpath("py.typed").is_file(), "py.typed vorhanden (PEP 561)")
    schemas = {}
    for kind in SCHEMAS:
        entry = package.joinpath("data", f"settings_{kind}.schema.json")
        schemas[kind] = json.loads(entry.read_text(encoding="utf-8"))
        check(schemas[kind].get("$schema", "").endswith("2020-12/schema"), f"Schema {kind} lesbar (Draft 2020-12)")
    examples = {name: json.loads(package.joinpath("data", f"example_{name}.json").read_text(encoding="utf-8")) for name in ("catalog", "layout")}
    testlab = resources.files("dynamic_settings_widget.testlab")
    definitions = [e.name for e in testlab.joinpath("definitions").iterdir() if e.name.endswith(".json")]
    voice = [e.name for e in testlab.joinpath("definitions", "voice_v2").iterdir() if e.name.endswith(".json")]
    check(len(definitions) >= 7 and len(voice) >= 4, f"TestLab-Definitionen ({len(definitions)} + {len(voice)} voice_v2)")
    sounds = [p for p in Path(str(testlab.joinpath("assets"))).rglob("*.wav")]
    check(len(sounds) >= 3, f"TestLab-Sounds ({len(sounds)})")

    try:
        import jsonschema
    except ImportError:
        check("dev" not in args.require_extra, "jsonschema verfügbar (Extra dev)")
    else:
        for kind, schema in schemas.items():
            jsonschema.Draft202012Validator.check_schema(schema)
        jsonschema.Draft202012Validator(schemas["catalog"]).validate(examples["catalog"])
        jsonschema.Draft202012Validator(schemas["layout"]).validate(examples["layout"])
        check(True, "Schemas gültig, Beispielkatalog und -layout schemakonform")

    dist = metadata.distribution(DIST)
    extras = set(dist.metadata.get_all("Provides-Extra") or [])
    check({"dev", "audio"} <= extras, f"Extras angeboten: {sorted(extras)}")
    for extra in args.require_extra:
        modules = {"dev": ("pytest", "jsonschema"), "audio": ("PySide6.QtMultimedia",)}.get(extra, ())
        for module in modules:
            try:
                __import__(module)
            except ImportError:
                check(False, f"Extra {extra}: {module} importierbar")
            else:
                check(True, f"Extra {extra}: {module} importierbar")
    scripts = {ep.name: ep for ep in dist.entry_points if ep.group in ("console_scripts", "gui_scripts")}
    check({"dynamic-settings-testlab", "dynamic-settings-testserver"} <= set(scripts), f"Einstiegspunkte: {sorted(scripts)}")
    for ep in scripts.values():
        check(callable(ep.load()), f"Einstiegspunkt {ep.name} -> {ep.value} ladbar")
    executable = shutil.which("dynamic-settings-testserver", path=str(Path(sys.executable).parent) + os.pathsep + os.environ.get("PATH", ""))
    if executable:
        result = subprocess.run(
            [executable, "--help"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
            env={**os.environ, "PYTHONUTF8": "1"},
        )
        check(result.returncode == 0 and "--port" in result.stdout, "dynamic-settings-testserver --help")
    else:
        check(False, "Skript dynamic-settings-testserver installiert")

    from dynamic_settings_widget import standalone

    single_files = sorted(p for p in Path(str(resources.files("dynamic_settings_widget.standalone"))).glob("*.py") if p.name != "__init__.py")
    check(set(standalone.FILES) == {path.name for path in single_files},
          f"Alle {len(standalone.FILES)} registrierten Einzeldateien installiert ({len(single_files)})")
    for path in single_files:
        result = isolated_import(path, path.stem, standalone.FILES.get(path.name, ()))
        check(result.returncode == 0 and result.stdout.strip().endswith("ok"), f"Einzeldatei {path.name} allein importierbar"
              + ("" if result.returncode == 0 else f": {result.stderr.strip().splitlines()[-1:]}"))

    from PySide6.QtWidgets import QApplication

    from dynamic_settings_widget import KeyMeta, MemoryAdapter, MemoryParameter, SettingsSession, default_registry, load_catalog_layout

    app = QApplication.instance() or QApplication([])
    with tempfile.TemporaryDirectory(prefix="dsw_smoke_") as folder:
        catalog = Path(folder) / "catalog.json"
        layout = Path(folder) / "layout.json"
        catalog.write_text(json.dumps(examples["catalog"]), encoding="utf-8")
        layout.write_text(json.dumps(examples["layout"]), encoding="utf-8")
        loaded = load_catalog_layout(catalog, layout, registry=default_registry(), use_env=False)
        check(not loaded.errors and loaded.tree is not None, "Beispielkatalog über die öffentliche API geladen")
    from dynamic_settings_widget import load_definitions

    raw = {
        "format": "dynamic-settings", "version": 1, "adapters": {"mem": "mem"}, "default_adapter": "mem",
        "root": {"type": "page", "children": [{"id": "volume", "type": "setting", "datatype": "int", "bind": "volume"}]},
    }
    adapter = MemoryAdapter("mem", {"volume": MemoryParameter(KeyMeta("int", writable=True), 40)})
    session = SettingsSession(load_definitions(raw, None, registry=default_registry(), use_env=False).tree, (adapter,))
    session.start()
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline and session.value("volume") != 40:
        app.processEvents()
        time.sleep(0.01)
    check(session.value("volume") == 40, "Sitzung mit Speicheradapter liest Wert")
    session.close()

    from dynamic_settings_widget.testlab.app import TestLabWindow
    from dynamic_settings_widget.testlab.structured import PROFILE

    lab = TestLabWindow(start_server=False, profile=PROFILE)
    lab.show()
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline and lab.session.value("demo_counter") != 2**53 + 1:
        app.processEvents()
        time.sleep(0.01)
    check(lab.session.value("demo_counter") == 2**53 + 1 and lab.http is None, "Struktur-TestLab aus Paketdaten geladen")
    lab.close()
    editor = standalone.IntSpinBox() if hasattr(standalone, "IntSpinBox") else None
    if editor is not None:
        editor.set_value(5)
        check(editor.value() == 5, "Einzelwidget IntSpinBox offscreen bedienbar")
    try:
        import PySide6.QtMultimedia  # noqa: F401
    except ImportError:
        check(not args.expect_audio, "QtMultimedia nicht installiert (ohne Extra audio zulässig)")
    else:
        check(True, "QtMultimedia verfügbar (Extra audio)")
    app.processEvents()

    print(f"{'FEHLGESCHLAGEN' if failures else 'BESTANDEN'}: {len(failures)} Fehler", flush=True)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
