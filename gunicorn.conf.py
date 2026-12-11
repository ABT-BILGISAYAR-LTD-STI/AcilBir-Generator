# Gunicorn configuration for rdgen / AcilBir-Generator
import os

bind = "0.0.0.0:8000"

workers = 4
threads = 4
worker_class = "gthread"

timeout = 120
graceful_timeout = 30
keepalive = 5

max_requests = 1000
max_requests_jitter = 50

preload_app = False

# Path to Django WSGI application
wsgi_app = "rdgen.wsgi.application"

# LOG_FORMAT=json: the gunicorn logs as one JSON object per line too
if os.environ.get("LOG_FORMAT", "").lower() == "json":
    logconfig_dict = {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {"json": {"()": "rdgen.jsonlog.JSONFormatter"}},
        "handlers": {
            "console": {
                "class": "logging.StreamHandler",
                "formatter": "json",
                "stream": "ext://sys.stdout",
            },
        },
        "loggers": {
            "gunicorn.error": {"handlers": ["console"], "level": "INFO", "propagate": False},
            # no access log, as with the text format (the healthcheck would fill it)
            "gunicorn.access": {"handlers": [], "propagate": False},
        },
    }
