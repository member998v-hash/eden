# Sahana Eden 6.3 — Wasmer Edge

This branch adds a Wasmer Anybuild entry point for the existing Sahana Eden
application source. It does not replace or modify the upstream Eden modules.

## Wasmer configuration

- Application name: `sahana-eden`
- Source repository: `member998v-hash/eden`
- Branch: `wasmer/sahana-eden-bootstrap`
- Build definition: `Anybuild`
- Start command: `python main.py`
- Runtime: Python 3.13
- Database: Wasmer managed PostgreSQL

Enable the managed PostgreSQL service in Wasmer. Configure these secrets /
environment variables in the Wasmer application settings:

| Variable | Purpose |
|---|---|
| `DB_HOST` | Managed PostgreSQL host |
| `DB_PORT` | PostgreSQL port (normally 5432) |
| `DB_NAME` | Database name |
| `DB_USERNAME` | Database user |
| `DB_PASSWORD` | Database password |
| `EDEN_HMAC_KEY` | Random secret, at least 32 characters |
| `WEB2PY_ADMIN_PASSWORD` | Web2py admin password |
| `PUBLIC_URL` | Public application URL (optional) |

Do not commit database credentials or secrets to Git.

## Startup behavior

The launcher downloads the Web2py source pinned to commit `9005306` (the
stable 3.3.3 version specified by Eden's developer setup guide), mounts this
repository as the `eden` Web2py application, creates an instance-local
`models/000_config.py`, initializes/migrates the PostgreSQL schema using
Eden's documented `noop.py` first-run procedure, and starts Web2py Rocket
on `0.0.0.0:$PORT`.

After a successful deployment, open `/eden` on the Wasmer app URL.

## Important compatibility note

Eden's documented minimum Python version is 3.11. This Anybuild configuration
selects Python 3.13. Wasmer's build and runtime must still provide compatible
wheels/native support for Eden's dependencies (notably `lxml` and the
PostgreSQL driver). A successful Git clone is not proof of a successful build
or live service. Confirm the first Wasmer build and runtime logs before
treating the installation as operational.

The first-run database bootstrap is run at container startup; use a single
application instance while initializing the database.
