"""
The Log, Metrics and Git Investigators can only see this platform's own logs,
metrics and repository. When the report names a different service, say so in the
finding, so neither the model nor a reader mistakes it for data on that service.
"""
from __future__ import annotations

# The `application` label in Loki and the job name in prometheus.yml.
OWN_SERVICE = "aiops-api"
OWN_SERVICE_NAMES = (OWN_SERVICE, "aiops-incident-platform")


def scope_note(service: str, source: str) -> str:
    if service in OWN_SERVICE_NAMES:
        return ""
    return f" Scope: this covers {source} only and was not filtered by '{service}'."
