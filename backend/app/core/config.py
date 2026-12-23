"""Static configuration and local Pune demo seed fixtures."""

import os
from datetime import timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
IST = timezone(timedelta(hours=5, minutes=30))

AREAS = [
    "Koregaon Park",
    "Kalyani Nagar",
    "Boat Club Road",
    "Viman Nagar",
    "Yerawada",
    "Mundhwa",
    "Bund Garden",
    "Camp",
]

SEED = [
    ("Gulmohar Residency", 0, "Type 2", 7.4, 65, "Home", 7, 23),
    ("Riverside Plaza", 1, "CCS2", 60, 240, "Public", 0, 24),
    ("Palm Court", 2, "Type 2", 3.3, 45, "Home", 6, 22),
    ("Skyline Apartments", 3, "Type 2", 7.4, 80, "Home", 8, 21),
    ("Orchid Square", 4, "CCS2", 30, 150, "Public", 0, 24),
    ("Mango Grove", 5, "Type 2", 7.4, 55, "Home", 7, 21),
    ("Garden Walk", 6, "Type 2", 11, 90, "Public", 6, 23),
    ("Eastwood House", 7, "Type 2", 3.3, 50, "Home", 8, 22),
]

DEMO_HOST_NAME = "demo_host"
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "testserver"]
COOKIE_NAME = "yaaniq_session"
SESSION_TTL_SECONDS = 86400


def cookie_secure() -> bool:
    """Enable Secure cookie flag outside localhost development when configured."""
    return os.getenv("YAANIQ_COOKIE_SECURE", "").lower() in {"1", "true", "yes"}


# Synthetic public neighbourhood anchors in AREAS order, never home locations.
DEMO_POINTS = (
    (18.54, 73.89),
    (18.55, 73.90),
    (18.54, 73.88),
    (18.57, 73.91),
    (18.56, 73.88),
    (18.53, 73.93),
    (18.55, 73.87),
    (18.51, 73.88),
)
