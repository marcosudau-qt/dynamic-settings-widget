"""Freigabeprüfung vor einer Veröffentlichung (nur lesend, ohne Netz).

Aufruf::

    python scripts/release_guard.py --tag v1.2.3 --confirm v1.2.3 --approved-version 1.2.3 \
        [--require-ancestor-of origin/main] [--root .]

Prüft, ob ein vorhandener Versions-Tag veröffentlicht werden darf:

* Tag-Format ``vMAJOR.MINOR.PATCH`` (optional ``aN``/``bN``/``rcN``), der Tag ist
  **annotiert**, existiert, Tag-Commit ist der ausgecheckte Commit (und optional Vorfahre
  eines Zweigs).
* Version in ``pyproject.toml`` == ``dynamic_settings_widget.__version__`` == Tag ohne ``v``.
* Bestätigung (``--confirm``) entspricht exakt dem Tag.
* Freigabe (``--approved-version``, z. B. aus einer Repository-Variablen) entspricht der Version.
* Lizenzstatus: exakt ``license = "MIT"``, ``license-files = ["LICENSE"]`` und der
  vollständige Standard-MIT-Text in ``LICENSE``.
* Keine Uploadsperre über einen ``Private ::``-Klassifikator (z. B. ``Private :: Do Not Upload``).

Exitcode 0 nur, wenn alle Prüfungen bestehen. Mit ``GITHUB_OUTPUT`` werden ``version``,
``tag`` und ``commit`` als Schritt-Ausgaben geschrieben.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

from license_check import license_problems

TAG_PATTERN = re.compile(r"^v(?P<version>\d+\.\d+\.\d+(?:(?:a|b|rc)\d+)?)$")
VERSION_ASSIGNMENT = re.compile(r'^__version__\s*=\s*["\']([^"\']+)["\']', re.M)
LICENSE_FILE_NAMES = ("LICENSE", "LICENSE.txt", "LICENSE.md", "LICENCE", "COPYING")
REJECTED_LICENSES = {"", "UNLICENSED", "PROPRIETARY", "UNKNOWN", "TBD", "LicenseRef-Proprietary"}


class GuardError(Exception):
    """Eine Freigabebedingung ist nicht erfüllt."""


def version_from_tag(tag: str) -> str:
    match = TAG_PATTERN.match(tag)
    if not match:
        raise GuardError(f"Tag {tag!r} entspricht nicht dem Format vMAJOR.MINOR.PATCH[aN|bN|rcN]")
    return match.group("version")


def project_table(root: Path) -> dict:
    with (root / "pyproject.toml").open("rb") as handle:
        return tomllib.load(handle).get("project", {})


def package_version(root: Path) -> str:
    text = (root / "src" / "dynamic_settings_widget" / "__init__.py").read_text(encoding="utf-8")
    match = VERSION_ASSIGNMENT.search(text)
    if not match:
        raise GuardError("dynamic_settings_widget.__version__ nicht gefunden")
    return match.group(1)


def check_versions(root: Path, tag_version: str) -> str:
    project = project_table(root)
    if "version" in project.get("dynamic", []):
        raise GuardError("Dynamische Version wird von dieser Prüfung nicht unterstützt")
    declared = project.get("version")
    code = package_version(root)
    if declared != code:
        raise GuardError(f"pyproject.toml ({declared}) und __version__ ({code}) weichen ab")
    if declared != tag_version:
        raise GuardError(f"Paketversion {declared} passt nicht zum Tag (v{tag_version})")
    return declared


def check_license(root: Path) -> str:
    problems = license_problems(root)
    if problems:
        raise GuardError("Lizenzprüfung fehlgeschlagen: " + "; ".join(problems))
    return "MIT"


def check_upload_block(root: Path) -> None:
    """Verhindert eine Veröffentlichung, solange die Uploadsperre in den Metadaten steht."""
    entries = project_table(root).get("classifiers", [])
    blocked = [entry for entry in entries if isinstance(entry, str) and entry.startswith("Private ::")]
    if blocked:
        raise GuardError(
            f"Uploadsperre aktiv ({', '.join(blocked)}); erst mit Lizenz-/Releasefreigabe entfernen"
        )


def check_approval(version: str, approved: str | None, confirm: str | None, tag: str) -> None:
    if (confirm or "").strip() != tag:
        raise GuardError(f"Bestätigung {confirm!r} entspricht nicht dem Tag {tag!r}")
    if (approved or "").strip() != version:
        raise GuardError(f"Keine Freigabe für Version {version} (freigegeben: {approved or 'keine'})")


def git(root: Path, *args: str) -> str:
    result = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
    if result.returncode != 0:
        raise GuardError(f"git {' '.join(args)} fehlgeschlagen: {result.stderr.strip()}")
    return result.stdout.strip()


def check_commit(root: Path, tag: str, ancestor_of: str | None) -> str:
    kind = git(root, "cat-file", "-t", f"refs/tags/{tag}")
    if kind != "tag":
        raise GuardError(f"Tag {tag} ist nicht annotiert (git cat-file -t = {kind!r}); annotierter Tag erforderlich")
    tagged = git(root, "rev-parse", "--verify", "--quiet", f"refs/tags/{tag}^{{commit}}")
    head = git(root, "rev-parse", "HEAD")
    if tagged != head:
        raise GuardError(f"Tag {tag} zeigt auf {tagged}, ausgecheckt ist {head}")
    if ancestor_of:
        result = subprocess.run(["git", "merge-base", "--is-ancestor", tagged, ancestor_of], cwd=root)
        if result.returncode != 0:
            raise GuardError(f"Tag-Commit {tagged} ist nicht in {ancestor_of} enthalten")
    return tagged


def run(argv: list[str] | None = None) -> dict[str, str]:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tag", required=True)
    parser.add_argument("--confirm", required=True, help="muss exakt dem Tag entsprechen")
    parser.add_argument("--approved-version", default="", help="ausdrücklich freigegebene Version")
    parser.add_argument("--require-ancestor-of", default=None, help="z. B. origin/main")
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--skip-git", action="store_true", help="nur für lokale Trockenläufe ohne Tag")
    args = parser.parse_args(argv)

    root = args.root.resolve()
    tag_version = version_from_tag(args.tag)
    version = check_versions(root, tag_version)
    check_approval(version, args.approved_version, args.confirm, args.tag)
    check_upload_block(root)
    license_expression = check_license(root)
    commit = "" if args.skip_git else check_commit(root, args.tag, args.require_ancestor_of)
    return {"version": version, "tag": args.tag, "commit": commit, "license": license_expression}


def main(argv: list[str] | None = None) -> int:
    try:
        result = run(argv)
    except GuardError as exc:
        print(f"FREIGABE VERWEIGERT: {exc}", file=sys.stderr)
        return 1
    for key, value in result.items():
        print(f"{key}={value}")
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8") as handle:
            for key, value in result.items():
                handle.write(f"{key}={value}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
