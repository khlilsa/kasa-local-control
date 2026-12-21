# TP-Link smart switch control

Control the user's Kasa plugs with `./switch` (wrapper around `switch.py`, uses `.venv`).
See readme.md for setup.

- `./switch --json status` — read state and power of all plugs. Safe, run any time.
- `./switch list` — rescan the LAN (takes ~10 s), refreshes `devices.json`.
- `./switch on|off|toggle NAME` — physically switches a plug. Only do this when the
  user asks for that specific action; plugs power real equipment.
  Exit code 1 means it failed or the state did not change; report the error.

Known plugs (both HS110 with energy meter; "bench" alone is ambiguous, use full names):
- "Bench Hydro 300" — powers real equipment (~50 W), last seen at 192.168.51.22.
- "Bench test" — test plug, nothing attached, last seen at 192.168.51.74. Use it for tests.
