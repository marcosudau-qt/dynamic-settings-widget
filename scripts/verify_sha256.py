"""Prüft eine ``sha256sum``-kompatible Prüfsummendatei plattformunabhängig.

Aufruf::

    python scripts/verify_sha256.py PFAD/SHA256SUMS.txt

Jede Zeile ``<hex>  <dateiname>`` wird relativ zum Ordner der Prüfsummendatei geprüft.
Zusätzlich muss jede ``*.whl``/``*.tar.gz`` dieses Ordners aufgeführt sein.
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path


def verify(sums: Path) -> list[str]:
    folder = sums.parent
    problems: list[str] = []
    listed: set[str] = set()
    for number, line in enumerate(sums.read_text(encoding="utf-8").splitlines(), 1):
        digest, separator, name = line.partition("  ")
        if not separator or len(digest) != 64 or "/" in name or "\\" in name:
            problems.append(f"Zeile {number} ungültig: {line!r}")
            continue
        listed.add(name)
        path = folder / name
        if not path.is_file():
            problems.append(f"fehlt: {name}")
        elif hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            problems.append(f"Prüfsumme falsch: {name}")
    for path in [*folder.glob("*.whl"), *folder.glob("*.tar.gz")]:
        if path.name not in listed:
            problems.append(f"nicht aufgeführt: {path.name}")
    if not listed:
        problems.append("keine Einträge")
    return problems


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    problems = verify(Path(args[0]))
    for problem in problems:
        print(f"FEHLER {problem}", file=sys.stderr)
    if not problems:
        print("OK     Prüfsummen stimmen")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
