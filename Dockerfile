# Same image serves both the API and the worker — they run the identical
# codebase, just started with a different command (see docker-compose.yml).
FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

# The repo is bind-mounted and owned by the host user; without this git refuses
# to read it ("dubious ownership") and the Git Investigator always fails.
RUN git config --system --add safe.directory /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
