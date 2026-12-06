"""Stateless API: no database, sessions or auth. All configuration comes from the environment (.env in dev)."""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR.parent / ".env")

# No SECRET_KEY: nothing here signs data (no sessions, auth or CSRF forms). Add one if that changes.
DEBUG = os.getenv("DJANGO_DEBUG", "false").lower() == "true"
ALLOWED_HOSTS = os.getenv("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")

INSTALLED_APPS = ["planner"]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.middleware.gzip.GZipMiddleware",  # route + heatmap JSON shrinks ~5x
]
ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
DATABASES = {}
USE_TZ = True
TIME_ZONE = "UTC"  # API speaks unix timestamps; the browser shows local time

# Production: Django also serves the built React app, so the whole thing deploys as one service.
STATIC_URL = "static/"
_dist = BASE_DIR.parent / "frontend" / "dist"
WHITENOISE_ROOT = _dist if _dist.exists() else None  # in dev the Vite server serves the UI
WHITENOISE_INDEX_FILE = True

TOMTOM_API_KEY = os.getenv("TOMTOM_API_KEY", "")
TOMTOM_BASE_URL = os.getenv("TOMTOM_BASE_URL", "https://api.tomtom.com")
OPEN_METEO_URL = os.getenv("OPEN_METEO_URL", "https://api.open-meteo.com/v1/forecast")
OPEN_METEO_API_KEY = os.getenv("OPEN_METEO_API_KEY", "")  # only for the paid commercial endpoint
# Locations one plan may request. Free tier allows 600/minute; raise it with a paid key.
OPEN_METEO_MAX_LOCATIONS = int(os.getenv("OPEN_METEO_MAX_LOCATIONS", "580"))

# In-process forecast cache (per server process). Default MAX_ENTRIES (300) is below one plan's locations.
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "OPTIONS": {"MAX_ENTRIES": 20_000}}}
