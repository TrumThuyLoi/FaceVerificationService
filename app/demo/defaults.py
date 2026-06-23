"""Demo dev defaults — passwords used in tests and reset scripts only."""

from __future__ import annotations

# Default password for demo driver accounts (role=user) in tests and dev reset.
# Manual signup via /demo/register keeps user-chosen passwords.
DEMO_DEFAULT_DRIVER_PASSWORD = "12345678"

# CFBD model id (data/manifest.csv) — default smoke/seed username = driver_id.
DEMO_CFBD_DRIVER_ID_SMOKE = "D0001"
