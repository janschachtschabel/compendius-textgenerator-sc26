"""The GitLab pipeline follows the IT's deployment rules (02.12.2026, appendix B; D124) and does what the GitHub CI does.

Stages test, build and deploy as in the b-api. A branch builds its image under the branch slug and its chart as
0.0.0-<slug>, a tag vX.Y.Z both as X.Y.Z; never a commit SHA as a tag. The image is built only after the checks,
probed like scripts/smoke_image.py probes it on GitHub, and pushed after the probe. delete-pod rolls the API pods on
staging once the IT has cleared the agent. A weekly scheduled pipeline runs the dependency audit alone, as
dependency-audit.yml does on GitHub.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from typing import Any

import pytest
import yaml

from tests.conftest import ROOT

PIPELINE: dict[str, Any] = yaml.safe_load((ROOT / ".gitlab-ci.yml").read_text(encoding="utf-8"))
CHECKS = ("ruff", "mypy", "alert-rules", "pytest", "ui-scripts", "chart")
BUILD_JOBS = ("sample archives", "image branch", "image release", "chart branch", "chart release")
NOT_ON_SCHEDULE = {"if": '$CI_PIPELINE_SOURCE == "schedule"', "when": "never"}
RELEASE = {"if": r"$CI_COMMIT_TAG =~ /^v\d+\.\d+\.\d+$/"}
SH = shutil.which("sh")


def job(name: str) -> dict[str, Any]:
    """A job with what the templates it extends give it; the job's own keys win (GitLab merges hashes deeper, which
    none of these checks needs)."""
    own = PIPELINE[name]
    extends = own.get("extends", [])
    merged: dict[str, Any] = {}
    for template in [extends] if isinstance(extends, str) else extends:
        merged.update(job(template))
    merged.update({key: value for key, value in own.items() if key != "extends"})
    return merged


def shell(snippet: str, echo: str, **ref: str) -> str:
    """Run a line of a job's script in the shell of the job, with the variables GitLab would set."""
    assert SH is not None
    environment = {**os.environ, "CI_COMMIT_TAG": "", "CI_COMMIT_BRANCH": "", "CI_COMMIT_REF_SLUG": "", **ref}
    done = subprocess.run(  # noqa: S603 - the shell of the pipeline on its own snippet
        [SH, "-c", f"{snippet}\necho {echo}"], env=environment, capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


def test_the_pipeline_has_the_stages_of_the_b_api_and_runs_for_branches_and_tags() -> None:
    assert PIPELINE["stages"] == ["test", "build", "deploy"]
    assert PIPELINE["workflow"]["rules"] == [{"if": "$CI_COMMIT_BRANCH"}, {"if": "$CI_COMMIT_TAG"}]
    assert PIPELINE["workflow"]["auto_cancel"] == {"on_new_commit": "interruptible"}
    assert PIPELINE["variables"]["IMAGE"] == "$DOCKER_REGISTRY/community/$SERVICE"
    assert PIPELINE["variables"]["CHART"] == "deploy/helm/$SERVICE"


def test_every_check_runs_in_the_test_stage_without_waiting() -> None:
    for name in CHECKS:
        assert job(name)["stage"] == "test", name
        assert job(name)["needs"] == [], name
        assert job(name)["rules"][0] == NOT_ON_SCHEDULE, name


def test_the_chart_is_linted_and_rendered_without_values_and_with_every_switch() -> None:
    script = job("chart")["script"]

    assert 'helm template t "$CHART" > /dev/null' in script
    assert any("all-on-values.yaml" in line and "monitoring.coreos.com/v1" in line for line in script)
    assert "@sha256:" in job("chart")["image"]["name"]


def test_the_weekly_pipeline_runs_the_dependency_audit_alone() -> None:
    audit = job("dependency-audit")

    assert audit["stage"] == "test" and audit["needs"] == [] and "rules" not in audit
    for name in (*CHECKS, *BUILD_JOBS):
        assert job(name)["rules"][0] == NOT_ON_SCHEDULE, name


def test_images_and_charts_come_from_branches_and_release_tags_only() -> None:
    for kind in ("image", "chart"):
        assert job(f"{kind} branch")["rules"][1] == {"if": "$CI_COMMIT_BRANCH"}, kind
        assert job(f"{kind} release")["rules"][1] == RELEASE, kind
        assert job(f"{kind} branch")["script"] == job(f"{kind} release")["script"], kind
        assert job(f"{kind} branch")["stage"] == "build", kind


def test_the_build_probes_the_image_like_github_before_it_pushes_the_tag() -> None:
    build = job("image branch")
    script = " ".join(build["script"])
    pushes = [line for line in build["script"] if "push" in line]

    assert build["needs"] == ["sample archives"]
    assert "smoke_image.py --write-archives smoke-zim" in " ".join(job("sample archives")["script"])
    assert "smoke_image.py --archives smoke-zim --host docker" in script
    assert "--hardened --embeddings" in script
    assert pushes == ["docker image push $IMAGE:$TAG"]
    assert script.index("smoke_image.py") < script.index("docker image push")
    assert ":$CI_COMMIT_SHA" not in script  # the commit goes into the image as GIT_REVISION, never into a tag


@pytest.mark.skipif(SH is None, reason="the tags are computed by the shell of the job")
@pytest.mark.parametrize(
    ("ref", "image", "chart", "app"),
    [
        ({"CI_COMMIT_TAG": "v2.5.0", "CI_COMMIT_REF_SLUG": "v2-5-0"}, "2.5.0", "2.5.0", "2.5.0"),
        ({"CI_COMMIT_BRANCH": "main", "CI_COMMIT_REF_SLUG": "main"}, "main", "0.0.0-main", "main"),
        (
            {"CI_COMMIT_BRANCH": "feature/x", "CI_COMMIT_REF_SLUG": "feature-x"},
            "feature-x",
            "0.0.0-feature-x",
            "feature-x",
        ),
    ],
)
def test_the_names_follow_the_table_of_the_it(ref: dict[str, str], image: str, chart: str, app: str) -> None:
    """IT, chapter 1: develop -> develop / 0.0.0-develop, feature/x -> feature-x, v1.2.3 -> 1.2.3 (not the slug)."""
    assert shell(job("image branch")["script"][0], '"$TAG"', **ref) == image
    versions = shell(job("chart branch")["script"][0], '"$CHART_VERSION $APP_VERSION"', **ref)
    assert versions == f"{chart} {app}"


def test_delete_pod_rolls_the_api_on_staging_once_the_agent_is_cleared() -> None:
    component, local = PIPELINE["include"]
    staging: dict[str, Any] = yaml.safe_load((ROOT / local["local"]).read_text(encoding="utf-8"))
    deploy = staging["deploy-k8s-staging"]

    assert component["component"].endswith("/edu-sharing/ci-cd-components/kubernetes/delete-pod@main")
    assert component["inputs"]["suffix"] == "-staging"
    assert component["inputs"]["pod-name"] == "^compendious-text-generator-[0-9a-f]+-[0-9a-z]+$"
    assert deploy["needs"] == ["image branch"] and deploy["interruptible"] is False
    [rule] = deploy["rules"]
    assert '$CI_COMMIT_BRANCH == "main"' in rule["if"] and '$K8S_STAGING_ENABLED == "true"' in rule["if"]
    assert "deploy-k8s-staging" not in PIPELINE


def test_without_the_switch_the_pipeline_never_resolves_the_component() -> None:
    """GitLab resolves every include when it creates a pipeline, whatever the rules of the jobs say: a component this
    project may not read yet fails the whole pipeline as invalid YAML (GitLab pipeline #204422, 03.12.2026). The
    component and the job settings that extend it come in only with K8S_STAGING_ENABLED."""
    switched = [{"if": '$K8S_STAGING_ENABLED == "true"'}]
    for entry in PIPELINE["include"]:
        assert entry["rules"] == switched, entry
