"""Release-Werkzeuge: Artefaktprüfung (``check_dist``) und Freigabeprüfung (``release_guard``).

Beide Werkzeuge entscheiden im Release-Workflow, ob veröffentlicht werden darf. Die Tests
prüfen vor allem die *Ablehnung*: manipulierte Artefakte, falsche Versionen, fehlende
Lizenz oder Freigabe, Tag auf anderem Commit. Alles läuft offline in ``tmp_path``.
"""

from __future__ import annotations

import io
import os
import subprocess
import sys
import tarfile
import tomllib
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_dist  # noqa: E402
import license_check  # noqa: E402
import release_guard  # noqa: E402
from release_guard import GuardError  # noqa: E402

with (ROOT / "pyproject.toml").open("rb") as _handle:
    PROJECT = tomllib.load(_handle)["project"]
STEM = f"dynamic_settings_widget-{PROJECT['version']}"
DIST_INFO = f"{STEM}.dist-info"


# -- Artefaktprüfung -----------------------------------------------------------------------------


def metadata_text(version: str = PROJECT["version"], *, license_expression: str = "MIT",
                  license_file: str = "LICENSE") -> str:
    lines = ["Metadata-Version: 2.4", f"Name: {PROJECT['name']}", f"Version: {version}",
             f"Requires-Python: {PROJECT['requires-python']}",
             f"License-Expression: {license_expression}", f"License-File: {license_file}"]
    lines += [f"Requires-Dist: {dep}" for dep in PROJECT["dependencies"]]
    for extra, deps in PROJECT["optional-dependencies"].items():
        lines.append(f"Provides-Extra: {extra}")
        lines += [f'Requires-Dist: {dep}; extra == "{extra}"' for dep in deps]
    return "\n".join(lines) + "\n\nBeschreibung\n"


def entry_points_text() -> str:
    parts = []
    for section, key in (("console_scripts", "scripts"), ("gui_scripts", "gui-scripts")):
        parts.append(f"[{section}]\n" + "".join(f"{n} = {t}\n" for n, t in PROJECT[key].items()))
    return "\n".join(parts)


LICENSE_BYTES = license_check.MIT_LICENSE_TEXT.encode("utf-8")


def write_wheel(path: Path, files: dict[str, bytes], *, version: str = PROJECT["version"], bad_record: bool = False,
                license_bytes: bytes = LICENSE_BYTES, license_expression: str = "MIT",
                license_file: str = "LICENSE") -> None:
    content = dict(files)
    content[f"{DIST_INFO}/METADATA"] = metadata_text(version, license_expression=license_expression,
                                                     license_file=license_file).encode()
    content[f"{DIST_INFO}/entry_points.txt"] = entry_points_text().encode()
    content[f"{DIST_INFO}/WHEEL"] = b"Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n"
    content[f"{DIST_INFO}/licenses/LICENSE"] = license_bytes
    record = [f"{name},{check_dist.record_hash(data)},{len(data)}" for name, data in content.items()]
    if bad_record:
        record[0] = record[0].split(",")[0] + ",sha256=falsch,0"
    content[f"{DIST_INFO}/RECORD"] = ("\n".join(record + [f"{DIST_INFO}/RECORD,,"]) + "\n").encode()
    with zipfile.ZipFile(path, "w") as wheel:
        for name, data in content.items():
            wheel.writestr(name, data)


def write_sdist(path: Path, files: dict[str, bytes], extra: dict[str, bytes] | None = None,
                *, license_bytes: bytes = LICENSE_BYTES) -> None:
    content = {
        "PKG-INFO": metadata_text().encode(),
        "pyproject.toml": (ROOT / "pyproject.toml").read_bytes(),
        "README.md": b"# Kandidat\n",
        "LICENSE": license_bytes,
        **{f"src/{name}": data for name, data in files.items()},
        **(extra or {}),
    }
    with tarfile.open(path, "w:gz") as sdist:
        for name, data in content.items():
            info = tarfile.TarInfo(f"{STEM}/{name}")
            info.size = len(data)
            sdist.addfile(info, io.BytesIO(data))


@pytest.fixture(scope="module")
def package_files():
    return check_dist.expected_package_files(ROOT)


@pytest.fixture
def dist(tmp_path, package_files):
    folder = tmp_path / "dist"
    folder.mkdir()
    write_wheel(folder / f"{STEM}-py3-none-any.whl", package_files)
    write_sdist(folder / f"{STEM}.tar.gz", package_files)
    return folder


def problems(folder: Path, **kwargs) -> list[str]:
    return check_dist.run(folder, ROOT, kwargs.get("expect_version"), kwargs.get("sha256sums"))


def test_consistent_artifacts_pass_and_get_checksums(dist, tmp_path):
    sums = tmp_path / "SHA256SUMS.txt"
    assert problems(dist, expect_version=PROJECT["version"], sha256sums=sums) == []
    lines = sums.read_text(encoding="utf-8").splitlines()
    assert sorted(line.split("  ")[1] for line in lines) == sorted(p.name for p in dist.iterdir())
    assert all(len(line.split("  ")[0]) == 64 for line in lines)


@pytest.mark.parametrize(
    "change,expected",
    [
        (lambda f: f.pop("dynamic_settings_widget/py.typed"), "Wheel: fehlt dynamic_settings_widget/py.typed"),
        (lambda f: f.update({"dynamic_settings_widget/core/model.py": b"# manipuliert\n"}), "Wheel: abweichender Inhalt dynamic_settings_widget/core/model.py"),
        (lambda f: f.update({"dynamic_settings_widget/__pycache__/x.cpython-311.pyc": b"\0"}), "Wheel: unerwartet dynamic_settings_widget/__pycache__/x.cpython-311.pyc"),
    ],
    ids=["fehlende_ressource", "veraenderte_datei", "bytecode"],
)
def test_wheel_contents_must_match_source(tmp_path, package_files, change, expected):
    folder = tmp_path / "dist"
    folder.mkdir()
    files = dict(package_files)
    change(files)
    write_wheel(folder / f"{STEM}-py3-none-any.whl", files)
    write_sdist(folder / f"{STEM}.tar.gz", package_files)
    assert expected in problems(folder)


def test_wrong_record_and_metadata_version_are_rejected(tmp_path, package_files):
    folder = tmp_path / "dist"
    folder.mkdir()
    write_wheel(folder / f"{STEM}-py3-none-any.whl", package_files, version="9.9.9", bad_record=True)
    write_sdist(folder / f"{STEM}.tar.gz", package_files)
    found = problems(folder)
    assert any(p.startswith("Wheel Version '9.9.9'") for p in found)
    assert any(p.startswith("RECORD-Hash falsch") for p in found)


def test_unexpected_version_and_extra_files_are_rejected(dist):
    (dist / "notizen.txt").write_text("x", encoding="utf-8")
    found = problems(dist, expect_version="0.0.1")
    assert any("!= erwartet 0.0.1" in p for p in found)
    assert any("Unerwartete Dateien" in p for p in found)


def test_sdist_rejects_private_folders_and_secrets(tmp_path, package_files):
    folder = tmp_path / "dist"
    folder.mkdir()
    token = "pypi-" + "A" * 60  # zur Laufzeit zusammengesetzt, kein echtes Token
    write_wheel(folder / f"{STEM}-py3-none-any.whl", package_files)
    write_sdist(folder / f"{STEM}.tar.gz", package_files, {
        "arbeitsdateien/notiz.md": b"privat\n",
        "tests/konfiguration.txt": f"token = {token}\n".encode(),
    })
    found = problems(folder)
    assert any("unerwünschte Datei" in p and "arbeitsdateien" in p for p in found)
    assert any(p.endswith("PyPI-Token") for p in found)


def test_missing_artifact_is_rejected(dist):
    next(dist.glob("*.tar.gz")).unlink()
    assert any(p.startswith("sdist erwartet") for p in problems(dist))


def test_wheel_license_must_be_byte_identical_to_repo_license(tmp_path, package_files):
    folder = tmp_path / "dist"
    folder.mkdir()
    write_wheel(folder / f"{STEM}-py3-none-any.whl", package_files, license_bytes=b"falscher Lizenztext\n")
    write_sdist(folder / f"{STEM}.tar.gz", package_files)
    found = problems(folder)
    assert any("Wheel-Lizenzdatei weicht" in p for p in found)


def test_sdist_license_must_be_byte_identical_to_repo_license(tmp_path, package_files):
    folder = tmp_path / "dist"
    folder.mkdir()
    write_wheel(folder / f"{STEM}-py3-none-any.whl", package_files)
    write_sdist(folder / f"{STEM}.tar.gz", package_files, license_bytes=b"falscher Lizenztext\n")
    found = problems(folder)
    assert any("sdist-LICENSE weicht" in p for p in found)


def test_metadata_license_expression_and_file_are_required(tmp_path, package_files):
    folder = tmp_path / "dist"
    folder.mkdir()
    write_wheel(folder / f"{STEM}-py3-none-any.whl", package_files,
                license_expression="Apache-2.0", license_file="NOTICE")
    write_sdist(folder / f"{STEM}.tar.gz", package_files)
    found = problems(folder)
    assert any("License-Expression" in p for p in found)
    assert any("License-File" in p for p in found)


# -- Freigabeprüfung -----------------------------------------------------------------------------


def make_project(root: Path, *, version: str = "1.2.3", code_version: str | None = None,
                 license: str | None = "MIT", license_file: bool = True, license_files: str | None = "LICENSE",
                 classifiers: list[str] | None = None, license_text: str | None = None) -> Path:
    (root / "src" / "dynamic_settings_widget").mkdir(parents=True)
    (root / "src" / "dynamic_settings_widget" / "__init__.py").write_text(f'__version__ = "{code_version or version}"\n', encoding="utf-8")
    lines = ["[project]", 'name = "dynamic-settings-widget"', f'version = "{version}"']
    if license is not None:
        lines.append(f'license = "{license}"')
    if license_files is not None:
        lines.append(f"license-files = [{license_files!r}]".replace("'", '"'))
    if classifiers is not None:
        lines.append("classifiers = [" + ", ".join(f'"{entry}"' for entry in classifiers) + "]")
    (root / "pyproject.toml").write_text("\n".join(lines) + "\n", encoding="utf-8")
    if license_file:
        (root / "LICENSE").write_text(license_text if license_text is not None else license_check.MIT_LICENSE_TEXT,
                                      encoding="utf-8")
    return root


def git(root: Path, *args: str) -> str:
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    command = ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false",
               "-c", "tag.gpgsign=false", "-c", "init.defaultBranch=main", *args]
    return subprocess.run(command, cwd=root, env=env, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    root = make_project(tmp_path / "repo")
    git(root, "init", "-q")
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "Kandidat")
    git(root, "tag", "-a", "v1.2.3", "-m", "v1.2.3")
    return root


def guard(root: Path, *extra: str, tag: str = "v1.2.3", approved: str = "1.2.3") -> int:
    return release_guard.main(["--tag", tag, "--confirm", tag, "--approved-version", approved, "--root", str(root), *extra])


@pytest.mark.parametrize("tag", ["1.2.3", "v1.2", "v1.2.3-dev", "v01.2.3x", "release-1.2.3", "v1.2.3.post1"])
def test_tag_format_is_strict(tag):
    with pytest.raises(GuardError):
        release_guard.version_from_tag(tag)


@pytest.mark.parametrize("tag,version", [("v1.2.3", "1.2.3"), ("v2.0.0rc1", "2.0.0rc1"), ("v0.9.0b2", "0.9.0b2")])
def test_valid_tags(tag, version):
    assert release_guard.version_from_tag(tag) == version


def test_guard_accepts_tagged_licensed_approved_release(repo, tmp_path, monkeypatch):
    output = tmp_path / "github_output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    assert guard(repo) == 0
    values = dict(line.split("=", 1) for line in output.read_text(encoding="utf-8").splitlines())
    assert values["version"] == "1.2.3" and values["tag"] == "v1.2.3" and len(values["commit"]) == 40


def test_guard_rejects_missing_approval_or_confirmation(repo, capsys):
    assert guard(repo, approved="") == 1
    assert guard(repo, approved="1.2.4") == 1
    assert release_guard.main(["--tag", "v1.2.3", "--confirm", "v1.2.4", "--approved-version", "1.2.3", "--root", str(repo)]) == 1
    assert "FREIGABE VERWEIGERT" in capsys.readouterr().err


def test_guard_rejects_tag_on_other_commit_and_missing_tag(repo):
    (repo / "neu.txt").write_text("x", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "danach")
    assert guard(repo) == 1
    git(repo, "checkout", "-q", "v1.2.3")
    assert guard(repo) == 0
    assert guard(repo, tag="v1.2.4", approved="1.2.4") == 1


def test_guard_requires_tag_in_release_branch(repo):
    git(repo, "checkout", "-q", "-b", "seitenzweig")
    (repo / "neu.txt").write_text("x", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "nur im Seitenzweig")
    git(repo, "tag", "-a", "v9.9.9", "-m", "v9.9.9")
    assert release_guard.check_commit(repo, "v9.9.9", None)
    with pytest.raises(GuardError, match="nicht in main"):
        release_guard.check_commit(repo, "v9.9.9", "main")


@pytest.mark.parametrize(
    "options,message",
    [
        ({"license": None}, "license muss exakt"),
        ({"license": "UNLICENSED"}, "license muss exakt"),
        ({"license": "Apache-2.0"}, "license muss exakt"),
        ({"license_file": False}, "LICENSE fehlt"),
        ({"license_files": "LICENSES/*.txt"}, "license-files muss exakt"),
        ({"license_text": "All rights reserved. Not a real license."}, "Standard-MIT"),
        ({"license_text": license_check.MIT_LICENSE_TEXT.split("THE SOFTWARE IS PROVIDED")[0]}, "Standard-MIT"),
        ({"license_text": license_check.MIT_LICENSE_TEXT.replace("marcosudau-vps", "someone-else")}, "Standard-MIT"),
    ],
)
def test_guard_requires_canonical_mit_license(tmp_path, options, message):
    root = make_project(tmp_path, **options)
    with pytest.raises(GuardError, match=message):
        release_guard.check_license(root)


def test_guard_rejects_lightweight_tag(repo, capsys):
    git(repo, "tag", "-d", "v1.2.3")
    git(repo, "tag", "v1.2.3")  # leichter Tag
    assert guard(repo) == 1
    assert "nicht annotiert" in capsys.readouterr().err


@pytest.mark.parametrize("classifier", ["Private :: Do Not Upload", "Private :: Something Else"])
def test_guard_rejects_active_upload_block_even_with_license(tmp_path, classifier):
    """AP01 setzt ``Private :: Do Not Upload``; der Guard darf dann nicht veröffentlichen."""
    root = make_project(tmp_path, classifiers=[classifier, "Programming Language :: Python"])
    with pytest.raises(GuardError, match="Uploadsperre aktiv"):
        release_guard.check_upload_block(root)
    assert release_guard.main(["--tag", "v1.2.3", "--confirm", "v1.2.3", "--approved-version", "1.2.3",
                               "--root", str(root), "--skip-git"]) == 1


def test_guard_accepts_project_without_upload_block(tmp_path):
    root = make_project(tmp_path, classifiers=["Programming Language :: Python"])
    assert release_guard.check_upload_block(root) is None


def test_guard_rejects_version_mismatch(tmp_path):
    root = make_project(tmp_path, version="1.2.3", code_version="1.2.2")
    with pytest.raises(GuardError, match="weichen ab"):
        release_guard.check_versions(root, "1.2.3")
    root2 = make_project(tmp_path / "b", version="1.2.3")
    with pytest.raises(GuardError, match="passt nicht zum Tag"):
        release_guard.check_versions(root2, "1.2.4")


def test_current_candidate_has_mit_license_and_no_upload_block():
    """Der Releasekandidat selbst trägt die entschiedene MIT-Lizenz und keine Uploadsperre."""
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert project.get("license") == "MIT"
    assert "LICENSE" in project.get("license-files", [])
    assert (ROOT / "LICENSE").is_file()
    assert release_guard.check_license(ROOT) == "MIT"
    assert release_guard.check_upload_block(ROOT) is None


# -- Prüfsummen ----------------------------------------------------------------------------------

import verify_sha256  # noqa: E402


def test_checksum_file_detects_tampering_and_unlisted_artifacts(dist, tmp_path):
    sums = dist / "SHA256SUMS.txt"
    assert check_dist.run(dist, ROOT, None, sums) == []
    assert verify_sha256.verify(sums) == []
    wheel = next(dist.glob("*.whl"))
    wheel.write_bytes(wheel.read_bytes() + b"\0")
    (dist / "zusatz-1.0.tar.gz").write_bytes(b"x")
    found = verify_sha256.verify(sums)
    assert f"Prüfsumme falsch: {wheel.name}" in found
    assert "nicht aufgeführt: zusatz-1.0.tar.gz" in found
    sums.write_text("kaputt\n", encoding="utf-8")
    assert verify_sha256.main([str(sums)]) == 1
