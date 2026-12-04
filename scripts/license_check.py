"""Verbindliche MIT-Lizenzprüfung für Guard und Distributionsprüfung.

Die kanonische Fassung ist der Standard-MIT-Text mit der festgelegten
Copyright-Zeile. Zeilenenden und nachlaufende Leerzeichen werden toleriert,
Inhalt und Absätze nicht.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

MIT_LICENSE_TEXT = """MIT License

Copyright (c) 2026 marcosudau-vps

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""


def normalize(text: str) -> str:
    """Zeilenenden und nachlaufende Leerzeichen normalisieren, Inhalt nicht."""
    return "\n".join(line.rstrip() for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")).strip()


def is_canonical_mit(text: str) -> bool:
    return normalize(text) == normalize(MIT_LICENSE_TEXT)


def license_problems(root: Path) -> list[str]:
    """Prüft PyPI-Metadaten und die vollständige LICENSE im Projektwurzelverzeichnis."""
    problems: list[str] = []
    try:
        with (root / "pyproject.toml").open("rb") as handle:
            project = tomllib.load(handle).get("project", {})
    except (OSError, tomllib.TOMLDecodeError) as exc:
        return [f"pyproject.toml nicht lesbar: {exc}"]
    if project.get("license") != "MIT":
        problems.append(f'[project].license muss exakt "MIT" sein (gefunden: {project.get("license")!r})')
    if project.get("license-files") != ["LICENSE"]:
        problems.append(f'[project].license-files muss exakt ["LICENSE"] sein (gefunden: {project.get("license-files")!r})')
    license_file = root / "LICENSE"
    if not license_file.is_file():
        problems.append("LICENSE fehlt im Projektwurzelverzeichnis")
    else:
        text = license_file.read_text(encoding="utf-8")
        if not is_canonical_mit(text):
            problems.append("LICENSE entspricht nicht dem vollständigen Standard-MIT-Text mit Copyright (c) 2026 marcosudau-vps")
    return problems
