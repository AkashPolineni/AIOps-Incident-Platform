# # A Multi-Agent AIOps Platform for Automated Incident Investigation

Multi-agent incident investigation. An engineer describes what's wrong in plain language; a FastAPI endpoint queues the investigation to a background worker; a LangGraph orchestrator dispatches four specialized agents in parallel against real logs (Loki), real metrics (Prometheus), real deployment history (git), and real infrastructure state (Kubernetes); the result is persisted to PostgreSQL and shown in a Next.js dashboard.

Diagnostic and read-only by design. See Future Scope for what a remediation-execution phase would require.

## Architecture

```
Next.js frontend (localhost:3001)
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

## Why async via Redis/RQ, not a direct API call

A full investigation involves several LLM calls plus four tool queries — easily 10-30+ seconds. `POST /incidents` returns immediately with a `queued` incident and an ID; the actual work happens in a separate worker process pulling jobs off a Redis queue. The frontend polls `GET /incidents/{id}` until the status flips to `done` or `failed`.

## Why LangGraph specifically

Incident response needs explicit, auditable control flow more than free-form multi-agent conversation. LangGraph models this as a graph with defined transitions rather than agents negotiating with each other — which matters once this grows into taking real actions (see Future Scope): you want to know exactly which paths execution can take, and to be able to insert a human-approval gate at a specific point.

## Design decisions worth knowing about

**Partial investigator failure is meant to be a signal, not silence.** If Loki or the Kubernetes API is unreachable, that's reported as `[COULD NOT RUN]`, not treated as "no errors found." The Root Cause Analyzer's prompt explicitly instructs it to separate "investigated, found nothing" from "couldn't investigate."

**The report step is not an LLM call.** By the time the Incident Report node runs, every fact it needs already exists in state. Templating it deterministically means the final document can't drop, paraphrase, or hallucinate a finding.

**Same container image for API and worker.** They run identical code, started with a different command (`uvicorn app.main:app` vs `python worker.py`).

## Running it

Requires Docker Desktop.

```bash
git clone <your-repo-url>
cd aiops-incident-platform
docker compose up -d --build
docker compose exec ollama ollama pull llama3.1
```

- Frontend: `http://localhost:3001`
- API docs: `http://localhost:8000/docs`
- Grafana: `http://localhost:3000` (anonymous access enabled, Prometheus + Loki pre-provisioned)
- Prometheus: `http://localhost:9090`

Submit an incident from the frontend, or directly:
```bash
curl -X POST http://localhost:8000/api/v1/incidents \
  -H "Content-Type: application/json" \
  -d '{"engineer_report": "checkout-service is throwing errors"}'
```

Generate some real traffic for the investigators to find:
```bash
for i in {1..20}; do curl -s http://localhost:8000/api/v1/health > /dev/null; done
curl http://localhost:8000/api/v1/does-not-exist
```

### Kubernetes Investigator

Works against any cluster your kubeconfig points at. **Known limitation:** a `kind`/`minikube` cluster's API server binds to your host machine's `localhost`, which is not the same network namespace as the `worker` container — so even with a kubeconfig mounted in, the investigator will report the cluster as unreachable unless the kubeconfig is rewritten to use `host.docker.internal` instead of `127.0.0.1`. With no reachable cluster, the investigator degrades gracefully and reports that explicitly rather than crashing.

## Frontend

Built with Next.js 16 (App Router) + TypeScript + Tailwind v4. `app/incidents/[id]/page.tsx` becomes the URL `/incidents/<id>` automatically via file-based routing — no router config needed.

```bash
cd frontend
npm install
cp .env.local.example .env.local
npm run dev
```

## Testing

```bash
pip install -r requirements-dev.txt
python -m pytest tests/test_offline_logic.py -v
```

Covers investigator logic (Prometheus/Loki calls mocked), the `Send`-based fan-out wiring, and FastAPI route registration — all without needing any live service running. CI additionally runs the frontend's lint + build on every push.

## Known limitations

**Investigator tool-failure text can leak into the root cause hypothesis.** The Root Cause Analyzer's prompt instructs it to treat `[COULD NOT RUN]` findings as data gaps, not evidence — but in practice, when an investigator's error message contains service-sounding language (e.g. a Kubernetes connection error mentioning "connection refused"), the model can still misattribute that language to the service under investigation rather than correctly identifying it as our own tooling failing to reach infrastructure. This was observed directly during testing: an unreachable local `kind` cluster produced a "high confidence" root cause blaming a Kubernetes connectivity issue on the service itself, when the actual cause was purely that the investigation tooling couldn't reach the cluster. Tightening this — e.g., explicitly separating tool-failure text from tool-finding text before it reaches the Root Cause prompt, or having a cheap classifier flag "this looks like an infra/tooling failure, not a finding" — is a good next iteration, not yet implemented.

**Verification checks each cited chunk independently** (relevant to the sibling citation-verification project, not directly applicable here, but the same category of caution applies to root-cause synthesis above).

**BM25/RRF-style multi-source correlation isn't used here** — with only 4 structured findings, a single synthesis prompt handles it, but this is worth revisiting if investigator count grows.

## Future scope

This system currently stops at recommendation — a human reads the report and decides what to do. The natural next phase is letting agents propose and, with approval, execute fixes:

- Suggested rollback (auto-detected from the Git Investigator's findings)
- Generated Kubernetes patch (scaling, restart, config change)
- Auto-drafted GitHub issue for follow-up
- Auto-posted Slack incident summary
- Long-term prevention recommendations tracked as backlog items

None of this is implemented. Building it properly means an explicit human-approval gate before any mutating action executes — LangGraph supports pausing a graph at a node and resuming only after human approval — plus scoped, least-privilege credentials for whichever agent is allowed to touch Kubernetes or git. This is a deliberate scope boundary: proving the diagnosis pipeline is reliable (including fixing the root-cause misattribution issue above) comes before giving any agent write access to production.

OpenTelemetry tracing is wired in with a console exporter as a starting point; swapping in a real trace backend (Jaeger/Tempo) is a small, contained next step.

## License

MIT
