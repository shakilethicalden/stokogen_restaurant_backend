# Stokogen Restaurant Backend: Server Deployment

How the production server is set up and how to run it: PostgreSQL, migrations, Redis, Gunicorn (API), Daphne (WebSocket), Nginx and cron.

## Server Overview

| Item                                     | Value                                                                                              |
| ---------------------------------------- | -------------------------------------------------------------------------------------------------- |
| OS                                       | Ubuntu VPS                                                                                         |
| Domain                                   | `stokogenrestuapi.mrshakil.com` (HTTPS through Cloudflare)                                       |
| Project root                             | `/var/www/stokogen_restaurant_backend`                                                           |
| Django project (`manage.py`, `.env`) | `/var/www/stokogen_restaurant_backend/stokogen_restaurant_backend`                               |
| Virtualenv                               | `/var/www/stokogen_restaurant_backend/venv`                                                      |
| Database                                 | PostgreSQL, database `stokogen_restaurant_backend_db`, user `stokogen_restaurant_backend_user` |

```
Browser / App
     │ HTTPS (Cloudflare)
     ▼
   Nginx :80
     ├── /static/, /media/  → files on disk
     ├── /ws/               → Daphne   127.0.0.1:8001       (stokogen_restaurant_ws.service)
     └── everything else    → Gunicorn unix socket          (stokogen_restaurant_backend.service)

Gunicorn ──(live events)──► Redis :6379 ──► Daphne ──► WebSocket clients
Gunicorn / Daphne ──► PostgreSQL
cron (hourly) ──► manage.py send_subscription_reminders
cron (daily)  ──► manage.py send_invoice_reminders
```

Gunicorn serves the REST API. Daphne serves only the WebSocket at `/ws/updates/`. When an order, payment, kitchen ticket or reservation changes, Gunicorn publishes an event to Redis, and Daphne pushes it to the connected screens.

Paths in this guide match the server above. If yours differ, change them everywhere.

---

## 1. System Packages

```bash
sudo apt update
sudo apt install -y python3-venv postgresql nginx redis-server
sudo systemctl enable --now postgresql redis-server nginx
redis-cli ping            # PONG
```

## 2. Code and Python Packages

```bash
cd /var/www/stokogen_restaurant_backend/stokogen_restaurant_backend
git pull
source /var/www/stokogen_restaurant_backend/venv/bin/activate
pip install -r requirements.txt
```

`requirements.txt` includes `channels`, `channels-redis` and `daphne` (WebSocket) and `drf-spectacular` (OpenAPI docs).

## 3. Environment File

File: `/var/www/stokogen_restaurant_backend/stokogen_restaurant_backend/.env`. Settings load it with `load_dotenv()`, so the systemd services do not need `EnvironmentFile`.

```bash
# --- Core ---
SECRET_KEY=<long-random-secret>
DEBUG=False
ALLOWED_HOSTS=stokogenrestuapi.mrshakil.com,127.0.0.1,localhost

# --- PostgreSQL (used only when DEBUG=False) ---
DB_NAME=stokogen_restaurant_backend_db
DB_USER=stokogen_restaurant_backend_user
DB_PASSWORD=<db-password>
DB_HOST=127.0.0.1
DB_PORT=5432

# --- Redis (WebSocket live updates) ---
REDIS_URL=redis://127.0.0.1:6379/0

# --- Email: new account passwords, OTP, receipts, reminders ---
EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
EMAIL_HOST=<smtp-host>
EMAIL_PORT=587
EMAIL_USE_TLS=True
EMAIL_USE_SSL=False
EMAIL_HOST_USER=<smtp-user>
EMAIL_HOST_PASSWORD=<smtp-password-or-app-password>
DEFAULT_FROM_EMAIL=Stokogen <smtp-user>
# EMAIL_TIMEOUT=10                   # seconds to wait on the SMTP server
# EMAIL_ASYNC=True                   # send emails in a background thread so API calls don't wait on SMTP

# --- Optional ---
FRONTEND_LOGIN_URL=https://stokgen-resturent-portal.vercel.app/login
API_DOCS_PUBLIC=True                 # serve /api/docs/, /api/redoc/, /api/schema/
# SUBSCRIPTION_REMINDER_HOUR=9       # local hour of reminder emails in each business's time zone
# SUBSCRIPTION_REMINDER_DAYS=7,3,1
# SUBSCRIPTION_GRACE_DAYS=3
# TRIAL_DEFAULT_DAYS=14
# TRIAL_MAX_DAYS=90
# RESERVATION_HOLD_MINUTES=30
# CLOCK_IN_EARLY_MINUTES=120
# LOW_STOCK_EMAIL_ALERTS=True
# PASSWORD_OTP_TIMEOUT=600
# PASSWORD_OTP_MAX_ATTEMPTS=5
# --- Public invoice links shared with guests (WhatsApp) ---
PUBLIC_INVOICE_URL=https://stokgen-resturent-portal.vercel.app/r/{token}   # frontend page; empty = share_url null
# PUBLIC_INVOICE_LINK_DAYS=0         # days a link works after creation/rotation; 0 = never expires
# PUBLIC_INVOICE_THROTTLE_RATE=60/minute
# --- Platform billing (what businesses pay Stokogen; see SUPER_ADMIN_GUIDE.md) ---
# PLATFORM_CURRENCY=INR             # plan prices, invoices and income
# PLATFORM_TIME_ZONE=Asia/Kolkata   # days and months in the revenue reports
# INVOICE_DUE_DAYS=7
# INVOICE_REMINDER_DAYS=3,0,-3,-7   # payment reminders: days before (+), on (0), after (-) the due date
# ANNOUNCEMENT_EMAIL_BATCH_SIZE=50
```

Trial, grace, reminder and invoice day settings above are only defaults: a super admin can override them in the app
(`PATCH /api/admin/settings/`), and the app value wins.

> **`DEBUG=True` uses `db.sqlite3`, not PostgreSQL.** Keep `DEBUG=False` on the server.
>
> **SMTP is required.** New business admins and staff receive their temporary password only by email. Without SMTP the password is printed to the Gunicorn log instead.

---

## 4. Database

### 4.1 First-time setup

```bash
sudo -u postgres psql
```

```sql
CREATE USER stokogen_restaurant_backend_user WITH PASSWORD '<db-password>';
CREATE DATABASE stokogen_restaurant_backend_db OWNER stokogen_restaurant_backend_user ENCODING 'UTF8';
\q
```

### 4.2 Back up

Do this before any reset or risky migration:

```bash
sudo -u postgres pg_dump -Fc stokogen_restaurant_backend_db > /root/stokogen_backup_$(date +%F).dump
```

Restore into an empty database:

```bash
sudo -u postgres pg_restore -d stokogen_restaurant_backend_db --no-owner --role=stokogen_restaurant_backend_user /root/stokogen_backup_<date>.dump
```

### 4.3 Reset: remove all data, keep the database

Deletes every table, row and migration record. Run it only when you want a clean start.

```bash
sudo systemctl stop stokogen_restaurant_backend stokogen_restaurant_ws

sudo -u postgres psql -d stokogen_restaurant_backend_db
```

The prompt must read `stokogen_restaurant_backend_db=#`, not `postgres=#`.

```sql
DROP SCHEMA public CASCADE;
CREATE SCHEMA public AUTHORIZATION stokogen_restaurant_backend_user;
\dt          -- "Did not find any relations."
\q
```

- `CREATE SCHEMA ... AUTHORIZATION` is required. Without it Django fails with `no schema has been selected to create in`, or `permission denied for schema public` when the schema belongs to `postgres`.
- `manage.py flush` is not enough when migrations are regenerated: it keeps the tables and the `django_migrations` records.

Check that nothing is left:

```bash
sudo -u postgres psql -d stokogen_restaurant_backend_db -c "SELECT app, name FROM django_migrations;"
# expected: relation "django_migrations" does not exist
```

If you ran `DROP SCHEMA` in the `postgres` database by mistake, restore that schema:

```bash
sudo -u postgres psql -d postgres -c "CREATE SCHEMA IF NOT EXISTS public AUTHORIZATION pg_database_owner;"
```

---

## 5. Migrations

Migration files are not stored in git (`migrations/` is in `.gitignore`), so the server generates its own.

### 5.1 Regenerate from scratch (after a database reset)

```bash
cd /var/www/stokogen_restaurant_backend/stokogen_restaurant_backend
source /var/www/stokogen_restaurant_backend/venv/bin/activate

# Preview, then delete old migration files. Keep every __init__.py.
find . -path "*/migrations/*.py" -not -name "__init__.py" -print
find . -path "*/migrations/*.py" -not -name "__init__.py" -delete
find . -path "*/migrations/__pycache__" -type d -prune -exec rm -rf {} +
```

Then create them app by app, in dependency order:

```bash
python manage.py makemigrations users_auth                         # no dependencies; AUTH_USER_MODEL
python manage.py makemigrations branches staff_management          # depend on each other: always together
python manage.py makemigrations menu_management                    # → branches
python manage.py makemigrations order_management                   # → users_auth, branches, staff, menu
python manage.py makemigrations inventory_purchasing_management    # → users_auth, branches, menu
python manage.py makemigrations kitchen_management                 # → order_management (last)

python manage.py makemigrations --check --dry-run                  # "No changes detected"
python manage.py migrate
python manage.py showmigrations                                    # every line [X]
```

Expected files (8):

| App                             | Files                                    |
| ------------------------------- | ---------------------------------------- |
| users_auth                      | `0001_initial.py`                      |
| branches                        | `0001_initial.py`, `0002_initial.py` |
| staff_management                | `0001_initial.py`                      |
| menu_management                 | `0001_initial.py`                      |
| order_management                | `0001_initial.py`                      |
| inventory_purchasing_management | `0001_initial.py`                      |
| kitchen_management              | `0001_initial.py`                      |

`reports` and `realtime` have no models, so they have no migrations.

Plain `python manage.py makemigrations` (no app names) produces the same files. App by app only makes it easier to see which app fails.

> **`InconsistentMigrationHistory: Migration X is applied before its dependency Y`** means the database still holds old `django_migrations` records. The reset in 4.3 did not run on the right database, or `DEBUG=True` is making Django use `db.sqlite3`. Fix that, delete the new migration files and start 5.1 again.

### 5.2 Normal updates (keep data)

```bash
python manage.py makemigrations
python manage.py migrate
```

Then fill in data for rows that existed before newer features. Migration files are not in git (each server makes
its own), so this is a command, not a migration. It is safe to run after every deploy; it skips what is already done:

```bash
python manage.py backfill_existing_data
```

It gives every paid subscription from before billing an invoice marked as paid on its start date (reference
`BACKFILL`, so earlier income shows in the revenue reports), every old order a public invoice link token, and every
business without one a phone dialling code from its time zone. Back up the database first (4.2) the first time.

### 5.3 After migrating

```bash
python create_superuser.py                 # or: python manage.py createsuperuser
python manage.py collectstatic --noinput
```

Change the super admin password after the first login: the password in `create_superuser.py` is stored in git.

Optional one-time check for accounts still using the old shared password `12345678` (only relevant when old data was kept):

```bash
python manage.py flag_default_passwords --dry-run
python manage.py flag_default_passwords
```

---

## 6. Gunicorn: REST API

File: `/etc/systemd/system/stokogen_restaurant_backend.service`

```ini
[Unit]
Description=Gunicorn service for Stokogen Restaurant Backend
After=network.target redis-server.service
Wants=redis-server.service

[Service]
User=root
Group=www-data
WorkingDirectory=/var/www/stokogen_restaurant_backend/stokogen_restaurant_backend
RuntimeDirectory=stokogen_restaurant_backend
ExecStart=/var/www/stokogen_restaurant_backend/venv/bin/gunicorn \
          --access-logfile - \
          --workers 3 \
          --worker-class gthread \
          --threads 4 \
          --timeout 1200 \
          --bind unix:/run/stokogen_restaurant_backend/stokogen_restaurant_backend.sock \
          stokogen_restaurant_backend.wsgi:application
ExecReload=/bin/kill -s HUP $MAINPID
ExecStop=/bin/kill -s TERM $MAINPID
Restart=always

[Install]
WantedBy=multi-user.target
```

> Use `gthread`, not `gevent`. Live events are published with asyncio (`async_to_sync`), which does not work reliably under gevent's monkey-patching.

## 7. Daphne: WebSocket

File: `/etc/systemd/system/stokogen_restaurant_ws.service`

```ini
[Unit]
Description=Daphne WebSocket service for Stokogen Restaurant Backend
After=network.target redis-server.service
Wants=redis-server.service

[Service]
User=root
Group=www-data
WorkingDirectory=/var/www/stokogen_restaurant_backend/stokogen_restaurant_backend
ExecStart=/var/www/stokogen_restaurant_backend/venv/bin/daphne \
          -b 127.0.0.1 \
          -p 8001 \
          --access-log - \
          stokogen_restaurant_backend.asgi:application
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
```

- It listens on TCP `127.0.0.1:8001`, not a unix socket in `/run/stokogen_restaurant_backend/`. systemd deletes that folder whenever Gunicorn stops, and Nginx (`www-data`) could not open a socket that Daphne creates as root.
- `REDIS_URL` must be set. Gunicorn and Daphne are separate processes; without Redis the events from Gunicorn never reach Daphne.

Enable both services:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now stokogen_restaurant_backend stokogen_restaurant_ws
sudo systemctl restart stokogen_restaurant_backend stokogen_restaurant_ws
sudo systemctl status stokogen_restaurant_backend stokogen_restaurant_ws --no-pager
```

## 8. Nginx

File: `/etc/nginx/sites-available/stokogen_restaurant_backend` (linked from `sites-enabled`)

```nginx
server {
    listen 80;
    server_name stokogenrestuapi.mrshakil.com;

    # 20-minute timeout settings
    client_max_body_size 100M;
    client_body_timeout 1200s;
    client_header_timeout 1200s;
    keepalive_timeout 1200s;
    send_timeout 1200s;
    proxy_read_timeout 1200s;
    proxy_connect_timeout 1200s;
    proxy_send_timeout 1200s;

    location = /favicon.ico { access_log off; log_not_found off; }

    location /static/ {
        alias /var/www/stokogen_restaurant_backend/stokogen_restaurant_backend/staticfiles/;
    }

    location /media/ {
        alias /var/www/stokogen_restaurant_backend/stokogen_restaurant_backend/media/;
    }

    # WebSocket (live updates) -> daphne
    location /ws/ {
        proxy_pass http://127.0.0.1:8001;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    # API -> gunicorn
    location / {
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;

        proxy_pass http://unix:/run/stokogen_restaurant_backend/stokogen_restaurant_backend.sock;
    }
}
```

```bash
sudo ln -sf /etc/nginx/sites-available/stokogen_restaurant_backend /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
```

- `location /ws/` must come before `location /`.
- The server-level `proxy_read_timeout 1200s` also keeps idle WebSockets open. Clients should still send `{"type": "ping"}` every 30 to 60 seconds.
- HTTPS is terminated by Cloudflare. In Cloudflare, **Network → WebSockets** must be **On**. If SSL is ever moved to the server (certbot), put the `/ws/` block in the `listen 443` server block too.

> When writing config files with `tee <<'EOF'`, make sure the closing `EOF` is alone at the start of its line. Otherwise the word `EOF` ends up inside the file and `nginx -t` fails with `unexpected end of file`. Fix it with `sudo sed -i '/^[[:space:]]*EOF[[:space:]]*$/d' <file>`.

## 9. Cron: Subscription, Trial and Invoice Reminders

```bash
sudo EDITOR=vim crontab -e
```

Add this as one single line:

```
0 * * * * cd /var/www/stokogen_restaurant_backend/stokogen_restaurant_backend && /usr/bin/flock -n /tmp/stokogen_reminders.lock /var/www/stokogen_restaurant_backend/venv/bin/python manage.py send_subscription_reminders >> /var/log/stokogen_reminders.log 2>&1
```

- It runs every hour. Each business is emailed at `SUBSCRIPTION_REMINDER_HOUR` (default 09:00) in its own time zone, at most once per local day (`reminder_sent_on`), so the server time zone does not matter and extra runs never send duplicates.
- `flock -n` skips a run if the previous one is still running.
- Each run takes a second or two and makes one database query.

Payment reminders for unpaid invoices run once a day. Add this as another single line (09:00 IST = 03:30 UTC):

```
30 3 * * * cd /var/www/stokogen_restaurant_backend/stokogen_restaurant_backend && /usr/bin/flock -n /tmp/stokogen_invoices.lock /var/www/stokogen_restaurant_backend/venv/bin/python manage.py send_invoice_reminders >> /var/log/stokogen_reminders.log 2>&1
```

- It emails the owner of each unpaid invoice on the `invoice_reminder_days` (default 3 days before, on, and 3 and 7 days after the due date), at most once a day per invoice (`last_reminder_on`).

Check and test:

```bash
sudo crontab -l
python manage.py send_subscription_reminders --dry-run --any-hour
python manage.py send_invoice_reminders --dry-run
cat /var/log/stokogen_reminders.log
```

Optional log rotation, in `/etc/logrotate.d/stokogen_reminders`:

```
/var/log/stokogen_reminders.log {
    monthly
    rotate 6
    compress
    missingok
    notifempty
}
```

---

## 10. Verify

```bash
# API through Cloudflare -> 200
curl -I https://stokogenrestuapi.mrshakil.com/api/time-zones/

# Daphne directly -> "403 Access denied" (no token, so it is running)
curl -i -H "Connection: Upgrade" -H "Upgrade: websocket" -H "Sec-WebSocket-Version: 13" \
     -H "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==" http://127.0.0.1:8001/ws/updates/

# WebSocket through Cloudflare and Nginx -> 403 (502 = Daphne down; 400/404/426 = Cloudflare WebSockets off)
curl -i --http1.1 -H "Connection: Upgrade" -H "Upgrade: websocket" -H "Sec-WebSocket-Version: 13" \
     -H "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==" https://stokogenrestuapi.mrshakil.com/ws/updates/
```

End-to-end test from a browser console, with a business admin's access token (the business needs at least one branch):

```js
const ws = new WebSocket("wss://stokogenrestuapi.mrshakil.com/ws/updates/?token=ACCESS_TOKEN");
ws.onmessage = e => console.log(JSON.parse(e.data));
ws.onclose = e => console.log("closed", e.code);
```

You should get `{"type": "connected", ...}`, and `order.created` after creating an order in that branch. Super admins must add `&branch_id=<branch-uuid>`.

---

## 11. Deploying Updates

```bash
cd /var/www/stokogen_restaurant_backend/stokogen_restaurant_backend
source /var/www/stokogen_restaurant_backend/venv/bin/activate
sudo -u postgres pg_dump -Fc stokogen_restaurant_backend_db > /root/stokogen_backup_$(date +%F).dump   # before migrating
git pull
pip install -r requirements.txt
python manage.py makemigrations
python manage.py migrate
python manage.py collectstatic --noinput
sudo systemctl restart stokogen_restaurant_backend stokogen_restaurant_ws
```

Restart both services: they run the same code.

---

## 12. Troubleshooting

### Logs

```bash
sudo journalctl -u stokogen_restaurant_backend -n 100 --no-pager      # API
sudo journalctl -u stokogen_restaurant_ws -n 100 --no-pager           # WebSocket
sudo journalctl -u stokogen_restaurant_backend -f                     # follow live
sudo tail -n 50 /var/log/nginx/error.log
cat /var/log/stokogen_reminders.log
```

### Common problems

| Symptom                                   | Cause / fix                                                                                                                                           |
| ----------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------- |
| `nginx -t`: `unexpected end of file`  | A stray `EOF` line in the config; see the note in section 8.                                                                                        |
| `502 Bad Gateway` on `/api/`          | Gunicorn is down. Check `journalctl -u stokogen_restaurant_backend`.                                                                                |
| `502` on `/ws/`                       | Daphne is down. Check `journalctl -u stokogen_restaurant_ws`.                                                                                       |
| WebSocket closes with `4401`            | Missing or expired token, or the user still has to change their temporary password.                                                                   |
| WebSocket closes with `4403`            | No access to that branch, the business has no branch, or a super admin did not pass `branch_id`.                                                    |
| `connected` arrives but no order events | Gunicorn cannot reach Redis. Check `REDIS_URL` in `.env` and `redis-cli ping`, restart Gunicorn, and look for `Could not publish` in its log. |
| WebSocket drops after about 60 s          | The Nginx timeout is missing, or the client does not ping.                                                                                            |
| New users get no password email           | SMTP settings in `.env`; look for mail errors in the Gunicorn log.                                                                                  |
| `InconsistentMigrationHistory`          | Old `django_migrations` records remain; see section 5.1.                                                                                            |
| `permission denied for schema public`   | The schema was recreated without `AUTHORIZATION stokogen_restaurant_backend_user`; see section 4.3.                                                 |
| `/api/docs/` returns 404                | Set `API_DOCS_PUBLIC=True` in `.env` and restart Gunicorn.                                                                                        |

### Backup files from the setup

| File                                              | What                          |
| ------------------------------------------------- | ----------------------------- |
| `/root/stokogen_backup_<date>.dump`             | Database dump                 |
| `/root/env_backup_<date>`                       | `.env` before changes       |
| `/root/stokogen_restaurant_backend.service.bak` | Old Gunicorn service (gevent) |
| `/root/nginx_stokogen.bak`                      | Old Nginx config              |

---

See [API_DOCUMENTATION.md](API_DOCUMENTATION.md) for the API itself, including the real-time events ("Real-Time Updates (WebSocket)") and Swagger ("OpenAPI and Swagger").
