# Deployment guide

Credexis is delivered as two Docker images and a Compose file. This guide covers a single-server installation, production hardening, operations and scaling.

## Components

| Service | Image | Role | State |
|---|---|---|---|
| `web` | `credexis/web` (nginx, unprivileged) | Serves the interface on port 8080 and proxies `/api` to `api`. Adds security headers. | None |
| `api` | `credexis/api` | FastAPI application (uvicorn, `WEB_CONCURRENCY` processes). | None |
| `worker` | `credexis/api` | Celery worker: AI agents, contract filling, QC pre-check, policy indexing. | None |
| `init` | `credexis/api` | One-shot job: waits for the database, creates the `vector` extension and tables, seeds the first administrator and, optionally, demo data. Runs before `api` and `worker` on every start; it is idempotent. | None |
| `db` | `pgvector/pgvector:pg16` | PostgreSQL 16 with pgvector. | `pgdata` volume |
| `redis` | `redis:7-alpine` | Job queue (append-only file enabled). | `redisdata` volume |
| | | Documents, templates, contracts (local storage mode). | `storage` volume |

The application containers run as non-root users.

## Requirements

- Linux server with Docker Engine 24+ and the Compose plugin v2.20+.
- Minimum for a pilot: 4 vCPU, 8 GB RAM, 50 GB disk. Size the disk for documents: a typical file holds 5 to 15 PDFs.
- Outbound access only to what you enable: the LLM endpoint, your core banking and bureau adapters, SMTP, S3. None is needed in deterministic mode with local storage.
- A reverse proxy or load balancer for TLS in front of `web`.

## Install

```bash
git clone https://github.com/<your-org>/credexis-los.git /opt/credexis
```

```bash
cd /opt/credexis && cp .env.example .env && chmod 600 .env
```

Edit `.env`:

| Variable | Set to |
|---|---|
| `CREDEXIS_SECRET_KEY` | A random string of 48+ characters. Signs sessions and, unless `CREDEXIS_ENCRYPTION_KEY` is set, derives the key that encrypts integration secrets. |
| `CREDEXIS_ENCRYPTION_KEY` | Recommended in production: a Fernet key, so secrets can be rotated separately from sessions. |
| `POSTGRES_PASSWORD` | A strong database password. |
| `CREDEXIS_FIRST_ADMIN_EMAIL`, `CREDEXIS_FIRST_ADMIN_PASSWORD` | The first administrator. The password must be changed at first sign-in. |
| `CREDEXIS_SEED_DEMO_DATA` | `false` for real deployments. |
| `CREDEXIS_CORS_ORIGINS` | Only needed if another web origin calls the API directly. |

Generate the keys:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(48))"
```

```bash
python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Start in production mode:

```bash
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
```

The production override:

- sets `CREDEXIS_ENVIRONMENT=production`, which makes the API **refuse to start** with the default secret key, the default administrator password or SQLite;
- disables demo data and hides the demo panel on the sign-in page;
- runs two API and two worker replicas with memory limits;
- rotates container logs;
- publishes `web` on `127.0.0.1:8080` only, for your reverse proxy. Set `CREDEXIS_BIND=0.0.0.0` to expose it directly.

Check the stack:

```bash
docker compose ps
```

```bash
curl -fsS http://127.0.0.1:8080/health
```

## TLS

Terminate TLS in front of `web` with your load balancer or a reverse proxy. A minimal nginx example on the host:

```nginx
server {
    listen 443 ssl http2;
    server_name lending.example-bank.com;
    ssl_certificate     /etc/ssl/certs/lending.crt;
    ssl_certificate_key /etc/ssl/private/lending.key;
    add_header Strict-Transport-Security "max-age=31536000" always;
    client_max_body_size 30m;

    location / {
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto https;
        proxy_read_timeout 330s;
    }
}
```

The audit trail records the client address from `X-Forwarded-For`, so make sure the proxy sets it.

## First configuration

1. Sign in as the first administrator and change the password.
2. **System settings > Institution**: names, licence, currencies, time zone, logo.
3. **Users & roles**: create the Head of Credit, analysts, approvers, originators, QC, Operations and auditors.
4. **System settings > Workflow & approvals**: approval authority tiers and service levels.
5. **Integrations**: LLM, embeddings, core banking and bureau adapters, SMTP, storage. Use **Test connection** on each.
6. **AI agents**: review models, effort and instructions.
7. As Head of Credit: upload the credit policy to the **Credit policy library**, upload **contract templates**, configure and **activate products**.

## Operations

### Logs

```bash
docker compose logs -f api worker
```

Every request is logged with method, path, status, duration and a request ID. The same ID is returned in the `X-Request-ID` header and included in error responses, so a user can quote it to support.

### Backups

Back up the database and the document storage together.

```bash
docker compose exec -T db pg_dump -U credexis -Fc credexis > credexis-$(date +%F).dump
```

```bash
docker run --rm -v credexis_storage:/data -v "$PWD":/backup alpine tar czf /backup/storage-$(date +%F).tgz -C /data .
```

With S3 storage, enable bucket versioning instead of archiving the volume. Keep `.env` (it holds the encryption key) in your secrets vault: without it, stored integration secrets cannot be decrypted.

To restore the database into a fresh stack:

```bash
docker compose exec -T db pg_restore -U credexis -d credexis --clean --if-exists < credexis-2026-12-07.dump
```

### Upgrades

```bash
git pull && docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
```

The `init` job runs first and creates any tables a new release adds; settings stored in the database are merged with new defaults automatically. Releases that change existing tables will ship migration instructions in their release notes. Take a backup before upgrading.

### Scaling

- **API**: stateless. Raise `API_REPLICAS` or `WEB_CONCURRENCY`; put replicas behind the `web` tier or your load balancer.
- **Workers**: agent runs are I/O-bound waiting on the LLM. Raise `WORKER_REPLICAS` or `WORKER_CONCURRENCY` when the queue backs up at peak submission times.
- **Database**: use a managed or clustered PostgreSQL with the pgvector extension by pointing `CREDEXIS_DATABASE_URL` at it and removing the `db` service.
- **Redis**: any Redis 6+ service via `CREDEXIS_REDIS_URL`.
- **Storage**: switch to S3-compatible storage when running API and worker on several hosts, so every container sees the same files.

## Security checklist

- [ ] `CREDEXIS_ENVIRONMENT=production`, demo data off.
- [ ] Unique `CREDEXIS_SECRET_KEY`, `CREDEXIS_ENCRYPTION_KEY` and database password, stored in a vault; `.env` readable by root only.
- [ ] TLS in front of `web`; HSTS enabled.
- [ ] Database and Redis not reachable from outside the Docker network.
- [ ] First administrator password changed; one named administrator account per person.
- [ ] Password and lockout policy reviewed under **System settings > Security**.
- [ ] LLM mode chosen to match your data-residency rules (see [INTEGRATIONS.md](INTEGRATIONS.md#large-language-model)).
- [ ] Backups scheduled and a restore tested.
- [ ] Audit trail reviewed by internal audit on a regular schedule.

## Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `CREDEXIS_ENVIRONMENT` | `development` | `production` enables start-up safety checks and hides demo hints. |
| `CREDEXIS_DATABASE_URL` | set by Compose | SQLAlchemy URL, for example `postgresql+psycopg://user:pass@host:5432/credexis`. |
| `CREDEXIS_REDIS_URL` | set by Compose | Celery broker. |
| `CREDEXIS_TASK_MODE` | `celery` in Compose | `celery`, `thread` (single-process development) or `sync` (tests). |
| `CREDEXIS_INIT_ON_STARTUP` | `false` in Compose | Run database initialisation inside the API process instead of the `init` job. |
| `CREDEXIS_SECRET_KEY` | | Session signing; derives the encryption key when none is given. |
| `CREDEXIS_ENCRYPTION_KEY` | | Fernet key for integration secrets. |
| `CREDEXIS_ACCESS_TOKEN_MINUTES` | `480` | Session length. |
| `CREDEXIS_STORAGE_DIR` | `/data/storage` | Local document storage. |
| `CREDEXIS_MAX_UPLOAD_MB` | `25` | Upload limit (nginx allows 30 MB). |
| `CREDEXIS_FIRST_ADMIN_EMAIL`, `CREDEXIS_FIRST_ADMIN_PASSWORD` | | First administrator, created once. |
| `CREDEXIS_SEED_DEMO_DATA`, `CREDEXIS_DEMO_PASSWORD` | `true`, `Demo@2026` | Demo users, products, templates and policy. |
| `CREDEXIS_ANTHROPIC_API_KEY` | | Connects Claude at first start. |
| `CREDEXIS_CORS_ORIGINS` | | JSON list of allowed browser origins. |
| `CREDEXIS_LOG_LEVEL` | `INFO` | Log level. |
| `CREDEXIS_HTTP_PORT`, `CREDEXIS_BIND` | `8080`, `127.0.0.1` (prod) | Where `web` listens. |
| `WEB_CONCURRENCY`, `WORKER_CONCURRENCY` | `4` | Processes per API container, tasks per worker. |
| `API_REPLICAS`, `WORKER_REPLICAS` | `2` (prod) | Container replicas. |
