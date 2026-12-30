"""
All configuration in one place. Every default matches the docker-compose
service names, so this works unmodified inside Docker; override via .env
for local (non-Docker) development.
"""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # ---- Postgres (incident persistence) --------------------------------
    database_url: str = "postgresql+psycopg2://aiops:aiops@postgres:5432/aiops"

    # ---- Redis (job queue) -------------------------------------------------
    redis_url: str = "redis://redis:6379/0"
    incident_queue_name: str = "incidents"

    # ---- Prometheus (real metrics — this API's own request/latency data) ----
    prometheus_url: str = "http://prometheus:9090"

    # ---- Loki (real logs — this API's own structured log stream) --------------
    loki_url: str = "http://loki:3100"
    loki_push_url: str = "http://loki:3100/loki/api/v1/push"

    # ---- Git / Deployment Investigator -----------------------------------------
    git_repo_path: str = "."

    # ---- Kubernetes Investigator -------------------------------------------------
    k8s_namespace: str = "default"

    # ---- LLM (Ollama, free, local) ------------------------------------------------
    ollama_base_url: str = "http://ollama:11434"
    ollama_model: str = "llama3.1"
    ollama_timeout_s: int = 120

    # ---- CORS (comma-separated browser origins) ------------------------------------
    # 3001 is the frontend container. The Next.js dev server defaults to 3000,
    # which Grafana already uses, so run it on 3001 as well.
    cors_origins: str = "http://localhost:3001"

    # ---- OpenTelemetry (stretch goal — console exporter by default) -----------------
    otel_enabled: bool = True
    otel_service_name: str = "aiops-incident-platform"

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")


settings = Settings()
