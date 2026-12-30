# A Multi-Agent AIOps Platform for Automated Incident Investigation

Multi-agent incident investigation. An engineer describes what's wrong in plain language; a FastAPI endpoint queues the investigation to a background worker; a LangGraph orchestrator dispatches four specialized agents in parallel against real logs (Loki), real metrics (Prometheus), real deployment history (git), and real infrastructure state (Kubernetes); the result is persisted to PostgreSQL and served by the API.

> **The Next.js frontend is not in this repository yet.** `frontend/` is a git link to a commit that was never published here, so GitHub shows an empty folder. The backend runs without it.

Diagnostic and read-only by design. See Future Scope for what a remediation-execution phase would require.

## Architecture

```
Next.js frontend (localhost:3001, source not in this repo yet)
        │
        ▼
FastAPI (localhost:8000) ──▶ PostgreSQL (incident records)
        │
        ▼
   Redis / RQ queue
        │
        ▼
   RQ Worker ──▶ LangGraph
                    │
              Orchestrator (extracts service, time window, severity)
                    │
        ┌───────────┼───────────┬────────────┐
        ▼           ▼           ▼            ▼
   Log Agent   Metrics Agent  Git Agent  Kubernetes Agent
        │           │
        ▼           ▼
      Loki      Prometheus
        │           │
        └─────┬─────┘
              ▼
        Root Cause Analyzer
              ▼
        Recommendation Agent
              ▼
        Incident Report (persisted to Postgres)

Grafana (localhost:3000) ──▶ reads Prometheus + Loki for dashboards
```

## Why the API investigates itself

Rather than requiring a second "target service" to monitor, the FastAPI backend instruments and investigates *itself*: it exposes real Prometheus metrics (`prometheus-fastapi-instrumentator`) and pushes real structured logs to Loki (`python-logging-loki`), and the Log/Metrics Investigators query those same real systems back. This is a legitimate, common observability pattern, and it means the whole pipeline works out of the box instead of requiring a second fake service just to have something to investigate.

**What that means for a report about another service.** Only the Kubernetes Investigator filters by the service named in the report:

| Investigator | What it actually looks at | Filtered by the reported service? |
|---|---|---|
| Log | Loki lines labelled `application="aiops-api"` | No |
| Metrics | Prometheus series with `job="aiops-api"` | No |
| Git | Commits in the one repository at `GIT_REPO_PATH` | No |
| Kubernetes | Pods in one namespace whose name contains the service name | Yes |

So for "checkout-service is throwing errors", the first three report on this platform, not on checkout-service. Each finding says so in its text, and the root cause prompt says not to treat it as evidence about that service. Investigating other services would need their logs and metrics in Loki and Prometheus, plus a mapping from service name to labels and repository. That is not implemented.

## Why async via Redis/RQ, not a direct API call

A full investigation involves three LLM calls plus four tool queries, which is too slow for a request. `POST /incidents` returns immediately with a `queued` incident and an ID; the actual work happens in a separate worker process pulling jobs off a Redis queue. Clients poll `GET /incidents/{id}` until the status flips to `done` or `failed`.

A failed investigation is retried twice (after 10 and 60 seconds); the incident goes back to `queued` in between, with the last error visible. If the job's process is killed, or Redis is down when the incident is created, the incident is marked as well instead of staying `queued` or `running` forever. If the whole worker container dies mid-job, the row stays `running` until RQ notices the abandoned job, and it is not marked failed if no retries are left.

## Why LangGraph specifically

Incident response needs explicit, auditable control flow more than free-form multi-agent conversation. LangGraph models this as a graph with defined transitions rather than agents negotiating with each other — which matters once this grows into taking real actions (see Future Scope): you want to know exactly which paths execution can take, and to be able to insert a human-approval gate at a specific point.

## Design decisions worth knowing about

**A failed investigator is a data gap, not evidence.** If Loki or the Kubernetes API is unreachable, the root cause prompt only says that source is "not available". The raw error ("connection refused") describes our own tooling, so it goes into the report for humans and never into the prompt. An earlier version passed it to the model, which then blamed the service under investigation with high confidence.

**Confidence is capped in code.** One failed investigator limits confidence to medium, two or more to low, whatever the model says. If all four fail, the model is not asked for a root cause at all.

**The root cause has a category from a fixed list** (`app/graph/root_cause.py`). Free text can't be scored; a category can, which is what the evaluation uses.

**The report step is not an LLM call.** By the time the Incident Report node runs, every fact it needs already exists in state. Templating it deterministically means the final document can't drop, paraphrase, or hallucinate a finding.

**Same container image for API and worker.** They run identical code, started with a different command (`uvicorn app.main:app` vs `python worker.py`).

## Running it

Requires Docker Desktop. This starts the backend only; the `frontend` service is behind a compose profile until its source is in the repository.

```bash
git clone <your-repo-url>
cd aiops-incident-platform
docker compose up -d --build
docker compose exec ollama ollama pull llama3.1
```

- API docs: `http://localhost:8000/docs`
- Grafana: `http://localhost:3000` (anonymous access enabled, Prometheus + Loki pre-provisioned)
- Prometheus: `http://localhost:9090`

Submit an incident:
```bash
curl -X POST http://localhost:8000/api/v1/incidents \
  -H "Content-Type: application/json" \
  -d '{"engineer_report": "checkout-service is throwing errors"}'
```

Generate some real traffic, so the Metrics Investigator has a request rate to read:
```bash
for i in {1..20}; do curl -s http://localhost:8000/api/v1/health > /dev/null; done
```

### Security

There is no authentication. Compose therefore publishes every port on `127.0.0.1` only. Before exposing this anywhere, add authentication to the API, turn off Grafana's anonymous admin access and change the Postgres password. Browser access is limited to the origins in `CORS_ORIGINS` (comma-separated, default `http://localhost:3001`).

### Kubernetes Investigator

Works against any cluster your kubeconfig points at. **Known limitation:** a `kind`/`minikube` cluster's API server binds to your host machine's `localhost`, which is not the same network namespace as the `worker` container — so even with a kubeconfig mounted in, the investigator will report the cluster as unreachable unless the kubeconfig is rewritten to use `host.docker.internal` instead of `127.0.0.1`. With no reachable cluster, the investigator degrades gracefully and reports that explicitly rather than crashing.

## Frontend

Built with Next.js 16 (App Router) + TypeScript + Tailwind v4, but **the source is not in this repository yet** (see the top). Once it is, these commands apply:

```bash
docker compose --profile frontend up -d --build

# or, for development. Port 3000 is taken by Grafana.
cd frontend
npm install
npm run dev -- -p 3001
```

## Testing

```bash
pip install -r requirements-dev.txt
ruff check .
python -m pytest -v
```

The tests need no live service: tool queries and the LLM are mocked, and SQLite stands in for Postgres. CI runs both commands on every pull request and on pushes to `main`.

## Evaluation

`evals/scenarios.json` holds 12 hand-written incidents, two per root-cause category, each with fixture findings and the expected category. Some include failed investigators. One command runs them through the real graph with a real Ollama model:

```bash
docker compose exec worker python -m evals.run_evals --repeat 3

# or outside Docker
OLLAMA_BASE_URL=http://localhost:11434 python -m evals.run_evals --model llama3.1 --repeat 3
```

It reports root-cause accuracy, how often the answer was wrong with high confidence, and wall-clock time per investigation. A reply without valid JSON or a listed category counts as wrong. Results are saved in `evals/results/` (not committed). **No results have been published yet.**

What the numbers would and would not show:

- The scenarios are few and synthetic, so they catch regressions and compare models or prompts. They do not predict accuracy on real incidents.
- The fixtures contain evidence about the reported service. The live Log, Metrics and Git Investigators can't provide that for other services (see above), so this measures the reasoning step, not the whole product.
- Time covers the LLM calls and the graph. Tool queries are fixtures and take no time.

`--fake-llm` replaces the model with one constant answer. It only tests the harness, its output is labelled as such, and its numbers mean nothing.

### Measuring time saved

This repository does not contain a measurement of time saved, and the harness alone can't produce one, because it has no human baseline. A fair comparison would be:

1. Pick incidents whose cause is known, and give both sides the same information. Use live tools or a reproduced fault, not the fixtures, so that gathering evidence counts.
2. Time several engineers finding the cause by hand, from reading the report to writing down a cause.
3. Time the same incidents with the tool, from submission until an engineer has read the report *and confirmed or rejected it*. The tool's own runtime is not the full cost.
4. Nobody does the same incident twice. Swap which half each person does with the tool, so that neither learning nor skill favours one side.
5. Count wrong conclusions on both sides. A faster wrong answer is not time saved.
6. Report the number of people and incidents, the median and the spread, not only an average.

## Known limitations

**Most findings describe this platform, not the reported service.** See the table under "Why the API investigates itself". The confidence cap counts failed investigators, not findings that are out of scope, so a report on another service can still get more confidence than its evidence deserves.

**Raw findings can still mislead the model.** Log lines, commit messages and the engineer's report go into the prompt as they are, including any text in them that looks like an instruction.

**Restarted pods are judged by lifetime restart count**, so an old restart looks the same as one during the incident.

**BM25/RRF-style multi-source correlation isn't used here** — with only 4 structured findings, a single synthesis prompt handles it, but this is worth revisiting if investigator count grows.

## Future scope

This system currently stops at recommendation — a human reads the report and decides what to do. The natural next phase is letting agents propose and, with approval, execute fixes:

- Suggested rollback (auto-detected from the Git Investigator's findings)
- Generated Kubernetes patch (scaling, restart, config change)
- Auto-drafted GitHub issue for follow-up
- Auto-posted Slack incident summary
- Long-term prevention recommendations tracked as backlog items

None of this is implemented. Building it properly means an explicit human-approval gate before any mutating action executes — LangGraph supports pausing a graph at a node and resuming only after human approval — plus scoped, least-privilege credentials for whichever agent is allowed to touch Kubernetes or git. This is a deliberate scope boundary: proving the diagnosis pipeline is reliable comes before giving any agent write access to production.

OpenTelemetry tracing is wired in with a console exporter as a starting point; swapping in a real trace backend (Jaeger/Tempo) is a small, contained next step.

## License

MIT
