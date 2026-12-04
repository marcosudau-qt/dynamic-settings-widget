"""Prüft gebaute Verteilungsartefakte (Wheel + sdist) gegen den Quellbaum.

Aufruf::

    python scripts/check_dist.py DIST_ORDNER [--root .] [--expect-version 1.2.3] [--sha256sums DATEI]

Prüfungen:

* genau ein Wheel und ein sdist mit den erwarteten Dateinamen,
* Wheel-Metadaten (Name, Version, Requires-Python, Abhängigkeiten, Extras, Einstiegspunkte)
  entsprechen ``pyproject.toml``,
* Lizenz: ``License-Expression: MIT``, ``License-File: LICENSE`` und bytegleiche LICENSE
  in Wheel und sdist gegen die Repo-``LICENSE``; die Metadaten verlangen exakt MIT,
* Paketdateien in Wheel und sdist sind byteidentisch mit ``src/`` – vollständig, ohne Zusatz,
  ohne Bytecode; ``RECORD`` stimmt,
* keine offensichtlichen Geheimnisse oder absoluten Benutzerpfade in Textdateien.

Mit ``--sha256sums`` wird eine ``sha256sum``-kompatible Prüfsummendatei geschrieben.
"""

from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import io
import re
import sys
import tarfile
import tomllib
import zipfile
from email.parser import Parser
from fnmatch import fnmatch
from pathlib import Path, PurePosixPath

from license_check import license_problems

PACKAGE = "dynamic_settings_widget"
FORBIDDEN_CONTENT = {
    "privater Schlüssel": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "PyPI-Token": re.compile(r"pypi-[A-Za-z0-9_-]{40,}"),
    "GitHub-Token": re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}"),
    "absoluter Windows-Benutzerpfad": re.compile(r"\b[A-Za-z]:[\\/]+Users[\\/]+[^\\/\s\"']+", re.I),
    "absoluter Unix-Benutzerpfad": re.compile(r"(?<![\w.])/(?:home|Users)/[a-z][\w.-]+/"),
}
FORBIDDEN_PARTS = {".git", ".venv", "venv", "__pycache__", "arbeitsdateien", ".env", ".pytest_cache"}
TEXT_SUFFIXES = {".py", ".json", ".md", ".txt", ".toml", ".cfg", ".typed", ""}


class DistError(Exception):
    pass


def normalize_name(name: str) -> str:
    return re.sub(r"[-_.]+", "_", name).lower()


def compact(requirement: str) -> str:
    return re.sub(r"\s+", "", requirement).lower().replace("'", '"')


def load_project(root: Path) -> tuple[dict, dict]:
    with (root / "pyproject.toml").open("rb") as handle:
        data = tomllib.load(handle)
    return data["project"], data.get("tool", {}).get("setuptools", {})


def expected_package_files(root: Path) -> dict[str, bytes]:
    """Alle Dateien, die laut ``pyproject.toml`` ins Wheel gehören, relativ zu ``src/``."""
    _, setuptools = load_project(root)
    src = root / "src"
    package_dirs = {
        ".".join(p.parent.relative_to(src).parts): p.parent
        for p in (src / PACKAGE).rglob("__init__.py")
        if "__pycache__" not in p.parts
    }
    package_data = setuptools.get("package-data", {})
    files: dict[str, bytes] = {}
    for name, folder in package_dirs.items():
        for path in folder.iterdir():
            if path.is_file() and path.suffix == ".py":
                files[path.relative_to(src).as_posix()] = path.read_bytes()
        for pattern in package_data.get(name, []):
            for path in folder.glob(pattern):
                if path.is_file():
                    files[path.relative_to(src).as_posix()] = path.read_bytes()
    return files


def unmatched_resources(root: Path) -> list[str]:
    """Nicht-Python-Dateien unter ``src/dynamic_settings_widget``, die kein package-data-Muster abdeckt."""
    expected = expected_package_files(root)
    src = root / "src"
    return sorted(
        rel
        for path in (src / PACKAGE).rglob("*")
        if path.is_file() and "__pycache__" not in path.parts and path.suffix not in (".pyc", ".pyo")
        and (rel := path.relative_to(src).as_posix()) not in expected
    )


def scan_text(name: str, data: bytes, problems: list[str]) -> None:
    if PurePosixPath(name).suffix not in TEXT_SUFFIXES:
        return
    text = data.decode("utf-8", errors="replace")
    for label, pattern in FORBIDDEN_CONTENT.items():
        if pattern.search(text):
            problems.append(f"{name}: {label}")


def record_hash(data: bytes) -> str:
    return "sha256=" + base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()


def check_wheel(path: Path, project: dict, expected: dict[str, bytes], license_bytes: bytes, problems: list[str]) -> None:
    with zipfile.ZipFile(path) as wheel:
        names = [n for n in wheel.namelist() if not n.endswith("/")]
        content = {n: wheel.read(n) for n in names}
    dist_info = f"{normalize_name(project['name'])}-{project['version']}.dist-info"
    meta = Parser().parsestr(content.get(f"{dist_info}/METADATA", b"").decode("utf-8"))
    if meta["Name"] != project["name"]:
        problems.append(f"Wheel Name {meta['Name']!r} != {project['name']!r}")
    if meta["Version"] != project["version"]:
        problems.append(f"Wheel Version {meta['Version']!r} != {project['version']!r}")
    if meta.get("License-Expression") != "MIT":
        problems.append(f"Wheel License-Expression {meta.get('License-Expression')!r} != 'MIT'")
    if meta.get_all("License-File") != ["LICENSE"]:
        problems.append(f"Wheel License-File {meta.get_all('License-File')!r} != ['LICENSE']")
    wheel_license = content.get(f"{dist_info}/licenses/LICENSE")
    if wheel_license is None:
        problems.append("Wheel enthält keine Lizenzdatei dist-info/licenses/LICENSE")
    elif wheel_license != license_bytes:
        problems.append("Wheel-Lizenzdatei weicht von der Repo-LICENSE ab")
    if compact(meta["Requires-Python"] or "") != compact(project.get("requires-python", "")):
        problems.append(f"Requires-Python {meta['Requires-Python']!r} != {project.get('requires-python')!r}")
    requires = {compact(r) for r in meta.get_all("Requires-Dist") or []}
    wanted = {compact(r) for r in project.get("dependencies", [])}
    for extra, deps in project.get("optional-dependencies", {}).items():
        wanted |= {compact(f'{d}; extra == "{extra}"') for d in deps}
    if requires != wanted:
        problems.append(f"Requires-Dist {sorted(requires)} != {sorted(wanted)}")
    extras = set(meta.get_all("Provides-Extra") or [])
    if extras != set(project.get("optional-dependencies", {})):
        problems.append(f"Provides-Extra {sorted(extras)} != {sorted(project.get('optional-dependencies', {}))}")
    entry_points = content.get(f"{dist_info}/entry_points.txt", b"").decode("utf-8")
    for section, key in (("console_scripts", "scripts"), ("gui_scripts", "gui-scripts")):
        for script, target in project.get(key, {}).items():
            if not re.search(rf"^\[{section}\][^\[]*^{re.escape(script)}\s*=\s*{re.escape(target)}\s*$", entry_points, re.M):
                problems.append(f"Einstiegspunkt {section}:{script} = {target} fehlt")

    packaged = {n: d for n, d in content.items() if not n.startswith(dist_info + "/")}
    compare_files("Wheel", packaged, expected, problems)

    record = list(csv.reader(io.StringIO(content.get(f"{dist_info}/RECORD", b"").decode("utf-8"))))
    recorded = {row[0]: row[1] for row in record if row}
    for name, data in content.items():
        if name == f"{dist_info}/RECORD":
            continue
        if recorded.get(name) != record_hash(data):
            problems.append(f"RECORD-Hash falsch oder fehlend: {name}")
    for name in set(recorded) - set(content):
        problems.append(f"RECORD nennt fehlende Datei: {name}")
    for name, data in content.items():
        scan_text(f"wheel:{name}", data, problems)


def check_sdist(path: Path, project: dict, expected: dict[str, bytes], root: Path, license_bytes: bytes, problems: list[str]) -> None:
    prefix = f"{normalize_name(project['name'])}-{project['version']}"
    with tarfile.open(path) as sdist:
        members = [m for m in sdist.getmembers() if m.isfile()]
        content = {m.name: sdist.extractfile(m).read() for m in members}
        if any(m.issym() or m.islnk() for m in sdist.getmembers()):
            problems.append("sdist enthält Links")
    for name in content:
        parts = PurePosixPath(name).parts
        if parts[0] != prefix:
            problems.append(f"sdist-Eintrag außerhalb von {prefix}/: {name}")
        if FORBIDDEN_PARTS & set(parts) or name.endswith((".pyc", ".pyo")):
            problems.append(f"sdist enthält unerwünschte Datei: {name}")
    for required in ("PKG-INFO", "pyproject.toml", project.get("readme", "README.md")):
        if f"{prefix}/{required}" not in content:
            problems.append(f"sdist ohne {required}")
    if f"{prefix}/pyproject.toml" in content and content[f"{prefix}/pyproject.toml"] != (root / "pyproject.toml").read_bytes():
        problems.append("sdist pyproject.toml weicht vom Quellbaum ab")
    sdist_license = content.get(f"{prefix}/LICENSE")
    if sdist_license is None:
        problems.append("sdist enthält keine LICENSE")
    elif sdist_license != license_bytes:
        problems.append("sdist-LICENSE weicht von der Repo-LICENSE ab")
    pkg_info = content.get(f"{prefix}/PKG-INFO", b"").decode("utf-8", errors="replace")
    if "License-Expression: MIT" not in pkg_info:
        problems.append("sdist PKG-INFO ohne 'License-Expression: MIT'")
    if "License-File: LICENSE" not in pkg_info:
        problems.append("sdist PKG-INFO ohne 'License-File: LICENSE'")
    packaged = {
        name[len(prefix) + len("/src/"):]: data
        for name, data in content.items()
        if name.startswith(f"{prefix}/src/{PACKAGE}/")
    }
    compare_files("sdist", packaged, expected, problems, allow_extra=lambda n: False)
    for name, data in content.items():
        scan_text(f"sdist:{name}", data, problems)


def compare_files(label: str, actual: dict[str, bytes], expected: dict[str, bytes], problems: list[str], allow_extra=None) -> None:
    for name in sorted(set(expected) - set(actual)):
        problems.append(f"{label}: fehlt {name}")
    for name in sorted(set(actual) - set(expected)):
        if not (allow_extra and allow_extra(name)):
            problems.append(f"{label}: unerwartet {name}")
    for name in sorted(set(actual) & set(expected)):
        if actual[name] != expected[name]:
            problems.append(f"{label}: abweichender Inhalt {name}")


def run(dist: Path, root: Path, expect_version: str | None, sha256sums: Path | None) -> list[str]:
    project, _ = load_project(root)
    problems: list[str] = []
    problems.extend(license_problems(root))
    if expect_version and project["version"] != expect_version:
        problems.append(f"pyproject.toml Version {project['version']} != erwartet {expect_version}")
    stem = f"{normalize_name(project['name'])}-{project['version']}"
    wheels = sorted(dist.glob("*.whl"))
    sdists = sorted(dist.glob("*.tar.gz"))
    others = sorted(p.name for p in dist.iterdir() if p.is_file() and p not in wheels + sdists and p.name != "SHA256SUMS.txt")
    if [p.name for p in wheels] != [f"{stem}-py3-none-any.whl"]:
        problems.append(f"Wheel erwartet {stem}-py3-none-any.whl, gefunden {[p.name for p in wheels]}")
    if [p.name for p in sdists] != [f"{stem}.tar.gz"]:
        problems.append(f"sdist erwartet {stem}.tar.gz, gefunden {[p.name for p in sdists]}")
    if others:
        problems.append(f"Unerwartete Dateien im Ausgabeordner: {others}")
    unmatched = unmatched_resources(root)
    if unmatched:
        problems.append(f"Ressourcen ohne package-data-Muster: {unmatched}")
    expected = expected_package_files(root)
    license_bytes = (root / "LICENSE").read_bytes() if (root / "LICENSE").is_file() else b""
    for wheel in wheels:
        check_wheel(wheel, project, expected, license_bytes, problems)
    for sdist in sdists:
        check_sdist(sdist, project, expected, root, license_bytes, problems)
    if sha256sums is not None and not problems:
        lines = [f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}" for p in wheels + sdists]
        sha256sums.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Prüft Wheel und sdist gegen den Quellbaum")
    parser.add_argument("dist", type=Path)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--expect-version")
    parser.add_argument("--sha256sums", type=Path)
    args = parser.parse_args(argv)
    problems = run(args.dist, args.root.resolve(), args.expect_version, args.sha256sums)
    for problem in problems:
        print(f"FEHLER {problem}", file=sys.stderr)
    if not problems:
        print(f"OK     {len(expected_package_files(args.root.resolve()))} Paketdateien in Wheel und sdist geprüft")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
