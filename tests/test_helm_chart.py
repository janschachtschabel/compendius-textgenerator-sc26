"""The Helm chart in deploy/helm: its version follows the release, its alert rules follow monitoring/alerts.yml, it
keeps the deployment rules of the IT (02.12.2026, D124), and what it renders keeps the promises of the handover
(docs/uebergabe/anforderungen.md, section 5).

The IT's rules: the edu-sharing Common Lib for names, labels, image and NetworkPolicy; uniform values (global first);
deployable without any values, with ingress, NetworkPolicy, monitoring and autoscaling off; a fixed ClusterIP service;
pull policy Always, so that delete-pod brings the new image of a branch tag. The rendering tests need helm; the GitHub
CI installs it (ci.yml), elsewhere they are skipped.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tomllib
from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.conftest import ROOT

CHART = ROOT / "deploy" / "helm" / "compendious-text-generator"
ALL_ON = CHART / "ci" / "all-on-values.yaml"
HELM = shutil.which("helm")
ON_GITHUB = os.environ.get("GITHUB_ACTIONS") == "true"
NAME = "compendious-text-generator"
MONITORING = ("--api-versions", "monitoring.coreos.com/v1")
UPDATERS = {
    "zim-updater": ["compendium", "zim", "sync"],
    "lehrplan-updater": ["compendium", "lehrplan", "harvest"],
    "wikidata-updater": ["compendium", "wikidata", "sync"],
    "gnd-updater": ["compendium", "gnd", "sync"],
}
needs_helm = pytest.mark.skipif(HELM is None and not ON_GITHUB, reason="helm is not installed")


def test_the_chart_carries_the_version_of_the_release() -> None:
    declared = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    chart = yaml.safe_load((CHART / "Chart.yaml").read_text(encoding="utf-8"))

    assert chart["version"] == declared, "Chart.yaml version mit pyproject.toml heben"
    assert chart["appVersion"] == declared, "Chart.yaml appVersion mit pyproject.toml heben"


def test_the_chart_ships_the_alert_rules_of_the_repository() -> None:
    """The PrometheusRule reads files/alerts.yml (.Files.Get reaches no file outside the chart)."""
    copy = (CHART / "files" / "alerts.yml").read_text(encoding="utf-8")

    assert copy == (ROOT / "monitoring" / "alerts.yml").read_text(encoding="utf-8"), (
        "cp monitoring/alerts.yml deploy/helm/compendious-text-generator/files/alerts.yml"
    )


def test_the_chart_depends_on_the_common_lib_and_ships_the_locked_package() -> None:
    """The IT's chapter 2: the Common Lib 1.x.x as a dependency. The package lies in charts/ so that helm template
    and these tests run without the network; it is the version Chart.lock names."""
    chart = yaml.safe_load((CHART / "Chart.yaml").read_text(encoding="utf-8"))
    lock = yaml.safe_load((CHART / "Chart.lock").read_text(encoding="utf-8"))
    [dependency] = chart["dependencies"]
    [locked] = lock["dependencies"]

    assert dependency == {
        "name": "edu_sharing-community-common-lib",
        "repository": "https://artifacts.edu-sharing.com/repository/helm/",
        "version": "1.x.x",
    }
    assert locked["version"].startswith("1.")
    assert [path.name for path in (CHART / "charts").iterdir()] == [
        f"edu_sharing-community-common-lib-{locked['version']}.tgz"
    ]


def test_no_template_insists_on_a_value() -> None:
    """Deployable without values (IT, chapter 3): no required, no fail; a wrong value falls back to a default."""
    templates = "".join(path.read_text(encoding="utf-8") for path in (CHART / "templates").iterdir())

    assert not re.search(r"\b(required|fail)\b\s", templates)


def test_every_value_is_documented() -> None:
    """IT, chapter 3: each value with ## @param <path>."""
    values = yaml.safe_load((CHART / "values.yaml").read_text(encoding="utf-8"))
    documented = set(re.findall(r"^\s*## @param (\S+)", (CHART / "values.yaml").read_text(encoding="utf-8"), re.M))

    def covered(path: str) -> bool:
        return any(path == doc or path.startswith(f"{doc}.") for doc in documented)

    def leaves(node: Any, path: str) -> list[str]:
        if isinstance(node, dict) and node:
            return [leaf for key, value in node.items() for leaf in leaves(value, f"{path}.{key}" if path else key)]
        return [path]

    assert not [path for path in leaves(values, "") if not covered(path)]


def render(*args: str, chart: Path = CHART) -> list[dict[str, Any]]:
    assert HELM is not None, "the runner of GitHub installs helm; without it the chart went untested"
    done = subprocess.run(  # noqa: S603 - helm on the chart of this repository
        [HELM, "template", "kt", str(chart), "--namespace", "wlo", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
    )
    assert done.returncode == 0, done.stderr[-4000:]
    return [doc for doc in yaml.safe_load_all(done.stdout) if doc]


def of_kind(docs: list[dict[str, Any]], kind: str) -> list[dict[str, Any]]:
    return [doc for doc in docs if doc["kind"] == kind]


def component(doc: dict[str, Any]) -> str:
    return str(doc["metadata"]["labels"]["app.kubernetes.io/component"])


def pod_template(doc: dict[str, Any]) -> dict[str, Any]:
    spec = doc["spec"]["jobTemplate"]["spec"] if doc["kind"] == "CronJob" else doc["spec"]
    return dict(spec["template"])


def pod_spec(doc: dict[str, Any]) -> dict[str, Any]:
    return dict(pod_template(doc)["spec"])


def api_of(docs: list[dict[str, Any]]) -> dict[str, Any]:
    [api] = [doc for doc in of_kind(docs, "Deployment") if component(doc) == "api"]
    return api


def api_env(docs: list[dict[str, Any]]) -> dict[str, str]:
    [config] = [doc for doc in of_kind(docs, "ConfigMap") if doc["metadata"]["name"] == f"{NAME}-api-env"]
    return dict(config["data"])


@needs_helm
def test_without_values_only_what_every_cluster_has_is_rendered() -> None:
    """IT, chapter 3: ingress, NetworkPolicy, monitoring and autoscaling stay off, even where the cluster knows the
    Prometheus Operator; no secret is needed."""
    docs = render(*MONITORING)

    assert {doc["kind"] for doc in docs} == {
        "ConfigMap",
        "PersistentVolumeClaim",
        "Service",
        "Deployment",
        "CronJob",
        "Job",
    }
    assert [doc["metadata"]["name"] for doc in of_kind(docs, "Service")] == [NAME]
    assert all("secretRef" not in source for source in pod_spec(api_of(docs))["containers"][0]["envFrom"])


@needs_helm
def test_the_api_serves_on_8000_and_answers_its_probes_on_9000() -> None:
    api = api_of(render())
    spec = pod_spec(api)
    [container] = spec["containers"]

    assert api["metadata"]["name"] == NAME
    assert container["image"] == "ghcr.io/janschachtschabel/compendius-textgenerator-sc26:" + str(
        yaml.safe_load((CHART / "Chart.yaml").read_text(encoding="utf-8"))["appVersion"]
    )
    assert container["imagePullPolicy"] == "Always"
    assert {port["name"]: port["containerPort"] for port in container["ports"]} == {"api": 8000, "management": 9000}
    probes = [container[name]["httpGet"] for name in ("startupProbe", "readinessProbe", "livenessProbe")]
    assert [(probe["path"], probe["port"]) for probe in probes] == [
        ("/health", "management"),
        ("/ready", "management"),
        ("/health", "management"),
    ]
    assert container["startupProbe"]["failureThreshold"] == 120
    assert spec["enableServiceLinks"] is False
    assert spec["terminationGracePeriodSeconds"] == 630
    assert spec["securityContext"]["runAsUser"] == 10001 and spec["securityContext"]["runAsNonRoot"] is True
    assert container["securityContext"]["readOnlyRootFilesystem"] is True
    assert container["securityContext"]["capabilities"] == {"drop": ["ALL"]}
    mounts = {mount["name"]: mount for mount in container["volumeMounts"]}
    assert mounts["zim"]["readOnly"] is True and mounts["state"]["readOnly"] is True  # only the updaters write (D113)
    assert "checksum/configmap-env" in pod_template(api)["metadata"]["annotations"]


@needs_helm
def test_a_secret_is_named_only_and_optional() -> None:
    """IT, chapter 3: secrets only by name (config.existingSecret); the API takes its keys as variables."""
    [container] = pod_spec(api_of(render("--set", "config.existingSecret=kompendium-secrets")))["containers"]

    assert {"secretRef": {"name": "kompendium-secrets", "optional": True}} in container["envFrom"]


@needs_helm
def test_a_branch_chart_pulls_the_image_of_its_branch_tag(tmp_path: Path) -> None:
    """IT, chapter 1: the branch chart 0.0.0-<slug> has appVersion <slug>, and image.tag "" falls back to it."""
    assert HELM is not None
    subprocess.run(  # noqa: S603 - helm on the chart of this repository
        [HELM, "package", str(CHART), "--version", "0.0.0-main", "--app-version", "main", "-d", str(tmp_path)],
        capture_output=True,
        check=True,
        timeout=120,
    )
    docs = render(chart=tmp_path / f"{NAME}-0.0.0-main.tgz")
    containers = [
        c for doc in docs if doc["kind"] in {"Deployment", "CronJob", "Job"} for c in pod_spec(doc)["containers"]
    ]

    assert {container["image"].rsplit(":", 1)[1] for container in containers} == {"main"}
    assert {container["imagePullPolicy"] for container in containers} == {"Always"}


@needs_helm
def test_the_service_is_a_cluster_ip_and_the_ingress_reaches_only_the_api_port() -> None:
    docs = render("--values", str(ALL_ON))
    [ingress] = of_kind(docs, "Ingress")
    [service] = of_kind(docs, "Service")
    ports = {port["name"]: (port["port"], port["targetPort"]) for port in service["spec"]["ports"]}
    backends = [path["backend"]["service"] for rule in ingress["spec"]["rules"] for path in rule["http"]["paths"]]

    assert service["spec"]["type"] == "ClusterIP"
    assert service["spec"]["selector"] == {
        "app": NAME,
        "app.kubernetes.io/name": NAME,
        "app.kubernetes.io/component": "api",
    }
    assert ports == {"http-api": (8000, "api"), "http-management": (9000, "management")}
    assert backends and all(backend == {"name": NAME, "port": {"number": 8000}} for backend in backends)
    assert ingress["spec"]["ingressClassName"] == "nginx"
    # and no public path covers an internal one (docs/betrieb.md, Erreichbarkeit)
    internal = ["/health", "/ready", "/metrics", "/api/v2/zim/status", "/api/v2/zim/sync", "/api/v2/lehrplan/harvest"]
    paths = [path["path"].rstrip("/") for path in ingress["spec"]["rules"][0]["http"]["paths"]]
    assert not [(path, hidden) for path in paths for hidden in internal if f"{hidden}/".startswith(f"{path}/")]


@needs_helm
def test_an_ingress_without_host_or_with_istio_needs_no_placeholder() -> None:
    [ingress] = of_kind(render("--set", "ingress.enabled=true"), "Ingress")

    assert "host" not in ingress["spec"]["rules"][0]
    assert not of_kind(render("--set", "ingress.enabled=true", "--set", "global.cluster.istio.enabled=true"), "Ingress")


@needs_helm
def test_the_network_policy_of_the_common_lib_opens_each_port_to_its_own_callers_only() -> None:
    [policy] = of_kind(render("--set", "global.cluster.networkPolicy.enabled=true"), "NetworkPolicy")
    spec = policy["spec"]

    assert spec["policyTypes"] == ["Ingress"]
    assert spec["podSelector"]["matchLabels"] == {"app": NAME, "app.kubernetes.io/name": NAME}
    assert [(rule["ports"], rule["from"]) for rule in spec["ingress"]] == [
        (
            [{"protocol": "TCP", "port": "api"}],
            [{"podSelector": {"matchLabels": {"app.kubernetes.io/name": "bildungs-api"}}}],
        ),
        (
            [{"protocol": "TCP", "port": "management"}],
            [{"namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "cattle-monitoring-system"}}}],
        ),
    ]
    # with an ingress the controller may call the API too; networkPolicy.enabled overrides the global switch
    [policy] = of_kind(render("--set", "networkPolicy.enabled=true", "--set", "ingress.enabled=true"), "NetworkPolicy")
    assert len(policy["spec"]["ingress"][0]["from"]) == 2
    assert not of_kind(
        render("--set", "global.cluster.networkPolicy.enabled=true", "--set", "networkPolicy.enabled=false"),
        "NetworkPolicy",
    )


@needs_helm
def test_updater_pods_carry_no_app_label_and_delete_pod_meets_only_the_api() -> None:
    """IT, chapter 5: pods of jobs carry app.kubernetes.io/name, not app, else they would be service endpoints and
    fall under the API's NetworkPolicy. Chapter 7: delete-pod's pattern ^<name>-<hash>-<id>$ meets only the API."""
    docs = [*render(), *render("--set", "updaters.mode=deployment")]
    updaters = [doc for doc in docs if doc["kind"] in {"CronJob", "Job", "Deployment"} and component(doc) != "api"]
    pattern = re.compile(rf"^{NAME}-[0-9a-f]+-[0-9a-z]+$")

    assert updaters
    for doc in updaters:
        labels = pod_template(doc)["metadata"]["labels"]
        assert "app" not in labels and labels["app.kubernetes.io/name"] == NAME, doc["metadata"]["name"]
        assert "app" not in doc["metadata"]["labels"], doc["metadata"]["name"]
        assert pod_template(doc)["metadata"]["annotations"]["sidecar.istio.io/inject"] == "false"
        # a pod of a Deployment is <name>-<pod-template-hash>-<id>, of a Job <name>-<id>
        assert not pattern.match(f"{doc['metadata']['name']}-7d9f8c6b54-x2k9q")
        assert not pattern.match(f"{doc['metadata']['name']}-29412345-x2k9q")
    assert pattern.match(f"{NAME}-7d9f8c6b54-x2k9q")


@needs_helm
def test_the_updaters_run_once_a_night_staggered_or_loop_as_before() -> None:
    docs = render()
    cronjobs = {component(doc): doc for doc in of_kind(docs, "CronJob")}
    deployments = {component(doc): doc for doc in of_kind(render("--set", "updaters.mode=deployment"), "Deployment")}

    assert {name: doc["spec"]["schedule"] for name, doc in cronjobs.items()} == {
        "gnd-updater": "15 1 * * *",
        "wikidata-updater": "15 2 * * *",
        "lehrplan-updater": "15 3 * * 0",
        "zim-updater": "15 4 * * 0",
    }
    for name, doc in cronjobs.items():
        assert doc["metadata"]["name"] == f"{NAME}-{name}"
        assert doc["spec"]["concurrencyPolicy"] == "Forbid" and doc["spec"]["timeZone"] == "Europe/Berlin"
        assert pod_spec(doc)["containers"][0]["command"] == UPDATERS[name]  # once, without --loop
        assert pod_spec(doc)["restartPolicy"] == "Never"
        assert pod_spec(doc)["containers"][0]["imagePullPolicy"] == "Always"
    # the first run comes at the installation, not at the first night
    assert {component(doc) for doc in of_kind(docs, "Job")} == set(UPDATERS)
    for name, command in UPDATERS.items():
        deployment = deployments[name]
        assert deployment["spec"]["replicas"] == 1 and deployment["spec"]["strategy"] == {"type": "Recreate"}
        assert pod_spec(deployment)["containers"][0]["command"] == [*command, "--loop"]
    assert not of_kind(render("--set", "updaters.mode=deployment"), "CronJob")


def alerts_of(docs: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    [rule] = of_kind(docs, "PrometheusRule")
    return {rule["alert"]: rule for group in rule["spec"]["groups"] for rule in group["rules"]}


@needs_helm
def test_in_cronjob_mode_the_rules_leave_out_the_signs_of_life_of_a_loop() -> None:
    """A CronJob writes no sign of life between its runs: the *Silent alerts would fire for good."""
    on = ("--set", "global.metrics.rules.enabled=true", *MONITORING)
    source = yaml.safe_load((ROOT / "monitoring" / "alerts.yml").read_text(encoding="utf-8"))
    every = {rule["alert"] for group in source["groups"] for rule in group["rules"]}
    silent = {name for name in every if name.endswith("Silent")}

    assert len(silent) == 4
    assert set(alerts_of(render(*on, "--set", "updaters.mode=deployment"))) == every
    assert set(alerts_of(render(*on))) == (every - silent) | {"KompendiumUpdaterRunFailed"}
    assert alerts_of(render(*on))["KompendiumUpdaterRunFailed"]["for"] == "9h"


@needs_helm
def test_each_rule_can_be_switched_off_delayed_and_labelled() -> None:
    """IT, chapter 6: config.metrics.rules.<rule> with enabled, for and labels."""
    alerts = alerts_of(render("--values", str(ALL_ON), *MONITORING))

    assert "KompendiumNotReady" not in alerts
    assert alerts["KompendiumSlowCompendia"]["for"] == "30m"
    assert alerts["KompendiumSlowCompendia"]["labels"]["severity"] == "info"
    assert alerts["KompendiumDown"]["labels"] == {"severity": "critical"}


@needs_helm
def test_monitoring_renders_only_where_the_cluster_knows_the_prometheus_operator() -> None:
    switched_on = ("--set", "global.metrics.rules.enabled=true", "--set", "global.metrics.servicemonitor.enabled=true")

    assert not [doc for doc in render(*switched_on) if doc["kind"] in {"ServiceMonitor", "PrometheusRule"}]
    assert {doc["kind"] for doc in render(*switched_on, *MONITORING)} >= {"ServiceMonitor", "PrometheusRule"}


@needs_helm
def test_the_service_monitor_scrapes_the_management_port_as_the_job_the_rules_ask_for() -> None:
    [monitor] = of_kind(render("--values", str(ALL_ON), *MONITORING), "ServiceMonitor")
    [endpoint] = monitor["spec"]["endpoints"]

    assert endpoint["port"] == "http-management" and endpoint["path"] == "/metrics"
    assert endpoint["interval"] == "60s" and endpoint["scrapeTimeout"] == "60s"
    assert {"targetLabel": "job", "replacement": "kompendium"} in endpoint["relabelings"]
    assert endpoint["authorization"]["credentials"] == {"name": "kompendium-secrets", "key": "METRICS_TOKEN"}
    # without a secret the scrape goes without a token, and nothing fails
    [monitor] = of_kind(render("--set", "global.metrics.servicemonitor.enabled=true", *MONITORING), "ServiceMonitor")
    assert "authorization" not in monitor["spec"]["endpoints"][0]


@needs_helm
def test_the_volumes_follow_the_cluster_storage_unless_the_chart_says_otherwise() -> None:
    claims = {
        doc["metadata"]["name"]: doc["spec"]
        for doc in of_kind(render("--values", str(ALL_ON)), "PersistentVolumeClaim")
    }

    assert claims[f"{NAME}-zim"]["storageClassName"] == "cephfs"  # global.cluster.storage.data.spec
    assert claims[f"{NAME}-state"]["storageClassName"] == ""  # persistence.state.storageClass "-"
    assert claims[f"{NAME}-zim"]["resources"] == {"requests": {"storage": "60Gi"}}


@needs_helm
def test_a_collector_of_spans_gets_its_endpoint() -> None:
    """D115: spans leave the service only to config.tracing.otlpEndpoint."""
    env = api_env(render())
    assert env["OTEL_SERVICE_NAME"] == NAME and "OTEL_EXPORTER_OTLP_ENDPOINT" not in env

    env = api_env(render("--set", "config.tracing.otlpEndpoint=http://jaeger-collector.observability:4318"))
    assert env["OTEL_EXPORTER_OTLP_ENDPOINT"] == "http://jaeger-collector.observability:4318"


@needs_helm
def test_behind_the_b_api_the_api_passes_the_delegation_token_and_holds_no_key_of_its_own() -> None:
    """D117: the chart runs behind the b-api's proxy, so the API takes the delegation token and is given no
    B_API_KEY; the b-api sits in the same namespace (IT, open point 3)."""
    docs = render()
    env = api_env(docs)

    assert env["B_API_KEY_SOURCE"] == "delegation"
    assert env["B_API_BASE_URL"] == "http://bildungs-api:8080"
    assert env["PUBLIC_PORT"] == "8000" and env["INTERNAL_PORT"] == "9000"
    assert not [doc for doc in of_kind(docs, "ConfigMap") if "B_API_KEY" in doc["data"]]
