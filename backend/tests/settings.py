"""Settings used by pytest (``DJANGO_SETTINGS_MODULE`` in ``pytest.ini``).

``config.settings`` reads the environment at import time, so the variables below must be
set *before* it is imported. This makes the suite hermetic: it passes on a fresh clone with
no ``.env`` file, and a developer's local ``.env`` cannot change test behaviour.
"""

import os

# ``setdefault`` keeps a value a CI system may already provide; the rest are forced.
os.environ.setdefault("DJANGO_SECRET_KEY", "test-only-secret-key-not-for-production")
os.environ["DJANGO_DEBUG"] = "false"
# A developer's backend/.env may select OpenRouteService; tests must never reach the network or depend on it.
os.environ["ROUTING_PROVIDER"] = "google"
os.environ["OPENROUTESERVICE_API_KEY"] = ""

from config.settings import *  # noqa: E402,F401,F403  (intentional: reuse the real settings)
