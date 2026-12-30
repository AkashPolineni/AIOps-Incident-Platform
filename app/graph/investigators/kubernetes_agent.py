"""Kubernetes Investigator — real pod status via kubeconfig, degrades gracefully with no cluster."""
from __future__ import annotations

from app.config import settings
from app.graph.state import IncidentState


def get_pod_statuses(namespace: str, service: str) -> list[str]:
    from kubernetes import client, config

    try:
        config.load_kube_config()
    except Exception:
        try:
            config.load_incluster_config()
        except Exception as e:
            raise RuntimeError(f"No reachable Kubernetes cluster configured: {e}") from e

    v1 = client.CoreV1Api()
    try:
        pods = v1.list_namespaced_pod(namespace=namespace, _request_timeout=15)
    except Exception as e:
        # Config loaded fine, but the actual API call failed — e.g. the
        # cluster's API server isn't reachable from this container. This
        # was the actual bug: this call used to be unprotected, so a
        # connection failure here crashed the whole graph instead of
        # degrading gracefully like every other investigator.
        raise RuntimeError(f"Kubernetes API unreachable: {e}") from e

    matches = []
    for pod in pods.items:
        if service and service not in pod.metadata.name:
            continue
        restarts = sum(cs.restart_count for cs in (pod.status.container_statuses or []))
        matches.append(f"{pod.metadata.name}: phase={pod.status.phase}, restarts={restarts}")
    return matches


def kubernetes_agent(state: IncidentState) -> dict:
    service = state["service"]
    if service in ("", "unknown"):
        # An empty name would match every pod and "unknown" would match none.
        return {
            "findings": [
                {
                    "agent": "kubernetes",
                    "summary": "",
                    "raw_data": "",
                    "error": "No service name could be extracted from the report, so pods were not checked.",
                }
            ]
        }
    try:
        pods = get_pod_statuses(settings.k8s_namespace, service)
    except RuntimeError as e:
        return {"findings": [{"agent": "kubernetes", "summary": "", "raw_data": "", "error": str(e)}]}

    if not pods:
        summary = f"No pods matching '{service}' found in namespace '{settings.k8s_namespace}'."
    else:
        unhealthy = [p for p in pods if "Running" not in p or "restarts=0" not in p]
        summary = (
            f"{len(pods)} matching pod(s); {len(unhealthy)} show non-Running phase or restarts."
            if unhealthy
            else f"{len(pods)} matching pod(s), all Running with no restarts."
        )

    return {"findings": [{"agent": "kubernetes", "summary": summary, "raw_data": "\n".join(pods), "error": None}]}
