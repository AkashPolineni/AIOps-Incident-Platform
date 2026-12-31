# Use cases

Three worked incidents you can run on your own machine, with no Docker, database, Redis, Loki, Prometheus, Kubernetes or model.

## What is real and what is replaced

| Part | In these examples |
|---|---|
| LangGraph graph, the investigators' summaries and error handling, root cause prompt, confidence cap, report | The project's code |
| Replies from Loki, Prometheus, git and Kubernetes | **Stub:** invented data in `examples/synthetic_tools/`. The code that runs `git log` and calls the Kubernetes API is skipped |
| The LLM | **Stub:** replies scripted in advance, in the same files |
| FastAPI, the RQ worker, Redis, PostgreSQL | Not used: the script calls the graph directly |

The root cause and next steps below were **not** produced by a model, and neither were the service, time window and severity read from each report. These examples show what the code does with a given set of findings and a given model reply. They say nothing about how good a model's answers are.

## Setup

From the repository root, with Python 3.11:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

List the examples:

```bash
python -m examples.run_use_cases
```

```text
db_connections_exhausted
slow_after_deploy
vague_report_logs_down
```

The output below was copied from real runs. The `Generated` time will differ on your machine.

## 1. Slow after a bad deploy

**Situation.** The API has been slow for about 15 minutes. A recent commit removed the limit on the list endpoint, the logs show slow queries, and there is no reachable Kubernetes cluster.

**Inputs:** [`incidents/slow_after_deploy.json`](../examples/incidents/slow_after_deploy.json), [`synthetic_tools/slow_after_deploy.json`](../examples/synthetic_tools/slow_after_deploy.json)

```bash
python -m examples.run_use_cases slow_after_deploy
```

```text
SYNTHETIC EXAMPLE: tool data is invented. The model is a stub: its root cause and next steps were scripted in advance.

# Incident Report

**Generated:** 2026-12-31 15:25
**Reported by engineer:** "SYNTHETIC EXAMPLE: aiops-api has been slow to respond for about 15 minutes. No customer impact so far."
**Service:** aiops-api
**Severity:** low
**Time window investigated:** last 15 minutes

## Findings

**Log Investigator** — 3 error/warning log line(s) in the last 15 minutes.

**Metrics Investigator** — Elevated latency: 3.20s avg.

**Git Investigator** — 1 commit(s) in the last 15 minutes — worth checking as a possible cause.

**Kubernetes Investigator** — could not run: No reachable Kubernetes cluster configured: synthetic outage

## Root Cause Hypothesis

**Category: bad_deployment**
**Confidence: medium**

*Confidence is capped because these investigators could not run: kubernetes.*

The list endpoint became slow right after a commit removed its limit, and the slow-query warnings name the same query. Loading every incident on each request would explain the latency without any 5xx errors.

## Recommended Next Steps

1. Review commit c0ffee1 and consider reverting it.
2. Check how many rows the incidents table holds.
3. Restore the limit or add pagination, then compare latency.

---
*This report is diagnostic only. No remediation actions were taken automatically.*
```

**What to notice.** The stub model answers `high`, but the report says `medium`. One investigator could not run, and the code caps confidence whatever the model says.

## 2. Database connections exhausted

**Situation.** The API returns 500 errors and times out. The logs show a full connection pool, and there is no recent commit or pod restart.

**Inputs:** [`incidents/db_connections_exhausted.json`](../examples/incidents/db_connections_exhausted.json), [`synthetic_tools/db_connections_exhausted.json`](../examples/synthetic_tools/db_connections_exhausted.json)

```bash
python -m examples.run_use_cases db_connections_exhausted
```

```text
SYNTHETIC EXAMPLE: tool data is invented. The model is a stub: its root cause and next steps were scripted in advance.

# Incident Report

**Generated:** 2026-12-31 15:25
**Reported by engineer:** "SYNTHETIC EXAMPLE: aiops-api has been returning 500 errors and timing out for the last 30 minutes. Users are affected."
**Service:** aiops-api
**Severity:** high
**Time window investigated:** last 30 minutes

## Findings

**Log Investigator** — 3 error/warning log line(s) in the last 30 minutes.

**Metrics Investigator** — 5xx error rate: 0.400/sec; Elevated latency: 8.50s avg.

**Git Investigator** — No commits in the last 30 minutes in the configured repository.

**Kubernetes Investigator** — 1 matching pod(s), all Running with no restarts.

## Root Cause Hypothesis

**Category: resource_exhaustion**
**Confidence: high**

The API has run out of database connections: the logs show the connection pool limit and Postgres refusing new clients. That fits the 5xx errors and the high latency, with no recent commit and no pod restarts.

## Recommended Next Steps

1. Check pg_stat_activity to see who holds the connections.
2. Look for sessions that are opened and never closed.
3. Compare the pool size and max_connections with the number of API and worker processes.

---
*This report is diagnostic only. No remediation actions were taken automatically.*
```

All four investigators ran, so the code leaves the stub's `high` as it is.

The report shows only a summary line per investigator. To see the evidence a model would be given, print the root cause prompt:

```bash
python -m examples.run_use_cases db_connections_exhausted --show-prompt
```

```text
SYNTHETIC EXAMPLE: tool data is invented. The model is a stub: its root cause and next steps were scripted in advance.

You are a senior SRE synthesizing an incident investigation.

Engineer's report: "SYNTHETIC EXAMPLE: aiops-api has been returning 500 errors and timing out for the last 30 minutes. Users are affected."
Affected service: aiops-api
Severity: high

Investigator findings:
[LOG] 3 error/warning log line(s) in the last 30 minutes.
ERROR QueuePool limit of size 5 overflow 10 reached, connection timed out
ERROR could not open a database session for GET /api/v1/incidents
ERROR FATAL: sorry, too many clients already

[METRICS] 5xx error rate: 0.400/sec; Elevated latency: 8.50s avg.
{'error_rate_per_sec': 0.4, 'request_rate_per_sec': 3.1, 'avg_latency_seconds': 8.5}

[GIT] No commits in the last 30 minutes in the configured repository.


[KUBERNETES] 1 matching pod(s), all Running with no restarts.
aiops-api-7c9d-x1: phase=Running, restarts=0

Sources that were not available:
none

An unavailable source is a gap in our own data. It says nothing about the affected service: do not treat it as a symptom or a cause, and do not assume that area is healthy. If a finding states a scope that does not cover the affected service, do not treat it as evidence about that service.

Based only on the above, respond with ONLY valid JSON, no markdown fences:
{"root_cause": "<your best hypothesis, 2-3 sentences>", "category": "<one of: bad_deployment, resource_exhaustion, dependency_failure, configuration_error, traffic_spike, insufficient_evidence>", "confidence": "<high|medium|low>"}
Use "insufficient_evidence" when the findings do not point to a cause.
```

## 3. Vague report and missing evidence

**Situation.** "Pages will not load", with no service named, and Loki is down.

**Inputs:** [`incidents/vague_report_logs_down.json`](../examples/incidents/vague_report_logs_down.json), [`synthetic_tools/vague_report_logs_down.json`](../examples/synthetic_tools/vague_report_logs_down.json)

```bash
python -m examples.run_use_cases vague_report_logs_down
```

```text
SYNTHETIC EXAMPLE: tool data is invented. The model is a stub: its root cause and next steps were scripted in advance.

# Incident Report

**Generated:** 2026-12-31 15:25
**Reported by engineer:** "SYNTHETIC EXAMPLE: something is wrong, users say pages will not load."
**Service:** unknown
**Severity:** medium
**Time window investigated:** last 30 minutes

## Findings

**Log Investigator** — could not run: Could not query Loki: synthetic outage: connection refused

**Metrics Investigator** — No error rate or latency anomalies in the last 30 minutes. Scope: this covers metrics from aiops-api only and was not filtered by 'unknown'.

**Git Investigator** — 1 commit(s) in the last 30 minutes — worth checking as a possible cause. Scope: this covers the configured repository (GIT_REPO_PATH) only and was not filtered by 'unknown'.

**Kubernetes Investigator** — could not run: No service name could be extracted from the report, so pods were not checked.

## Root Cause Hypothesis

**Category: bad_deployment**
**Confidence: low**

*Confidence is capped because these investigators could not run: kubernetes, log.*

A recent deployment broke page loading.

## Recommended Next Steps

1. Ask the reporter which page and which service.
2. Bring Loki back, then submit the report again.
3. Do not roll anything back on this evidence alone.

---
*This report is diagnostic only. No remediation actions were taken automatically.*
```

**What to notice.**

- The stub model is deliberately overconfident: it blames a deployment with `high` confidence, although the only commit is a README update. Two investigators could not run, so the code lowers this to `low`.
- The cap changes the confidence only. The category and the wrong explanation stay in the report, so a person still has to read the findings.
- The cap counts investigators that failed. It does not judge the evidence from the ones that ran.
- With no service name, the metrics and git findings describe this platform only, and each one says so. The Kubernetes check is skipped.

## Using a real model (not tested)

`--live-model` replaces the stub model with the configured Ollama model. The tool data stays synthetic. This path has not been run against a real model, so no output is shown.

```bash
ollama pull llama3.1
OLLAMA_BASE_URL=http://localhost:11434 python -m examples.run_use_cases slow_after_deploy --live-model
```

## Keeping this page correct

`tests/test_use_cases.py` runs each command that has output shown above and fails if the output changes, ignoring the `Generated` time.
