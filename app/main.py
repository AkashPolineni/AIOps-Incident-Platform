from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from prometheus_fastapi_instrumentator import Instrumentator

from app.api.routes import health, incidents
from app.config import settings
from app.db.session import init_db
from app.graph.investigators.scope import OWN_SERVICE
from app.logging_setup import setup_logging


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging(OWN_SERVICE)
    init_db()
    yield


app = FastAPI(
    title="AIOps Incident Platform",
    description=(
        "Multi-agent incident investigation: LangGraph orchestration across "
        "logs (Loki), metrics (Prometheus), deployments (git), and infrastructure "
        "(Kubernetes), queued through Redis/RQ and persisted to PostgreSQL."
    ),
    lifespan=lifespan,
)

# The Next.js frontend runs on a different origin (localhost:3001) than
# this API (localhost:8000) — without CORS, the browser blocks every fetch
# call from the frontend before it even reaches this server.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router, prefix="/api/v1")
app.include_router(incidents.router, prefix="/api/v1")

# Exposes real request-count/latency/error metrics at GET /metrics for
# Prometheus to scrape — this is also exactly what the Metrics Investigator
# queries back out (see app/graph/investigators/metrics_agent.py).
Instrumentator().instrument(app).expose(app)


if settings.otel_enabled:
    # Stretch goal: basic auto-instrumentation with a console exporter.
    # To send traces to a real UI (Jaeger/Tempo) instead of stdout, install
    # opentelemetry-exporter-otlp-proto-http and swap ConsoleSpanExporter
    # for OTLPSpanExporter(endpoint=...) below.
    from opentelemetry import trace
    from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
    from opentelemetry.sdk.resources import SERVICE_NAME, Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter

    provider = TracerProvider(resource=Resource.create({SERVICE_NAME: settings.otel_service_name}))
    provider.add_span_processor(BatchSpanProcessor(ConsoleSpanExporter()))
    trace.set_tracer_provider(provider)
    FastAPIInstrumentor.instrument_app(app)
