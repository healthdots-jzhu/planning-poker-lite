# Planning Poker

A Flask application for estimating user stories together in separate rooms. Participants sign in with an email one-time code, vote with Fibonacci cards, discuss the results, and save completed rounds to a room-specific archive.

The current application starts with **`run.py`** and lives in **`planning_poker/`**. The root `app.py` and root `templates/` directory contain the older application; running `app.py` does not start the new implementation.

## Features

- Create rooms with unique invite links or join using a room key.
- Identify participants by normalized email address, independently of their display names.
- Sign in using a six-digit OTP by default, with mock email delivery and automatic code entry for local development.
- Vote using `0, 1, 2, 3, 5, 8, 13, 21, 34, 55, 89, ?`.
- Reveal vote distributions, median, average, range, notes, and hesitation information.
- Record the team's final agreed estimate manually; statistics do not select it automatically.
- Retain departed participants' votes for the current round.
- Transfer the admin role explicitly and configure room inactivity expiry.
- Store multiple rounds in one JSON archive per room, with a Markdown copy and an archive viewer.

## Quick start

### Requirements

- Python 3.10 or newer; local checks have used Python 3.12.
- Flask, the application's direct third-party Python dependency.
- A browser. No frontend build step or Node.js installation is required to run the app.

Run commands from the repository root. There is currently no pinned dependency manifest.

### Windows PowerShell

Create the virtual environment once, then install Flask and start the application:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install Flask
.\.venv\Scripts\python.exe run.py
```

If `.venv` already exists, skip its creation. These commands do not require activating the environment or changing PowerShell's execution policy.

### macOS or Linux

```bash
python3 -m venv .venv
./.venv/bin/python -m pip install Flask
./.venv/bin/python run.py
```

Open **http://localhost:5000**. Stop the server with `Ctrl+C`.

`run.py` starts the Flask development server on `0.0.0.0:5000`, with threading enabled and debug/reloading disabled. Other devices on the local network may be able to reach it using the host computer's network address, depending on firewall settings. The default OTP auto-fill mode is for local development, not public authentication.

## Using the application

### Create and join a room

1. Optionally enter a session name and select **Create room**.
2. Enter your email address and request a code. Locally, the code is auto-filled; select **Verify & continue**.
3. Enter the display name your team will see and open the room as admin.
4. Use **Copy invite link** to share the room. Other participants can open that link or enter its key on the landing page.
5. Participants verify their own email address and choose a display name.

Email addresses are trimmed and lowercased. Rejoining an existing participant with the same email preserves that participant's current room state; a different display name does not create a separate identity. Display names must be unique within a room. Offline participants may be removed when the next round starts.

The browser stores the session token in `sessionStorage`. A valid session is reused instead of requiring another OTP on every page. For local multi-user testing, use separate browser contexts or sign out before entering another email; a newly opened tab may initially inherit session storage from its opener.

### Run an estimation round

1. The admin enters the task title and description and selects **Save task**.
2. Participants select a card and optionally save a justification.
3. The admin selects **Reveal results** to show votes, statistics, and notes. **Hide again** allows another discussion and voting cycle.
4. The team agrees on an estimate. The admin selects it in **Final agreed estimate**, which starts blank.
5. **Close round** saves the round and locks task/voting inputs on success.
6. **New round** clears the task, votes, notes, and final estimate for the next story. Close the current round first.

The `?` card represents uncertainty. Numeric statistics exclude it. Hesitation events track a change between adjacent numeric cards after at least the configured delay; they are supporting information, not a decision rule.

The live activity audit is visible only to the current admin. It includes vote details, so the admin can see those details before results are revealed.

### Admin role and room lifetime

The creator becomes the room's admin when joining. Admin inactivity does not automatically transfer the role. Use the participant dropdown and **Transfer** to give the role to another participant.

The admin can choose a room inactivity lifetime of 1, 4, 8, 24, 72, or 168 hours, or **never expires** (`0`). Presence polling counts as activity. This setting does not make the room persistent across server restarts.

### View archives

Open **My archives** on the landing page or **Archives** from a room. Sign in if necessary, select a room, and switch between the Markdown and JSON text views.

Archive access is checked against the email permission list saved in each room's archive. Historical admins are intended to retain access, but newly assigned admins currently require a subsequent successful round save before their archive permission is persisted. See [Known limitations](#known-limitations).

## Email and OTP configuration

### Default local mock

No email account or SMTP server is needed with the default configuration:

- Messages are printed to the server log.
- Copies are written to `var/outbox/`.
- The request-code response includes `dev_code`, which the browser auto-fills.
- No email is delivered to a real inbox.

Codes expire after 10 minutes by default. A new code request replaces the previous code for that email. Successfully verified codes cannot be reused; verified sessions last 12 hours by default.

### Use an existing local SMTP capture server

If a local SMTP capture server is already listening on port `1025`, configure the app in PowerShell before starting it:

```powershell
$env:PP_MAILER = "smtp"
$env:PP_SMTP_HOST = "localhost"
$env:PP_SMTP_PORT = "1025"
$env:PP_EXPOSE_OTP = "0"
.\.venv\Scripts\python.exe run.py
```

Read the message in that server's inbox interface, then enter the code manually. A capture server stores test messages locally instead of delivering them to real recipients. The application does not install or start one for you.

The current SMTP adapter uses plain `smtplib.SMTP` and does **not** implement SMTP login, STARTTLS, or implicit TLS. A provider requiring those features needs adapter changes. Setting `PP_ENV=production` disables OTP response exposure, but does not configure email delivery or make the application production-ready.

## Configuration reference

Settings are defined in [`planning_poker/config.py`](planning_poker/config.py). Set environment variables **before launching Python** and restart the server after changes. `.env` files are not loaded automatically.

| Variable                 | Default                      | Purpose                                                                       |
| ------------------------ | ---------------------------- | ----------------------------------------------------------------------------- |
| `PP_ENV`               | `development`              | Only the exact value`production` disables development mode.                 |
| `PP_SECRET_KEY`        | `dev-secret-change-me`     | Flask secret key; the custom bearer sessions are stored separately in memory. |
| `PP_HESITATION_SEC`    | `5.0`                      | Minimum delay for an adjacent-card hesitation event.                          |
| `PP_OFFLINE_AFTER_SEC` | `25`                       | Presence timeout; does not transfer admin or remove current-round votes.      |
| `PP_ROOM_TTL_HOURS`    | `24`                       | Default room inactivity lifetime;`0` disables expiry.                       |
| `PP_OTP_LENGTH`        | `6`                        | Generated code length; keep at six for the current UI.                        |
| `PP_OTP_TTL_SEC`       | `600`                      | Code lifetime.                                                                |
| `PP_OTP_MAX_ATTEMPTS`  | `5`                        | Maximum incorrect verification attempts per code.                             |
| `PP_OTP_RESEND_SEC`    | `15`                       | Resend interval while an existing challenge is present.                       |
| `PP_SESSION_TTL_HOURS` | `12`                       | Verified session lifetime.                                                    |
| `PP_MAILER`            | `console`                  | Use`smtp` for SMTP delivery; other values select the mock adapter.          |
| `PP_MAIL_FROM`         | `planning-poker@localhost` | SMTP sender address.                                                          |
| `PP_SMTP_HOST`         | `localhost`                | SMTP server host.                                                             |
| `PP_SMTP_PORT`         | `25`                       | SMTP server port.                                                             |
| `PP_EXPOSE_OTP`        | `true`                     | Return the code for auto-fill when development mode is also enabled.          |
| `PP_HISTORY_DIR`       | `<repository>/history`     | Archive directory.                                                            |
| `PP_OUTBOX_DIR`        | `<repository>/var/outbox`  | Mock email directory.                                                         |

For boolean environment variables, `1`, `true`, `yes`, and `on` enable the setting; other supplied values disable it.

## Architecture

```text
run.py                         Application entry point
planning_poker/
  __init__.py                  Flask factory and service wiring
  config.py                    Environment configuration
  errors.py                    Application error types
  api/                         JSON routes, authentication guards, serializers
  web/                         HTML page routes
  services/                    Room workflows, authentication, archives, mail
  domain/                      Room/participant models, cards, statistics
  repositories/                Storage interfaces and in-memory implementations
  utils/files.py               Atomic file writing helpers
  templates/                   Current Jinja templates
  static/css/                  Shared styles and page layouts
  static/js/                   Shared API/auth helpers and page scripts
history/                       Generated archives and index
var/outbox/                    Generated mock emails
app.py, templates/             Legacy application
```

For example, a close-round request enters `api/room_routes.py`, calls `RoomService.close_round()`, validates the admin and selected estimate, and calls `ArchiveService.save_round()`. The route then serializes the updated room for the browser.

Frontend pages use plain JavaScript and polling rather than a frontend framework or WebSockets. Shared authentication and API helpers live in `static/js/core.js`.

Repository interfaces separate storage concerns, but room updates still rely on mutating shared Python objects. Replacing the in-memory repositories with a database requires explicit update/transaction semantics as well as new adapters.

## Storage and concurrency

Each room uses these files:

```text
history/<room-id>.json     Canonical structured archive, schema version 2
history/<room-id>.md       Markdown rendered from the room JSON
history/index.json        Shared room metadata and archive permission index
```

The room JSON contains room metadata, historical admin emails, and rounds with tasks, final estimates, statistics, participants, notes, and activity. Rounds are keyed by round number; archive filenames do not change by day. The index is scanned to list archives permitted for the signed-in email.

Atomic helpers write a temporary file in the destination directory, flush it, and replace the destination. Room mutations and archive writes use `threading.RLock` within the application process. Saves through the same archive service are serialized, including saves to different rooms.

These locks do not coordinate separate processes. Run a single application process with the current storage implementation. Atomic file replacement prevents partial destination files, but does not make JSON, Markdown, and index updates one transaction.

The `.gitignore` excludes new archives, mock emails, virtual environments, and bytecode. It does not remove files already tracked by Git or erase their history. Archives contain participant information and audit data; filesystem access is separate from the application's archive authorization.

## HTTP endpoints

The browser sends verified session tokens using `Authorization: Bearer <token>`. Authentication and role checks run on the server; hiding a control in the browser is not the authorization mechanism.

| Method | Path                                | Purpose                                                                                    |
| ------ | ----------------------------------- | ------------------------------------------------------------------------------------------ |
| GET    | `/`                               | Landing page.                                                                              |
| GET    | `/r/<room_id>`                    | Room page.                                                                                 |
| GET    | `/archives`                       | Archive viewer page.                                                                       |
| GET    | `/healthz`                        | Application health and environment.                                                        |
| POST   | `/api/auth/request-code`          | Request a code with`{ "email": "person@example.com" }`.                                  |
| POST   | `/api/auth/verify`                | Verify`{ "email": "person@example.com", "code": "123456" }` and receive a session token. |
| GET    | `/api/auth/me`                    | Read the verified identity.                                                                |
| POST   | `/api/auth/logout`                | Revoke the supplied session.                                                               |
| POST   | `/api/rooms`                      | Create a room with optional`room_name`.                                                  |
| GET    | `/api/rooms/<room_id>`            | Public room existence/name lookup.                                                         |
| GET    | `/api/r/<room_id>/info`           | Signed-in room introduction.                                                               |
| POST   | `/api/r/<room_id>/join`           | Join using a display`name`.                                                              |
| GET    | `/api/r/<room_id>/state`          | Read room state using a verified session.                                                  |
| POST   | `/api/r/<room_id>/vote`           | Submit card`value`.                                                                      |
| POST   | `/api/r/<room_id>/note`           | Save`note`.                                                                              |
| POST   | `/api/r/<room_id>/leave`          | Mark the participant offline.                                                              |
| POST   | `/api/r/<room_id>/task`           | Admin: save`title` and `description`.                                                  |
| POST   | `/api/r/<room_id>/reveal`         | Admin: set boolean`revealed`.                                                            |
| POST   | `/api/r/<room_id>/close`          | Admin: close using`final_estimate`.                                                      |
| POST   | `/api/r/<room_id>/new-round`      | Admin: start the next round.                                                               |
| POST   | `/api/r/<room_id>/transfer-admin` | Admin: transfer to`participant_id`.                                                      |
| POST   | `/api/r/<room_id>/settings`       | Admin: update`ttl_hours` or `room_name`.                                               |
| GET    | `/api/archives`                   | List archives permitted for the signed-in email.                                           |
| GET    | `/api/archives/<room_id>`         | Read an archive after checking its saved admin permissions.                                |

## Known limitations

- **In-memory state:** restarting the server loses live rooms, sessions, OTP challenges, and in-memory identities. Saved archives survive, but rooms are not restored from them. Multiple workers do not share that state.
- **Partial archive commits:** JSON may save successfully before Markdown or index writing fails. The API then reports failure and leaves the round open. Retrying with changed data can leave the live round and stored round different because an existing round number is not replaced.
- **Delayed archive permission persistence:** admin transfer updates in-memory grants immediately, but saved permissions only change on a subsequent successful round save. A new admin can receive an archive access denial until then, and an unsaved grant is lost on restart or room expiry.
- **Index consistency:** archive listing relies on `index.json`; there is no automatic rebuild when it is missing or stale.
- **Legacy archives:** old Markdown-only files are not automatically migrated into the new JSON archive viewer.
- **Local development focus:** OTP auto-fill, in-memory storage, the basic SMTP adapter, and Flask's development server are not a complete public deployment setup.

## Checks and troubleshooting

With the application running, check its health in PowerShell:

```powershell
Invoke-RestMethod http://localhost:5000/healthz
```

A manual smoke check is to create a room, join with a second email, submit votes, reveal them, choose a final estimate, close the round, and inspect both archive views. Check that a participant who has never been admin cannot retrieve that archive. This repository currently has no committed automated test suite.

| Symptom                                       | Check                                                                                                                        |
| --------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------- |
| PowerShell cannot find`/c:/.../python.exe`  | Use`.\.venv\Scripts\python.exe`; `/c:/...` is not the native PowerShell path syntax.                                     |
| `No module named flask`                     | Install with`.\.venv\Scripts\python.exe -m pip install Flask` so it uses the same interpreter.                             |
| The old interface appears                     | Start`run.py`, not the root `app.py`.                                                                                    |
| No email arrives locally                      | Default delivery is mocked; inspect the auto-filled code, server log, or`var/outbox/`.                                     |
| Code is expired or incorrect                  | Request a new code and verify the same email; another request for that email replaces the prior code.                        |
| Styling appears unchanged                     | Hard-refresh with`Ctrl+F5`. The shared stylesheet includes fixes for hidden dialogs and archive column spacing.            |
| Room not found after restarting               | Live rooms are in memory; create a new room. Existing archives remain separate.                                              |
| A newly assigned admin cannot open an archive | See the delayed archive permission persistence limitation above.                                                             |
| Closing a round reports a write error         | Check directory permissions and disk space, and inspect the JSON before retrying because a partial commit may already exist. |
| Port 5000 is already in use                   | Stop the other server before launching this one.                                                                             |
