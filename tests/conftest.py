import os

# The console span exporter writes to stdout after pytest has closed it.
os.environ.setdefault("OTEL_ENABLED", "false")
