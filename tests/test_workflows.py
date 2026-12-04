"""Dauerhafte Prüfung der Workflow-Sicherheitseigenschaften (DSW-AN-R06)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_workflows  # noqa: E402

RELEASE = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
CI = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")


def test_workflows_satisfy_release_policy():
    assert check_workflows.check_text(RELEASE, CI) == []


def test_workflow_policy_detects_every_negative_case():
    assert check_workflows.self_test(RELEASE, CI) == []


@pytest.mark.parametrize("name,release,ci", check_workflows.mutations(RELEASE, CI), ids=lambda value: value if isinstance(value, str) else None)
def test_workflow_policy_negative_cases(name, release, ci):
    assert check_workflows.check_text(release, ci), f"Negativfall {name} wurde nicht erkannt"
