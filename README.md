# Placement Portal
[Role permissions and walkthrough](PORTAL-GUIDE.md)
A campus placement portal built with Flask, Jinja, SQLAlchemy and Alembic. Students find eligible drives, employers review applicants, and the placement office approves employers and openings. All eligibility decisions use explicit rules. No external AI service is required.

Also included: email verification and password reset, two-factor login for administrators and companies, email and in-app notifications through a Redis queue, interview rounds with slot booking, CSV export for the placement office, an explained profile-to-drive match, upload malware scanning, restore-checked backups and [retention rules](RETENTION.md).
Built by Aaryan Rawal.
![Student dashboard](docs/student.png)
[Home](docs/home.png) · [Mobile](docs/mobile.png) · [Employer](docs/company.png) · [Placement office](docs/office.png)
## Upgrade an existing installation
Back up your current folder and database first. Keep the existing .env and instance directory if they hold your current settings or data. Keep the same SECRET_KEY for existing two-factor accounts. With the app stopped, extract the updated files into your project directory. Use your project virtual environment.
```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m flask --app app db upgrade
.\.venv\Scripts\python.exe app.py
```
The migration preserves existing applications, live documents and slot links. Older selected applications need a separate accepted offer before they count toward placement. Historical timelines start with the known application date and the status at migration. Downgrading drops the new records, so restore a backup for rollback.

Open the student site at /, recruiter access at /company and placement office access at /admin. Staff use an eight-digit portal PIN followed by individual credentials. Use localhost for development. Keep the two portal PINs private. Never commit .env, local databases, uploads or backups.
## Windows launchers
Use `Setup.bat` for persistent local work with SQLite. It asks you to create the first administrator if needed. The password prompt is hidden. Sign in with the administrator PIN from the private .env file. New students and companies register separately. Development email links appear in the console when SMTP is unset.

Use `Start-Demo.bat` only for temporary sample accounts. Deploy with Gunicorn and the Dockerfile. Set two distinct eight-digit PINs through the deployment environment, run the database migration, then run `flask --app app create-admin` once in a private shell. Keep the local Compose stack in development only.

## Try it on Windows
Extract the entire ZIP into a fresh folder. Double-click **Start-Demo.bat** with Python 3.12–3.14 installed and an internet connection for the first dependency installation. Keep the terminal open. It shows temporary staff PINs and a random password for all fictional accounts and opens the local site. Sign in as student@example.org and try **Eligible drives**. Sign out to switch roles.
| Account | Try this |
| --- | --- |
| student@example.org | Apply to the Data Engineer drive and check Applications |
| company@example.org | Open Applications and change the internship applicant's status |
| office@example.org | Approve Atlas Research, review the Orbit Studio drive and open the activity log |
Each launch creates a temporary SQLite database. Closing the demo discards changes. Use synthetic information. Emails are printed in the terminal, so copy verification and reset links from there. The demo uses in-process rate limits and skips Redis caching. Use Compose to try PostgreSQL and Redis.
## Persistent local setup
Open PowerShell in the folder containing app.py. If there is no .env, copy .env.example to .env, generate a random SECRET_KEY, set two different eight-digit gate PINs, and set BASE_URL to http://localhost:5000 for local Python. Run the following once in a fresh directory. If the demo already created .venv, skip the first command.
```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m flask --app app db upgrade
.\.venv\Scripts\python.exe -m flask --app app create-admin
.\.venv\Scripts\python.exe app.py
```
Use http://localhost:5000 and an administrator password of 12–128 characters. For later starts, run only the last command. Default storage is instance/portal.db. Keep the original course database separate. This version uses a fresh schema and does not import legacy accounts. Only Start-Demo.bat loads fictional accounts in the temporary demo. The production image excludes the demo scripts.
## PostgreSQL and Redis on your laptop
With Docker Compose installed, generate two independent secrets in PowerShell in a new project folder. Keep .env private. Compose reads it automatically. Plain Python reads environment variables directly.
```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
py -3 -c "import secrets; print(secrets.token_hex(32)); print(secrets.token_hex(32))"
notepad .env
```
For a fresh database only, fill any missing DB_PASSWORD and SECRET_KEY with the two generated values. Set different eight-digit ADMIN_GATE_PIN and COMPANY_GATE_PIN values and use http://localhost:8000 for BASE_URL. Reuse existing credentials when reconnecting to a database. Never overwrite an existing .env with blank defaults.
```powershell
docker compose up --build -d
docker compose logs web
docker compose exec web python -m flask --app app create-admin
```
Open http://localhost:8000 after migrations finish. With SMTP_HOST empty, find the temporary file path in `docker compose logs worker`, read it with `docker compose exec worker cat /tmp/portal-mail-EXAMPLE.txt` (use the actual path), then remove it with `docker compose exec worker rm /tmp/portal-mail-EXAMPLE.txt`. These private development files last until deleted or the container is removed. ClamAV downloads its signatures on first start; uploads answer 503 until it is ready. Run create-admin only once. Use docker compose down to stop the stack and keep the database volume.
## Architecture and controls
- The interface uses Bootstrap 5 and Chart.js, all served from static/vendor with the Bitter and Source Sans 3 fonts, so the content security policy stays same-origin.
- app.py configures the application. views/ contains the role-specific routes, authentication, staff gates, shared pages and recruitment workflows. services/ holds mail, notifications, two-factor codes, booking, CSV, matching, scanning and maintenance. models.py defines the relational data model. Alembic owns schema changes.
- Email is queued only after the database commit. A worker (`rq worker mail --url $REDIS_URL --with-scheduler`) sends it and retries three times. Without Redis, or with MAIL_QUEUE=off, mail is sent during the request.
- Interview booking takes a write lock on the student, then claims the slot with a conditional update. PostgreSQL also has an exclusion constraint that rejects overlapping bookings for one student.
- Match score: 75% listed skills found in the profile or résumé, 25% TF-IDF cosine similarity over the most distinctive role terms. Without listed skills only text similarity is used. Redis caches scores for two minutes using a key derived from the profile, résumé and drive text. It is a wording comparison whose weights are chosen by hand and not validated against hiring outcomes. It never affects eligibility and employers do not see it.
- Upgrading an existing installation: back up, then run `flask --app app db upgrade`. Email confirmation remains required for new accounts.
- Search and filter drives, applicants and companies with 12 results per page. Branch matching uses comma-separated branch codes. Leave the year blank or use ALL for branches to remove the respective restriction. Deadlines are inclusive in India time. A unique student and drive pair prevents duplicate applications. PostgreSQL locks the drive during an application.
- PDF and Word 97–2003 DOC résumés are stored in the database and delivered as attachments to the student, administrators and approved employers with a corresponding application. PDFs must be unencrypted, at most 2 MiB and 1–12 pages. DOC files are served as attachments and do not contribute extracted text to matching. JPEG and PNG files are re-encoded. The total request limit is 4 MiB.
- Sensitive POST routes have per-IP limits. Login allows 10 per minute and 50 per hour, registration 6 per hour per route, profile edits 15 per minute. Blocking an account invalidates its sessions. Deleting a blocked account also deletes its linked records.
- Forgot password is limited to 5 per hour and two-factor checks to 5 per minute. `flask --app app reset-totp` recovers an administrator who lost their phone. Changing SECRET_KEY invalidates stored two-factor secrets.
- Redis shares limits across workers and caches branch analytics per organisation or office for 30 seconds. Use a dedicated Redis database. GET /health checks SQL and configured Redis connectivity.
## Tests and benchmark
```powershell
.\.venv\Scripts\python.exe -m pip install pytest
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe benchmark.py
```
Tests use temporary SQLite by default. To run the integration variant, set PORTAL_TEST_DB and PORTAL_TEST_REDIS to dedicated, empty disposable PostgreSQL and Redis databases. Tests insert records. Never use production services for tests.
The benchmark seeds 10,005 synthetic drives into a separate SQLite file. It runs five warmups then 100 sequential authenticated Flask test-client requests to the eligible drive list, cycling through pages 1–10. This measures local rendering and database work. It excludes network, browser, deployment and concurrent traffic. Results depend on hardware.
## Hosting
The included workflow runs tests on Python 3.12 and 3.14 and builds the container on 3.14. Deployment is separate. The Dockerfile uses Gunicorn. Set PORTAL_ENV=production, SECRET_KEY to a random value of at least 32 characters, DATABASE_URL to a PostgreSQL URL with TLS configured, and REDIS_URL to a private Redis service. Also set BASE_URL (https), SMTP_HOST, SMTP_USER, SMTP_PASSWORD, MAIL_FROM and CLAMD_HOST. MALWARE_SCAN=off runs without a scanner and accepts that risk. Run a worker process, or set MAIL_QUEUE=off. Set TRUSTED_PROXY_HOPS only when the reverse proxy chain is known and cannot be bypassed. Require HTTPS for production cookies. Run python -m flask --app app db upgrade as a release step and provision the first administrator privately. Check /health before enabling traffic.
This is a portfolio application. Student identity and grades are self-reported. Before using real student records, integrate institutional verification and access reviews, agree the retention periods, and store backups off the server. The local Compose configuration is for loopback development only.
