# SafeSight mobile app (Flutter)

Put the Flutter project in this folder (`flutter create .` here, or move your existing project into it),
on your own branch (`mobile/<task>`), and open a Pull Request into `main`.

The app talks to the same backend as the web dashboard (`api/`). The full contract is
[docs/api_contracts.md](../docs/api_contracts.md); this page is the short version for mobile.

## Running the backend for the app

`run_api.bat` binds to `127.0.0.1`, which a phone cannot reach. For mobile testing run it on the LAN:

```powershell
.\.venv\Scripts\Activate.ps1
$env:SAFESIGHT_DETECT="0"; $env:SAFESIGHT_TRANSLATE="0"; $env:SAFESIGHT_CAMERAS="1"
python -m uvicorn api.main:app --host 0.0.0.0 --port 8000
```

- Android emulator: base URL `http://10.0.2.2:8000`
- Real phone on the same Wi-Fi: `http://<PC IP from ipconfig>:8000` (allow port 8000 in Windows Firewall)
- No camera needed: `python tools\fake_pipeline.py` sends fake violations so the live screens have data.
- Interactive API docs: `http://<host>:8000/docs`
- CORS is open (`*`), so no extra setup.

Keep the base URL in one config place in the app; it will change when we deploy.

## Auth

1. `POST /api/auth/login` with `{"email": "...", "password": "..."}` → returns a token and the user (with `role`).
2. Every other call: header `Authorization: Bearer <token>`.
3. A session expires after 30 minutes without requests → on `401` go back to the login screen.
4. Other: `GET /api/auth/me`, `POST /api/auth/logout`, `POST /api/auth/forgot-password`, `POST /api/auth/reset-password`.

Test accounts: `api/seed_users.example.json`. Roles: `project_manager`, `hse`, `site_engineer`, `hr_manager`.
What each role may see is `ROLE_PERMISSIONS` in `api/auth.py`: hide screens the role can't use.

## Real-time alerts (WebSocket)

Connect to `ws://<host>:8000/ws/alerts`. The first message you send must be `{"token": "<login token>"}`;
the server answers `{"type": "ready"}`. Then you receive:

| `type` | Meaning | What to do |
|---|---|---|
| `violation` | New violation: `alert_id`, `camera_id`, `track_id`, `violation`, `severity`, `ts`, `bbox`, `snapshot_url` | Show it at once (notification / top of the list). Snapshot: `GET <host><snapshot_url>` with the token |
| `violation_update` | Same person, more missing equipment (e.g. `no_helmet` → `no_helmet_no_vest`); same fields as `violation` | Update that alert (by `alert_id`); do not add a new one |
| `event_end` | The person left the camera | Mark it ended |
| `stats` | Counters changed | Refresh the numbers (debounce: at most once every few seconds) |
| `ack` | Someone acknowledged an alert | Update that alert |

Reconnect automatically when the socket drops (wait a few seconds, then reconnect and resend the token).

## REST endpoints for the screens

| Screen | Endpoint |
|---|---|
| Home / KPIs | `GET /api/statistics?from=&to=&camera=` (compliance, Safety Index, counts, `active_alerts`) |
| Charts | `GET /api/analytics?days=7` |
| Alerts list | `GET /api/alerts?acknowledged=false` · acknowledge: `POST /api/alerts/{alert_id}/ack` |
| Events history | `GET /api/events?from=&to=&camera=&violation=` |
| Cameras | `GET /api/cameras` (`online`, `last_snapshot_url`) |
| Incidents / reports | `GET /api/incidents` · PDF: `GET /api/incidents/{id}/report.pdf` |
| Users (admin) | `GET /api/users` |

Times are ISO-8601 UTC (`2026-11-23T10:15:02Z`): show them in local time.
Violation names: `no_helmet`, `no_vest`, `no_helmet_no_vest`.
