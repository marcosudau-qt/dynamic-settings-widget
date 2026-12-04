"""Static regression checks for the pre-tag release workflow and reusable CI.
Runtime guards, repository protection and environment review are separate gates.
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if not (ROOT / "pyproject.toml").is_file():
    ROOT = ROOT.parent

def job_section(text: str, name: str) -> str:
    jobs = text.split("\njobs:\n", 1)
    if len(jobs) != 2:
        return ""
    match = re.search(rf"^  {re.escape(name)}:\n(.*?)(?=^  [A-Za-z0-9_-]+:\n|\Z)", jobs[1], re.M | re.S)
    return match.group(1) if match else ""

def check_text(release: str, ci: str) -> list[str]:
    problems = []
    def require(ok, message):
        if not ok:
            problems.append(message)
    prefix = release.split("\njobs:\n", 1)[0]
    require("workflow_dispatch:" in prefix and "\n  push:" not in prefix and "\n  pull_request:" not in prefix
            and "workflow_run:" not in prefix and "pull_request_target" not in release, "manual release trigger only")
    for field in ("version", "commit", "confirm"):
        require(bool(re.search(rf"^      {field}:\n(?:(?:        .*\n)*)        required: true", prefix, re.M)), f"required input {field}")
    require(bool(re.search(r"^      dry_run:\n(?:(?:        .*\n)*)        type: boolean\n        default: true", prefix, re.M)), "dry_run true by default")
    require("permissions: {}" in prefix, "top-level permissions empty")
    require("workflow_call:" in ci and "artifact_id:" in ci and "manifest_sha:" in ci, "reusable CI outputs")
    require("permissions:\n  contents: read" in ci.split("\njobs:\n", 1)[0], "CI read-only")
    require("id-token: write" not in ci and "contents: write" not in ci and "gh release create" not in ci, "CI cannot publish")
    require("pypa/gh-action-pypi-publish" not in ci and 'git/refs"' not in ci, "CI cannot tag")
    jobs = {k:job_section(release,k) for k in ("preflight","qualify","dry-run-report","tag","pypi","github-release")}
    actual = set(re.findall(r"^  ([a-z0-9-]+):$",release.split("\njobs:\n",1)[-1],re.M))
    require(actual == set(jobs) and all(jobs.values()),"exact release job set")
    pre = jobs["preflight"]
    for token in ('test "$COMMIT" = "$RUN_SHA"', 'test "$REF" = "refs/heads/$DEFAULT_BRANCH"', 'test "$CONFIRM" = "v$VERSION"',
                  'test "$(git rev-parse HEAD)" = "$COMMIT"', "--skip-git", "marcosudau-qt/"):
        require(token in pre, f"preflight: {token}")
    require("needs: preflight" in jobs["qualify"] and "uses: ./.github/workflows/ci.yml" in jobs["qualify"], "qualification calls full CI")
    require("if: ${{ inputs.dry_run }}" in jobs["dry-run-report"] and "needs: [preflight, qualify]" in jobs["dry-run-report"], "dry run report")
    for name, needs in (("tag", "[preflight, qualify]"),("pypi","[preflight, qualify, tag]"),
                        ("github-release","[preflight, qualify, tag, pypi]")):
        j = jobs[name]
        require("if: ${{ inputs.dry_run == false }}" in j and f"needs: {needs}" in j, f"{name}: no writes before successful qualification/during dry run")
        require("test \"$(jq -r '.object.sha' <<< \"$annotated\")\" = \"$COMMIT\"" in j, f"{name}: annotated tag commit recheck")
        if name != "github-release":
            for token in ("environment: pypi", "vars.RELEASE_APPROVED_VERSION", "vars.RELEASE_APPROVED_COMMIT",
                          'test "$APPROVED_VERSION" = "$VERSION"', 'test "$APPROVED_COMMIT" = "$COMMIT"'):
                require(token in j, f"{name}: approval {token}")
    for name in ("tag","pypi","github-release","dry-run-report"):
        j=jobs[name]
        for token in ("artifact-ids: ${{ needs.qualify.outputs.artifact_id }}", "needs.qualify.outputs.manifest_sha", "sha256sum --check --strict SHA256SUMS.txt",
                      'test "$(sha256sum artifact/SHA256SUMS.txt | cut -d\' \' -f1)" = "$MANIFEST_SHA"'):
            require(token in j, f"{name}: immutable artifact check {token}")
    require("contents: write" in jobs["tag"] and "contents: write" in jobs["github-release"],"tag/release permissions")
    for name,j in jobs.items():
        require(("id-token: write" in j) == (name=="pypi"), f"{name}: OIDC isolated")
        require(("contents: write" in j) == (name in ("tag","github-release")), f"{name}: write permissions isolated")
        require(('git/tags" -f tag=' in j) == (name=="tag"),f"{name}: tag creation isolated")
        require(("pypa/gh-action-pypi-publish@" in j) == (name=="pypi"),f"{name}: publish action isolated")
        require(("gh release create" in j) == (name=="github-release"),f"{name}: GitHub release isolated")
    for token in ('test "$(gh api "repos/$GITHUB_REPOSITORY/git/ref/heads/$DEFAULT_BRANCH" --jq .object.sha)" = "$COMMIT"', 'git/refs" -f ref=', "-f type=commit"):
        require(token in jobs["tag"],f"tag: {token}")
    require("--verify-tag" in jobs["github-release"], "GitHub release cannot invent tag")
    require("-m build" not in release and len(re.findall(r"^\s+(?:run: )?python -m build\b",ci,re.M))==1, "build only once in reusable CI")
    require("steps.upload.outputs.artifact-id" in ci and "steps.manifest.outputs.sha" in ci and "sha256sum dist/SHA256SUMS.txt" in ci, "CI binds artifact identity and digest")
    require("check_dist.py" in ci and "twine check --strict" in ci and "check_reference.py" in ci and "sdist" in ci and "pytest" in ci, "CI qualification gates retained")
    require("actionlint" in ci and "zizmor" in ci and "check-jsonschema" in ci and "check_workflows.py" in ci, "persistent workflow lint")
    for text in (ci,release):
        require("${{ secrets." not in text, "no permanent secrets")
        uses=re.findall(r"^\s*(?:-\s*)?uses:\s*([^\s#]+)",text,re.M)
        require(all(item=="./.github/workflows/ci.yml" or re.fullmatch(r"[^@\s]+@[0-9a-f]{40}",item) for item in uses),"actions pinned")
        require(text.count("persist-credentials: false") >= len(re.findall(r"uses:\s*actions/checkout@",text)), "checkout credentials not persisted")
    return problems

def mutations(release,ci):
    return [
        ("dry_default",release.replace("default: true","default: false",1),ci),
        ("early_tag",release.replace("needs: [preflight, qualify]","needs: [preflight]",2),ci),
        ("dry_tag",release.replace("if: ${{ inputs.dry_run == false }}","if: true",1),ci),
        ("commit_not_bound",release.replace('test "$COMMIT" = "$RUN_SHA"','true',1),ci),
        ("approval_not_bound",release.replace('test "$APPROVED_COMMIT" = "$COMMIT"','true',1),ci),
        ("artifact_name_only",release.replace("artifact-ids: ${{ needs.qualify.outputs.artifact_id }}","name: dist",1),ci),
        ("manifest_not_bound",release.replace('test "$(sha256sum artifact/SHA256SUMS.txt | cut -d\' \' -f1)" = "$MANIFEST_SHA"','true',1),ci),
        ("wrong_tag",release.replace('test "$(jq -r \'.object.sha\' <<< "$annotated")" = "$COMMIT"','true',1),ci),
        ("wrong_oidc",release.replace("  preflight:\n","  preflight:\n    permissions:\n      id-token: write\n",1),ci),
        ("unpin",release.replace("3d3c42e5aac5ba805825da76410c181273ba90b1","v7",1),ci),
        ("checkout_credentials",release.replace("          persist-credentials: false\n","",1),ci),
        ("ci_no_refcheck",release,ci.replace("check_reference.py","disabled_reference.py")),
        ("ci_no_artifact_identity",release,ci.replace("steps.upload.outputs.artifact-id","steps.upload.outputs.unknown")),
        ("ci_can_write",release,ci.replace("contents: read","contents: write",1)),
    ]

def self_test(release,ci):
    return check_text(release,ci)+[f"missed negative case {n}" for n,r,c in mutations(release,ci) if not check_text(r,c)]

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root",type=Path,default=ROOT)
    parser.add_argument("--self-test",action="store_true")
    args=parser.parse_args(argv)
    r=(args.root/".github/workflows/release.yml").read_text(encoding="utf-8")
    c=(args.root/".github/workflows/ci.yml").read_text(encoding="utf-8")
    problems=(self_test if args.self_test else check_text)(r,c)
    for problem in problems: print("ERROR",problem)
    if not problems: print("OK pre-tag release policy"+(" including negative cases" if args.self_test else ""))
    return int(bool(problems))
if __name__=="__main__":
    raise SystemExit(main())
