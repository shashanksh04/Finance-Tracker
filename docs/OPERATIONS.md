# Operations

Day-to-day running of the deployed system. For what is currently broken, see
[LIMITATIONS.md](LIMITATIONS.md).

## Topology

The production host runs Docker Compose with **four services** — `db`, `redis`, `app` (which also
contains the built frontend) and `backup`. Public traffic arrives through
**Cloudflare, which runs as a separate systemd unit** (`cloudflared.service`), not as a compose
service. There is no inbound port on the host.

`app` runs four processes under supervisord (`supervisord.conf`):

| Program | Purpose |
|---|---|
| `nginx` | static React build, `/api` and `/ws` reverse proxy |
| `uvicorn` | FastAPI API and WebSocket server |
| `celery worker` | background task execution |
| `celery beat` | task scheduler |

Migrations run automatically on container start via `entrypoint.sh` (`alembic upgrade head`
before supervisord execs).

## Deploying

```bash
git pull
docker compose build app
docker compose run --rm backup now   # the new version may change the database when it starts
docker compose up -d
docker compose ps          # db, redis, app and backup should all be healthy
docker compose logs -f app
```

Verify the healthcheck is genuinely reporting, not just running:

```bash
curl -s localhost:8000/api/health
# {"status":"healthy","version":"1.1.0"}
```

Note that `/api/health` only confirms that the API process is up — it reports `status` and
`version` and nothing else. It does **not** verify the database or Redis.

Those are checked separately, per service, by their own healthchecks:

| Service | Check |
|---|---|
| `db` | `pg_isready -U finance_user -d finance_db` |
| `redis` | `redis-cli ... ping` with `REDIS_PASSWORD` |
| `backend` | `curl -f http://127.0.0.1:80/health \|\| curl -f .../api/health` |

So `docker compose ps` showing all services `healthy` *does* mean PostgreSQL and Redis are
reachable, but that guarantee comes from their own probes, not from `/api/health`.

## Deploying with `deploy.sh`

For a Pi without Docker: systemd services, native nginx, PostgreSQL and Redis. Run it again to update.
It creates `backend/.env` once and then keeps it, backs up before changing the database, and uses
the same `nginx.conf` as the Docker image. Redis has no password but only listens on the Pi itself.

It has been tested with stand-ins for `apt`, `systemctl`, `nginx` and `npm`, not on a real Pi. Earlier
versions always stopped at the nginx step. A database first set up by one of those has no `vector`
column, so the copilot's memory stays off there; a new database gets it.

## Migrations

Single linear chain, 9 revisions, head `f1a2b3c4d5e6`.

```bash
cd backend
alembic current                 # what is applied
alembic heads                   # should print exactly one head
alembic upgrade head
alembic downgrade -1
```

Applied automatically at container start. `f1a2b3c4d5e6` creates the five indexes that were
declared on models but had never been migrated, using `if_not_exists=True` so it is idempotent.

**When adding a migration:** create it with `alembic revision --autogenerate`, then read the
generated file. Autogenerate compares models against the database, and because models declare
indexes the database never had, it can propose dropping indexes that exist only in the ORM
definition. Review the `upgrade()` body before committing.

## Letting someone create an account

New accounts are blocked unless `ALLOW_SIGN_UPS=true`; existing ones are not affected. To add someone,
put that line in `.env`, run `docker compose up -d app`, and have them sign up. Then remove it and run
the same command again. With `deploy.sh`, use `backend/.env` and `sudo systemctl restart finance-api`.

## Resetting a forgotten password

A reset uses a link that works once, for an hour. Once email is set up (below), "Forgot your password?" on
the sign-in page sends it. An admin can also make one for someone else on the Admin page, and this prints one
for any account, your own included:

```bash
docker compose exec app python -m app.reset_password you@example.com
```

The link starts with the first address in `CORS_ORIGINS`. Changing or resetting a password signs out every
device that used the old one. Any that signed in before this was added may stay signed in for up to a week.

### Emailing reset links with Gmail

1. Choose the Gmail account to send from. A separate one is best: its password will be stored on the server.
2. Turn on 2-Step Verification for it at <https://myaccount.google.com/security>.
3. Create an app password at <https://myaccount.google.com/apppasswords>. Google shows 16 letters, once.
4. Add both to `.env`, with no spaces in the password:

   ```
   SMTP_USER=you@gmail.com
   SMTP_PASSWORD=abcdefghijklmnop
   ```

5. Restart the app and send yourself a link. This also says what is wrong if it fails:

   ```bash
   docker compose up -d app
   docker compose exec app python -m app.reset_password you@example.com --email
   ```

One person gets at most 3 emails an hour. To stop sending, or if the password leaks, delete the app password
in the Google account. For another provider, also set `SMTP_HOST`, `SMTP_PORT` (587 or 465) and `MAIL_FROM`.
Failures are in `docker compose logs app`, as "A password reset email could not be sent".

## Rotating `OLLAMA_API_KEY`

This is the fix for the largest outstanding problem, and the restart requirement is easy to get
wrong.

```bash
nano .env                                  # set a valid OLLAMA_API_KEY
docker compose up -d --force-recreate app
```

Restarting the container restarts all three processes. **If you restart only uvicorn the fix will
appear not to work**, because `EmbeddingService` builds its `Authorization` header once at
construction; the Celery worker and beat keep using the stale key. Always recreate the whole
`app` container.

Confirm it worked:

```bash
docker compose logs app | grep -i "401\|unauthorized"
```

## Troubleshooting

**Bills or another list page renders nothing / throws**
A list consumer is reading the raw paginated envelope. Wrap the read in `toList()`. See
[API.md](API.md#read-this-before-writing-a-client-the-list-endpoint-contract-is-inconsistent).

**Copilot returns 500, or insights never appear**
`OLLAMA_API_KEY` is invalid or unset. Check the key, then recreate the `app` container as above.

**Receipt scan fails, or the worker restarts on a scan**
PaddleOCR segfaults natively on ARM64. Ensure `OCR_ENGINE=auto`; never force `paddle` on this
host, where it is not installed.

**Voice input says speech recognition is unavailable**
The first start downloads the speech model (about 145 MB) into the `models` volume. Check
`docker compose logs app` for "Speech model failed to load".

**Sizing for a Raspberry Pi 5**
The defaults run one API worker, one Celery process and three model threads, leaving one core free.
Each extra `UVICORN_WORKERS` loads another copy of the speech and receipt models. Override these,
`WHISPER_MODEL` or `WHISPER_CPU_THREADS` in `.env`.

**`docker compose ps` shows the `app` service restarting**
Check for the OCR warmup thread or a migration failure:
`docker compose logs app | tail -50`. A migration that fails at startup will crash-loop
before supervisord starts.

**Redis connection refused**
`REDIS_PASSWORD` must be set. The URLs in `config.py` are built from it, so an empty value yields
an empty password in the URL and authentication fails.

**WebSocket never connects**
`/ws` must be proxied with the `Upgrade` and `Connection` headers. Verify the nginx config and
check browser devtools for a 404 on the handshake.

**Transient 502 on first load after a deploy**
Should not happen — the healthcheck gates the container. If it does, the API is failing its
startup migrations; see above.

## Backups

`backup.sh` saves the database and the uploaded files. The `backup` service runs it every night at
3 am (`finance-backup.timer` with `deploy.sh`), or on starting if the last backup is over a day old.
The newest 14 are kept in `./backups`. `docker compose ps` shows `backup` as unhealthy when the last
one is over 26 hours old.

```bash
docker compose run --rm backup now        # back up now
docker compose logs backup                # check the last run
```

Optional settings in `.env`: `BACKUP_DIR` (such as a USB drive), `BACKUP_KEEP`, `BACKUP_HOUR` and `TZ`
(times are UTC without it).

**Copy them off the Pi.** Backups on the same SD card are lost with it. Keep a copy of `.env` as well:
it is not in the backup. The files are not encrypted, and only root can read them.

### Restoring

```bash
docker compose stop app
docker compose run --rm backup restore                                # list the backups
docker compose run --rm backup restore finance-20261229-030000.dump
docker compose start app
```

The current data is backed up first. If the database restore fails, it changes nothing. Uploaded files
added since the backup are left in place. With `deploy.sh`, stop `finance-api`, `finance-worker` and
`finance-beat`, then run `./backup.sh restore`.
