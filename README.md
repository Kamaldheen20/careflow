# CareFlow Advanced — Python Edition

**Smart Hospital Appointment & Queue Management System**

CareFlow is an academic, multi-branch hospital operations prototype. It replaces the previous PHP and static Vercel implementations with an actual Python backend. It is not a hospital-certified system. All example records are fictional; never enter identifiable patient data in this prototype.

## Technology stack

- Frontend: HTML5, CSS3, JavaScript (Fetch), Bootstrap 5.3.3, Jinja2 templates
- Backend: Python 3.12, Flask, SQLAlchemy ORM, Werkzeug password hashing
- Local database: SQLite (automatically created in instance/)
- Hosted database: PostgreSQL using psycopg; configuration via DATABASE_URL
- Server: Flask development server locally; Gunicorn on Render

## Run locally on Windows

Install Python 3.12 and Git if needed. Extract the ZIP and open PowerShell inside the careflow-python folder:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run.py
```

If py is unavailable, use python instead. Choose an administrator password when prompted on the first launch: 12–128 characters with a letter and a digit. You can run the exact same command on subsequent starts. Visit http://127.0.0.1:5000 and sign in with username **admin** and your chosen password. No default password is shipped.

On macOS/Linux:

```bash
python3.12 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
python run.py
```

The database persists in instance/careflow.sqlite3 on your computer; do not commit it. The optional fictional seed includes 2 branches, 7 departments, 7 rooms, 7 doctors, 49 roster intervals and synthetic appointments and tokens. To start an empty fictional environment rather than seed records, set DEMO_SEED=0 before the first run. The starter main hospital and administrator are still created.

## Deploy on Render (free academic demo)

Render builds from a Git repository. No Web Service or database has been created automatically.

1. Go to https://github.com/new and create a new **private** repository named careflow-python (empty, no README).
2. Extract the ZIP and navigate to the careflow-python directory in PowerShell. Run:

```powershell
git init
git add .
git commit -m "Initial CareFlow Python application"
git branch -M main
git remote add origin https://github.com/YOUR-USERNAME/careflow-python.git
git push -u origin main
```

Replace YOUR-USERNAME with your GitHub username. If Git is new on this computer, configure git user.name and user.email, and sign in through the Git credential manager when prompted. Check that the repository root contains render.yaml, requirements.txt, wsgi.py, and the careflow folder.

3. Open https://dashboard.render.com/blueprint/new and connect the GitHub repository. If asked, grant Render access specifically to this repository.
4. Review render.yaml: **careflow-python** (Python Web Service, free compute, Singapore) and **careflow-python-db** (PostgreSQL, free compute, Singapore, private network only). Render automatically generates SECRET_KEY, sets DATABASE_URL and asks for ADMIN_PASSWORD. Enter your own 12+ character strong password; don't commit it to source. ADMIN_USERNAME defaults to admin.
5. Confirm both compute plans are free and click Apply. If the workspace already has a free database or cannot provision the free plan, stop and choose the external-PostgreSQL alternative below; do not silently switch to a paid plan.
6. Wait until the service shows Live. Open the actual onrender.com URL displayed by Render. The /health endpoint should return {"status":"ok"}. Sign in, book a test appointment for tomorrow, and test check-in and queue progression. The seed is idempotent: restarts do not replace existing records.

Configured commands:
- Build: pip install -r requirements.txt
- Start: flask --app wsgi:app init-db && gunicorn --bind 0.0.0.0:$PORT --workers 1 --threads 4 --timeout 60 wsgi:app
- Health: /health

**Free tier caveats:** Render free web services spin down after 15 minutes without traffic. The free PostgreSQL database expires after 30 days. Its free plan permits only one active free database in a workspace. Do not use SQLite on Render's ephemeral filesystem. Export appropriate fictional project data before expiry, or choose a longer-lived database. Details: https://render.com/docs/free. For a longer-term college deployment, hosting the Flask service on Render with a separate Supabase PostgreSQL database is a sensible alternative.

### Alternative: Render Web Service + existing external PostgreSQL

Provision a separate PostgreSQL database specifically for CareFlow (not the Finance Collection Manager database). In Render select **New Web Service**, connect the repository, choose Python, free compute if eligible, and configure the build and start commands above. Add:
- DATABASE_URL = your provider's connection string (prefer verified SSL configuration for external DB)
- SECRET_KEY = a random long secret (for example, locally run python -c "import secrets;print(secrets.token_urlsafe(48))")
- ADMIN_USERNAME = admin
- ADMIN_PASSWORD = your private password
- CARE_FLOW_HOSTED = 1
- DEMO_SEED = 1
- PYTHON_VERSION = 3.12.8
- Health check path = /health

The PostgreSQL URL may begin postgres:// or postgresql://; the application translates it to the psycopg SQLAlchemy dialect. Choose a direct or compatible session-pooler connection; validate connectivity with your provider's documentation. Do not commit a database connection string or credentials.

## Demonstration workflow

1. Log in as admin. Choose a branch from the header and switch.
2. Create departments/rooms and doctor profiles, then configure weekday schedule intervals and leave.
3. Register a fictional patient and record the generated MRN.
4. Select Book appointment, enter the MRN, select a doctor and date. Choose a server-calculated slot. The database transaction rechecks doctor and patient overlap.
5. Confirm or reschedule appointments; check in on the appointment date. Walk-ins can register and issue a token immediately.
6. Live queue → Call next → Start consult → Complete. The queue supports hold/resume, no show, cancel, and one active consultation per doctor.
7. Display board shows token, doctor, department and room without patient names; refreshes every 15 seconds. Printable token slips are available.
8. Reports aggregate visit counts and wait/consultation durations; export CSV. Audit trail records administrative and workflow changes.
9. Create role-specific staff accounts. The receptionist can create visits, doctor accounts see only their own appointments/queue, display operator sees the privacy-limited board, analyst sees aggregates. Staff can change their own password. Disabling or resetting an account invalidates prior sessions.

## Source layout

```
careflow-python/
  careflow/
    __init__.py          Flask factory, server routes, security and authorization
    models.py            SQLAlchemy relational models (12 tables)
    services.py          Transactional booking, roster and queue logic
    seed.py              One-time administrator setup & fictional data
    templates/           Jinja pages and layout
    static/              CSS and JavaScript
  tests/test_workflows.py   Integration tests
  requirements.txt       Pinned Python dependencies
  wsgi.py                Gunicorn entry point
  run.py                 Windows-friendly local launch
  render.yaml            Render blueprint (Web Service + PostgreSQL)
```

## Verify

With the virtual environment active (or use .venv/Scripts/python.exe on Windows):

```bash
python -m unittest discover -s tests -v
```

Seven integration tests pass with a fresh SQLite database, covering routes, session/role checks, branch boundaries, appointment persistence across clients, concurrent slot conflict, walk-in creation, check-in, queue lifecycle and admin changes. Render Blueprint YAML passed the official JSON schema validation. The hosted PostgreSQL connection and public Render URL must still be verified after deployment. The Render CLI was not installed; validate further with render blueprints validate render.yaml if available.

## Security and deployment limitations

The prototype uses salted password hashes, server authorization, CSRF tokens, branch row locks on PostgreSQL, transactional SQLite local writes and audit records. It has not been independently security audited, performance/load tested, or approved for storing medical information. For production clinical operations, require privacy and security assessment, tested database migrations (this prototype initializes only fresh schemas), secure backups and recovery, accessibility and workflow validation, network and identity protections, monitoring, multi-instance concurrency/load testing, and an agreed uptime/support plan. Production should use paid reliable hosting and an appropriate database plan, not the free demo configuration.
