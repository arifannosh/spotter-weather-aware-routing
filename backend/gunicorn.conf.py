"""Gunicorn settings for production (Render runs: gunicorn config.wsgi:application -c gunicorn.conf.py).

Everything can be changed with an environment variable; the defaults suit a small single-instance service.
"""

import os

bind = f"0.0.0.0:{os.environ.get('PORT', '10000')}"  # Render sets PORT; 10000 is its documented default

# One process with several threads, on purpose. The forecast cache lives in process memory, so more than one
# worker would each keep its own copy and call Open-Meteo for the same places again. The work is waiting on
# other services, which threads handle well. Raise WEB_CONCURRENCY only after moving the cache somewhere shared.
worker_class = "gthread"
workers = int(os.environ.get("WEB_CONCURRENCY", "1"))
threads = int(os.environ.get("GUNICORN_THREADS", "4"))

# A trip plan calls a routing provider and a weather service in turn. OpenRouteService alone can take 10 to 15
# seconds for a short trip with alternatives, so the default 30 second limit is too tight.
timeout = int(os.environ.get("GUNICORN_TIMEOUT", "90"))
graceful_timeout = 30

# Logs go to the console, where the platform collects them. The access log line has the method and path only:
# %(r)s would add the query string, which this service never needs in a log.
accesslog = "-"
errorlog = "-"
access_log_format = '%(h)s "%(m)s %(U)s" %(s)s %(b)s %(M)sms'
